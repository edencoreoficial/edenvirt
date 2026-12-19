"""Cadastro das redes internas nomeadas (em ~/.config/edenvirt/networks/).

Segurança por Design
- Privilégios: nenhum. Grava só no diretório de configuração do usuário.
- Arquivos sensíveis: nenhum segredo; cada rede é um arquivo pequeno com o nome dela.
- Mitigação: nomes passam por validate_name (sem travessia de diretório), diretório 700,
  arquivos 600 e gravação atômica. Um arquivo cujo conteúdo não bate com o nome é ignorado.
"""

from __future__ import annotations

import os
import tempfile
import tomllib
from pathlib import Path

from ..platforms import current
from . import toml_io
from .errors import StoreError, ValidationError
from .validation import validate_name


class NetStore:
    def __init__(self, config_root: Path) -> None:
        self._root = Path(config_root)
        self._dir = self._root / "networks"

    def path_for(self, name: str) -> Path:
        return self._dir / f"{validate_name(name)}.toml"

    def exists(self, name: str) -> bool:
        return self.path_for(name).is_file()

    def create(self, name: str) -> None:
        target = self.path_for(name)
        if target.exists():
            raise StoreError(f"a rede interna '{name}' já existe")
        for directory in (self._root, self._dir):
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            current().restrict_dir(directory)
        fd, tmp = tempfile.mkstemp(dir=self._dir, prefix=".tmp-", suffix=".toml")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(toml_io.dumps({"name": name}))
                handle.flush()
                os.fsync(handle.fileno())
            current().restrict_file(tmp)
            os.replace(tmp, target)
        except BaseException:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass
            raise

    def list_names(self) -> list[str]:
        if not self._dir.is_dir():
            return []
        names = []
        for entry in self._dir.iterdir():
            if entry.suffix != ".toml" or not entry.is_file():
                continue
            try:
                name = validate_name(entry.stem)
                data = tomllib.loads(entry.read_text(encoding="utf-8"))
            except (ValidationError, tomllib.TOMLDecodeError, OSError):
                continue
            if data.get("name") == name:
                names.append(name)
        return sorted(names)

    def delete(self, name: str) -> bool:
        try:
            self.path_for(name).unlink()
        except FileNotFoundError:
            return False
        return True
