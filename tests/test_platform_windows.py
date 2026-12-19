"""Partes da plataforma Windows que não dependem do Windows para serem testadas.

O que fala com a API do sistema (ACL, WHPX, linha de comando de processo, pipes de verdade)
é validado no Windows pelo roteiro docs/roteiro-teste-windows-1.2.md.
"""

from __future__ import annotations

import io
import os
import socket
import threading
from pathlib import Path

import pytest

from edenvirt import platforms
from edenvirt.backend.layout import VMRuntime
from edenvirt.backend.qemu import BackendSettings, OVMFFiles, build_command
from edenvirt.core.errors import EdenVirtError
from edenvirt.core.models import VMConfig
from edenvirt.platforms import windows as win_mod
from edenvirt.platforms.windows import WindowsPlatform

PIPE = "\\\\.\\pipe\\"


@pytest.fixture
def win(monkeypatch):
    monkeypatch.setattr(win_mod, "_user_tag", lambda: "abcd1234")
    return WindowsPlatform()


def test_no_unix_only_capabilities(win):
    assert win.capabilities == frozenset()
    assert win.sandbox_option() is None
    assert win.max_channel_path() is None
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


def test_pipe_names_per_user_and_vm(win, tmp_path):
    qmp = win.channel_path(tmp_path, "qmp", "vm1")
    assert str(qmp) == PIPE + "edenvirt-abcd1234-vm1-qmp"
    assert str(win.channel_path(tmp_path, "serial", "vm1")) != str(qmp)
    assert str(win.channel_path(tmp_path, "qmp", "vm2")) != str(qmp)


def test_qemu_channel_args(win, tmp_path):
    qmp = win.channel_path(tmp_path, "qmp", "vm1")
    serial = win.channel_path(tmp_path, "serial", "vm1")
    assert win.qmp_args(qmp) == [
        "-chardev",
        "pipe,id=qmp0,path=edenvirt-abcd1234-vm1-qmp",
        "-object",
        "monitor-qmp,id=mon0,chardev=qmp0",
    ]
    assert win.serial_args(serial) == [
        "-chardev",
        "pipe,id=serial0,path=edenvirt-abcd1234-vm1-serial",
        "-serial",
        "chardev:serial0",
    ]
    assert win.display_args(tmp_path / "x") == []
    assert win.display_mode() == "gtk,window-close=off"
    assert win.rng_args()[1] == "rng-builtin,id=rng0"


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
    assert win.qemu_binary() == "qemu-system-x86_64.exe"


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


def test_remove_channel_ignores_pipes_and_missing_files(win, tmp_path):
    win.remove_channel(Path(PIPE + "qualquer"))
    pidfile = tmp_path / "qemu.pid"
    pidfile.write_text("1")
    win.remove_channel(pidfile)
    assert not pidfile.exists()
    win.remove_channel(pidfile)


class _FakeDuplex(io.RawIOBase):
    """Lado cliente de um pipe: lê do que o 'QEMU' escreve e guarda o que o cliente escreve."""

    def __init__(self) -> None:
        self._read_fd, self._write_fd = os.pipe()
        self.sent = b""

    def readable(self) -> bool:
        return True

    def read(self, size: int = -1) -> bytes:
        return os.read(self._read_fd, size)

    def write(self, data) -> int:  # type: ignore[override]
        self.sent += bytes(data)
        return len(data)

    def qemu_says(self, data: bytes) -> None:
        os.write(self._write_fd, data)

    def qemu_closes(self) -> None:
        os.close(self._write_fd)

    def fileno(self) -> int:
        raise OSError("sem handle de verdade")


def test_pipe_channel_reads_lines_across_chunks_and_times_out():
    fake = _FakeDuplex()
    chan = win_mod._PipeChannel(fake, timeout=0.3)
    fake.qemu_says(b'{"QMP": {}}\n{"re')
    assert chan.readline(1024) == b'{"QMP": {}}\n'
    with pytest.raises(TimeoutError):
        chan.readline(1024)  # a segunda linha ainda não terminou
    fake.qemu_says(b'turn": {}}\n')
    assert chan.readline(1024) == b'{"return": {}}\n'
    chan.write(b"oi\n")
    chan.flush()
    assert fake.sent == b"oi\n"
    fake.qemu_closes()
    assert chan.readline(1024) == b""
    assert chan.readline(1024) == b""  # o fim de arquivo continua valendo
    chan.close()
    chan.close()


def test_pipe_channel_respects_line_limit():
    fake = _FakeDuplex()
    chan = win_mod._PipeChannel(fake, timeout=1.0)
    fake.qemu_says(b"a" * 50)
    assert chan.readline(10) == b"a" * 10
    fake.qemu_closes()
    chan.close()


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
    assert "pipe,id=qmp0,path=edenvirt-abcd1234-vm1-qmp" in joined
    assert "pipe,id=serial0,path=edenvirt-abcd1234-vm1-serial" in joined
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


def test_threads_do_not_leak_after_close():
    fake = _FakeDuplex()
    chan = win_mod._PipeChannel(fake, timeout=0.2)
    fake.qemu_closes()
    chan.close()
    for thread in threading.enumerate():
        if thread is not threading.main_thread():
            thread.join(0.5)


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
            "WaitNamedPipeW",
            "CancelIoEx",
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
    monkeypatch.setattr(win_mod.shutil, "which", lambda _n: "icacls.exe")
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
    monkeypatch.setattr(win_mod.shutil, "which", lambda _n: "icacls.exe")
    monkeypatch.setattr(win_mod.subprocess, "run", lambda *_a, **_k: next(answers))
    with pytest.raises(EdenVirtError, match="restringir"):
        win.restrict_dir(tmp_path)
