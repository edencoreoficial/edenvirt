import json
import threading
from pathlib import Path

import pytest
from conftest import create_vm_with_disk

from edenvm_manager.backend import disk
from edenvm_manager.core.errors import BackendError, StoreError, ValidationError
from edenvm_manager.daemon.service import UnknownMethodError


def call(env, method, **params):
    return env.service.handle(method, params)


def test_hello_reports_version_and_protocol(svc):
    info = call(svc, "hello")
    assert info["daemon"] == "edenvmd" and info["protocol"] == 1 and info["accel"] == "tcg"


def test_unknown_method_and_unknown_params(svc):
    with pytest.raises(UnknownMethodError):
        call(svc, "vm.explodir")
    with pytest.raises(ValidationError, match="desconhecidos"):
        call(svc, "vm.list", extra=1)


def test_create_list_get_delete(svc):
    info = create_vm_with_disk(svc)
    assert info["name"] == "vm1" and info["state"] == "stopped"
    assert [v["name"] for v in call(svc, "vm.list")] == ["vm1"]
    got = call(svc, "vm.get", name="vm1")
    assert got["memory_mb"] == 1024 and got["network"]["mode"] == "nat"
    assert call(svc, "vm.delete", name="vm1") == {"deleted": True, "disk_deleted": False}
    assert call(svc, "vm.list") == []
    assert Path(info["disk"]["path"]).exists()  # o disco é mantido por padrão


def test_create_rejects_duplicates_and_bad_input(svc):
    create_vm_with_disk(svc)
    base = {"os_type": "linux", "memory_mb": 1024, "cpus": 1, "disk_gb": 5}
    with pytest.raises(StoreError, match="já existe"):
        call(svc, "vm.create", name="vm1", **base)
    with pytest.raises(ValidationError):
        call(svc, "vm.create", name="../x", **base)
    with pytest.raises(ValidationError):
        call(svc, "vm.create", name="vm2", **{**base, "memory_mb": "muito"})
    with pytest.raises(ValidationError, match="obrigatórios"):
        call(svc, "vm.create", name="vm2")
    with pytest.raises(ValidationError, match="ISO não encontrada"):
        call(svc, "vm.create", name="vm2", iso="/nao/existe.iso", **base)
    with pytest.raises(ValidationError):
        call(svc, "vm.create", name="vm2", iso=123, **base)


def test_create_refuses_existing_disk(svc, tmp_path):
    info = create_vm_with_disk(svc)
    call(svc, "vm.delete", name="vm1")
    with pytest.raises(StoreError, match="já existe um disco"):
        call(svc, "vm.create", name="vm1", os_type="linux", memory_mb=1024, cpus=1, disk_gb=5)
    assert Path(info["disk"]["path"]).exists()


def test_create_with_iso_and_tap(svc, tmp_path):
    iso = tmp_path / "boot.iso"
    iso.write_bytes(b"iso")
    info = call(
        svc, "vm.create", name="vm2", os_type="windows", memory_mb=4096, cpus=4, disk_gb=40,
        iso=str(iso), network_mode="tap", tap="tap-lab", uefi=False,
    )  # fmt: skip
    assert info["iso"] == str(iso) and info["network"]["tap"] == "tap-lab"
    assert info["uefi"] is False


def test_create_refuses_obsolete_bridge(svc):
    with pytest.raises(ValidationError, match="--network tap"):
        call(
            svc, "vm.create", name="vm3", os_type="linux", memory_mb=1024, cpus=1, disk_gb=5,
            network_mode="bridge", bridge="br0",
        )  # fmt: skip


def test_net_list_and_params(svc, monkeypatch, tmp_path):
    from edenvm_manager.backend import nettap

    monkeypatch.setattr(nettap, "SYSFS_NET", tmp_path)
    assert call(svc, "net.list") == []
    with pytest.raises(ValidationError, match="desconhecidos"):
        call(svc, "net.list", x=1)


def test_list_marks_corrupt_config_instead_of_failing(svc):
    create_vm_with_disk(svc)
    (svc.config_root / "vms" / "vm1.toml").write_text("lixo ===")
    items = call(svc, "vm.list")
    assert items[0]["name"] == "vm1" and items[0]["state"] == "error"


def test_lifecycle_start_pause_resume_stop(svc):
    create_vm_with_disk(svc)
    first = call(svc, "vm.start", name="vm1")
    assert first == {"started": True, "state": "running"}
    assert call(svc, "vm.start", name="vm1")["started"] is False  # idempotente
    assert call(svc, "vm.pause", name="vm1") == {"state": "paused"}
    assert call(svc, "vm.resume", name="vm1") == {"state": "running"}
    assert call(svc, "vm.status", name="vm1") == {"name": "vm1", "state": "running"}
    assert call(svc, "vm.stop", name="vm1", timeout=10) == {"stopped": True, "state": "stopped"}
    assert call(svc, "vm.stop", name="vm1")["stopped"] is False  # já parada


