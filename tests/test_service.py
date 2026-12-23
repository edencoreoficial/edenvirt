import json
import os
import threading
from pathlib import Path

import pytest
from conftest import create_vm_with_disk

from edenvirt.backend import disk, nettap
from edenvirt.core.errors import BackendError, StoreError, ValidationError
from edenvirt.daemon.service import UnknownMethodError


def call(env, method, **params):
    return env.service.handle(method, params)


def test_hello_reports_version_and_protocol(svc):
    info = call(svc, "hello")
    assert info["daemon"] == "edenvirtd" and info["protocol"] == 1 and info["accel"] == "tcg"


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


def test_create_refuses_old_bridge_interface_option(svc):
    with pytest.raises(ValidationError, match="--network bridge"):
        call(
            svc, "vm.create", name="vm3", os_type="linux", memory_mb=1024, cpus=1, disk_gb=5,
            network_mode="bridge", bridge="br0",
        )  # fmt: skip


def test_net_list_and_params(svc, monkeypatch, tmp_path):
    from edenvirt.backend import nettap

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


# -- vm.update (edição de VM existente) --------------------------------------
GIB = 2**30


@pytest.fixture
def fake_disk(monkeypatch):
    """Disco de 10 GiB sem qemu-img: registra os aumentos pedidos."""
    state = {"size": 10 * GIB, "grown": [], "snapshots": []}
    monkeypatch.setattr(disk, "virtual_size_bytes", lambda path, settings: state["size"])

    def grow(path, size_gb, settings):
        state["grown"].append(size_gb)
        state["size"] = size_gb * GIB
        return True

    monkeypatch.setattr(disk, "grow_disk", grow)
    monkeypatch.setattr(disk, "list_snapshots", lambda path, settings: state["snapshots"])
    return state


def test_update_memory_cpus_and_reports_changes(svc):
    create_vm_with_disk(svc)
    result = call(svc, "vm.update", name="vm1", memory_mb=4096, cpus=4)
    assert result["changed"] is True
    assert result["changes"] == {"memory_mb": [1024, 4096], "cpus": [2, 4]}
    assert result["memory_mb"] == 4096 and result["warnings"] == []
    assert call(svc, "vm.get", name="vm1")["cpus"] == 4


def test_update_is_idempotent_and_keeps_backup_for_real_changes(svc):
    create_vm_with_disk(svc)
    call(svc, "vm.update", name="vm1", memory_mb=2048)
    again = call(svc, "vm.update", name="vm1", memory_mb=2048)
    assert again["changed"] is False and again["changes"] == {}
    assert (svc.config_root / "vms" / "vm1.toml.bak").is_file()


def test_update_needs_a_change_and_rejects_unknown_params(svc):
    create_vm_with_disk(svc)
    with pytest.raises(ValidationError, match="ao menos uma alteração"):
        call(svc, "vm.update", name="vm1")
    with pytest.raises(ValidationError, match="desconhecidos"):
        call(svc, "vm.update", name="vm1", os_type="windows")
    with pytest.raises(ValidationError, match="desconhecidos"):
        call(svc, "vm.update", name="vm1", uefi=False)
    with pytest.raises(StoreError, match="não encontrada"):
        call(svc, "vm.update", name="fantasma", cpus=2)


def test_update_invalid_values_change_nothing(svc):
    create_vm_with_disk(svc)
    with pytest.raises(ValidationError):
        call(svc, "vm.update", name="vm1", memory_mb=4096, cpus=0)
    with pytest.raises(ValidationError):
        call(svc, "vm.update", name="vm1", memory_mb="muito")
    got = call(svc, "vm.get", name="vm1")
    assert got["memory_mb"] == 1024 and got["cpus"] == 2
    assert not (svc.config_root / "vms" / "vm1.toml.bak").exists()


def test_update_refuses_running_or_paused_vm(svc):
    create_vm_with_disk(svc)
    call(svc, "vm.start", name="vm1")
    with pytest.raises(BackendError, match="desligue"):
        call(svc, "vm.update", name="vm1", memory_mb=2048)
    call(svc, "vm.pause", name="vm1")
    with pytest.raises(BackendError, match="desligue"):
        call(svc, "vm.update", name="vm1", memory_mb=2048)
    assert call(svc, "vm.get", name="vm1")["memory_mb"] == 1024


