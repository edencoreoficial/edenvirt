import os

import pytest

from edenvirt.backend import nettap, runtime
from edenvirt.core.errors import BackendError
from edenvirt.core.models import VMConfig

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
    with pytest.raises(BackendError, match="não existe.*edenvirt-net setup"):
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


# -- redes host-only ---------------------------------------------------------------
def make_hostonly(root, name, taps, *, owner=UID, busy=()):
    """Bridge `ho-NOME` e seus taps no /sys falso. `busy` lista os taps com QEMU conectado."""
    bridge = root / f"ho-{name}"
    bridge.mkdir(exist_ok=True)
    (bridge / "bridge").mkdir(exist_ok=True)
    for tap in taps:
        d = make_iface(root, tap, flags="0x1002", owner=owner, master=f"ho-{name}")
        (d / "carrier").write_text("1\n" if tap in busy else "0\n")


def test_list_hostonly_counts_free_taps(sysfs):
    make_hostonly(sysfs, "lab", ["ht-lab-01", "ht-lab-02", "ht-lab-03"], busy={"ht-lab-02"})
    make_hostonly(sysfs, "outro", ["ht-outro-01"], owner=UID + 5)  # taps de outro usuário
    make_iface(sysfs, "ho-semtap")
    (sysfs / "ho-semtap" / "bridge").mkdir()
    make_iface(sysfs, "br-eden")  # bridge comum não é rede host-only
    assert nettap.list_hostonly(UID) == [{"name": "lab", "bridge": "ho-lab", "taps": 3, "free": 2}]


def test_pick_hostonly_tap_skips_busy_and_foreign(sysfs):
    make_hostonly(sysfs, "lab", ["ht-lab-01", "ht-lab-02"], busy={"ht-lab-01"})
    make_iface(sysfs, "ht-lab-00", flags="0x1002", owner=UID + 1, master="ho-lab")  # de outro
    assert nettap.pick_hostonly_tap("lab", UID) == "ht-lab-02"


def test_pick_hostonly_tap_unreadable_carrier_counts_as_free(sysfs):
    make_hostonly(sysfs, "lab", ["ht-lab-01"])
    (sysfs / "ht-lab-01" / "carrier").unlink()  # interface baixa: o kernel recusa a leitura
    assert nettap.pick_hostonly_tap("lab", UID) == "ht-lab-01"


def test_pick_hostonly_tap_errors_have_corrective_action(sysfs):
    with pytest.raises(BackendError, match="não existe.*hostonly create"):
        nettap.pick_hostonly_tap("lab", UID)
    make_hostonly(sysfs, "lab", ["ht-lab-01", "ht-lab-02"], busy={"ht-lab-01", "ht-lab-02"})
    with pytest.raises(BackendError, match="todos os 2 taps.*em uso.*--taps N"):
        nettap.pick_hostonly_tap("lab", UID)
    make_hostonly(sysfs, "vazia", [])
    with pytest.raises(BackendError, match="não tem taps do seu usuário"):
        nettap.pick_hostonly_tap("vazia", UID)
    with pytest.raises(Exception, match="inválido"):
        nettap.pick_hostonly_tap("../etc", UID)


def test_start_hostonly_runs_as_tap_without_changing_the_config(env, sysfs, monkeypatch):
    make_hostonly(sysfs, "lab", ["ht-lab-01", "ht-lab-02"], busy={"ht-lab-01"})
    vm = VMConfig.create(
        "vm1", "linux", 1024, 2, 10, data_root=env.data_root, network_mode="hostonly",
        hostonly="lab",
    )  # fmt: skip
    seen = {}

    def fake_start(launch, rt, settings, *, wait):
        seen["net"] = (launch.network.mode, launch.network.tap, launch.network.mac)
        return True

    monkeypatch.setattr(runtime, "_start", fake_start)
    assert runtime.start(vm, env.rt, env.settings) is True
    assert seen["net"] == ("tap", "ht-lab-02", vm.network.mac)  # mesma placa, mesmo MAC
    assert vm.network.mode == "hostonly" and vm.network.tap == ""


def test_start_hostonly_without_network_fails_before_launching(env, sysfs):
    vm = VMConfig.create(
        "vm1", "linux", 1024, 2, 10, data_root=env.data_root, network_mode="hostonly",
        hostonly="lab",
    )  # fmt: skip
    with pytest.raises(BackendError, match="não existe"):
        runtime.start(vm, env.rt, env.settings)
    assert not env.rt.pidfile.exists()


def test_check_hostonly_ignores_busy_taps(sysfs):
    """Criar ou editar uma VM não exige tap livre: só ligar exige."""
    make_hostonly(sysfs, "lab", ["ht-lab-01", "ht-lab-02"], busy={"ht-lab-01", "ht-lab-02"})
    assert len(nettap.check_hostonly("lab", UID)) == 2
    with pytest.raises(BackendError, match="todos os 2 taps.*em uso"):
        nettap.pick_hostonly_tap("lab", UID)


def test_list_taps_hides_the_host_only_pool(sysfs):
    """O modo tap não oferece os taps da reserva host-only (ela escolhe o tap sozinha)."""
    make_hostonly(sysfs, "lab", ["ht-lab-01"])
    make_iface(sysfs, "tap-eden", flags="0x1002", owner=UID, master="br-eden")
    assert [t["name"] for t in nettap.list_taps(UID)] == ["tap-eden"]
