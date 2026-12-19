"""Switch de camada 2 em espaço de usuário para as redes internas do EdenVirt.

Cada rede interna nomeada tem um processo destes. As VMs (QEMU, ``-netdev stream``)
conectam em um socket Unix e trocam quadros Ethernet; o switch aprende os MACs e
encaminha só ao destino certo (ou a todos, para broadcast e MAC desconhecido).

Segurança por Design
- Privilégios: nenhum. Não abre tap, não toca na rede do host e não usa root.
- Arquivos sensíveis: o socket (modo 600) dentro de XDG_RUNTIME_DIR/edenvirt/.net/<rede>/
  (diretório 700). Só o próprio usuário conecta; quem conecta lê o tráfego da rede.
- Mitigação: tamanho de quadro limitado (sem alocação sem limite), fila de saída limitada
  por cliente (cliente lento perde quadros, não trava os outros), no máximo MAX_CLIENTS
  conexões, nenhum dado de quadro vai para log, encerra sozinho quando a última VM sai
  e, se ninguém conectar, depois de IDLE_START segundos. Cada rede é um processo separado,
  logo redes diferentes não se enxergam.
- Rollback: encerrar o processo (SIGTERM) remove o socket; a rede some sem deixar rastro.

Formato do fio (igual ao do QEMU stream): 4 bytes big-endian com o tamanho do quadro,
seguidos do quadro.
"""

from __future__ import annotations

import argparse
import os
import selectors
import signal
import socket
import struct
import sys
import time
from pathlib import Path

from ..platforms import current

MAX_FRAME = 65_536
MAX_CLIENTS = 32
MAX_OUTBUF = 1_048_576
IDLE_START = 60.0
GRACE_EXIT = 3.0
_HEADER = struct.Struct(">I")


class _Client:
    def __init__(self, sock: socket.socket) -> None:
        self.sock = sock
        self.inbuf = bytearray()
        self.outbuf = bytearray()
        self.macs: set[bytes] = set()