def test_update_iso_mount_replace_and_eject(svc, tmp_path):
    create_vm_with_disk(svc)
    iso1, iso2 = tmp_path / "a.iso", tmp_path / "b.iso"
    iso1.write_bytes(b"x")
    iso2.write_bytes(b"y")
    first = call(svc, "vm.update", name="vm1", iso=str(iso1))
    assert first["changes"]["iso"] == [None, str(iso1)]
    second = call(svc, "vm.update", name="vm1", iso=str(iso2))
    assert second["changes"]["iso"] == [str(iso1), str(iso2)]
    ejected = call(svc, "vm.update", name="vm1", iso=None)
    assert ejected["changes"]["iso"] == [str(iso2), None]
    assert "iso" not in call(svc, "vm.get", name="vm1")
    with pytest.raises(ValidationError, match="ISO não encontrada"):
        call(svc, "vm.update", name="vm1", iso=str(tmp_path / "nao.iso"))
    with pytest.raises(ValidationError):
        call(svc, "vm.update", name="vm1", iso="relativo.iso")


def test_update_network_switches_to_tap_and_back_keeping_mac(svc, monkeypatch):
    info = create_vm_with_disk(svc)
    mac = info["network"]["mac"]
    checked = []
    monkeypatch.setattr(nettap, "check_tap", lambda name, uid: checked.append(name))
    result = call(svc, "vm.update", name="vm1", tap="tap-lab")  # --tap implica o modo tap
    assert result["changes"]["network"] == ["nat", "tap (tap-lab)"]
    assert result["network"]["mode"] == "tap" and result["network"]["mac"] == mac
    assert checked == ["tap-lab"]
    result = call(svc, "vm.update", name="vm1", network_mode="nat")
    assert result["changes"]["network"] == ["tap (tap-lab)", "nat"]
    assert result["network"]["mac"] == mac and "tap" not in result["network"]


def test_update_network_rejects_bad_combinations(svc, monkeypatch):
    create_vm_with_disk(svc)
    monkeypatch.setattr(nettap, "check_tap", lambda name, uid: None)
    with pytest.raises(ValidationError, match="--tap só vale"):
        call(svc, "vm.update", name="vm1", network_mode="nat", tap="tap-lab")
    with pytest.raises(ValidationError, match="informe o tap"):
        call(svc, "vm.update", name="vm1", network_mode="tap")
    with pytest.raises(ValidationError):
        call(svc, "vm.update", name="vm1", tap="a;b")
    assert call(svc, "vm.get", name="vm1")["network"]["mode"] == "nat"


def test_update_tap_must_exist_and_belong_to_user(svc):
    create_vm_with_disk(svc)
    with pytest.raises(BackendError, match="edenvirt-net setup"):
        call(svc, "vm.update", name="vm1", tap="tap-nada")
    assert call(svc, "vm.get", name="vm1")["network"]["mode"] == "nat"


def test_update_migrates_legacy_bridge_vm_to_tap(svc, monkeypatch):
    create_vm_with_disk(svc)
    path = svc.config_root / "vms" / "vm1.toml"
    text = path.read_text(encoding="utf-8").replace(
        'mode = "nat"', 'mode = "bridge"\nbridge = "br0"'
    )
    path.write_text(text, encoding="utf-8")
    assert call(svc, "vm.get", name="vm1")["network"]["mode"] == "bridge"
    monkeypatch.setattr(nettap, "check_tap", lambda name, uid: None)
    result = call(svc, "vm.update", name="vm1", tap="tap-lab")
    assert result["changes"]["network"] == ["bridge (br0)", "tap (tap-lab)"]
    # editar outro campo de uma VM em bridge não obriga a migrar
    path.write_text(text, encoding="utf-8")
    assert call(svc, "vm.update", name="vm1", cpus=4)["changes"] == {"cpus": [2, 4]}


