"""Servidor do daemon: socket Unix, uma conexão por thread.

Segurança por Design
- Privilégios: nenhum. Roda como o usuário e só aceita conexões dele.
- Arquivos sensíveis: o socket do daemon (controle de todas as VMs) e o arquivo
  de trava. Ficam em XDG_RUNTIME_DIR/edenvirt (700); o socket é criado
  com modo 600.
- Mitigação: defesa em camadas. (1) diretório 700, (2) socket 600, (3) conferência
  do UID do outro lado via SO_PEERCRED em cada conexão, recusando em caso de
  dúvida. Linha de pedido limitada a 64 KiB, tempo ocioso limitado, no máximo 32
  conexões simultâneas. Erros inesperados viram "internal" no cliente e o
  detalhe vai só para o log. Uma única instância por usuário (flock).

Parar o daemon não para as VMs: cada QEMU vive em sessão própria e o estado é
recuperado do pidfile quando o daemon volta.
"""

from __future__ import annotations

import fcntl
import logging
import os
import socket
import socketserver
import stat
import struct
import threading
from pathlib import Path
from typing import IO, Any

from ..core.errors import BackendError, EdenVirtError, StoreError, ValidationError
from .protocol import (
    ERR_BACKEND,
    ERR_BAD_REQUEST,
    ERR_BUSY,
    ERR_INTERNAL,
    ERR_INVALID,
    ERR_STORE,
    ERR_UNKNOWN_METHOD,
    MAX_LINE_BYTES,
    ProtocolError,
    decode_request,
    error_response,
    ok_response,
)
from .service import UnknownMethodError, VMService

log = logging.getLogger("edenvirt.daemon")

MAX_CONNECTIONS = 32
IDLE_TIMEOUT = 60.0


class AlreadyRunningError(EdenVirtError):
    """Já existe um daemon deste usuário em execução."""


def _error_code(exc: Exception) -> tuple[str, str]:
    """Traduz uma exceção em (código, mensagem) para o cliente."""
    if isinstance(exc, UnknownMethodError):
        return ERR_UNKNOWN_METHOD, str(exc)
    if isinstance(exc, ValidationError):
        return ERR_INVALID, str(exc)
    if isinstance(exc, StoreError):
        return ERR_STORE, str(exc)
    if isinstance(exc, BackendError):
        return ERR_BACKEND, str(exc)
    log.exception("erro interno ao tratar pedido")
    return ERR_INTERNAL, "erro interno do daemon; veja o log"


def _peer_uid(sock: socket.socket) -> int | None:
    try:
        creds = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    except (OSError, AttributeError):
        return None
    _pid, uid, _gid = struct.unpack("3i", creds)
    return uid


class _Handler(socketserver.StreamRequestHandler):
    server: DaemonServer

    def setup(self) -> None:
        super().setup()
        self.request.settimeout(IDLE_TIMEOUT)
        self._slot = False

    def handle(self) -> None:
        if _peer_uid(self.request) != os.getuid():
            log.warning("conexão recusada: UID do cliente diferente do dono do daemon")
            return
        if not self.server.slots.acquire(blocking=False):
            self.wfile.write(error_response(None, ERR_BUSY, "daemon ocupado; tente de novo"))
            return
        self._slot = True
        try:
            while self._serve_one():
                pass
        except (TimeoutError, ConnectionError, BrokenPipeError):
            return

    def finish(self) -> None:
        if self._slot:
            self.server.slots.release()
        try:
            super().finish()
        except (OSError, ValueError):
            pass

    def _serve_one(self) -> bool:
        line = self.rfile.readline(MAX_LINE_BYTES + 1)
        if not line:
            return False
        if len(line) > MAX_LINE_BYTES and not line.endswith(b"\n"):
            self.wfile.write(error_response(None, ERR_BAD_REQUEST, "pedido grande demais"))
            return False
        try:
            request = decode_request(line)
        except ProtocolError as exc:
            self.wfile.write(error_response(None, ERR_BAD_REQUEST, str(exc)))
            return True
        try:
            result = self.server.service.handle(request.method, request.params)
            response = ok_response(request.id, result)
        except ProtocolError as exc:
            response = error_response(request.id, ERR_BAD_REQUEST, str(exc))
        except Exception as exc:  # noqa: BLE001 - nada pode derrubar a thread da conexão
            code, message = _error_code(exc)
            log.warning("pedido %s falhou (%s)", request.method, code)
            response = error_response(request.id, code, message)
        self.wfile.write(response)
        return True


class DaemonServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, socket_path: Path, service: VMService) -> None:
        self.socket_path = Path(socket_path)
        self.service = service
        self.slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        super().__init__(str(self.socket_path), _Handler)

    def server_bind(self) -> None:
        previous = os.umask(0o177)
        try:
            super().server_bind()
        finally:
            os.umask(previous)
        os.chmod(self.socket_path, 0o600)

    def server_close(self) -> None:
        super().server_close()
        try:
            self.socket_path.unlink()
        except FileNotFoundError:
            pass


def acquire_instance_lock(lock_path: Path) -> IO[Any]:
    """Garante uma única instância. O lock vale enquanto o arquivo ficar aberto."""
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    handle = os.fdopen(fd, "r+")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        handle.close()
        raise AlreadyRunningError("o edenvirtd já está em execução para este usuário") from exc
    return handle


def prepare_socket_path(socket_path: Path) -> None:
    """Cria o diretório 700 e remove socket velho. Só chamar com o lock em mãos."""
    directory = socket_path.parent
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(directory, 0o700)
    try:
        mode = socket_path.lstat().st_mode
    except FileNotFoundError:
        return
    if not stat.S_ISSOCK(mode):
        raise EdenVirtError(f"{socket_path} existe e não é um socket; remova-o manualmente")
    socket_path.unlink()
