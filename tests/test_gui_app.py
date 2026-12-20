"""Ponto de entrada da GUI: recusas que não dependem de Qt."""

from __future__ import annotations

import sys

import pytest

from edenvirt import platforms
from edenvirt.gui import app


def test_version(capsys):
    with pytest.raises(SystemExit) as exc:
        app.main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.startswith("edenvirt-gui ")


def test_refuses_root(monkeypatch, capsys):
    monkeypatch.setattr(platforms.current(), "is_privileged", lambda: True)
    assert app.main([]) == 1
    assert "não rode como root" in capsys.readouterr().err


def test_refuses_without_display(monkeypatch, capsys):
    monkeypatch.setattr(platforms.current(), "is_privileged", lambda: False)
    for var in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM"):
        monkeypatch.delenv(var, raising=False)
    assert app.main([]) == 1
    assert "sem ambiente gráfico" in capsys.readouterr().err


def test_explains_missing_pyside(monkeypatch, capsys):
    monkeypatch.setattr(platforms.current(), "is_privileged", lambda: False)
    monkeypatch.setenv("DISPLAY", ":99")
    monkeypatch.setitem(sys.modules, "PySide6.QtWidgets", None)
    assert app.main([]) == 1
    err = capsys.readouterr().err
    assert "PySide6 não está instalado" in err and "./install.sh --gui" in err


def test_screen_check_comes_from_the_platform_not_from_linux_variables(monkeypatch, capsys):
    monkeypatch.setattr(platforms.current(), "is_privileged", lambda: False)
    monkeypatch.setattr(platforms.current(), "has_graphical_session", lambda: True)
    for var in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setitem(sys.modules, "PySide6.QtWidgets", None)
    assert app.main([]) == 1
    assert "PySide6 não está instalado" in capsys.readouterr().err
