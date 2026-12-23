"""Testes do script scripts/edenvirt-net em --dry-run (nada é criado no sistema)."""

import os
import pwd
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "edenvirt-net"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="precisa do bash")


def regular_user() -> str | None:
    for entry in pwd.getpwall():
        if 1000 <= entry.pw_uid < 60000 and entry.pw_name.islower():
            return entry.pw_name
    return None


USER = regular_user()
needs_user = pytest.mark.skipif(USER is None, reason="precisa de um usuário comum (UID >= 1000)")


def net(*args: str, conf: Path | None = None, dry: bool = True):
    cmd = ["bash", str(SCRIPT)]
    if dry:
        cmd.append("--dry-run")
    if conf is not None:
        cmd += ["--conf", str(conf)]
    cmd += list(args)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)  # noqa: S603


@pytest.fixture
def conf(tmp_path):
    return tmp_path / "net.conf"


@needs_user
def test_setup_dry_run_prints_expected_commands(conf):
    r = net("setup", "--user", USER, "--ip", "10.99.0.1/24", conf=conf)
    assert r.returncode == 0, r.stderr
    out = r.stdout
    assert "+ ip link add name br-eden type bridge" in out
    assert "+ ip addr add 10.99.0.1/24 dev br-eden" in out
    assert f"+ ip tuntap add dev tap-eden mode tap user {USER}" in out
    assert "+ ip link set dev tap-eden master br-eden" in out
    assert f"tap tap-eden {USER} br-eden" in out and "bridge br-eden 10.99.0.1/24" in out
    assert not conf.exists()  # dry-run não grava nada


@needs_user
def test_setup_without_ip_has_no_address_and_never_touches_physical_nic(conf):
    r = net("setup", "--user", USER, conf=conf)
    assert r.returncode == 0
    assert "ip addr add" not in r.stdout
    assert "eth" not in r.stdout and "ens" not in r.stdout


@needs_user
@pytest.mark.parametrize(
    "args",
    [
        ["--bridge", "br0;reboot"],
        ["--bridge", "br 0"],
        ["--bridge", "../x"],
        ["--bridge", "nome-de-interface-longo"],
        ["--tap", "t$(touch /tmp/pwn)"],
        ["--tap", ""],
        ["--ip", "999.1.1.1/24"],
        ["--ip", "127.0.0.1/8"],
        ["--ip", "10.0.0.1/31"],
        ["--ip", "10.0.0.1/24; reboot"],
        ["--bridge", "x", "--tap", "x"],
    ],
)
def test_setup_rejects_bad_input(conf, args):
    r = net("setup", "--user", USER, *args, conf=conf)
    assert r.returncode == 1
    assert "ERRO" in r.stderr
    assert "+ ip" not in r.stdout
    assert not Path("/tmp/pwn").exists()


@pytest.mark.parametrize("user", ["root", "naoexiste", "daemon", "UPPER", "a;b", "-x"])
def test_setup_rejects_bad_users(conf, user):
    r = net("setup", "--user", user, conf=conf)
    assert r.returncode == 1 and "ERRO" in r.stderr and "+ ip" not in r.stdout


def test_setup_without_sudo_user_asks_for_user(conf, monkeypatch):
    monkeypatch.delenv("SUDO_USER", raising=False)
    r = net("setup", conf=conf)
    assert r.returncode == 1 and "--user" in r.stderr


@needs_user
def test_sudo_user_is_the_default(conf, monkeypatch):
    monkeypatch.setenv("SUDO_USER", USER)
    r = net("setup", conf=conf)
    assert r.returncode == 0 and f"user {USER}" in r.stdout


def test_conf_option_requires_dry_run(conf):
    r = net("list", conf=conf, dry=False)
    assert r.returncode == 1 and "--dry-run" in r.stderr


@pytest.mark.skipif(os.getuid() == 0, reason="como root o teste não se aplica")
def test_real_run_requires_root():
    r = net("apply", dry=False)
    assert r.returncode == 1 and "root" in r.stderr


@needs_user
def test_conf_parser_is_strict_and_never_executes(conf, tmp_path):
    marker = tmp_path / "pwn"
    bad_lines = [
        f"tap tap1 {USER} br0; touch {marker}",
        f"tap tap$(touch {marker}) {USER} br0",
        f"tap tap1 {USER} br0 extra campos",
        "bridge br0 300.1.1.1/24",
        "bridge br0 10.0.0.1/24 sobra",
        "route 1.2.3.4",
        "tap tap1 UPPER br0",
    ]
    for line in bad_lines:
        conf.write_text(line + "\n")
        r = net("list", conf=conf)
        assert r.returncode == 1, line
        assert "ERRO" in r.stderr, line
        assert not marker.exists(), line


@needs_user
def test_list_reads_conf_with_comments(conf):
    conf.write_text(f"# nota\n\nbridge br-eden 10.99.0.1/24\ntap tap-eden {USER} br-eden\n")
    r = net("list", conf=conf)
    assert r.returncode == 0
    assert "br-eden" in r.stdout and "tap-eden" in r.stdout and USER in r.stdout


def test_list_empty_suggests_setup(conf):
    r = net("list", conf=conf)
    assert r.returncode == 0 and "setup" in r.stdout


@needs_user
def test_apply_recreates_everything_from_conf(conf):
    conf.write_text(f"bridge br-eden -\ntap tap-eden {USER} br-eden\n")
    r = net("apply", conf=conf)
    assert r.returncode == 0
    assert "+ ip link add name br-eden type bridge" in r.stdout
    assert "+ ip link set dev br-eden up" in r.stdout
    assert f"+ ip tuntap add dev tap-eden mode tap user {USER}" in r.stdout


