"""Regras da GUI sem Qt."""

from __future__ import annotations

import pytest

from edenvm_manager.core.errors import EdenVMError, ValidationError
from edenvm_manager.gui import logic


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ("stopped", {"start", "delete", "snapshots"}),
        ("running", {"stop", "force", "pause", "show"}),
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
        ("network_mode", {"network_mode": "bridge"}),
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
    base = tmp_path / "edenvm-manager"
    base.mkdir()
    monkeypatch.setattr(logic.paths, "runtime_dir", lambda: base)
    return base


def test_spice_uri_ok(runtime):
    path = str(runtime / "vm1" / "spice.sock")
    assert logic.spice_uri(path) == f"spice+unix://{path}"


@pytest.mark.parametrize("bad", ["relativo/spice.sock", "/tmp/a b/spice.sock", "/tmp/a?x=1", ""])
def test_spice_uri_rejects_unsafe_characters(runtime, bad):
    with pytest.raises(EdenVMError):
        logic.spice_uri(bad)


def test_spice_uri_rejects_outside_runtime(runtime, tmp_path):
    with pytest.raises(EdenVMError, match="fora do diretório"):
        logic.spice_uri(str(tmp_path / "outro" / "spice.sock"))


def test_spice_uri_rejects_symlink_escape(runtime, tmp_path):
    outside = tmp_path / "fora"
    outside.mkdir()
    (runtime / "vm1").symlink_to(outside)
    with pytest.raises(EdenVMError, match="fora do diretório"):
        logic.spice_uri(str(runtime / "vm1" / "spice.sock"))


def test_viewer_command(runtime, monkeypatch):
    sock = str(runtime / "vm1" / "spice.sock")
    monkeypatch.setattr(logic.shutil, "which", lambda _n: "/usr/bin/remote-viewer")
    assert logic.viewer_command(sock) == ["/usr/bin/remote-viewer", f"spice+unix://{sock}"]
    monkeypatch.setattr(logic.shutil, "which", lambda _n: None)
    with pytest.raises(EdenVMError, match="virt-viewer"):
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
    assert logic.daemon_summary(info, "0.3.0") == "edenvmd 0.3.0 (aceleração kvm)"


def test_daemon_summary_warns_on_version_mismatch():
    text = logic.daemon_summary({"version": "0.2.1", "accel": "kvm"}, "0.3.0")
    assert text.startswith("edenvmd 0.2.1 (aceleração kvm)")
    assert "AVISO" in text and "pkill -f 'edenvm_manager.daemon|bin/edenvmd'" in text
