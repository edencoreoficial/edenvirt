"""Partes da plataforma Windows que não dependem do Windows para serem testadas.

O que fala com a API do sistema (ACL, WHPX, linha de comando de processo, pipes de verdade)
é validado no Windows pelo roteiro docs/roteiro-teste-windows-1.2.md.
"""

from __future__ import annotations

import ctypes
import os
import socket
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from edenvirt import platforms
from edenvirt.backend.layout import VMRuntime
from edenvirt.backend.qemu import BackendSettings, OVMFFiles, build_command
from edenvirt.core.errors import EdenVirtError
from edenvirt.core.models import VMConfig
from edenvirt.platforms import windows as win_mod
from edenvirt.platforms.windows import WindowsPlatform


@pytest.fixture
def win():
    return WindowsPlatform()


def test_no_unix_only_capabilities(win):
    assert win.capabilities == frozenset()
    assert win.sandbox_option() is None
    assert win.max_channel_path() == 100
    assert win.default_accel() == "whpx"
    assert win.user_id() == -1


def test_folders_under_localappdata(win, monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root = tmp_path / "edenvirt"
    assert win.config_dir() == root / "config"
    assert win.data_dir() == root / "data"
    assert win.state_dir() == root / "state"
    assert win.runtime_dir() == root / "run"


def test_folders_refuse_without_localappdata(win, monkeypatch):
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    with pytest.raises(EdenVirtError):
        win.config_dir()
    monkeypatch.setenv("LOCALAPPDATA", "relativo")
    with pytest.raises(EdenVirtError):
        win.runtime_dir()


def test_channel_paths_are_sockets_inside_run_dir(win, tmp_path):
    qmp = win.channel_path(tmp_path, "qmp", "vm1")
    assert qmp == tmp_path / "qmp.sock"
    assert win.channel_path(tmp_path, "serial", "vm1") == tmp_path / "serial.sock"
    assert win.channel_path(tmp_path, "spice", "vm1") == tmp_path / "spice.sock"


def test_qemu_channel_args(win, tmp_path):
    qmp = win.channel_path(tmp_path, "qmp", "vm1")
    serial = win.channel_path(tmp_path, "serial", "vm1")
    assert win.qmp_args(qmp) == [
        "-chardev",
        f"socket,id=qmp0,path={qmp},server=on,wait=off",
        "-object",
        "monitor-qmp,id=mon0,chardev=qmp0",
    ]
    assert win.serial_args(serial) == [
        "-chardev",
        f"socket,id=serial0,path={serial},server=on,wait=off",
        "-serial",
        "chardev:serial0",
    ]
    assert "pipe" not in " ".join(win.qmp_args(qmp) + win.serial_args(serial))
    assert win.display_args(tmp_path / "x") == []
    assert win.display_mode() == "gtk,window-close=off"
    assert win.rng_args()[1] == "rng-builtin,id=rng0"


def test_qemu_channel_args_double_commas_in_path(win):
    path = Path("C:/Users/a,b/run/vm1/qmp.sock")
    assert "path=C:/Users/a,,b/run/vm1/qmp.sock," in win.qmp_args(path)[1]


def test_privilege_is_called_administrator_in_messages(win):
    assert win.privileged_name() == "administrador"


def test_gui_has_a_screen_without_linux_display_variables(win, monkeypatch):
    for var in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM"):
        monkeypatch.delenv(var, raising=False)
    assert win.has_graphical_session() is True


def test_cpu_model_can_be_overridden_for_diagnosis(win, monkeypatch):
    monkeypatch.setenv("EDENVIRT_CPU", "host,-xsave")
    assert win.cpu_model("whpx") == "host,-xsave"
    monkeypatch.setenv("EDENVIRT_CPU", "qemu64")
    assert win.cpu_model("tcg") == "qemu64"


@pytest.mark.parametrize("bad", ["host; calc", "max -smp 9", "a" * 65, "host|x", "$(x)"])
def test_cpu_model_override_rejects_unsafe_values(win, monkeypatch, bad):
    monkeypatch.setenv("EDENVIRT_CPU", bad)
    with pytest.raises(EdenVirtError, match="EDENVIRT_CPU inválido"):
        win.cpu_model("whpx")


def test_cpu_model(win):
    assert win.cpu_model("whpx") == "host"
    assert win.cpu_model("tcg") == "max"


def test_firmware_pair_from_override(win, monkeypatch, tmp_path):
    monkeypatch.setenv("EDENVIRT_FIRMWARE_DIR", str(tmp_path))
    first = win.ovmf_candidates()[0]
    assert first == (str(tmp_path / "OVMF_CODE_4M.fd"), str(tmp_path / "OVMF_VARS_4M.fd"))


def test_qemu_binary_override_and_fallback(win, monkeypatch, tmp_path):
    monkeypatch.setenv("EDENVIRT_QEMU", r"D:\qemu\qemu-system-x86_64.exe")
    assert win.qemu_binary() == r"D:\qemu\qemu-system-x86_64.exe"
    monkeypatch.delenv("EDENVIRT_QEMU")
    monkeypatch.setenv("PATH", str(tmp_path))
    for var in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        monkeypatch.setenv(var, str(tmp_path / "nada"))
    assert win.qemu_binary() == str(tmp_path / "nada" / "qemu" / "qemu-system-x86_64.exe")


def test_qemu_binary_found_in_program_files(win, monkeypatch, tmp_path):
    (tmp_path / "qemu").mkdir()
    exe = tmp_path / "qemu" / "qemu-system-x86_64.exe"
    exe.write_text("")
    monkeypatch.delenv("EDENVIRT_QEMU", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path / "vazio"))
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    assert win.qemu_binary() == str(exe)


