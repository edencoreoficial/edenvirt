"""Identidade visual da GUI: logo da EdenCore e símbolo do EdenVirt no cabeçalho, ícone da janela.

Segurança por Design
- Privilégios: nenhum.
- Arquivos sensíveis: nenhum. Só lê imagens que vêm dentro do pacote (pasta `resources`).
- Mitigação: o nome do arquivo nunca vem de entrada externa (só das constantes abaixo), então
  não há caminho montado a partir de dado do usuário. Arquivo ausente vira imagem vazia, nunca
  erro: a janela abre do mesmo jeito, só sem o logo.

O nome e a logo da EdenCore e do EdenVirt são marca da EdenCore e não estão cobertos pela
licença MIT do código.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QAction, QFont, QIcon, QPalette, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QToolButton, QWidget

RESOURCES = Path(__file__).resolve().parent / "resources"
ICON_SIZES = (16, 32, 48, 64, 128, 256)
LOGO_HEIGHT = 30  # altura lógica; o PNG tem 96 px e é reduzido com suavização
MARK_FILE = "edenvirt-marca.png"  # verde da marca: legível em tema claro e escuro
LOGO_FOR_DARK_THEME = "edencore-logo-claro.png"
LOGO_FOR_LIGHT_THEME = "edencore-logo-escuro.png"


def is_dark(palette: QPalette) -> bool:
    """Tema escuro quando o fundo das janelas é mais escuro que o meio-termo."""
    return palette.color(QPalette.ColorRole.Window).lightness() < 128


def logo_file(dark_theme: bool) -> Path:
    """Arte clara no tema escuro, arte escura no tema claro."""
    return RESOURCES / (LOGO_FOR_DARK_THEME if dark_theme else LOGO_FOR_LIGHT_THEME)


def window_icon() -> QIcon:
    """Ícone com todos os tamanhos, para o Qt escolher o mais nítido em cada lugar."""
    icon = QIcon()
    for size in ICON_SIZES:
        path = RESOURCES / f"icone-{size}.png"
        if path.is_file():
            icon.addFile(str(path))
    return icon


class BrandHeader(QWidget):
    """Faixa no topo da janela: logo da EdenCore, uma linha fina, o símbolo e o nome EdenVirt."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.logo = QLabel()
        self.logo.setAccessibleName("Logo da EdenCore")
        self.logo.setAccessibleDescription("EdenCore")
        self.mark = QLabel()
        self.mark.setAccessibleName("Símbolo do EdenVirt")
        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.VLine)
        divider.setFrameShadow(QFrame.Shadow.Plain)
        divider.setFixedHeight(LOGO_HEIGHT - 6)
        self.title = QLabel("EdenVirt")
        font = QFont(self.title.font())
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.6)
        self.title.setFont(font)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(12)
        layout.addWidget(self.logo)
        layout.addWidget(divider)
        layout.addWidget(self.mark)
        layout.addWidget(self.title)
        layout.addStretch(1)
        self.current_file: Path | None = None
        self.reload()

    def add_action(self, action: QAction, *, primary: bool = False) -> None:
        """Botão de ação geral, à direita da faixa."""
        button = QToolButton()
        button.setDefaultAction(action)
        button.setProperty("primary", primary)
        button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.layout().addWidget(button)

    def _show(self, label: QLabel, path: Path) -> None:
        """Põe a imagem no rótulo, reduzida com suavização para a escala da tela."""
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            label.clear()
            return
        ratio = self.devicePixelRatioF()
        scaled = pixmap.scaledToHeight(
            round(LOGO_HEIGHT * ratio), Qt.TransformationMode.SmoothTransformation
        )
        scaled.setDevicePixelRatio(ratio)
        label.setPixmap(scaled)

    def reload(self) -> None:
        """Escolhe a variante do logo pelo tema atual e redesenha na escala da tela."""
        self.current_file = logo_file(is_dark(self.palette()))
        self._show(self.logo, self.current_file)
        self._show(self.mark, RESOURCES / MARK_FILE)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 - nome do Qt
        if event.type() == QEvent.Type.PaletteChange:
            self.reload()
        super().changeEvent(event)

    def showEvent(self, event: object) -> None:  # noqa: N802 - nome do Qt
        # a janela pode abrir ou ir parar numa tela com outra escala (HiDPI)
        self.reload()
        super().showEvent(event)  # type: ignore[arg-type]
