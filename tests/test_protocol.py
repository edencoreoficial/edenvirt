import json

import pytest

from edenvm_manager.daemon import protocol
from edenvm_manager.daemon.protocol import ProtocolError


def test_decode_valid_request():
    line = b'{"id": 7, "method": "vm.list", "params": {"a": 1}}\n'
    req = protocol.decode_request(line)
    assert (req.id, req.method, req.params) == (7, "vm.list", {"a": 1})


def test_params_default_to_empty():
    assert protocol.decode_request(b'{"method": "hello"}').params == {}


@pytest.mark.parametrize(
    "line",
    [
        b"nao e json",
        b"\xff\xfe",
        b"[1, 2]",
        b'"texto"',
        b'{"id": 1}',
        b'{"id": 1, "method": ""}',
        b'{"id": 1, "method": 5}',
        b'{"id": true, "method": "hello"}',
        b'{"id": [1], "method": "hello"}',
        b'{"id": 1, "method": "hello", "params": [1]}',
    ],
)
def test_decode_rejects_malformed(line):
    with pytest.raises(ProtocolError):
        protocol.decode_request(line)


def test_decode_rejects_oversized_line():
    line = b'{"method": "' + b"a" * protocol.MAX_LINE_BYTES + b'"}'
    with pytest.raises(ProtocolError):
        protocol.decode_request(line)


def test_encode_is_one_line_and_utf8():
    data = protocol.ok_response(1, {"texto": "memória"})
    assert data.endswith(b"\n") and data.count(b"\n") == 1
    assert json.loads(data) == {"id": 1, "ok": True, "result": {"texto": "memória"}}


def test_error_response_shape():
    data = json.loads(protocol.error_response(3, protocol.ERR_INVALID, "nome inválido"))
    assert data == {
        "id": 3,
        "ok": False,
        "error": {"code": "invalid", "message": "nome inválido"},
    }


def test_encode_refuses_oversized_message():
    with pytest.raises(ProtocolError):
        protocol.encode({"x": "a" * protocol.MAX_LINE_BYTES})
