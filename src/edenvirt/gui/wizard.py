"""Assistente "Nova VM": passo a passo com sugestões por tipo de sistema.

Segurança por Design
- Privilégios: nenhum. Só monta os parâmetros de `vm.create` (e das redes internas novas).
- Arquivos sensíveis: nenhum acessado. A ISO escolhida só é conferida (existe e é arquivo).
- Mitigação: as sugestões são só preenchimento, tudo continua editável. Cada passo usa a
  mesma validação do formulário (`validate_new_vm`) e o daemon valida de novo ao criar,
  então a GUI nunca é a única barreira. Avisos de memória e CPU não bloqueiam: o limite
  é do usuário.
"""

from __future__ import annotations

import os
from typing import Any

from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
    QWizard,
    QWizardPage,
)

from ..core.errors import ValidationError
from ..core.validation import (
    MAX_CPUS,
    MAX_DISK_GB,
    MAX_MEMORY_MB,
    MIN_DISK_GB,
    MIN_MEMORY_MB,
    validate_name,
)
from .dialogs import NETWORK_LABELS
from .logic import (
    DEFAULT_PROFILE,
    PROFILE_BY_KEY,
    PROFILES,
    host_resources,
    resource_warnings,
    suggested_resources,
    validate_new_vm,
)

_ERROR_STYLE = "color: #b00020;"
_WARN_STYLE = "color: #8a5a00;"


def _show(label: QLabel, lines: list[str], style: str) -> None:
    label.setText("\n".join(lines))
    label.setStyleSheet(style if lines else "")


class _ProfilePage(QWizardPage):
    def __init__(self) -> None:
        super().__init__()
        self.setTitle("Tipo de sistema")
        self.setSubTitle(
            "Escolha o que vai instalar. Isso só define sugestões; você ajusta depois."
        )
        self.group = QButtonGroup(self)
        layout = QVBoxLayout(self)
        self.radios: dict[str, QRadioButton] = {}
        for profile in PROFILES:
            radio = QRadioButton(profile.label)
            radio.setChecked(profile.key == DEFAULT_PROFILE)
            self.group.addButton(radio)
            self.radios[profile.key] = radio
            note = QLabel(profile.description)
            note.setWordWrap(True)
            note.setContentsMargins(24, 0, 0, 8)
            layout.addWidget(radio)
            layout.addWidget(note)
        layout.addStretch(1)

    def key(self) -> str:
        for key, radio in self.radios.items():
            if radio.isChecked():
                return key
        return DEFAULT_PROFILE


class _NamePage(QWizardPage):
    def __init__(self, wizard: NewVMWizard) -> None:
        super().__init__()
        self._wizard = wizard
        self.setTitle("Nome e instalador")
        self.setSubTitle("A ISO é opcional: dá para escolher depois, em Editar.")
        self.name = QLineEdit()
        self.name.setMaxLength(32)
        self.name.setPlaceholderText("ex.: debian-lab")
        self.iso = QLineEdit()
        self.iso.setPlaceholderText("opcional: instalador .iso")
        browse = QPushButton("Escolher...")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.iso)
        row.addWidget(browse)
        self.message = QLabel()
        self.message.setWordWrap(True)
        form = QFormLayout()
        form.addRow("Nome", self.name)
        form.addRow("ISO", row)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.message)
        self.name.textChanged.connect(self._changed)
        self.iso.textChanged.connect(self._changed)

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Escolher ISO", os.path.expanduser("~"), "Imagens ISO (*.iso);;Todos (*)"
        )
        if path:
            self.iso.setText(path)

    def _errors(self) -> dict[str, str]:
        _params, errors = self._wizard.validate()
        return {k: v for k, v in errors.items() if k in ("name", "iso")}

    def _changed(self) -> None:
        errors = self._errors()
        # Nome vazio ainda não é erro para mostrar: só deixa o botão desligado.
        shown = [v for k, v in errors.items() if not (k == "name" and not self.name.text())]
        _show(self.message, shown, _ERROR_STYLE)
        self.completeChanged.emit()

    def isComplete(self) -> bool:
        return bool(self.name.text().strip()) and not self._errors()