def test_stop_validates_arguments(svc):
    create_vm_with_disk(svc)
    for bad in (0, 100000, "60", True):
        with pytest.raises(ValidationError):
            call(svc, "vm.stop", name="vm1", timeout=bad)
    with pytest.raises(ValidationError):
        call(svc, "vm.stop", name="vm1", force="sim")


def test_operations_on_missing_vm(svc):
    for method in ("vm.get", "vm.start", "vm.stop", "vm.status", "vm.pause", "vm.console"):
        with pytest.raises(StoreError, match="não encontrada"):
            call(svc, method, name="fantasma")
    with pytest.raises(StoreError):
        call(svc, "vm.delete", name="fantasma")


def test_pause_requires_running(svc):
    create_vm_with_disk(svc)
    with pytest.raises(BackendError, match="não está em execução"):
        call(svc, "vm.pause", name="vm1")


def test_delete_refuses_running_vm(svc):
    create_vm_with_disk(svc)
    call(svc, "vm.start", name="vm1")
    with pytest.raises(BackendError, match="desligue"):
        call(svc, "vm.delete", name="vm1")
    assert call(svc, "vm.list")[0]["state"] == "running"


def test_delete_with_disk_removes_vm_dir(svc):
    info = create_vm_with_disk(svc)
    disk_dir = Path(info["disk"]["path"]).parent
    result = call(svc, "vm.delete", name="vm1", delete_disk=True)
    assert result == {"deleted": True, "disk_deleted": True}
    assert not disk_dir.exists()


def test_delete_with_disk_refuses_symlinked_dir(svc, tmp_path):
    info = create_vm_with_disk(svc)
    disk_dir = Path(info["disk"]["path"]).parent
    target = tmp_path / "alvo"
    target.mkdir()
    (target / "importante.txt").write_text("nao apagar")
    disk_dir_backup = tmp_path / "bkp"
    disk_dir.rename(disk_dir_backup)
    disk_dir.symlink_to(target)
    with pytest.raises(BackendError, match="link simbólico"):
        call(svc, "vm.delete", name="vm1", delete_disk=True)
    assert (target / "importante.txt").exists()


def test_console_needs_running_vm(svc):
    create_vm_with_disk(svc)
    with pytest.raises(BackendError, match="não está em execução"):
        call(svc, "vm.console", name="vm1")
    call(svc, "vm.start", name="vm1")
    info = call(svc, "vm.console", name="vm1")
    assert info["spice"].endswith("spice.sock") and info["serial"].endswith("serial.sock")


def test_concurrent_starts_launch_qemu_once(svc):
    create_vm_with_disk(svc)
    results = []

    def worker():
        results.append(call(svc, "vm.start", name="vm1")["started"])

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert sorted(results) == [False, False, False, True]


class DiskRecorder:
    def __init__(self):
        self.calls = []

    def __call__(self, args, timeout=120.0):
        self.calls.append(args)
        if "info" in args:
            snap = {"name": "antes", "id": "1", "date-sec": 100, "vm-state-size": 0}
            return json.dumps({"snapshots": [snap]})
        return ""


@pytest.fixture
def qemu_img(monkeypatch):
    rec = DiskRecorder()
    monkeypatch.setattr(disk, "_run", rec)
    return rec


def test_snapshots_roundtrip(svc, qemu_img):
    create_vm_with_disk(svc)
    assert call(svc, "snapshot.list", name="vm1")[0]["name"] == "antes"
    call(svc, "snapshot.create", name="vm1", snapshot="novo")
    call(svc, "snapshot.apply", name="vm1", snapshot="novo")
    call(svc, "snapshot.delete", name="vm1", snapshot="novo")
    assert [c[1:3] for c in qemu_img.calls if "snapshot" in c] == [
        ["snapshot", "-c"],
        ["snapshot", "-a"],
        ["snapshot", "-d"],
    ]


def test_snapshots_refused_while_running(svc, qemu_img):
    create_vm_with_disk(svc)
    call(svc, "vm.start", name="vm1")
    with pytest.raises(BackendError, match="desligue"):
        call(svc, "snapshot.create", name="vm1", snapshot="x")
    assert not any("snapshot" in c for c in qemu_img.calls)


def test_snapshot_name_is_validated(svc, qemu_img):
    create_vm_with_disk(svc)
    with pytest.raises(ValidationError):
        call(svc, "snapshot.create", name="vm1", snapshot="a;rm -rf /")
    with pytest.raises(ValidationError, match="obrigatórios"):
        call(svc, "snapshot.create", name="vm1")
