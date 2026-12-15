import tomllib

import pytest

from edenvm_manager.core import toml_io


def test_roundtrip_with_special_characters():
    data = {
        "name": "vm1",
        "note": 'aspas " barra \\ tab \t nova\nlinha \x01 acento é',
        "n": 5,
        "flag": True,
        "disk": {"path": "/a/b", "size_gb": 10},
    }
    assert tomllib.loads(toml_io.dumps(data)) == data


def test_rejects_bad_key_type_and_nesting():
    with pytest.raises(ValueError):
        toml_io.dumps({"bad key": 1})
    with pytest.raises(TypeError):
        toml_io.dumps({"x": 1.5})
    with pytest.raises(TypeError):
        toml_io.dumps({"t": {"inner": {"deep": 1}}})
