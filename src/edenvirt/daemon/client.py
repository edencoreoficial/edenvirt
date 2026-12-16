"""Cliente do daemon, usado pela CLI e pela futura GUI.

Segurança por Design
- Privilégios: nenhum.
- Arquivos sensíveis: o socket do daemon (modo 600) e o log de inicialização do
  daemon (~/.local/state/edenvirt/edenvirtd.out, modo 600).
- Mitigação: confere o dono do socket (precisa ser o UID atual) antes de
  conectar, para não enviar pedidos a um socket plantado por outro usuário.
  O daemon só é iniciado por este módulo com o mesmo interpretador Python do
  cliente, sem shell.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from ..core import paths
from ..core.errors import EdenVirtError
from .protocol import MAX_LINE_BYTES, ProtocolError, encode

DEFAULT_TIMEOUT = 120.0
AUTOSTART_WAIT = 8.0
_POLL_INTERVAL = 0.1


class DaemonUnavailableError(EdenVirtError):
    """Não foi possível falar com o daemon."""


class DaemonError(EdenVirtError):
    """O daemon respondeu com erro."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class Client:
    def __init__(
        self, socket_path: Path | None = None, *, timeout: float = DEFAULT_TIMEOUT
    ) -> None:
        self._path = Path(socket_path) if socket_path else paths.daemon_socket()
        self._timeout = timeout
        self._next_id = 1

    def call(
        self, method: str, params: dict[str, Any] | None = None, *, timeout: float | None = None
    ) -> Any:
        """Envia um pedido e devolve o resultado. Levanta DaemonError em caso de erro."""
        self._check_socket_owner()
        request_id = self._next_id
        self._next_id += 1
        payload = encode({"id": request_id, "method": method, "params": params or {}})
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout if timeout is not None else self._timeout)
            try:
                sock.connect(str(self._path))
                sock.sendall(payload)
                with sock.makefile("rb") as stream:
                    line = stream.readline(MAX_LINE_BYTES + 1)
            except FileNotFoundError as exc:
                raise DaemonUnavailableError("o daemon edenvirtd não está em execução") from exc
            except ConnectionRefusedError as exc:
                raise DaemonUnavailableError("o daemon edenvirtd não aceitou a conexão") from exc
            except TimeoutError as exc:
                raise DaemonUnavailableError("o daemon demorou demais para responder") from exc
            except OSError as exc:
                raise DaemonUnavailableError(f"falha ao falar com o daemon: {exc}") from exc
        if not line:
            raise DaemonUnavailableError("o daemon encerrou a conexão sem responder")
        return self._parse(line, request_id)

    def _check_socket_owner(self) -> None:
        try:
            owner = self._path.lstat().st_uid
        except FileNotFoundError:
            return  # a conexão vai falhar com a mensagem apropriada
        if owner != os.getuid():
            raise DaemonUnavailableError(f"{self._path} não pertence ao seu usuário; recusando")

    @staticmethod
    def _parse(line: bytes, request_id: int) -> Any:
        try:
            data = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProtocolError("resposta do daemon inválida") from exc
        if not isinstance(data, dict) or "ok" not in data:
            raise ProtocolError("resposta do daemon fora do formato")
        if data["ok"]:
            return data.get("result")
        error = data.get("error")
        if not isinstance(error, dict):
            raise ProtocolError("erro do daemon fora do formato")
        raise DaemonError(str(error.get("code", "internal")), str(error.get("message", "")))


def _startup_log() -> int:
    state = paths.state_dir()
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(state, 0o700)
    return os.open(state / "edenvirtd.out", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)


def ensure_daemon(*, wait: float = AUTOSTART_WAIT) -> Client:
    """Devolve um cliente pronto, iniciando o daemon em segundo plano se preciso."""
    client = Client(timeout=5.0)
    try:
        client.call("hello")
        return Client()
    except DaemonUnavailableError:
        pass

    if os.environ.get("EDENVIRT_NO_AUTOSTART"):
        raise DaemonUnavailableError(
            "o daemon edenvirtd não está em execução (início automático desativado)"
        )

    cmd = [sys.executable, "-m", "edenvirt.daemon"]
    out_fd = _startup_log()
    try:
        proc = subprocess.Popen(  # noqa: S603
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=out_fd,
            stderr=out_fd,
            start_new_session=True,
        )
    finally:
        os.close(out_fd)

    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        try:
            client.call("hello")
            return Client()
        except DaemonUnavailableError:
            pass
        code = proc.poll()
        if code not in (None, 0):
            break  # o daemon morreu ao subir; se outro já subiu, o próximo hello responde
        time.sleep(_POLL_INTERVAL)
    try:
        client.call("hello")
        return Client()
    except DaemonUnavailableError as exc:
        log_file = paths.state_dir() / "edenvirtd.out"
        raise DaemonUnavailableError(f"não consegui iniciar o daemon; veja {log_file}") from exc
