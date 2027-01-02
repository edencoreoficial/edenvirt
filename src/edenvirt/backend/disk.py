"""Discos qcow2 e snapshots offline via qemu-img.

Segurança por Design
- Privilégios: nenhum. Só cria e altera arquivos do usuário.
- Arquivos sensíveis: imagens de disco (modo 600, diretório 700).
- Mitigação: argumentos sempre em lista (sem shell), caminhos e nomes validados.
  Em 0.1.0 os snapshots são offline: com a VM ligada o qemu-img falha por causa do
  bloqueio de escrita do QEMU, o que protege o disco contra corrupção.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core.errors import BackendError
from ..core.validation import validate_disk_gb, validate_path, validate_snapshot_name
from ..platforms import current
from ..platforms.distro import install_hint
from .qemu import BackendSettings

log = logging.getLogger("edenvirt.backend.disk")

_GIB = 2**30
_LONG_TIMEOUT = 6 * 3600.0
_FREE_MARGIN = 256 * 1024 * 1024  # sobra mínima no volume depois da cópia


@dataclass(frozen=True)
class Snapshot:
    name: str
    id: str
    created_at: int
    vm_state_size: int


def _run(args: list[str], timeout: float = 120.0) -> str:
    try:
        proc = subprocess.run(  # noqa: S603
            args, capture_output=True, text=True, timeout=timeout, check=False
        )
    except FileNotFoundError as exc:
        raise BackendError(f"'{args[0]}' não encontrado; {install_hint('qemu-img')}") from exc
    except subprocess.TimeoutExpired as exc:
        raise BackendError(f"'{args[0]}' excedeu o tempo limite de {timeout:.0f}s") from exc
    if proc.returncode != 0:
        raise BackendError(f"qemu-img falhou: {proc.stderr.strip()[-500:]}")
    return proc.stdout


def convert_compact(src: Path, dst: Path, settings: BackendSettings) -> None:
    """Copia o estado ativo do disco para `dst`, compactado e sem snapshots."""
    source = validate_path(src, "disco")
    target = validate_path(dst, "destino")
    _run(
        [
            settings.qemu_img,
            "convert",
            "-f",
            "qcow2",
            "-O",
            "qcow2",
            "-c",
            str(source),
            str(target),
        ],
        timeout=_LONG_TIMEOUT,
    )
    current().restrict_file(target)


def copy_disk(src: Path, dst: Path, settings: BackendSettings) -> None:
    """Copia o estado ativo do disco para `dst`, sem snapshots e independente do original.

    Confere antes o espaço livre no destino, para não encher o volume no meio da cópia.
    """
    source = validate_path(src, "disco")
    target = validate_path(dst, "destino")
    command = [settings.qemu_img, "measure", "--output=json", "-f", "qcow2", "-O", "qcow2"]
    try:
        needed = int(json.loads(_run([*command, str(source)]))["required"])
    except (ValueError, KeyError, TypeError) as exc:
        raise BackendError("saída inesperada do qemu-img measure") from exc
    free = shutil.disk_usage(target.parent).free
    if needed + _FREE_MARGIN > free:
        raise BackendError(
            f"sem espaço livre para copiar o disco: são necessários "
            f"{(needed + _FREE_MARGIN) >> 20} MiB e há {free >> 20} MiB"
        )
    _run(
        [settings.qemu_img, "convert", "-f", "qcow2", "-O", "qcow2", str(source), str(target)],
        timeout=_LONG_TIMEOUT,
    )
    current().restrict_file(target)


def inspect_foreign_image(path: Path, settings: BackendSettings) -> int:
    """Confere uma imagem que veio de fora e devolve o tamanho virtual em bytes.

    Recusa o que faria o QEMU ler outros arquivos do computador (arquivo de apoio,
    arquivo de dados externo) e o que não é qcow2 simples.
    """
    disk = validate_path(path, "disco")
    info = _info(disk, settings)
    if info.get("format") != "qcow2":
        raise BackendError("o disco do arquivo não é qcow2; recusando")
    if info.get("backing-filename") or info.get("full-backing-filename"):
        raise BackendError("o disco do arquivo depende de outro arquivo (backing); recusando")
    specific = info.get("format-specific")
    data = specific.get("data") if isinstance(specific, dict) else None
    if isinstance(data, dict) and (data.get("data-file") or data.get("data-file-raw")):
        raise BackendError("o disco do arquivo usa arquivo de dados externo; recusando")
    if info.get("encrypted"):
        raise BackendError("o disco do arquivo é criptografado; recusando")
    size = info.get("virtual-size")
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
        raise BackendError("o qemu-img não informou o tamanho do disco")
    return size


def create_disk(path: Path, size_gb: int, settings: BackendSettings) -> bool:
    """Cria o disco qcow2. Idempotente: retorna False se o arquivo já existe."""
    disk = validate_path(path, "disco")
    validate_disk_gb(size_gb)
    if disk.exists():
        return False
    disk.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    _run([settings.qemu_img, "create", "-f", "qcow2", str(disk), f"{size_gb}G"])
    current().restrict_file(disk)
    log.info("disco criado: %s (%d GB)", disk.name, size_gb)
    return True


def _info(path: Path, settings: BackendSettings) -> dict[str, Any]:
    out = _run([settings.qemu_img, "info", "--output=json", "--force-share", str(path)])
    try:
        info = json.loads(out)
    except json.JSONDecodeError as exc:
        raise BackendError("saída inesperada do qemu-img info") from exc
    if not isinstance(info, dict):
        raise BackendError("saída inesperada do qemu-img info")
    return info


def virtual_size_bytes(path: Path, settings: BackendSettings) -> int:
    """Tamanho virtual real do disco, lido da imagem (não da configuração)."""
    disk = validate_path(path, "disco")
    size = _info(disk, settings).get("virtual-size")
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
        raise BackendError("o qemu-img não informou o tamanho do disco")
    return size


def grow_disk(path: Path, size_gb: int, settings: BackendSettings) -> bool:
    """Aumenta o disco para `size_gb` GiB. Idempotente: False se já tem esse tamanho.

    Reduzir é recusado: apagaria os dados do fim do disco. O qemu-img recusa
    "redimensionar" para o mesmo tamanho, por isso o tamanho é comparado antes.
    """
    disk = validate_path(path, "disco")
    validate_disk_gb(size_gb)
    wanted = size_gb * _GIB
    current = virtual_size_bytes(disk, settings)
    if current == wanted:
        return False
    if wanted < current:
        raise BackendError(
            f"o disco tem {current / _GIB:g} GB e só pode aumentar: reduzir apagaria dados. "
            "Para um disco menor, crie outra VM e copie os dados"
        )
    _run([settings.qemu_img, "resize", "-f", "qcow2", str(disk), f"{size_gb}G"])
    log.info("disco aumentado: %s (%g GB para %d GB)", disk.name, current / _GIB, size_gb)
    return True


def list_snapshots(path: Path, settings: BackendSettings) -> list[Snapshot]:
    disk = validate_path(path, "disco")
    info = _info(disk, settings)
    return [
        Snapshot(
            name=str(item.get("name", "")),
            id=str(item.get("id", "")),
            created_at=int(item.get("date-sec", 0)),
            vm_state_size=int(item.get("vm-state-size", 0)),
        )
        for item in info.get("snapshots", [])
    ]


def create_snapshot(path: Path, name: str, settings: BackendSettings) -> None:
    disk = validate_path(path, "disco")
    snap = validate_snapshot_name(name)
    _run([settings.qemu_img, "snapshot", "-c", snap, str(disk)])
    log.info("snapshot criado: %s", snap)


def apply_snapshot(path: Path, name: str, settings: BackendSettings) -> None:
    disk = validate_path(path, "disco")
    snap = validate_snapshot_name(name)
    _run([settings.qemu_img, "snapshot", "-a", snap, str(disk)])
    log.info("snapshot restaurado: %s", snap)


def delete_snapshot(path: Path, name: str, settings: BackendSettings) -> None:
    disk = validate_path(path, "disco")
    snap = validate_snapshot_name(name)
    _run([settings.qemu_img, "snapshot", "-d", snap, str(disk)])
    log.info("snapshot removido: %s", snap)
