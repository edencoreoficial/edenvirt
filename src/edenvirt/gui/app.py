"""Ponto de entrada da GUI (edenvirt-gui).

Segurança por Design
- Privilégios: nenhum. Recusa rodar como root, igual ao daemon.
- Arquivos sensíveis: nenhum. Não grava configuração própria.
- Mitigação: PySide6 é importado só aqui dentro, com mensagem clara se faltar,
  para o comando existir mesmo sem o extra `gui`.
"""

from __future__ import annotations

import argparse
import os
import signal
import sys
from typing import Any

from .. import __version__
from ..platforms import current


def install_interrupt_handler(app: Any) -> Any:
    """Faz Ctrl+C e SIGTERM fecharem a janela de forma limpa.

    O Qt só devolve o controle ao Python de tempos em tempos; o timer vazio garante que o
    handler do sinal rode logo. Devolve o timer, que precisa ficar referenciado.
    """
    from PySide6.QtCore import QTimer

    def close_all(*_: object) -> None:
        app.closeAllWindows()
        app.quit()

    signal.signal(signal.SIGINT, close_all)
    signal.signal(signal.SIGTERM, close_all)
    timer = QTimer()
    timer.setInterval(250)
    timer.timeout.connect(lambda: None)
    timer.start()
    return timer


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="edenvirt-gui", description="Interface gráfica do edenvirt"
    )
    parser.add_argument("--version", action="version", version=f"edenvirt-gui {__version__}")
    parser.parse_args(argv)

    if current().is_privileged():
        print(
            f"edenvirt-gui: não rode como {current().privileged_name()}; use seu usuário comum.",
            file=sys.stderr,
        )
        return 1
    if not current().has_graphical_session():
        print(
            "edenvirt-gui: sem ambiente gráfico nesta sessão. Use a CLI (edenvirt) "
            "ou abra uma sessão com tela.",
            file=sys.stderr,
        )
        return 1
    try:
        from PySide6.QtWidgets import QApplication

        from . import theme
        from .backend import Backend
        from .branding import window_icon
        from .main_window import MainWindow
    except ImportError:
        print(
            "edenvirt-gui: PySide6 não está instalado. Rode ./install.sh --gui "
            "ou: pip install 'edenvirt[gui]'",
            file=sys.stderr,
        )
        return 1

    # O Qt procura um serviço de tema do GNOME que não existe em outros desktops (XFCE) e
    # avisa no terminal a cada abertura. O aviso é inofensivo; só vira ruído.
    os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.theme.gnome=false")
    app = QApplication([sys.argv[0]])
    app.setApplicationName("EdenVirt")
    # No Linux o nome do .desktop liga a janela ao ícone e ao menu (Wayland exige).
    app.setDesktopFileName("edenvirt")
    app.setWindowIcon(window_icon())
    theme.apply(app)
    interrupt_timer = install_interrupt_handler(app)
    window = MainWindow(Backend())
    window.show()
    window.begin()
    code = app.exec()
    interrupt_timer.stop()
    return code


if __name__ == "__main__":
    sys.exit(main())
