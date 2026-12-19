"""Transporte TCP com token (o do Windows), exercitado em Linux com uma plataforma de teste.

A plataforma de teste é o Linux com daemon_transport() = "tcp"; assim o caminho de código do
Windows (endpoint, token, autenticação) roda de verdade, só que sem ACL do Windows.
"""

from __future__ import annotations

import json
import socket
import threading
from pathlib import Path

import pytest
from conftest import create_vm_with_disk

from edenvirt import platforms
from edenvirt.core import paths
from edenvirt.daemon import transport
from edenvirt.daemon.client import Client, DaemonUnavailableError
from edenvirt.daemon.server import DaemonServer, prepare_socket_path
from edenvirt.platforms.linux import LinuxPlatform


class TcpPlatform(LinuxPlatform):
    def daemon_transport(self) -> str:
        return "tcp"

    def peer_is_self(self, conn: socket.socket) -> bool:
        try:
            return conn.getpeername()[0] == "127.0.0.1"
        except (OSError, IndexError):
            return False


@pytest.fixture
def tcp():
    with platforms.use(TcpPlatform()):
        yield


@pytest.fixture
def tcp_daemon(svc, tcp):
    endpoint = svc.run_root / "d.endpoint"
    srv = DaemonServer(endpoint, svc.service)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv, endpoint
    srv.shutdown()
    srv.server_close()
    thread.join(5)


def test_hello_over_tcp(tcp_daemon):
    _, endpoint = tcp_daemon
    result = Client(endpoint, timeout=10).call("hello")
    assert result["protocol"] == 1


def test_endpoint_file_has_port_and_token_only_for_owner(tcp_daemon):
    srv, endpoint = tcp_daemon
    data = json.loads(endpoint.read_text())
    assert data["port"] == srv.server_address[1]
    assert len(data["token"]) == 64
    assert endpoint.stat().st_mode & 0o077 == 0


def test_listens_on_loopback_only(tcp_daemon):
    srv, _ = tcp_daemon
    assert srv.server_address[0] == "127.0.0.1"


def _raw_tcp(endpoint: Path, first_line: bytes) -> bytes:
    port, _ = transport.read_endpoint(endpoint)
    with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
        s.sendall(first_line + b'{"id":1,"method":"hello","params":{}}\n')
        s.settimeout(3)
        try:
            return s.makefile("rb").readline()
        except (TimeoutError, ConnectionError):
            return b""


@pytest.mark.parametrize(
    "first",
    [
        b'{"auth":"errado"}\n',
        b'{"auth":123}\n',
        b'{"id":1,"method":"hello","params":{}}\n',
        b"lixo\n",
        b"\n",
    ],
)
def test_bad_or_missing_token_is_refused(tcp_daemon, first):
    _, endpoint = tcp_daemon
    assert _raw_tcp(endpoint, first) == b""


def test_correct_token_is_accepted_raw(tcp_daemon):
    _, endpoint = tcp_daemon
    _, token = transport.read_endpoint(endpoint)
    reply = _raw_tcp(endpoint, json.dumps({"auth": token}).encode() + b"\n")
    assert json.loads(reply)["ok"] is True


def test_token_changes_on_each_start(svc, tcp):
    tokens = []
    for _ in range(2):
        endpoint = svc.run_root / "t.endpoint"
        srv = DaemonServer(endpoint, svc.service)
        tokens.append(json.loads(endpoint.read_text())["token"])
        srv.server_close()
    assert tokens[0] != tokens[1]


def test_client_without_endpoint_file(tmp_path, tcp):
    with pytest.raises(DaemonUnavailableError, match="não está em execução"):
        Client(tmp_path / "nada.endpoint").call("hello")


@pytest.mark.parametrize(
    "content",
    [b"", b"lixo", b'{"port": 0, "token": "x"}', b'{"port": 5, "token": ""}', b'{"port": "a"}'],
)
def test_client_with_corrupt_endpoint(tmp_path, tcp, content):
    endpoint = tmp_path / "e.endpoint"
    endpoint.write_bytes(content)
    with pytest.raises(DaemonUnavailableError):
        Client(endpoint).call("hello")


def test_client_with_stale_endpoint_nobody_listening(tmp_path, tcp):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    endpoint = tmp_path / "e.endpoint"
    endpoint.write_text(json.dumps({"port": port, "token": "a" * 64}))
    with pytest.raises(DaemonUnavailableError):
        Client(endpoint, timeout=2).call("hello")


def test_oversized_endpoint_is_refused(tmp_path, tcp):
    endpoint = tmp_path / "e.endpoint"
    endpoint.write_bytes(b"x" * 10000)
    with pytest.raises(DaemonUnavailableError):
        Client(endpoint).call("hello")


def test_prepare_removes_stale_endpoint_but_not_other_types(tmp_path, tcp):
    sub = tmp_path / "r"
    endpoint = sub / "e.endpoint"
    sub.mkdir()
    endpoint.write_text("velho")
    prepare_socket_path(endpoint)
    assert not endpoint.exists()
    endpoint.mkdir()
    with pytest.raises(Exception, match="não é um arquivo"):
        prepare_socket_path(endpoint)


def test_daemon_endpoint_path_has_no_socket_length_limit(tcp, monkeypatch, tmp_path):
    monkeypatch.setattr(TcpPlatform, "runtime_dir", lambda self: tmp_path / ("x" * 200))
    assert paths.daemon_socket().name == "edenvirtd.endpoint"


def test_vm_operations_over_tcp(tcp_daemon, svc):
    _, endpoint = tcp_daemon
    client = Client(endpoint, timeout=20)
    create_vm_with_disk(svc, "t1")
    names = [v["name"] for v in client.call("vm.list")]
    assert "t1" in names
