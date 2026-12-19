"""Ponto de entrada do edenvirtd.exe (daemon), usado só pelo PyInstaller."""

import sys

from edenvirt.daemon.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
