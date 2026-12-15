"""Cliente mínimo do QMP (protocolo de controle do QEMU) por socket Unix.

Segurança por Design
- Privilégios: nenhum. Conecta num socket Unix do próprio usuário.
- Arquivos sensíveis: o socket QMP (controle total da VM), modo definido pelo
  QEMU dentro de diretório 700.
- Mitigação: timeout em toda operação, tamanho máximo de mensagem e nenhum
  conteúdo do guest é lido ou registrado.
"""

from __future__ import annotations

import json
import socket
from pathlib import Path
from types import TracebackType
from typing import Any

from ..core.errors import QMPError

_MAX_LINE = 1_048_576


class QMPClient:
    def __init__(self, sock_path: Path, timeout: float = 5.0) -> None:
        self._path = Path(sock_path)
        self._timeout = timeout
        self._sock: socket.socket | None = None
        self._file: Any = None

    def __enter__(self) -> QMPClient:
        self.connect()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def connect(self) -> None:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self._timeout)
        try:
            sock.connect(str(self._path))
        except OSError as exc:
            sock.close()
            raise QMPError(f"não foi possível conectar ao QMP em {self._path}: {exc}") from exc
        self._sock = sock
        self._file = sock.makefile("rwb")
        greeting = self._read()
        if "QMP" not in greeting:
            self.close()
            raise QMPError("resposta inesperada do QMP na abertura")
        self.execute("qmp_capabilities")

    def close(self) -> None:
        for resource in (self._file, self._sock):
            if resource is not None:
                try:
                    resource.close()
                except OSError:
                    pass
        self._file = None
        self._sock = None

    def execute(self, command: str, arguments: dict[str, Any] | None = None) -> Any:
        if self._file is None:
            raise QMPError("QMP não conectado")
        message: dict[str, Any] = {"execute": command}
        if arguments:
            message["arguments"] = arguments
        try:
            self._file.write(json.dumps(message).encode() + b"\n")
            self._file.flush()
        except OSError as exc:
            raise QMPError(f"falha ao enviar '{command}': {exc}") from exc
        while True:
            reply = self._read()
            if "event" in reply:
                continue
            if "error" in reply:
                detail = reply["error"].get("desc", "erro desconhecido")
                raise QMPError(f"QMP recusou '{command}': {detail}")
            if "return" in reply:
                return reply["return"]

    def _read(self) -> dict[str, Any]:
        try:
            line = self._file.readline(_MAX_LINE)
        except (TimeoutError, OSError) as exc:
            raise QMPError(f"tempo esgotado ou falha ao ler do QMP: {exc}") from exc
        if not line:
            raise QMPError("conexão com o QMP encerrada")
        try:
            data = json.loads(line)
        except json.JSONDecodeError as exc:
            raise QMPError("mensagem inválida recebida do QMP") from exc
        if not isinstance(data, dict):
            raise QMPError("mensagem inválida recebida do QMP")
        return data

    # -- atalhos ------------------------------------------------------------
    def query_status(self) -> str:
        return str(self.execute("query-status")["status"])

    def powerdown(self) -> None:
        self.execute("system_powerdown")

    def pause(self) -> None:
        self.execute("stop")

    def resume(self) -> None:
        self.execute("cont")

    def quit(self) -> None:
        self.execute("quit")
