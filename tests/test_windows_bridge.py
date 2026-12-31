"""Ponte no Windows com o sistema simulado: nada aqui toca em rede ou registro."""

from dataclasses import replace
from pathlib import Path

import pytest

from edenvirt.backend import bridged
from edenvirt.core.errors import BackendError, ValidationError
from edenvirt.gui import logic
from edenvirt.platforms import windows_bridge as wb
from edenvirt.platforms import windows_bridge_admin as admin
from edenvirt.platforms import windows_netstatus as ns

CARD = "{92145683-D1AD-4887-BA44-9B2A6A29B8F1}"
BRIDGE = "{5F2845CB-7ADA-44F5-AF2C-2BD9D2B94AB1}"


def guid(n: int) -> str:
    return f"{{00000000-0000-0000-0000-{n:012d}}}"


def card(name="Ethernet", media=14, chars=0x84, gid=CARD, component="pci\\ven_10ec"):
    return wb.NetDevice(gid, name, component, 6, media, chars, "PCI\\X")


def online(gid=CARD, mac="a8a1592cfb5f", address="192.168.20.10", gateway="192.168.20.1"):
    return ns.NetStatus(gid, mac, True, address, gateway)


def tap(name, n):
    return wb.NetDevice(guid(n), name, "root\\tap0901", 53, 0, 0x81, f"ROOT\\NET\\000{n}")


class FakeSystem:
    """netsh, devcon, pnputil e a interface de ponte de mentira, com o estado que mudariam."""

    def __init__(self, devices, bridges=(), bridge_supported=True):
        self.devices = list(devices)
        self.bridges = list(bridges)
        self.bridge_supported = bridge_supported
        self.commands: list[list[str]] = []
        self.config = wb.BridgeConfig()
        self.counter = 10
        self.warnings: list[str] = []
        self.bridge_gets_ip = True
        self.members = {guid(98)} if bridges else set()  # adaptadores dentro da ponte
        self.card_mac_on_bridge = False  # ponte montada na ordem errada
        self.fail_after_create = False

    def status(self):
        if not self.bridges:
            return [online()]
        if self.config.created_bridge or self.bridges == [BRIDGE]:
            found = (
                online(BRIDGE) if self.bridge_gets_ip else online(BRIDGE, address="", gateway="")
            )
            return [found]
        return [online(self.bridges[0])]

    def run(self, command):
        cmd = [str(c) for c in command]
        self.commands.append(cmd)
        program = Path(cmd[0]).name
        if "ms_implat" in cmd[-1]:
            return 0, "\n".join(self.members)
        if "ms_bridge" in cmd[-1]:
            return 0, "\n".join(self.bridges)
        if "InterfaceGuid+'='" in cmd[-1]:
            own = "CARD" if self.card_mac_on_bridge else "TAP"
            return 0, "\n".join([f"{CARD}=CARD", *(f"{b}={own}" for b in self.bridges)])
        if program == "devcon.exe":
            self.counter += 1
            self.devices.append(tap(f"Ethernet {self.counter}", self.counter))
        elif program == "pnputil.exe":
            self.devices = [d for d in self.devices if d.instance_id != cmd[2]]
        elif cmd[1:4] == ["interface", "set", "interface"] and cmd[5].startswith("newname="):
            old, new = cmd[4].removeprefix("name="), cmd[5].removeprefix("newname=")
            self.devices = [
                wb.NetDevice(d.guid, new, d.component_id, d.if_type, d.media,
                             d.characteristics, d.instance_id) if d.name == old else d
                for d in self.devices
            ]  # fmt: skip
        return 0, ""

    # -- interface de ponte ----------------------------------------------------
    def _hnet(self, *call):
        if not self.bridge_supported:
            raise OSError("interface de ponte indisponível")
        self.commands.append(["hnet", *call])

    def create(self, adapters):
        self._hnet("create", *adapters)
        self.bridges = [BRIDGE]
        self.members = {a.lower() for a in adapters}
        self.card_mac_on_bridge = False
        if self.fail_after_create:
            raise OSError("conflito")

    def add(self, adapter):
        self._hnet("add", adapter)
        self.members.add(adapter.lower())

    def destroy(self):
        self._hnet("destroy")
        self.bridges, self.members = [], set()

    def hnet(self):
        return [c[1:] for c in self.commands if c[0] == "hnet"]

    def configurator(self, tmp_path):
        obj = admin.Configurator(
            tmp_path,
            Path("/sys32"),
            run=self.run,
            devices=lambda: list(self.devices),
            load=lambda: self.config,
            save=lambda c: setattr(self, "config", c),
            clear=lambda: setattr(self, "config", wb.BridgeConfig()),
            pause=lambda _s: None,
            status=self.status,
            warn=self.warnings.append,
            bridge=self,
        )
        obj.verify_driver = lambda: None
        return obj

    def taps(self):
        return sorted(d.name for d in self.devices if d.is_tap)


