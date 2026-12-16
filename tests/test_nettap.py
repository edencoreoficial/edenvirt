import os

import pytest

from edenvm_manager.backend import nettap, runtime
from edenvm_manager.core.errors import BackendError
from edenvm_manager.core.models import VMConfig

UID = os.getuid()


def make_iface(root, name, *, flags=None, owner=None, master=None):
    d = root / name
    d.mkdir()
    if flags is not None:
        (d / "tun_flags").write_text(flags + "\n")
    if owner is not None:
        (d / "owner").write_text(f"{owner}\n")
    if master:
        (root / master).mkdir(exist_ok=True)
        (d / "master").symlink_to(f"../{master}")
    return d


@pytest.fixture
def sysfs(tmp_path, monkeypatch):
    monkeypatch.setattr(nettap, "SYSFS_NET", tmp_path)
    return tmp_path


def test_list_taps_only_returns_own_taps(sysfs):
    make_iface(sysfs, "eth0")
    make_iface(sysfs, "tun-x", flags="0x1001", owner=UID)  # tun, não tap
    make_iface(sysfs, "tap-meu", flags="0x1002", owner=UID, master="br-lab")
    make_iface(sysfs, "tap-outro", flags="0x1002", owner=UID + 1)
    make_iface(sysfs, "tap-livre", flags="0x1002", owner=UID)
    assert nettap.list_taps(UID) == [
        {"name": "tap-livre", "bridge": ""},
        {"name": "tap-meu", "bridge": "br-lab"},
    ]


def test_list_taps_without_sysfs(tmp_path, monkeypatch):
    monkeypatch.setattr(nettap, "SYSFS_NET", tmp_path / "nao-existe")
    assert nettap.list_taps(UID) == []


def test_check_tap_ok(sysfs):
    make_iface(sysfs, "tap-lab", flags="0x1002", owner=UID)
    nettap.check_tap("tap-lab", UID)


def test_check_tap_errors_have_corrective_action(sysfs):
    with pytest.raises(BackendError, match="não existe.*edenvm-net setup"):
        nettap.check_tap("tap-lab", UID)
    make_iface(sysfs, "eth9")
    with pytest.raises(BackendError, match="não é um tap"):
        nettap.check_tap("eth9", UID)
    make_iface(sysfs, "tap-outro", flags="0x1002", owner=UID + 7)
    with pytest.raises(BackendError, match="não pertence ao seu usuário"):
        nettap.check_tap("tap-outro", UID)
    make_iface(sysfs, "tap-sem-dono", flags="0x1002", owner=-1)
    with pytest.raises(BackendError, match="não pertence"):
        nettap.check_tap("tap-sem-dono", UID)


def test_check_tap_rejects_path_tricks(sysfs):
    for bad in ("../etc", "a/b", "tap lab", ""):
        with pytest.raises(Exception, match="inválida"):
            nettap.check_tap(bad, UID)


def test_start_checks_tap_before_launching(env, sysfs):
    vm = VMConfig.create(
        "vm1", "linux", 1024, 2, 10, data_root=env.data_root, network_mode="tap", tap="tap-lab"
    )
    with pytest.raises(BackendError, match="não existe"):
        runtime.start(vm, env.rt, env.settings)
    assert not env.rt.pidfile.exists()
