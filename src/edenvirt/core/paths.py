"""Diretórios padrão (XDG) usados pelo edenvirt.

Segurança por Design
- Privilégios: nenhum. Tudo fica no diretório do usuário.
- Arquivos sensíveis: nenhum é lido ou criado aqui, só caminhos são calculados.
- Mitigação: sockets ficam em XDG_RUNTIME_DIR (tmpfs, modo 700 pelo sistema);
  sem essa variável o programa recusa subir, em vez de usar /tmp. A escolha das pastas
  é da plataforma (edenvirt/platforms), este módulo só repassa.
"""

from __future__ import annotations

from pathlib import Path

from ..platforms import current
from .errors import EdenVirtError

APP_NAME = "edenvirt"


def config_dir() -> Path:
    return current().config_dir()


def data_dir() -> Path:
    return current().data_dir()


def state_dir() -> Path:
    return current().state_dir()


def runtime_dir() -> Path:
    return current().runtime_dir()


_MAX_SOCKET_PATH = 100


def daemon_socket() -> Path:
    """Socket Unix do daemon edenvirtd, dentro do diretório de runtime (modo 700)."""
    plat = current()
    if plat.daemon_transport() == "tcp":
        return runtime_dir() / "edenvirtd.endpoint"  # porta e token (só do usuário)
    path = runtime_dir() / "edenvirtd.sock"
    if len(str(path).encode()) > _MAX_SOCKET_PATH:
        raise EdenVirtError(
            f"caminho do socket do daemon longo demais ({len(str(path))} caracteres); "
            "use um XDG_RUNTIME_DIR mais curto"
        )
    return path


def daemon_lock() -> Path:
    """Arquivo de trava que garante uma única instância do daemon por usuário."""
    return runtime_dir() / "edenvirtd.lock"
