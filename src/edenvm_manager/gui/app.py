"""Ponto de entrada da GUI (edenvm-gui).

Segurança por Design
- Privilégios: nenhum. Recusa rodar como root, igual ao daemon.
- Arquivos sensíveis: nenhum. Não grava configuração própria.
- Mitigação: PySide6 é importado só aqui dentro, com mensagem clara se faltar,
  para o comando existir mesmo sem o extra `gui`.
"""

from __future__ import annotations

import argparse
import os
import sys

from .. import __version__


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="edenvm-gui", description="Interface gráfica do edenvm")
    parser.add_argument("--version", action="version", version=f"edenvm-gui {__version__}")
    parser.parse_args(argv)

    if os.getuid() == 0:
        print("edenvm-gui: não rode como root; use seu usuário comum.", file=sys.stderr)
        return 1
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")) and not (
        os.environ.get("QT_QPA_PLATFORM")
    ):
        print(
            "edenvm-gui: sem ambiente gráfico nesta sessão. Use a CLI (edenvm) "
            "ou abra uma sessão com tela.",
            file=sys.stderr,
        )
        return 1
    try:
        from PySide6.QtWidgets import QApplication

        from .backend import Backend
        from .main_window import MainWindow
    except ImportError:
        print(
            "edenvm-gui: PySide6 não está instalado. Rode ./install.sh --gui "
            "ou: pip install 'edenvm-manager[gui]'",
            file=sys.stderr,
        )
        return 1

    app = QApplication([sys.argv[0]])
    app.setApplicationName("EdenCore VM Manager")
    window = MainWindow(Backend())
    window.show()
    window.begin()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
