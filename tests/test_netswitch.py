"""Switch de rede interna: aprendizado de MAC, broadcast, limites e encerramento."""

import os
import socket
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from edenvirt.backend import netswitch
from edenvirt.backend.switch import MAX_FRAME

A = bytes.fromhex("525400000001")
B = bytes.fromhex("525400000002")
BCAST = bytes.fromhex("ffffffffffff")


def frame(dst: bytes, src: bytes, payload: bytes = b"x" * 50) -> bytes:
    body = dst + src + b"\x08\x00" + payload
    return struct.pack(">I", len(body)) + body


def recv_frame(sock: socket.socket) -> bytes:
    header = b""
    while len(header) < 4:
        header += sock.recv(4 - len(header))
    (size,) = struct.unpack(">I", header)
    body = b""
    while len(body) < size:
        body += sock.recv(size - len(body))
    return body


@pytest.fixture
def switch():
    base = Path(tempfile.mkdtemp(prefix="evsw", dir="/tmp"))
    path = base / "n" / "s.sock"
    proc = subprocess.Popen(
        [sys.executable, "-m", "edenvirt.backend.switch", "--socket", str(path)]
    )
    for _ in range(100):
        if path.exists():
            break
        time.sleep(0.05)
    yield proc, path
    proc.terminate()
    proc.wait(timeout=5)


def connect(path: Path) -> socket.socket:
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.connect(str(path))
    sock.settimeout(1.0)
    return sock


def test_socket_is_private(switch):
    _, path = switch
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700


def test_broadcast_then_unicast_without_leak(switch):
    _, path = switch
    a, b, c = connect(path), connect(path), connect(path)
    time.sleep(0.3)
    a.send(frame(BCAST, A))
    assert recv_frame(b)[6:12] == A and recv_frame(c)[6:12] == A
    b.send(frame(A, B))
    assert recv_frame(a)[0:6] == A
    c.settimeout(0.3)
    with pytest.raises(socket.timeout):
        c.recv(10)  # c não pode ver o quadro unicast de b para a


def test_oversized_frame_drops_only_that_client(switch):
    proc, path = switch
    bad, good = connect(path), connect(path)
    time.sleep(0.3)
    bad.send(struct.pack(">I", MAX_FRAME + 1) + b"x")
    time.sleep(0.3)
    assert bad.recv(10) == b""
    good.send(frame(BCAST, A))  # o switch segue vivo
    assert proc.poll() is None


def test_exits_after_last_client_and_removes_socket(switch):
    proc, path = switch
    a = connect(path)
    time.sleep(0.2)
    a.close()
    assert proc.wait(timeout=8) == 0
    assert not path.exists()


def test_second_switch_on_same_socket_exits_quietly(switch):
    _, path = switch
    other = subprocess.run(
        [sys.executable, "-m", "edenvirt.backend.switch", "--socket", str(path)],
        timeout=10,
        check=False,
    )
    assert other.returncode == 0
    assert netswitch.is_active(path)  # o primeiro continua atendendo


def test_relative_socket_path_is_refused():
    result = subprocess.run(
        [sys.executable, "-m", "edenvirt.backend.switch", "--socket", "rel.sock"],
        capture_output=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 2


def test_stale_socket_file_is_replaced():
    base = Path(tempfile.mkdtemp(prefix="evsw", dir="/tmp"))
    path = base / "n" / "s.sock"
    path.parent.mkdir()
    dead = socket.socket(socket.AF_UNIX)
    dead.bind(str(path))
    dead.close()  # sobra de um switch que morreu: arquivo existe, ninguém escuta
    proc = subprocess.Popen(
        [sys.executable, "-m", "edenvirt.backend.switch", "--socket", str(path)]
    )
    try:
        for _ in range(100):
            if netswitch.is_active(path):
                break
            time.sleep(0.05)
        assert netswitch.is_active(path)
    finally:
        proc.terminate()
        proc.wait(timeout=5)
    assert os.path.exists(base)
