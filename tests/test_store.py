import stat
from pathlib import Path

import pytest

from edenvm_manager.core.errors import StoreError, ValidationError
from edenvm_manager.core.models import VMConfig
from edenvm_manager.core.store import VMStore


def make(name="vm1", memory_mb=1024):
    return VMConfig.create(name, "linux", memory_mb, 2, 10, data_root=Path("/data"))


@pytest.fixture
def store(tmp_path):
    return VMStore(tmp_path / "cfg")


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


def test_save_and_load(store):
    vm = make()
    assert store.save(vm) is True
    assert store.load("vm1") == vm
    assert store.list_names() == ["vm1"]


def test_permissions(store):
    store.save(make())
    assert mode(store.path_for("vm1")) == 0o600
    assert mode(store.path_for("vm1").parent) == 0o700


def test_save_same_content_is_noop(store):
    vm = make()
    store.save(vm)
    assert store.save(vm) is False
    assert not store.backup_path_for("vm1").exists()


def test_refuses_overwrite_without_flag(store):
    store.save(make())
    other = VMConfig.from_dict({**make(memory_mb=2048).to_dict()})
    with pytest.raises(StoreError):
        store.save(other)


def test_overwrite_creates_backup_and_rollback_restores(store):
    v1 = make(memory_mb=1024)
    v2 = VMConfig.from_dict({**v1.to_dict(), "memory_mb": 4096})
    store.save(v1)
    assert store.save(v2, overwrite=True) is True
    assert mode(store.backup_path_for("vm1")) == 0o600
    assert store.load("vm1").memory_mb == 4096
    restored = store.rollback("vm1")
    assert restored == v1
    assert store.load("vm1") == v1


def test_rollback_without_backup(store):
    store.save(make())
    with pytest.raises(StoreError):
        store.rollback("vm1")


def test_rollback_refuses_corrupted_backup(store):
    v1 = make()
    store.save(v1)
    store.save(VMConfig.from_dict({**v1.to_dict(), "cpus": 4}), overwrite=True)
    store.backup_path_for("vm1").write_text("isto = [não é toml", encoding="utf-8")
    with pytest.raises(StoreError):
        store.rollback("vm1")
    assert store.load("vm1").cpus == 4


def test_load_missing_and_corrupted(store):
    with pytest.raises(StoreError):
        store.load("nada")
    store.save(make())
    store.path_for("vm1").write_text("lixo ===", encoding="utf-8")
    with pytest.raises(StoreError, match="corrompida"):
        store.load("vm1")


def test_load_rejects_name_mismatch(store):
    store.save(make("vm1"))
    store.path_for("vm2").write_text(
        store.path_for("vm1").read_text(encoding="utf-8"), encoding="utf-8"
    )
    with pytest.raises(StoreError, match="declara"):
        store.load("vm2")


def test_invalid_names_never_touch_filesystem(store):
    for bad in ("../x", "a/b", "", "VM"):
        with pytest.raises(ValidationError):
            store.path_for(bad)


def test_delete_and_list(store):
    store.save(make("a"))
    store.save(make("b"))
    assert store.list_names() == ["a", "b"]
    assert store.delete("a") is True
    assert store.delete("a") is False
    assert store.list_names() == ["b"]


def test_no_temp_files_left(store):
    store.save(make())
    leftovers = [
        p.name for p in store.path_for("vm1").parent.iterdir() if p.name.startswith(".tmp")
    ]
    assert leftovers == []
