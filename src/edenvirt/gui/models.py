"""Modelo da tabela de VMs. Sem acesso a rede ou disco."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QObject, QPersistentModelIndex, Qt

from .logic import state_label

HEADERS = ("Nome", "Sistema", "Memória", "CPUs", "Estado")
_Index = QModelIndex | QPersistentModelIndex


class VMListModel(QAbstractTableModel):
    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._items: list[dict[str, Any]] = []

    def rowCount(self, parent: _Index = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self._items)

    def columnCount(self, parent: _Index = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(HEADERS)

    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return HEADERS[section]
        return None

    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        item = self._items[index.row()]
        if role == Qt.ItemDataRole.UserRole:
            return item
        if role == Qt.ItemDataRole.AccessibleTextRole:
            state = "erro" if item.get("state") == "error" else state_label(item["state"])
            return f"{item['name']}, {state}"
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        column = index.column()
        if item.get("state") == "error":
            if column == 0:
                return item["name"]
            return f"erro: {item.get('error', '')}" if column == 4 else "-"
        return (
            item["name"],
            item["os_type"],
            f"{item['memory_mb']} MB",
            str(item["cpus"]),
            state_label(item["state"]),
        )[column]

    def set_items(self, items: list[dict[str, Any]]) -> None:
        """Atualiza a lista. Se os nomes não mudaram, só repinta (mantém a seleção)."""
        if [i["name"] for i in items] == [i["name"] for i in self._items]:
            self._items = list(items)
            if self._items:
                self.dataChanged.emit(
                    self.index(0, 0), self.index(len(self._items) - 1, len(HEADERS) - 1)
                )
            return
        self.beginResetModel()
        self._items = list(items)
        self.endResetModel()

    def name_at(self, row: int) -> str | None:
        return self._items[row]["name"] if 0 <= row < len(self._items) else None

    def state_of(self, name: str) -> str | None:
        for item in self._items:
            if item["name"] == name:
                return str(item.get("state", "unknown"))
        return None

    def row_of(self, name: str) -> int:
        for row, item in enumerate(self._items):
            if item["name"] == name:
                return row
        return -1

    def names(self) -> set[str]:
        return {i["name"] for i in self._items}