def test_only_wired_physical_cards():
    devices = [card(), card("Wi-Fi", media=9), card("VMnet8", chars=0x81), tap("EdenVirtTap", 1)]
    assert [d.name for d in wb.wired_cards(devices)] == ["Ethernet"]


def test_vpn_adapters_are_never_ours():
    vpn = tap("OpenVPN Connect", 7)
    assert [d.name for d in wb.own_adapters([vpn, tap("EdenVirtTap", 1)])] == ["EdenVirtTap"]


def test_setup_creates_adapters_and_bridge(tmp_path):
    system = FakeSystem([card(), tap("OpenVPN Connect", 1)])
    system.configurator(tmp_path).setup(CARD, 2)
    assert system.taps() == ["EdenVirtTap", "EdenVirtTap2", "OpenVPN Connect"]
    assert system.config.created_bridge == BRIDGE and system.config.enabled
    assert set(system.config.bridged) == set(system.config.adapters)
    # O TAP vai primeiro: com a placa na frente, a ponte sai com o MAC dela e a VM fica sem DHCP.
    assert system.hnet() == [["create", *system.config.adapters, CARD]]


def test_remove_only_touches_what_we_created(tmp_path):
    system = FakeSystem([card(), tap("OpenVPN Connect", 1)])
    configurator = system.configurator(tmp_path)
    configurator.setup(CARD, 1)
    configurator.remove()
    assert system.taps() == ["OpenVPN Connect"] and system.bridges == []
    assert system.config == wb.BridgeConfig()


def test_bridge_with_other_adapters_is_reused_and_kept(tmp_path):
    system = FakeSystem([card()], bridges=[guid(99)])
    configurator = system.configurator(tmp_path)
    configurator.setup(CARD, 1)
    assert system.config.created_bridge == ""
    assert [c[0] for c in system.hnet()] == ["add", "add"]
    with pytest.raises(admin.ConfigureError) as error:
        configurator.remove()
    assert error.value.code == wb.BRIDGE_IN_USE and system.bridges == [guid(99)]


def test_windows_that_refuses_the_bridge_asks_for_the_manual_step(tmp_path):
    system = FakeSystem([card()], bridge_supported=False)
    with pytest.raises(admin.ConfigureError) as error:
        system.configurator(tmp_path).setup(CARD, 1)
    assert error.value.code == wb.BRIDGE_BY_HAND
    assert system.taps() == ["EdenVirtTap"] and system.config.enabled


@pytest.mark.parametrize("bad", [tap("EdenVirtTap", 1).guid, guid(50)])
def test_setup_refuses_a_card_that_is_not_wired(tmp_path, bad):
    system = FakeSystem([card(), tap("EdenVirtTap", 1)])
    with pytest.raises(admin.ConfigureError) as error:
        system.configurator(tmp_path).setup(bad, 1)
    assert error.value.code == admin.NO_CARD and system.commands == []


def test_tampered_driver_is_refused(tmp_path):
    for name in admin.DRIVER_FILES:
        (tmp_path / name).write_bytes(b"trocado")
    real = admin.Configurator(tmp_path, Path("/sys32"), run=lambda _c: (0, ""))
    with pytest.raises(admin.ConfigureError) as error:
        real.verify_driver()
    assert error.value.code == admin.BAD_DRIVER


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["status"],
        ["on", "extra"],
        ["setup", "--card", "Ethernet", "--adapters", "1"],
        ["setup", "--card", CARD, "--adapters", "9"],
        ["setup", "--card", CARD + " & calc", "--adapters", "1"],
    ],
)
def test_configurator_accepts_only_the_exact_format(arguments):
    with pytest.raises(admin.ConfigureError):
        admin.parse(arguments)
    assert admin.main(arguments) == admin.BAD_ARGS


def test_gui_arguments_match_what_the_configurator_accepts():
    for verb in ("setup", "on", "off", "remove"):
        assert admin.parse(logic.windows_bridge_arguments(verb, CARD, 2))[0] == verb
    with pytest.raises(ValidationError):
        logic.windows_bridge_arguments("setup", "x", 1)


@pytest.fixture
def windows(monkeypatch):
    devices = [card(), tap("EdenVirtTap", 1), tap("EdenVirtTap2", 2)]
    config = wb.BridgeConfig(adapters=(guid(1), guid(2)), card=CARD, enabled=True)
    monkeypatch.setattr(bridged, "_on_windows", lambda: True)
    monkeypatch.setattr(wb, "net_devices", lambda: devices)
    monkeypatch.setattr(wb, "read_config", lambda: config)
    monkeypatch.setattr(wb, "configurator", lambda: Path("edenvirt-bridge.exe"))
    monkeypatch.setattr(wb, "bridge_exists", lambda: None)  # sem consultar o Windows real


