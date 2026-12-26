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

import edenvirt as edenvirt_pkg
from edenvirt import platforms
from edenvirt.cli import main as cli
from edenvirt.core.errors import EdenVirtError
from edenvirt.daemon.client import (
    Client,
    DaemonUnavailableError,
    ensure_daemon,
)
from edenvirt.daemon.server import DaemonServer


@pytest.fixture
def edenvirt(svc, monkeypatch, capsys):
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


def test_list_empty_suggests_create(edenvirt):
    code, out, _ = edenvirt("list")
    assert code == 0 and "Nenhuma VM criada" in out


def test_create_list_show_delete(edenvirt):
    code, out, _ = edenvirt("create", "vm1", "--memory", "1024", "--cpus", "1", "--disk", "5")
    assert code == 0 and "VM 'vm1' criada" in out and "edenvirt start vm1" in out

    code, out, _ = edenvirt("list")
    assert code == 0 and "vm1" in out and "1024 MB" in out and "parada" in out

    code, out, _ = edenvirt("show", "vm1")
    assert code == 0 and "UEFI" in out and "nat" in out

    code, out, _ = edenvirt("delete", "vm1")
    assert code == 0 and "disco foi mantido" in out
    assert edenvirt("list")[1].startswith("Nenhuma VM")


def test_list_json_is_parseable(edenvirt):
    edenvirt("create", "vm1", "--memory", "512", "--cpus", "1", "--disk", "1")
    code, out, _ = edenvirt("list", "--json")
    assert code == 0 and json.loads(out)[0]["name"] == "vm1"


def test_errors_go_to_stderr_with_exit_1(edenvirt):
    code, out, err = edenvirt("start", "fantasma")
    assert code == 1 and out == "" and "não encontrada" in err
    code, _, err = edenvirt("create", "NOME ruim")
    assert code == 1 and "nome inválido" in err


def test_start_status_pause_resume_stop(edenvirt):
    create_vm_with_disk(edenvirt.svc)
    assert "iniciada" in edenvirt("start", "vm1")[1]
    assert "já estava ligada" in edenvirt("start", "vm1")[1]
    assert "ligada" in edenvirt("status", "vm1")[1]
    assert "pausada" in edenvirt("pause", "vm1")[1]
    assert "retomada" in edenvirt("resume", "vm1")[1]
    assert json.loads(edenvirt("status", "vm1", "--json")[1])["state"] == "running"
    assert "desligada" in edenvirt("stop", "vm1", "--timeout", "10")[1]
    assert "já estava parada" in edenvirt("stop", "vm1")[1]


def test_stop_timeout_hints_the_force_flag(edenvirt, monkeypatch):
    monkeypatch.setenv("FAKE_QEMU_IGNORE_POWERDOWN", "1")
    create_vm_with_disk(edenvirt.svc)
    edenvirt("start", "vm1")
    code, _, err = edenvirt("stop", "vm1", "--timeout", "1")
    assert code == 1 and "edenvirt stop vm1 --force" in err
    code, out, _ = edenvirt("stop", "vm1", "--force", "--timeout", "1")
    assert code == 0 and "desligada" in out


def test_delete_disk_needs_confirmation(edenvirt, monkeypatch):
    info = create_vm_with_disk(edenvirt.svc)
    disk_dir = Path(info["disk"]["path"]).parent

    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    code, _, err = edenvirt("delete", "vm1", "--disk")
    assert code == 1 and "--yes" in err and disk_dir.exists()

    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt: "outro-nome")
    code, out, _ = edenvirt("delete", "vm1", "--disk")
    assert code == 1 and "Cancelado" in out and disk_dir.exists()

    monkeypatch.setattr("builtins.input", lambda _prompt: "vm1")
    code, out, _ = edenvirt("delete", "vm1", "--disk")
    assert code == 0 and "disco também foi apagado" in out and not disk_dir.exists()


def test_delete_disk_with_yes_skips_prompt(edenvirt):
    info = create_vm_with_disk(edenvirt.svc)
    code, _, _ = edenvirt("delete", "vm1", "--disk", "--yes")
    assert code == 0 and not Path(info["disk"]["path"]).parent.exists()