def test_bridge_create_update_info_and_export_warning(svc):
    base = {"os_type": "linux", "memory_mb": 1024, "cpus": 1, "disk_gb": 5}
    info = call(svc, "vm.create", name="vm-br", network_mode="bridge", **base)
    assert info["network"]["mode"] == "bridge"
    create_vm_with_disk(svc)
    assert call(svc, "vm.update", name="vm1", network_mode="bridge")["network"]["mode"] == "bridge"
    data = call(svc, "net.bridge", name="vm1")
    assert data["supported"] is True and data["vm"]["mode"] == "bridge"
    assert data["vm"]["ready"] is False and data["vm"]["interface"].startswith("ev525400")
    assert call(svc, "net.bridge")["vm"] is None


def test_update_legacy_bridge_vm_to_new_bridge(svc):
    create_vm_with_disk(svc)
    path = svc.config_root / "vms" / "vm1.toml"
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace('mode = "nat"', 'mode = "bridge"\nbridge = "br0"'), encoding="utf-8"
    )
    result = call(svc, "vm.update", name="vm1", network_mode="bridge")
    assert result["network"]["mode"] == "bridge" and "bridge" not in result["network"]


def test_update_disk_grows_and_warns(svc, fake_disk):
    create_vm_with_disk(svc)
    result = call(svc, "vm.update", name="vm1", disk_gb=30)
    assert fake_disk["grown"] == [30]
    assert result["changes"]["disk_gb"] == [10, 30] and result["disk"]["size_gb"] == 30
    assert any("estenda a partição" in w for w in result["warnings"])
    assert not any("snapshot" in w for w in result["warnings"])


def test_update_disk_grow_warns_about_snapshots(svc, fake_disk):
    create_vm_with_disk(svc)
    fake_disk["snapshots"] = [object()]
    result = call(svc, "vm.update", name="vm1", disk_gb=20)
    assert any("snapshot" in w for w in result["warnings"])


def test_update_disk_refuses_shrink_before_changing_anything(svc, fake_disk):
    create_vm_with_disk(svc)
    with pytest.raises(BackendError, match="só pode aumentar"):
        call(svc, "vm.update", name="vm1", memory_mb=4096, disk_gb=5)
    assert fake_disk["grown"] == []
    assert call(svc, "vm.get", name="vm1")["memory_mb"] == 1024  # nada foi gravado


def test_update_disk_same_size_does_not_resize(svc, fake_disk):
    create_vm_with_disk(svc)
    result = call(svc, "vm.update", name="vm1", disk_gb=10)
    assert result["changed"] is False and fake_disk["grown"] == []


def test_update_disk_before_first_start_only_changes_the_config(svc):
    info = create_vm_with_disk(svc)
    Path(info["disk"]["path"]).unlink()  # o disco só é criado no primeiro start
    result = call(svc, "vm.update", name="vm1", disk_gb=40)
    assert result["changes"]["disk_gb"] == [10, 40]
    assert not Path(info["disk"]["path"]).exists()


def test_update_disk_grow_then_failed_save_is_explained(svc, fake_disk, monkeypatch):
    create_vm_with_disk(svc)

    def boom(*args, **kwargs):
        raise StoreError("disco cheio")

    monkeypatch.setattr(svc.service._store, "save", boom)
    with pytest.raises(StoreError, match="disco foi aumentado para 30 GB.*repita"):
        call(svc, "vm.update", name="vm1", disk_gb=30)
    assert fake_disk["grown"] == [30]


def test_update_undo_restores_previous_configuration(svc):
    create_vm_with_disk(svc)
    call(svc, "vm.update", name="vm1", memory_mb=8192, cpus=8)
    result = call(svc, "vm.update", name="vm1", undo=True)
    assert result["changes"] == {"memory_mb": [8192, 1024], "cpus": [8, 2]}
    assert call(svc, "vm.get", name="vm1")["memory_mb"] == 1024
    again = call(svc, "vm.update", name="vm1", undo=True)
    assert again["changed"] is False


