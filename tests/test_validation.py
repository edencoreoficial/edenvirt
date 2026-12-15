from pathlib import Path

import pytest

from edenvm_manager.core.errors import ValidationError
from edenvm_manager.core.validation import (
    generate_mac,
    validate_cpus,
    validate_disk_gb,
    validate_iface,
    validate_mac,
    validate_memory_mb,
    validate_name,
    validate_path,
    validate_snapshot_name,
)


@pytest.mark.parametrize("name", ["vm1", "debian-13", "a", "lab_01", "0abc"])
def test_name_valid(name):
    assert validate_name(name) == name


@pytest.mark.parametrize(
    "name",
    ["", "VM", "-vm", "_vm", "vm,id=x", "../x", "a b", "vm;ls", "a" * 33, "vm\n", 5, None],
)
def test_name_invalid(name):
    with pytest.raises(ValidationError):
        validate_name(name)


def test_memory_limits():
    assert validate_memory_mb(256) == 256
    for bad in (255, 2_000_000, "1024", 1024.0, True):
        with pytest.raises(ValidationError):
            validate_memory_mb(bad)


def test_cpus_and_disk_limits():
    assert validate_cpus(1) == 1
    assert validate_disk_gb(20) == 20
    for func, bad in ((validate_cpus, 0), (validate_cpus, 257), (validate_disk_gb, 0)):
        with pytest.raises(ValidationError):
            func(bad)


def test_mac():
    assert validate_mac("52:54:00:AA:BB:CC") == "52:54:00:aa:bb:cc"
    for bad in ("52:54:00:aa:bb", "zz:54:00:aa:bb:cc", "01:00:5e:00:00:01", "", 5):
        with pytest.raises(ValidationError):
            validate_mac(bad)


def test_generate_mac_is_valid_and_unicast():
    mac = generate_mac()
    assert mac.startswith("52:54:00:")
    assert validate_mac(mac) == mac


def test_iface():
    assert validate_iface("br0") == "br0"
    for bad in ("", "br0,x=1", "a" * 16, "-br", "br 0"):
        with pytest.raises(ValidationError):
            validate_iface(bad)


def test_snapshot_name():
    assert validate_snapshot_name("antes-do-update_1.0") == "antes-do-update_1.0"
    for bad in ("", "a;b", "-d", "x" * 65, "a b"):
        with pytest.raises(ValidationError):
            validate_snapshot_name(bad)


def test_path_valid():
    assert validate_path("/srv/iso/debian.iso") == Path("/srv/iso/debian.iso")


@pytest.mark.parametrize(
    "bad",
    ["", "relativo/x.iso", "/a/../b", "/a,b", "/a\nb", "/a\x00b", "/a\x7fb", 5, None],
)
def test_path_invalid(bad):
    with pytest.raises(ValidationError):
        validate_path(bad)