def test_peer_is_self_accepts_loopback_only(win):
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    client = socket.create_connection(server.getsockname())
    conn, _ = server.accept()
    try:
        assert win.peer_is_self(conn) is True
    finally:
        conn.close()
        client.close()
        server.close()
    a, b = socket.socketpair()  # sem endereço IP: não dá para identificar, então recusa
    try:
        assert win.peer_is_self(a) is False
    finally:
        a.close()
        b.close()
    closed = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    closed.close()
    assert win.peer_is_self(closed) is False


def test_channel_exists_and_remove_use_the_socket_file(win, tmp_path):
    path = win.channel_path(tmp_path, "qmp", "vm1")
    assert not win.channel_exists(path)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    try:
        assert win.channel_exists(path)
    finally:
        server.close()
    win.remove_channel(path)
    win.remove_channel(path)  # apagar de novo não falha
    assert not win.channel_exists(path)


class _FakeWinsock:
    """Winsock de mentira: usa sockets AF_UNIX reais do Linux, como o Windows usa os dele."""

    def __init__(self, connect_error: int = 0, invalid: bool = False) -> None:
        self.connect_error = connect_error
        self.invalid = invalid
        self.closed: list[int] = []

    def socket(self, family, kind, proto):
        assert family == 1  # AF_UNIX
        if self.invalid:
            return ctypes.c_size_t(-1).value
        return socket.socket(socket.AF_UNIX, kind).detach()

    def connect(self, handle, addr_ref, size):
        if self.connect_error:
            return -1
        sock = socket.socket(fileno=handle)
        try:
            sock.connect(addr_ref._obj.sun_path.decode())
        finally:
            sock.detach()
        return 0

    def closesocket(self, handle):
        self.closed.append(handle)
        os.close(handle)
        return 0


@pytest.fixture
def winsock(monkeypatch):
    fake = _FakeWinsock()
    monkeypatch.setattr(win_mod, "_winapi", lambda: SimpleNamespace(ws2_32=fake))
    monkeypatch.setattr(ctypes, "get_last_error", lambda: fake.connect_error, raising=False)
    monkeypatch.setattr(ctypes, "WinError", lambda code: OSError(code, "winsock"), raising=False)
    return fake


def _serve_greeting(path: Path, connections: int) -> tuple[socket.socket, threading.Thread]:
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    server.listen(connections)

    def serve() -> None:
        for _ in range(connections):
            conn, _addr = server.accept()
            conn.sendall(b'{"QMP": {}}\n')
            conn.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    return server, thread


def test_channel_reconnects_many_times(win, winsock, tmp_path):
    """O pipe do QEMU aceitava uma conexão só (achado no Windows 11); o socket aceita várias."""
    path = win.channel_path(tmp_path, "qmp", "vm1")
    server, thread = _serve_greeting(path, 3)
    try:
        for _ in range(3):
            channel = win.connect_channel(path, 2.0)
            try:
                assert channel.readline(1024) == b'{"QMP": {}}\n'
            finally:
                channel.close()
    finally:
        thread.join(2)
        server.close()


def test_connect_channel_times_out_instead_of_blocking(win, winsock, tmp_path):
    path = win.channel_path(tmp_path, "qmp", "vm1")
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    server.listen(1)  # aceita na fila, mas ninguém escreve: o greeting nunca chega
    try:
        channel = win.connect_channel(path, 0.2)
        try:
            with pytest.raises(TimeoutError):
                channel.readline(1024)
        finally:
            channel.close()
    finally:
        server.close()


