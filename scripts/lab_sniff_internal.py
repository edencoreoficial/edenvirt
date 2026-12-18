#!/usr/bin/env python3
"""Escuta uma rede interna do EdenVirt e mostra os quadros que as VMs enviam (teste de lab).

Segurança por Design
- Privilégios: nenhum. Conecta no socket do switch, que só o seu usuário acessa (modo 600).
- Arquivos sensíveis: nenhum é criado. Só lê o socket em $XDG_RUNTIME_DIR/edenvirt/.net/REDE/.
- Mitigação: só imprime MAC de origem, MAC de destino e tipo do quadro; o conteúdo não é
  mostrado nem gravado. Encerra sozinho no tempo informado.

Uso: python3 scripts/lab_sniff_internal.py REDE [SEGUNDOS]
"""

from __future__ import annotations

import os
import socket
import struct
import sys
import time
from pathlib import Path


def fmt(mac: bytes) -> str:
    return ":".join(f"{b:02x}" for b in mac)


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime:
        print("XDG_RUNTIME_DIR não definido", file=sys.stderr)
        return 1
    sock_path = Path(runtime) / "edenvirt" / ".net" / sys.argv[1] / "switch.sock"
    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 60.0
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.connect(str(sock_path))
    except OSError as exc:
        print(f"sem switch ativo em {sock_path}: {exc}", file=sys.stderr)
        return 1
    deadline = time.monotonic() + seconds
    seen: dict[tuple[str, str, str], int] = {}
    buffer = b""
    sock.settimeout(1.0)
    while time.monotonic() < deadline:
        try:
            data = sock.recv(65536)
        except TimeoutError:
            continue
        if not data:
            break
        buffer += data
        while len(buffer) >= 4:
            (size,) = struct.unpack(">I", buffer[:4])
            if len(buffer) < 4 + size:
                break
            frame, buffer = buffer[4 : 4 + size], buffer[4 + size :]
            if len(frame) >= 14:
                key = (fmt(frame[6:12]), fmt(frame[0:6]), f"0x{frame[12] << 8 | frame[13]:04x}")
                if key not in seen:
                    print(f"origem {key[0]}  destino {key[1]}  tipo {key[2]}", flush=True)
                seen[key] = seen.get(key, 0) + 1
    origins = sorted({k[0] for k in seen})
    print(f"\n{len(seen)} fluxos, {len(origins)} origens: {', '.join(origins) or 'nenhuma'}")
    return 0 if origins else 1


if __name__ == "__main__":
    sys.exit(main())
