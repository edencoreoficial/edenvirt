"""Implementação de Windows 10 e 11 (x64) da interface Platform.

Segurança por Design
- Privilégios: nenhum. O EdenVirt recusa rodar como administrador (`is_privileged`); o QEMU
  roda com o token comum do usuário. Isso substitui o sandbox seccomp, que o Windows não tem.
- Arquivos sensíveis: pasta de runtime (pidfile, logs e os sockets do QMP e do serial, que
  dão controle total da VM) e o arquivo de endpoint do daemon com o token (ver daemon).
- Mitigação: pastas e arquivos sensíveis recebem uma ACL só do usuário atual, sem herança
  (`icacls`); os sockets do QMP e do serial ficam dentro da pasta de runtime restrita, então
  outro usuário não chega até eles; o pidfile só vale se o processo ainda é o QEMU esperado
  (a linha de comando é lida da própria memória do processo). Toda leitura de canal tem
  timeout. Se o dono de um arquivo não pode ser determinado, o resultado é negativo.

As chamadas ao Windows (ctypes, msvcrt) ficam dentro das funções, para este módulo poder ser
importado e testado em outros sistemas; só rodam de verdade no Windows. Este é, com
`linux.py`, o único módulo que pode falar com o sistema.
"""

from __future__ import annotations

import functools
import os
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import IO, Any

from ..core.errors import BackendError, EdenVirtError
from . import windows_bridge
from .base import CAP_BRIDGE, Channel, InstanceLockedError
from .channel import SocketChannel, esc
from .search import find_program

APP_NAME = "edenvirt"

_CREATE_NO_WINDOW = 0x08000000
_CREATE_NEW_PROCESS_GROUP = 0x00000200
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_PROCESS_COMMAND_LINE_INFORMATION = 60
_STATUS_INFO_LENGTH_MISMATCH = 0xC0000004
_TOKEN_QUERY = 0x0008
_TOKEN_USER = 1
_SE_FILE_OBJECT = 1
_OWNER_SECURITY_INFORMATION = 0x1
_CPU_MODEL_RE = re.compile(r"[A-Za-z0-9_.,=+-]{1,64}")
_STD_OUTPUT_HANDLE = 0xFFFFFFF5  # -11 como DWORD
_AF_UNIX = 1
_UNIX_PATH_MAX = 108  # tamanho de sun_path no Windows
_MAX_SOCKET_PATH = 100  # mesma folga do Linux

_QEMU_NAMES = ("qemu-system-x86_64.exe",)
_FIRMWARE_CODE = "OVMF_CODE_4M.fd"
_FIRMWARE_VARS = "OVMF_VARS_4M.fd"

_ESC_TO_ANSI = {"H": "\x1b[A", "P": "\x1b[B", "M": "\x1b[C", "K": "\x1b[D"}  # setas
_ESC_TO_ANSI.update({"G": "\x1b[H", "O": "\x1b[F", "S": "\x1b[3~", "I": "\x1b[5~", "Q": "\x1b[6~"})


def _local_root() -> Path:
    base = os.environ.get("LOCALAPPDATA", "")
    if not base or not Path(base).is_absolute():
        raise EdenVirtError(
            "LOCALAPPDATA não definido; abra uma sessão normal do Windows para usar o EdenVirt"
        )
    return Path(base) / APP_NAME


