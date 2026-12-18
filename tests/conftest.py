"""Fixtures compartilhadas. O QEMU falso imita -pidfile e o QMP."""

from __future__ import annotations

import os
import shutil
import signal
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pytest

from edenvirt.backend.layout import VMRuntime
from edenvirt.backend.qemu import BackendSettings, OVMFFiles
from edenvirt.backend.runtime import stop
from edenvirt.core.models import VMConfig

FAKE_QEMU = """#!/usr/bin/env python3
import json, os, socket, sys

def arg(name):
    return sys.argv[sys.argv.index(name) + 1]

pidfile = arg("-pidfile")
sock_path = arg("-qmp")[len("unix:"):].split(",server=")[0]
ignore_powerdown = bool(os.environ.get("FAKE_QEMU_IGNORE_POWERDOWN"))

srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
srv.bind(sock_path)
srv.listen(4)
with open(pidfile, "w") as handle:
    handle.write(str(os.getpid()))

state = "running"
done = False
while not done:
    conn, _ = srv.accept()
    stream = conn.makefile("rwb")
    stream.write(b'{"QMP": {"version": {}, "capabilities": []}}\\n')
    stream.flush()
    for line in stream:
        cmd = json.loads(line)["execute"]
        ret = {}
        if cmd == "query-status":
            ret = {"status": state, "running": state == "running"}
        elif cmd == "stop":
            state = "paused"
        elif cmd == "cont":
            state = "running"
        stream.write(json.dumps({"return": ret}).encode() + b"\\n")
        stream.flush()
        if cmd == "quit" or (cmd == "system_powerdown" and not ignore_powerdown):
            done = True
            break
    conn.close()

for path in (pidfile, sock_path):
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass
"""


@dataclass
class Env:
    vm: VMConfig
    rt: VMRuntime
    settings: BackendSettings
    data_root: Path
    run_root: Path


@pytest.fixture
def env(tmp_path: Path):
    fake = tmp_path / "fake-qemu"
    fake.write_text(FAKE_QEMU, encoding="utf-8")
    fake.chmod(0o755)

    ovmf_dir = tmp_path / "ovmf"
    ovmf_dir.mkdir()
    code = ovmf_dir / "CODE.fd"
    template = ovmf_dir / "VARS.fd"
    code.write_bytes(b"code")
    template.write_bytes(b"vars")

    data_root = tmp_path / "data"
    run_root = Path(tempfile.mkdtemp(prefix="evm", dir="/tmp"))
    vm = VMConfig.create("vm1", "linux", 1024, 2, 10, data_root=data_root)
    vm.disk.path.parent.mkdir(parents=True)
    vm.disk.path.write_bytes(b"")  # disco já existe: o qemu-img não é necessário

    settings = BackendSettings(
        qemu_binary=str(fake),
        accel="tcg",
        ovmf=OVMFFiles(code=code, vars_template=template),
    )
    rt = VMRuntime.for_vm("vm1", runtime_root=run_root, data_root=data_root)
    yield Env(vm=vm, rt=rt, settings=settings, data_root=data_root, run_root=run_root)

    try:
        stop(rt, timeout=2, force=True)
    except Exception:  # noqa: BLE001, S110
        pass
    shutil.rmtree(run_root, ignore_errors=True)


@dataclass
class ServiceEnv:
    service: object
    config_root: Path
    data_root: Path
    run_root: Path
    settings: BackendSettings


@pytest.fixture
def svc(tmp_path: Path):
    """VMService com o QEMU falso, sem socket."""
    from edenvirt.daemon.service import VMService

    fake = tmp_path / "fake-qemu"
    fake.write_text(FAKE_QEMU, encoding="utf-8")
    fake.chmod(0o755)
    ovmf_dir = tmp_path / "ovmf"
    ovmf_dir.mkdir()
    (ovmf_dir / "CODE.fd").write_bytes(b"code")
    (ovmf_dir / "VARS.fd").write_bytes(b"vars")

    config_root = tmp_path / "config"
    data_root = tmp_path / "data"
    run_root = Path(tempfile.mkdtemp(prefix="evm", dir="/tmp"))
    settings = BackendSettings(
        qemu_binary=str(fake),
        accel="tcg",
        ovmf=OVMFFiles(code=ovmf_dir / "CODE.fd", vars_template=ovmf_dir / "VARS.fd"),
    )
    service = VMService(
        config_root=config_root,
        data_root=data_root,
        runtime_root=run_root / "r",
        settings=settings,
    )
    env = ServiceEnv(service, config_root, data_root, run_root, settings)
    yield env

    for name in ("vm1", "vm2"):
        try:
            rt = VMRuntime.for_vm(name, runtime_root=run_root / "r", data_root=data_root)
            stop(rt, timeout=2, force=True)
        except Exception:  # noqa: BLE001, S110
            pass
    kill_switches(run_root)
    shutil.rmtree(run_root, ignore_errors=True)


def kill_switches(run_root: Path) -> None:
    """Encerra os switches de rede interna que um teste deixou vivos."""
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            cmdline = (entry / "cmdline").read_bytes().decode(errors="replace")
        except OSError:
            continue
        if "edenvirt.backend.switch" in cmdline and str(run_root) in cmdline:
            try:
                os.kill(int(entry.name), signal.SIGTERM)
            except OSError:
                pass


def create_vm_with_disk(env: ServiceEnv, name: str = "vm1", **extra) -> dict:
    """Cria a VM pelo serviço e coloca um disco vazio, para não depender do qemu-img."""
    params = {"name": name, "os_type": "linux", "memory_mb": 1024, "cpus": 2, "disk_gb": 10}
    params.update(extra)
    info = env.service.handle("vm.create", params)
    disk_path = Path(info["disk"]["path"])
    disk_path.parent.mkdir(parents=True, exist_ok=True)
    disk_path.write_bytes(b"")
    return info