def test_each_running_vm_gets_a_free_adapter(windows):
    first = bridged.open_bridge("52:54:00:00:00:01", -1)
    assert first.netdev == "tap,id=net0,ifname=EdenVirtTap" and first.fds == ()
    second = bridged.open_bridge("52:54:00:00:00:02", -1, busy=frozenset({first.adapter}))
    assert second.adapter == "EdenVirtTap2"
    with pytest.raises(BackendError, match="em uso"):
        bridged.open_bridge(
            "52:54:00:00:00:03", -1, busy=frozenset({"EdenVirtTap", "EdenVirtTap2"})
        )


def test_windows_status_is_per_computer(windows):
    info = bridged.status("52:54:00:00:00:01", -1)
    assert info["ready"] and info["card"] == "Ethernet" and info["per_vm"] is False
    assert info["adapters"] == 2


def test_changing_the_card_rebuilds_our_bridge(tmp_path):
    other = guid(42)
    system = FakeSystem([card(), card("Ethernet 2", gid=other)])
    configurator = system.configurator(tmp_path)
    configurator.setup(CARD, 1)
    system.commands.clear()
    configurator.setup(other, 1)
    assert system.hnet() == [["destroy"], ["create", *system.config.adapters, other]]


def test_bridge_without_ip_is_undone(tmp_path):
    system = FakeSystem([card(), tap("OpenVPN Connect", 1)])
    system.bridge_gets_ip = False
    with pytest.raises(admin.ConfigureError) as error:
        system.configurator(tmp_path).setup(CARD, 2)
    assert error.value.code == wb.NETWORK_LOST and "a rede voltou" in str(error.value)
    assert system.bridges == [] and system.taps() == ["OpenVPN Connect"]
    assert system.config == wb.BridgeConfig()


def test_half_built_bridge_is_destroyed(tmp_path):
    system = FakeSystem([card()])
    system.fail_after_create = True
    with pytest.raises(admin.ConfigureError) as error:
        system.configurator(tmp_path).setup(CARD, 1)
    assert error.value.code == wb.BRIDGE_BY_HAND and system.bridges == []


def test_unreadable_network_changes_nothing(tmp_path):
    system = FakeSystem([card()])
    configurator = system.configurator(tmp_path)
    configurator.status = list
    with pytest.raises(admin.ConfigureError, match="nada foi alterado"):
        configurator.setup(CARD, 1)
    assert system.taps() == [] and system.bridges == []


def test_adapter_structure_matches_windows_x64():
    import ctypes

    if ctypes.sizeof(ctypes.c_void_p) == 8:
        assert ctypes.sizeof(ns._Address) == 48
        assert ctypes.sizeof(ns._Adapter) == 704
    assert ns._usable(b"169.254.1.2") == "" and ns._usable(b"10.0.0.2") == "10.0.0.2"


def test_address_left_on_the_card_does_not_count(tmp_path):
    system = FakeSystem([card()])
    configurator = system.configurator(tmp_path)

    def stale():
        if not system.bridges:
            return [online()]
        return [online(), online(BRIDGE, address="", gateway="")]

    configurator.status = stale
    with pytest.raises(admin.ConfigureError) as error:
        configurator.setup(CARD, 1)
    assert error.value.code == wb.NETWORK_LOST and system.bridges == []


def test_setup_goes_on_when_netsh_refuses_to_enable(tmp_path):
    system = FakeSystem([card()])
    real_run = system.run

    def refuse_enable(command):
        if list(command[-1:]) == ["admin=enabled"]:
            return 1, "Esta conexão de rede não existe."
        return real_run(command)

    system.run = refuse_enable
    system.configurator(tmp_path).setup(CARD, 1)
    assert system.bridges == [BRIDGE] and len(system.warnings) == 1


def test_remove_after_the_bridge_was_deleted_by_hand(tmp_path):
    system = FakeSystem([card()])
    configurator = system.configurator(tmp_path)
    configurator.setup(CARD, 1)
    system.bridges, system.members = [], set()
    system.commands.clear()
    configurator.remove()
    assert system.hnet() == []
    assert system.taps() == [] and system.config == wb.BridgeConfig()


def test_missing_bridge_is_reported_before_starting_a_vm(windows, monkeypatch):
    monkeypatch.setattr(wb, "bridge_exists", lambda: False)
    info = bridged.status("52:54:00:00:00:01", -1)
    assert info["missing"] and not info["ready"]
    with pytest.raises(BackendError, match="não existe mais"):
        bridged.open_bridge("52:54:00:00:00:01", -1)


def test_vm_in_bridge_mode_is_told_to_use_nat_without_the_configurator(windows, monkeypatch):
    monkeypatch.setattr(wb, "configurator", lambda: None)
    with pytest.raises(BackendError, match="mude a rede para NAT"):
        bridged.open_bridge("52:54:00:00:00:01", -1)


