"""Regras da GUI sem Qt."""

from __future__ import annotations

import pytest

from edenvirt.core.errors import EdenVirtError, ValidationError
from edenvirt.gui import logic


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ("stopped", {"start", "edit", "rename", "clone", "delete", "snapshots", "export"}),
        ("running", {"stop", "force", "pause", "show", "serial"}),
        ("paused", {"resume", "force"}),
        ("error", set()),
        ("unknown", set()),
        ("inventado", set()),
    ],
)
def test_available_actions(state, expected):
    assert logic.available_actions(state) == expected


def test_available_actions_busy_blocks_everything():
    assert logic.available_actions("stopped", busy=True) == frozenset()


def good(**over):
    data = {"name": "vm-1", "os_type": "linux", "memory_mb": 2048, "cpus": 2, "disk_gb": 20}
    data.update(over)
    return data


def test_validate_new_vm_ok_defaults():
    params, errors = logic.validate_new_vm(**good())
    assert errors == {}
    assert params == {
        "name": "vm-1",
        "os_type": "linux",
        "memory_mb": 2048,
        "cpus": 2,
        "disk_gb": 20,
        "uefi": True,
        "network_mode": "nat",
    }


def test_validate_new_vm_trims_name_and_keeps_bios():
    params, errors = logic.validate_new_vm(**good(name="  vm-2 ", uefi=False))
    assert errors == {} and params["name"] == "vm-2" and params["uefi"] is False


@pytest.mark.parametrize(
    ("field", "over"),
    [
        ("name", {"name": ""}),
        ("name", {"name": "Maiúscula"}),
        ("name", {"name": "a" * 33}),
        ("name", {"name": "-começa-com-hífen"}),
        ("os_type", {"os_type": "bsd"}),
        ("memory_mb", {"memory_mb": 10}),
        ("cpus", {"cpus": 0}),
        ("disk_gb", {"disk_gb": 0}),
        ("network_mode", {"network_mode": "host"}),
        ("tap", {"network_mode": "tap", "tap": ""}),
        ("tap", {"network_mode": "tap", "tap": "t 0; rm"}),
    ],
)
def test_validate_new_vm_errors(field, over):
    _, errors = logic.validate_new_vm(**good(**over))
    assert field in errors


def test_validate_new_vm_duplicate_name():
    _, errors = logic.validate_new_vm(**good(), existing_names={"vm-1"})
    assert "já existe" in errors["name"]


def test_validate_new_vm_tap_ok():
    params, errors = logic.validate_new_vm(**good(network_mode="tap", tap=" tap-lab "))
    assert errors == {} and params["tap"] == "tap-lab"


def test_validate_new_vm_iso(tmp_path):
    _, errors = logic.validate_new_vm(**good(iso=str(tmp_path / "nao-existe.iso")))
    assert "iso" in errors
    iso = tmp_path / "ok.iso"
    iso.write_bytes(b"x")
    params, errors = logic.validate_new_vm(**good(iso=str(iso)))
    assert errors == {} and params["iso"] == str(iso)


def test_validate_snapshot():
    assert logic.validate_snapshot(" antes-update ") == "antes-update"
    with pytest.raises(ValidationError):
        logic.validate_snapshot("com espaço")


def test_default_snapshot_name_is_valid():
    assert logic.validate_snapshot(logic.default_snapshot_name(0)).startswith("snap-")


def test_describe_vm():
    text = logic.describe_vm(
        {
            "name": "vm1",
            "state": "running",
            "os_type": "linux",
            "memory_mb": 1024,
            "cpus": 2,
            "uefi": True,
            "disk": {"path": "/d/vm1.qcow2", "size_gb": 10},
            "network": {"mode": "tap", "tap": "tap-lab", "mac": "52:54:00:00:00:01"},
        }
    )
    assert "Estado:    ligada" in text and "UEFI" in text
    assert "tap (tap-lab)" in text and "ISO:       -" in text


def test_stop_error_hint():
    assert "Forçar desligamento" in logic.stop_error_hint("backend", "a VM não desligou a tempo")
    assert logic.stop_error_hint("backend", "outro erro") == "outro erro"
    assert logic.stop_error_hint("invalid", "a VM não desligou") == "a VM não desligou"


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    base = tmp_path / "edenvirt"
    base.mkdir()
    monkeypatch.setattr(logic.paths, "runtime_dir", lambda: base)
    return base


def test_spice_uri_ok(runtime):
    path = str(runtime / "vm1" / "spice.sock")
    assert logic.spice_uri(path) == f"spice+unix://{path}"


