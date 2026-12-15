import json
import shutil
import socket
import tempfile
import threading
import time
from pathlib import Path

import pytest

from edenvm_manager.backend.qmp import QMPClient
from edenvm_manager.core.errors import QMPError

GREETING = b'{"QMP": {"version": {}, "capabilities": []}}\n'


@pytest.fixture
def sock_path():
    directory = Path(tempfile.mkdtemp(prefix="evq", dir="/tmp"))
    yield directory / "q.sock"
    shutil.rmtree(directory, ignore_errors=True)


def serve(path, handler):
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(path))
    srv.listen(1)

    def run():
        conn, _ = srv.accept()
        stream = conn.makefile("rwb")
        try:
            handler(stream)
        finally:
            stream.close()
            conn.close()
            srv.close()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread


def reply(stream, payload):
    stream.write(json.dumps(payload).encode() + b"\n")
    stream.flush()


def test_status_skips_events(sock_path):
    def handler(stream):
        stream.write(GREETING)
        stream.flush()
        assert json.loads(stream.readline())["execute"] == "qmp_capabilities"
        reply(stream, {"return": {}})
        assert json.loads(stream.readline())["execute"] == "query-status"
        reply(stream, {"event": "RESUME"})
        reply(stream, {"return": {"status": "running", "running": True}})

    serve(sock_path, handler)
    with QMPClient(sock_path) as qmp:
        assert qmp.query_status() == "running"


def test_error_reply_raises(sock_path):
    def handler(stream):
        stream.write(GREETING)
        stream.flush()
        stream.readline()
        reply(stream, {"return": {}})
        stream.readline()
        reply(stream, {"error": {"class": "GenericError", "desc": "comando recusado"}})

    serve(sock_path, handler)
    with QMPClient(sock_path) as qmp, pytest.raises(QMPError, match="comando recusado"):
        qmp.pause()


def test_arguments_are_sent(sock_path):
    received = {}

    def handler(stream):
        stream.write(GREETING)
        stream.flush()
        stream.readline()
        reply(stream, {"return": {}})
        received.update(json.loads(stream.readline()))
        reply(stream, {"return": {}})

    serve(sock_path, handler)
    with QMPClient(sock_path) as qmp:
        qmp.execute("x", {"a": 1})
    assert received == {"execute": "x", "arguments": {"a": 1}}


def test_timeout(sock_path):
    def handler(stream):
        stream.write(GREETING)
        stream.flush()
        stream.readline()
        reply(stream, {"return": {}})
        time.sleep(1.0)

    serve(sock_path, handler)
    with QMPClient(sock_path, timeout=0.3) as qmp, pytest.raises(QMPError):
        qmp.query_status()


def test_connection_closed(sock_path):
    def handler(stream):
        stream.write(GREETING)
        stream.flush()
        stream.readline()
        reply(stream, {"return": {}})

    serve(sock_path, handler)
    with QMPClient(sock_path) as qmp, pytest.raises(QMPError):
        qmp.query_status()


def test_bad_greeting(sock_path):
    def handler(stream):
        stream.write(b'{"outra": "coisa"}\n')
        stream.flush()

    serve(sock_path, handler)
    with pytest.raises(QMPError):
        QMPClient(sock_path).connect()


def test_connect_failure(sock_path):
    with pytest.raises(QMPError):
        QMPClient(sock_path).connect()


def test_execute_without_connection(sock_path):
    with pytest.raises(QMPError):
        QMPClient(sock_path).execute("query-status")