def test_snapshot_commands(edenvirt, monkeypatch):
    from edenvirt.backend import disk

    def fake_run(args, timeout=120.0):
        if "info" in args:
            snap = {"name": "antes", "id": "1", "date-sec": 0, "vm-state-size": 0}
            return json.dumps({"snapshots": [snap]})
        return ""

    monkeypatch.setattr(disk, "_run", fake_run)
    create_vm_with_disk(edenvirt.svc)
    assert "antes" in edenvirt("snapshot", "list", "vm1")[1]
    assert "criado" in edenvirt("snapshot", "create", "vm1", "novo")[1]
    assert "restaurado" in edenvirt("snapshot", "apply", "vm1", "novo")[1]
    assert "removido" in edenvirt("snapshot", "delete", "vm1", "novo")[1]


def test_console_requires_running_vm(edenvirt):
    create_vm_with_disk(edenvirt.svc)
    code, _, err = edenvirt("console", "vm1")
    assert code == 1 and "não está em execução" in err


def test_console_opens_viewer_without_shell(edenvirt, monkeypatch):
    create_vm_with_disk(edenvirt.svc)
    edenvirt("start", "vm1")
    launched = []
    monkeypatch.setattr(cli, "find_program", lambda name: f"/usr/bin/{name}")
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: launched.append((cmd, kw)))
    code, out, _ = edenvirt("console", "vm1")
    cmd, kwargs = launched[0]
    assert code == 0 and cmd[0] == "/usr/bin/remote-viewer"
    assert cmd[1].startswith("spice+unix:///") and cmd[1].endswith("spice.sock")
    assert kwargs.get("shell") is None and kwargs["start_new_session"] is True


@pytest.mark.parametrize(
    ("text", "code", "label"),
    [
        ("ctrl-]", 0x1D, "Ctrl+]"),
        ("CTRL-\\", 0x1C, "Ctrl+\\"),
        ("ctrl-^", 0x1E, "Ctrl+^"),
        ("ctrl-_", 0x1F, "Ctrl+_"),
        ("ctrl-q", 0x11, "Ctrl+Q"),
        ("0x1c", 0x1C, "Ctrl+\\"),
        (" ctrl-] ", 0x1D, "Ctrl+]"),
    ],
)
def test_parse_escape_accepts(text, code, label):
    assert cli.parse_escape(text) == (code, label)


@pytest.mark.parametrize(
    "text",
    ["", "ctrl-", "ctrl-[", "ctrl-m", "ctrl-i", "ctrl-j", "ctrl-h", "ctrl-1", "ctrl-ab",
     "0x00", "0x1b", "0x20", "0xzz", "esc", "alt-x"],
)  # fmt: skip
def test_parse_escape_rejects(text):
    with pytest.raises(EdenVirtError, match="tecla de saída inválida"):
        cli.parse_escape(text)