@pytest.mark.parametrize("bad", ["relativo/spice.sock", "/tmp/a b/spice.sock", "/tmp/a?x=1", ""])
def test_spice_uri_rejects_unsafe_characters(runtime, bad):
    with pytest.raises(EdenVirtError):
        logic.spice_uri(bad)


def test_spice_uri_rejects_outside_runtime(runtime, tmp_path):
    with pytest.raises(EdenVirtError, match="fora do diretório"):
        logic.spice_uri(str(tmp_path / "outro" / "spice.sock"))


def test_spice_uri_rejects_symlink_escape(runtime, tmp_path):
    outside = tmp_path / "fora"
    outside.mkdir()
    (runtime / "vm1").symlink_to(outside)
    with pytest.raises(EdenVirtError, match="fora do diretório"):
        logic.spice_uri(str(runtime / "vm1" / "spice.sock"))


def test_viewer_command(runtime, monkeypatch):
    sock = str(runtime / "vm1" / "spice.sock")
    monkeypatch.setattr(logic, "find_program", lambda _n: "/usr/bin/remote-viewer")
    assert logic.viewer_command(sock) == ["/usr/bin/remote-viewer", f"spice+unix://{sock}"]
    monkeypatch.setattr(logic, "find_program", lambda _n: None)
    with pytest.raises(EdenVirtError, match="virt-viewer"):
        logic.viewer_command(sock)


def test_stop_error_hint_does_not_repeat_force_advice():
    msg = (
        "a VM 'vm1' não desligou em 30s; repita com encerramento forçado se aceitar "
        "perder dados não gravados."
    )
    text = logic.stop_error_hint("backend", msg)
    assert text == "a VM 'vm1' não desligou em 30s. Use 'Forçar desligamento' para cortar agora."
    assert "repita" not in text


def test_daemon_summary_same_version():
    info = {"version": "0.3.0", "accel": "kvm"}
    assert logic.daemon_summary(info, "0.3.0") == "edenvirtd 0.3.0 (aceleração kvm)"


def test_daemon_summary_warns_on_version_mismatch():
    text = logic.daemon_summary({"version": "0.2.1", "accel": "kvm"}, "0.3.0")
    assert text.startswith("edenvirtd 0.2.1 (aceleração kvm)")
    assert "AVISO" in text and "pkill -f 'edenvirt.daemon|bin/edenvirtd'" in text


# -- edição ------------------------------------------------------------------
def current_vm(**over):
    info = {
        "name": "vm-1",
        "os_type": "linux",
        "uefi": True,
        "memory_mb": 2048,
        "cpus": 2,
        "disk": {"path": "/x/disk.qcow2", "size_gb": 20},
        "network": {"mode": "nat", "mac": "52:54:00:00:00:01"},
    }
    info.update(over)
    return info


def same(**over):
    data = {"memory_mb": 2048, "cpus": 2, "disk_gb": 20}
    data.update(over)
    return data


def test_validate_edit_vm_no_change_gives_empty_params():
    assert logic.validate_edit_vm(current_vm(), **same()) == ({}, {})


def test_validate_edit_vm_returns_only_what_changed():
    params, errors = logic.validate_edit_vm(current_vm(), **same(memory_mb=4096, disk_gb=40))
    assert errors == {} and params == {"memory_mb": 4096, "disk_gb": 40}


def test_validate_edit_vm_refuses_shrinking_and_bad_values():
    _, errors = logic.validate_edit_vm(current_vm(), **same(disk_gb=10))
    assert "só pode aumentar" in errors["disk_gb"]
    _, errors = logic.validate_edit_vm(current_vm(), **same(cpus=0, memory_mb=1))
    assert set(errors) == {"cpus", "memory_mb"}


def test_validate_edit_vm_iso_mount_keep_and_eject(tmp_path):
    iso = tmp_path / "a.iso"
    iso.write_bytes(b"x")
    params, _ = logic.validate_edit_vm(current_vm(), **same(iso=str(iso)))
    assert params == {"iso": str(iso)}
    mounted = current_vm(iso=str(iso))
    assert logic.validate_edit_vm(mounted, **same(iso=str(iso))) == ({}, {})
    assert logic.validate_edit_vm(mounted, **same(iso=""))[0] == {"iso": None}
    _, errors = logic.validate_edit_vm(current_vm(), **same(iso=str(tmp_path / "x.iso")))
    assert "ISO não encontrada" in errors["iso"]


