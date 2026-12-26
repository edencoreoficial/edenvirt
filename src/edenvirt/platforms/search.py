"""Busca de programas no PATH sem olhar a pasta atual.

Segurança por Design
- Privilégios: nenhum. Só consulta se o arquivo existe.
- Arquivos sensíveis: nenhum.
- Mitigação: o `shutil.which` do Windows procura primeiro na pasta atual, e um
  `icacls.exe` ou `qemu-system-x86_64.exe` plantado nela seria executado. Aqui só
  entram as pastas ABSOLUTAS do PATH; entrada vazia, "." ou relativa é ignorada.
"""

from __future__ import annotations

import os
from pathlib import Path


def find_program(name: str) -> str | None:
    """Caminho absoluto de `name` (nome simples) no PATH, ou None."""
    if name in ("", ".", "..") or any(sep in name for sep in ("/", "\\", ":")):
        raise ValueError(f"nome de programa inválido: {name!r}")
    if os.name == "nt" and not name.lower().endswith(".exe"):
        name += ".exe"  # só executável de verdade; .bat e .cmd ficam de fora
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        folder = Path(entry.strip('"'))
        if not folder.is_absolute():
            continue
        candidate = folder / name
        try:
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate)
        except OSError:  # pasta do PATH sem permissão: segue para a próxima
            continue
    return None
