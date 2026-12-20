"""Ponto de entrada do edenvirtd.

Segurança por Design
- Privilégios: nenhum; recusa rodar como root.
- Arquivos sensíveis: socket e trava em XDG_RUNTIME_DIR (700), log em
  ~/.local/state/edenvirt (700, arquivo 600).
- Mitigação: encerra de forma limpa em SIGTERM e SIGINT, removendo o socket. As
  VMs em execução não são afetadas.
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import threading

from .. import __version__
from ..backend.qemu import BackendSettings, find_ovmf
from ..core import paths
from ..core.errors import BackendError, EdenVirtError
from ..core.log import setup_logging
from ..platforms import current
from .server import DaemonServer, acquire_instance_lock, prepare_socket_path
from .service import VMService

log = logging.getLogger("edenvirt.daemon")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="edenvirtd",
        description="Daemon do edenvirt. Roda como usuário comum e atende a CLI e a GUI.",
    )
    parser.add_argument("--version", action="version", version=f"edenvirtd {__version__}")
    parser.add_argument(
        "--accel",
        choices=current().accelerators(),
        default=os.environ.get("EDENVIRT_ACCEL", current().default_accel()),
        help="aceleração do QEMU (padrão: kvm no Linux e whpx no Windows, ou a variável "
        "EDENVIRT_ACCEL; tcg só para testes, é muito lento)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if current().is_privileged():
        print(
            f"edenvirtd: não rode como {current().privileged_name()}. Use um usuário comum.",
            file=sys.stderr,
        )
        return 1
    try:
        setup_logging(paths.state_dir())
        socket_path = paths.daemon_socket()
        paths.runtime_dir().mkdir(parents=True, exist_ok=True, mode=0o700)
        current().restrict_dir(paths.runtime_dir())
        lock = acquire_instance_lock(paths.daemon_lock())
        prepare_socket_path(socket_path)
        try:
            ovmf = find_ovmf()
        except BackendError:
            ovmf = None  # só é exigido quando uma VM com UEFI for iniciada
        service = VMService(
            config_root=paths.config_dir(),
            data_root=paths.data_dir(),
            runtime_root=paths.runtime_dir(),
            settings=BackendSettings(accel=args.accel, ovmf=ovmf),
        )
        server = DaemonServer(socket_path, service)
    except EdenVirtError as exc:
        print(f"edenvirtd: {exc}", file=sys.stderr)
        return 1

    def _stop(_signum: int, _frame: object) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    log.info("edenvirtd %s iniciado (aceleração %s)", __version__, args.accel)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        lock.close()
        log.info("edenvirtd encerrado")
    return 0


if __name__ == "__main__":
    sys.exit(main())
