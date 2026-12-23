"""Ciclo de vida da VM: iniciar, consultar, pausar, retomar e parar.

Segurança por Design
- Privilégios: nenhum. Exige apenas acesso a /dev/kvm (grupo "kvm").
- Arquivos sensíveis: pidfile, log, sockets, disco e variáveis UEFI, todos em
  diretórios 700 do usuário (log e variáveis UEFI com modo 600).
- Mitigação: o QEMU é iniciado sem shell, em sessão própria (sobrevive a quem o
  iniciou) e identificado pelo pidfile conferido contra /proc/<pid>/cmdline, para
  nunca agir sobre um PID reaproveitado por outro processo. Desligamento é
  gracioso (ACPI) e só vira "quit" forçado com pedido explícito.
"""

from __future__ import annotations

import dataclasses
import logging
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

from ..core.errors import BackendError, QMPError
from ..core.models import NetworkConfig, VMConfig
from ..platforms import current
from . import bridged, disk, netswitch, nettap
from .layout import VMRuntime
from .qemu import BackendSettings, build_command
from .qmp import QMPClient

log = logging.getLogger("edenvirt.backend")

_POLL_INTERVAL = 0.2
_LOG_TAIL_CHARS = 500

# Processos iniciados por este processo Python. Guardados só para recolher o
# código de saída (evita zumbis); o QEMU não depende deles para continuar vivo.
_children: list[subprocess.Popen[bytes]] = []

# Escolher um tap livre e o QEMU abri-lo precisam acontecer sem outra VM no meio.
_HOSTONLY_LOCK = threading.Lock()


def _reap() -> None:
    for child in list(_children):
        if child.poll() is not None:
            _children.remove(child)


def _read_pid(pidfile: Path) -> int | None:
    try:
        pid = int(pidfile.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return None
    return pid if pid > 0 else None


def is_running(rt: VMRuntime) -> bool:
    pid = _read_pid(rt.pidfile)
    if pid is None:
        return False
    return current().process_matches(pid, str(rt.pidfile))


def _cleanup_stale(rt: VMRuntime) -> None:
    for path in (rt.pidfile, rt.qmp_sock, rt.spice_sock, rt.serial_sock):
        current().remove_channel(path)


def _log_tail(rt: VMRuntime) -> str:
    try:
        text = rt.log_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return text.strip()[-_LOG_TAIL_CHARS:]


def prepare(vm: VMConfig, rt: VMRuntime, settings: BackendSettings) -> None:
    for directory in (rt.run_dir.parent, rt.run_dir):
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        current().restrict_dir(directory)
    vm.disk.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)

    if vm.iso is not None and not vm.iso.is_file():
        raise BackendError(f"ISO não encontrada: {vm.iso}")

    if vm.uefi:
        if settings.ovmf is None:
            raise BackendError("a VM usa UEFI, mas o firmware OVMF não foi informado")
        if not rt.vars_path.exists():
            shutil.copyfile(settings.ovmf.vars_template, rt.vars_path)
            current().restrict_file(rt.vars_path)

    disk.create_disk(vm.disk.path, vm.disk.size_gb, settings)


def _failure_hint(tail: str) -> str:
    """Ação corretiva para falhas de início conhecidas, a partir do fim do log do QEMU."""
    if "/dev/net/tun" in tail and "Device or resource busy" in tail:
        return (
            " Dica: esse tap já está em uso por outra VM ligada. Use um tap por VM "
            "(sudo edenvirt-net add-tap --tap NOVO) ou desligue a outra VM."
        )
    return ""


def _wait_qmp(rt: VMRuntime, proc: subprocess.Popen[bytes], timeout: float) -> None:
    deadline = time.monotonic() + timeout
    last_error = "socket QMP não apareceu"
    while time.monotonic() < deadline:
        code = proc.poll()
        if code is not None:
            log.error("QEMU da VM %s encerrou ao iniciar (código %d)", rt.name, code)
            _cleanup_stale(rt)
            tail = _log_tail(rt)
            raise BackendError(
                f"QEMU encerrou ao iniciar (código {code}): {tail}{_failure_hint(tail)}"
            )
        if current().channel_exists(rt.qmp_sock):
            try:
                with QMPClient(rt.qmp_sock, timeout=2.0) as qmp:
                    qmp.query_status()
                return
            except QMPError as exc:
                last_error = str(exc)
        time.sleep(_POLL_INTERVAL)
    proc.kill()
    proc.wait()
    _cleanup_stale(rt)
    raise BackendError(f"a VM '{rt.name}' não respondeu no QMP em {timeout:.0f}s: {last_error}")


def start(vm: VMConfig, rt: VMRuntime, settings: BackendSettings, *, wait: float = 15.0) -> bool:
    """Inicia a VM. Idempotente: retorna False se ela já estava ligada."""
    if vm.network.mode != "hostonly":
        return _start(vm, rt, settings, wait=wait)
    _reap()
    if is_running(rt):
        return False
    # Rede host-only: a configuração guarda só o nome da rede. O tap livre é escolhido agora
    # e a VM sobe como no modo tap, com o mesmo sandbox.
    with _HOSTONLY_LOCK:
        tap = nettap.pick_hostonly_tap(vm.network.hostonly, current().user_id())
        log.info("VM %s usa o tap %s da rede host-only %s", vm.name, tap, vm.network.hostonly)
        launch = dataclasses.replace(
            vm, network=NetworkConfig(mode="tap", mac=vm.network.mac, tap=tap)
        )
        return _start(launch, rt, settings, wait=wait)


