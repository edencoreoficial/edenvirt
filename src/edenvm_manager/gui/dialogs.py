"""Diálogos: nova VM e apagar VM."""

from __future__ import annotations

import os
from typing import Any

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..core.validation import (
    MAX_CPUS,
    MAX_DISK_GB,
    MAX_MEMORY_MB,
    MIN_DISK_GB,
    MIN_MEMORY_MB,
    NETWORK_MODES,
    OS_TYPES,
)
from .logic import validate_new_vm

OS_LABELS = {"linux": "Linux", "windows": "Windows", "other": "Outro"}
NETWORK_LABELS = {"nat": "NAT (padrão)", "bridge": "Bridge"}


class NewVMDialog(QDialog):
    """Formulário único de criação. O botão Criar só liga com tudo válido."""

    def __init__(self, existing_names: set[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Nova VM")
        self.setMinimumWidth(460)
        self._existing = frozenset(existing_names)

        self.name = QLineEdit()
        self.name.setMaxLength(32)
        self.name.setPlaceholderText("ex.: debian-lab")
        self.os_type = QComboBox()
        for key in OS_TYPES:
            self.os_type.addItem(OS_LABELS[key], key)
        self.memory = QSpinBox()
        self.memory.setRange(MIN_MEMORY_MB, MAX_MEMORY_MB)
        self.memory.setSingleStep(256)
        self.memory.setSuffix(" MB")
        self.memory.setValue(2048)
        self.cpus = QSpinBox()
        self.cpus.setRange(1, MAX_CPUS)
        self.cpus.setValue(2)
        self.disk = QSpinBox()
        self.disk.setRange(MIN_DISK_GB, MAX_DISK_GB)
        self.disk.setSuffix(" GB")
        self.disk.setValue(20)
        self.iso = QLineEdit()
        self.iso.setPlaceholderText("opcional: instalador .iso")
        browse = QPushButton("Escolher...")
        browse.clicked.connect(self._browse_iso)
        iso_row = QHBoxLayout()
        iso_row.addWidget(self.iso)
        iso_row.addWidget(browse)
        self.firmware = QComboBox()
        self.firmware.addItem("UEFI (padrão)", True)
        self.firmware.addItem("BIOS", False)
        self.network = QComboBox()
        for key in NETWORK_MODES:
            self.network.addItem(NETWORK_LABELS[key], key)
        self.bridge = QLineEdit()
        self.bridge.setPlaceholderText("nome da bridge, ex.: br0")
        self.bridge.setEnabled(False)

        form = QFormLayout()
        form.addRow("Nome", self.name)
        form.addRow("Sistema", self.os_type)
        form.addRow("Memória", self.memory)
        form.addRow("CPUs", self.cpus)
        form.addRow("Disco", self.disk)
        form.addRow("ISO", iso_row)
        form.addRow("Firmware", self.firmware)
        form.addRow("Rede", self.network)
        form.addRow("Bridge", self.bridge)

        self.message = QLabel()
        self.message.setWordWrap(True)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Criar")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.message)
        layout.addWidget(self.buttons)

        for widget in (self.name, self.iso, self.bridge):
            widget.textChanged.connect(self._revalidate)
        for spin in (self.memory, self.cpus, self.disk):
            spin.valueChanged.connect(self._revalidate)
        self.os_type.currentIndexChanged.connect(self._revalidate)
        self.network.currentIndexChanged.connect(self._on_network)
        self._revalidate()

    def _browse_iso(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Escolher ISO", os.path.expanduser("~"), "Imagens ISO (*.iso);;Todos (*)"
        )
        if path:
            self.iso.setText(path)

    def _on_network(self) -> None:
        self.bridge.setEnabled(self.network.currentData() == "bridge")
        self._revalidate()

    def _validate(self) -> tuple[dict[str, Any], dict[str, str]]:
        return validate_new_vm(
            name=self.name.text(),
            os_type=self.os_type.currentData(),
            memory_mb=self.memory.value(),
            cpus=self.cpus.value(),
            disk_gb=self.disk.value(),
            iso=self.iso.text(),
            uefi=bool(self.firmware.currentData()),
            network_mode=self.network.currentData(),
            bridge=self.bridge.text(),
            existing_names=self._existing,
        )

    def _revalidate(self) -> None:
        _, errors = self._validate()
        # Nome vazio ainda não é um erro para mostrar: só deixa o botão desligado.
        shown = {k: v for k, v in errors.items() if not (k == "name" and not self.name.text())}
        self.message.setText("\n".join(shown.values()))
        self.message.setStyleSheet("color: #b00020;" if shown else "")
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(not errors)

    def params(self) -> dict[str, Any]:
        params, errors = self._validate()
        if errors:
            raise ValueError("formulário inválido")
        return params


class DeleteDialog(QDialog):
    """Confirma a exclusão. Apagar o disco exige digitar o nome da VM."""

    def __init__(self, vm_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Apagar VM")
        self._vm_name = vm_name
        self.also_disk = QCheckBox("Apagar também o disco (sem volta)")
        self.confirm = QLineEdit()
        self.confirm.setPlaceholderText(f"digite {vm_name} para confirmar")
        self.confirm.setVisible(False)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Apagar")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(f"Apagar a VM '{vm_name}'?\nPor padrão o disco é mantido no computador.")
        )
        layout.addWidget(self.also_disk)
        layout.addWidget(self.confirm)
        layout.addWidget(self.buttons)
        self.also_disk.toggled.connect(self._update)
        self.confirm.textChanged.connect(self._update)
        self._update()

    def _update(self) -> None:
        wants_disk = self.also_disk.isChecked()
        self.confirm.setVisible(wants_disk)
        ok = not wants_disk or self.confirm.text().strip() == self._vm_name
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(ok)

    def delete_disk(self) -> bool:
        return self.also_disk.isChecked()