def test_connect_failure_closes_the_handle_and_raises_oserror(win, winsock, tmp_path):
    winsock.connect_error = 10061  # WSAECONNREFUSED: o arquivo existe, o QEMU ainda não ouve
    with pytest.raises(OSError) as info:
        win.connect_channel(win.channel_path(tmp_path, "qmp", "vm1"), 0.5)
    assert info.value.errno == 10061
    assert len(winsock.closed) == 1  # o handle não vaza


def test_invalid_socket_handle_raises_oserror(win, winsock, tmp_path):
    winsock.invalid = True
    winsock.connect_error = 10047
    with pytest.raises(OSError):
        win.connect_channel(win.channel_path(tmp_path, "qmp", "vm1"), 0.5)


def test_socket_path_too_long_is_refused_before_touching_winsock(win, winsock, tmp_path):
    long_path = tmp_path / ("x" * 120) / "qmp.sock"
    with pytest.raises(OSError, match="longo demais"):
        win.connect_channel(long_path, 0.5)
    assert winsock.closed == []


def _vm(disk: Path, os_type: str = "linux", uefi: bool = True) -> VMConfig:
    return VMConfig.from_dict(
        {
            "name": "vm1",
            "os_type": os_type,
            "memory_mb": 2048,
            "cpus": 2,
            "uefi": uefi,
            "disk": {"path": str(disk), "size_gb": 20, "format": "qcow2"},
            "network": {"mode": "nat", "mac": "52:54:00:aa:bb:01"},
        }
    )


@pytest.mark.parametrize("os_type", ["linux", "windows", "other"])
def test_build_command_for_windows_host(win, tmp_path, os_type):
    with platforms.use(win):
        rt = VMRuntime.for_vm("vm1", runtime_root=tmp_path / "run", data_root=tmp_path / "data")
        ovmf = OVMFFiles(code=Path("C:/fw/OVMF_CODE_4M.fd"), vars_template=Path("C:/fw/V.fd"))
        cmd = build_command(
            _vm(tmp_path / "disk.qcow2", os_type),
            rt,
            BackendSettings(qemu_binary="q.exe", accel="whpx", ovmf=ovmf),
        )
    joined = " ".join(cmd)
    assert "-sandbox" not in cmd
    assert "-spice" not in cmd
    assert "spicevmc" not in joined and "virtio-serial-pci" not in joined
    assert "/dev/urandom" not in joined
    assert f"socket,id=qmp0,path={rt.qmp_sock},server=on,wait=off" in joined
    assert f"socket,id=serial0,path={rt.serial_sock},server=on,wait=off" in joined
    assert "pipe" not in joined
    assert cmd[cmd.index("-display") + 1] == "gtk,window-close=off"
    assert "q35,accel=whpx" in joined
    assert cmd[cmd.index("-cpu") + 1] == "host"
    assert "-qmp" not in cmd and "unix:" not in joined
    assert cmd[cmd.index("-pidfile") + 1].endswith("qemu.pid")


def test_unsupported_system_message(monkeypatch):
    monkeypatch.setattr(platforms, "_current", None)
    monkeypatch.setattr(platforms.sys, "platform", "darwin")
    with pytest.raises(EdenVirtError, match="Windows 10 e 11"):
        platforms.current()


def test_daemon_command_and_qemu_img(win, monkeypatch, tmp_path):
    assert win.daemon_command()[-2:] == ["-m", "edenvirt.daemon"]
    monkeypatch.setattr(win_mod.sys, "frozen", True, raising=False)
    monkeypatch.setattr(win_mod.sys, "executable", str(tmp_path / "edenvirt.exe"))
    assert win.daemon_command() == [str(tmp_path / "edenvirtd.exe")]
    monkeypatch.undo()
    (tmp_path / "qemu-system-x86_64.exe").write_text("")
    (tmp_path / "qemu-img.exe").write_text("")
    monkeypatch.setenv("EDENVIRT_QEMU", str(tmp_path / "qemu-system-x86_64.exe"))
    monkeypatch.delenv("EDENVIRT_QEMU_IMG", raising=False)
    assert win.qemu_img_binary() == str(tmp_path / "qemu-img.exe")
    monkeypatch.setenv("EDENVIRT_QEMU_IMG", "x.exe")
    assert win.qemu_img_binary() == "x.exe"
    assert "winget" in win.qemu_install_hint()


def test_cli_graphic_console_explains_qemu_window_on_windows(win, monkeypatch):
    import argparse

    from edenvirt.cli.main import cmd_console

    class FakeClient:
        def call(self, method, params=None):
            return {"serial": "x", "spice": "y"}

    args = argparse.Namespace(name="vm1", serial=False, escape="ctrl-q")
    with platforms.use(win), pytest.raises(EdenVirtError, match="janela do próprio QEMU"):
        cmd_console(FakeClient(), args)


class _FakeFunc:
    argtypes = None
    restype = None


