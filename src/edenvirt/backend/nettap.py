"""Descoberta e conferência de interfaces tap do usuário.

Segurança por Design
- Privilégios: nenhum. Só lê /sys/class/net; nunca cria nem altera interfaces.
  O tap é criado uma vez pelo administrador com `sudo edenvirt-net setup`, e o
  QEMU apenas o abre (sem helper e sem root), mantendo o sandbox completo.
- Arquivos sensíveis: nenhum. Os arquivos de /sys/class/net são somente leitura.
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
from ..core.validation import validate_iface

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
    """Taps que pertencem ao usuário `uid`, em ordem de nome."""
    items: list[dict[str, Any]] = []
    try:
        names = sorted(p.name for p in SYSFS_NET.iterdir())
    except OSError:
        return items
    for name in names:
        if not _valid_name(name):
            continue
        info = _tap_info(name)
        if info is not None and info["owner"] == uid:
            items.append({"name": info["name"], "bridge": info["bridge"]})
    return items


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
