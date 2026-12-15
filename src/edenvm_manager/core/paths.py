"""Diretórios padrão (XDG) usados pelo edenvm-manager.

Segurança por Design
- Privilégios: nenhum. Tudo fica no diretório do usuário.
- Arquivos sensíveis: nenhum é lido ou criado aqui, só caminhos são calculados.
- Mitigação: sockets ficam em XDG_RUNTIME_DIR (tmpfs, modo 700 pelo sistema);
  sem essa variável o programa recusa subir, em vez de usar /tmp.
"""

from __future__ import annotations

import os
from pathlib import Path

from .errors import EdenVMError

APP_NAME = "edenvm-manager"


def _xdg(var: str, default: Path) -> Path:
    value = os.environ.get(var, "")
    base = Path(value) if value and Path(value).is_absolute() else default
    return base / APP_NAME


def config_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", Path.home() / ".config")


def data_dir() -> Path:
    return _xdg("XDG_DATA_HOME", Path.home() / ".local" / "share")


def state_dir() -> Path:
    return _xdg("XDG_STATE_HOME", Path.home() / ".local" / "state")


def runtime_dir() -> Path:
    value = os.environ.get("XDG_RUNTIME_DIR", "")
    if not value or not Path(value).is_absolute():
        raise EdenVMError(
            "XDG_RUNTIME_DIR não definido. Faça login numa sessão normal "
            "(systemd-logind) ou defina a variável com um diretório modo 700."
        )
    return Path(value) / APP_NAME
