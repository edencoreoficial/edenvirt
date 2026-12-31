"""Modo ponte: a VM aparece na rede física como outro computador.

No Windows a ponte usa adaptadores TAP (um por VM ligada), preparados pelo
configurador; aqui só se lê a situação e se escolhe um adaptador livre.

No Linux:

Segurança por Design
- Privilégios: nenhum. A interface macvtap de cada VM é criada uma vez pelo
  administrador (`edenvirt-net bridged add`), que entrega o /dev/tapN ao usuário.
  Aqui só se lê /sys/class/net e se abre esse dispositivo, já com o sandbox do QEMU
  completo: o QEMU recebe o descritor pronto.
- Arquivos sensíveis: /dev/tapN (dono: o usuário, modo 600) e /sys (só leitura).
- Mitigação: o nome da interface é derivado do MAC já validado (não vem do usuário);
  só abre se a interface for macvtap, tiver exatamente o MAC da VM e o dispositivo
  pertencer ao usuário do daemon.
- Exposição: com a ponte, outros computadores da LAN alcançam a VM, e a VM alcança
  a LAN. O computador hospedeiro não conversa com a VM por essa interface.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core.errors import BackendError, ValidationError
from ..core.validation import validate_iface, validate_mac
from ..platforms import current, windows_bridge

SYSFS_NET = Path("/sys/class/net")
DEV = Path("/dev")
MAC_PREFIX = "52:54:00:"
_ETHERNET = "1"


@dataclass(frozen=True)
class Bridge:
    """Dispositivo da ponte, pronto para o QEMU (descritor no Linux, adaptador no Windows)."""

    netdev: str
    fds: tuple[int, ...] = ()
    adapter: str = ""

    def close(self) -> None:
        for fd in self.fds:
            os.close(fd)


def interface_name(mac: str) -> str:
    """Nome da interface macvtap de uma VM: 'ev' e os 12 dígitos do MAC (14 caracteres)."""
    return "ev" + validate_mac(mac).replace(":", "")


def _read(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def _on_windows() -> bool:
    return current().name == "windows"


def list_cards() -> list[str]:
    """Placas físicas cabeadas, onde uma ponte pode ser criada."""
    if _on_windows():
        return [d.name for d in windows_bridge.wired_cards(windows_bridge.net_devices())]
    try:
        names = sorted(p.name for p in SYSFS_NET.iterdir())
    except OSError:
        return []
    cards = []
    for name in names:
        try:
            validate_iface(name)
        except ValidationError:
            continue
        base = SYSFS_NET / name
        wireless = (base / "wireless").exists() or (base / "phy80211").exists()
        if (base / "device").exists() and _read(base / "type") == _ETHERNET and not wireless:
            cards.append(name)
    return cards


def _device(name: str) -> Path | None:
    index = _read(SYSFS_NET / name / "ifindex")
    return DEV / f"tap{index}" if index.isdigit() else None


def card_ids() -> dict[str, str]:
    """No Windows, o GUID de cada placa (é o que o configurador aceita)."""
    if not _on_windows():
        return {}
    return {d.name: d.guid for d in windows_bridge.wired_cards(windows_bridge.net_devices())}


def _windows_status() -> dict[str, Any]:
    devices = windows_bridge.net_devices()
    config = windows_bridge.read_config()
    mine = windows_bridge.own_adapters(devices)
    card = next((d.name for d in devices if d.guid.lower() == config.card.lower()), "")
    ready = bool(mine) and config.enabled and bool(card)
    # A configuração pode sobreviver à ponte (apagada em "Conexões de Rede").
    missing = bool(mine) and windows_bridge.bridge_exists() is False
    return {
        "interface": ", ".join(d.name for d in mine),
        "ready": ready and not missing,
        "missing": missing,
        "card": card,
        "per_vm": False,  # a ponte é do computador, não de cada VM
        "enabled": config.enabled,
        "configured": bool(mine) and bool(config.card),
        "adapters": len(mine),
    }


def status(mac: str, uid: int) -> dict[str, Any]:
    """Situação da ponte de um MAC: se existe, sobre qual placa e se o usuário pode abrir."""
    if _on_windows():
        return _windows_status()
    name = interface_name(mac)
    base = SYSFS_NET / name
    result: dict[str, Any] = {"interface": name, "ready": False, "card": "", "per_vm": True}
    if _read(base / "address").lower() != mac.lower():
        return result
    for link in base.glob("lower_*"):
        result["card"] = link.name.removeprefix("lower_")
    device = _device(name)
    try:
        result["ready"] = (
            bool(result["card"]) and device is not None and device.stat().st_uid == uid
        )
    except OSError:
        pass
    return result


def _open_windows(busy: frozenset[str]) -> Bridge:
    if windows_bridge.configurator() is None:
        raise BackendError(
            "a ponte no Windows só funciona com o EdenVirt instalado para todos os usuários. "
            "Reinstale assim ou, com a VM desligada, mude a rede para NAT em 'Editar'"
        )
    info = _windows_status()
    if info["missing"]:
        raise BackendError(
            "a ponte de rede do Windows não existe mais. Na janela, selecione a VM, clique "
            "em 'Ponte' e em 'Configurar'"
        )
    if not info["ready"]:
        where = "Na janela, selecione a VM, clique em 'Ponte' e em "
        if not info["configured"]:
            raise BackendError(f"a ponte ainda não foi configurada. {where}'Configurar'")
        if not info["enabled"]:
            raise BackendError(f"a ponte está desligada. {where}'Ligar'")
        raise BackendError(f"a placa da ponte não foi encontrada. {where}'Configurar'")
    mine = windows_bridge.own_adapters(windows_bridge.net_devices())
    free = next((d.name for d in mine if d.name not in busy), "")
    if not free:
        raise BackendError(
            f"os {len(mine)} adaptadores da ponte estão em uso por outras VMs ligadas. "
            "Desligue uma delas, ou configure mais adaptadores no botão 'Ponte'"
        )
    return Bridge(netdev=f"tap,id=net0,ifname={free}", adapter=free)


def open_bridge(mac: str, uid: int, busy: frozenset[str] = frozenset()) -> Bridge:
    """Abre o dispositivo da ponte da VM, ou levanta BackendError com a ação corretiva."""
    if _on_windows():
        return _open_windows(busy)
    info = status(mac, uid)
    if not info["ready"]:
        raise BackendError(
            "a ponte desta VM não está configurada. Na janela, selecione a VM e use o botão "
            "'Ponte'; no terminal: sudo edenvirt-net bridged add --iface PLACA "
            f"--mac {validate_mac(mac)}"
        )
    device = _device(info["interface"])
    if device is None:
        raise BackendError("a interface da ponte sumiu; configure-a de novo")
    try:
        fd = os.open(device, os.O_RDWR)
    except OSError as exc:
        raise BackendError(f"não consegui abrir {device}: {exc.strerror}") from exc
    return Bridge(netdev=f"tap,id=net0,fd={fd}", fds=(fd,))
