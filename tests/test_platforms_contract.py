"""Contrato da camada de plataforma.

Qualquer implementação (Linux hoje; Windows e macOS depois) precisa passar aqui. O ponto
central de segurança: na dúvida, recusar.
"""

from __future__ import annotations

import socket
import subprocess
import sys
import time

import pytest

from edenvirt import platforms
from edenvirt.core.errors import EdenVirtError
from edenvirt.platforms import CAP_HOSTONLY, CAP_SANDBOX, CAP_TAP, InstanceLockedError


@pytest.fixture
def plat():
    return platforms.current()


def test_name_and_capabilities(plat):
    assert plat.name
    assert plat.capabilities <= {CAP_SANDBOX, CAP_TAP, CAP_HOSTONLY}
    for cap in (CAP_SANDBOX, CAP_TAP, CAP_HOSTONLY):
        assert plat.supports(cap) is (cap in plat.capabilities)


def test_sandbox_option_follows_capability(plat):
    assert (plat.sandbox_option() is not None) is plat.supports(CAP_SANDBOX)


def test_peer_is_self_true_for_same_user(plat):
    a, b = socket.socketpair()
    try:
        assert plat.peer_is_self(a) is True
    finally:
        a.close()
        b.close()


def test_peer_is_self_denies_when_peer_unknown(plat):
    """Fail-closed: um socket sem credenciais legíveis nunca é aceito."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        assert plat.peer_is_self(sock) is False
    finally:
        sock.close()
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.close()
    assert plat.peer_is_self(sock) is False


def test_owned_by_self(plat, tmp_path):
    assert plat.owned_by_self(tmp_path) is True
    with pytest.raises(FileNotFoundError):
        plat.owned_by_self(tmp_path / "nada")


def test_instance_lock_is_exclusive_and_releasable(plat, tmp_path):
    lock = tmp_path / "x.lock"
    handle = plat.acquire_instance_lock(lock)
    try:
        with pytest.raises(InstanceLockedError):
            plat.acquire_instance_lock(lock)
    finally:
        handle.close()
    plat.acquire_instance_lock(lock).close()


def test_restrict_removes_access_from_others(plat, tmp_path):
    d = tmp_path / "d"
    d.mkdir(mode=0o777)
    f = tmp_path / "f"
    f.write_text("x")
    f.chmod(0o666)
    plat.restrict_dir(d)
    plat.restrict_file(f)
    assert d.stat().st_mode & 0o077 == 0
    assert f.stat().st_mode & 0o077 == 0


def test_process_matches(plat):
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", "marcador-xyz"])
    try:
        # logo após o fork, antes do exec, o cmdline ainda é o do processo pai
        deadline = time.monotonic() + 5
        while not plat.process_matches(proc.pid, "marcador-xyz") and time.monotonic() < deadline:
            time.sleep(0.02)
        assert plat.process_matches(proc.pid, "marcador-xyz") is True
        assert plat.process_matches(proc.pid, "outro-marcador") is False
    finally:
        proc.kill()
        proc.wait()
    assert plat.process_matches(proc.pid, "marcador-xyz") is False


def test_process_matches_unknown_pid(plat):
    assert plat.process_matches(2**22 + 12345, "x") is False


def test_spawn_detached_runs_in_own_session(plat, tmp_path):
    out = tmp_path / "out"
    with out.open("wb") as handle:
        proc = plat.spawn_detached([sys.executable, "-c", "print('oi')"], output=handle)
        assert proc.wait(10) == 0
    assert out.read_text().strip() == "oi"


def test_host_resources_and_defaults(plat):
    memory, cpus = plat.host_resources()
    assert memory >= 0 and cpus >= 0
    assert plat.qemu_binary()
    assert plat.default_accel() in ("kvm", "tcg", "whpx", "hvf")
    assert plat.ovmf_candidates()


def test_runtime_dir_refuses_without_safe_base(plat, monkeypatch):
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", "relativo")
    with pytest.raises(EdenVirtError):
        plat.runtime_dir()


def test_use_swaps_and_restores(plat):
    class Other:
        name = "outra"

    with platforms.use(Other()) as inside:  # type: ignore[arg-type]
        assert platforms.current() is inside
    assert platforms.current() is plat
