"""Ponto de entrada do edenvirt-bridge.exe (configurador da ponte), usado só pelo PyInstaller."""

import sys

from edenvirt.platforms.windows_bridge_admin import main

if __name__ == "__main__":
    sys.exit(main())