def test_update_undo_needs_a_backup_and_cannot_mix_changes(svc):
    create_vm_with_disk(svc)
    with pytest.raises(StoreError, match="não há backup"):
        call(svc, "vm.update", name="vm1", undo=True)
    call(svc, "vm.update", name="vm1", cpus=4)
    with pytest.raises(ValidationError, match="não pode ser combinado"):
        call(svc, "vm.update", name="vm1", undo=True, cpus=2)


def test_update_undo_keeps_the_grown_disk_size(svc, fake_disk):
    create_vm_with_disk(svc)
    call(svc, "vm.update", name="vm1", disk_gb=30)
    result = call(svc, "vm.update", name="vm1", undo=True)
    assert result["disk"]["size_gb"] == 30  # o disco só aumenta
    assert any("não é desfeito" in w for w in result["warnings"])


def test_snapshot_apply_syncs_config_size_with_the_image(svc, fake_disk, monkeypatch):
    create_vm_with_disk(svc)
    monkeypatch.setattr(disk, "apply_snapshot", lambda path, snap, settings: None)
    fake_disk["size"] = 4 * GIB  # o snapshot antigo devolveu o disco a 4 GiB
    call(svc, "snapshot.apply", name="vm1", snapshot="antes")
    assert call(svc, "vm.get", name="vm1")["disk"]["size_gb"] == 4


def test_snapshot_apply_keeps_config_when_size_matches_or_unreadable(svc, fake_disk, monkeypatch):
    create_vm_with_disk(svc)
    monkeypatch.setattr(disk, "apply_snapshot", lambda path, snap, settings: None)
    call(svc, "snapshot.apply", name="vm1", snapshot="antes")  # 10 GiB, igual à config
    assert not (svc.config_root / "vms" / "vm1.toml.bak").exists()

    def broken(path, settings):
        raise BackendError("qemu-img falhou")

    monkeypatch.setattr(disk, "virtual_size_bytes", broken)
    call(svc, "snapshot.apply", name="vm1", snapshot="antes")  # não derruba a restauração
    assert call(svc, "vm.get", name="vm1")["disk"]["size_gb"] == 10


# -- vm.rename ---------------------------------------------------------------
def test_rename_moves_config_and_data_folder(svc):
    info = create_vm_with_disk(svc, "antiga", memory_mb=2048)
    old_dir = Path(info["disk"]["path"]).parent
    (old_dir / "OVMF_VARS.fd").write_bytes(b"vars")
    result = call(svc, "vm.rename", name="antiga", new_name="nova")
    new_dir = old_dir.with_name("nova")
    assert result["name"] == "nova" and result["old_name"] == "antiga"
    assert result["disk"]["path"] == str(new_dir / "disk.qcow2")
    assert (new_dir / "disk.qcow2").is_file() and (new_dir / "OVMF_VARS.fd").read_bytes() == b"vars"
    assert not old_dir.exists()
    names = [v["name"] for v in call(svc, "vm.list")]
    assert names == ["nova"]
    got = call(svc, "vm.get", name="nova")
    assert got["memory_mb"] == 2048 and got["network"]["mac"] == info["network"]["mac"]
    with pytest.raises(StoreError, match="não encontrada"):
        call(svc, "vm.get", name="antiga")
    assert not (svc.config_root / "vms" / "antiga.toml").exists()
    assert not (svc.config_root / "vms" / "antiga.toml.bak").exists()


def test_rename_never_started_vm_has_no_data_folder(svc):
    info = create_vm_with_disk(svc, "antiga")
    Path(info["disk"]["path"]).unlink()
    Path(info["disk"]["path"]).parent.rmdir()
    result = call(svc, "vm.rename", name="antiga", new_name="nova")
    assert result["disk"]["path"].endswith("/vms/nova/disk.qcow2")
    assert [v["name"] for v in call(svc, "vm.list")] == ["nova"]


