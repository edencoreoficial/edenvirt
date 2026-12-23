from pathlib import Path

import pytest

from edenvirt.core.errors import ValidationError
from edenvirt.core.models import DiskConfig, NetworkConfig, VMConfig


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


def test_create_refuses_old_bridge_interface_option():
    with pytest.raises(ValidationError, match="--network bridge"):
        make(network_mode="bridge", bridge="br0")


def test_create_accepts_new_bridge_mode():
    net = make(network_mode="bridge").network
    assert net.mode == "bridge" and net.bridge == "" and net.mac.startswith("52:54:00:")
    assert "bridge" not in net.to_dict()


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


def test_bridge_interface_only_exists_in_bridge_mode():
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


def test_internal_nic_roundtrip_and_validation():
    from edenvirt.core.errors import ValidationError
    from edenvirt.core.models import InternalConfig, VMConfig

    vm = VMConfig.create("a", "linux", 1024, 1, 5, data_root=Path("/tmp/x"), internal="lab1")
    assert vm.internal is not None and vm.internal.network == "lab1"
    assert vm.internal.mac != vm.network.mac
    again = VMConfig.from_dict(vm.to_dict())
    assert again == vm
    old = VMConfig.create("b", "linux", 1024, 1, 5, data_root=Path("/tmp/x"))
    assert old.internal is None and "internal" not in old.to_dict()
    with pytest.raises(ValidationError):
        InternalConfig(network="../x")
    with pytest.raises(ValidationError, match="rede interna"):
        VMConfig.create("c", "linux", 1024, 1, 5, data_root=Path("/tmp/x"), network_mode="none")
    none_ok = VMConfig.create(
        "d", "linux", 1024, 1, 5, data_root=Path("/tmp/x"), network_mode="none", internal="lab1"
    )
    assert none_ok.network.mode == "none"


def test_hostonly_network_rules():
    from edenvirt.core.models import NetworkConfig

    net = NetworkConfig(mode="hostonly", hostonly="lab-1")
    assert net.to_dict() == {"mode": "hostonly", "mac": net.mac, "hostonly": "lab-1"}
    assert NetworkConfig.from_dict(net.to_dict()) == net
    with pytest.raises(ValidationError, match="obrigatório"):
        NetworkConfig(mode="hostonly")
    with pytest.raises(ValidationError, match="não valem"):
        NetworkConfig(mode="hostonly", hostonly="lab", tap="tap-a")
    with pytest.raises(ValidationError, match="exigem o modo"):
        NetworkConfig(mode="nat", hostonly="lab")
    with pytest.raises(ValidationError, match="só pode ser usado no modo hostonly"):
        NetworkConfig(mode="tap", tap="tap-a", hostonly="lab")
    for bad in ("Lab", "../x", "muito-longo-demais", "a b"):
        with pytest.raises(ValidationError, match="host-only"):
            NetworkConfig(mode="hostonly", hostonly=bad)


def test_cpu_compat_is_off_by_default_and_not_written():
    vm = make()
    assert vm.cpu_compat is False
    assert "cpu_compat" not in vm.to_dict()  # arquivos antigos e novos sem a opção são iguais


def test_cpu_compat_roundtrip_and_validation():
    vm = make(cpu_compat=True)
    assert vm.to_dict()["cpu_compat"] is True
    assert VMConfig.from_dict(vm.to_dict()) == vm
    assert VMConfig.from_dict(make().to_dict()).cpu_compat is False
    data = make().to_dict()
    data["cpu_compat"] = "sim"
    with pytest.raises(ValidationError, match="cpu_compat"):
        VMConfig.from_dict(data)
