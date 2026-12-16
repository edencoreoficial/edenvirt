from pathlib import Path

import pytest

from edenvm_manager.core.errors import ValidationError
from edenvm_manager.core.models import DiskConfig, NetworkConfig, VMConfig


def make(**kw):
    base = dict(name="vm1", os_type="linux", memory_mb=1024, cpus=2, disk_size_gb=10)
    base.update(kw)
    return VMConfig.create(data_root=Path("/data"), **base)


def test_create_defaults():
    vm = make()
    assert vm.disk.path == Path("/data/vms/vm1/disk.qcow2")
    assert vm.network.mode == "nat"
    assert vm.network.mac.startswith("52:54:00:")
    assert vm.uefi is True and vm.iso is None


def test_roundtrip_dict():
    vm = make(iso="/srv/iso/debian.iso", network_mode="tap", tap="tap-lab", uefi=False)
    assert VMConfig.from_dict(vm.to_dict()) == vm
    assert vm.network.to_dict()["tap"] == "tap-lab"


def test_create_refuses_obsolete_bridge_mode():
    with pytest.raises(ValidationError, match="modo tap|--network tap"):
        make(network_mode="bridge", bridge="br0")


def test_legacy_bridge_config_still_loads():
    net = NetworkConfig.from_dict({"mode": "bridge", "bridge": "br0", "mac": "52:54:00:00:00:01"})
    assert net.mode == "bridge" and net.bridge == "br0" and net.tap == ""


@pytest.mark.parametrize(
    "kw",
    [
        {"mode": "tap"},
        {"mode": "tap", "tap": "tap lab"},
        {"mode": "tap", "tap": "t0", "bridge": "br0"},
        {"mode": "nat", "tap": "t0"},
        {"mode": "bridge", "bridge": "br0", "tap": "t0"},
    ],
)
def test_tap_mode_rules(kw):
    with pytest.raises(ValidationError):
        NetworkConfig(**kw)


def test_mac_is_stable_across_roundtrip():
    vm = make()
    assert VMConfig.from_dict(vm.to_dict()).network.mac == vm.network.mac


def test_legacy_bridge_requires_interface():
    with pytest.raises(ValidationError):
        NetworkConfig(mode="bridge")
    with pytest.raises(ValidationError):
        NetworkConfig(mode="nat", bridge="br0")


@pytest.mark.parametrize(
    "kw",
    [
        {"name": "Bad Name"},
        {"os_type": "macos"},
        {"memory_mb": 10},
        {"cpus": 0},
        {"iso": "relativo.iso"},
        {"iso": "/a,b.iso"},
        {"network_mode": "host"},
    ],
)
def test_create_rejects_invalid(kw):
    with pytest.raises(ValidationError):
        make(**kw)


def test_from_dict_rejects_unknown_and_missing():
    data = make().to_dict()
    with pytest.raises(ValidationError):
        VMConfig.from_dict({**data, "extra": 1})
    with pytest.raises(ValidationError):
        VMConfig.from_dict({k: v for k, v in data.items() if k != "cpus"})
    with pytest.raises(ValidationError):
        VMConfig.from_dict({**data, "disk": {**data["disk"], "x": 1}})


def test_disk_rejects_bad_values():
    with pytest.raises(ValidationError):
        DiskConfig(path="/a/b.qcow2", size_gb=0)
    with pytest.raises(ValidationError):
        DiskConfig(path="/a/b.qcow2", size_gb=10, format="vmdk")
    with pytest.raises(ValidationError):
        DiskConfig(path="b.qcow2", size_gb=10)
