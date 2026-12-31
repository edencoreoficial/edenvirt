"""Com o checksum calculado pela placa, a ponte não recebe DHCP: desligar e depois devolver."""

from pathlib import Path

import pytest
from test_windows_bridge import CARD, FakeSystem, card, guid

from edenvirt.platforms import windows_bridge as wb
from edenvirt.platforms import windows_bridge_admin as admin

UDP = "*UDPChecksumOffloadIPv4"
TCP = "*TCPChecksumOffloadIPv4"


class OffloadSystem(FakeSystem):
    """FakeSystem com uma placa que, como no hardware, não recebe DHCP com offload ligado."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.offload = {CARD: {UDP: "3", TCP: "3"}, guid(42): {UDP: "1"}}

    def run(self, command):
        script = str(command[-1])
        if "ChecksumOffload" not in script and "MediaStatus" not in script:
            return super().run(command)
        self.commands.append([str(c) for c in command])
        if "MediaStatus" in script:
            return 0, ""
        values = next(v for g, v in self.offload.items() if g in script)
        if "Set-NetAdapterAdvancedProperty" in script:
            for name in values:
                for value in "0123":
                    if f"'{name}' -RegistryValue {value}" in script:
                        values[name] = value
            return 0, ""
        return 0, "".join(f"{n}={v}\r\n" for n, v in values.items() if v != "0")

    def status(self):
        found = super().status()
        if self.bridges and self.offload[self.config.card][UDP] != "0":
            return [wb_status for wb_status in found if wb_status.guid not in self.bridges]
        return found


def test_setup_turns_offload_off_and_remove_gives_it_back(tmp_path):
    system = OffloadSystem([card()])
    configurator = system.configurator(tmp_path)
    configurator.setup(CARD, 1)
    assert system.offload[CARD] == {UDP: "0", TCP: "0"}
    assert system.config.offload == (f"{UDP}=3", f"{TCP}=3")
    configurator.remove()
    assert system.offload[CARD] == {UDP: "3", TCP: "3"}


def test_running_setup_again_keeps_the_original_values(tmp_path):
    system = OffloadSystem([card()])
    configurator = system.configurator(tmp_path)
    configurator.setup(CARD, 1)
    configurator.setup(CARD, 2)
    assert system.config.offload == (f"{UDP}=3", f"{TCP}=3")


def test_changing_the_card_gives_the_old_one_its_offload_back(tmp_path):
    system = OffloadSystem([card(), card("Ethernet 2", gid=guid(42))])
    configurator = system.configurator(tmp_path)
    configurator.setup(CARD, 1)
    configurator.setup(guid(42), 1)
    assert system.offload[CARD] == {UDP: "3", TCP: "3"}
    assert system.offload[guid(42)] == {UDP: "0"}


def test_offload_comes_back_when_the_bridge_is_undone(tmp_path):
    system = OffloadSystem([card()])
    system.bridge_gets_ip = False
    with pytest.raises(admin.ConfigureError) as error:
        system.configurator(tmp_path).setup(CARD, 1)
    assert error.value.code == wb.NETWORK_LOST
    assert system.offload[CARD] == {UDP: "3", TCP: "3"}


def test_powershell_does_not_load_modules_from_the_user(tmp_path):
    system = OffloadSystem([card()])
    system.configurator(tmp_path).setup(CARD, 1)
    scripts = [c[-1] for c in system.commands if Path(c[0]).name == "powershell.exe"]
    assert scripts and all(s.startswith('$env:PSModulePath="$PSHOME\\Modules"') for s in scripts)
    assert all("-NoProfile" in c for c in system.commands if Path(c[0]).name == "powershell.exe")


def test_tampered_stored_value_never_reaches_powershell(tmp_path):
    system = OffloadSystem([card()])
    system.config = wb.BridgeConfig(card=CARD, offload=("x'; calc; '=3", f"{UDP}=3; calc"))
    system.configurator(tmp_path).remove()
    assert not any("calc" in " ".join(c) for c in system.commands)


@pytest.mark.parametrize("bridge_supported", [True, False])
def test_adapters_stay_connected_before_the_bridge(tmp_path, bridge_supported):
    """Com o adaptador "desconectado" ao entrar na ponte, a VM não recebe DHCP.

    Sem `netsh bridge` (Windows 10) a ponte é montada à mão, e o ajuste tem de valer igual.
    """
    system = FakeSystem([card()], bridge_supported=bridge_supported)
    configurator = system.configurator(tmp_path)
    if bridge_supported:
        configurator.setup(CARD, 2)
    else:
        with pytest.raises(admin.ConfigureError):
            configurator.setup(CARD, 2)
    commands = [" ".join(c) for c in system.commands]
    create = next((i for i, c in enumerate(commands) if c.startswith("hnet create")), len(commands))
    for adapter in system.config.adapters:
        connected = [
            i
            for i, c in enumerate(commands)
            if adapter in c and "-RegistryKeyword 'MediaStatus' -RegistryValue 1" in c
        ]
        assert connected and connected[0] < create
