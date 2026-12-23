"""Diálogos: nova VM, editar VM e apagar VM."""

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
    QInputDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..core.errors import ValidationError
from ..core.validation import (
    MAX_CPUS,
    MAX_DISK_GB,
    MAX_MEMORY_MB,
    MIN_DISK_GB,
    MIN_MEMORY_MB,
    OS_TYPES,
    validate_name,
)
from ..platforms import CAP_BRIDGE, current
from .logic import validate_edit_vm, validate_new_vm

OS_LABELS = {"linux": "Linux", "windows": "Windows", "other": "Outro"}
NETWORK_LABELS = {
    "nat": "NAT (padrão)",
    "tap": "Rede de laboratório (tap)",
    "hostonly": "Só com o computador (host-only)",
    "bridge": "Ponte (a VM aparece na sua rede)",
    "none": "Nenhuma (só rede interna)",
}


def network_keys() -> list[str]:
    """Modos de rede oferecidos neste sistema (a ponte só onde já é suportada)."""
    return [key for key in NETWORK_LABELS if key != "bridge" or current().supports(CAP_BRIDGE)]


class NewVMDialog(QDialog):
    """Formulário único de criação. O botão Criar só liga com tudo válido.

    Com `current` (resposta de vm.get) vira o formulário de edição: nome, sistema e
    firmware ficam travados, o disco só aumenta e `params()` devolve só o que mudou.
    """

    def __init__(
        self,
        existing_names: set[str],
        parent: QWidget | None = None,
        taps: list[str] | None = None,
        current: dict[str, Any] | None = None,
        networks: list[str] | None = None,
        hostonly: list[str] | None = None,
    ) -> None:
        super().__init__(parent)
        self._current = current
        self._new_networks: list[str] = []
        self.setWindowTitle("Nova VM" if current is None else f"Editar VM '{current['name']}'")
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
        self.cpu_compat = QCheckBox("Compatibilidade de CPU (sem XSAVE)")
        self.cpu_compat.setToolTip(
            "Para Windows que trava no logo ao iniciar com o WHPX. Desliga o XSAVE na CPU "
            "da VM; o sistema convidado perde AVX e AVX2. Deixe desligado se a VM funciona."
        )
        self.network = QComboBox()
        for key in network_keys():
            self.network.addItem(NETWORK_LABELS[key], key)
        self.tap = QComboBox()
        self.tap.setEditable(True)
        self.tap.addItems(taps or [])
        self.tap.setCurrentIndex(0 if taps else -1)
        self.tap.lineEdit().setPlaceholderText(
            "tap do seu usuário" if taps else "nenhum tap: rode 'sudo edenvirt-net setup'"
        )
        self.tap.setEnabled(False)
        self.hostonly = QComboBox()
        if hostonly:
            for net_name in hostonly:
                self.hostonly.addItem(net_name, net_name)
        else:
            self.hostonly.addItem("nenhuma: rode 'sudo edenvirt-net hostonly create NOME'", "")
        self.hostonly.setToolTip(
            "VM e computador conversam; sem internet e sem acesso às outras máquinas da LAN."
        )
        self.hostonly.setEnabled(False)
        self.internal = QComboBox()
        self.internal.addItem("Nenhuma", "")
        for net_name in networks or []:
            self.internal.addItem(net_name, net_name)
        self.internal.setToolTip("Segunda placa: conversa só com VMs na mesma rede interna.")
        new_net = QPushButton("Nova...")
        new_net.clicked.connect(self._new_internal)
        internal_row = QHBoxLayout()
        internal_row.addWidget(self.internal, 1)
        internal_row.addWidget(new_net)

        if current is not None:
            self._load_current(current, taps or [])

        form = QFormLayout()
        form.addRow("Nome", self.name)
        form.addRow("Sistema", self.os_type)
        form.addRow("Memória", self.memory)
        form.addRow("CPUs", self.cpus)
        form.addRow("Disco", self.disk)
        form.addRow("ISO", iso_row)
        form.addRow("Firmware", self.firmware)
        form.addRow("CPU", self.cpu_compat)
        form.addRow("Rede", self.network)
        form.addRow("Tap", self.tap)
        form.addRow("Rede host-only", self.hostonly)
        form.addRow("Rede interna", internal_row)

        self.message = QLabel()
        self.message.setWordWrap(True)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok_text = "Criar" if current is None else "Salvar"
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(ok_text)
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.message)
        layout.addWidget(self.buttons)

        for widget in (self.name, self.iso, self.tap.lineEdit()):
            widget.textChanged.connect(self._revalidate)
        for spin in (self.memory, self.cpus, self.disk):
            spin.valueChanged.connect(self._revalidate)
        self.os_type.currentIndexChanged.connect(self._revalidate)
        self.cpu_compat.toggled.connect(self._revalidate)
        self.network.currentIndexChanged.connect(self._on_network)
        self.internal.currentIndexChanged.connect(self._revalidate)
        self._revalidate()

    def _load_current(self, current: dict[str, Any], taps: list[str]) -> None:
        """Preenche o formulário com a VM atual e trava o que só muda recriando."""
        self.name.setText(current["name"])
        self.name.setReadOnly(True)
        index = self.os_type.findData(current["os_type"])
        self.os_type.setCurrentIndex(max(index, 0))
        self.os_type.setEnabled(False)
        self.firmware.setCurrentIndex(0 if current["uefi"] else 1)
        self.firmware.setEnabled(False)
        self.cpu_compat.setChecked(bool(current.get("cpu_compat", False)))
        self.memory.setValue(current["memory_mb"])
        self.cpus.setValue(current["cpus"])
        size = current["disk"]["size_gb"]
        self.disk.setRange(size, MAX_DISK_GB)  # só aumenta
        self.disk.setValue(size)
        self.disk.setToolTip("O disco só pode aumentar. Para um menor, crie outra VM.")
        self.iso.setText(current.get("iso", ""))
        self.iso.setPlaceholderText("vazio = sem ISO (ejetar)")
        net = current["network"]
        if net["mode"] == "bridge" and self.network.findData("bridge") < 0:
            self.network.addItem(NETWORK_LABELS["bridge"], "bridge")  # não perde a escolha
        self.network.setCurrentIndex(max(self.network.findData(net["mode"]), 0))
        tap = net.get("tap", "")
        if tap:
            if self.tap.findText(tap) < 0:
                self.tap.addItem(tap)
            self.tap.setCurrentText(tap)
        self.tap.setEnabled(net["mode"] == "tap")
        chosen = net.get("hostonly", "")
        if chosen:
            if self.hostonly.findData(chosen) < 0:
                # a rede da VM sumiu (apagada com 'edenvirt-net hostonly delete'): mantém o nome
                # na lista, marcado, para a VM não parecer sem rede
                self.hostonly.addItem(f"{chosen} (não existe mais neste computador)", chosen)
            self.hostonly.setCurrentIndex(self.hostonly.findData(chosen))
        self.hostonly.setEnabled(net["mode"] == "hostonly")
        wanted = (current.get("internal") or {}).get("network", "")
        if wanted:
            if self.internal.findData(wanted) < 0:
                self.internal.addItem(wanted, wanted)
            self.internal.setCurrentIndex(self.internal.findData(wanted))

    def _new_internal(self) -> None:
        text, ok = QInputDialog.getText(self, "Nova rede interna", "Nome da rede:")
        if not ok:
            return
        text = text.strip()
        try:
            validate_name(text)
        except ValidationError as exc:
            self.message.setText(str(exc))
            self.message.setStyleSheet("color: #b00020;")
            return
        if self.internal.findData(text) < 0:
            self.internal.addItem(f"{text} (será criada)", text)
            self._new_networks.append(text)
        self.internal.setCurrentIndex(self.internal.findData(text))

    def new_networks(self) -> list[str]:
        """Redes criadas neste formulário que o escolhido ainda precisa registrar."""
        chosen = self.internal.currentData()
        return [name for name in self._new_networks if name == chosen]

    def _browse_iso(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Escolher ISO", os.path.expanduser("~"), "Imagens ISO (*.iso);;Todos (*)"
        )
        if path:
            self.iso.setText(path)

    def _on_network(self) -> None:
        self.tap.setEnabled(self.network.currentData() == "tap")
        self.hostonly.setEnabled(self.network.currentData() == "hostonly")
        self._revalidate()

    def _validate(self) -> tuple[dict[str, Any], dict[str, str]]:
        if self._current is not None:
            return validate_edit_vm(
                self._current,
                memory_mb=self.memory.value(),
                cpus=self.cpus.value(),
                disk_gb=self.disk.value(),
                iso=self.iso.text(),
                network_mode=self.network.currentData(),
                tap=self.tap.currentText(),
                internal=self.internal.currentData() or "",
                hostonly=self.hostonly.currentData() or "",
                cpu_compat=self.cpu_compat.isChecked(),
            )
        return validate_new_vm(
            name=self.name.text(),
            os_type=self.os_type.currentData(),
            memory_mb=self.memory.value(),
            cpus=self.cpus.value(),
            disk_gb=self.disk.value(),
            iso=self.iso.text(),
            uefi=bool(self.firmware.currentData()),
            network_mode=self.network.currentData(),
            tap=self.tap.currentText(),
            internal=self.internal.currentData() or "",
            hostonly=self.hostonly.currentData() or "",
            cpu_compat=self.cpu_compat.isChecked(),
            existing_names=self._existing,
        )

    def _revalidate(self) -> None:
        params, errors = self._validate()
        # Nome vazio ainda não é um erro para mostrar: só deixa o botão desligado.
        shown = {k: v for k, v in errors.items() if not (k == "name" and not self.name.text())}
        unchanged = self._current is not None and not params and not errors
        self.message.setText("Nenhuma alteração." if unchanged else "\n".join(shown.values()))
        self.message.setStyleSheet("color: #b00020;" if shown else "")
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(
            not errors and not unchanged
        )

    def params(self) -> dict[str, Any]:
        params, errors = self._validate()
        if errors:
            raise ValueError("formulário inválido")
        return params


class EditVMDialog(NewVMDialog):
    """Edição de uma VM parada: mesmo formulário da criação, com o que não muda travado."""

    def __init__(
        self,
        current: dict[str, Any],
        parent: QWidget | None = None,
        taps: list[str] | None = None,
        networks: list[str] | None = None,
        hostonly: list[str] | None = None,
    ) -> None:
        super().__init__(set(), parent, taps, current, networks, hostonly)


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