@functools.lru_cache(maxsize=1)
def _winapi() -> SimpleNamespace:
    """DLLs do Windows com tipos declarados.

    Sem `argtypes` o ctypes passa todo inteiro como `int` de 32 bits, e handles e ponteiros de
    64 bits estouram (OverflowError). Por isso toda função usada fica declarada aqui, num lugar só.
    """
    import ctypes
    from ctypes import wintypes

    void_p = ctypes.c_void_p
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    ntdll = ctypes.WinDLL("ntdll")
    ws2_32 = ctypes.WinDLL("ws2_32", use_last_error=True)

    def declare(func: Any, argtypes: list[Any], restype: Any) -> None:
        func.argtypes = argtypes
        func.restype = restype

    declare(kernel32.GetCurrentProcess, [], wintypes.HANDLE)
    declare(kernel32.CloseHandle, [wintypes.HANDLE], wintypes.BOOL)
    declare(kernel32.LocalFree, [void_p], void_p)
    declare(kernel32.OpenProcess, [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE)
    declare(kernel32.GetStdHandle, [wintypes.DWORD], wintypes.HANDLE)
    declare(
        kernel32.GetConsoleMode, [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL
    )
    declare(kernel32.SetConsoleMode, [wintypes.HANDLE, wintypes.DWORD], wintypes.BOOL)
    declare(kernel32.GlobalMemoryStatusEx, [void_p], wintypes.BOOL)
    declare(
        advapi32.OpenProcessToken,
        [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)],
        wintypes.BOOL,
    )
    declare(
        advapi32.GetTokenInformation,
        [wintypes.HANDLE, ctypes.c_int, void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)],
        wintypes.BOOL,
    )
    declare(
        advapi32.ConvertSidToStringSidW, [void_p, ctypes.POINTER(wintypes.LPWSTR)], wintypes.BOOL
    )
    declare(
        advapi32.GetNamedSecurityInfoW,
        [
            wintypes.LPCWSTR,
            ctypes.c_int,
            wintypes.DWORD,
            ctypes.POINTER(void_p),
            void_p,
            void_p,
            void_p,
            ctypes.POINTER(void_p),
        ],
        wintypes.DWORD,
    )
    declare(
        ntdll.NtQueryInformationProcess,
        [wintypes.HANDLE, ctypes.c_int, void_p, wintypes.ULONG, ctypes.POINTER(wintypes.ULONG)],
        ctypes.c_long,
    )
    # SOCKET é um inteiro do tamanho de um ponteiro (64 bits), nunca um int de 32 bits
    declare(ws2_32.socket, [ctypes.c_int, ctypes.c_int, ctypes.c_int], ctypes.c_size_t)
    declare(ws2_32.connect, [ctypes.c_size_t, void_p, ctypes.c_int], ctypes.c_int)
    declare(ws2_32.closesocket, [ctypes.c_size_t], ctypes.c_int)
    return SimpleNamespace(kernel32=kernel32, advapi32=advapi32, ntdll=ntdll, ws2_32=ws2_32)


def _current_sid() -> str:
    """SID (texto) do usuário atual. Levanta EdenVirtError se não conseguir."""
    import ctypes
    from ctypes import wintypes

    api = _winapi()
    fail = "não foi possível identificar o usuário do Windows"
    token = wintypes.HANDLE()
    if not api.advapi32.OpenProcessToken(
        api.kernel32.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(token)
    ):
        raise EdenVirtError(fail)
    try:
        size = wintypes.DWORD()
        api.advapi32.GetTokenInformation(token, _TOKEN_USER, None, 0, ctypes.byref(size))
        buf = ctypes.create_string_buffer(size.value)
        if not api.advapi32.GetTokenInformation(token, _TOKEN_USER, buf, size, ctypes.byref(size)):
            raise EdenVirtError(fail)
        psid = ctypes.c_void_p.from_buffer_copy(buf, 0)
        text = wintypes.LPWSTR()
        if not api.advapi32.ConvertSidToStringSidW(psid, ctypes.byref(text)):
            raise EdenVirtError(fail)
        try:
            return str(text.value)
        finally:
            api.kernel32.LocalFree(ctypes.cast(text, ctypes.c_void_p))
    finally:
        api.kernel32.CloseHandle(token)