_ADAPTER_FILE = "bridge-adapter"


def _start(vm: VMConfig, rt: VMRuntime, settings: BackendSettings, *, wait: float) -> bool:
    _reap()
    if is_running(rt):
        return False
    _cleanup_stale(rt)

    current().check_accel(settings.accel)

    bridge = None
    if vm.network.mode == "bridge" and not vm.network.bridge:
        bridge = bridged.open_bridge(vm.network.mac, current().user_id(), busy=_busy_adapters(rt))
    try:
        _launch(vm, rt, settings, wait=wait, bridge=bridge)
    finally:
        if bridge is not None:
            bridge.close()  # o QEMU já herdou o descritor
    if bridge is not None and bridge.adapter:
        (rt.run_dir / _ADAPTER_FILE).write_text(bridge.adapter, encoding="utf-8")
    return True


def _busy_adapters(rt: VMRuntime) -> frozenset[str]:
    """Adaptadores da ponte usados por outras VMs ligadas (só existe no Windows)."""
    used = set()
    for record in rt.run_dir.parent.glob(f"*/{_ADAPTER_FILE}"):
        pidfile = record.parent / rt.pidfile.name
        pid = _read_pid(pidfile)
        if pid is not None and current().process_matches(pid, str(pidfile)):
            used.add(record.read_text(encoding="utf-8").strip())
    return frozenset(used)


def _launch(
    vm: VMConfig,
    rt: VMRuntime,
    settings: BackendSettings,
    *,
    wait: float,
    bridge: bridged.Bridge | None,
) -> None:
    cmd = build_command(vm, rt, settings, bridge_netdev=bridge.netdev if bridge else "")
    if vm.network.mode == "tap":
        nettap.check_tap(vm.network.tap, current().user_id())
    if vm.internal is not None:
        netswitch.ensure(rt.net_root, vm.internal.network)
    prepare(vm, rt, settings)
    log.info("iniciando VM %s", vm.name)

    fd = os.open(rt.log_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "wb") as log_handle:
            if bridge is None:
                proc = current().spawn_detached(cmd, output=log_handle)
            else:
                proc = current().spawn_detached(cmd, output=log_handle, pass_fds=bridge.fds)
    except FileNotFoundError as exc:
        raise BackendError(
            f"'{settings.qemu_binary}' não encontrado; {current().qemu_install_hint()}"
        ) from exc
    _children.append(proc)

    _wait_qmp(rt, proc, wait)
    log.info("VM %s em execução", vm.name)


def status(rt: VMRuntime) -> str:
    """Retorna 'stopped', 'unknown' ou o estado do QEMU (running, paused...)."""
    _reap()
    if not is_running(rt):
        return "stopped"
    try:
        with QMPClient(rt.qmp_sock, timeout=2.0) as qmp:
            return qmp.query_status()
    except QMPError:
        return "unknown"


def _require_running(rt: VMRuntime) -> None:
    if not is_running(rt):
        raise BackendError(f"a VM '{rt.name}' não está em execução")


def pause(rt: VMRuntime) -> None:
    _require_running(rt)
    with QMPClient(rt.qmp_sock) as qmp:
        qmp.pause()
    log.info("VM %s pausada", rt.name)


def resume(rt: VMRuntime) -> None:
    _require_running(rt)
    with QMPClient(rt.qmp_sock) as qmp:
        qmp.resume()
    log.info("VM %s retomada", rt.name)


def _wait_stopped(rt: VMRuntime, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        _reap()
        if not is_running(rt):
            return True
        time.sleep(_POLL_INTERVAL)
    _reap()
    return not is_running(rt)


def stop(rt: VMRuntime, *, timeout: float = 60.0, force: bool = False) -> bool:
    """Desliga a VM por ACPI. Idempotente: retorna False se já estava parada.

    Se o guest não desligar no prazo, só encerra à força com force=True.
    """
    _reap()
    if not is_running(rt):
        _cleanup_stale(rt)
        return False

    with QMPClient(rt.qmp_sock) as qmp:
        qmp.powerdown()
    log.info("VM %s: pedido de desligamento enviado", rt.name)

    if _wait_stopped(rt, timeout):
        _cleanup_stale(rt)
        return True

    if not force:
        raise BackendError(
            f"a VM '{rt.name}' não desligou em {timeout:.0f}s; "
            "repita com encerramento forçado se aceitar perder dados não gravados"
        )

    try:
        with QMPClient(rt.qmp_sock) as qmp:
            qmp.quit()
    except QMPError:
        pass  # o QEMU pode fechar o socket antes de responder ao quit
    if not _wait_stopped(rt, 10.0):
        raise BackendError(f"não foi possível encerrar a VM '{rt.name}'")
    log.warning("VM %s encerrada à força", rt.name)
    _cleanup_stale(rt)
    return True