def by_hand(tmp_path):
    """Windows 10: o netsh não monta a ponte e a pessoa junta a placa e o TAP à mão."""
    system = FakeSystem([card()], bridge_supported=False)
    configurator = system.configurator(tmp_path)
    with pytest.raises(admin.ConfigureError):
        configurator.setup(CARD, 1)
    system.bridges = [BRIDGE]
    system.members = {CARD.lower(), *(g.lower() for g in system.config.adapters)}
    system.commands.clear()
    return system, configurator


def test_remove_touches_nothing_while_the_card_is_in_a_bridge_we_cannot_delete(tmp_path):
    """Religar o checksum ou apagar o TAP com a placa na ponte deixa o computador sem rede."""
    system, configurator = by_hand(tmp_path)
    saved = system.config
    with pytest.raises(admin.ConfigureError) as error:
        configurator.remove()
    assert error.value.code == wb.BRIDGE_IN_USE
    assert system.taps() == ["EdenVirtTap"] and system.config == saved
    assert not [c for c in system.commands if "Set-NetAdapter" in c[-1] or "pnputil" in c[0]]


def test_remove_works_after_the_bridge_is_deleted_by_hand(tmp_path):
    system, configurator = by_hand(tmp_path)
    system.bridges, system.members = [], set()
    configurator.remove()
    assert system.taps() == [] and system.config == wb.BridgeConfig()


def test_switching_off_never_touches_the_adapters(tmp_path):
    """Desabilitar o TAP que está na ponte já derrubou a rede do computador."""
    system, configurator = by_hand(tmp_path)
    configurator.switch(False)
    assert not system.config.enabled
    assert not [c for c in system.commands if c[1:3] == ["interface", "set"]]


def test_switching_on_goes_on_when_netsh_refuses(tmp_path):
    system, configurator = by_hand(tmp_path)
    real_run = system.run
    system.run = lambda c: (1, "não existe") if "admin=enabled" in c else real_run(c)
    configurator.switch(True)
    assert system.config.enabled


def test_configure_succeeds_when_the_bridge_was_already_made_by_hand(tmp_path):
    system, configurator = by_hand(tmp_path)
    configurator.setup(CARD, 1)  # sem o aviso de "monte a ponte"
    assert system.config.enabled
    assert system.hnet() == []


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"enabled": False}, "está desligada.*'Ligar'"),
        ({"adapters": (), "card": ""}, "não foi configurada.*'Configurar'"),
        ({"card": guid(99)}, "placa da ponte não foi encontrada.*'Configurar'"),
    ],
)
def test_vm_start_says_why_the_bridge_is_not_ready(windows, monkeypatch, changes, expected):
    config = replace(wb.read_config(), **changes)
    monkeypatch.setattr(wb, "read_config", lambda: config)
    with pytest.raises(BackendError, match=expected):
        bridged.open_bridge("52:54:00:00:00:01", -1)


def test_configure_reads_the_network_from_a_bridge_netsh_cannot_list(tmp_path):
    """Windows 10: sem 'netsh bridge list', o IP do computador está só na Ponte de Rede."""
    system, configurator = by_hand(tmp_path)
    configurator.status = lambda: [online(BRIDGE)]
    system.config = wb.BridgeConfig()  # a ponte foi feita antes de o EdenVirt gravar algo
    configurator.setup(CARD, 1)
    assert system.config.enabled and system.config.card == CARD


def test_remove_deletes_a_bridge_made_by_hand(tmp_path):
    system, configurator = by_hand(tmp_path)
    system.bridge_supported = True
    configurator.remove()
    assert system.hnet() == [["destroy"]]
    assert system.taps() == [] and system.config == wb.BridgeConfig()


def test_configure_rebuilds_a_bridge_that_took_the_card_mac(tmp_path):
    system, configurator = by_hand(tmp_path)
    system.bridge_supported = system.card_mac_on_bridge = True
    configurator.setup(CARD, 1)
    assert system.hnet() == [["destroy"], ["create", *system.config.adapters, CARD]]


def test_rebuilding_a_bridge_without_ip_still_undoes_if_the_computer_goes_offline(tmp_path):
    """A rede "de antes" é a da placa, não a da ponte quebrada (que está sem IP)."""
    system, configurator = by_hand(tmp_path)
    system.bridge_supported = system.card_mac_on_bridge = True
    system.bridge_gets_ip = False

    def status():
        if not system.bridges:
            return [online()]
        return [online(BRIDGE, address="", gateway="")]

    configurator.status = status
    with pytest.raises(admin.ConfigureError) as error:
        configurator.setup(CARD, 1)
    assert error.value.code == wb.NETWORK_LOST and system.bridges == []