def serial_socat_args(edenvirt, monkeypatch, *extra):
    create_vm_with_disk(edenvirt.svc)
    edenvirt("start", "vm1")
    calls = []
    monkeypatch.setattr(cli, "find_program", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(subprocess, "call", lambda cmd, **kw: calls.append(cmd) or 0)
    code, out, err = edenvirt("console", "vm1", "--serial", *extra)
    return code, out, err, calls


def test_serial_console_default_escape(edenvirt, monkeypatch):
    code, out, _, calls = serial_socat_args(edenvirt, monkeypatch)
    assert code == 0 and "aperte Ctrl+Q" in out
    assert calls[0][1] == "-,raw,echo=0,escape=0x11"


def test_serial_console_custom_escape(edenvirt, monkeypatch):
    code, out, _, calls = serial_socat_args(edenvirt, monkeypatch, "--escape", "ctrl-\\")
    assert code == 0 and "aperte Ctrl+\\" in out
    assert calls[0][1] == "-,raw,echo=0,escape=0x1c"


def test_serial_console_escape_from_environment(edenvirt, monkeypatch):
    monkeypatch.setenv("EDENVIRT_ESCAPE", "ctrl-q")
    code, out, _, calls = serial_socat_args(edenvirt, monkeypatch)
    assert code == 0 and "aperte Ctrl+Q" in out
    assert calls[0][1] == "-,raw,echo=0,escape=0x11"


def test_serial_console_invalid_escape_does_not_launch_socat(edenvirt, monkeypatch):
    code, _, err, calls = serial_socat_args(edenvirt, monkeypatch, "--escape", "ctrl-m")
    assert code == 1 and "tecla de saída inválida" in err and calls == []


def test_console_without_display_explains(edenvirt, monkeypatch):
    create_vm_with_disk(edenvirt.svc)
    edenvirt("start", "vm1")
    monkeypatch.setattr(cli, "find_program", lambda name: f"/usr/bin/{name}")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    code, _, err = edenvirt("console", "vm1")
    assert code == 1 and "--serial" in err


def test_console_viewer_missing(edenvirt, monkeypatch):
    create_vm_with_disk(edenvirt.svc)
    edenvirt("start", "vm1")
    monkeypatch.setattr(cli, "find_program", lambda name: None)
    code, _, err = edenvirt("console", "vm1")
    assert code == 1 and "virt-viewer" in err


def test_usage_errors_exit_2(capsys):
    for argv in ([], ["bogus"], ["create"], ["create", "vm1", "--os", "amiga"], ["snapshot"]):
        with pytest.raises(SystemExit) as info:
            cli.build_parser().parse_args(argv)
        assert info.value.code == 2
    capsys.readouterr()


def test_daemon_unavailable_message(monkeypatch, capsys):
    def fail():
        raise DaemonUnavailableError("o daemon edenvirtd não está em execução")

    monkeypatch.setattr(cli, "ensure_daemon", fail)
    assert cli.main(["list"]) == 1
    assert "não está em execução" in capsys.readouterr().err


# -- início automático do daemon (processo de verdade) ----------------------
@pytest.mark.skipif(os.getuid() == 0, reason="o edenvirtd recusa rodar como root")
def test_autostart_and_graceful_shutdown(tmp_path, monkeypatch):
    run_root = Path(os.environ.get("TMPDIR", "/tmp")) / f"evm-auto-{os.getpid()}"
    run_root.mkdir(mode=0o700)
    pkg_src = str(Path(edenvirt_pkg.__file__).resolve().parent.parent)
    for var, sub in (("XDG_CONFIG_HOME", "c"), ("XDG_DATA_HOME", "d"), ("XDG_STATE_HOME", "s")):
        monkeypatch.setenv(var, str(tmp_path / sub))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(run_root))
    monkeypatch.setenv("EDENVIRT_ACCEL", "tcg")
    monkeypatch.setenv("PYTHONPATH", pkg_src)
    monkeypatch.delenv("EDENVIRT_NO_AUTOSTART", raising=False)

    pid = None
    try:
        client = ensure_daemon()
        info = client.call("hello")
        pid = info["pid"]
        assert info["accel"] == "tcg" and client.call("vm.list") == []
        sock = run_root / "edenvirt" / "edenvirtd.sock"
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
    from edenvirt.daemon import __main__ as daemon_main

    monkeypatch.setattr(platforms.current(), "is_privileged", lambda: True)
    assert daemon_main.main([]) == 1
    assert "não rode como root" in capsys.readouterr().err


def test_autostart_can_be_disabled(tmp_path, monkeypatch):
    run_root = Path(os.environ.get("TMPDIR", "/tmp")) / f"evm-off-{os.getpid()}"
    run_root.mkdir(mode=0o700)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(run_root))
    monkeypatch.setenv("EDENVIRT_NO_AUTOSTART", "1")
    try:
        with pytest.raises(DaemonUnavailableError, match="início automático desativado"):
            ensure_daemon()
    finally:
        subprocess.run(["rm", "-rf", str(run_root)], check=False)  # noqa: S603, S607


def test_net_lists_taps_or_explains(edenvirt, monkeypatch, tmp_path):
    from edenvirt.backend import nettap

    monkeypatch.setattr(nettap, "SYSFS_NET", tmp_path)
    code, out, _ = edenvirt("net")
    assert code == 0 and "edenvirt-net setup" in out
    d = tmp_path / "tap-lab"
    d.mkdir()
    (d / "tun_flags").write_text("0x1002\n")
    (d / "owner").write_text(f"{os.getuid()}\n")
    code, out, _ = edenvirt("net")
    assert code == 0 and "tap-lab" in out and "TAP" in out
    code, out, _ = edenvirt("net", "--json")
    assert json.loads(out) == [{"name": "tap-lab", "bridge": ""}]


