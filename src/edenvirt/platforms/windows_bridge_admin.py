"""Configurador da ponte no Windows (edenvirt-bridge.exe): a única parte que roda elevada.

Segurança por Design
- Privilégios: administrador, só durante a configuração; depois o programa termina.
  Verbos fechados: setup, on, off, remove. A placa é escolhida por GUID e conferida no
  sistema; a quantidade de adaptadores vai de 1 a 4.
- Arquivos sensíveis: não lê configuração, variável de ambiente nem arquivo do usuário.
  Lê os arquivos do driver na própria pasta (em `Program Files`) e grava só em
  HKLM\\SOFTWARE\\EdenCore\\EdenVirt\\Bridge e no log de eventos do Windows.
- Mitigação: programas do Windows chamados por caminho absoluto, em lista e sem shell;
  SHA-256 dos arquivos do driver conferido antes de instalar; só mexe nos adaptadores
  EdenVirtTap; na placa escolhida, desliga o checksum feito pelo hardware (com ele a
  ponte não recebe DHCP) e devolve ao remover; deixa os adaptadores EdenVirtTap sempre
  conectados (sem isso a VM em ponte não recebe DHCP); o PowerShell roda sem perfil, só com os
  módulos do Windows, e só recebe GUID, nome de propriedade e valor conferidos por
  expressão regular; desfaz os adaptadores novos se a instalação falhar; só apaga a ponte de
  rede cujos membros sejam apenas a placa escolhida e os adaptadores EdenVirtTap. Se o
  computador perder o endereço IPv4 ou o
  gateway depois de montar a ponte, desfaz tudo sozinho.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from .windows_bridge import (
    ADAPTER_NAMES,
    BRIDGE_BY_HAND,
    BRIDGE_IN_USE,
    BUSY,
    CONFIG_KEY,
    GUID_RE,
    MAX_ADAPTERS,
    NETWORK_LOST,
    BridgeConfig,
    NetDevice,
    net_devices,
    own_adapters,
    read_config,
    wired_cards,
)
from .windows_hnet import HNetBridge
from .windows_netstatus import NetStatus, net_status

OK, BAD_ARGS, NOT_ADMIN, NO_CARD, BAD_DRIVER, INSTALL_FAILED, FAILED = 0, 2, 3, 4, 5, 6, 8
NETWORK_WAIT = 60  # segundos para a ponte receber IPv4 e gateway
NETWORK_STABLE = 5  # leituras boas seguidas; logo após o netsh o estado antigo ainda aparece

# tap-windows6 9.27.0 oficial (amd64), de github.com/OpenVPN/tap-windows6/releases
DRIVER_FILES = {
    "OemVista.inf": "1327ab3a8c50691f04bea8e2ca356c5b604092a719e219464f8cc4b42e192de9",
    "tap0901.cat": "ee062e5ef2743ceab10c64830e4cefe52e35cc1ece85947ac4e61ddd1c0b05f7",
    "tap0901.sys": "581dcaace05d5c1ac9512457ff50565aca5d904d2c209bd3fc369ca4d4a0d2b1",
    "devcon.exe": "bee3a63db18565ab77ad5714594b658c1d47c7e475009b25d430df9ed634ea46",
}

OFFLOAD_RE = re.compile(r"(\*(?:IP|TCP|UDP)ChecksumOffloadIPv[46])=([0-3])")

Runner = Callable[[Sequence[str]], "tuple[int, str]"]


class ConfigureError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


def _run(command: Sequence[str]) -> tuple[int, str]:
    done = subprocess.run(  # noqa: S603
        list(command), capture_output=True, timeout=90, check=False, creationflags=0x08000000
    )
    return done.returncode, (done.stdout + done.stderr).decode("utf-8", errors="replace")


def _system32() -> Path:
    import ctypes

    buffer = ctypes.create_unicode_buffer(260)
    kernel32 = ctypes.WinDLL("kernel32")  # type: ignore[attr-defined,unused-ignore]
    if not kernel32.GetSystemDirectoryW(buffer, 260):
        raise ConfigureError(FAILED, "pasta do sistema não encontrada")
    return Path(buffer.value)


def _is_admin() -> bool:
    import ctypes

    return bool(ctypes.windll.shell32.IsUserAnAdmin())  # type: ignore[attr-defined,unused-ignore]


def write_config(config: BridgeConfig) -> None:
    import winreg

    access = winreg.KEY_WRITE | winreg.KEY_WOW64_64KEY  # type: ignore[attr-defined,unused-ignore]
    with winreg.CreateKeyEx(  # type: ignore[attr-defined,unused-ignore]
        winreg.HKEY_LOCAL_MACHINE,  # type: ignore[attr-defined,unused-ignore]
        CONFIG_KEY,
        0,
        access,
    ) as key:
        values: tuple[tuple[str, int, object], ...] = (
            ("Adapters", winreg.REG_MULTI_SZ, list(config.adapters)),  # type: ignore[attr-defined,unused-ignore]
            ("Card", winreg.REG_SZ, config.card),  # type: ignore[attr-defined,unused-ignore]
            ("CreatedBridge", winreg.REG_SZ, config.created_bridge),  # type: ignore[attr-defined,unused-ignore]
            ("Enabled", winreg.REG_DWORD, int(config.enabled)),  # type: ignore[attr-defined,unused-ignore]
            ("Bridged", winreg.REG_MULTI_SZ, list(config.bridged)),  # type: ignore[attr-defined,unused-ignore]
            ("Offload", winreg.REG_MULTI_SZ, list(config.offload)),  # type: ignore[attr-defined,unused-ignore]
        )
        for name, kind, value in values:
            winreg.SetValueEx(key, name, 0, kind, value)  # type: ignore[attr-defined,unused-ignore]


def delete_config() -> None:
    import winreg

    try:
        winreg.DeleteKeyEx(  # type: ignore[attr-defined,unused-ignore]
            winreg.HKEY_LOCAL_MACHINE,  # type: ignore[attr-defined,unused-ignore]
            CONFIG_KEY,
            winreg.KEY_WOW64_64KEY,  # type: ignore[attr-defined,unused-ignore]
            0,
        )
    except FileNotFoundError:
        pass


class Configurator:
    def __init__(
        self,
        driver_dir: Path,
        system32: Path,
        *,
        run: Runner = _run,
        devices: Callable[[], list[NetDevice]] = net_devices,
        load: Callable[[], BridgeConfig] = read_config,
        save: Callable[[BridgeConfig], None] = write_config,
        clear: Callable[[], None] = delete_config,
        pause: Callable[[float], None] = time.sleep,
        status: Callable[[], list[NetStatus]] = net_status,
        warn: Callable[[str], None] = lambda message: _event(message, error=True),
        bridge: HNetBridge | None = None,
    ) -> None:
        self.driver_dir = driver_dir
        self.netsh = str(system32 / "netsh.exe")
        self.pnputil = str(system32 / "pnputil.exe")
        self.powershell = str(system32 / "WindowsPowerShell" / "v1.0" / "powershell.exe")
        self.run, self.devices, self.pause = run, devices, pause
        self.load, self.save, self.clear = load, save, clear
        self.status, self.warn = status, warn
        self.bridge = bridge or HNetBridge(pause)

    # -- passos ---------------------------------------------------------------
    def verify_driver(self) -> None:
        for name, expected in DRIVER_FILES.items():
            try:
                digest = hashlib.sha256((self.driver_dir / name).read_bytes()).hexdigest()
            except OSError as exc:
                raise ConfigureError(BAD_DRIVER, f"falta o arquivo {name}") from exc
            if digest != expected:
                raise ConfigureError(BAD_DRIVER, f"SHA-256 diferente em {name}")

    def _tap_guids(self) -> set[str]:
        return {d.guid for d in self.devices() if d.is_tap}

    def _set_admin(self, name: str, state: str) -> None:
        code, out = self.run(
            [self.netsh, "interface", "set", "interface", f"name={name}", f"admin={state}"]
        )
        if code != 0:
            raise ConfigureError(FAILED, f"netsh não alterou '{name}': {out.strip()}")

    def _try_enable(self, name: str) -> None:
        """Na configuração o adaptador já costuma estar habilitado, e há Windows em que o
        netsh responde "a conexão não existe" mesmo assim. Tenta, registra e segue: se ele
        estiver mesmo desabilitado, a montagem da ponte falha logo depois.
        """
        for attempt in range(3):
            try:
                self._set_admin(name, "enabled")
                return
            except ConfigureError as exc:
                if attempt == 2:
                    self.warn(f"ponte: aviso, segui sem ativar o adaptador: {exc}")
                else:
                    self.pause(2)

    def _remove_device(self, device: NetDevice) -> None:
        code, out = self.run([self.pnputil, "/remove-device", device.instance_id])
        if code not in (0, 3010):
            raise ConfigureError(FAILED, f"pnputil não removeu '{device.name}': {out.strip()}")

    def _create_adapter(self, name: str) -> NetDevice:
        before = self._tap_guids()
        code, out = self.run(
            [
                str(self.driver_dir / "devcon.exe"),
                "install",
                str(self.driver_dir / "OemVista.inf"),
                "tap0901",
            ]
        )
        if code not in (0, 1):  # 1 = pede reinicialização
            raise ConfigureError(INSTALL_FAILED, f"devcon falhou: {out.strip()}")
        for _ in range(30):
            new = [d for d in self.devices() if d.is_tap and d.guid not in before]
            if new:
                break
            self.pause(0.5)
        else:
            raise ConfigureError(INSTALL_FAILED, "o adaptador novo não apareceu")
        device = new[0]
        code, out = self.run(
            [self.netsh, "interface", "set", "interface", f"name={device.name}", f"newname={name}"]
        )
        if code != 0:
            self._remove_device(device)
            raise ConfigureError(INSTALL_FAILED, f"não foi possível renomear: {out.strip()}")
        return replace(device, name=name)

    # -- ponte de rede --------------------------------------------------------
    def _powershell(self, body: str) -> tuple[int, str]:
        script = '$env:PSModulePath="$PSHOME\\Modules";$ErrorActionPreference="Stop";' + body
        return self.run([self.powershell, "-NoProfile", "-NonInteractive", "-Command", script])

    def _bound(self, component: str) -> list[str]:
        """GUIDs dos adaptadores com o protocolo ligado, em qualquer idioma do Windows."""
        code, out = self._powershell(
            f"Get-NetAdapterBinding -ComponentID {component}|Where-Object Enabled|"
            "ForEach-Object{(Get-NetAdapter -Name "
            "([WildcardPattern]::Escape($_.Name))).InterfaceGuid}"
        )
        return GUID_RE.findall(out) if code == 0 else []

    def _bridge_adapters(self) -> list[str]:
        """As pontes de rede que existem agora."""
        return self._bound("ms_bridge")

    def _members(self) -> set[str]:
        """Adaptadores que estão dentro de uma ponte."""
        return {g.lower() for g in self._bound("ms_implat")}

    def _has_card_mac(self, bridge: str, card: str) -> bool:
        """Com o MAC da placa na ponte, a VM não recebe DHCP (visto no Windows 10 e 11)."""
        code, out = self._powershell(
            "Get-NetAdapter|ForEach-Object{$_.InterfaceGuid+'='+$_.MacAddress}"
        )
        pairs = (line.strip().split("=", 1) for line in out.splitlines() if "=" in line)
        macs = {g.lower(): mac for g, mac in pairs} if code == 0 else {}
        mac = macs.get(bridge.lower())
        return bool(mac) and mac == macs.get(card.lower())

    def _wait_bridge(self) -> str:
        for _ in range(10):
            found = self._bridge_adapters()
            if found:
                return found[0]
            self.pause(2)
        raise OSError("a ponte criada não apareceu")

    def _drop_bad_bridge(self, card: str, count: int, devices: list[NetDevice]) -> None:
        """Apaga a ponte só nossa que está incompleta ou com o MAC da placa, e espera a placa
        voltar à rede: é essa a rede "de antes" que a proteção vai exigir depois.
        """
        mine = {d.name: d.guid.lower() for d in own_adapters(devices)}
        members, bridges = self._members(), self._bridge_adapters()
        if not bridges or not members or not members <= {card.lower(), *mine.values()}:
            return
        wanted = {card.lower(), *(mine.get(name, name) for name in ADAPTER_NAMES[:count])}
        if members == wanted and not self._has_card_mac(bridges[0], card):
            return
        try:
            self.bridge.destroy()
        except OSError as exc:
            raise ConfigureError(BRIDGE_BY_HAND, f"não apaguei a ponte errada: {exc}") from exc
        for _ in range(NETWORK_WAIT):
            if any(s.guid.lower() == card.lower() and s.gateway for s in self.status()):
                return
            self.pause(1)

    def _join_bridge(self, config: BridgeConfig) -> BridgeConfig:
        wanted = {config.card.lower(), *(g.lower() for g in config.adapters)}
        members, bridges = self._members(), self._bridge_adapters()
        if bridges and members == wanted:
            return config  # já está como deve (a errada saiu em _drop_bad_bridge)
        creating = False
        try:
            if bridges:  # ponte com outros adaptadores, de quem usa o computador: só junta
                for guid in (*config.adapters, config.card):
                    if guid.lower() not in members:
                        self.bridge.add(guid)
                return config
            creating = True
            # O TAP primeiro: a ponte herda o MAC dele e o deixa em modo promíscuo.
            self.bridge.create([*config.adapters, config.card])
            config = replace(config, created_bridge=self._wait_bridge(), bridged=config.adapters)
            self.save(config)
        except OSError as exc:
            if creating:  # não deixa uma ponte pela metade
                try:
                    self.bridge.destroy()
                except OSError as again:
                    self.warn(f"ponte: aviso, não apaguei a ponte incompleta: {again}")
            raise ConfigureError(BRIDGE_BY_HAND, f"o Windows não montou a ponte: {exc}") from exc
        return config

    # -- checksum da placa ----------------------------------------------------
    def _adapter_script(self, card: str, body: str) -> tuple[int, str]:
        """Roda `body` com $n = nome da placa de GUID `card` (conferido antes de entrar)."""
        if not GUID_RE.fullmatch(card):
            return 1, "placa inválida"
        script = (
            '$env:PSModulePath="$PSHOME\\Modules";$ErrorActionPreference="Stop";'
            f"$a=Get-NetAdapter|Where-Object{{$_.InterfaceGuid -eq '{card}'}};"
            "$n=[WildcardPattern]::Escape($a.Name);"
        ) + body
        return self.run([self.powershell, "-NoProfile", "-NonInteractive", "-Command", script])

    def _offload_on(self, card: str) -> dict[str, str]:
        """Propriedades de checksum ligadas na placa, com o valor de cada uma."""
        code, out = self._adapter_script(
            card,
            "Get-NetAdapterAdvancedProperty -Name $n|"
            "Where-Object{$_.RegistryKeyword -like '*ChecksumOffload*' -and "
            "$_.RegistryValue[0] -ne '0'}|"
            "ForEach-Object{$_.RegistryKeyword+'='+$_.RegistryValue[0]}",
        )
        if code != 0:
            self.warn(f"ponte: aviso, não li o checksum da placa: {out.strip()}")
            return {}
        return dict(m.groups() for line in out.split() if (m := OFFLOAD_RE.fullmatch(line)))

    def _set_offload(self, card: str, values: dict[str, str]) -> bool:
        if not values:
            return True
        code, out = self._adapter_script(
            card,
            ";".join(
                f"Set-NetAdapterAdvancedProperty -Name $n -RegistryKeyword '{name}' "
                f"-RegistryValue {value}"
                for name, value in values.items()
            ),
        )
        if code != 0:
            self.warn(f"ponte: aviso, não alterei o checksum da placa: {out.strip()}")
        return code == 0

    @staticmethod
    def _saved_offload(config: BridgeConfig) -> dict[str, str]:
        matches = (OFFLOAD_RE.fullmatch(item) for item in config.offload)
        return dict(m.groups() for m in matches if m)

    def _stay_connected(self, device: NetDevice) -> None:
        """Sem VM ligada o TAP fica "desconectado", e a ponte montada assim não passa o
        tráfego da VM depois (visto em Windows 10 e 11). Vale antes de entrar na ponte.
        """
        code, out = self._adapter_script(
            device.guid,
            "Set-NetAdapterAdvancedProperty -Name $n -RegistryKeyword 'MediaStatus' "
            "-RegistryValue 1",
        )
        if code != 0:
            self.warn(f"ponte: aviso, '{device.name}' não ficou sempre conectado: {out.strip()}")

    # -- rede do computador ---------------------------------------------------
    def _baseline(self, card: str) -> NetStatus:
        """A rede da placa antes de mexer: nela mesma ou na ponte que já a contém."""
        # Com a placa numa ponte (mesmo feita à mão), o IP do computador está na ponte.
        wanted = [card, self.load().created_bridge, *self._bridge_adapters()]
        entries = {s.guid.lower(): s for s in self.status()}
        for guid in wanted:
            if guid and guid.lower() in entries:
                return entries[guid.lower()]
        raise ConfigureError(
            FAILED,
            "não foi possível ler a rede da placa; nada foi alterado. "
            "Remova a ponte e configure de novo",
        )

    def _network_back(self, before: NetStatus, ignore: str = "") -> bool:
        """Espera o computador ter de novo o que tinha (IPv4 e, se havia, gateway).

        `ignore` é a placa que entrou na ponte: o endereço que ainda aparecer nela não vale.
        """
        if not before.address:
            return True  # a placa já estava sem rede: não há o que perder
        bridges = {g.lower() for g in self._bridge_adapters()}
        good = 0
        for _ in range(NETWORK_WAIT):
            ok = False
            for now in self.status():
                guid = now.guid.lower()
                if guid == ignore.lower():
                    continue
                same = now.mac == before.mac or guid in bridges or guid == before.guid.lower()
                ok = ok or bool(same and now.address and (now.gateway or not before.gateway))
            good = good + 1 if ok else 0
            if good >= NETWORK_STABLE:
                return True
            self.pause(1)
        return False

    def _undo_if_offline(self, before: NetStatus, card: str) -> None:
        if self._network_back(before, ignore=card):
            return
        addressing = "DHCP" if before.dhcp else "IP fixo"
        try:  # o registro nunca pode impedir o desfazer
            self.warn(f"ponte: diagnóstico antes de desfazer: {self._seen(before, card)}")
        except (OSError, subprocess.SubprocessError):
            pass
        self.remove()
        restored = "a rede voltou" if self._network_back(before) else "a rede NÃO voltou"
        raise ConfigureError(
            NETWORK_LOST,
            f"a ponte ficou sem IPv4 ou gateway (placa com {addressing}); desfeita, {restored}",
        )

    def _seen(self, before: NetStatus, card: str) -> str:
        """O que havia quando a ponte foi recusada. Sem endereços (ver Segurança por Design)."""
        lines = [f"pontes={self._bridge_adapters()}"]
        for now in self.status():
            lines.append(
                f"{now.guid}: placa={'sim' if now.guid.lower() == card.lower() else 'não'} "
                f"mac_igual={'sim' if now.mac == before.mac else 'não'} "
                f"ipv4={'sim' if now.address else 'não'} "
                f"gateway={'sim' if now.gateway else 'não'}"
            )
        return "; ".join(lines)

    # -- verbos ---------------------------------------------------------------
    def setup(self, card: str, count: int) -> None:
        if not GUID_RE.fullmatch(card) or not 1 <= count <= MAX_ADAPTERS:
            raise ConfigureError(BAD_ARGS, "placa ou quantidade inválida")
        devices = self.devices()
        if card.lower() not in {d.guid.lower() for d in wired_cards(devices)}:
            raise ConfigureError(NO_CARD, "placa não encontrada")
        self.verify_driver()
        self._drop_bad_bridge(card, count, devices)
        before = self._baseline(card)
        adapters = {d.name: d for d in own_adapters(devices)}
        created: list[NetDevice] = []
        try:
            for name in ADAPTER_NAMES[:count]:
                if name not in adapters:
                    adapters[name] = self._create_adapter(name)
                    created.append(adapters[name])
        except ConfigureError:
            for device in created:
                self._remove_device(device)
            raise
        for name in ADAPTER_NAMES[count:]:
            if name in adapters:
                self._remove_device(adapters.pop(name))
        chosen = [adapters[name] for name in ADAPTER_NAMES[:count]]
        for device in chosen:
            self._try_enable(device.name)
            self._stay_connected(device)
        old = self.load()
        guids = tuple(d.guid for d in chosen)
        created_bridge, members = old.created_bridge, old.bridged
        if created_bridge and old.card.lower() != card.lower():
            # Troca de placa numa ponte nossa: desfaz e monta de novo com a placa escolhida.
            try:
                self.bridge.destroy()
            except OSError as exc:
                self.warn(f"ponte: aviso, não apaguei a ponte anterior: {exc}")
            created_bridge, members = "", ()
        same_card = old.card.lower() == card.lower()
        if old.card and not same_card:
            self._set_offload(old.card, self._saved_offload(old))
        found = self._offload_on(card)
        original = {**found, **(self._saved_offload(old) if same_card else {})}
        config = BridgeConfig(
            adapters=guids,
            card=card,
            created_bridge=created_bridge,
            enabled=True,
            bridged=tuple(g for g in members if g in guids),
            offload=tuple(f"{name}={value}" for name, value in original.items()),
        )
        self.save(config)  # antes de mexer na placa, para "remove" sempre saber devolver
        if found:
            self._set_offload(card, dict.fromkeys(found, "0"))
            self.pause(3)  # a placa reinicia ao mudar a propriedade
            self._network_back(before)
        try:
            self._join_bridge(config)
        finally:
            # Também no caminho de erro: a ponte pode ter sido criada pela metade.
            if self.load().created_bridge:
                self._undo_if_offline(before, card)

    def switch(self, enabled: bool) -> None:
        mine = own_adapters(self.devices())
        if not mine:
            raise ConfigureError(FAILED, "a ponte ainda não foi configurada")
        # Desligar só registra: desabilitar um adaptador que está na ponte já deixou o computador
        # sem rede. Ligar ainda habilita, para desfazer o que versões anteriores desabilitaram.
        if enabled:
            for device in mine:
                self._try_enable(device.name)
        self.save(replace(self.load(), enabled=enabled))

    def remove(self) -> None:
        config = self.load()
        left_over = ""
        wanted = {config.card.lower(), *(d.guid.lower() for d in own_adapters(self.devices()))}
        members = self._members()
        # Só apaga a ponte que é apenas nossa (placa e EdenVirtTap), feita por nós ou à mão.
        if members and members <= wanted and self._bridge_adapters():
            try:
                self.bridge.destroy()
            except OSError as exc:
                self.warn(f"ponte: aviso, não apaguei a ponte de rede: {exc}")
            self.pause(5)  # o Windows leva uns segundos para soltar a placa
        # Placa ainda em ponte: religar o checksum ou apagar o TAP agora deixa o computador sem
        # rede. Não mexe em mais nada e pede para excluir a ponte.
        if config.card and config.card.lower() in self._members():
            raise ConfigureError(BRIDGE_IN_USE, "a placa ainda está em ponte; nada foi alterado")
        if not self._set_offload(config.card, self._saved_offload(config)):
            left_over = left_over or (
                "reative o checksum em Propriedades avançadas da placa de rede"
            )
        for device in own_adapters(self.devices()):
            self._remove_device(device)
        self.clear()
        if left_over:
            raise ConfigureError(FAILED, left_over)


def parse(arguments: Sequence[str]) -> tuple[str, str, int]:
    """(verbo, placa, quantidade). Qualquer coisa fora do formato exato é recusada."""
    args = list(arguments)
    if len(args) == 1 and args[0] in ("on", "off", "remove"):
        return args[0], "", 0
    if (
        len(args) == 5
        and args[0] == "setup"
        and args[1] == "--card"
        and args[3] == "--adapters"
        and GUID_RE.fullmatch(args[2])
        and args[4] in ("1", "2", "3", "4")
    ):
        return "setup", args[2], int(args[4])
    raise ConfigureError(BAD_ARGS, "use: setup --card {GUID} --adapters 1..4 | on | off | remove")


def _event(message: str, *, error: bool) -> None:
    try:
        import ctypes

        advapi = ctypes.WinDLL("advapi32")  # type: ignore[attr-defined,unused-ignore]
        advapi.RegisterEventSourceW.restype = ctypes.c_void_p
        advapi.ReportEventW.argtypes = [
            ctypes.c_void_p, ctypes.c_uint16, ctypes.c_uint16, ctypes.c_uint32, ctypes.c_void_p,
            ctypes.c_uint16, ctypes.c_uint32, ctypes.POINTER(ctypes.c_wchar_p), ctypes.c_void_p,
        ]  # fmt: skip
        advapi.DeregisterEventSource.argtypes = [ctypes.c_void_p]
        source = advapi.RegisterEventSourceW(None, "EdenVirt")
        if not source:
            return
        texts = (ctypes.c_wchar_p * 1)(message[:2000])
        advapi.ReportEventW(source, 1 if error else 4, 0, 1, None, 1, 0, texts, None)
        advapi.DeregisterEventSource(source)
    except (OSError, AttributeError):
        pass


def _acquire_lock() -> bool:
    """Trava entre processos: só um configurador mexe na rede por vez.

    O Windows libera a trava quando o processo termina.
    """
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined,unused-ignore]
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel32.CreateMutexW(None, False, "Global\\EdenCore.EdenVirt.Bridge")
    return bool(handle) and ctypes.get_last_error() != 183  # type: ignore[attr-defined,unused-ignore]


def main(argv: Sequence[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    try:
        verb, card, count = parse(arguments)
        if not _is_admin():
            return NOT_ADMIN
        if not _acquire_lock():
            _event(f"ponte: '{verb}' recusado, há outra alteração em andamento", error=True)
            return BUSY
        driver_dir = Path(sys.executable).resolve().parent / "tap"
        configurator = Configurator(driver_dir, _system32())
        if verb == "setup":
            configurator.setup(card, count)
        elif verb == "remove":
            configurator.remove()
        else:
            configurator.switch(verb == "on")
    except ConfigureError as exc:
        _event(f"ponte: {exc}", error=True)
        return exc.code
    except (OSError, subprocess.SubprocessError) as exc:
        _event(f"ponte: falha inesperada: {exc}", error=True)
        return FAILED
    _event(f"ponte: '{verb}' concluído", error=False)
    return OK
