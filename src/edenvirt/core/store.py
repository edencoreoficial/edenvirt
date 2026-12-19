"""Persistência das VMs em arquivos TOML.

Segurança por Design
- Privilégios: nenhum. Grava só em ~/.config/edenvirt/vms/.
- Arquivos sensíveis: a configuração da VM (caminhos, MAC). Arquivos com modo
  600 e diretórios com modo 700.
- Mitigação: gravação atômica (arquivo temporário + rename), backup automático
  da versão anterior em <nome>.toml.bak antes de qualquer alteração e rollback
  com validação do backup antes de restaurar. Nomes passam por validate_name,
  então não há travessia de diretório.

Rollback documentado: VMStore.rollback(nome) restaura o .bak para o .toml.
"""

from __future__ import annotations

import os
import tempfile
import tomllib
from pathlib import Path

from ..platforms import current
from . import toml_io
from .errors import StoreError, ValidationError
from .models import VMConfig
from .validation import validate_name


class VMStore:
    def __init__(self, config_root: Path) -> None:
        self._root = Path(config_root)
        self._dir = self._root / "vms"

    # -- caminhos -----------------------------------------------------------
    def path_for(self, name: str) -> Path:
        return self._dir / f"{validate_name(name)}.toml"

    def backup_path_for(self, name: str) -> Path:
        return self._dir / f"{validate_name(name)}.toml.bak"

    def exists(self, name: str) -> bool:
        return self.path_for(name).is_file()

    # -- operações ----------------------------------------------------------
    def save(self, vm: VMConfig, *, overwrite: bool = False) -> bool:
        """Grava a VM. Retorna False se o arquivo já era idêntico (idempotente)."""
        target = self.path_for(vm.name)
        content = toml_io.dumps(vm.to_dict())
        self._ensure_dirs()
        if target.exists():
            if target.read_text(encoding="utf-8") == content:
                return False
            if not overwrite:
                raise StoreError(f"a VM '{vm.name}' já existe; use overwrite para alterar")
            self._atomic_write(self.backup_path_for(vm.name), target.read_text(encoding="utf-8"))
        self._atomic_write(target, content)
        return True

    def load(self, name: str) -> VMConfig:
        target = self.path_for(name)
        try:
            text = target.read_text(encoding="utf-8")
        except FileNotFoundError as exc:
            raise StoreError(f"VM '{name}' não encontrada") from exc
        return self._parse(text, name)

    def list_names(self) -> list[str]:
        if not self._dir.is_dir():
            return []
        names = []
        for entry in self._dir.iterdir():
            if entry.suffix != ".toml" or not entry.is_file():
                continue
            try:
                names.append(validate_name(entry.stem))
            except ValidationError:
                continue
        return sorted(names)

    def delete(self, name: str) -> bool:
        """Remove a configuração e o backup. O disco da VM não é tocado."""
        removed = False
        for path in (self.path_for(name), self.backup_path_for(name)):
            try:
                path.unlink()
                removed = True
            except FileNotFoundError:
                continue
        return removed

    def rollback(self, name: str) -> VMConfig:
        """Restaura a versão anterior (.bak), depois de validar o conteúdo dela."""
        backup = self.backup_path_for(name)
        try:
            text = backup.read_text(encoding="utf-8")
        except FileNotFoundError as exc:
            raise StoreError(f"não há backup da VM '{name}'") from exc
        vm = self._parse(text, name)
        self._atomic_write(self.path_for(name), text)
        return vm

    # -- internos -----------------------------------------------------------
    def _ensure_dirs(self) -> None:
        for directory in (self._root, self._dir):
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            current().restrict_dir(directory)

    @staticmethod
    def _parse(text: str, name: str) -> VMConfig:
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            raise StoreError(
                f"configuração da VM '{name}' corrompida ({exc}); "
                "restaure com rollback se houver backup"
            ) from exc
        try:
            vm = VMConfig.from_dict(data)
        except ValidationError as exc:
            raise StoreError(f"configuração da VM '{name}' inválida: {exc}") from exc
        if vm.name != name:
            raise StoreError(f"o arquivo de '{name}' declara a VM '{vm.name}'")
        return vm

    @staticmethod
    def _atomic_write(path: Path, content: str) -> None:
        fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".toml")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            current().restrict_file(tmp_name)
            os.replace(tmp_name, path)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except FileNotFoundError:
                pass
            raise