def test_create_with_tap_and_obsolete_bridge(edenvirt):
    code, out, _ = edenvirt(
        "create", "vm-tap", "--network", "tap", "--tap", "tap-lab", "--disk", "5"
    )
    assert code == 0
    code, out, _ = edenvirt("show", "vm-tap")
    assert "tap (tap-lab)" in out
    code, _, err = edenvirt(
        "create", "vm-br", "--network", "bridge", "--bridge", "br0", "--disk", "5"
    )
    assert code == 1 and "--network bridge" in err


def test_create_and_edit_with_bridge_show_the_missing_command(edenvirt):
    code, out, _ = edenvirt("create", "vm-br", "--network", "bridge", "--disk", "5")
    assert code == 0 and "sudo edenvirt-net bridged add --iface PLACA --mac 52:54:00:" in out
    create_vm_with_disk(edenvirt.svc)
    code, out, _ = edenvirt("edit", "vm1", "--network", "bridge")
    assert code == 0 and "sudo edenvirt-net bridged add" in out


# -- edenvirt edit -----------------------------------------------------------
def test_edit_shows_what_changed(edenvirt):
    create_vm_with_disk(edenvirt.svc)
    code, out, _ = edenvirt("edit", "vm1", "--memory", "4096", "--cpus", "4")
    assert code == 0 and "VM 'vm1' atualizada" in out
    assert "Memória: 1024 MB -> 4096 MB" in out and "CPUs: 2 -> 4" in out
    code, out, _ = edenvirt("show", "vm1")
    assert "4096 MB" in out
    code, out, _ = edenvirt("edit", "vm1", "--memory", "4096")
    assert code == 0 and "nada a alterar" in out


def test_edit_without_options_and_with_bad_values(edenvirt):
    create_vm_with_disk(edenvirt.svc)
    code, _, err = edenvirt("edit", "vm1")
    assert code == 1 and "ao menos uma opção" in err
    code, _, err = edenvirt("edit", "vm1", "--cpus", "0")
    assert code == 1 and "CPUs" in err
    code, _, err = edenvirt("edit", "fantasma", "--cpus", "2")
    assert code == 1 and "não encontrada" in err


def test_edit_iso_mount_and_eject(edenvirt, tmp_path):
    create_vm_with_disk(edenvirt.svc)
    iso = tmp_path / "x.iso"
    iso.write_bytes(b"x")
    code, out, _ = edenvirt("edit", "vm1", "--iso", str(iso))
    assert code == 0 and f"ISO: nenhuma -> {iso}" in out
    code, out, _ = edenvirt("edit", "vm1", "--no-iso")
    assert code == 0 and f"ISO: {iso} -> nenhuma" in out
    with pytest.raises(SystemExit):
        cli.main(["edit", "vm1", "--iso", str(iso), "--no-iso"])


def test_edit_undo(edenvirt):
    create_vm_with_disk(edenvirt.svc)
    edenvirt("edit", "vm1", "--memory", "2048")
    code, out, _ = edenvirt("edit", "vm1", "--undo")
    assert code == 0 and "restaurada para a configuração anterior" in out
    assert "Memória: 2048 MB -> 1024 MB" in out


def test_edit_json_output(edenvirt):
    create_vm_with_disk(edenvirt.svc)
    code, out, _ = edenvirt("edit", "vm1", "--cpus", "3", "--json")
    data = json.loads(out)
    assert code == 0 and data["changed"] is True and data["changes"] == {"cpus": [2, 3]}