def test_validate_edit_vm_network():
    params, errors = logic.validate_edit_vm(current_vm(), **same(network_mode="tap", tap="tap-lab"))
    assert errors == {} and params == {"network_mode": "tap", "tap": "tap-lab"}
    _, errors = logic.validate_edit_vm(current_vm(), **same(network_mode="tap", tap=" "))
    assert "escolha um tap" in errors["tap"]
    _, errors = logic.validate_edit_vm(current_vm(), **same(network_mode="tap", tap="a;b"))
    assert "tap" in errors
    on_tap = current_vm(network={"mode": "tap", "tap": "tap-lab", "mac": "m"})
    assert logic.validate_edit_vm(on_tap, **same(network_mode="tap", tap="tap-lab")) == ({}, {})
    assert logic.validate_edit_vm(on_tap, **same(network_mode="nat"))[0] == {"network_mode": "nat"}
    assert logic.validate_edit_vm(current_vm(), **same(network_mode="bridge")) == (
        {"network_mode": "bridge"},
        {},
    )
    legacy = current_vm(network={"mode": "bridge", "bridge": "br0", "mac": "m"})
    assert logic.validate_edit_vm(legacy, **same(network_mode="bridge"))[0] == {
        "network_mode": "bridge"
    }
    bridged = current_vm(network={"mode": "bridge", "mac": "m"})
    assert logic.validate_edit_vm(bridged, **same(network_mode="bridge")) == ({}, {})


def test_validate_new_vm_hostonly():
    params, errors = logic.validate_new_vm(**good(network_mode="hostonly", hostonly=" lab "))
    assert errors == {} and params["hostonly"] == "lab" and params["network_mode"] == "hostonly"
    _, errors = logic.validate_new_vm(**good(network_mode="hostonly", hostonly=""))
    assert "hostonly create" in errors["hostonly"]
    _, errors = logic.validate_new_vm(**good(network_mode="hostonly", hostonly="Lab Grande"))
    assert "host-only" in errors["hostonly"]
    params, _ = logic.validate_new_vm(**good(hostonly="lab"))  # ignorado fora do modo hostonly
    assert "hostonly" not in params


def test_validate_edit_vm_hostonly():
    params, errors = logic.validate_edit_vm(
        current_vm(), **same(network_mode="hostonly", hostonly="lab")
    )
    assert errors == {} and params == {"network_mode": "hostonly", "hostonly": "lab"}
    on_ho = current_vm(network={"mode": "hostonly", "hostonly": "lab", "mac": "m"})
    assert logic.validate_edit_vm(on_ho, **same(network_mode="hostonly", hostonly="lab")) == (
        {},
        {},
    )
    changed = logic.validate_edit_vm(on_ho, **same(network_mode="hostonly", hostonly="dev"))[0]
    assert changed == {"network_mode": "hostonly", "hostonly": "dev"}
    _, errors = logic.validate_edit_vm(current_vm(), **same(network_mode="hostonly", hostonly=""))
    assert "hostonly create" in errors["hostonly"]


def test_describe_vm_shows_the_host_only_network():
    info = current_vm(network={"mode": "hostonly", "hostonly": "lab", "mac": "52:54:00:00:00:01"})
    info.setdefault("state", "stopped")
    assert "hostonly (lab)" in logic.describe_vm(info)


def test_disk_grow_question_names_the_sizes():
    text = logic.disk_grow_question("vm-1", 20, 40)
    assert "'vm-1'" in text and "20 GB" in text and "40 GB" in text and "reduzir" in text


def test_suggest_clone_name():
    assert logic.suggest_clone_name("web", {"web"}) == "web-clone"
    assert logic.suggest_clone_name("web", {"web", "web-clone"}) == "web-clone2"
    assert logic.suggest_clone_name("a" * 32, set()) == "a" * 26 + "-clone"


def test_validate_rename():
    assert logic.validate_rename("  nova ", "antiga", {"antiga"}) == "nova"
    with pytest.raises(ValidationError, match="igual ao atual"):
        logic.validate_rename("antiga", "antiga", {"antiga"})
    with pytest.raises(ValidationError, match="já existe"):
        logic.validate_rename("outra", "antiga", {"antiga", "outra"})
    with pytest.raises(ValidationError):
        logic.validate_rename("Inválido!", "antiga", {"antiga"})
    with pytest.raises(ValidationError):
        logic.validate_rename("", "antiga", {"antiga"})