def test_rename_validates_names_and_state(svc):
    create_vm_with_disk(svc, "a")
    create_vm_with_disk(svc, "b")
    with pytest.raises(ValidationError, match="igual ao atual"):
        call(svc, "vm.rename", name="a", new_name="a")
    with pytest.raises(ValidationError):
        call(svc, "vm.rename", name="a", new_name="Inválido!")
    with pytest.raises(ValidationError):
        call(svc, "vm.rename", name="a", new_name="../fora")
    with pytest.raises(ValidationError, match="desconhecidos"):
        call(svc, "vm.rename", name="a", new_name="c", extra=1)
    with pytest.raises(StoreError, match="já existe"):
        call(svc, "vm.rename", name="a", new_name="b")
    with pytest.raises(StoreError, match="não encontrada"):
        call(svc, "vm.rename", name="fantasma", new_name="c")
    assert [v["name"] for v in call(svc, "vm.list")] == ["a", "b"]


def test_rename_refuses_running_vm(svc):
    create_vm_with_disk(svc, "a")
    call(svc, "vm.start", name="a")
    with pytest.raises(BackendError, match="desligue"):
        call(svc, "vm.rename", name="a", new_name="c")
    assert [v["name"] for v in call(svc, "vm.list")] == ["a"]


def test_rename_refuses_existing_data_folder_and_symlink(svc, tmp_path):
    info = create_vm_with_disk(svc, "a")
    old_dir = Path(info["disk"]["path"]).parent
    leftover = old_dir.with_name("c")
    leftover.mkdir()
    with pytest.raises(StoreError, match="já existe"):
        call(svc, "vm.rename", name="a", new_name="c")
    assert not (svc.config_root / "vms" / "c.toml").exists()
    leftover.rmdir()
    moved = tmp_path / "real"
    old_dir.rename(moved)
    old_dir.symlink_to(moved)
    with pytest.raises(BackendError, match="link simbólico"):
        call(svc, "vm.rename", name="a", new_name="c")
    assert call(svc, "vm.get", name="a")["name"] == "a"


def test_rename_external_disk_stays_where_it_is(svc, tmp_path):
    create_vm_with_disk(svc, "a")
    external = tmp_path / "externo" / "disco.qcow2"
    external.parent.mkdir()
    external.write_bytes(b"")
    path = svc.config_root / "vms" / "a.toml"
    import re

    text = re.sub(r'path = ".*"', f'path = "{external}"', path.read_text(encoding="utf-8"))
    path.write_text(text, encoding="utf-8")
    result = call(svc, "vm.rename", name="a", new_name="b")
    assert result["disk"]["path"] == str(external) and external.is_file()


def test_rename_rolls_back_when_the_move_fails(svc, monkeypatch):
    info = create_vm_with_disk(svc, "a")
    old_dir = Path(info["disk"]["path"]).parent

    def boom(src, dst):
        raise OSError("sem permissão")

    monkeypatch.setattr("edenvirt.daemon.service.os.rename", boom)
    with pytest.raises(StoreError, match="nada foi alterado"):
        call(svc, "vm.rename", name="a", new_name="b")
    assert old_dir.is_dir() and call(svc, "vm.get", name="a")["name"] == "a"
    assert not (svc.config_root / "vms" / "b.toml").exists()


def test_rename_undoes_the_move_when_removing_old_config_fails(svc, monkeypatch):
    info = create_vm_with_disk(svc, "a")
    old_dir = Path(info["disk"]["path"]).parent
    real_delete = svc.service._store.delete

    def failing(name):
        if name == "a":
            raise OSError("somente leitura")
        return real_delete(name)

    monkeypatch.setattr(svc.service._store, "delete", failing)
    with pytest.raises(StoreError, match="nada foi alterado"):
        call(svc, "vm.rename", name="a", new_name="b")
    assert old_dir.is_dir() and not old_dir.with_name("b").exists()
    assert not (svc.config_root / "vms" / "b.toml").exists()


# -- redes internas ----------------------------------------------------------
def test_network_create_list_delete(svc):
    assert call(svc, "network.list") == []
    assert call(svc, "network.create", name="lab1")["name"] == "lab1"
    assert call(svc, "network.list") == [{"name": "lab1", "active": False, "vms": []}]
    with pytest.raises(StoreError, match="já existe"):
        call(svc, "network.create", name="lab1")
    with pytest.raises(ValidationError):
        call(svc, "network.create", name="../x")
    assert call(svc, "network.delete", name="lab1") == {"deleted": True}
    with pytest.raises(StoreError, match="não encontrada"):
        call(svc, "network.delete", name="lab1")


