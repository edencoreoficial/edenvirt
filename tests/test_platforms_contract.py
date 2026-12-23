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
from edenvirt.platforms import (
    CAP_BRIDGE,
    CAP_GUI_SERIAL,
    CAP_HOSTONLY,
    CAP_INTERNAL_NET,
    CAP_SANDBOX,
    CAP_SPICE,
    CAP_TAP,
    InstanceLockedError,
)

ALL_CAPS = {
    CAP_BRIDGE,
    CAP_SANDBOX,
    CAP_TAP,
    CAP_HOSTONLY,
    CAP_SPICE,
    CAP_INTERNAL_NET,
    CAP_GUI_SERIAL,
}


@pytest.fixture
def plat():
    return platforms.current()


def test_name_and_capabilities(plat):
    assert plat.name
    assert plat.capabilities <= ALL_CAPS
    for cap in ALL_CAPS:
        assert plat.supports(cap) is (cap in plat.capabilities)


def test_sandbox_option_follows_capability(plat):
    assert (plat.sandbox_option() is not None) is plat.supports(CAP_SANDBOX)


def test_privileged_name_is_what_the_refusal_message_shows(plat):
    expected = {"linux": "root", "windows": "administrador"}[plat.name]
    assert plat.privileged_name() == expected


def test_daemon_refusal_names_the_platform_privilege(plat, monkeypatch, capsys):
    from edenvirt import platforms
    from edenvirt.daemon import __main__ as daemon_main

    with platforms.use(plat):
        monkeypatch.setattr(plat, "is_privileged", lambda: True)
        assert daemon_main.main([]) == 1
    assert f"não rode como {plat.privileged_name()}" in capsys.readouterr().err


def test_graphical_session_follows_the_platform(plat, monkeypatch):
    for var in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM"):
        monkeypatch.delenv(var, raising=False)
    assert plat.has_graphical_session() is (plat.name == "windows")
    if plat.name == "linux":
        monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
        assert plat.has_graphical_session() is True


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


def test_channel_paths_are_distinct_and_validated(plat, tmp_path):
    paths = {plat.channel_path(tmp_path, kind, "vm1") for kind in ("qmp", "spice", "serial")}
    assert len(paths) == 3
    limit = plat.max_channel_path()
    assert limit is None or limit > 0


def test_channel_roundtrip(plat, tmp_path):
    """connect_channel fala linha a linha com um servidor no endereço do canal."""
    import socket
    import threading

    path = plat.channel_path(tmp_path, "qmp", "vm1")
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    server.listen(1)

    def serve() -> None:
        conn, _ = server.accept()
        conn.sendall(b'{"QMP": {}}\n')
        conn.recv(64)
        conn.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    assert plat.channel_exists(path)
    channel = plat.connect_channel(path, 2.0)
    try:
        assert channel.readline(1024) == b'{"QMP": {}}\n'
        channel.write(b"x\n")
        channel.flush()
    finally:
        channel.close()
        server.close()
    thread.join(2)
    plat.remove_channel(path)
    plat.remove_channel(path)  # apagar de novo não falha
    assert not plat.channel_exists(path)


def test_connect_channel_missing_raises_oserror(plat, tmp_path):
    with pytest.raises(OSError):
        plat.connect_channel(plat.channel_path(tmp_path, "qmp", "nada"), 0.5)


def test_qemu_args_shapes(plat, tmp_path):
    assert plat.qmp_args(tmp_path / "q") and plat.serial_args(tmp_path / "s")
    assert plat.display_mode()
    assert plat.cpu_model("tcg")
    assert plat.rng_args()
    assert (plat.display_args(tmp_path / "sp") != []) is plat.supports(CAP_SPICE)
