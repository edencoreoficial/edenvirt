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
from dataclasses import dataclass
from pathlib import Path

from ..core.errors import BackendError
from ..core.models import VMConfig
from .layout import VMRuntime, switch_sock

ACCELERATORS = ("kvm", "tcg")

_OVMF_CANDIDATES = (
    ("/usr/share/OVMF/OVMF_CODE_4M.fd", "/usr/share/OVMF/OVMF_VARS_4M.fd"),
    ("/usr/share/OVMF/OVMF_CODE.fd", "/usr/share/OVMF/OVMF_VARS.fd"),
    ("/usr/share/edk2/ovmf/OVMF_CODE.fd", "/usr/share/edk2/ovmf/OVMF_VARS.fd"),
)


@dataclass(frozen=True)
class OVMFFiles:
    code: Path
    vars_template: Path


def find_ovmf() -> OVMFFiles:
    for code, template in _OVMF_CANDIDATES:
        if Path(code).is_file() and Path(template).is_file():
            return OVMFFiles(code=Path(code), vars_template=Path(template))
    raise BackendError("firmware UEFI (OVMF) não encontrado; instale o pacote 'ovmf'")


@dataclass(frozen=True)
class BackendSettings:
    qemu_binary: str = "qemu-system-x86_64"
    qemu_img: str = "qemu-img"
    accel: str = "kvm"
    ovmf: OVMFFiles | None = None

    def __post_init__(self) -> None:
        if self.accel not in ACCELERATORS:
            raise BackendError(f"aceleração inválida: use {' ou '.join(ACCELERATORS)}")


def _esc(path: Path) -> str:
    """Duplica vírgulas, como o QEMU exige em valores de opção."""
    return str(path).replace(",", ",,")


def build_command(vm: VMConfig, rt: VMRuntime, settings: BackendSettings) -> list[str]:
    windows = vm.os_type == "windows"
    cpu = "host" if settings.accel == "kvm" else "max"
    if vm.network.mode == "bridge":
        raise BackendError(
            "a VM usa o modo bridge antigo, que não funciona com o sandbox do QEMU; "
            "recrie-a com '--network tap --tap NOME' (veja docs/rede-tap.md)"
        )

    if vm.network.mode == "hostonly":
        raise BackendError(
            "erro interno: a rede host-only deve virar um tap antes de montar o QEMU"
        )

    sandbox = "on,obsolete=deny,elevateprivileges=deny,resourcecontrol=deny,spawn=deny"

    cmd: list[str] = [
        settings.qemu_binary,
        "-name", vm.name,
        "-nodefaults",
        "-no-user-config",
        "-sandbox", sandbox,
        "-machine", f"q35,accel={settings.accel}",
        "-cpu", cpu,
        "-smp", str(vm.cpus),
        "-m", str(vm.memory_mb),
        "-rtc", "base=localtime" if windows else "base=utc",
        "-display", "none",
        "-pidfile", str(rt.pidfile),
        "-qmp", f"unix:{_esc(rt.qmp_sock)},server=on,wait=off",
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
        "-spice", f"unix=on,addr={_esc(rt.spice_sock)},disable-ticketing=on",
        "-device", "qemu-xhci,id=xhci",
        "-device", "usb-tablet,bus=xhci.0",
        "-chardev", f"socket,id=serial0,path={_esc(rt.serial_sock)},server=on,wait=off",
        "-serial", "chardev:serial0",
    ]  # fmt: skip

    if not windows:
        cmd += [
            "-device", "virtio-serial-pci,id=vserial0",
            "-chardev", "spicevmc,id=vdagent,name=vdagent",
            "-device", "virtserialport,chardev=vdagent,name=com.redhat.spice.0",
            "-device", "virtio-balloon-pci",
            "-object", "rng-random,id=rng0,filename=/dev/urandom",
            "-device", "virtio-rng-pci,rng=rng0",
        ]  # fmt: skip

    return cmd


def command_for_display(cmd: list[str]) -> str:
    """Versão em texto, só para documentação e depuração (nunca para executar)."""
    return shlex.join(cmd)
