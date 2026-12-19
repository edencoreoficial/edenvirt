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
import shutil
import socket
import struct
import subprocess
import sys
from pathlib import Path
from typing import IO

from ..core.errors import BackendError, EdenVirtError
from .base import (
    CAP_HOSTONLY,
    CAP_INTERNAL_NET,
    CAP_SANDBOX,
    CAP_SPICE,
    CAP_TAP,
    Channel,
    InstanceLockedError,
)

APP_NAME = "edenvirt"

_MAX_SOCKET_PATH = 100  # o kernel recusa caminho Unix acima de 107 bytes
_SANDBOX = "on,obsolete=deny,elevateprivileges=deny,resourcecontrol=deny,spawn=deny"

_OVMF_CANDIDATES = (
    ("/usr/share/OVMF/OVMF_CODE_4M.fd", "/usr/share/OVMF/OVMF_VARS_4M.fd"),
    ("/usr/share/OVMF/OVMF_CODE.fd", "/usr/share/OVMF/OVMF_VARS.fd"),
    ("/usr/share/edk2/ovmf/OVMF_CODE.fd", "/usr/share/edk2/ovmf/OVMF_VARS.fd"),
)


def _esc(path: Path | str) -> str:
    """Duplica vírgulas, como o QEMU exige em valores de opção."""
    return str(path).replace(",", ",,")


class _SocketChannel:
    """Canal QMP sobre socket Unix, com timeout em toda operação."""

    def __init__(self, sock: socket.socket) -> None:
        self._sock = sock
        self._file = sock.makefile("rwb")

    def readline(self, limit: int) -> bytes:
        return self._file.readline(limit)

    def write(self, data: bytes) -> None:
        self._file.write(data)

    def flush(self) -> None:
        self._file.flush()

    def close(self) -> None:
        for resource in (self._file, self._sock):
            try:
                resource.close()
            except OSError:
                pass


def _xdg(var: str, default: Path) -> Path:
    value = os.environ.get(var, "")
    base = Path(value) if value and Path(value).is_absolute() else default
    return base / APP_NAME


class LinuxPlatform:
    name = "linux"
    capabilities = frozenset({CAP_SANDBOX, CAP_TAP, CAP_HOSTONLY, CAP_SPICE, CAP_INTERNAL_NET})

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

    def daemon_command(self) -> list[str]:
        return [sys.executable, "-m", "edenvirt.daemon"]

    def qemu_img_binary(self) -> str:
        return "qemu-img"

    def qemu_install_hint(self) -> str:
        return "instale o pacote qemu-system-x86"

    def firmware_install_hint(self) -> str:
        return "instale o pacote 'ovmf'"

    def qemu_binary(self) -> str:
        return "qemu-system-x86_64"

    def daemon_transport(self) -> str:
        return "unix"

    def accelerators(self) -> tuple[str, ...]:
        return ("kvm", "tcg")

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

    # -- canais com o QEMU (QMP e serial) -----------------------------------------
    def channel_path(self, run_dir: Path, kind: str, vm: str) -> Path:
        return Path(run_dir) / f"{kind}.sock"

    def max_channel_path(self) -> int | None:
        return _MAX_SOCKET_PATH

    def connect_channel(self, path: Path, timeout: float) -> Channel:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            sock.connect(str(path))
        except OSError:
            sock.close()
            raise
        return _SocketChannel(sock)

    def channel_exists(self, path: Path) -> bool:
        return Path(path).exists()

    def remove_channel(self, path: Path) -> None:
        try:
            Path(path).unlink()
        except FileNotFoundError:
            pass

    def qmp_args(self, path: Path) -> list[str]:
        return ["-qmp", f"unix:{_esc(path)},server=on,wait=off"]

    def serial_args(self, path: Path) -> list[str]:
        return [
            "-chardev", f"socket,id=serial0,path={_esc(path)},server=on,wait=off",
            "-serial", "chardev:serial0",
        ]  # fmt: skip

    def display_args(self, spice_path: Path) -> list[str]:
        return ["-spice", f"unix=on,addr={_esc(spice_path)},disable-ticketing=on"]

    def display_mode(self) -> str:
        return "none"

    def cpu_model(self, accel: str) -> str:
        return "host" if accel == "kvm" else "max"

    def rng_args(self) -> list[str]:
        return [
            "-object", "rng-random,id=rng0,filename=/dev/urandom",
            "-device", "virtio-rng-pci,rng=rng0",
        ]  # fmt: skip

    def serial_console(self, serial_path: str, escape_code: int) -> int:
        socat = shutil.which("socat")
        if socat is None:
            raise EdenVirtError("socat não encontrado; instale com: sudo apt-get install socat")
        if any(c in serial_path for c in ",:"):
            raise EdenVirtError("o caminho do socket serial tem caractere que o socat não aceita")
        return subprocess.call(  # noqa: S603
            [socat, f"-,raw,echo=0,escape=0x{escape_code:02x}", f"UNIX-CONNECT:{serial_path}"]
        )
