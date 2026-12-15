import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from conftest import create_vm_with_disk

import edenvm_manager
from edenvm_manager.cli import main as cli
from edenvm_manager.daemon.client import (
    Client,
    DaemonUnavailableError,
    ensure_daemon,
)
from edenvm_manager.daemon.server import DaemonServer


@pytest.fixture
def edenvm(svc, monkeypatch, capsys):
    """Executa a CLI de verdade contra um daemon de teste."""
    sock = svc.run_root / "d.sock"
    srv = DaemonServer(sock, svc.service)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setattr(cli, "ensure_daemon", lambda: Client(sock, timeout=30))

    def run(*argv: str) -> tuple[int, str, str]:
        code = cli.main(list(argv))
        out = capsys.readouterr()
        return code, out.out, out.err

    run.svc = svc
    yield run
    srv.shutdown()
    srv.server_close()
    thread.join(5)


def test_list_empty_suggests_create(edenvm):
    code, out, _ = edenvm("list")
    assert code == 0 and "Nenhuma VM criada" in out


def test_create_list_show_delete(edenvm):
    code, out, _ = edenvm("create", "vm1", "--memory", "1024", "--cpus", "1", "--disk", "5")
    assert code == 0 and "VM 'vm1' criada" in out and "edenvm start vm1" in out

    code, out, _ = edenvm("list")
    assert code == 0 and "vm1" in out and "1024 MB" in out and "parada" in out

    code, out, _ = edenvm("show", "vm1")
    assert code == 0 and "UEFI" in out and "nat" in out

    code, out, _ = edenvm("delete", "vm1")
    assert code == 0 and "disco foi mantido" in out
    assert edenvm("list")[1].startswith("Nenhuma VM")


def test_list_json_is_parseable(edenvm):
    edenvm("create", "vm1", "--memory", "512", "--cpus", "1", "--disk", "1")
    code, out, _ = edenvm("list", "--json")
    assert code == 0 and json.loads(out)[0]["name"] == "vm1"


def test_errors_go_to_stderr_with_exit_1(edenvm):
    code, out, err = edenvm("start", "fantasma")
    assert code == 1 and out == "" and "não encontrada" in err
    code, _, err = edenvm("create", "NOME ruim")
    assert code == 1 and "nome inválido" in err


def test_start_status_pause_resume_stop(edenvm):
    create_vm_with_disk(edenvm.svc)
    assert "iniciada" in edenvm("start", "vm1")[1]
    assert "já estava ligada" in edenvm("start", "vm1")[1]
    assert "ligada" in edenvm("status", "vm1")[1]
    assert "pausada" in edenvm("pause", "vm1")[1]
    assert "retomada" in edenvm("resume", "vm1")[1]
    assert json.loads(edenvm("status", "vm1", "--json")[1])["state"] == "running"
    assert "desligada" in edenvm("stop", "vm1", "--timeout", "10")[1]
    assert "já estava parada" in edenvm("stop", "vm1")[1]


def test_stop_timeout_hints_the_force_flag(edenvm, monkeypatch):
    monkeypatch.setenv("FAKE_QEMU_IGNORE_POWERDOWN", "1")
    create_vm_with_disk(edenvm.svc)
    edenvm("start", "vm1")
    code, _, err = edenvm("stop", "vm1", "--timeout", "1")
    assert code == 1 and "edenvm stop vm1 --force" in err
    code, out, _ = edenvm("stop", "vm1", "--force", "--timeout", "1")
    assert code == 0 and "desligada" in out


def test_delete_disk_needs_confirmation(edenvm, monkeypatch):
    info = create_vm_with_disk(edenvm.svc)
    disk_dir = Path(info["disk"]["path"]).parent

    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    code, _, err = edenvm("delete", "vm1", "--disk")
    assert code == 1 and "--yes" in err and disk_dir.exists()

    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt: "outro-nome")
    code, out, _ = edenvm("delete", "vm1", "--disk")
    assert code == 1 and "Cancelado" in out and disk_dir.exists()

    monkeypatch.setattr("builtins.input", lambda _prompt: "vm1")
    code, out, _ = edenvm("delete", "vm1", "--disk")
    assert code == 0 and "disco também foi apagado" in out and not disk_dir.exists()


def test_delete_disk_with_yes_skips_prompt(edenvm):
    info = create_vm_with_disk(edenvm.svc)
    code, _, _ = edenvm("delete", "vm1", "--disk", "--yes")
    assert code == 0 and not Path(info["disk"]["path"]).parent.exists()


