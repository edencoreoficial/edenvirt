#!/usr/bin/env python3
"""Teste de fumaça com QEMU/KVM real, para rodar na VM de lab.

Uso: python scripts/lab_smoke.py [--iso /caminho/debian.iso]

Segurança por Design
- Privilégios: usuário comum no grupo kvm.
- Arquivos sensíveis: cria e remove a VM "lab-smoke" (config, disco, variáveis UEFI).
- Mitigação: só mexe nos arquivos da VM "lab-smoke". No fim, sempre desliga a VM
  e apaga o que criou, mesmo se uma etapa falhar.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import time
from pathlib import Path

from edenvm_manager.backend import disk, runtime
from edenvm_manager.backend.layout import VMRuntime
from edenvm_manager.backend.qemu import BackendSettings, find_ovmf
from edenvm_manager.core import paths
from edenvm_manager.core.errors import EdenVMError
from edenvm_manager.core.log import setup_logging
from edenvm_manager.core.models import VMConfig
from edenvm_manager.core.store import VMStore

NAME = "lab-smoke"


class CheckFailed(Exception):
    pass


def check(condition: bool, message: str) -> None:
    if not condition:
        raise CheckFailed(message)
    print(f"[ok] {message}")


def run(iso: Path | None) -> None:
    settings = BackendSettings(accel="kvm", ovmf=find_ovmf())
    store = VMStore(paths.config_dir())
    vm = VMConfig.create(NAME, "linux", 1024, 1, 5, data_root=paths.data_dir(), iso=iso)
    rt = VMRuntime.for_vm(NAME, runtime_root=paths.runtime_dir(), data_root=paths.data_dir())

    store.save(vm, overwrite=True)
    check(store.load(NAME) == vm, "configuração gravada e relida sem diferença")

    check(runtime.start(vm, rt, settings), "VM iniciou")
    check(runtime.start(vm, rt, settings) is False, "iniciar de novo não faz nada (idempotente)")
    check(runtime.status(rt) == "running", "estado é running")
    for sock in (rt.qmp_sock, rt.spice_sock, rt.serial_sock):
        check(sock.exists(), f"socket {sock.name} existe")

    time.sleep(3)
    runtime.pause(rt)
    check(runtime.status(rt) == "paused", "pausou")
    runtime.resume(rt)
    check(runtime.status(rt) == "running", "retomou")

    check(runtime.stop(rt, timeout=10, force=True), "VM foi desligada")
    check(runtime.status(rt) == "stopped", "estado é stopped")

    disk.create_snapshot(vm.disk.path, "s1", settings)
    check(
        any(s.name == "s1" for s in disk.list_snapshots(vm.disk.path, settings)), "snapshot criado"
    )
    disk.apply_snapshot(vm.disk.path, "s1", settings)
    disk.delete_snapshot(vm.disk.path, "s1", settings)
    check(not disk.list_snapshots(vm.disk.path, settings), "snapshot restaurado e removido")


def cleanup() -> None:
    rt = VMRuntime.for_vm(NAME, runtime_root=paths.runtime_dir(), data_root=paths.data_dir())
    try:
        runtime.stop(rt, timeout=5, force=True)
    except EdenVMError:
        pass
    VMStore(paths.config_dir()).delete(NAME)
    shutil.rmtree(paths.data_dir() / "vms" / NAME, ignore_errors=True)
    shutil.rmtree(rt.run_dir, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--iso", type=Path, default=None, help="ISO opcional para o boot")
    args = parser.parse_args()

    setup_logging(paths.state_dir())
    try:
        run(args.iso)
    except (CheckFailed, EdenVMError) as exc:
        print(f"[FALHOU] {exc}", file=sys.stderr)
        return 1
    finally:
        cleanup()
    print("Teste de fumaça concluído sem falhas.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