def _unix_socket(path: str, timeout: float) -> socket.socket:
    """Socket AF_UNIX conectado em `path`, com `timeout` em toda operação.

    O Windows 10 e 11 e o QEMU suportam AF_UNIX, mas o módulo `socket` do Python não expõe a
    família no Windows (o `connect` responde "bad family"). Por isso o socket é criado e
    conectado pelo Winsock e entregue ao Python, que cuida do resto. O named pipe do QEMU
    não serve: ele aceita uma conexão só, e depois da primeira ficaria ocupado para sempre.
    """
    import ctypes

    raw = os.fsencode(path)
    if len(raw) >= _UNIX_PATH_MAX:
        raise OSError(f"caminho do socket longo demais para o Windows: {path}")

    class _SockAddrUn(ctypes.Structure):
        _fields_ = [  # noqa: RUF012
            ("sun_family", ctypes.c_ushort),
            ("sun_path", ctypes.c_char * _UNIX_PATH_MAX),
        ]

    ws2_32 = _winapi().ws2_32
    invalid = ctypes.c_size_t(-1).value
    handle = ws2_32.socket(_AF_UNIX, socket.SOCK_STREAM, 0)
    if handle == invalid:
        raise ctypes.WinError(ctypes.get_last_error())  # type: ignore[attr-defined,unused-ignore]
    addr = _SockAddrUn(_AF_UNIX, raw)
    if ws2_32.connect(handle, ctypes.byref(addr), ctypes.sizeof(addr)) != 0:
        error = ctypes.get_last_error()  # type: ignore[attr-defined,unused-ignore]
        ws2_32.closesocket(handle)
        raise ctypes.WinError(error)  # type: ignore[attr-defined,unused-ignore]
    try:
        sock = socket.socket(fileno=handle)
    except OSError:
        ws2_32.closesocket(handle)
        raise
    sock.settimeout(timeout)
    return sock


def _system_tool(name: str) -> str | None:
    """Ferramenta do Windows, sempre de System32 (nunca pela busca no PATH)."""
    path = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / name
    return str(path) if path.is_file() else None


def _default_qemu_dir() -> Path:
    return Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "qemu"