@needs_user
def test_remove_only_touches_what_it_created(conf):
    conf.write_text(f"bridge br-eden -\ntap tap-eden {USER} br-eden\n")
    r = net("remove", "--tap", "eth0", conf=conf)
    assert r.returncode == 1 and "não foi criado" in r.stderr
    r = net("remove", "--bridge", "eth0", conf=conf)
    assert r.returncode == 1 and "não foi criada" in r.stderr
    r = net("remove", "--bridge", "br-eden", conf=conf)
    assert r.returncode == 1 and "ainda há taps" in r.stderr
    r = net("remove", "--tap", "tap-eden", conf=conf)
    assert r.returncode == 0 and "tap 'tap-eden' removido" in r.stdout
    r = net("remove", "--tap", "a", "--bridge", "b", conf=conf)
    assert r.returncode == 1


@needs_user
def test_add_tap_requires_name_and_uses_default_bridge(conf):
    r = net("add-tap", "--user", USER, conf=conf)
    assert r.returncode == 1 and "--tap" in r.stderr
    r = net("add-tap", "--user", USER, "--tap", "tap-b", conf=conf)
    assert r.returncode == 0
    assert "+ ip link set dev tap-b master br-eden" in r.stdout


def test_unknown_command_and_option(conf):
    assert net("explode", conf=conf).returncode == 1
    assert net("setup", "--nope", conf=conf).returncode == 1
    r = net("--help")
    assert r.returncode == 0 and "setup" in r.stdout


@needs_user
def test_hostonly_create_dry_run_builds_isolated_bridge_and_tap_pool(conf):
    r = net("hostonly", "create", "lab", "--user", USER, "--taps", "3", conf=conf)
    assert r.returncode == 0, r.stderr
    out = r.stdout
    assert "+ ip link add name ho-lab type bridge" in out
    assert "+ ip addr add 10.99.0.1/24 dev ho-lab" in out
    for number in ("01", "02", "03"):
        assert f"+ ip tuntap add dev ht-lab-{number} mode tap user {USER}" in out
        assert f"+ ip link set dev ht-lab-{number} master ho-lab" in out
    assert "ht-lab-04" not in out
    for forbidden in ("forwarding", "iptables", "nft", "masquerade", "eth", "ens"):
        assert forbidden not in out


@needs_user
def test_hostonly_create_uses_the_given_ip_and_default_tap_count(conf):
    r = net("hostonly", "create", "dev", "--user", USER, "--ip", "10.50.0.1/24", conf=conf)
    assert r.returncode == 0, r.stderr
    assert "+ ip addr add 10.50.0.1/24 dev ho-dev" in r.stdout
    assert "ht-dev-08" in r.stdout and "ht-dev-09" not in r.stdout


@needs_user
@pytest.mark.parametrize(
    "args",
    [
        ["create"],
        ["create", "Lab"],
        ["create", "a;reboot"],
        ["create", "../x"],
        ["create", "nome-longo-demais"],
        ["create", "lab", "--taps", "0"],
        ["create", "lab", "--taps", "17"],
        ["create", "lab", "--taps", "x"],
        ["create", "lab", "--ip", "999.1.1.1/24"],
        ["create", "lab", "--ip", "127.0.0.1/8"],
        ["delete"],
        ["delete", "../x"],
        ["inventada"],
        [],
    ],
)
def test_hostonly_rejects_bad_input(conf, args):
    r = (
        net("hostonly", *args, "--user", USER, conf=conf)
        if args[:1] == ["create"]
        else net("hostonly", *args, conf=conf)
    )
    assert r.returncode != 0 and "ERRO" in r.stderr


def test_hostonly_list_and_delete_follow_the_conf(conf):
    conf.write_text(
        "# teste\nbridge ho-lab 10.99.0.1/24\nbridge br-eden -\n"
        "tap ht-lab-01 alguem ho-lab\ntap ht-lab-02 alguem ho-lab\n"
    )
    conf.chmod(0o644)
    r = net("hostonly", "list", conf=conf)
    assert r.returncode == 0 and "lab" in r.stdout and "10.99.0.1/24" in r.stdout
    assert "br-eden" not in r.stdout  # bridge comum não aparece como host-only
    d = net("hostonly", "delete", "lab", conf=conf)
    assert d.returncode == 0, d.stderr
    assert "ip tuntap" not in d.stdout  # em --dry-run nada existe; só atualiza o registro
    assert "ht-lab-01" not in d.stdout
    unknown = net("hostonly", "delete", "outra", conf=conf)
    assert unknown.returncode != 0 and "não foi criada" in unknown.stderr


@needs_user
def test_bridged_add_dry_run_uses_the_vm_mac(conf):
    r = net(
        "bridged", "add", "--iface", "enp3s0", "--mac", "52:54:00:AA:BB:01", "--user", USER,
        conf=conf,
    )  # fmt: skip
    assert r.returncode == 0, r.stderr
    assert (
        "ip link add link enp3s0 name ev525400aabb01 address 52:54:00:aa:bb:01 "
        "type macvtap mode bridge"
    ) in r.stdout
    assert f"macvtap ev525400aabb01 {USER} enp3s0 52:54:00:aa:bb:01" in r.stdout


@needs_user
@pytest.mark.parametrize("mac", ["00:11:22:33:44:55", "52:54:00:zz:00:01", "52:54:00:00:00:01;id"])
def test_bridged_refuses_foreign_or_broken_mac(conf, mac):
    r = net("bridged", "add", "--iface", "eth0", "--mac", mac, "--user", USER, conf=conf)
    assert r.returncode != 0 and "ip link add" not in r.stdout