class Switch:
    def __init__(self, sock_path: Path) -> None:
        self.path = Path(sock_path)
        self.sel = selectors.DefaultSelector()
        self.clients: dict[int, _Client] = {}
        self.table: dict[bytes, _Client] = {}
        self.listener: socket.socket | None = None
        self.started = time.monotonic()
        self.last_client_gone: float | None = None
        self.had_client = False
        self.stop = False

    # -- socket -------------------------------------------------------------
    def listen(self) -> bool:
        """Cria o socket. Retorna False se já existe outro switch vivo nele."""
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        current().restrict_dir(self.path.parent)
        if self.path.exists() or self.path.is_symlink():
            probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                probe.connect(str(self.path))
            except OSError:
                self.path.unlink(missing_ok=True)  # sobra de um switch que morreu
            else:
                return False
            finally:
                probe.close()
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        old_umask = os.umask(0o177)
        try:
            listener.bind(str(self.path))
        finally:
            os.umask(old_umask)
        current().restrict_file(self.path)
        listener.listen(MAX_CLIENTS)
        listener.setblocking(False)
        self.listener = listener
        self.sel.register(listener, selectors.EVENT_READ, None)
        return True

    # -- clientes -----------------------------------------------------------
    def _accept(self) -> None:
        if self.listener is None:
            return
        try:
            conn, _ = self.listener.accept()
        except OSError:
            return
        if len(self.clients) >= MAX_CLIENTS:
            conn.close()
            return
        conn.setblocking(False)
        client = _Client(conn)
        self.clients[conn.fileno()] = client
        self.sel.register(conn, selectors.EVENT_READ, client)
        self.had_client = True
        self.last_client_gone = None

    def _drop(self, client: _Client) -> None:
        for mac in client.macs:
            if self.table.get(mac) is client:
                del self.table[mac]
        fd = client.sock.fileno()
        try:
            self.sel.unregister(client.sock)
        except (KeyError, ValueError):
            pass
        client.sock.close()
        self.clients.pop(fd, None)
        if not self.clients:
            self.last_client_gone = time.monotonic()

    def _read(self, client: _Client) -> None:
        try:
            data = client.sock.recv(65_536 + 4)
        except BlockingIOError:
            return
        except OSError:
            self._drop(client)
            return
        if not data:
            self._drop(client)
            return
        client.inbuf += data
        while len(client.inbuf) >= _HEADER.size:
            (size,) = _HEADER.unpack_from(client.inbuf)
            if size > MAX_FRAME:
                self._drop(client)  # protocolo violado: derruba só este cliente
                return
            if len(client.inbuf) < _HEADER.size + size:
                break
            frame = bytes(client.inbuf[_HEADER.size : _HEADER.size + size])
            del client.inbuf[: _HEADER.size + size]
            self._forward(client, frame)
            if client.sock.fileno() == -1:
                return

    # -- encaminhamento -----------------------------------------------------
    def _forward(self, src: _Client, frame: bytes) -> None:
        if len(frame) < 14:
            return
        dst_mac, src_mac = frame[0:6], frame[6:12]
        if not src_mac[0] & 1:  # origem multicast não é válida; não aprende
            self.table[src_mac] = src
            src.macs.add(src_mac)
        target = None if dst_mac[0] & 1 else self.table.get(dst_mac)
        packet = _HEADER.pack(len(frame)) + frame
        if target is not None and target is not src:
            self._enqueue(target, packet)
        elif target is None:
            for other in list(self.clients.values()):
                if other is not src:
                    self._enqueue(other, packet)

    def _enqueue(self, client: _Client, packet: bytes) -> None:
        if len(client.outbuf) + len(packet) > MAX_OUTBUF:
            return  # cliente lento: descarta o quadro, a rede segue
        client.outbuf += packet
        self._flush(client)

    def _flush(self, client: _Client) -> None:
        while client.outbuf:
            try:
                sent = client.sock.send(client.outbuf)
            except BlockingIOError:
                break
            except OSError:
                self._drop(client)
                return
            del client.outbuf[:sent]
        events = selectors.EVENT_READ | (selectors.EVENT_WRITE if client.outbuf else 0)
        try:
            self.sel.modify(client.sock, events, client)
        except (KeyError, ValueError):
            pass

    # -- laço principal -----------------------------------------------------
    def _should_exit(self) -> bool:
        now = time.monotonic()
        if self.clients:
            return False
        if self.had_client:
            return self.last_client_gone is not None and now - self.last_client_gone >= GRACE_EXIT
        return now - self.started >= IDLE_START

    def run(self) -> None:
        while not self.stop and not self._should_exit():
            for key, events in self.sel.select(timeout=0.5):
                if key.data is None:
                    self._accept()
                    continue
                client: _Client = key.data
                if events & selectors.EVENT_WRITE:
                    self._flush(client)
                if events & selectors.EVENT_READ and client.sock.fileno() != -1:
                    self._read(client)

    def close(self) -> None:
        for client in list(self.clients.values()):
            self._drop(client)
        if self.listener is not None:
            self.sel.unregister(self.listener)
            self.listener.close()
            self.path.unlink(missing_ok=True)
        self.sel.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="edenvirt-switch", description="Switch de uma rede interna do EdenVirt"
    )
    parser.add_argument("--socket", required=True, help="caminho do socket Unix da rede")
    args = parser.parse_args(argv)
    path = Path(args.socket)
    if not path.is_absolute() or any(ord(c) < 32 for c in args.socket):
        print("o caminho do socket precisa ser absoluto", file=sys.stderr)
        return 2
    switch = Switch(path)
    if not switch.listen():
        return 0  # já existe um switch vivo para esta rede
    signal.signal(signal.SIGTERM, lambda *_: setattr(switch, "stop", True))
    signal.signal(signal.SIGINT, lambda *_: setattr(switch, "stop", True))
    try:
        switch.run()
    finally:
        switch.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
