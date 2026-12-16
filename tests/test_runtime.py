import os
import stat
from dataclasses import replace

import pytest

from edenvm_manager.backend import runtime
from edenvm_manager.core.errors import BackendError
from edenvm_manager.core.models import VMConfig


def test_full_lifecycle(env):
    assert runtime.status(env.rt) == "stopped"
    assert runtime.start(env.vm, env.rt, env.settings) is True
    assert runtime.is_running(env.rt)
    assert runtime.status(env.rt) == "running"

    assert runtime.start(env.vm, env.rt, env.settings) is False  # idempotente

    runtime.pause(env.rt)
    assert runtime.status(env.rt) == "paused"
    runtime.resume(env.rt)
    assert runtime.status(env.rt) == "running"

    assert runtime.stop(env.rt, timeout=5) is True
    assert runtime.status(env.rt) == "stopped"
    assert runtime.stop(env.rt) is False  # idempotente


def test_runtime_files_are_private(env):
    runtime.start(env.vm, env.rt, env.settings)
    assert stat.S_IMODE(env.rt.run_dir.stat().st_mode) == 0o700
    assert stat.S_IMODE(env.rt.vars_path.stat().st_mode) == 0o600
    assert env.rt.vars_path.read_bytes() == b"vars"


def test_stop_requires_force_when_guest_ignores_powerdown(env, monkeypatch):
    monkeypatch.setenv("FAKE_QEMU_IGNORE_POWERDOWN", "1")
    runtime.start(env.vm, env.rt, env.settings)
    with pytest.raises(BackendError, match="não desligou"):
        runtime.stop(env.rt, timeout=1)
    assert runtime.is_running(env.rt)
    assert runtime.stop(env.rt, timeout=1, force=True) is True
    assert not runtime.is_running(env.rt)


def test_pause_requires_running(env):
    with pytest.raises(BackendError):
        runtime.pause(env.rt)


def test_stale_pidfile_with_reused_pid_is_not_running(env):
    env.rt.run_dir.mkdir(parents=True, mode=0o700)
    env.rt.pidfile.write_text(str(os.getpid()))  # PID vivo, mas de outro processo
    assert runtime.is_running(env.rt) is False
    assert runtime.stop(env.rt) is False
    assert not env.rt.pidfile.exists()


def test_start_cleans_stale_files(env):
    env.rt.run_dir.mkdir(parents=True, mode=0o700)
    env.rt.pidfile.write_text("999999")
    env.rt.qmp_sock.write_text("")
    assert runtime.start(env.vm, env.rt, env.settings) is True


def test_start_without_kvm_access(env, monkeypatch):
    monkeypatch.setattr(runtime.os, "access", lambda *a, **k: False)
    with pytest.raises(BackendError, match="/dev/kvm"):
        runtime.start(env.vm, env.rt, replace(env.settings, accel="kvm"))


def test_start_with_missing_binary(env):
    with pytest.raises(BackendError, match="qemu-system-x86"):
        runtime.start(env.vm, env.rt, replace(env.settings, qemu_binary="/nao/existe/qemu"))


def test_start_with_missing_iso(env):
    vm = VMConfig.create(
        "vm1", "linux", 1024, 2, 10, data_root=env.data_root, iso="/nao/existe.iso"
    )
    with pytest.raises(BackendError, match="ISO"):
        runtime.start(vm, env.rt, env.settings)


def test_start_explains_tap_in_use(env, tmp_path):
    failing = tmp_path / "busy-qemu"
    failing.write_text(
        "#!/bin/sh\n"
        'while [ $# -gt 0 ]; do [ "$1" = "-pidfile" ] && echo 1 > "$2"; shift; done\n'
        "echo 'could not configure /dev/net/tun (tap-eden): Device or resource busy' >&2\n"
        "exit 1\n",
        encoding="utf-8",
    )
    failing.chmod(0o755)
    with pytest.raises(BackendError, match="já está em uso por outra VM.*edenvm-net add-tap"):
        runtime.start(env.vm, env.rt, replace(env.settings, qemu_binary=str(failing)))


def test_start_reports_qemu_failure(env, tmp_path):
    failing = tmp_path / "failing-qemu"
    failing.write_text(
        "#!/bin/sh\n"
        'while [ $# -gt 0 ]; do [ "$1" = "-pidfile" ] && echo 1 > "$2"; shift; done\n'
        "echo 'erro de teste' >&2\n"
        "exit 3\n",
        encoding="utf-8",
    )
    failing.chmod(0o755)
    with pytest.raises(BackendError, match="erro de teste"):
        runtime.start(env.vm, env.rt, replace(env.settings, qemu_binary=str(failing)))
    assert not env.rt.pidfile.exists()  # não deixa pidfile velho para trás
