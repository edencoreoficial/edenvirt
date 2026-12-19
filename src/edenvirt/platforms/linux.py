"""Implementação de Linux (Debian e Ubuntu como referência) da interface Platform.

Segurança por Design
- Privilégios: nenhum. Tudo roda como o usuário comum. Só o `edenvirt-net` (script à
  parte) usa root.
- Arquivos sensíveis: trava e socket do daemon em XDG_RUNTIME_DIR (700), pidfile das VMs.
- Mitigação: a identificação do cliente usa SO_PEERCRED e recusa se não conseguir ler as
  credenciais; a pasta de runtime nunca cai para /tmp; o pidfile só vale se o PID ainda
  é o QEMU esperado (confere /proc/<pid>/cmdline), para nunca agir sobre um PID
  reaproveitado por outro processo.

Este é o único módulo que pode usar fcntl, SO_PEERCRED, /proc, /dev/kvm, os.getuid e os.chmod.
"""

from __future__ import annotations

import fcntl
import os
import socket
import struct
import subprocess
from pathlib import Path
from typing import IO

from ..core.errors import BackendError, EdenVirtError
from .base import CAP_HOSTONLY, CAP_SANDBOX, CAP_TAP, InstanceLockedError

APP_NAME = "edenvirt"

_SANDBOX = "on,obsolete=deny,elevateprivileges=deny,resourcecontrol=deny,spawn=deny"

_OVMF_CANDIDATES = (
    ("/usr/share/OVMF/OVMF_CODE_4M.fd", "/usr/share/OVMF/OVMF_VARS_4M.fd"),
    ("/usr/share/OVMF/OVMF_CODE.fd", "/usr/share/OVMF/OVMF_VARS.fd"),
    ("/usr/share/edk2/ovmf/OVMF_CODE.fd", "/usr/share/edk2/ovmf/OVMF_VARS.fd"),
)


def _xdg(var: str, default: Path) -> Path:
    value = os.environ.get(var, "")
    base = Path(value) if value and Path(value).is_absolute() else default
    return base / APP_NAME


class LinuxPlatform:
    name = "linux"
    capabilities = frozenset({CAP_SANDBOX, CAP_TAP, CAP_HOSTONLY})

    def supports(self, capability: str) -> bool:
        return capability in self.capabilities

    # -- pastas ---------------------------------------------------------------
    def config_dir(self) -> Path:
        return _xdg("XDG_CONFIG_HOME", Path.home() / ".config")

    def data_dir(self) -> Path:
        return _xdg("XDG_DATA_HOME", Path.home() / ".local" / "share")

    def state_dir(self) -> Path:
        return _xdg("XDG_STATE_HOME", Path.home() / ".local" / "state")

    def runtime_dir(self) -> Path:
        value = os.environ.get("XDG_RUNTIME_DIR", "")
        if not value or not Path(value).is_absolute():
            raise EdenVirtError(
                "XDG_RUNTIME_DIR não definido. Faça login numa sessão normal "
                "(systemd-logind) ou defina a variável com um diretório modo 700."
            )
        return Path(value) / APP_NAME

    # -- identidade e acesso ---------------------------------------------------
    def user_id(self) -> int:
        return os.getuid()

    def is_privileged(self) -> bool:
        return os.getuid() == 0

    def peer_is_self(self, conn: socket.socket) -> bool:
        try:
            creds = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
            _pid, uid, _gid = struct.unpack("3i", creds)
        except (OSError, AttributeError, struct.error):
            return False
        return uid == os.getuid()

    def owned_by_self(self, path: Path) -> bool:
        return Path(path).lstat().st_uid == os.getuid()

    def acquire_instance_lock(self, path: Path) -> IO[str]:
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        handle = os.fdopen(fd, "r+")
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            handle.close()
            raise InstanceLockedError(str(path)) from exc
        return handle

    def restrict_dir(self, path: Path) -> None:
        os.chmod(path, 0o700)

    def restrict_file(self, path: Path) -> None:
        os.chmod(path, 0o600)

    # -- processos -------------------------------------------------------------
    def process_matches(self, pid: int, marker: str) -> bool:
        try:
            cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()
        except OSError:
            return False
        return marker.encode() in cmdline

    def spawn_detached(
        self, cmd: list[str], *, output: int | IO[bytes] | None = None
    ) -> subprocess.Popen[bytes]:
        sink = subprocess.DEVNULL if output is None else output
        return subprocess.Popen(  # noqa: S603
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=sink,
            stderr=sink,
            start_new_session=True,
        )

    # -- computador e QEMU -----------------------------------------------------
    def host_resources(self) -> tuple[int, int]:
        try:
            memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // (1024 * 1024)
        except (ValueError, OSError, AttributeError):
            memory = 0
        return int(memory), os.cpu_count() or 0

    def qemu_binary(self) -> str:
        return "qemu-system-x86_64"

    def default_accel(self) -> str:
        return "kvm"

    def check_accel(self, accel: str) -> None:
        if accel == "kvm" and not os.access("/dev/kvm", os.R_OK | os.W_OK):
            raise BackendError(
                "sem acesso a /dev/kvm: confirme que a virtualização está ativa na BIOS "
                "e que seu usuário está no grupo 'kvm' (depois, saia e entre na sessão)"
            )

    def ovmf_candidates(self) -> tuple[tuple[str, str], ...]:
        return _OVMF_CANDIDATES

    def sandbox_option(self) -> str | None:
        return _SANDBOX