def test_snapshot_commands(edenvm, monkeypatch):
    from edenvm_manager.backend import disk

    def fake_run(args, timeout=120.0):
        if "info" in args:
            snap = {"name": "antes", "id": "1", "date-sec": 0, "vm-state-size": 0}
            return json.dumps({"snapshots": [snap]})
        return ""

    monkeypatch.setattr(disk, "_run", fake_run)
    create_vm_with_disk(edenvm.svc)
    assert "antes" in edenvm("snapshot", "list", "vm1")[1]
    assert "criado" in edenvm("snapshot", "create", "vm1", "novo")[1]
    assert "restaurado" in edenvm("snapshot", "apply", "vm1", "novo")[1]
    assert "removido" in edenvm("snapshot", "delete", "vm1", "novo")[1]


def test_console_requires_running_vm(edenvm):
    create_vm_with_disk(edenvm.svc)
    code, _, err = edenvm("console", "vm1")
    assert code == 1 and "não está em execução" in err


def test_console_opens_viewer_without_shell(edenvm, monkeypatch):
    create_vm_with_disk(edenvm.svc)
    edenvm("start", "vm1")
    launched = []
    monkeypatch.setattr(cli.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setattr(cli.subprocess, "Popen", lambda cmd, **kw: launched.append((cmd, kw)))
    code, out, _ = edenvm("console", "vm1")
    cmd, kwargs = launched[0]
    assert code == 0 and cmd[0] == "/usr/bin/remote-viewer"
    assert cmd[1].startswith("spice+unix:///") and cmd[1].endswith("spice.sock")
    assert kwargs.get("shell") is None and kwargs["start_new_session"] is True


def test_console_without_display_explains(edenvm, monkeypatch):
    create_vm_with_disk(edenvm.svc)
    edenvm("start", "vm1")
    monkeypatch.setattr(cli.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    code, _, err = edenvm("console", "vm1")
    assert code == 1 and "--serial" in err


def test_console_viewer_missing(edenvm, monkeypatch):
    create_vm_with_disk(edenvm.svc)
    edenvm("start", "vm1")
    monkeypatch.setattr(cli.shutil, "which", lambda name: None)
    code, _, err = edenvm("console", "vm1")
    assert code == 1 and "virt-viewer" in err


def test_usage_errors_exit_2(capsys):
    for argv in ([], ["bogus"], ["create"], ["create", "vm1", "--os", "amiga"], ["snapshot"]):
        with pytest.raises(SystemExit) as info:
            cli.build_parser().parse_args(argv)
        assert info.value.code == 2
    capsys.readouterr()


def test_daemon_unavailable_message(monkeypatch, capsys):
    def fail():
        raise DaemonUnavailableError("o daemon edenvmd não está em execução")

    monkeypatch.setattr(cli, "ensure_daemon", fail)
    assert cli.main(["list"]) == 1
    assert "não está em execução" in capsys.readouterr().err


# -- início automático do daemon (processo de verdade) ----------------------
@pytest.mark.skipif(os.getuid() == 0, reason="o edenvmd recusa rodar como root")
def test_autostart_and_graceful_shutdown(tmp_path, monkeypatch):
    run_root = Path(os.environ.get("TMPDIR", "/tmp")) / f"evm-auto-{os.getpid()}"
    run_root.mkdir(mode=0o700)
    pkg_src = str(Path(edenvm_manager.__file__).resolve().parent.parent)
    for var, sub in (("XDG_CONFIG_HOME", "c"), ("XDG_DATA_HOME", "d"), ("XDG_STATE_HOME", "s")):
        monkeypatch.setenv(var, str(tmp_path / sub))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(run_root))
    monkeypatch.setenv("EDENVM_ACCEL", "tcg")
    monkeypatch.setenv("PYTHONPATH", pkg_src)
    monkeypatch.delenv("EDENVM_NO_AUTOSTART", raising=False)

    pid = None
    try:
        client = ensure_daemon()
        info = client.call("hello")
        pid = info["pid"]
        assert info["accel"] == "tcg" and client.call("vm.list") == []
        sock = run_root / "edenvm-manager" / "edenvmd.sock"
        assert sock.exists()

        os.kill(pid, signal.SIGTERM)
        deadline = time.monotonic() + 10
        while sock.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        assert not sock.exists()
    finally:
        if pid:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        subprocess.run(["rm", "-rf", str(run_root)], check=False)  # noqa: S603, S607


def test_daemon_refuses_root(monkeypatch, capsys):
    from edenvm_manager.daemon import __main__ as daemon_main

    monkeypatch.setattr(os, "getuid", lambda: 0)
    assert daemon_main.main([]) == 1
    assert "não rode como root" in capsys.readouterr().err


def test_autostart_can_be_disabled(tmp_path, monkeypatch):
    run_root = Path(os.environ.get("TMPDIR", "/tmp")) / f"evm-off-{os.getpid()}"
    run_root.mkdir(mode=0o700)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(run_root))
    monkeypatch.setenv("EDENVM_NO_AUTOSTART", "1")
    try:
        with pytest.raises(DaemonUnavailableError, match="início automático desativado"):
            ensure_daemon()
    finally:
        subprocess.run(["rm", "-rf", str(run_root)], check=False)  # noqa: S603, S607
