"""Peças visuais da janela principal: item da lista de VMs, selo de estado e detalhes.

Segurança por Design
- Privilégios: nenhum.
- Arquivos sensíveis: nenhum; só desenha o que a janela já recebeu do daemon.
- Mitigação: todo texto vindo de fora é exibido como texto puro, nunca como HTML.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QGridLayout,
    QLabel,
    QScrollArea,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .branding import is_dark
from .logic import state_label

ROW_HEIGHT = 60
_STATE_COLORS = {"running": "success", "paused": "warning", "error": "danger"}


def state_color(state: str, dark: bool) -> str:
    return theme.tokens(dark)[_STATE_COLORS.get(state, "muted")]


def state_text(state: str) -> str:
    return "erro" if state == "error" else state_label(state)


def summary(item: dict[str, Any]) -> str:
    """Segunda linha do item: sistema, memória e CPUs; no erro, o motivo."""
    if item.get("state") == "error":
        return str(item.get("error", ""))
    memory, cpus = item["memory_mb"], item["cpus"]
    size = f"{memory // 1024} GB" if memory % 1024 == 0 else f"{memory} MB"
    system = str(item["os_type"]).capitalize()
    return f"{system} · {size} · {cpus} {'CPU' if cpus == 1 else 'CPUs'}"


class VMItemDelegate(QStyledItemDelegate):
    """Uma VM por linha: ponto de estado, nome, resumo e o estado por extenso."""

    def sizeHint(  # noqa: N802 - nome do Qt
        self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> QSize:
        return QSize(240, ROW_HEIGHT)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        item = index.data(Qt.ItemDataRole.UserRole)
        if not item:
            return
        dark = is_dark(option.palette)
        colors = theme.tokens(dark)
        state = str(item.get("state", "unknown"))
        area = option.rect.adjusted(8, 3, -8, -3)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if selected or hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colors["selection" if selected else "raised"]))
            painter.drawRoundedRect(area, 8, 8)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(state_color(state, dark)))
        painter.drawEllipse(area.left() + 12, area.center().y() - 4, 9, 9)

        text = area.adjusted(32, 6, -10, -6)
        half = text.height() // 2
        top = QRect(text.left(), text.top(), text.width(), half)
        bottom = QRect(text.left(), text.top() + half, text.width(), half)

        small = QFont(option.font)
        small.setPointSizeF(option.font.pointSizeF() * 0.9)
        painter.setFont(small)
        painter.setPen(QColor(state_color(state, dark)))
        label = state_text(state)
        width = painter.fontMetrics().horizontalAdvance(label)
        painter.drawText(top, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, label)
        painter.setPen(QColor(colors["muted"]))
        elided = painter.fontMetrics().elidedText(
            summary(item), Qt.TextElideMode.ElideRight, bottom.width()
        )
        painter.drawText(bottom, Qt.AlignmentFlag.AlignVCenter, elided)

        bold = QFont(option.font)
        bold.setWeight(QFont.Weight.DemiBold)
        painter.setFont(bold)
        painter.setPen(QColor(colors["text"]))
        name = painter.fontMetrics().elidedText(
            str(item["name"]), Qt.TextElideMode.ElideRight, top.width() - width - 10
        )
        painter.drawText(top, Qt.AlignmentFlag.AlignVCenter, name)
        painter.restore()


class DetailsView(QScrollArea):
    """Mostra o texto de `logic.describe_vm` em duas colunas: rótulo e valor selecionável."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self._text = ""

    def toPlainText(self) -> str:  # noqa: N802 - mesma interface de antes
        return self._text

    def setPlainText(self, text: str) -> None:  # noqa: N802
        self._text = text
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 12, 0, 0)
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(1, 1)
        outer.addLayout(grid)
        outer.addStretch(1)
        for row, line in enumerate(text.splitlines()):
            key, separator, value = line.partition(":")
            if not separator or len(key) > 12:
                grid.addWidget(self._label(line, muted=True), row, 0, 1, 2)
                continue
            grid.addWidget(self._label(key, muted=True), row, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(self._label(value.strip()), row, 1, Qt.AlignmentFlag.AlignTop)
        self.setWidget(page)

    @staticmethod
    def _label(text: str, *, muted: bool = False) -> QLabel:
        label = QLabel()
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setText(text)
        label.setProperty("muted", muted)
        label.setWordWrap(not muted)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return label
