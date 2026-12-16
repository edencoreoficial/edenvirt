"""Protocolo entre o daemon edenvirtd e seus clientes (CLI e GUI).

Segurança por Design
- Privilégios: nenhum (funções puras de codificação).
- Arquivos sensíveis: nenhum.
- Mitigação: uma mensagem JSON por linha, em UTF-8, com limite de tamanho. Toda
  entrada é validada aqui (forma da mensagem) e nos handlers (conteúdo), nunca
  confiada. Erros internos não vazam detalhes para o cliente.

Formato
  pedido:   {"id": 1, "method": "vm.start", "params": {"name": "vm1"}}
  sucesso:  {"id": 1, "ok": true, "result": {...}}
  falha:    {"id": 1, "ok": false, "error": {"code": "backend", "message": "..."}}
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from ..core.errors import EdenVirtError

PROTOCOL_VERSION = 1
MAX_LINE_BYTES = 64 * 1024

# Códigos de erro enviados ao cliente.
ERR_BAD_REQUEST = "bad_request"
ERR_UNKNOWN_METHOD = "unknown_method"
ERR_INVALID = "invalid"
ERR_STORE = "store"
ERR_BACKEND = "backend"
ERR_BUSY = "busy"
ERR_INTERNAL = "internal"


class ProtocolError(EdenVirtError):
    """Mensagem fora do formato do protocolo."""


@dataclass(frozen=True)
class Request:
    id: int | str | None
    method: str
    params: dict[str, Any]


def encode(message: dict[str, Any]) -> bytes:
    data = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(data) + 1 > MAX_LINE_BYTES:
        raise ProtocolError("mensagem grande demais para o protocolo")
    return data + b"\n"


def decode_request(line: bytes) -> Request:
    if len(line) > MAX_LINE_BYTES:
        raise ProtocolError("pedido grande demais")
    try:
        data = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProtocolError("pedido não é um JSON válido") from exc
    if not isinstance(data, dict):
        raise ProtocolError("o pedido deve ser um objeto JSON")
    request_id = data.get("id")
    if request_id is not None and (
        isinstance(request_id, bool) or not isinstance(request_id, int | str)
    ):
        raise ProtocolError("id deve ser número, texto ou nulo")
    method = data.get("method")
    if not isinstance(method, str) or not method:
        raise ProtocolError("method é obrigatório")
    params = data.get("params", {})
    if not isinstance(params, dict):
        raise ProtocolError("params deve ser um objeto")
    return Request(id=request_id, method=method, params=params)


def ok_response(request_id: int | str | None, result: Any) -> bytes:
    return encode({"id": request_id, "ok": True, "result": result})


def error_response(request_id: int | str | None, code: str, message: str) -> bytes:
    return encode({"id": request_id, "ok": False, "error": {"code": code, "message": message}})
