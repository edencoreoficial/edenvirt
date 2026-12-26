"""Gerencia o processo switch de cada rede interna (sobe com a 1ª VM, sai com a última).

Segurança por Design
- Privilégios: nenhum.
- Arquivos sensíveis: socket e log do switch em XDG_RUNTIME_DIR/edenvirt/.net/<rede>/
  (diretório 700, log 600).
- Mitigação: o switch roda em sessão própria, sem shell, com o mesmo Python do EdenVirt.
  Reiniciar o daemon não derruba a rede nem as VMs. "Rede ativa" é decidido por conexão
  real ao socket, nunca por PID guardado (que poderia ser reaproveitado).
"""

from __future__ import annotations

import logging
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

from ..core.errors import BackendError
from ..platforms import current
from .layout import switch_dir, switch_sock

log = logging.getLogger("edenvirt.backend")

_children: list[subprocess.Popen[bytes]] = []


def _reap() -> None:
    for child in list(_children):
        if child.poll() is not None:
            _children.remove(child)


def is_active(sock: Path) -> bool:
    """True se há um switch atendendo neste socket."""
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    probe.settimeout(1.0)
    try:
        probe.connect(str(sock))
    except OSError:
        return False
    finally:
        probe.close()
    return True


def network_active(net_root: Path, network: str) -> bool:
    return is_active(switch_sock(net_root, network))


def switch_command(sock: Path) -> list[str]:
    """Linha de comando do switch. O -P impede importar um pacote plantado na pasta atual."""
    return [sys.executable, "-P", "-m", "edenvirt.backend.switch", "--socket", str(sock)]


def ensure(net_root: Path, network: str, *, wait: float = 5.0) -> None:
    """Garante o switch da rede. Idempotente."""
    _reap()
    sock = switch_sock(net_root, network)
    if is_active(sock):
        return
    directory = switch_dir(net_root, network)
    for parent in (directory.parent, directory):
        parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        current().restrict_dir(parent)
    log_file = directory / "switch.log"
    fd = os.open(log_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            proc = current().spawn_detached(
                switch_command(sock),
                output=handle,
            )
    except OSError as exc:
        raise BackendError(f"não foi possível iniciar o switch da rede '{network}': {exc}") from exc
    _children.append(proc)
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if is_active(sock):
            log.info("switch da rede interna %s ativo", network)
            return
        if proc.poll() is not None:
            break
        time.sleep(0.1)
    tail = ""
    try:
        tail = log_file.read_text(encoding="utf-8", errors="replace")[-500:].strip()
    except OSError:
        pass
    raise BackendError(f"o switch da rede '{network}' não iniciou" + (f": {tail}" if tail else ""))