def test_edit_disk_grow_asks_for_confirmation(edenvirt, monkeypatch):
    from edenvirt.backend import disk as disk_mod

    grown = []
    monkeypatch.setattr(disk_mod, "virtual_size_bytes", lambda path, settings: 10 * 2**30)
    monkeypatch.setattr(disk_mod, "grow_disk", lambda path, gb, settings: grown.append(gb) or True)
    monkeypatch.setattr(disk_mod, "list_snapshots", lambda path, settings: [])
    create_vm_with_disk(edenvirt.svc)

    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    code, _, err = edenvirt("edit", "vm1", "--disk-size", "30")
    assert code == 1 and "--yes" in err and grown == []

    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt: "nao")
    code, out, _ = edenvirt("edit", "vm1", "--disk-size", "30")
    assert code == 1 and "Cancelado" in out and grown == []

    monkeypatch.setattr("builtins.input", lambda _prompt: "sim")
    code, out, _ = edenvirt("edit", "vm1", "--disk-size", "30")
    assert code == 0 and "Disco: 10 GB -> 30 GB" in out and grown == [30]
    assert "estenda a partição" in out

    code, out, _ = edenvirt("edit", "vm1", "--disk-size", "40", "--yes")
    assert code == 0 and grown == [30, 40]


def test_edit_disk_smaller_is_refused_without_prompt(edenvirt, monkeypatch):
    from edenvirt.backend import disk as disk_mod

    monkeypatch.setattr(disk_mod, "virtual_size_bytes", lambda path, settings: 10 * 2**30)
    create_vm_with_disk(edenvirt.svc)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    code, _, err = edenvirt("edit", "vm1", "--disk-size", "5")
    assert code == 1 and "só pode aumentar" in err


# -- edenvirt rename ---------------------------------------------------------
def test_rename_changes_the_name_everywhere(edenvirt):
    info = create_vm_with_disk(edenvirt.svc, "antiga")
    old_dir = Path(info["disk"]["path"]).parent
    code, out, _ = edenvirt("rename", "antiga", "nova")
    assert code == 0 and "VM 'antiga' renomeada para 'nova'." in out
    assert not old_dir.exists() and old_dir.with_name("nova").is_dir()
    code, out, _ = edenvirt("list")
    assert "nova" in out and "antiga" not in out
    code, _, err = edenvirt("rename", "antiga", "outra")
    assert code == 1 and "não encontrada" in err


def test_rename_errors_are_clear(edenvirt):
    create_vm_with_disk(edenvirt.svc, "a")
    create_vm_with_disk(edenvirt.svc, "b")
    code, _, err = edenvirt("rename", "a", "b")
    assert code == 1 and "já existe" in err
    code, _, err = edenvirt("rename", "a", "a")
    assert code == 1 and "igual ao atual" in err
    code, _, err = edenvirt("rename", "a", "Maiúscula")
    assert code == 1 and "nome" in err


def test_delete_disk_on_never_started_vm_says_there_was_no_disk(edenvirt):
    info = create_vm_with_disk(edenvirt.svc, "nunca")
    Path(info["disk"]["path"]).unlink()
    Path(info["disk"]["path"]).parent.rmdir()
    code, out, _ = edenvirt("delete", "nunca", "--disk", "--yes")
    assert code == 0 and "Não havia disco para apagar" in out and "use --disk" not in out


def test_network_create_list_delete_and_use(edenvirt):
    code, out, _ = edenvirt("network", "list")
    assert code == 0 and "Nenhuma rede interna" in out
    code, out, _ = edenvirt("network", "create", "lab1")
    assert code == 0 and "criada" in out
    code, _, err = edenvirt("network", "create", "lab1")
    assert code == 1 and "já existe" in err
    code, _, err = edenvirt("create", "vm-x", "--disk", "5", "--internal", "fantasma")
    assert code == 1 and "não existe" in err
    code, _, _ = edenvirt("create", "vm-i", "--disk", "5", "--internal", "lab1")
    assert code == 0
    code, out, _ = edenvirt("show", "vm-i")
    assert "Rede int.: lab1" in out
    code, out, _ = edenvirt("network", "list")
    assert "lab1" in out and "parada" in out and "vm-i" in out
    code, _, err = edenvirt("network", "delete", "lab1")
    assert code == 1 and "em uso" in err
    code, out, _ = edenvirt("edit", "vm-i", "--no-internal")
    assert code == 0 and "Rede interna: lab1 -> nenhuma" in out
    code, out, _ = edenvirt("network", "delete", "lab1")
    assert code == 0 and "apagada" in out
    code, out, _ = edenvirt("network", "list", "--json")
    assert json.loads(out) == []