class _ResourcesPage(QWizardPage):
    def __init__(self, wizard: NewVMWizard) -> None:
        super().__init__()
        self._wizard = wizard
        self._applied = ""
        self._host_memory, self._host_cpus = host_resources()
        self.setTitle("Recursos")
        self.setSubTitle("Sugestão para o tipo escolhido e para este computador. Mude se precisar.")
        self.memory = QSpinBox()
        self.memory.setRange(MIN_MEMORY_MB, MAX_MEMORY_MB)
        self.memory.setSingleStep(256)
        self.memory.setSuffix(" MB")
        self.cpus = QSpinBox()
        self.cpus.setRange(1, MAX_CPUS)
        self.disk = QSpinBox()
        self.disk.setRange(MIN_DISK_GB, MAX_DISK_GB)
        self.disk.setSuffix(" GB")
        self.disk.setToolTip("O disco só cresce quando a VM usa; o tamanho é o limite.")
        self.host_info = QLabel()
        self.warnings = QLabel()
        self.warnings.setWordWrap(True)
        form = QFormLayout()
        form.addRow("Memória", self.memory)
        form.addRow("CPUs", self.cpus)
        form.addRow("Disco", self.disk)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.host_info)
        layout.addWidget(self.warnings)
        if self._host_memory:
            self.host_info.setText(
                f"Este computador tem {self._host_memory} MB de memória e {self._host_cpus} CPUs."
            )
        for spin in (self.memory, self.cpus, self.disk):
            spin.valueChanged.connect(self._changed)

    def initializePage(self) -> None:
        key = self._wizard.profile_key()
        if key != self._applied:  # voltar e avançar sem trocar o tipo não perde o que você mudou
            memory, cpus, disk_gb = suggested_resources(
                PROFILE_BY_KEY[key], self._host_memory, self._host_cpus
            )
            self.memory.setValue(memory)
            self.cpus.setValue(cpus)
            self.disk.setValue(disk_gb)
            self._applied = key
        self._changed()

    def _changed(self) -> None:
        lines = resource_warnings(
            self.memory.value(), self.cpus.value(), self._host_memory, self._host_cpus
        )
        _show(self.warnings, lines, _WARN_STYLE)
        self.completeChanged.emit()


class _NetworkPage(QWizardPage):
    def __init__(
        self,
        wizard: NewVMWizard,
        taps: list[str],
        networks: list[str],
        hostonly: list[str],
    ) -> None:
        super().__init__()
        self._wizard = wizard
        self._new_networks: list[str] = []
        self.setTitle("Rede")
        self.setSubTitle("NAT dá internet à VM sem configurar nada e sem root. Serve à maioria.")
        self.advanced = QCheckBox(
            "Opções avançadas (rede só com o computador, laboratório, rede interna, BIOS, "
            "compatibilidade de CPU)"
        )
        self.network = QComboBox()
        for key in NETWORK_LABELS:
            self.network.addItem(NETWORK_LABELS[key], key)
        self.tap = QComboBox()
        self.tap.setEditable(True)
        self.tap.addItems(taps)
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
        for net_name in networks:
            self.internal.addItem(net_name, net_name)
        self.internal.setToolTip("Segunda placa: conversa só com VMs na mesma rede interna.")
        new_net = QPushButton("Nova...")
        new_net.clicked.connect(self._new_internal)
        internal_row = QHBoxLayout()
        internal_row.addWidget(self.internal, 1)
        internal_row.addWidget(new_net)
        self.firmware = QComboBox()
        self.firmware.addItem("UEFI (padrão)", True)
        self.firmware.addItem("BIOS", False)
        self.cpu_compat = QCheckBox("Compatibilidade de CPU (sem XSAVE)")
        self.cpu_compat.setToolTip(
            "Para Windows que trava no logo ao iniciar com o WHPX. Desliga o XSAVE na CPU "
            "da VM; o sistema convidado perde AVX e AVX2. Deixe desligado se a VM funciona."
        )

        self.box = QWidget()
        form = QFormLayout(self.box)
        form.addRow("Rede", self.network)
        form.addRow("Tap", self.tap)
        form.addRow("Rede host-only", self.hostonly)
        form.addRow("Rede interna", internal_row)
        form.addRow("Firmware", self.firmware)
        form.addRow("CPU", self.cpu_compat)
        self.box.setVisible(False)
        self.message = QLabel()
        self.message.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.addWidget(self.advanced)
        layout.addWidget(self.box)
        layout.addWidget(self.message)
        layout.addStretch(1)

        self.advanced.toggled.connect(self._toggle)
        self.network.currentIndexChanged.connect(self._on_network)
        self.tap.lineEdit().textChanged.connect(self._changed)
        self.hostonly.currentIndexChanged.connect(self._changed)
        self.internal.currentIndexChanged.connect(self._changed)
        self.cpu_compat.toggled.connect(self._changed)

    def _toggle(self, on: bool) -> None:
        self.box.setVisible(on)
        if not on:  # fechar as opções volta ao padrão seguro e simples
            self.network.setCurrentIndex(self.network.findData("nat"))
            self.internal.setCurrentIndex(0)
            self.firmware.setCurrentIndex(0)
            self.cpu_compat.setChecked(False)
        self._changed()

    def _on_network(self) -> None:
        self.tap.setEnabled(self.network.currentData() == "tap")
        self.hostonly.setEnabled(self.network.currentData() == "hostonly")
        self._changed()

    def _new_internal(self) -> None:
        text, ok = QInputDialog.getText(self, "Nova rede interna", "Nome da rede:")
        if not ok:
            return
        text = text.strip()
        try:
            validate_name(text)
        except ValidationError as exc:
            _show(self.message, [str(exc)], _ERROR_STYLE)
            return
        if self.internal.findData(text) < 0:
            self.internal.addItem(f"{text} (será criada)", text)
            self._new_networks.append(text)
        self.internal.setCurrentIndex(self.internal.findData(text))

    def new_networks(self) -> list[str]:
        chosen = self.internal.currentData()
        return [name for name in self._new_networks if name == chosen]

    def _errors(self) -> dict[str, str]:
        _params, errors = self._wizard.validate()
        return {
            k: v for k, v in errors.items() if k in ("network_mode", "tap", "hostonly", "internal")
        }

    def _changed(self) -> None:
        _show(self.message, list(self._errors().values()), _ERROR_STYLE)
        self.completeChanged.emit()

    def isComplete(self) -> bool:
        return not self._errors()


