"""Peças de canal com o QEMU que não dependem do sistema operacional.

Segurança por Design
- Privilégios: nenhum. Só envolve um socket já conectado.
- Arquivos sensíveis: nenhum. O acesso ao socket é controlado por quem o criou (pasta de
  runtime restrita ao usuário), não por este módulo.
- Mitigação: toda operação respeita o timeout do socket; erros de socket viram OSError ou
  TimeoutError para quem chama tratar.
"""

from __future__ import annotations

import socket
from pathlib import Path


def esc(path: Path | str) -> str:
    """Duplica vírgulas, como o QEMU exige em valores de opção."""
    return str(path).replace(",", ",,")


class SocketChannel:
    """Canal QMP sobre socket Unix, com timeout em toda operação."""

    def __init__(self, sock: socket.socket) -> None:
        self._sock = sock
        self._file = sock.makefile("rwb")

    def readline(self, limit: int) -> bytes:
        return self._file.readline(limit)

    def write(self, data: bytes) -> None:
        self._file.write(data)

    def flush(self) -> None:
        self._file.flush()

    def close(self) -> None:
        for resource in (self._file, self._sock):
            try:
                resource.close()
            except OSError:
                pass