def test_export_and_import_through_cli(edenvirt, tmp_path):
    import shutil as _shutil

    qemu_img = _shutil.which("qemu-img")
    if qemu_img is None:
        pytest.skip("precisa do qemu-img")
    info = create_vm_with_disk(edenvirt.svc, "orig", disk_gb=1)
    disk_path = Path(info["disk"]["path"])
    disk_path.unlink()
    subprocess.run(  # noqa: S603
        [qemu_img, "create", "-f", "qcow2", str(disk_path), "1G"], check=True, capture_output=True
    )
    out_file = tmp_path / "orig.evm"
    code, out, err = edenvirt("export", "orig", str(out_file))
    assert code == 0 and "exportada" in out and out_file.is_file()
    code, _, err = edenvirt("export", "orig", str(out_file))
    assert code == 1 and "já existe" in err
    assert edenvirt("export", "orig", str(out_file), "--force")[0] == 0
    code, _, err = edenvirt("export", "orig", str(tmp_path / "x.txt"))
    assert code == 1 and ".evm" in err

    code, _, err = edenvirt("import", str(out_file))
    assert code == 1 and "já existe" in err and "orig-2" in err
    code, out, _ = edenvirt("import", str(out_file), "--name", "copia")
    assert code == 0 and "VM 'copia' importada" in out and "edenvirt start copia" in out
    code, out, _ = edenvirt("list")
    assert "copia" in out and "orig" in out
    code, _, err = edenvirt("import", str(tmp_path / "nao-existe.evm"))
    assert code == 1 and "não encontrado" in err


def test_hostonly_create_edit_and_net_listing(edenvirt, monkeypatch, tmp_path):
    from edenvirt.backend import nettap

    monkeypatch.setattr(nettap, "SYSFS_NET", tmp_path)
    code, out, _ = edenvirt("net", "--hostonly")
    assert code == 0 and "hostonly create" in out
    bridge = tmp_path / "ho-lab"
    (bridge / "bridge").mkdir(parents=True)
    for number, carrier in (("01", "1"), ("02", "0")):
        tap = tmp_path / f"ht-lab-{number}"
        tap.mkdir()
        (tap / "tun_flags").write_text("0x1002\n")
        (tap / "owner").write_text(f"{os.getuid()}\n")
        (tap / "master").symlink_to("../ho-lab")
        (tap / "carrier").write_text(carrier + "\n")
    code, out, _ = edenvirt("net", "--hostonly")
    assert code == 0 and "REDE" in out and "lab" in out
    code, out, _ = edenvirt("net", "--hostonly", "--json")
    assert json.loads(out) == [{"name": "lab", "bridge": "ho-lab", "taps": 2, "free": 1}]

    code, out, _ = edenvirt("create", "vm-ho", "--hostonly", "lab", "--disk", "5")
    assert code == 0
    code, out, _ = edenvirt("show", "vm-ho")
    assert "hostonly (lab)" in out
    code, _, err = edenvirt("create", "vm-x", "--hostonly", "fantasma", "--disk", "5")
    assert code == 1 and "hostonly create" in err
    code, _, err = edenvirt("create", "vm-y", "--network", "hostonly", "--disk", "5")
    assert code == 1 and "host-only" in err
    code, out, _ = edenvirt("create", "vm-z", "--disk", "5")
    assert code == 0
    code, out, _ = edenvirt("edit", "vm-z", "--hostonly", "lab")
    assert code == 0 and "hostonly (lab)" in out


# -- edenvirt --cpu-compat ----------------------------------------------------
def test_cpu_compat_create_show_edit(edenvirt):
    code, _, _ = edenvirt("create", "w10", "--os", "windows", "--disk", "5", "--cpu-compat")
    assert code == 0
    code, out, _ = edenvirt("show", "w10")
    assert "sem XSAVE" in out
    code, out, _ = edenvirt("edit", "w10", "--no-cpu-compat")
    assert code == 0 and "CPU sem XSAVE: ligado -> desligado" in out
    code, out, _ = edenvirt("show", "w10")
    assert "XSAVE" not in out
    code, out, _ = edenvirt("edit", "w10", "--cpu-compat")
    assert code == 0 and "CPU sem XSAVE: desligado -> ligado" in out
    with pytest.raises(SystemExit):  # as duas opções juntas são recusadas pelo argparse
        edenvirt("edit", "w10", "--cpu-compat", "--no-cpu-compat")
