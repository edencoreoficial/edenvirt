"""Arquivo `.evm`: exportar e importar uma VM (configuração + disco + variáveis UEFI).

Segurança por Design
- Privilégios: nenhum. Lê e grava só arquivos do usuário.
- Arquivos sensíveis: o disco da VM (pode ter dados), que vai dentro do arquivo `.evm`.
  O arquivo de saída nasce com modo 600 e some se a exportação falhar.
- Mitigação na importação, tratando o arquivo como NÃO confiável: o tar é lido sem
  descompressão e sem `extractall`; só três nomes fixos, só arquivo comum (sem link,
  dispositivo, diretório ou item esparso), cada um com limite de tamanho; o espaço livre é
  conferido antes de gravar e a extração vai para uma pasta temporária própria; o manifesto
  tem campos estritos; o SHA-256 do disco e das variáveis é conferido; e o disco é
  inspecionado pelo qemu-img (sem arquivo de apoio, sem arquivo de dados externo, sem
  criptografia, só qcow2) antes de entrar na pasta da VM.
- Segredos: nenhum entra no arquivo além do conteúdo do disco. O MAC e o tap não são
  exportados (a importação gera MAC novo e não leva o tap, que é do computador de origem).
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import logging
import os
import re
import shutil
import tarfile
import tempfile
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import __version__
from ..core import toml_io
from ..core.errors import ValidationError
from ..core.models import VMConfig
from ..core.validation import (
    MAX_DISK_GB,
    OS_TYPES,
    validate_bool,
    validate_choice,
    validate_cpus,
    validate_disk_gb,
    validate_hostonly,
    validate_memory_mb,
    validate_name,
)
from ..platforms import current
from . import disk
from .qemu import BackendSettings

log = logging.getLogger("edenvirt.backend.vmarchive")

FORMAT_NAME = "edenvirt-vm"
FORMAT_VERSION = 1
EXTENSION = ".evm"
MANIFEST = "manifest.toml"
DISK = "disk.qcow2"
VARS = "OVMF_VARS.fd"

_MAX_MANIFEST = 64 * 1024
_MAX_VARS = 16 * 1024 * 1024
_MAX_DISK = (MAX_DISK_GB + 1) * 2**30
_ALLOWED = {MANIFEST: _MAX_MANIFEST, DISK: _MAX_DISK, VARS: _MAX_VARS}
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_CHUNK = 1024 * 1024
_FREE_MARGIN = 256 * 1024 * 1024  # sobra mínima no volume depois da extração
_IMPORT_MODES = ("nat", "tap", "hostonly", "none")
_READABLE_VERSIONS = (1, 2, 3)
_TOP_KEYS = {
    "format",
    "version",
    "edenvirt",
    "name",
    "os_type",
    "memory_mb",
    "cpus",
    "uefi",
    "cpu_compat",
    "disk_gb",
    "network",
    "internal",
    "files",
}


@dataclass(frozen=True)
class Manifest:
    name: str
    os_type: str
    memory_mb: int
    cpus: int
    uefi: bool
    disk_gb: int
    network_mode: str
    internal: str
    disk_sha256: str
    disk_bytes: int
    vars_sha256: str
    vars_bytes: int
    hostonly: str = ""
    cpu_compat: bool = False

    @property
    def has_disk(self) -> bool:
        return bool(self.disk_sha256)

    @property
    def has_vars(self) -> bool:
        return bool(self.vars_sha256)


@dataclass(frozen=True)
class ExportResult:
    path: Path
    size_bytes: int
    has_disk: bool
    snapshots_dropped: int


@dataclass(frozen=True)
class Extracted:
    manifest: Manifest
    disk_path: Path | None
    vars_path: Path | None
    virtual_bytes: int


# -- manifesto ------------------------------------------------------------------
def _dump_manifest(m: Manifest) -> bytes:
    data: dict[str, Any] = {
        "format": FORMAT_NAME,
        "version": 3 if m.cpu_compat else 2 if m.network_mode == "hostonly" else FORMAT_VERSION,
        "edenvirt": __version__,
        "name": m.name,
        "os_type": m.os_type,
        "memory_mb": m.memory_mb,
        "cpus": m.cpus,
        "uefi": m.uefi,
        "disk_gb": m.disk_gb,
        "network": {"mode": m.network_mode},
    }
    if m.cpu_compat:
        data["cpu_compat"] = True
    if m.hostonly:
        data["network"]["hostonly"] = m.hostonly
    if m.internal:
        data["internal"] = {"network": m.internal}
    files: dict[str, Any] = {}
    if m.has_disk:
        files["disk_sha256"] = m.disk_sha256
        files["disk_bytes"] = m.disk_bytes
    if m.has_vars:
        files["vars_sha256"] = m.vars_sha256
        files["vars_bytes"] = m.vars_bytes
    data["files"] = files
    return toml_io.dumps(data).encode("utf-8")


def _table(data: dict[str, Any], key: str, allowed: set[str]) -> dict[str, Any]:
    table = data.get(key, {})
    if not isinstance(table, dict):
        raise ValidationError(f"manifesto inválido: '{key}' deve ser uma tabela")
    unknown = set(table) - allowed
    if unknown:
        raise ValidationError(f"manifesto com campos desconhecidos em {key}")
    return table


def _sha(value: object, field: str) -> str:
    if not isinstance(value, str) or not _SHA_RE.fullmatch(value):
        raise ValidationError(f"manifesto inválido: {field}")
    return value


def _size(value: object, field: str, limit: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 < value <= limit:
        raise ValidationError(f"manifesto inválido: {field}")
    return value


def parse_manifest(raw: bytes) -> Manifest:
    """Lê e valida o manifesto. Qualquer campo fora do esquema é recusado."""
    try:
        data = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ValidationError("arquivo .evm inválido: manifesto ilegível") from exc
    unknown = set(data) - _TOP_KEYS
    if unknown:
        raise ValidationError("arquivo .evm inválido: manifesto com campos desconhecidos")
    if data.get("format") != FORMAT_NAME:
        raise ValidationError("isto não é um arquivo de VM do EdenVirt")
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise ValidationError("arquivo .evm inválido: versão do formato ausente")
    if version not in _READABLE_VERSIONS:
        raise ValidationError(
            f"formato .evm versão {version} não suportado (esta versão lê a 1, a 2 e a 3); "
            "atualize o EdenVirt"
        )
    for key in ("name", "os_type", "memory_mb", "cpus", "uefi", "disk_gb"):
        if key not in data:
            raise ValidationError(f"manifesto sem o campo '{key}'")
    cpu_compat = False
    if "cpu_compat" in data:
        if version < 3:
            raise ValidationError("arquivo .evm inválido: cpu_compat exige a versão 3 do formato")
        cpu_compat = validate_bool(data["cpu_compat"], "cpu_compat")
    net = _table(data, "network", {"mode", "hostonly"})
    mode = validate_choice(net.get("mode", "nat"), "network.mode", _IMPORT_MODES)
    hostonly = ""
    if mode == "hostonly":
        if version < 2:
            raise ValidationError("arquivo .evm inválido: host-only exige a versão 2 do formato")
        hostonly = validate_hostonly(net.get("hostonly"))
    elif "hostonly" in net:
        raise ValidationError("arquivo .evm inválido: network.hostonly exige o modo hostonly")
    internal = ""
    if "internal" in data:
        internal = validate_name(_table(data, "internal", {"network"}).get("network"))
    files = _table(data, "files", {"disk_sha256", "disk_bytes", "vars_sha256", "vars_bytes"})
    disk_sha = vars_sha = ""
    disk_bytes = vars_bytes = 0
    if "disk_sha256" in files or "disk_bytes" in files:
        disk_sha = _sha(files.get("disk_sha256"), "files.disk_sha256")
        disk_bytes = _size(files.get("disk_bytes"), "files.disk_bytes", _MAX_DISK)
    if "vars_sha256" in files or "vars_bytes" in files:
        vars_sha = _sha(files.get("vars_sha256"), "files.vars_sha256")
        vars_bytes = _size(files.get("vars_bytes"), "files.vars_bytes", _MAX_VARS)
    return Manifest(
        name=validate_name(data["name"]),
        os_type=validate_choice(data["os_type"], "os_type", OS_TYPES),
        memory_mb=validate_memory_mb(data["memory_mb"]),
        cpus=validate_cpus(data["cpus"]),
        uefi=validate_bool(data["uefi"], "uefi"),
        disk_gb=validate_disk_gb(data["disk_gb"]),
        network_mode=mode,
        internal=internal,
        disk_sha256=disk_sha,
        disk_bytes=disk_bytes,
        vars_sha256=vars_sha,
        vars_bytes=vars_bytes,
        hostonly=hostonly,
        cpu_compat=cpu_compat,
    )


# -- exportar --------------------------------------------------------------------
def _sha256_of(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    total = 0
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
            total += len(chunk)
    return digest.hexdigest(), total


def _add_bytes(tar: tarfile.TarFile, name: str, payload: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(payload)
    info.mode = 0o600
    info.mtime = int(time.time())
    tar.addfile(info, io.BytesIO(payload))


def _add_file(tar: tarfile.TarFile, name: str, path: Path) -> None:
    info = tarfile.TarInfo(name)
    info.size = path.stat().st_size
    info.mode = 0o600
    info.mtime = int(time.time())
    with path.open("rb") as handle:
        tar.addfile(info, handle)


def export_vm(
    vm: VMConfig,
    vars_path: Path,
    target: Path,
    settings: BackendSettings,
    *,
    overwrite: bool = False,
) -> ExportResult:
    """Grava `target` (.evm) com a VM parada. Nunca deixa arquivo pela metade."""
    parent = target.parent
    if not parent.is_dir():
        raise ValidationError(f"a pasta de destino não existe: {parent}")
    if target.is_symlink() or target.is_dir():
        raise ValidationError(f"destino inválido: {target}")
    if target.exists() and not overwrite:
        raise ValidationError(
            f"{target} já existe; escolha outro nome (na CLI, --force sobrescreve)"
        )
    work = Path(tempfile.mkdtemp(prefix=".evm-export-", dir=parent))
    current().restrict_dir(work)
    tmp_tar = work / "out.evm"
    try:
        snapshots = 0
        disk_sha = ""
        disk_bytes = 0
        packed_disk: Path | None = None
        if vm.disk.path.is_file():
            snapshots = len(disk.list_snapshots(vm.disk.path, settings))
            packed_disk = work / DISK
            disk.convert_compact(vm.disk.path, packed_disk, settings)
            disk_sha, disk_bytes = _sha256_of(packed_disk)
        vars_sha = ""
        vars_bytes = 0
        have_vars = vm.uefi and vars_path.is_file() and not vars_path.is_symlink()
        if have_vars:
            vars_sha, vars_bytes = _sha256_of(vars_path)
        manifest = Manifest(
            name=vm.name,
            os_type=vm.os_type,
            memory_mb=vm.memory_mb,
            cpus=vm.cpus,
            uefi=vm.uefi,
            cpu_compat=vm.cpu_compat,
            disk_gb=vm.disk.size_gb,
            network_mode=vm.network.mode if vm.network.mode in _IMPORT_MODES else "nat",
            hostonly=vm.network.hostonly,
            internal=vm.internal.network if vm.internal else "",
            disk_sha256=disk_sha,
            disk_bytes=disk_bytes,
            vars_sha256=vars_sha,
            vars_bytes=vars_bytes,
        )
        fd = os.open(tmp_tar, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle, tarfile.open(fileobj=handle, mode="w") as tar:
            _add_bytes(tar, MANIFEST, _dump_manifest(manifest))
            if packed_disk is not None:
                _add_file(tar, DISK, packed_disk)
            if have_vars:
                _add_file(tar, VARS, vars_path)
            handle.flush()
            os.fsync(handle.fileno())
        size = tmp_tar.stat().st_size
        if overwrite:
            os.replace(tmp_tar, target)
        else:
            os.link(tmp_tar, target)  # falha se o destino surgiu no meio do caminho
    except FileExistsError as exc:
        raise ValidationError(f"{target} já existe; nada foi gravado") from exc
    finally:
        shutil.rmtree(work, ignore_errors=True)
    log.info("VM %s exportada (%d bytes, %d snapshots fora)", vm.name, size, snapshots)
    return ExportResult(target, size, packed_disk is not None, snapshots)


# -- importar --------------------------------------------------------------------
def _open_tar(path: Path) -> tarfile.TarFile:
    if path.is_symlink() or not path.is_file():
        raise ValidationError(f"arquivo não encontrado: {path}")
    try:
        return tarfile.open(path, mode="r:")  # "r:" recusa arquivo comprimido
    except (tarfile.TarError, OSError) as exc:
        raise ValidationError("arquivo .evm inválido: não é um tar legível") from exc


def _members(tar: tarfile.TarFile) -> list[tarfile.TarInfo]:
    members: list[tarfile.TarInfo] = []
    seen: set[str] = set()
    try:
        for info in tar:
            if info.name not in _ALLOWED or not info.isreg() or info.name in seen:
                raise ValidationError("arquivo .evm inválido: conteúdo inesperado")
            if info.issparse():  # poucos KB no tar, gigabytes de zeros no disco
                raise ValidationError("arquivo .evm inválido: item esparso não é aceito")
            if info.size > _ALLOWED[info.name]:
                raise ValidationError("arquivo .evm inválido: item grande demais")
            seen.add(info.name)
            members.append(info)
    except tarfile.TarError as exc:
        raise ValidationError("arquivo .evm inválido: tar corrompido") from exc
    if not members or members[0].name != MANIFEST:
        raise ValidationError("arquivo .evm inválido: manifesto ausente ou fora de ordem")
    return members


def _check_free_space(members: list[tarfile.TarInfo], workdir: Path) -> None:
    """Recusa antes de gravar se o conteúdo não cabe no volume de destino."""
    needed = sum(info.size for info in members)
    free = shutil.disk_usage(workdir).free
    if needed + _FREE_MARGIN > free:
        raise ValidationError(
            f"sem espaço livre para importar: são necessários {(needed + _FREE_MARGIN) >> 20} MiB "
            f"e há {free >> 20} MiB"
        )


def _read_manifest(tar: tarfile.TarFile, info: tarfile.TarInfo) -> Manifest:
    handle = tar.extractfile(info)
    if handle is None:
        raise ValidationError("arquivo .evm inválido: manifesto ilegível")
    with handle:
        return parse_manifest(handle.read(_MAX_MANIFEST + 1))


def peek_manifest(path: Path) -> Manifest:
    """Lê só o manifesto (rápido), para mostrar o resumo e checar o nome antes de importar."""
    with contextlib.closing(_open_tar(path)) as tar:
        try:
            first = tar.next()
        except tarfile.TarError as exc:
            raise ValidationError("arquivo .evm inválido: tar corrompido") from exc
        if first is None or first.name != MANIFEST or not first.isreg():
            raise ValidationError("arquivo .evm inválido: manifesto ausente ou fora de ordem")
        if first.size > _MAX_MANIFEST:
            raise ValidationError("arquivo .evm inválido: manifesto grande demais")
        return _read_manifest(tar, first)


def _copy_verified(tar: tarfile.TarFile, info: tarfile.TarInfo, dest: Path) -> tuple[str, int]:
    src = tar.extractfile(info)
    if src is None:
        raise ValidationError("arquivo .evm inválido: item ilegível")
    digest = hashlib.sha256()
    total = 0
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with src, os.fdopen(fd, "wb") as out:
        while chunk := src.read(_CHUNK):
            total += len(chunk)
            if total > info.size:
                raise ValidationError("arquivo .evm inválido: item maior que o declarado")
            digest.update(chunk)
            out.write(chunk)
    return digest.hexdigest(), total


def extract(path: Path, workdir: Path, settings: BackendSettings) -> Extracted:
    """Extrai e confere tudo em `workdir` (pasta 700 vazia, criada pelo chamador)."""
    with contextlib.closing(_open_tar(path)) as tar:
        members = _members(tar)
        manifest = _read_manifest(tar, members[0])
        disk_path: Path | None = None
        vars_path: Path | None = None
        virtual = 0
        _check_free_space(members[1:], workdir)
        for info in members[1:]:
            dest = workdir / info.name
            sha, total = _copy_verified(tar, info, dest)
            if info.name == DISK:
                if (
                    not manifest.has_disk
                    or sha != manifest.disk_sha256
                    or total != manifest.disk_bytes
                ):
                    raise ValidationError("o disco do arquivo não confere com o manifesto")
                disk_path = dest
            else:
                if (
                    not manifest.has_vars
                    or sha != manifest.vars_sha256
                    or total != manifest.vars_bytes
                ):
                    raise ValidationError("as variáveis UEFI não conferem com o manifesto")
                vars_path = dest
        if manifest.has_disk and disk_path is None:
            raise ValidationError("o arquivo declara um disco que não está nele")
        if manifest.has_vars and vars_path is None:
            raise ValidationError("o arquivo declara variáveis UEFI que não estão nele")
    if disk_path is not None:
        virtual = disk.inspect_foreign_image(disk_path, settings)
    return Extracted(manifest, disk_path, vars_path, virtual)


def disk_gb_from_bytes(virtual_bytes: int) -> int:
    """Tamanho em GiB (arredondado para cima), validado como o de qualquer disco."""
    gib = -(-virtual_bytes // 2**30)
    validate_disk_gb(gib)
    return gib
