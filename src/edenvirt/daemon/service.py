"""Serviço de VMs: a camada que o daemon expõe, sem nenhum código de socket.

Segurança por Design
- Privilégios: nenhum. Roda como o usuário que iniciou o daemon.
- Arquivos sensíveis: configurações (~/.config), discos (~/.local/share) e
  sockets das VMs (XDG_RUNTIME_DIR). Nada é lido ou gravado fora dessas árvores.
- Mitigação: todo parâmetro recebido é validado antes de ser usado (nomes,
  caminhos, tamanhos, tipos). Parâmetros desconhecidos são recusados. Operações
  que alteram uma VM são serializadas por VM, então duas chamadas simultâneas
  não iniciam o QEMU duas vezes nem apagam um disco em uso. A exclusão de disco
  só atua no diretório fixo da VM (<dados>/vms/<nome>) e recusa link simbólico.
"""

from __future__ import annotations

import dataclasses
import logging
import os
import shutil
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .. import __version__
from ..backend import disk, nettap, runtime
from ..backend.layout import VMRuntime
from ..backend.qemu import BackendSettings, find_ovmf
from ..core.errors import BackendError, EdenVirtError, StoreError, ValidationError
from ..core.models import VMConfig
from ..core.store import VMStore
from ..core.validation import validate_bool, validate_name, validate_path, validate_snapshot_name
from .protocol import PROTOCOL_VERSION

log = logging.getLogger("edenvirt.service")

_MIN_STOP_TIMEOUT = 1.0
_MAX_STOP_TIMEOUT = 600.0
_DEFAULT_STOP_TIMEOUT = 60.0


class UnknownMethodError(EdenVirtError):
    """Método que o daemon não conhece."""


def _only(params: dict[str, Any], allowed: set[str], required: set[str] = frozenset()) -> None:
    unknown = set(params) - allowed
    if unknown:
        raise ValidationError(f"parâmetros desconhecidos: {', '.join(sorted(unknown))}")
    missing = required - params.keys()
    if missing:
        raise ValidationError(f"parâmetros obrigatórios ausentes: {', '.join(sorted(missing))}")


