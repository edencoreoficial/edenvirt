"""Ponte no Linux: leitura do sysfs, netdev com descritor e comandos da interface gráfica."""

import os

import pytest

from edenvirt.backend import bridged
from edenvirt.core.errors import BackendError, ValidationError
from edenvirt.gui import logic

MAC = "52:54:00:aa:bb:01"
NAME = "ev525400aabb01"


@pytest.fixture
def sysfs(monkeypatch, tmp_path):
    net, dev = tmp_path / "net", tmp_path / "dev"
    net.mkdir()
    dev.mkdir()
    monkeypatch.setattr(bridged, "SYSFS_NET", net)
    monkeypatch.setattr(bridged, "DEV", dev)
    return net, dev


def _card(net, name, *, physical=True, wireless=False):
    card = net / name
    card.mkdir()
    (card / "type").write_text("1\n")
    if physical:
        (card / "device").mkdir()
    if wireless:
        (card / "wireless").mkdir()


def _macvtap(net, dev, card="enp3s0"):
    iface = net / NAME
    iface.mkdir()
    (iface / "ifindex").write_text("7\n")
    (iface / "address").write_text(MAC + "\n")
    (iface / f"lower_{card}").mkdir()
    (dev / "tap7").write_text("")


def test_interface_name_fits_linux_limit():
    assert bridged.interface_name(MAC) == NAME and len(NAME) <= 15


def test_only_wired_physical_cards_are_offered(sysfs):
    net, _ = sysfs
    _card(net, "enp3s0")
    _card(net, "wlp2s0", wireless=True)
    _card(net, "docker0", physical=False)
    assert bridged.list_cards() == ["enp3s0"]


def test_open_bridge_returns_netdev_with_descriptor(sysfs):
    net, dev = sysfs
    _macvtap(net, dev)
    assert bridged.status(MAC, os.getuid()) == {
        "interface": NAME,
        "ready": True,
        "card": "enp3s0",
        "per_vm": True,
    }
    bridge = bridged.open_bridge(MAC, os.getuid())
    try:
        assert bridge.netdev == f"tap,id=net0,fd={bridge.fds[0]}"
    finally:
        bridge.close()


def test_open_bridge_without_interface_tells_what_to_do(sysfs):
    with pytest.raises(BackendError, match="sudo edenvirt-net bridged add"):
        bridged.open_bridge(MAC, os.getuid())


def test_bridge_commands_use_only_validated_values(tmp_path):
    helper = tmp_path / "edenvirt-net"
    helper.write_text("")
    assert logic.bridge_command(MAC, "enp3s0", helpers=(str(helper),)) == [
        "pkexec", str(helper), "bridged", "add", "--iface", "enp3s0", "--mac", MAC,
    ]  # fmt: skip
    assert logic.bridge_command(MAC, helpers=(str(helper),))[2:] == [
        "bridged",
        "remove",
        "--mac",
        MAC,
    ]
    with pytest.raises(ValidationError):
        logic.bridge_command(MAC, "eth0; reboot", helpers=(str(helper),))
    with pytest.raises(ValidationError):
        logic.bridge_command("x", helpers=(str(helper),))


@pytest.mark.parametrize(
    ("code", "stderr", "expected"),
    [
        (127, "Error creating textual authentication agent: no tty\n", "mate-polkit"),
        (127, "Error executing command: No authentication agent found.\n", "mate-polkit"),
        (126, "Error executing command as another user: Request dismissed\n", "cancelada"),
        (127, "Error executing command as another user: Not authorized\n", "cancelada"),
    ],
)
def test_bridge_error_tells_missing_agent_from_cancel(monkeypatch, code, stderr, expected):
    done = logic.subprocess.CompletedProcess([], code, "", stderr)
    monkeypatch.setattr(logic.subprocess, "run", lambda *_a, **_k: done)
    command = ["pkexec", "/usr/sbin/edenvirt-net", "bridged", "remove", "--mac", MAC]
    assert expected in logic.run_bridge_command(command)
