"""Descoberta e conferência de interfaces tap do usuário.

Segurança por Design
- Privilégios: nenhum. Só lê /sys/class/net; nunca cria nem altera interfaces.
  O tap é criado uma vez pelo administrador com `sudo edenvirt-net setup`, e o
  QEMU apenas o abre (sem helper e sem root), mantendo o sandbox completo.
- Arquivos sensíveis: nenhum. Os arquivos de /sys/class/net são somente leitura.
- Redes host-only: são bridges `ho-NOME` criadas por `sudo edenvirt-net hostonly create`,
  com uma reserva de taps do usuário. Aqui só se lê o /sys: a rede existe se a bridge
  existir, e só entram na reserva os taps que pertencem ao usuário e estão nessa bridge.
  Um tap ocupado por outro QEMU aparece com carrier ligado e nunca é escolhido.
- Mitigação: antes de iniciar uma VM em modo tap, confere que a interface existe,
  é um tap (não um tun nem outra coisa) e pertence ao usuário que roda o daemon,
  para dar uma mensagem clara em vez do erro genérico do QEMU. O nome já foi
  validado (validate_iface) e só é usado como componente de caminho depois disso.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from ..core.errors import BackendError, ValidationError
from ..core.validation import validate_hostonly, validate_iface

SYSFS_NET = Path("/sys/class/net")
_IFF_TAP = 0x0002

_SETUP_HINT = "crie-o com 'sudo edenvirt-net setup' (veja docs/rede-tap.md)"


def _read(path: Path) -> str | None:
    try:
        return path.read_text().strip()
    except OSError:
        return None


def _valid_name(name: str) -> bool:
    try:
        validate_iface(name)
    except ValidationError:
        return False
    return True


HOSTONLY_PREFIX = "ho-"


def _tap_info(name: str) -> dict[str, Any] | None:
    """Dados de um tap, ou None se a interface não existir ou não for tap."""
    base = SYSFS_NET / name
    flags_text = _read(base / "tun_flags")
    if flags_text is None:
        return None
    try:
        flags = int(flags_text, 16)
    except ValueError:
        return None
    if not flags & _IFF_TAP:
        return None
    owner_text = _read(base / "owner")
    try:
        owner = int(owner_text) if owner_text is not None else -1
    except ValueError:
        owner = -1
    master = ""
    link = base / "master"
    if link.is_symlink():
        master = os.path.basename(os.readlink(link))
    return {"name": name, "owner": owner, "bridge": master}


def list_taps(uid: int) -> list[dict[str, Any]]:
    """Taps do usuário `uid`, em ordem de nome, sem os da reserva de redes host-only.

    Os taps `ht-*` pertencem ao modo host-only, que escolhe o tap livre sozinho; oferecê-los
    no modo tap deixaria duas VMs disputarem o mesmo.
    """
    items: list[dict[str, Any]] = []
    try:
        names = sorted(p.name for p in SYSFS_NET.iterdir())
    except OSError:
        return items
    for name in names:
        if not _valid_name(name):
            continue
        info = _tap_info(name)
        if info is None or info["owner"] != uid or info["bridge"].startswith(HOSTONLY_PREFIX):
            continue
        items.append({"name": info["name"], "bridge": info["bridge"]})
    return items


_HOSTONLY_HINT = "crie-a com 'sudo edenvirt-net hostonly create NOME' (veja docs/rede-hostonly.md)"


def _busy(name: str) -> bool:
    """True se um QEMU já abriu o tap. Sem carrier legível (interface baixa), conta como livre."""
    return _read(SYSFS_NET / name / "carrier") == "1"


def _hostonly_taps(network: str, uid: int) -> list[dict[str, Any]]:
    bridge = HOSTONLY_PREFIX + network
    taps: list[dict[str, Any]] = []
    try:
        names = sorted(p.name for p in SYSFS_NET.iterdir())
    except OSError:
        return taps
    for name in names:
        if not _valid_name(name):
            continue
        info = _tap_info(name)
        if info is None or info["owner"] != uid or info["bridge"] != bridge:
            continue
        taps.append({"name": name, "busy": _busy(name)})
    return taps


def list_hostonly(uid: int) -> list[dict[str, Any]]:
    """Redes host-only que existem e têm ao menos um tap do usuário."""
    items: list[dict[str, Any]] = []
    try:
        names = sorted(p.name for p in SYSFS_NET.iterdir())
    except OSError:
        return items
    for name in names:
        if not name.startswith(HOSTONLY_PREFIX) or not (SYSFS_NET / name / "bridge").is_dir():
            continue
        network = name[len(HOSTONLY_PREFIX) :]
        try:
            validate_hostonly(network)
        except ValidationError:
            continue
        taps = _hostonly_taps(network, uid)
        if taps:
            free = sum(1 for tap in taps if not tap["busy"])
            items.append({"name": network, "bridge": name, "taps": len(taps), "free": free})
    return items


def check_hostonly(network: str, uid: int) -> list[dict[str, object]]:
    """Confere que a rede host-only existe e tem taps do usuário (livres ou não).

    Serve para criar ou editar uma VM: a falta de tap livre só importa ao ligar.
    """
    validate_hostonly(network)
    bridge = HOSTONLY_PREFIX + network
    if not (SYSFS_NET / bridge).exists():
        raise BackendError(f"a rede host-only '{network}' não existe; {_HOSTONLY_HINT}")
    taps = _hostonly_taps(network, uid)
    if not taps:
        raise BackendError(
            f"a rede host-only '{network}' não tem taps do seu usuário; {_HOSTONLY_HINT}"
        )
    return taps


def pick_hostonly_tap(network: str, uid: int) -> str:
    """Escolhe um tap livre da rede host-only, ou levanta BackendError com a ação corretiva."""
    taps = check_hostonly(network, uid)
    for tap in taps:
        if not tap["busy"]:
            return str(tap["name"])
    raise BackendError(
        f"todos os {len(taps)} taps da rede host-only '{network}' estão em uso; desligue uma VM "
        f"ou crie a rede com mais taps ('sudo edenvirt-net hostonly create {network} --taps N')"
    )


def check_tap(name: str, uid: int) -> None:
    """Levanta BackendError com a ação corretiva se o tap não puder ser usado."""
    validate_iface(name)
    if not (SYSFS_NET / name).exists():
        raise BackendError(f"o tap '{name}' não existe; {_SETUP_HINT}")
    info = _tap_info(name)
    if info is None:
        raise BackendError(f"a interface '{name}' existe, mas não é um tap; {_SETUP_HINT}")
    if info["owner"] != uid:
        raise BackendError(
            f"o tap '{name}' não pertence ao seu usuário (dono: uid {info['owner']}); {_SETUP_HINT}"
        )
