"""Validação de toda entrada antes de ela chegar ao QEMU ou ao qemu-img.

Segurança por Design
- Privilégios: nenhum (funções puras).
- Arquivos sensíveis: nenhum.
- Mitigação: nomes e interfaces seguem listas estritas de caracteres; caminhos
  precisam ser absolutos, sem "..", sem caracteres de controle e sem vírgula
  (a vírgula separa opções no QEMU e permitiria injetar argumentos).
"""

from __future__ import annotations

import re
import secrets
import uuid
from collections.abc import Iterable
from pathlib import Path

from .errors import ValidationError

OS_TYPES = ("linux", "windows", "other")
NETWORK_MODES = ("nat", "tap", "hostonly", "bridge", "none")
DISK_FORMATS = ("qcow2",)

MIN_MEMORY_MB = 256
MAX_MEMORY_MB = 1_048_576
MAX_CPUS = 256
MIN_DISK_GB = 1
MAX_DISK_GB = 65_536

_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
_HOSTONLY_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,7}$")
_IFACE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,14}$")
_SNAPSHOT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_MAC_RE = re.compile(r"^(?:[0-9a-f]{2}:){5}[0-9a-f]{2}$")


def validate_name(value: object) -> str:
    if not isinstance(value, str) or not _NAME_RE.fullmatch(value):
        raise ValidationError(
            "nome inválido: use 1 a 32 caracteres entre a-z, 0-9, '-' e '_', "
            "começando por letra ou número"
        )
    return value


def validate_int(value: object, field: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field} deve ser um número inteiro")
    if not low <= value <= high:
        raise ValidationError(f"{field} deve estar entre {low} e {high}")
    return value


def validate_memory_mb(value: object) -> int:
    return validate_int(value, "memória (MB)", MIN_MEMORY_MB, MAX_MEMORY_MB)


def validate_cpus(value: object) -> int:
    return validate_int(value, "CPUs", 1, MAX_CPUS)


def validate_disk_gb(value: object) -> int:
    return validate_int(value, "disco (GB)", MIN_DISK_GB, MAX_DISK_GB)


def validate_choice(value: object, field: str, allowed: Iterable[str]) -> str:
    options = tuple(allowed)
    if not isinstance(value, str) or value not in options:
        raise ValidationError(f"{field} deve ser um destes: {', '.join(options)}")
    return value


def validate_bool(value: object, field: str) -> bool:
    if not isinstance(value, bool):
        raise ValidationError(f"{field} deve ser verdadeiro ou falso")
    return value


def validate_iface(value: object) -> str:
    if not isinstance(value, str) or not _IFACE_RE.fullmatch(value):
        raise ValidationError(
            "interface inválida: até 15 caracteres entre letras, números, '.', '-' e '_'"
        )
    return value


def validate_hostonly(value: object) -> str:
    """Nome de rede host-only: 1 a 8 caracteres, para caber nos nomes de interface."""
    if not isinstance(value, str) or not _HOSTONLY_RE.fullmatch(value):
        raise ValidationError(
            "nome de rede host-only inválido: use 1 a 8 caracteres entre a-z, 0-9 e '-', "
            "começando por letra ou número"
        )
    return value


def validate_snapshot_name(value: object) -> str:
    if not isinstance(value, str) or not _SNAPSHOT_RE.fullmatch(value):
        raise ValidationError(
            "nome de snapshot inválido: até 64 caracteres entre letras, números, '.', '-' e '_'"
        )
    return value


def validate_mac(value: object) -> str:
    if not isinstance(value, str):
        raise ValidationError("MAC inválido")
    mac = value.lower()
    if not _MAC_RE.fullmatch(mac):
        raise ValidationError("MAC inválido: use o formato 52:54:00:aa:bb:cc")
    if int(mac[:2], 16) & 1:
        raise ValidationError("MAC inválido: endereço multicast não pode ser usado em NIC")
    return mac


def generate_mac() -> str:
    """MAC unicast com o prefixo 52:54:00, o mesmo que o QEMU usa por padrão."""
    tail = secrets.token_bytes(3)
    return "52:54:00:" + ":".join(f"{b:02x}" for b in tail)


def validate_uuid(value: object) -> str:
    """UUID na forma canônica (minúsculas, com hífens). O UUID zerado é recusado."""
    try:
        parsed = uuid.UUID(value) if isinstance(value, str) else None
    except ValueError:
        parsed = None
    if parsed is None or parsed.int == 0 or str(parsed) != str(value).lower():
        raise ValidationError("UUID inválido")
    return str(parsed)


def generate_uuid() -> str:
    """UUID aleatório que identifica a VM para o sistema convidado (SMBIOS)."""
    return str(uuid.uuid4())


def validate_path(value: object, field: str = "caminho") -> Path:
    if isinstance(value, Path):
        text = str(value)
    elif isinstance(value, str):
        text = value
    else:
        raise ValidationError(f"{field} inválido")
    if not text or any(ord(c) < 32 or ord(c) == 127 for c in text):
        raise ValidationError(f"{field} inválido: vazio ou com caracteres de controle")
    if "," in text:
        raise ValidationError(f"{field} inválido: vírgula não é permitida")
    if text.startswith(("\\\\", "//")) or "://" in text:
        raise ValidationError(
            f"{field} não pode ser um caminho de rede (UNC) ou uma URL; "
            "abrir esse caminho faria o sistema tentar autenticar num servidor remoto"
        )
    path = Path(text)
    if not path.is_absolute():
        raise ValidationError(f"{field} deve ser um caminho absoluto")
    if ".." in path.parts:
        raise ValidationError(f"{field} não pode conter '..'")
    return path
