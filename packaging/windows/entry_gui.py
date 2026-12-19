"""Ponto de entrada do edenvirt-gui.exe (interface gráfica), usado só pelo PyInstaller."""

import sys

from edenvirt.gui.app import main

if __name__ == "__main__":
    sys.exit(main())
