"""Ponto de entrada do edenvirt.exe (CLI), usado só pelo PyInstaller."""

import sys

from edenvirt.cli.main import main

if __name__ == "__main__":
    sys.exit(main())
