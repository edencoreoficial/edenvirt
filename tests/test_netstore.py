import stat

import pytest

from edenvirt.core.errors import StoreError, ValidationError
from edenvirt.core.netstore import NetStore


def test_create_list_delete(tmp_path):
    store = NetStore(tmp_path)
    assert store.list_names() == []
    store.create("lab1")
    store.create("lab2")
    assert store.list_names() == ["lab1", "lab2"]
    assert store.exists("lab1")
    path = store.path_for("lab1")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert store.delete("lab1") is True
    assert store.delete("lab1") is False
    assert store.list_names() == ["lab2"]


def test_duplicate_and_invalid_names(tmp_path):
    store = NetStore(tmp_path)
    store.create("lab1")
    with pytest.raises(StoreError, match="já existe"):
        store.create("lab1")
    for bad in ("../x", "A b", "", "x" * 40):
        with pytest.raises(ValidationError):
            store.create(bad)


def test_foreign_files_are_ignored(tmp_path):
    store = NetStore(tmp_path)
    store.create("lab1")
    folder = store.path_for("lab1").parent
    (folder / "lixo.txt").write_text("x")
    (folder / "outra.toml").write_text('name = "diferente"\n')
    (folder / "quebrada.toml").write_text("isto não é toml [[[")
    assert store.list_names() == ["lab1"]