class _SummaryPage(QWizardPage):
    def __init__(self, wizard: NewVMWizard) -> None:
        super().__init__()
        self._wizard = wizard
        self.setTitle("Resumo")
        self.setSubTitle("Confira antes de criar. O disco só nasce na primeira vez que a VM ligar.")
        self.setFinalPage(True)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.start = QCheckBox("Ligar a VM logo depois de criar")
        layout = QVBoxLayout(self)
        layout.addWidget(self.text)
        layout.addWidget(self.start)
        layout.addStretch(1)

    def initializePage(self) -> None:
        params, errors = self._wizard.validate()
        if errors:
            _show(self.text, list(errors.values()), _ERROR_STYLE)
            self.completeChanged.emit()
            return
        profile = PROFILE_BY_KEY[self._wizard.profile_key()]
        net = NETWORK_LABELS[params["network_mode"]]
        if params.get("tap") or params.get("hostonly"):
            net += f" ({params.get('tap') or params['hostonly']})"
        lines = [
            f"Nome: {params['name']}",
            f"Tipo: {profile.label}",
            f"Memória: {params['memory_mb']} MB, CPUs: {params['cpus']}, "
            f"disco: {params['disk_gb']} GB",
            f"Firmware: {'UEFI' if params['uefi'] else 'BIOS'}",
            *(["CPU: modo de compatibilidade (sem XSAVE)"] if params.get("cpu_compat") else []),
            f"Rede: {net}",
            f"Rede interna: {params.get('internal') or 'nenhuma'}",
            f"ISO: {params.get('iso') or 'nenhuma (escolha depois em Editar)'}",
        ]
        self.text.setStyleSheet("")
        self.text.setText("\n".join(lines))
        self.completeChanged.emit()

    def isComplete(self) -> bool:
        return not self._wizard.validate()[1]


class NewVMWizard(QWizard):
    """Cinco passos: tipo, nome e ISO, recursos, rede e resumo."""

    def __init__(
        self,
        existing_names: set[str],
        parent: QWidget | None = None,
        taps: list[str] | None = None,
        networks: list[str] | None = None,
        hostonly: list[str] | None = None,
    ) -> None:
        super().__init__(parent)
        self._existing = frozenset(existing_names)
        self.setWindowTitle("Nova VM")
        self.setMinimumWidth(520)
        # Estilo clássico em todos os sistemas: o padrão do Windows (Aero) pinta a página de branco
        # fixo e, com o tema escuro do sistema, o texto claro some sobre o fundo claro. O clássico
        # segue a paleta da aplicação e é o que o Linux já usa.
        self.setWizardStyle(QWizard.WizardStyle.ClassicStyle)
        self.setOption(QWizard.WizardOption.NoBackButtonOnStartPage)
        self.profile_page = _ProfilePage()
        self.name_page = _NamePage(self)
        self.resources_page = _ResourcesPage(self)
        self.network_page = _NetworkPage(self, taps or [], networks or [], hostonly or [])
        self.summary_page = _SummaryPage(self)
        for page in (
            self.profile_page,
            self.name_page,
            self.resources_page,
            self.network_page,
            self.summary_page,
        ):
            self.addPage(page)
        self.setButtonText(QWizard.WizardButton.NextButton, "Avançar")
        self.setButtonText(QWizard.WizardButton.BackButton, "Voltar")
        self.setButtonText(QWizard.WizardButton.FinishButton, "Criar")
        self.setButtonText(QWizard.WizardButton.CancelButton, "Cancelar")

    def profile_key(self) -> str:
        return self.profile_page.key()

    def validate(self) -> tuple[dict[str, Any], dict[str, str]]:
        profile = PROFILE_BY_KEY[self.profile_key()]
        net = self.network_page
        return validate_new_vm(
            name=self.name_page.name.text(),
            os_type=profile.os_type,
            memory_mb=self.resources_page.memory.value(),
            cpus=self.resources_page.cpus.value(),
            disk_gb=self.resources_page.disk.value(),
            iso=self.name_page.iso.text(),
            uefi=bool(net.firmware.currentData()),
            network_mode=net.network.currentData(),
            tap=net.tap.currentText(),
            internal=net.internal.currentData() or "",
            hostonly=net.hostonly.currentData() or "",
            cpu_compat=net.cpu_compat.isChecked(),
            existing_names=self._existing,
        )

    def params(self) -> dict[str, Any]:
        params, errors = self.validate()
        if errors:
            raise ValueError("formulário inválido")
        return params

    def new_networks(self) -> list[str]:
        return self.network_page.new_networks()

    def start_after(self) -> bool:
        return self.summary_page.start.isChecked()
