"""Aparência da GUI: cores da marca, paleta e folha de estilo.

Segurança por Design
- Privilégios: nenhum.
- Arquivos sensíveis: nenhum; não lê nem grava nada.
- Mitigação: só valores fixos, sem entrada externa.
"""

from __future__ import annotations

from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

ACCENT = "#039869"  # verde do EdenVirt

_DARK = {
    "window": "#14171a",
    "surface": "#1b1f23",
    "raised": "#242a2f",
    "border": "#30373d",
    "text": "#e8ecee",
    "muted": "#98a2aa",
    "selection": "#1d3a30",
    "danger": "#f0786e",
    "warning": "#e3a83b",
    "success": "#2fc48d",
}
_LIGHT = {
    "window": "#f3f5f6",
    "surface": "#ffffff",
    "raised": "#eceff1",
    "border": "#d5dbdf",
    "text": "#161b1f",
    "muted": "#56616a",
    "selection": "#dcefe7",
    "danger": "#b3261e",
    "warning": "#8a5a00",
    "success": "#027a54",
}

_STYLE = Template("""
QToolTip { background: $raised; color: $text; border: 1px solid $border; padding: 4px; }
QPushButton, QToolButton {
    background: $raised; color: $text; border: 1px solid $border;
    border-radius: 6px; padding: 6px 14px; min-height: 20px;
}
QPushButton:hover, QToolButton:hover { border-color: $accent; }
QPushButton:focus, QToolButton:focus { border: 2px solid $accent; padding: 5px 13px; }
QPushButton:pressed, QToolButton:pressed { background: $selection; }
QPushButton:disabled, QToolButton:disabled { color: $muted; border-color: $border; }
QToolButton[primary="true"] {
    background: $accent; border-color: $accent; color: #ffffff; font-weight: 600;
}
QToolButton[primary="true"]:focus { border: 2px solid $text; }
QToolButton[primary="true"]:disabled {
    background: $raised; border-color: $border; color: $muted;
}
QToolButton::menu-indicator { image: none; width: 0; }
QLineEdit, QComboBox, QSpinBox {
    background: $surface; color: $text; border: 1px solid $border;
    border-radius: 6px; padding: 5px 8px; min-height: 20px;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border-color: $accent; }
QMenu { background: $surface; border: 1px solid $border; padding: 4px; }
QMenu::item { padding: 6px 22px; border-radius: 4px; }
QMenu::item:selected { background: $selection; }
QMenu::item:disabled { color: $muted; }
QMenu::separator { height: 1px; background: $border; margin: 4px 8px; }
QTableView#vmList {
    background: $surface; border: none; outline: none; selection-background-color: transparent;
}
QWidget#sidebar { background: $surface; border-right: 1px solid $border; }
QLabel#vmTitle { font-size: 20pt; font-weight: 600; }
QLabel[muted="true"] { color: $muted; }
QTabWidget::pane { border: none; border-top: 1px solid $border; }
QTabBar::tab {
    background: transparent; color: $muted; padding: 8px 4px; margin-right: 18px;
    border: none; border-bottom: 2px solid transparent;
}
QTabBar::tab:selected { color: $text; border-bottom: 2px solid $accent; }
QScrollArea { background: transparent; border: none; }
QListWidget { background: $surface; border: 1px solid $border; border-radius: 6px; padding: 4px; }
QListWidget::item { padding: 6px; border-radius: 4px; }
QListWidget::item:selected { background: $selection; color: $text; }
QSplitter::handle { background: $border; width: 1px; }
QStatusBar { background: $surface; color: $muted; border-top: 1px solid $border; }
""")


def tokens(dark: bool) -> dict[str, str]:
    return {**(_DARK if dark else _LIGHT), "accent": ACCENT}


def palette(dark: bool) -> QPalette:
    colors = tokens(dark)
    roles = {
        QPalette.ColorRole.Window: "window",
        QPalette.ColorRole.WindowText: "text",
        QPalette.ColorRole.Base: "surface",
        QPalette.ColorRole.AlternateBase: "raised",
        QPalette.ColorRole.Text: "text",
        QPalette.ColorRole.Button: "raised",
        QPalette.ColorRole.ButtonText: "text",
        QPalette.ColorRole.ToolTipBase: "raised",
        QPalette.ColorRole.ToolTipText: "text",
        QPalette.ColorRole.PlaceholderText: "muted",
        QPalette.ColorRole.Highlight: "accent",
    }
    result = QPalette()
    for role, key in roles.items():
        result.setColor(role, QColor(colors[key]))
    result.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        result.setColor(QPalette.ColorGroup.Disabled, role, QColor(colors["muted"]))
    return result


def apply(app: QApplication, dark: bool | None = None) -> None:
    """Aplica o tema; sem `dark`, segue o tema claro ou escuro do sistema."""
    if dark is None:
        dark = app.styleHints().colorScheme() != Qt.ColorScheme.Light
    app.setStyle("Fusion")
    app.setPalette(palette(dark))
    app.setStyleSheet(_STYLE.substitute(tokens(dark)))