class WindowsPlatform:
    name = "windows"

    @property
    def capabilities(self) -> frozenset[str]:
        # Sem sandbox, tap, host-only, SPICE e rede interna. A ponte só existe quando o
        # EdenVirt foi instalado para todos os usuários (o configurador está em Program Files).
        return frozenset({CAP_BRIDGE}) if windows_bridge.configurator() else frozenset()

    def supports(self, capability: str) -> bool:
        return capability in self.capabilities

    # -- pastas ---------------------------------------------------------------
    def config_dir(self) -> Path:
        return _local_root() / "config"

    def data_dir(self) -> Path:
        return _local_root() / "data"

    def state_dir(self) -> Path:
        return _local_root() / "state"

    def runtime_dir(self) -> Path:
        return _local_root() / "run"

    # -- identidade e acesso ---------------------------------------------------
    def user_id(self) -> int:
        return -1  # o Windows não tem UID; só o código de rede do Linux usa este valor

    def is_privileged(self) -> bool:
        import ctypes

        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())  # type: ignore[attr-defined,unused-ignore]
        except (AttributeError, OSError):
            return True  # na dúvida, recusa

    def privileged_name(self) -> str:
        return "administrador"

    def peer_is_self(self, conn: socket.socket) -> bool:
        """Só conexões vindas do próprio computador (127.0.0.1). A identidade vem do token."""
        try:
            host = conn.getpeername()[0]
        except (OSError, IndexError):
            return False
        return host == "127.0.0.1"

    def owned_by_self(self, path: Path) -> bool:
        import ctypes
        from ctypes import wintypes

        Path(path).lstat()  # FileNotFoundError se não existir
        api = _winapi()
        owner = ctypes.c_void_p()
        descriptor = ctypes.c_void_p()
        status = api.advapi32.GetNamedSecurityInfoW(
            str(path),
            _SE_FILE_OBJECT,
            _OWNER_SECURITY_INFORMATION,
            ctypes.byref(owner),
            None,
            None,
            None,
            ctypes.byref(descriptor),
        )
        if status != 0:
            return False
        try:
            text = wintypes.LPWSTR()
            if not api.advapi32.ConvertSidToStringSidW(owner, ctypes.byref(text)):
                return False
            try:
                return str(text.value) == _current_sid()
            finally:
                api.kernel32.LocalFree(ctypes.cast(text, ctypes.c_void_p))
        finally:
            api.kernel32.LocalFree(descriptor)

    def acquire_instance_lock(self, path: Path) -> IO[str]:
        import msvcrt  # type: ignore[import-not-found,unused-ignore]

        handle = open(path, "a+")  # noqa: SIM115 - fica aberto enquanto a trava valer
        try:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)  # type: ignore[attr-defined,unused-ignore]
        except OSError as exc:
            handle.close()
            raise InstanceLockedError(str(path)) from exc
        return handle

    def _icacls(self, path: Path, grant: str) -> None:
        """Deixa só o usuário atual com acesso, apagando qualquer ACE explícita ou herdada.

        `/inheritance:r` sozinho só tira o que é herdado; as ACEs explícitas que o Python
        grava ao criar a pasta (SYSTEM, Administradores, Direitos do proprietário) ficariam.
        Por isso a ordem: zerar (`/reset`), cortar a herança, conceder só ao SID do usuário.
        """
        sid = _current_sid()
        icacls = _system_tool("icacls.exe")
        if icacls is None:
            raise EdenVirtError("icacls não encontrado; o Windows está incompleto")
        steps = (
            [icacls, str(path), "/reset"],
            [icacls, str(path), "/inheritance:r"],
            [icacls, str(path), "/grant:r", f"*{sid}:{grant}"],
        )
        for cmd in steps:
            result = subprocess.run(cmd, capture_output=True, check=False)  # noqa: S603
            if result.returncode != 0:
                raise EdenVirtError(f"não foi possível restringir o acesso a {path}")

    def restrict_dir(self, path: Path) -> None:
        self._icacls(path, "(OI)(CI)F")

    def restrict_file(self, path: Path) -> None:
        self._icacls(path, "F")

    # -- processos -------------------------------------------------------------
    def process_matches(self, pid: int, marker: str) -> bool:
        return marker.lower() in _process_command_line(pid).lower()

    def spawn_detached(
        self,
        cmd: list[str],
        *,
        output: int | IO[bytes] | None = None,
        pass_fds: tuple[int, ...] = (),
    ) -> subprocess.Popen[bytes]:
        if pass_fds:
            raise BackendError("descritores herdados não existem no Windows")
        sink = subprocess.DEVNULL if output is None else output
        return subprocess.Popen(  # noqa: S603
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=sink,
            stderr=sink,
            creationflags=_CREATE_NO_WINDOW | _CREATE_NEW_PROCESS_GROUP,
        )

    # -- computador e QEMU -----------------------------------------------------
    def host_resources(self) -> tuple[int, int]:
        import ctypes

        class _MemoryStatus(ctypes.Structure):
            _fields_ = [  # noqa: RUF012
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = _MemoryStatus()
        status.dwLength = ctypes.sizeof(_MemoryStatus)
        try:
            ok = _winapi().kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        except (AttributeError, OSError):
            ok = 0
        memory = int(status.ullTotalPhys // (1024 * 1024)) if ok else 0
        return memory, os.cpu_count() or 0

    def qemu_binary(self) -> str:
        override = os.environ.get("EDENVIRT_QEMU", "")
        if override:
            return override
        for name in _QEMU_NAMES:
            found = find_program(name)
            if found:
                return found
        for var in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
            base = os.environ.get(var, "")
            for name in _QEMU_NAMES:
                candidate = Path(base) / "qemu" / name if base else None
                if candidate is not None and candidate.is_file():
                    return str(candidate)
        # Caminho absoluto mesmo sem QEMU: um nome solto faria o Windows procurar na pasta
        # atual. O erro de "não encontrado" vem do runtime, com a ação corretiva.
        return str(_default_qemu_dir() / _QEMU_NAMES[0])

    def daemon_transport(self) -> str:
        return "tcp"

    def accelerators(self) -> tuple[str, ...]:
        return ("whpx", "tcg")

    def daemon_command(self) -> list[str]:
        if getattr(sys, "frozen", False):  # instalado: edenvirtd.exe fica ao lado dos outros
            return [str(Path(sys.executable).with_name("edenvirtd.exe"))]
        return [sys.executable, "-P", "-m", "edenvirt.daemon"]

    def qemu_img_binary(self) -> str:
        override = os.environ.get("EDENVIRT_QEMU_IMG", "")
        if override:
            return override
        sibling = Path(self.qemu_binary()).with_name("qemu-img.exe")
        if sibling.is_file():
            return str(sibling)
        return find_program("qemu-img.exe") or str(_default_qemu_dir() / "qemu-img.exe")

    def qemu_install_hint(self) -> str:
        return "instale o QEMU: winget install --id SoftwareFreedomConservancy.QEMU -e"

    def firmware_install_hint(self) -> str:
        return "reinstale o EdenVirt (o firmware UEFI acompanha o instalador)"

    def default_accel(self) -> str:
        return "whpx"

    def check_accel(self, accel: str) -> None:
        if accel == "whpx" and not _whp_present():
            raise BackendError(
                "a Plataforma do Hipervisor do Windows não está ligada. Em um PowerShell de "
                "administrador, rode: Enable-WindowsOptionalFeature -Online -FeatureName "
                "HypervisorPlatform -All, e reinicie o computador"
            )

    def firmware_dirs(self) -> list[Path]:
        dirs: list[Path] = []
        override = os.environ.get("EDENVIRT_FIRMWARE_DIR", "")
        if override:
            dirs.append(Path(override))
        bundle = getattr(sys, "_MEIPASS", "")
        if bundle:
            dirs.append(Path(bundle) / "firmware")
        dirs.append(Path(__file__).resolve().parent.parent / "firmware")
        return dirs

    def ovmf_candidates(self) -> tuple[tuple[str, str], ...]:
        """Par (código, variáveis) do firmware que acompanha o EdenVirt.

        O instalador do QEMU para Windows não traz o modelo de variáveis, e um arquivo em
        branco não inicializa o UEFI; por isso o EdenVirt leva o seu par validado.
        """
        return tuple(
            (str(base / _FIRMWARE_CODE), str(base / _FIRMWARE_VARS))
            for base in self.firmware_dirs()
        )

    def sandbox_option(self) -> str | None:
        return None

    # -- canais com o QEMU (QMP e serial) -----------------------------------------
    def channel_path(self, run_dir: Path, kind: str, vm: str) -> Path:
        return Path(run_dir) / f"{kind}.sock"

    def max_channel_path(self) -> int | None:
        return _MAX_SOCKET_PATH

    def connect_channel(self, path: Path, timeout: float) -> Channel:
        return SocketChannel(_unix_socket(str(path), timeout))

    def channel_exists(self, path: Path) -> bool:
        # lstat: o arquivo de um socket AF_UNIX é um ponto de reanálise que o stat comum
        # pode recusar abrir; aqui só importa se o arquivo existe.
        try:
            os.lstat(path)
        except FileNotFoundError:
            return False
        except OSError:
            return True
        return True

    def remove_channel(self, path: Path) -> None:
        try:
            Path(path).unlink()
        except FileNotFoundError:
            pass

    def qmp_args(self, path: Path) -> list[str]:
        return [
            "-chardev", f"socket,id=qmp0,path={esc(path)},server=on,wait=off",
            "-object", "monitor-qmp,id=mon0,chardev=qmp0",
        ]  # fmt: skip

    def serial_args(self, path: Path) -> list[str]:
        return [
            "-chardev", f"socket,id=serial0,path={esc(path)},server=on,wait=off",
            "-serial", "chardev:serial0",
        ]  # fmt: skip

    def display_args(self, spice_path: Path) -> list[str]:
        return []

    def has_graphical_session(self) -> bool:
        return True  # o Windows interativo sempre tem tela; sem tela não há usuário para a GUI

    def display_mode(self) -> str:
        return "gtk,window-close=off"  # fechar a janela não pode derrubar a VM

    def cpu_model(self, accel: str) -> str:
        override = os.environ.get("EDENVIRT_CPU", "").strip()
        if override:
            # Diagnóstico: o WHPX expõe a CPU de modos diferentes conforme o Windows e o
            # processador. O valor vira um único argumento do QEMU (sem shell), e só aceita
            # os caracteres de um modelo de CPU com opções, como "host,-xsave".
            if not _CPU_MODEL_RE.fullmatch(override):
                raise EdenVirtError(
                    f"EDENVIRT_CPU inválido: '{override}'. Use um modelo do QEMU, "
                    "por exemplo max, qemu64 ou host,-xsave"
                )
            return override
        return "host" if accel == "whpx" else "max"

    def rng_args(self) -> list[str]:
        return [
            "-object", "rng-builtin,id=rng0",
            "-device", "virtio-rng-pci,rng=rng0",
        ]  # fmt: skip

    def serial_console(self, serial_path: str, escape_code: int) -> int:
        return _serial_console(serial_path, escape_code)


def _whp_present() -> bool:
    """True se a Plataforma do Hipervisor do Windows está ligada e há hipervisor."""
    import ctypes

    try:
        dll = ctypes.WinDLL("WinHvPlatform")
    except (OSError, AttributeError):
        return False
    dll.WHvGetCapability.argtypes = [
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_uint32),
    ]
    dll.WHvGetCapability.restype = ctypes.c_long
    present = ctypes.c_int(0)
    written = ctypes.c_uint32(0)
    result = dll.WHvGetCapability(
        0, ctypes.byref(present), ctypes.sizeof(present), ctypes.byref(written)
    )
    return result == 0 and present.value != 0


def _process_command_line(pid: int) -> str:
    """Linha de comando do processo `pid` (do próprio usuário). Vazio se não for possível."""
    import ctypes
    from ctypes import wintypes

    try:
        api = _winapi()
    except (OSError, AttributeError):
        return ""
    kernel32, ntdll = api.kernel32, api.ntdll
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = 1024
        while size <= 1 << 20:
            buf = ctypes.create_string_buffer(size)
            needed = wintypes.ULONG(0)
            status = (
                ntdll.NtQueryInformationProcess(
                    handle, _PROCESS_COMMAND_LINE_INFORMATION, buf, size, ctypes.byref(needed)
                )
                & 0xFFFFFFFF
            )
            if status == 0:
                length = int.from_bytes(buf.raw[0:2], "little")
                pointer = int.from_bytes(buf.raw[8:16], "little")
                if not length or not pointer:
                    return ""
                return ctypes.wstring_at(pointer, length // 2)
            if status != _STATUS_INFO_LENGTH_MISMATCH:
                return ""
            size = max(size * 2, int(needed.value))
        return ""
    finally:
        kernel32.CloseHandle(handle)


def _serial_console(serial_path: str, escape_code: int) -> int:
    """Console serial no terminal do Windows: teclado direto para o socket, e o socket na tela."""
    import msvcrt  # type: ignore[import-not-found,unused-ignore]

    try:
        link = _unix_socket(serial_path, 5.0)
    except OSError as exc:
        raise EdenVirtError(f"não foi possível abrir o console serial: {exc}") from exc
    link.settimeout(0.5)  # a leitura acorda de tempos em tempos para ver se é hora de sair
    _enable_vt_output()
    stop = threading.Event()
    reason: list[str] = []  # por que o console encerrou; sempre dito ao usuário

    def finish(text: str) -> None:
        if not reason:
            reason.append(text)
        stop.set()

    def show() -> None:
        while not stop.is_set():
            try:
                data = link.recv(4096)
            except TimeoutError:
                continue
            except OSError as exc:
                finish(f"erro ao ler do console serial: {exc}")
                return
            if not data:
                finish("o QEMU fechou a conexão do console serial")
                return
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()

    while msvcrt.kbhit():  # type: ignore[attr-defined,unused-ignore]
        msvcrt.getwch()  # type: ignore[attr-defined,unused-ignore]  # descarta teclas do comando
    threading.Thread(target=show, daemon=True).start()
    try:
        while not stop.is_set():
            if not msvcrt.kbhit():  # type: ignore[attr-defined,unused-ignore]
                time.sleep(0.01)
                continue
            char = msvcrt.getwch()  # type: ignore[attr-defined,unused-ignore]
            if char in ("\x00", "\xe0"):
                char = _ESC_TO_ANSI.get(msvcrt.getwch(), "")  # type: ignore[attr-defined,unused-ignore]
            elif ord(char) == escape_code:
                finish("tecla de saída")
                break
            elif char == "\r":
                char = "\r"
            if char:
                link.sendall(char.encode("utf-8"))
    except OSError as exc:
        finish(f"erro ao escrever no console serial: {exc}")
    finally:
        stop.set()
        link.close()
    print(f"\n[console serial encerrado: {reason[0] if reason else 'desconhecido'}]")
    return 0


def _enable_vt_output() -> None:
    import ctypes
    from ctypes import wintypes

    try:
        kernel32 = _winapi().kernel32
        handle = kernel32.GetStdHandle(_STD_OUTPUT_HANDLE)
        mode = wintypes.DWORD()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except (OSError, AttributeError):
        pass
