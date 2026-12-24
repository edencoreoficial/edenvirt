"""Janela "Ponte": liga a VM à rede física sem usar o terminal.

Segurança por Design
- Privilégios: a janela não tem nenhum. A alteração da rede é feita pelo
  `edenvirt-net`, chamado por `pkexec`: o sistema pede a senha de administrador a
  cada uso, e só essa tarefa roda como root.
- Arquivos sensíveis: nenhum.
- Mitigação: comando em lista (sem shell), caminho fixo do configurador, placa e MAC
  validados; o aviso de exposição na LAN aparece antes de ativar.
- Windows: a alteração é feita pelo `edenvirt-bridge.exe`, pelo UAC.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

WARNING = (
    "Em ponte, a VM aparece na sua rede como outro computador: os demais equipamentos "
    "da LAN conseguem alcançá-la. Use só em redes em que você confia. Este computador "
    "não conversa com a VM por essa rede, e o modo não funciona em Wi-Fi."
)


class BridgeDialog(QDialog):
    """Escolhe a placa e pede para ativar ou remover a ponte de uma VM."""

    ACTIVATE = 2
    REMOVE = 3

    def __init__(self, info: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        vm = info["vm"]
        self.setWindowTitle(f"Ponte da VM {vm['name']}")
        self.card = QComboBox()
        for card in info["cards"]:
            self.card.addItem(card, card)
        if vm["card"]:
            self.card.setCurrentIndex(max(self.card.findData(vm["card"]), 0))

        state = f"Ativa na placa {vm['card']}" if vm["ready"] else "Não configurada"
        form = QFormLayout()
        form.addRow("Situação", QLabel(state))
        form.addRow("Placa de rede", self.card)
        form.addRow("MAC da VM", QLabel(vm["mac"]))

        warning = QLabel(WARNING)
        warning.setWordWrap(True)

        buttons = QDialogButtonBox()
        self.activate = QPushButton("Ativar ponte")
        self.activate.setEnabled(bool(info["cards"]) and vm["mode"] == "bridge")
        self.remove = QPushButton("Remover ponte")
        self.remove.setEnabled(bool(vm["card"]))
        close = QPushButton("Fechar")
        buttons.addButton(self.activate, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton(self.remove, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton(close, QDialogButtonBox.ButtonRole.RejectRole)
        self.activate.clicked.connect(lambda: self.done(self.ACTIVATE))
        self.remove.clicked.connect(lambda: self.done(self.REMOVE))
        close.clicked.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(warning)
        if not info["cards"]:
            none = QLabel("Nenhuma placa de rede cabeada foi encontrada neste computador.")
            none.setWordWrap(True)
            layout.addWidget(none)
        layout.addWidget(buttons)


class WindowsBridgeDialog(QDialog):
    """Ponte no Windows: vale para o computador todo; um adaptador por VM ligada."""

    BUTTONS = (
        ("setup", "Configurar"),
        ("on", "Ligar"),
        ("off", "Desligar"),
        ("remove", "Remover ponte"),
    )

    def __init__(self, info: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        vm = info["vm"]
        self.verb = ""
        self.setWindowTitle("Ponte do EdenVirt")
        self.card = QComboBox()
        for name in info["cards"]:
            self.card.addItem(name, info["card_ids"].get(name, ""))
        if vm["card"]:
            self.card.setCurrentIndex(max(self.card.findText(vm["card"]), 0))
        configured = vm.get("adapters", 0)
        self.count = QSpinBox()
        self.count.setRange(1, 4)
        self.count.setValue(max(configured, 1))

        missing = bool(vm.get("missing"))
        if not configured:
            state = "Não configurada"
        elif missing:
            state = "A ponte de rede não existe mais; clique em Configurar"
        else:
            state = f"Ligada na placa {vm['card']}" if vm["ready"] else "Desligada"
        form = QFormLayout()
        form.addRow("Situação", QLabel(state))
        form.addRow("Placa de rede", self.card)
        form.addRow("VMs em ponte ao mesmo tempo", self.count)

        warning = QLabel(
            WARNING.replace("Este computador não conversa com a VM por essa rede, e o", "O")
            + " O Windows vai pedir permissão de administrador; a internet deste computador "
            "cai enquanto a ponte é montada (até um minuto). Se não voltar, o EdenVirt "
            "desfaz a ponte sozinho."
        )
        warning.setWordWrap(True)

        buttons = QDialogButtonBox()
        enabled = {
            "setup": bool(info["cards"]) and vm["mode"] == "bridge",
            "on": bool(configured) and not vm["ready"] and not missing,
            "off": bool(configured) and vm["ready"],
            "remove": bool(configured),
        }
        self.buttons: dict[str, QPushButton] = {}
        for verb, text in self.BUTTONS:
            button = QPushButton(text)
            button.setEnabled(enabled[verb])
            button.clicked.connect(lambda _checked=False, v=verb: self._choose(v))
            buttons.addButton(button, QDialogButtonBox.ButtonRole.ActionRole)
            self.buttons[verb] = button
        close = QPushButton("Fechar")
        buttons.addButton(close, QDialogButtonBox.ButtonRole.RejectRole)
        close.clicked.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(warning)
        layout.addWidget(buttons)

    def card_id(self) -> str:
        return str(self.card.currentData() or "")

    def _choose(self, verb: str) -> None:
        self.verb = verb
        self.accept()
