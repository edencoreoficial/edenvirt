"""Log em arquivo do edenvirt.

Segurança por Design
- Privilégios: nenhum. Grava em ~/.local/state/edenvirt/.
- Arquivos sensíveis: o próprio log, criado com modo 600 num diretório 700.
- Mitigação: só eventos de ciclo de vida (nome da VM, ação, resultado). Nunca
  são registrados conteúdo de disco, senhas, tokens ou saída do guest.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from ..platforms import current

LOGGER_NAME = "edenvirt"
LOG_FILE = "edenvirt.log"


def setup_logging(state_root: Path, level: int = logging.INFO) -> logging.Logger:
    """Configura o logger do projeto. Idempotente: chamar duas vezes não duplica handler."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)
    if any(getattr(h, "_edenvirt", False) for h in logger.handlers):
        return logger

    state_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    current().restrict_dir(state_root)
    log_path = state_root / LOG_FILE
    fd = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    os.close(fd)

    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler._edenvirt = True  # type: ignore[attr-defined]
    logger.addHandler(handler)
    return logger
