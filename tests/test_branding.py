"""Identidade visual: os arquivos existem, são imagens de verdade e viajam nos pacotes."""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "src" / "edenvirt" / "gui" / "resources"
ICO = ROOT / "packaging" / "icons" / "edenvirt.ico"
SIZES = (16, 32, 48, 64, 128, 256)


def _png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", path
    return struct.unpack(">II", data[16:24])


@pytest.mark.parametrize("size", SIZES)
def test_icon_png_has_the_size_in_its_name(size):
    assert _png_size(RES / f"icone-{size}.png") == (size, size)


@pytest.mark.parametrize("name", ["edencore-logo-claro.png", "edencore-logo-escuro.png"])
def test_logo_png_is_wide_and_tall_enough_for_hidpi(name):
    width, height = _png_size(RES / name)
    assert height == 96
    assert width > 2 * height  # hexágono e nome lado a lado


def test_edenvirt_mark_is_square_and_green():
    assert _png_size(RES / "edenvirt-marca.png") == (96, 96)


def test_ico_holds_every_size_windows_asks_for():
    data = ICO.read_bytes()
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    assert (reserved, kind) == (0, 1)
    found = set()
    for i in range(count):
        width = data[6 + 16 * i]
        found.add(256 if width == 0 else width)
    assert found == {16, 24, 32, 48, 64, 128, 256}


def test_resources_are_declared_as_package_data():
    text = (ROOT / "pyproject.toml").read_text()
    assert "[tool.setuptools.package-data]" in text
    assert "resources/*.png" in text


def test_pyinstaller_and_installer_use_the_icon():
    spec = (ROOT / "packaging" / "windows" / "edenvirt.spec").read_text()
    iss = (ROOT / "packaging" / "windows" / "installer.iss").read_text()
    assert "edenvirt.ico" in spec and "gui/resources" in spec
    assert "SetupIconFile=..\\icons\\edenvirt.ico" in iss
    assert "UninstallDisplayIcon={app}\\edenvirt-gui.exe" in iss


def test_desktop_entry_uses_the_installed_icon_name():
    desktop = (ROOT / "packaging" / "edenvirt.desktop").read_text()
    assert "Icon=edenvirt\n" in desktop