def test_validate_new_vm_internal_network():
    params, errors = logic.validate_new_vm(
        name="a", os_type="linux", memory_mb=1024, cpus=1, disk_gb=5, internal="lab1"
    )
    assert errors == {} and params["internal"] == "lab1"
    _, errors = logic.validate_new_vm(
        name="a", os_type="linux", memory_mb=1024, cpus=1, disk_gb=5, internal="../x"
    )
    assert "internal" in errors
    _, errors = logic.validate_new_vm(
        name="a", os_type="linux", memory_mb=1024, cpus=1, disk_gb=5, network_mode="none"
    )
    assert "rede interna" in errors["internal"]


def test_validate_edit_vm_internal_add_change_remove():
    base = current_vm()
    params, _ = logic.validate_edit_vm(base, **same(internal="lab1"))
    assert params == {"internal": "lab1"}
    with_net = {**base, "internal": {"network": "lab1", "mac": "52:54:00:00:00:01"}}
    assert logic.validate_edit_vm(with_net, **same(internal="lab1")) == ({}, {})
    params, _ = logic.validate_edit_vm(with_net, **same(internal="lab2"))
    assert params == {"internal": "lab2"}
    params, _ = logic.validate_edit_vm(with_net, **same(internal=""))
    assert params == {"internal": None}
    _, errors = logic.validate_edit_vm(base, **same(network_mode="none"))
    assert "internal" in errors


def test_serial_socket_path_ok_and_refusals(runtime, tmp_path):
    path = str(runtime / "vm1" / "serial.sock")
    assert logic.serial_socket_path(path) == path
    for bad in ("relativo/serial.sock", "/tmp/a b/serial.sock", ""):
        with pytest.raises(EdenVirtError):
            logic.serial_socket_path(bad)
    with pytest.raises(EdenVirtError, match="fora do diretório"):
        logic.serial_socket_path(str(tmp_path / "alheio" / "serial.sock"))


def test_serial_action_only_while_running():
    assert "serial" in logic.available_actions("running")
    for state in ("stopped", "paused", "error", "unknown"):
        assert "serial" not in logic.available_actions(state)
    assert logic.available_actions("running", busy=True) == frozenset()


def test_suggested_resources_follow_the_computer():
    server = logic.PROFILE_BY_KEY["linux-server"]
    windows = logic.PROFILE_BY_KEY["windows"]
    assert logic.suggested_resources(server, 16384, 8) == (2048, 2, 20)
    assert logic.suggested_resources(windows, 16384, 8) == (4096, 2, 64)
    # computador pequeno (o lab): no máximo metade da memória, em múltiplos de 256 MB
    assert logic.suggested_resources(server, 1973, 2) == (768, 2, 20)
    assert logic.suggested_resources(windows, 1973, 2) == (768, 2, 64)
    assert logic.suggested_resources(windows, 100, 1) == (256, 1, 64)  # nunca abaixo do mínimo
    assert logic.suggested_resources(server, 16384, 1)[1] == 1
    assert logic.suggested_resources(server, 0, 0) == (2048, 2, 20)  # computador desconhecido


def test_ensure_evm_suffix():
    assert logic.ensure_evm_suffix("/a/b.evm") == ("/a/b.evm", False)
    assert logic.ensure_evm_suffix("/a/b") == ("/a/b.evm", True)
    assert logic.ensure_evm_suffix("/a/b.txt") == ("/a/b.txt.evm", True)


def test_gui_serial_console_is_refused_where_the_platform_lacks_it():
    from edenvirt import platforms
    from edenvirt.gui.logic import serial_socket_path
    from edenvirt.platforms.windows import WindowsPlatform

    with platforms.use(WindowsPlatform()), pytest.raises(EdenVirtError, match="edenvirt console"):
        serial_socket_path("C:\\Users\\x\\run\\vm1\\serial.sock")


def test_cpu_compat_in_new_and_edit_forms():
    params, errors = logic.validate_new_vm(**good(), cpu_compat=True)
    assert errors == {} and params["cpu_compat"] is True
    params, _ = logic.validate_new_vm(**good())
    assert "cpu_compat" not in params  # desligado não vai na chamada
    assert logic.validate_edit_vm(current_vm(), **same(cpu_compat=True)) == (
        {"cpu_compat": True},
        {},
    )
    on = current_vm(cpu_compat=True)
    assert logic.validate_edit_vm(on, **same(cpu_compat=True)) == ({}, {})
    assert logic.validate_edit_vm(on, **same(cpu_compat=False))[0] == {"cpu_compat": False}
    assert "sem XSAVE" in logic.describe_vm({**on, "state": "stopped"})
