"""Camada de plataforma: tudo o que depende do sistema operacional fica aqui.

Segurança por Design
- Privilégios: nenhum.
- Arquivos sensíveis: nenhum é lido ou criado ao importar este pacote.
- Mitigação: sistema sem implementação (Windows e macOS na 1.1) recusa com mensagem clara,
  em vez de rodar com suposições de Linux. As implementações obedecem ao contrato de
  `base.Platform`, que recusa o acesso na dúvida.

Uso: `from edenvirt.platforms import current` e `current().user_id()`. Nos testes,
`with use(FakePlatform()): ...` troca a plataforma só dentro do bloco.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from contextlib import contextmanager

from ..core.errors import EdenVirtError
from .base import (
    CAP_BRIDGE,
    CAP_GUI_SERIAL,
    CAP_HOSTONLY,
    CAP_INTERNAL_NET,
    CAP_SANDBOX,
    CAP_SPICE,
    CAP_TAP,
    Channel,
    InstanceLockedError,
    Platform,
)

__all__ = [
    "CAP_BRIDGE",
    "CAP_GUI_SERIAL",
    "CAP_HOSTONLY",
    "CAP_INTERNAL_NET",
    "CAP_SANDBOX",
    "CAP_SPICE",
    "CAP_TAP",
    "Channel",
    "InstanceLockedError",
    "Platform",
    "current",
    "use",
]

_current: Platform | None = None


def _detect() -> Platform:
    if sys.platform.startswith("linux"):
        from .linux import LinuxPlatform

        return LinuxPlatform()
    if sys.platform == "win32":
        from .windows import WindowsPlatform

        return WindowsPlatform()
    raise EdenVirtError(
        f"sistema '{sys.platform}' ainda não é suportado: o EdenVirt funciona em Linux e "
        "Windows 10 e 11 (macOS está no roteiro do projeto)"
    )


def current() -> Platform:
    """Plataforma do computador atual (detectada uma vez)."""
    global _current
    if _current is None:
        _current = _detect()
    return _current


@contextmanager
def use(platform: Platform) -> Iterator[Platform]:
    """Troca a plataforma dentro do bloco (para testes) e restaura ao sair."""
    global _current
    previous = _current
    _current = platform
    try:
        yield platform
    finally:
        _current = previous
