"""Modelos de configuração da VM.

Toda instância é validada na criação (__post_init__): um objeto VMConfig que
existe é um objeto válido.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import ValidationError
from .validation import (
    DISK_FORMATS,
    NETWORK_MODES,
    OS_TYPES,
    generate_mac,
    generate_uuid,
    validate_bool,
    validate_choice,
    validate_cpus,
    validate_disk_gb,
    validate_hostonly,
    validate_iface,
    validate_mac,
    validate_memory_mb,
    validate_name,
    validate_path,
    validate_uuid,
)

BRIDGE_OBSOLETE = (
    "a opção de interface do modo bridge antigo não existe mais; use só "
    "'--network bridge' e escolha a placa ao configurar a ponte (veja docs/rede-ponte.md)"
)

_TOP_KEYS = {
    "name",
    "os_type",
    "memory_mb",
    "cpus",
    "uefi",
    "cpu_compat",
    "iso",
    "disk",
    "network",
    "internal",
    "uuid",
}
_REQUIRED_TOP_KEYS = {"name", "os_type", "memory_mb", "cpus", "disk"}


@dataclass(frozen=True)
class NetworkConfig:
    mode: str = "nat"
    mac: str = ""
    bridge: str = ""  # só para ler configurações antigas; o modo não inicia mais
    tap: str = ""
    hostonly: str = ""  # nome da rede host-only (o tap é escolhido ao ligar a VM)

    def __post_init__(self) -> None:
        mode = validate_choice(self.mode, "network.mode", NETWORK_MODES)
        mac = validate_mac(self.mac) if self.mac else generate_mac()
        bridge = ""
        tap = ""
        hostonly = ""
        if mode == "bridge":
            # Sem `bridge`: modo ponte atual. Com `bridge`: configuração antiga (helper
            # do QEMU), que é lida mas não inicia mais.
            if self.tap or self.hostonly:
                raise ValidationError("network.tap só pode ser usado no modo tap")
            bridge = validate_iface(self.bridge) if self.bridge else ""
        elif mode == "tap":
            if not self.tap:
                raise ValidationError("network.tap é obrigatório no modo tap")
            if self.bridge:
                raise ValidationError("network.bridge só pode ser usado no modo bridge")
            if self.hostonly:
                raise ValidationError("network.hostonly só pode ser usado no modo hostonly")
            tap = validate_iface(self.tap)
        elif mode == "hostonly":
            if not self.hostonly:
                raise ValidationError("network.hostonly é obrigatório no modo hostonly")
            if self.bridge or self.tap:
                raise ValidationError("network.tap e network.bridge não valem no modo hostonly")
            hostonly = validate_hostonly(self.hostonly)
        elif self.bridge or self.tap or self.hostonly:
            raise ValidationError(
                "network.bridge, network.tap e network.hostonly exigem o modo correspondente"
            )
        object.__setattr__(self, "mode", mode)
        object.__setattr__(self, "mac", mac)
        object.__setattr__(self, "bridge", bridge)
        object.__setattr__(self, "tap", tap)
        object.__setattr__(self, "hostonly", hostonly)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"mode": self.mode, "mac": self.mac}
        if self.bridge:
            data["bridge"] = self.bridge
        if self.tap:
            data["tap"] = self.tap
        if self.hostonly:
            data["hostonly"] = self.hostonly
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> NetworkConfig:
        _reject_unknown(data, {"mode", "mac", "bridge", "tap", "hostonly"}, "network")
        return cls(
            mode=data.get("mode", "nat"),
            mac=data.get("mac", ""),
            bridge=data.get("bridge", ""),
            tap=data.get("tap", ""),
            hostonly=data.get("hostonly", ""),
        )


@dataclass(frozen=True)
class InternalConfig:
    """Segunda placa de rede da VM, ligada a uma rede interna nomeada (só entre VMs)."""

    network: str
    mac: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "network", validate_name(self.network))
        mac = validate_mac(self.mac) if self.mac else generate_mac()
        object.__setattr__(self, "mac", mac)

    def to_dict(self) -> dict[str, Any]:
        return {"network": self.network, "mac": self.mac}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> InternalConfig:
        _reject_unknown(data, {"network", "mac"}, "internal")
        if "network" not in data:
            raise ValidationError("internal.network é obrigatório")
        return cls(network=data["network"], mac=data.get("mac", ""))


@dataclass(frozen=True)
class DiskConfig:
    path: Path
    size_gb: int
    format: str = "qcow2"

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", validate_path(self.path, "disk.path"))
        validate_disk_gb(self.size_gb)
        validate_choice(self.format, "disk.format", DISK_FORMATS)

    def to_dict(self) -> dict[str, Any]:
        return {"path": str(self.path), "size_gb": self.size_gb, "format": self.format}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DiskConfig:
        _reject_unknown(data, {"path", "size_gb", "format"}, "disk")
        for key in ("path", "size_gb"):
            if key not in data:
                raise ValidationError(f"disk.{key} é obrigatório")
        return cls(path=data["path"], size_gb=data["size_gb"], format=data.get("format", "qcow2"))


@dataclass(frozen=True)
class VMConfig:
    name: str
    os_type: str
    memory_mb: int
    cpus: int
    disk: DiskConfig
    network: NetworkConfig = field(default_factory=NetworkConfig)
    iso: Path | None = None
    uefi: bool = True
    internal: InternalConfig | None = None
    cpu_compat: bool = False  # CPU sem XSAVE, para convidados que travam no WHPX
    # Vazio nas VMs criadas antes da 1.7.0. Nunca é preenchido sozinho: mudar o UUID de um
    # Windows já instalado pode exigir nova ativação.
    uuid: str = ""

    def __post_init__(self) -> None:
        validate_name(self.name)
        validate_choice(self.os_type, "os_type", OS_TYPES)
        validate_memory_mb(self.memory_mb)
        validate_cpus(self.cpus)
        validate_bool(self.uefi, "uefi")
        validate_bool(self.cpu_compat, "cpu_compat")
        if not isinstance(self.disk, DiskConfig) or not isinstance(self.network, NetworkConfig):
            raise ValidationError("disk e network devem ser DiskConfig e NetworkConfig")
        if self.internal is not None and not isinstance(self.internal, InternalConfig):
            raise ValidationError("internal deve ser InternalConfig")
        if self.network.mode == "none" and self.internal is None:
            raise ValidationError("sem rede principal, a VM precisa de uma rede interna")
        if self.iso is not None:
            object.__setattr__(self, "iso", validate_path(self.iso, "iso"))
        if self.uuid:
            object.__setattr__(self, "uuid", validate_uuid(self.uuid))

    @classmethod
    def create(
        cls,
        name: str,
        os_type: str,
        memory_mb: int,
        cpus: int,
        disk_size_gb: int,
        *,
        data_root: Path,
        iso: Path | str | None = None,
        network_mode: str = "nat",
        bridge: str = "",
        tap: str = "",
        uefi: bool = True,
        internal: str = "",
        hostonly: str = "",
        cpu_compat: bool = False,
    ) -> VMConfig:
        """Cria uma VM nova com o disco no diretório de dados padrão."""
        validate_name(name)
        if bridge:
            raise ValidationError(BRIDGE_OBSOLETE)
        disk = DiskConfig(path=Path(data_root) / "vms" / name / "disk.qcow2", size_gb=disk_size_gb)
        return cls(
            name=name,
            os_type=os_type,
            memory_mb=memory_mb,
            cpus=cpus,
            disk=disk,
            network=NetworkConfig(mode=network_mode, tap=tap, hostonly=hostonly),
            iso=Path(iso) if iso else None,
            uefi=uefi,
            internal=InternalConfig(network=internal) if internal else None,
            cpu_compat=cpu_compat,
            uuid=generate_uuid(),
        )

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "name": self.name,
            "os_type": self.os_type,
            "memory_mb": self.memory_mb,
            "cpus": self.cpus,
            "uefi": self.uefi,
        }
        if self.cpu_compat:  # só é gravado quando ligado: arquivos antigos não mudam
            data["cpu_compat"] = True
        if self.uuid:
            data["uuid"] = self.uuid
        if self.iso is not None:
            data["iso"] = str(self.iso)
        data["disk"] = self.disk.to_dict()
        data["network"] = self.network.to_dict()
        if self.internal is not None:
            data["internal"] = self.internal.to_dict()
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VMConfig:
        _reject_unknown(data, _TOP_KEYS, "VM")
        missing = _REQUIRED_TOP_KEYS - data.keys()
        if missing:
            raise ValidationError(f"campos obrigatórios ausentes: {', '.join(sorted(missing))}")
        if not isinstance(data["disk"], dict) or not isinstance(data.get("network", {}), dict):
            raise ValidationError("disk e network devem ser tabelas")
        if "internal" in data and not isinstance(data["internal"], dict):
            raise ValidationError("internal deve ser uma tabela")
        return cls(
            name=data["name"],
            os_type=data["os_type"],
            memory_mb=data["memory_mb"],
            cpus=data["cpus"],
            uefi=data.get("uefi", True),
            cpu_compat=data.get("cpu_compat", False),
            uuid=validate_uuid(data["uuid"]) if "uuid" in data else "",
            iso=Path(data["iso"]) if data.get("iso") else None,
            disk=DiskConfig.from_dict(data["disk"]),
            network=NetworkConfig.from_dict(data.get("network", {})),
            internal=InternalConfig.from_dict(data["internal"]) if "internal" in data else None,
        )


def _reject_unknown(data: dict[str, Any], allowed: set[str], where: str) -> None:
    unknown = set(data) - allowed
    if unknown:
        raise ValidationError(f"campos desconhecidos em {where}: {', '.join(sorted(unknown))}")