class _FakeDLL:
    def __init__(self, *_a, **_k) -> None:
        self._funcs: dict[str, _FakeFunc] = {}

    def __getattr__(self, name: str) -> _FakeFunc:
        if name.startswith("_"):
            raise AttributeError(name)
        return self._funcs.setdefault(name, _FakeFunc())


def test_every_windows_api_function_has_declared_types(monkeypatch):
    """Sem argtypes, handle de 64 bits estoura no ctypes (OverflowError visto no Windows 11)."""
    import ctypes
    from ctypes import wintypes

    monkeypatch.setattr(ctypes, "WinDLL", _FakeDLL, raising=False)
    api = win_mod._winapi.__wrapped__()
    used = {
        "kernel32": [
            "GetCurrentProcess",
            "CloseHandle",
            "LocalFree",
            "OpenProcess",
            "GetStdHandle",
            "GetConsoleMode",
            "SetConsoleMode",
            "GlobalMemoryStatusEx",
        ],
        "advapi32": [
            "OpenProcessToken",
            "GetTokenInformation",
            "ConvertSidToStringSidW",
            "GetNamedSecurityInfoW",
        ],
        "ntdll": ["NtQueryInformationProcess"],
        "ws2_32": ["socket", "connect", "closesocket"],
    }
    for dll, names in used.items():
        for name in names:
            func = getattr(getattr(api, dll), name)
            assert func.argtypes is not None, f"{dll}.{name} sem argtypes"
            assert func.restype is not None or name == "GetCurrentProcess", name
    assert api.advapi32.OpenProcessToken.argtypes[0] is wintypes.HANDLE
    assert api.kernel32.GetCurrentProcess.restype is wintypes.HANDLE
    # todo handle passado ao Windows é declarado como HANDLE, nunca como int de 32 bits
    assert api.kernel32.CloseHandle.argtypes == [wintypes.HANDLE]
    assert api.ntdll.NtQueryInformationProcess.argtypes[0] is wintypes.HANDLE
    # SOCKET tem o tamanho de um ponteiro: com int de 32 bits o handle estouraria
    assert api.ws2_32.socket.restype is ctypes.c_size_t
    assert api.ws2_32.connect.argtypes[0] is ctypes.c_size_t
    assert api.ws2_32.closesocket.argtypes == [ctypes.c_size_t]


def test_spawn_detached_hides_console_and_leaves_parent_group(win, monkeypatch):
    """DETACHED_PROCESS abria uma janela de console visível (o python do venv é um lançador)."""
    seen: dict = {}

    def fake_popen(cmd, **kwargs):
        seen.update(kwargs)
        return object()

    monkeypatch.setattr(win_mod.subprocess, "Popen", fake_popen)
    win.spawn_detached(["x.exe"])
    flags = seen["creationflags"]
    assert flags & 0x08000000  # CREATE_NO_WINDOW
    assert flags & 0x00000200  # CREATE_NEW_PROCESS_GROUP
    assert not flags & 0x00000008  # sem DETACHED_PROCESS


def test_restrict_resets_then_removes_inheritance_then_grants_only_user(win, monkeypatch, tmp_path):
    """Achado no Windows 11: /inheritance:r sozinho deixava as ACEs explícitas do Python."""
    calls: list[list[str]] = []

    class Done:
        returncode = 0

    monkeypatch.setattr(win_mod, "_current_sid", lambda: "S-1-5-21-1-2-3-1001")
    monkeypatch.setattr(win_mod, "_system_tool", lambda _n: "icacls.exe")
    monkeypatch.setattr(win_mod.subprocess, "run", lambda cmd, **_k: calls.append(cmd) or Done())
    win.restrict_dir(tmp_path)
    assert [c[2] for c in calls] == ["/reset", "/inheritance:r", "/grant:r"]
    assert calls[2][3] == "*S-1-5-21-1-2-3-1001:(OI)(CI)F"
    calls.clear()
    win.restrict_file(tmp_path / "f")
    assert calls[2][3] == "*S-1-5-21-1-2-3-1001:F"


def test_restrict_fails_closed_when_any_step_fails(win, monkeypatch, tmp_path):
    class Done:
        def __init__(self, code):
            self.returncode = code

    answers = iter([Done(0), Done(5), Done(0)])
    monkeypatch.setattr(win_mod, "_current_sid", lambda: "S-1-5-21-1-2-3-1001")
    monkeypatch.setattr(win_mod, "_system_tool", lambda _n: "icacls.exe")
    monkeypatch.setattr(win_mod.subprocess, "run", lambda *_a, **_k: next(answers))
    with pytest.raises(EdenVirtError, match="restringir"):
        win.restrict_dir(tmp_path)