def test_internal_requires_existing_network(svc):
    with pytest.raises(StoreError, match="não existe"):
        create_vm_with_disk(svc, internal="fantasma")
    assert call(svc, "vm.list") == []


def test_create_with_internal_and_delete_network_in_use(svc):
    call(svc, "network.create", name="lab1")
    info = create_vm_with_disk(svc, internal="lab1")
    assert info["internal"]["network"] == "lab1"
    assert call(svc, "network.list")[0]["vms"] == ["vm1"]
    with pytest.raises(BackendError, match="em uso"):
        call(svc, "network.delete", name="lab1")
    call(svc, "vm.update", name="vm1", internal=None)
    assert call(svc, "network.delete", name="lab1") == {"deleted": True}


def test_update_internal_add_change_remove_keeps_mac(svc):
    call(svc, "network.create", name="lab1")
    call(svc, "network.create", name="lab2")
    create_vm_with_disk(svc)
    first = call(svc, "vm.update", name="vm1", internal="lab1")
    assert first["changes"] == {"internal": [None, "lab1"]}
    mac = first["internal"]["mac"]
    same = call(svc, "vm.update", name="vm1", internal="lab1")
    assert same["changed"] is False and same["internal"]["mac"] == mac
    moved = call(svc, "vm.update", name="vm1", internal="lab2")
    assert moved["changes"] == {"internal": ["lab1", "lab2"]}
    removed = call(svc, "vm.update", name="vm1", internal=None)
    assert removed["changes"] == {"internal": ["lab2", None]}
    assert "internal" not in call(svc, "vm.get", name="vm1")
    with pytest.raises(StoreError, match="não existe"):
        call(svc, "vm.update", name="vm1", internal="fantasma")


def test_update_none_mode_needs_internal(svc):
    call(svc, "network.create", name="lab1")
    create_vm_with_disk(svc)
    with pytest.raises(ValidationError, match="rede interna"):
        call(svc, "vm.update", name="vm1", network_mode="none")
    assert call(svc, "vm.get", name="vm1")["network"]["mode"] == "nat"
    call(svc, "vm.update", name="vm1", internal="lab1")
    done = call(svc, "vm.update", name="vm1", network_mode="none")
    assert done["network"]["mode"] == "none"
    back = call(svc, "vm.update", name="vm1", network_mode="nat")
    assert back["network"]["mode"] == "nat"


def test_start_with_internal_brings_switch_up(svc):
    from edenvirt.backend import netswitch

    call(svc, "network.create", name="lab1")
    create_vm_with_disk(svc, internal="lab1")
    call(svc, "vm.start", name="vm1")
    assert call(svc, "network.list")[0]["active"] is True
    sock = svc.run_root / "r" / ".net" / "lab1" / "switch.sock"
    assert netswitch.is_active(sock)
    call(svc, "vm.stop", name="vm1")


def test_start_refuses_when_network_was_removed_from_disk(svc):
    call(svc, "network.create", name="lab1")
    create_vm_with_disk(svc, internal="lab1")
    (svc.config_root / "networks" / "lab1.toml").unlink()
    with pytest.raises(StoreError, match="não existe"):
        call(svc, "vm.start", name="vm1")


def test_rename_keeps_internal(svc):
    call(svc, "network.create", name="lab1")
    create_vm_with_disk(svc, internal="lab1")
    call(svc, "vm.rename", name="vm1", new_name="vm2")
    assert call(svc, "vm.get", name="vm2")["internal"]["network"] == "lab1"
    assert call(svc, "network.list")[0]["vms"] == ["vm2"]


