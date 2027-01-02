"""Montagem da linha de comando do QEMU a partir de uma VMConfig.

Segurança por Design
- Privilégios: nenhum. O comando roda como o usuário comum, com aceleração KVM
  via grupo "kvm". Nunca é executado por shell: a saída é uma lista de argumentos.
- Arquivos sensíveis: disco, variáveis UEFI e sockets de controle (ver layout.py).
- Mitigação: -nodefaults e -no-user-config reduzem a superfície; -sandbox ativa
  seccomp completo (inclui spawn=deny) em todos os modos de rede; o modo tap
  só abre um tap que o administrador já criou, sem helper e sem root;
  caminhos têm a vírgula duplicada como defesa extra, além da validação que já
  a rejeita; sockets sem ticket só existem em diretório 700 do próprio usuário.

Nota: o comando NÃO usa -daemonize. O fork do daemonize é bloqueado por
spawn=deny e elevateprivileges=deny do sandbox (o QEMU morre com SIGSYS). Por isso
o runtime sobe o QEMU em primeiro plano, numa sessão própria, e guarda o log em arquivo.
"""

from __future__ import annotations

import shlex
from dataclasses import dataclass, field
from pathlib import Path

from ..core.errors import BackendError
from ..core.models import VMConfig
from ..platforms import CAP_SPICE, current
from .layout import VMRuntime, switch_sock


@dataclass(frozen=True)
class OVMFFiles:
    code: Path
    vars_template: Path


def find_ovmf() -> OVMFFiles:
    for code, template in current().ovmf_candidates():
        if Path(code).is_file() and Path(template).is_file():
            return OVMFFiles(code=Path(code), vars_template=Path(template))
    raise BackendError(f"firmware UEFI (OVMF) não encontrado; {current().firmware_install_hint()}")


@dataclass(frozen=True)
class BackendSettings:
    qemu_binary: str = field(default_factory=lambda: current().qemu_binary())
    qemu_img: str = field(default_factory=lambda: current().qemu_img_binary())
    accel: str = field(default_factory=lambda: current().default_accel())
    ovmf: OVMFFiles | None = None

    def __post_init__(self) -> None:
        allowed = current().accelerators()
        if self.accel not in allowed:
            raise BackendError(f"aceleração inválida: use {' ou '.join(allowed)}")


def _esc(path: Path) -> str:
    """Duplica vírgulas, como o QEMU exige em valores de opção."""
    return str(path).replace(",", ",,")


def build_command(
    vm: VMConfig, rt: VMRuntime, settings: BackendSettings, *, bridge_netdev: str = ""
) -> list[str]:
    windows = vm.os_type == "windows"
    plat = current()
    cpu = plat.cpu_model(settings.accel)
    if vm.cpu_compat and "-xsave" not in cpu.split(","):
        cpu += ",-xsave"  # o WHPX trava alguns Windows com XSAVE; o convidado perde AVX
    if vm.network.mode == "bridge" and vm.network.bridge:
        raise BackendError(
            "a VM usa o modo bridge antigo, que não funciona com o sandbox do QEMU; "
            "use Editar e escolha a ponte de novo (veja docs/rede-ponte.md)"
        )
    if vm.network.mode == "bridge" and not bridge_netdev:
        raise BackendError("erro interno: a ponte precisa ser aberta antes de montar o QEMU")

    if vm.network.mode == "hostonly":
        raise BackendError(
            "erro interno: a rede host-only deve virar um tap antes de montar o QEMU"
        )

    sandbox = plat.sandbox_option()

    cmd: list[str] = [
        settings.qemu_binary,
        "-name", vm.name,
        *(["-uuid", vm.uuid] if vm.uuid else []),
        "-nodefaults",
        "-no-user-config",
        *(["-sandbox", sandbox] if sandbox is not None else []),
        "-machine", f"q35,accel={settings.accel}",
        "-cpu", cpu,
        "-smp", str(vm.cpus),
        "-m", str(vm.memory_mb),
        "-rtc", "base=localtime" if windows else "base=utc",
        "-display", plat.display_mode(),
        "-pidfile", str(rt.pidfile),
        *plat.qmp_args(rt.qmp_sock),
    ]  # fmt: skip

    if vm.uefi:
        if settings.ovmf is None:
            raise BackendError("a VM usa UEFI, mas o firmware OVMF não foi informado")
        cmd += [
            "-drive",
            f"if=pflash,format=raw,unit=0,readonly=on,file={_esc(settings.ovmf.code)}",
            "-drive",
            f"if=pflash,format=raw,unit=1,file={_esc(rt.vars_path)}",
        ]

    disk_boot = 2 if vm.iso else 1
    cmd += [
        "-drive",
        f"file={_esc(vm.disk.path)},if=none,id=disk0,format={vm.disk.format},discard=unmap",
    ]
    if windows:
        cmd += ["-device", f"nvme,drive=disk0,serial=edenvirt0,bootindex={disk_boot}"]
    else:
        cmd += ["-device", f"virtio-blk-pci,drive=disk0,bootindex={disk_boot}"]

    if vm.iso:
        cmd += [
            "-drive",
            f"file={_esc(vm.iso)},if=none,id=cd0,media=cdrom,readonly=on,format=raw",
            "-device",
            "ide-cd,drive=cd0,bootindex=1",
        ]

    nic = "e1000e" if windows else "virtio-net-pci"
    if vm.network.mode != "none":
        if vm.network.mode == "tap":
            netdev = f"tap,id=net0,ifname={vm.network.tap},script=no,downscript=no"
        elif vm.network.mode == "bridge":
            netdev = bridge_netdev
        else:
            netdev = "user,id=net0"
        cmd += ["-netdev", netdev, "-device", f"{nic},netdev=net0,mac={vm.network.mac}"]
    if vm.internal is not None:
        sock = switch_sock(rt.net_root, vm.internal.network)
        cmd += [
            "-netdev",
            f"stream,id=net1,server=off,addr.type=unix,addr.path={_esc(sock)}",
            "-device",
            f"{nic},netdev=net1,mac={vm.internal.mac}",
        ]

    cmd += [
        "-device", "VGA" if windows or vm.os_type == "other" else "virtio-vga",
        *plat.display_args(rt.spice_sock),
        "-device", "qemu-xhci,id=xhci",
        "-device", "usb-tablet,bus=xhci.0",
        *plat.serial_args(rt.serial_sock),
    ]  # fmt: skip

    if not windows:
        if plat.supports(CAP_SPICE):
            cmd += [
                "-device", "virtio-serial-pci,id=vserial0",
                "-chardev", "spicevmc,id=vdagent,name=vdagent",
                "-device", "virtserialport,chardev=vdagent,name=com.redhat.spice.0",
            ]  # fmt: skip
        cmd += ["-device", "virtio-balloon-pci", *plat.rng_args()]

    return cmd


def command_for_display(cmd: list[str]) -> str:
    """Versão em texto, só para documentação e depuração (nunca para executar)."""
    return shlex.join(cmd)
