"""Transporte entre cliente e daemon: socket Unix (Linux) ou TCP local com token (Windows).

Segurança por Design
- Privilégios: nenhum.
- Arquivos sensíveis: no Windows, o arquivo de endpoint (porta e token) em
  %LOCALAPPDATA%\\edenvirt\\run. O token é a única prova de identidade do cliente.
- Mitigação: o servidor escuta só em 127.0.0.1 e em porta escolhida pelo sistema. O arquivo
  recebe uma ACL só do usuário atual ANTES de o token ser escrito, então outro usuário do
  mesmo computador, que consegue abrir a porta, não consegue o token. O token tem 256 bits,
  vem de `secrets` e é comparado em tempo constante. Primeira linha da conexão é a
  autenticação; qualquer outra coisa encerra a conexão. No Linux nada disso é usado: a
  defesa é o socket 600 e o SO_PEERCRED.
"""

from __future__ import annotations

import hmac
import json
import secrets
import socket
import time
from pathlib import Path

from ..platforms import current

HOST = "127.0.0.1"
TOKEN_BYTES = 32
_MAX_ENDPOINT_BYTES = 4096
_AUTH_TIMEOUT = 5.0
_MAX_AUTH_BYTES = 256  # {"auth": "<64 hex>"} tem menos de 80


def is_tcp() -> bool:
    return current().daemon_transport() == "tcp"


def new_token() -> str:
    return secrets.token_hex(TOKEN_BYTES)


def write_endpoint(path: Path, port: int, token: str) -> None:
    """Grava porta e token em um arquivo que só o usuário atual consegue ler."""
    plat = current()
    path.write_bytes(b"")
    plat.restrict_file(path)  # primeiro a ACL, depois o segredo
    path.write_text(json.dumps({"port": port, "token": token}), encoding="utf-8")


def read_endpoint(path: Path) -> tuple[int, str]:
    """Lê (porta, token). FileNotFoundError se o daemon nunca subiu."""
    with open(path, "rb") as handle:
        raw = handle.read(_MAX_ENDPOINT_BYTES + 1)
    if len(raw) > _MAX_ENDPOINT_BYTES:
        raise ConnectionRefusedError(f"{path} inválido (grande demais)")
    try:
        data = json.loads(raw.decode("utf-8"))
        port, token = data["port"], data["token"]
    except (UnicodeDecodeError, ValueError, KeyError, TypeError) as exc:
        raise ConnectionRefusedError(f"{path} inválido") from exc
    if not (isinstance(port, int) and 0 < port < 65536 and isinstance(token, str) and token):
        raise ConnectionRefusedError(f"{path} inválido")
    return port, token


def connect(path: Path, timeout: float) -> socket.socket:
    """Abre a conexão com o daemon já autenticada. O chamador fecha o socket."""
    if not is_tcp():
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.settimeout(timeout)
            sock.connect(str(path))
        except BaseException:
            sock.close()
            raise
        return sock
    port, token = read_endpoint(path)
    sock = socket.create_connection((HOST, port), timeout=timeout)
    try:
        sock.sendall((json.dumps({"auth": token}) + "\n").encode("utf-8"))
    except BaseException:
        sock.close()
        raise
    return sock


def check_auth(sock: socket.socket, token: str) -> bool:
    """Lê a primeira linha e confere o token. Falso em qualquer dúvida.

    O prazo vale para a autenticação inteira, não para cada leitura. Lê um byte por vez
    para não consumir nada do pedido que vem depois. Deixa o timeout do socket alterado.
    """
    deadline = time.monotonic() + _AUTH_TIMEOUT
    line = bytearray()
    try:
        while not line.endswith(b"\n"):
            remaining = deadline - time.monotonic()
            if remaining <= 0 or len(line) >= _MAX_AUTH_BYTES:
                return False
            sock.settimeout(remaining)
            chunk = sock.recv(1)
            if not chunk:
                return False
            line += chunk
        sent = json.loads(line.decode("utf-8"))["auth"]
    except (OSError, UnicodeDecodeError, ValueError, KeyError, TypeError, RecursionError):
        return False
    if not isinstance(sent, str):
        return False
    return hmac.compare_digest(sent.encode("utf-8"), token.encode("utf-8"))
