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

import contextlib
import dataclasses
import logging
import os
import shutil
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .. import __version__
from ..backend import bridged, disk, netswitch, nettap, runtime, vmarchive
from ..backend.layout import NET_DIR, VMRuntime
from ..backend.qemu import BackendSettings, find_ovmf
from ..core.errors import BackendError, EdenVirtError, StoreError, ValidationError
from ..core.models import InternalConfig, NetworkConfig, VMConfig
from ..core.netstore import NetStore
from ..core.store import VMStore
from ..core.validation import (
    generate_uuid,
    validate_bool,
    validate_disk_gb,
    validate_hostonly,
    validate_name,
    validate_path,
    validate_snapshot_name,
)
from ..platforms import CAP_BRIDGE, current
from .protocol import PROTOCOL_VERSION

log = logging.getLogger("edenvirt.service")

_MIN_STOP_TIMEOUT = 1.0
_MAX_STOP_TIMEOUT = 600.0
_DEFAULT_STOP_TIMEOUT = 60.0
_GIB = 2**30
_EDITABLE = {
    "memory_mb",
    "cpus",
    "iso",
    "network_mode",
    "tap",
    "hostonly",
    "disk_gb",
    "internal",
    "cpu_compat",
}


# O disco do clone é uma cópia exata: a identidade gravada dentro do sistema vem junto.
_CLONE_IDENTITY = {
    "linux": (
        "O clone nasce com as mesmas chaves SSH, machine-id e nome do original. Rode nele o "
        "edenvirt-preparar-clone antes de usar as duas VMs na mesma rede (docs/clonar.md)."
    ),
    "windows": (
        "Se o Windows original não passou pelo Sysprep, o clone tem o mesmo SID e nome de "
        "computador, e a autenticação entre as duas máquinas pode falhar (docs/clonar.md)."
    ),
    "other": (
        "O clone nasce com a mesma identidade do original (nome, chaves e licença). "
        "Troque-a antes de usar as duas VMs na mesma rede (docs/clonar.md)."
    ),
}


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


def _diff(old: VMConfig, new: VMConfig) -> dict[str, list[Any]]:
    """O que mudou entre duas configurações, no formato campo: [antes, depois]."""
    changes: dict[str, list[Any]] = {}
    if old.memory_mb != new.memory_mb:
        changes["memory_mb"] = [old.memory_mb, new.memory_mb]
    if old.cpus != new.cpus:
        changes["cpus"] = [old.cpus, new.cpus]
    if old.iso != new.iso:
        changes["iso"] = [str(old.iso) if old.iso else None, str(new.iso) if new.iso else None]
    if (old.network.mode, old.network.tap, old.network.bridge, old.network.hostonly) != (
        new.network.mode,
        new.network.tap,
        new.network.bridge,
        new.network.hostonly,
    ):
        changes["network"] = [_net_label(old.network), _net_label(new.network)]
    old_internal = old.internal.network if old.internal else None
    new_internal = new.internal.network if new.internal else None
    if old_internal != new_internal:
        changes["internal"] = [old_internal, new_internal]
    if old.disk.size_gb != new.disk.size_gb:
        changes["disk_gb"] = [old.disk.size_gb, new.disk.size_gb]
    if old.cpu_compat != new.cpu_compat:
        changes["cpu_compat"] = [old.cpu_compat, new.cpu_compat]
    return changes


