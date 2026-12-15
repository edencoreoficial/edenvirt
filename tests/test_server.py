import json
import os
import socket
import stat
import threading
from pathlib import Path

import pytest
from conftest import create_vm_with_disk

from edenvm_manager.core.errors import EdenVMError
from edenvm_manager.daemon import server as server_mod
from edenvm_manager.daemon.client import Client, DaemonError, DaemonUnavailableError
from edenvm_manager.daemon.protocol import MAX_LINE_BYTES
from edenvm_manager.daemon.server import (
    AlreadyRunningError,
    DaemonServer,
    acquire_instance_lock,
    prepare_socket_path,
)


@pytest.fixture
def daemon(svc):
    sock = svc.run_root / "d.sock"
    srv = DaemonServer(sock, svc.service)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv, Client(sock, timeout=20)
    srv.shutdown()
    srv.server_close()
    thread.join(5)


def raw(path: Path, payload: bytes, *, read_lines: int = 1) -> list[dict]:
    """Envia bytes crus e lê as respostas."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(10)
        s.connect(str(path))
        s.sendall(payload)
        stream = s.makefile("rb")
        return [json.loads(stream.readline()) for _ in range(read_lines)]


def test_hello_and_list_roundtrip(daemon, svc):
    _, client = daemon
    assert client.call("hello")["daemon"] == "edenvmd"
    create_vm_with_disk(svc)
    assert [v["name"] for v in client.call("vm.list")] == ["vm1"]


def test_full_lifecycle_over_socket(daemon, svc):
    _, client = daemon
    create_vm_with_disk(svc)
    assert client.call("vm.start", {"name": "vm1"})["started"] is True
    assert client.call("vm.status", {"name": "vm1"})["state"] == "running"
    assert client.call("vm.stop", {"name": "vm1", "timeout": 10})["stopped"] is True


def test_socket_is_mode_600(daemon):
    srv, _ = daemon
    assert stat.S_IMODE(srv.socket_path.stat().st_mode) == 0o600


def test_errors_are_mapped_to_codes(daemon, svc):
    _, client = daemon
    cases = [
        ("vm.get", {"name": "../x"}, "invalid"),
        ("vm.get", {"name": "fantasma"}, "store"),
        ("vm.pause", {}, "invalid"),
        ("nao.existe", {}, "unknown_method"),
    ]
    for method, params, code in cases:
        with pytest.raises(DaemonError) as info:
            client.call(method, params)
        assert info.value.code == code, method
    create_vm_with_disk(svc)
    with pytest.raises(DaemonError) as info:
        client.call("vm.pause", {"name": "vm1"})
    assert info.value.code == "backend"


def test_internal_errors_do_not_leak_details(daemon, monkeypatch):
    srv, client = daemon

    def boom(method, params):
        raise RuntimeError("segredo interno /home/x")

    monkeypatch.setattr(srv.service, "handle", boom)
    with pytest.raises(DaemonError) as info:
        client.call("hello")
    assert info.value.code == "internal" and "segredo" not in info.value.message


def test_bad_json_keeps_connection_usable(daemon):
    srv, _ = daemon
    first, second = raw(
        srv.socket_path, b"isto nao e json\n" + b'{"id": 5, "method": "hello"}\n', read_lines=2
    )
    assert first["ok"] is False and first["error"]["code"] == "bad_request"
    assert second["ok"] is True and second["id"] == 5


def test_oversized_request_is_rejected_and_closed(daemon):
    srv, _ = daemon
    big = b"a" * (MAX_LINE_BYTES + 100)
    (reply,) = raw(srv.socket_path, big + b"\n")
    assert reply["error"]["code"] == "bad_request"


def test_peer_with_other_uid_is_refused(daemon, monkeypatch):
    srv, client = daemon
    monkeypatch.setattr(server_mod, "_peer_uid", lambda _sock: os.getuid() + 1)
    with pytest.raises(DaemonUnavailableError):
        client.call("hello")


def test_unknown_peer_credentials_fail_closed(daemon, monkeypatch):
    _, client = daemon
    monkeypatch.setattr(server_mod, "_peer_uid", lambda _sock: None)
    with pytest.raises(DaemonUnavailableError):
        client.call("hello")


def test_busy_when_no_free_slot(daemon):
    srv, client = daemon
    srv.slots = threading.BoundedSemaphore(1)
    srv.slots.acquire()
    with pytest.raises(DaemonError) as info:
        client.call("hello")
    assert info.value.code == "busy"


def test_client_refuses_socket_of_other_user(daemon, monkeypatch):
    _, client = daemon
    monkeypatch.setattr(os, "getuid", lambda: 4242)
    with pytest.raises(DaemonUnavailableError, match="não pertence"):
        client.call("hello")


def test_client_reports_missing_daemon(tmp_path):
    with pytest.raises(DaemonUnavailableError, match="não está em execução"):
        Client(tmp_path / "nada.sock").call("hello")


def test_server_close_removes_socket(svc):
    sock = svc.run_root / "x.sock"
    srv = DaemonServer(sock, svc.service)
    assert sock.exists()
    srv.server_close()
    assert not sock.exists()


# -- instância única e socket velho -----------------------------------------
def test_second_instance_is_refused(tmp_path):
    lock = tmp_path / "d.lock"
    handle = acquire_instance_lock(lock)
    try:
        with pytest.raises(AlreadyRunningError):
            acquire_instance_lock(lock)
    finally:
        handle.close()
    acquire_instance_lock(lock).close()  # solto o lock, outra instância pode subir


def test_prepare_removes_stale_socket(tmp_path):
    sock = tmp_path / "run" / "d.sock"
    sock.parent.mkdir(mode=0o755)
    stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    stale.bind(str(sock))
    stale.close()
    prepare_socket_path(sock)
    assert not sock.exists()
    assert stat.S_IMODE(sock.parent.stat().st_mode) == 0o700


def test_prepare_refuses_regular_file(tmp_path):
    sock = tmp_path / "d.sock"
    sock.write_text("nao sou socket")
    with pytest.raises(EdenVMError, match="não é um socket"):
        prepare_socket_path(sock)
    assert sock.exists()