def _timeout(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValidationError("timeout deve ser um número de segundos")
    if not _MIN_STOP_TIMEOUT <= value <= _MAX_STOP_TIMEOUT:
        raise ValidationError(
            f"timeout deve estar entre {_MIN_STOP_TIMEOUT:.0f} e {_MAX_STOP_TIMEOUT:.0f} segundos"
        )
    return float(value)


class VMService:
    def __init__(
        self,
        *,
        config_root: Path,
        data_root: Path,
        runtime_root: Path,
        settings: BackendSettings,
    ) -> None:
        self._store = VMStore(config_root)
        self._data_root = Path(data_root)
        self._runtime_root = Path(runtime_root)
        self._settings = settings
        self._locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()
        self._methods: dict[str, Callable[[dict[str, Any]], Any]] = {
            "hello": self._hello,
            "vm.list": self._list,
            "net.list": self._net_list,
            "vm.get": self._get,
            "vm.create": self._create,
            "vm.delete": self._delete,
            "vm.start": self._start,
            "vm.stop": self._stop,
            "vm.pause": self._pause,
            "vm.resume": self._resume,
            "vm.status": self._status,
            "vm.console": self._console,
            "snapshot.list": self._snapshot_list,
            "snapshot.create": self._snapshot_create,
            "snapshot.apply": self._snapshot_apply,
            "snapshot.delete": self._snapshot_delete,
        }

    # -- entrada única ------------------------------------------------------
    def handle(self, method: str, params: dict[str, Any]) -> Any:
        handler = self._methods.get(method)
        if handler is None:
            raise UnknownMethodError(f"método desconhecido: {method}")
        return handler(params)

    # -- internos -----------------------------------------------------------
    def _vm_lock(self, name: str) -> threading.Lock:
        with self._locks_guard:
            return self._locks.setdefault(name, threading.Lock())

    def _rt(self, name: str) -> VMRuntime:
        return VMRuntime.for_vm(name, runtime_root=self._runtime_root, data_root=self._data_root)

    def _settings_for(self, vm: VMConfig) -> BackendSettings:
        """Resolve o firmware UEFI só quando a VM precisa dele."""
        if vm.uefi and self._settings.ovmf is None:
            return dataclasses.replace(self._settings, ovmf=find_ovmf())
        return self._settings

    def _load(self, params: dict[str, Any], allowed: set[str]) -> tuple[VMConfig, VMRuntime]:
        _only(params, allowed, {"name"})
        name = validate_name(params["name"])
        vm = self._store.load(name)
        return vm, self._rt(name)

    def _describe(self, vm: VMConfig, state: str) -> dict[str, Any]:
        data = vm.to_dict()
        data["state"] = state
        return data

    def _require_stopped(self, rt: VMRuntime, action: str) -> None:
        if runtime.is_running(rt):
            raise BackendError(f"desligue a VM '{rt.name}' antes de {action}")

    # -- métodos ------------------------------------------------------------
    def _hello(self, params: dict[str, Any]) -> dict[str, Any]:
        _only(params, set())
        return {
            "daemon": "edenvirtd",
            "version": __version__,
            "protocol": PROTOCOL_VERSION,
            "accel": self._settings.accel,
            "pid": os.getpid(),
        }

    def _list(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        _only(params, set())
        items: list[dict[str, Any]] = []
        for name in self._store.list_names():
            try:
                vm = self._store.load(name)
            except StoreError as exc:
                items.append({"name": name, "state": "error", "error": str(exc)})
                continue
            items.append(
                {
                    "name": vm.name,
                    "os_type": vm.os_type,
                    "memory_mb": vm.memory_mb,
                    "cpus": vm.cpus,
                    "state": runtime.status(self._rt(name)),
                }
            )
        return items

    def _net_list(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        _only(params, set())
        return nettap.list_taps(os.getuid())

    def _get(self, params: dict[str, Any]) -> dict[str, Any]:
        vm, rt = self._load(params, {"name"})
        return self._describe(vm, runtime.status(rt))

    def _status(self, params: dict[str, Any]) -> dict[str, Any]:
        vm, rt = self._load(params, {"name"})
        return {"name": vm.name, "state": runtime.status(rt)}

    def _create(self, params: dict[str, Any]) -> dict[str, Any]:
        allowed = {
            "name",
            "os_type",
            "memory_mb",
            "cpus",
            "disk_gb",
            "iso",
            "network_mode",
            "bridge",
            "tap",
            "uefi",
        }
        _only(params, allowed, {"name", "os_type", "memory_mb", "cpus", "disk_gb"})
        name = validate_name(params["name"])
        iso = params.get("iso")
        if iso is not None:
            iso = validate_path(iso, "iso")
            if not iso.is_file():
                raise ValidationError(f"ISO não encontrada: {iso}")
        uefi = validate_bool(params.get("uefi", True), "uefi")
        with self._vm_lock(name):
            if self._store.exists(name):
                raise StoreError(f"a VM '{name}' já existe")
            vm = VMConfig.create(
                name,
                params["os_type"],
                params["memory_mb"],
                params["cpus"],
                params["disk_gb"],
                data_root=self._data_root,
                iso=iso,
                network_mode=params.get("network_mode", "nat"),
                bridge=params.get("bridge", ""),
                tap=params.get("tap", ""),
                uefi=uefi,
            )
            if vm.disk.path.exists():
                raise StoreError(
                    f"já existe um disco em {vm.disk.path}; remova-o ou escolha outro nome"
                )
            self._store.save(vm)
        log.info("api: VM %s criada", name)
        return self._describe(vm, "stopped")

    def _delete(self, params: dict[str, Any]) -> dict[str, Any]:
        _only(params, {"name", "delete_disk"}, {"name"})
        name = validate_name(params["name"])
        delete_disk = validate_bool(params.get("delete_disk", False), "delete_disk")
        rt = self._rt(name)
        with self._vm_lock(name):
            if not self._store.exists(name):
                raise StoreError(f"VM '{name}' não encontrada")
            self._require_stopped(rt, "apagá-la")
            self._store.delete(name)
            shutil.rmtree(rt.run_dir, ignore_errors=True)
            disk_deleted = False
            if delete_disk:
                vm_dir = self._data_root / "vms" / name
                if vm_dir.is_symlink():
                    raise BackendError(f"{vm_dir} é um link simbólico; não vou apagar")
                if vm_dir.is_dir():
                    shutil.rmtree(vm_dir)
                    disk_deleted = True
        log.info("api: VM %s apagada (disco apagado: %s)", name, disk_deleted)
        return {"deleted": True, "disk_deleted": disk_deleted}

    def _start(self, params: dict[str, Any]) -> dict[str, Any]:
        vm, rt = self._load(params, {"name"})
        with self._vm_lock(vm.name):
            started = runtime.start(vm, rt, self._settings_for(vm))
        return {"started": started, "state": runtime.status(rt)}

    def _stop(self, params: dict[str, Any]) -> dict[str, Any]:
        _only(params, {"name", "force", "timeout"}, {"name"})
        name = validate_name(params["name"])
        force = validate_bool(params.get("force", False), "force")
        timeout = _timeout(params.get("timeout", _DEFAULT_STOP_TIMEOUT))
        self._store.load(name)
        rt = self._rt(name)
        with self._vm_lock(name):
            stopped = runtime.stop(rt, timeout=timeout, force=force)
        return {"stopped": stopped, "state": runtime.status(rt)}

    def _pause(self, params: dict[str, Any]) -> dict[str, Any]:
        vm, rt = self._load(params, {"name"})
        with self._vm_lock(vm.name):
            runtime.pause(rt)
        return {"state": runtime.status(rt)}

    def _resume(self, params: dict[str, Any]) -> dict[str, Any]:
        vm, rt = self._load(params, {"name"})
        with self._vm_lock(vm.name):
            runtime.resume(rt)
        return {"state": runtime.status(rt)}

    def _console(self, params: dict[str, Any]) -> dict[str, str]:
        vm, rt = self._load(params, {"name"})
        if not runtime.is_running(rt):
            raise BackendError(f"a VM '{vm.name}' não está em execução")
        return {"spice": str(rt.spice_sock), "serial": str(rt.serial_sock)}

    # -- snapshots ----------------------------------------------------------
    def _snapshot_list(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        vm, _ = self._load(params, {"name"})
        return [dataclasses.asdict(s) for s in disk.list_snapshots(vm.disk.path, self._settings)]

    def _snapshot_change(
        self,
        params: dict[str, Any],
        action: str,
        operation: Callable[[Path, str, BackendSettings], None],
    ) -> dict[str, str]:
        _only(params, {"name", "snapshot"}, {"name", "snapshot"})
        name = validate_name(params["name"])
        snapshot = validate_snapshot_name(params["snapshot"])
        vm = self._store.load(name)
        rt = self._rt(name)
        with self._vm_lock(name):
            self._require_stopped(rt, "alterar snapshots")
            operation(vm.disk.path, snapshot, self._settings)
        log.info("api: snapshot %s da VM %s (%s)", snapshot, name, action)
        return {"name": name, "snapshot": snapshot}

    def _snapshot_create(self, params: dict[str, Any]) -> dict[str, str]:
        return self._snapshot_change(params, "criado", disk.create_snapshot)

    def _snapshot_apply(self, params: dict[str, Any]) -> dict[str, str]:
        return self._snapshot_change(params, "restaurado", disk.apply_snapshot)

    def _snapshot_delete(self, params: dict[str, Any]) -> dict[str, str]:
        return self._snapshot_change(params, "removido", disk.delete_snapshot)