def make_hostonly_sysfs(root, name, taps, uid, busy=()):
    bridge = root / f"ho-{name}"
    (bridge / "bridge").mkdir(parents=True)
    for tap in taps:
        d = root / tap
        d.mkdir()
        (d / "tun_flags").write_text("0x1002\n")
        (d / "owner").write_text(f"{uid}\n")
        (d / "master").symlink_to(f"../ho-{name}")
        (d / "carrier").write_text("1\n" if tap in busy else "0\n")


def test_hostonly_create_update_and_listing(svc, monkeypatch, tmp_path):
    monkeypatch.setattr(nettap, "SYSFS_NET", tmp_path)
    make_hostonly_sysfs(
        tmp_path, "lab", ["ht-lab-01", "ht-lab-02"], os.getuid(), busy={"ht-lab-01"}
    )
    assert call(svc, "net.hostonly") == [{"name": "lab", "bridge": "ho-lab", "taps": 2, "free": 1}]
    base = {"os_type": "linux", "memory_mb": 1024, "cpus": 1, "disk_gb": 5}
    info = call(svc, "vm.create", name="vm-ho", network_mode="hostonly", hostonly="lab", **base)
    assert info["network"]["mode"] == "hostonly" and info["network"]["hostonly"] == "lab"
    assert "tap" not in info["network"]
    with pytest.raises(BackendError, match="não existe.*hostonly create"):
        call(svc, "vm.create", name="vm-x", network_mode="hostonly", hostonly="outra", **base)
    with pytest.raises(ValidationError, match="host-only"):
        call(svc, "vm.create", name="vm-y", network_mode="hostonly", hostonly="", **base)
    create_vm_with_disk(svc, "vm1")
    done = call(svc, "vm.update", name="vm1", hostonly="lab")  # --hostonly implica o modo
    assert done["changes"]["network"] == ["nat", "hostonly (lab)"]
    again = call(svc, "vm.update", name="vm1", hostonly="lab")
    assert again["changed"] is False
    back = call(svc, "vm.update", name="vm1", network_mode="nat")
    assert back["network"]["mode"] == "nat" and "hostonly" not in back["network"]
    with pytest.raises(ValidationError, match="não os dois"):
        call(svc, "vm.update", name="vm1", hostonly="lab", tap="tap-a")
    with pytest.raises(ValidationError, match="--hostonly"):
        call(svc, "vm.update", name="vm1", network_mode="nat", hostonly="lab")
    with pytest.raises(ValidationError, match="informe a rede"):
        call(svc, "vm.update", name="vm1", network_mode="hostonly")
    with pytest.raises(BackendError, match="não existe"):
        call(svc, "vm.update", name="vm1", hostonly="fantasma")


# -- compatibilidade de CPU (sem XSAVE) ------------------------------------------
def test_cpu_compat_create_update_diff_and_undo(svc):
    plain = create_vm_with_disk(svc)
    assert "cpu_compat" not in plain
    with pytest.raises(ValidationError, match="cpu_compat"):
        call(svc, "vm.update", name="vm1", cpu_compat="sim")
    result = call(svc, "vm.update", name="vm1", cpu_compat=True)
    assert result["changed"] is True and result["changes"] == {"cpu_compat": [False, True]}
    assert call(svc, "vm.get", name="vm1")["cpu_compat"] is True
    again = call(svc, "vm.update", name="vm1", cpu_compat=True)
    assert again["changed"] is False
    undone = call(svc, "vm.update", name="vm1", undo=True)
    assert undone["changes"] == {"cpu_compat": [True, False]}
    assert "cpu_compat" not in call(svc, "vm.get", name="vm1")
    call(svc, "vm.update", name="vm1", cpu_compat=True)
    off = call(svc, "vm.update", name="vm1", cpu_compat=False)
    assert off["changes"] == {"cpu_compat": [True, False]}


def test_cpu_compat_on_create(svc):
    info = create_vm_with_disk(svc, "vm2", cpu_compat=True)
    assert info["cpu_compat"] is True
    with pytest.raises(ValidationError, match="cpu_compat"):
        call(
            svc,
            "vm.create",
            name="vm3",
            os_type="linux",
            memory_mb=1024,
            cpus=1,
            disk_gb=5,
            cpu_compat="sim",
        )