def _net_label(net: NetworkConfig) -> str:
    extra = net.tap or net.bridge or net.hostonly
    return f"{net.mode} ({extra})" if extra else net.mode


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
        self._nets = NetStore(config_root)
        self._net_lock = threading.Lock()
        self._data_root = Path(data_root)
        self._runtime_root = Path(runtime_root)
        self._settings = settings
        self._locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()
        self._methods: dict[str, Callable[[dict[str, Any]], Any]] = {
            "hello": self._hello,
            "vm.list": self._list,
            "net.list": self._net_list,
            "net.hostonly": self._net_hostonly,
            "net.bridge": self._net_bridge,
            "network.list": self._network_list,
            "network.create": self._network_create,
            "network.delete": self._network_delete,
            "vm.get": self._get,
            "vm.create": self._create,
            "vm.update": self._update,
            "vm.rename": self._rename,
            "vm.clone": self._clone,
            "vm.export": self._export,
            "vm.import_info": self._import_info,
            "vm.import": self._import,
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
        return nettap.list_taps(current().user_id())

    def _net_hostonly(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        _only(params, set())
        return nettap.list_hostonly(current().user_id())

    def _net_bridge(self, params: dict[str, Any]) -> dict[str, Any]:
        """Placas onde dá para criar a ponte e, com `name`, a situação da ponte da VM."""
        _only(params, {"name"})
        plat = current()
        result: dict[str, Any] = {"supported": plat.supports(CAP_BRIDGE), "cards": [], "vm": None}
        if not result["supported"]:
            return result
        result["cards"] = bridged.list_cards()
        result["card_ids"] = bridged.card_ids()
        if "name" in params:
            vm = self._store.load(validate_name(params["name"]))
            info = bridged.status(vm.network.mac, plat.user_id())
            result["vm"] = {"name": vm.name, "mac": vm.network.mac, "mode": vm.network.mode, **info}
        return result

    def _require_bridge_support(self) -> None:
        if not current().supports(CAP_BRIDGE):
            raise BackendError("o modo ponte ainda não está disponível neste sistema")

    def _require_network(self, name: str) -> None:
        if not self._nets.exists(name):
            raise StoreError(
                f"a rede interna '{name}' não existe; crie com: edenvirt network create {name}"
            )

    def _network_users(self, name: str) -> list[str]:
        users = []
        for vm_name in self._store.list_names():
            try:
                vm = self._store.load(vm_name)
            except StoreError:
                continue
            if vm.internal is not None and vm.internal.network == name:
                users.append(vm_name)
        return users

    def _network_list(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        _only(params, set())
        rt_root = self._runtime_root / NET_DIR
        return [
            {
                "name": name,
                "active": netswitch.network_active(rt_root, name),
                "vms": self._network_users(name),
            }
            for name in self._nets.list_names()
        ]

    def _network_create(self, params: dict[str, Any]) -> dict[str, Any]:
        _only(params, {"name"}, {"name"})
        name = validate_name(params["name"])
        with self._net_lock:
            self._nets.create(name)
        log.info("api: rede interna %s criada", name)
        return {"name": name, "active": False, "vms": []}

    def _network_delete(self, params: dict[str, Any]) -> dict[str, Any]:
        _only(params, {"name"}, {"name"})
        name = validate_name(params["name"])
        with self._net_lock:
            if not self._nets.exists(name):
                raise StoreError(f"rede interna '{name}' não encontrada")
            users = self._network_users(name)
            if users:
                raise BackendError(
                    f"a rede '{name}' está em uso pelas VMs: {', '.join(users)}; "
                    "tire a rede delas antes (edenvirt edit NOME --no-internal)"
                )
            self._nets.delete(name)
            shutil.rmtree(self._runtime_root / NET_DIR / name, ignore_errors=True)
        log.info("api: rede interna %s apagada", name)
        return {"deleted": True}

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
            "hostonly",
            "uefi",
            "internal",
            "cpu_compat",
        }
        _only(params, allowed, {"name", "os_type", "memory_mb", "cpus", "disk_gb"})
        internal = params.get("internal") or ""
        if internal:
            self._require_network(internal)
        name = validate_name(params["name"])
        iso = params.get("iso")
        if iso is not None:
            iso = validate_path(iso, "iso")
            if not iso.is_file():
                raise ValidationError(f"ISO não encontrada: {iso}")
        uefi = validate_bool(params.get("uefi", True), "uefi")
        cpu_compat = validate_bool(params.get("cpu_compat", False), "cpu_compat")
        if params.get("network_mode") == "bridge":
            self._require_bridge_support()
        if params.get("network_mode") == "hostonly":
            nettap.check_hostonly(
                validate_hostonly(params.get("hostonly", "")), current().user_id()
            )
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
                hostonly=params.get("hostonly", ""),
                uefi=uefi,
                internal=internal,
                cpu_compat=cpu_compat,
            )
            if vm.disk.path.exists():
                raise StoreError(
                    f"já existe um disco em {vm.disk.path}; remova-o ou escolha outro nome"
                )
            self._store.save(vm)
        log.info("api: VM %s criada", name)
        return self._describe(vm, "stopped")

    def _update(self, params: dict[str, Any]) -> dict[str, Any]:
        _only(params, {"name", "undo", *_EDITABLE}, {"name"})
        name = validate_name(params["name"])
        undo = validate_bool(params.get("undo", False), "undo")
        requested = _EDITABLE & params.keys()
        if undo and requested:
            raise ValidationError("desfazer não pode ser combinado com outras alterações")
        if not undo and not requested:
            raise ValidationError("informe ao menos uma alteração")
        rt = self._rt(name)
        with self._vm_lock(name):
            old = self._store.load(name)
            self._require_stopped(rt, "editá-la")
            if undo:
                new, warnings = self._undo(old)
            else:
                new, warnings = self._apply_update(old, params)
        changes = _diff(old, new)
        log.info("api: VM %s editada (%s)", name, ", ".join(sorted(changes)) or "sem mudanças")
        return {
            **self._describe(new, "stopped"),
            "changed": bool(changes),
            "changes": changes,
            "warnings": warnings,
        }

    def _plan_update(self, old: VMConfig, params: dict[str, Any]) -> tuple[VMConfig, int | None]:
        """Valida tudo e monta a nova configuração, sem alterar nada no disco."""
        fields: dict[str, Any] = {}
        if "memory_mb" in params:
            fields["memory_mb"] = params["memory_mb"]
        if "cpus" in params:
            fields["cpus"] = params["cpus"]
        if "cpu_compat" in params:
            fields["cpu_compat"] = validate_bool(params["cpu_compat"], "cpu_compat")
        if "iso" in params:
            iso = params["iso"]
            if iso is not None:
                iso = validate_path(iso, "iso")
                if not iso.is_file():
                    raise ValidationError(f"ISO não encontrada: {iso}")
            fields["iso"] = iso
        if "network_mode" in params or "tap" in params or "hostonly" in params:
            fields["network"] = self._plan_network(old, params)
        if "internal" in params:
            wanted_net = params["internal"]
            if wanted_net is None:
                fields["internal"] = None
            else:
                name_net = validate_name(wanted_net)
                self._require_network(name_net)
                same = old.internal is not None and old.internal.network == name_net
                fields["internal"] = old.internal if same else InternalConfig(network=name_net)
        grow_gb: int | None = None
        if "disk_gb" in params:
            wanted = validate_disk_gb(params["disk_gb"])
            if old.disk.path.exists():
                current = disk.virtual_size_bytes(old.disk.path, self._settings)
                if wanted * _GIB < current:
                    raise BackendError(
                        f"o disco tem {current / _GIB:g} GB e só pode aumentar: reduzir "
                        "apagaria dados. Para um disco menor, crie outra VM e copie os dados"
                    )
                if wanted * _GIB > current:
                    grow_gb = wanted
            fields["disk"] = dataclasses.replace(old.disk, size_gb=wanted)
        return dataclasses.replace(old, **fields), grow_gb

    def _plan_network(self, old: VMConfig, params: dict[str, Any]) -> NetworkConfig:
        if "hostonly" in params and "tap" in params:
            raise ValidationError("use --tap ou --hostonly, não os dois")
        if params.get("network_mode"):
            mode = params["network_mode"]
        elif "tap" in params:
            mode = "tap"
        elif "hostonly" in params:
            mode = "hostonly"
        else:
            mode = old.network.mode
        tap = params.get("tap", old.network.tap if mode == "tap" else "")
        hostonly = params.get("hostonly", old.network.hostonly if mode == "hostonly" else "")
        if tap and mode != "tap":
            raise ValidationError("--tap só vale com a rede em modo tap")
        if hostonly and mode != "hostonly":
            raise ValidationError("--hostonly só vale com a rede em modo hostonly")
        if mode == "tap" and not tap:
            raise ValidationError("informe o tap com --tap NOME (veja os seus com 'edenvirt net')")
        if mode == "hostonly" and not hostonly:
            raise ValidationError(
                "informe a rede com --hostonly NOME (veja as suas com 'edenvirt net --hostonly')"
            )
        new = NetworkConfig(mode=mode, mac=old.network.mac, tap=tap, hostonly=hostonly)
        if new.mode == "bridge" and old.network.mode != "bridge":
            self._require_bridge_support()
        if (new.mode, new.tap) != (old.network.mode, old.network.tap) and new.mode == "tap":
            nettap.check_tap(new.tap, current().user_id())
        if new.mode == "hostonly" and (new.mode, new.hostonly) != (
            old.network.mode,
            old.network.hostonly,
        ):
            nettap.check_hostonly(new.hostonly, current().user_id())
        return new

    def _apply_update(self, old: VMConfig, params: dict[str, Any]) -> tuple[VMConfig, list[str]]:
        new, grow_gb = self._plan_update(old, params)
        warnings: list[str] = []
        if grow_gb is not None:
            # O aumento é irreversível, então só roda depois de tudo validado.
            disk.grow_disk(old.disk.path, grow_gb, self._settings)
            warnings.append(
                "O disco aumentou, mas o sistema da VM ainda não usa o espaço novo: "
                "estenda a partição e o sistema de arquivos dentro da VM."
            )
            if disk.list_snapshots(old.disk.path, self._settings):
                warnings.append(
                    "Restaurar um snapshot criado antes do aumento devolve o disco ao "
                    "tamanho antigo."
                )
        if new != old:
            try:
                self._store.save(new, overwrite=True)
            except StoreError as exc:
                if grow_gb is None:
                    raise
                raise StoreError(
                    f"o disco foi aumentado para {grow_gb} GB, mas a configuração não pôde "
                    f"ser gravada ({exc}); repita o comando"
                ) from exc
        return new, warnings

    def _undo(self, old: VMConfig) -> tuple[VMConfig, list[str]]:
        restored = self._store.rollback(old.name)
        warnings: list[str] = []
        if restored.disk.path.exists():
            try:
                actual = disk.virtual_size_bytes(restored.disk.path, self._settings)
            except BackendError as exc:
                # A configuração já foi restaurada; só não dá para conferir o tamanho.
                log.warning("api: não consegui ler o tamanho do disco de %s: %s", old.name, exc)
                return restored, warnings
            actual_gb = -(-actual // _GIB)
            if actual_gb > restored.disk.size_gb:
                # O disco só aumenta: a configuração acompanha o tamanho real.
                restored = dataclasses.replace(
                    restored, disk=dataclasses.replace(restored.disk, size_gb=actual_gb)
                )
                self._store.save(restored, overwrite=True)
                warnings.append("O aumento do disco não é desfeito: o disco só pode aumentar.")
        return restored, warnings

    def _rename(self, params: dict[str, Any]) -> dict[str, Any]:
        """Renomeia uma VM parada: configuração e pasta de dados, com volta se algo falhar."""
        _only(params, {"name", "new_name"}, {"name", "new_name"})
        old_name = validate_name(params["name"])
        new_name = validate_name(params["new_name"])
        if old_name == new_name:
            raise ValidationError("o nome novo é igual ao atual")
        rt = self._rt(old_name)
        self._rt(new_name)  # recusa cedo um nome que estoura o limite do socket
        with contextlib.ExitStack() as stack:
            for name in sorted((old_name, new_name)):  # ordem fixa evita impasse
                stack.enter_context(self._vm_lock(name))
            old = self._store.load(old_name)
            self._require_stopped(rt, "renomeá-la")
            if self._store.exists(new_name):
                raise StoreError(f"a VM '{new_name}' já existe")
            old_dir = self._data_root / "vms" / old_name
            new_dir = self._data_root / "vms" / new_name
            if old_dir.is_symlink():
                raise BackendError(f"{old_dir} é um link simbólico; não vou mover")
            if os.path.lexists(new_dir):
                raise StoreError(f"já existe {new_dir}; remova-o ou escolha outro nome")
            disk_path = old.disk.path
            if disk_path.is_relative_to(old_dir):
                # Disco na pasta padrão da VM acompanha a pasta; disco externo fica onde está.
                disk_path = new_dir / disk_path.relative_to(old_dir)
            new = dataclasses.replace(
                old, name=new_name, disk=dataclasses.replace(old.disk, path=disk_path)
            )
            self._store.save(new)
            moved = False
            try:
                if old_dir.is_dir():
                    os.rename(old_dir, new_dir)
                    moved = True
                self._store.delete(old_name)
            except BaseException as exc:
                if moved:
                    os.rename(new_dir, old_dir)
                self._store.delete(new_name)
                if isinstance(exc, OSError):
                    raise StoreError(
                        f"não consegui renomear a VM '{old_name}' ({exc}); nada foi alterado"
                    ) from exc
                raise
            shutil.rmtree(rt.run_dir, ignore_errors=True)
        log.info("api: VM %s renomeada para %s", old_name, new_name)
        return {**self._describe(new, "stopped"), "old_name": old_name}

    # -- clonar --------------------------------------------------------------
    def _clone(self, params: dict[str, Any]) -> dict[str, Any]:
        """Copia uma VM parada: disco próprio, MAC e UUID novos, sem snapshots."""
        _only(params, {"name", "new_name"}, {"name", "new_name"})
        name = validate_name(params["name"])
        new_name = validate_name(params["new_name"])
        if name == new_name:
            raise ValidationError("o clone precisa de um nome diferente do original")
        rt = self._rt(name)
        self._rt(new_name)  # recusa cedo um nome que estoura o limite do socket
        with contextlib.ExitStack() as stack:
            for locked in sorted((name, new_name)):  # ordem fixa evita impasse
                stack.enter_context(self._vm_lock(locked))
            source = self._store.load(name)
            self._require_stopped(rt, "cloná-la")
            self._require_free_name(new_name)
            clone, warnings = self._plan_clone(source, new_name)
            vms_dir = self._data_root / "vms"
            vms_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            # A cópia nasce numa pasta temporária: se falhar no meio, nada fica no lugar da VM.
            staging = Path(tempfile.mkdtemp(prefix=".clone-", dir=vms_dir))
            current().restrict_dir(staging)
            try:
                if source.disk.path.is_file():
                    if disk.list_snapshots(source.disk.path, self._settings):
                        warnings.append(
                            "Os snapshots não vão para o clone: só o estado atual do disco."
                        )
                    disk.copy_disk(source.disk.path, staging / clone.disk.path.name, self._settings)
                    warnings.append(_CLONE_IDENTITY[source.os_type])
                else:
                    warnings.append(
                        "A VM original ainda não tem disco: o clone leva só a configuração, "
                        "e o disco dele nasce no primeiro uso."
                    )
                if source.uefi and rt.vars_path.is_file() and not rt.vars_path.is_symlink():
                    copied = staging / rt.vars_path.name
                    shutil.copyfile(rt.vars_path, copied)
                    current().restrict_file(copied)
                vm_dir = vms_dir / new_name
                os.rename(staging, vm_dir)
                try:
                    self._store.save(clone)
                except BaseException:
                    shutil.rmtree(vm_dir, ignore_errors=True)
                    self._store.delete(new_name)
                    raise
            finally:
                shutil.rmtree(staging, ignore_errors=True)
        log.info("api: VM %s clonada para %s", name, new_name)
        return {**self._describe(clone, "stopped"), "source": name, "warnings": warnings}

    def _plan_clone(self, source: VMConfig, new_name: str) -> tuple[VMConfig, list[str]]:
        """Configuração do clone: tudo igual, menos o que identifica a VM."""
        warnings: list[str] = []
        net = source.network
        mode = net.mode
        if mode == "tap":
            mode = "nat"
            warnings.append(
                f"O tap '{net.tap}' é de uma VM só: o clone ficou em NAT, com acesso à internet. "
                "Para isolá-lo, escolha outro tap em Editar antes de ligar."
            )
        elif mode == "bridge":
            warnings.append(
                "O clone tem MAC novo: se ele não ligar, configure a ponte também para ele."
            )
        internal = source.internal
        clone = dataclasses.replace(
            source,
            name=new_name,
            disk=dataclasses.replace(
                source.disk, path=self._data_root / "vms" / new_name / "disk.qcow2"
            ),
            network=NetworkConfig(mode=mode, hostonly=net.hostonly),
            internal=InternalConfig(network=internal.network) if internal else None,
            uuid=generate_uuid(),
        )
        return clone, warnings

    # -- exportar e importar (arquivo .evm) ----------------------------------
    def _name_taken(self, name: str) -> bool:
        return self._store.exists(name) or os.path.lexists(self._data_root / "vms" / name)

    def _free_name(self, base: str) -> str:
        for number in range(2, 1000):
            suffix = f"-{number}"
            candidate = base[: 32 - len(suffix)] + suffix
            if not self._name_taken(candidate):
                return candidate
        raise StoreError("não achei um nome livre; informe um nome")

    def _export(self, params: dict[str, Any]) -> dict[str, Any]:
        """Grava um arquivo .evm (configuração, disco compactado e variáveis UEFI)."""
        _only(params, {"name", "path", "overwrite"}, {"name", "path"})
        name = validate_name(params["name"])
        target = validate_path(params["path"], "arquivo")
        if target.suffix != vmarchive.EXTENSION:
            raise ValidationError(f"o arquivo deve terminar em {vmarchive.EXTENSION}")
        overwrite = validate_bool(params.get("overwrite", False), "overwrite")
        rt = self._rt(name)
        with self._vm_lock(name):
            vm = self._store.load(name)
            self._require_stopped(rt, "exportá-la")
            result = vmarchive.export_vm(
                vm, rt.vars_path, target, self._settings, overwrite=overwrite
            )
        warnings = []
        if vm.network.mode == "bridge":
            warnings.append(
                "A ponte é deste computador: o arquivo leva a VM com NAT. "
                "No destino, escolha a ponte em Editar."
            )
        if result.snapshots_dropped:
            warnings.append(
                f"{result.snapshots_dropped} snapshot(s) não vão no arquivo: "
                "só o estado atual do disco é exportado."
            )
        if not result.has_disk:
            warnings.append(
                "A VM ainda não foi ligada: o arquivo leva só a configuração, "
                "e o disco nasce no primeiro uso."
            )
        log.info("api: VM %s exportada", name)
        return {
            "path": str(result.path),
            "bytes": result.size_bytes,
            "has_disk": result.has_disk,
            "snapshots_dropped": result.snapshots_dropped,
            "warnings": warnings,
        }

    def _import_info(self, params: dict[str, Any]) -> dict[str, Any]:
        """Resumo de um arquivo .evm e um nome livre para a VM importada."""
        _only(params, {"path"}, {"path"})
        manifest = vmarchive.peek_manifest(validate_path(params["path"], "arquivo"))
        taken = self._name_taken(manifest.name)
        return {
            "name": manifest.name,
            "os_type": manifest.os_type,
            "memory_mb": manifest.memory_mb,
            "cpus": manifest.cpus,
            "disk_gb": manifest.disk_gb,
            "has_disk": manifest.has_disk,
            "name_taken": taken,
            "suggested_name": self._free_name(manifest.name) if taken else manifest.name,
        }

    def _import(self, params: dict[str, Any]) -> dict[str, Any]:
        """Cria uma VM nova a partir de um arquivo .evm (MAC novo, sem tap, sem snapshots)."""
        _only(params, {"path", "name"}, {"path"})
        path = validate_path(params["path"], "arquivo")
        peek = vmarchive.peek_manifest(path)
        name = validate_name(params["name"]) if params.get("name") is not None else peek.name
        self._rt(name)  # recusa cedo um nome que estoura o limite do socket
        self._require_free_name(name)
        vms_dir = self._data_root / "vms"
        vms_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        staging = Path(tempfile.mkdtemp(prefix=".import-", dir=vms_dir))
        current().restrict_dir(staging)
        try:
            extracted = vmarchive.extract(path, staging, self._settings)
            with self._vm_lock(name):
                self._require_free_name(name)
                vm, warnings = self._vm_from_import(extracted, name)
                vm_dir = vms_dir / name
                try:
                    os.mkdir(vm_dir, 0o700)
                except FileExistsError as exc:
                    raise StoreError(f"já existe {vm_dir}; escolha outro nome") from exc
                try:
                    if extracted.disk_path is not None:
                        os.replace(extracted.disk_path, vm.disk.path)
                    if extracted.vars_path is not None:
                        os.replace(extracted.vars_path, vm_dir / "OVMF_VARS.fd")
                    self._store.save(vm)
                except BaseException:
                    shutil.rmtree(vm_dir, ignore_errors=True)
                    self._store.delete(name)
                    raise
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        log.info("api: VM %s importada de arquivo .evm", name)
        return {**self._describe(vm, "stopped"), "warnings": warnings, "imported": True}

    def _require_free_name(self, name: str) -> None:
        if self._name_taken(name):
            raise StoreError(
                f"a VM '{name}' já existe; use outro nome, por exemplo '{self._free_name(name)}'"
            )

    def _vm_from_import(
        self, extracted: vmarchive.Extracted, name: str
    ) -> tuple[VMConfig, list[str]]:
        manifest = extracted.manifest
        warnings: list[str] = []
        mode = manifest.network_mode
        if mode == "tap":
            mode = "nat"
            warnings.append(
                "O modo tap era do computador de origem: a VM voltou para NAT. "
                "Ajuste em Editar se precisar."
            )
        hostonly = ""
        if mode == "hostonly":
            if manifest.hostonly in {n["name"] for n in nettap.list_hostonly(current().user_id())}:
                hostonly = manifest.hostonly
            else:
                mode = "nat"
                warnings.append(
                    f"A rede host-only '{manifest.hostonly}' não existe aqui: a VM voltou para "
                    f"NAT. Crie com 'sudo edenvirt-net hostonly create {manifest.hostonly}' "
                    "e use Editar."
                )
        internal = ""
        if manifest.internal:
            if self._nets.exists(manifest.internal):
                internal = manifest.internal
            else:
                warnings.append(
                    f"A rede interna '{manifest.internal}' não existe aqui: a VM veio sem ela. "
                    f"Crie com 'edenvirt network create {manifest.internal}' e use Editar."
                )
        if mode == "none" and not internal:
            mode = "nat"
            warnings.append("Sem a rede interna, a VM veio com NAT.")
        size_gb = (
            vmarchive.disk_gb_from_bytes(extracted.virtual_bytes)
            if extracted.disk_path is not None
            else manifest.disk_gb
        )
        vm = VMConfig.create(
            name,
            manifest.os_type,
            manifest.memory_mb,
            manifest.cpus,
            size_gb,
            data_root=self._data_root,
            network_mode=mode,
            hostonly=hostonly,
            uefi=manifest.uefi,
            internal=internal,
            cpu_compat=manifest.cpu_compat,
        )
        return vm, warnings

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
        if vm.internal is not None:
            self._require_network(vm.internal.network)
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
        *,
        sync_size: bool = False,
    ) -> dict[str, str]:
        _only(params, {"name", "snapshot"}, {"name", "snapshot"})
        name = validate_name(params["name"])
        snapshot = validate_snapshot_name(params["snapshot"])
        vm = self._store.load(name)
        rt = self._rt(name)
        with self._vm_lock(name):
            self._require_stopped(rt, "alterar snapshots")
            operation(vm.disk.path, snapshot, self._settings)
            if sync_size:
                self._sync_disk_size(vm)
        log.info("api: snapshot %s da VM %s (%s)", snapshot, name, action)
        return {"name": name, "snapshot": snapshot}

    def _snapshot_create(self, params: dict[str, Any]) -> dict[str, str]:
        return self._snapshot_change(params, "criado", disk.create_snapshot)

    def _snapshot_apply(self, params: dict[str, Any]) -> dict[str, str]:
        return self._snapshot_change(params, "restaurado", disk.apply_snapshot, sync_size=True)

    def _sync_disk_size(self, vm: VMConfig) -> None:
        """Restaurar um snapshot muda o tamanho da imagem; a configuração acompanha."""
        try:
            actual_gb = -(-disk.virtual_size_bytes(vm.disk.path, self._settings) // _GIB)
        except BackendError as exc:
            log.warning("api: não consegui ler o tamanho do disco de %s: %s", vm.name, exc)
            return
        if actual_gb != vm.disk.size_gb:
            fixed = dataclasses.replace(vm, disk=dataclasses.replace(vm.disk, size_gb=actual_gb))
            self._store.save(fixed, overwrite=True)
            log.info("api: tamanho do disco de %s ajustado para %d GB", vm.name, actual_gb)

    def _snapshot_delete(self, params: dict[str, Any]) -> dict[str, str]:
        return self._snapshot_change(params, "removido", disk.delete_snapshot)
