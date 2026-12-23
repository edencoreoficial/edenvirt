"""Janela principal: lista de VMs, ações, detalhes e snapshots.

Segurança por Design
- Privilégios: nenhum. Toda operação passa pelo daemon do usuário (mesma API da CLI).
- Arquivos sensíveis: nenhum acessado diretamente.
- Mitigação: a GUI não repete a regra de negócio; as ações liberadas seguem o estado
  informado pelo daemon e o daemon valida tudo de novo. Apagar disco exige digitar o
  nome da VM. O remote-viewer é aberto sem shell, com o caminho do socket conferido
  em `logic.spice_uri`.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QItemSelectionModel, Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QFontDatabase
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableView,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..core.errors import EdenVirtError
from ..platforms import CAP_BRIDGE, current
from .backend import Backend
from .branding import BrandHeader, window_icon
from .bridge_dialog import BridgeDialog, WindowsBridgeDialog
from .dialogs import DeleteDialog, EditVMDialog
from .logic import (
    WINDOWS_BRIDGE_DONE,
    available_actions,
    bridge_command,
    daemon_summary,
    default_snapshot_name,
    describe_vm,
    disk_grow_question,
    ensure_evm_suffix,
    format_created,
    open_network_connections,
    run_bridge_command,
    run_windows_bridge,
    serial_socket_path,
    stop_error_hint,
    validate_rename,
    validate_snapshot,
    viewer_command,
    windows_bridge_arguments,
)
from .models import VMListModel
from .serial_console import SerialConsoleWindow
from .wizard import NewVMWizard

REFRESH_MS = 3000
COPY_TIMEOUT = 6 * 3600.0  # exportar e importar copiam o disco inteiro
STOP_TIMEOUT = 30.0
SNAPSHOT_HINT = "Desligue a VM para criar, restaurar ou apagar snapshots."


def _launch(cmd: list[str]) -> subprocess.Popen[bytes]:
    return current().spawn_detached(cmd)


class MainWindow(QMainWindow):
    def __init__(
        self,
        backend: Backend,
        *,
        launcher: Callable[[list[str]], Any] = _launch,
        refresh_ms: int = REFRESH_MS,
    ) -> None:
        super().__init__()
        self.setWindowTitle("EdenVirt")
        self.setWindowIcon(window_icon())
        self.resize(980, 640)
        self.backend = backend
        self._launcher = launcher
        self._viewers: list[Any] = []
        self._serial_windows: dict[str, SerialConsoleWindow] = {}
        self._busy: set[str] = set()
        # True do clique em Nova VM ou Editar até o formulário fechar: sem isto, cada clique
        # durante a leitura de taps e redes abria mais um formulário por cima do anterior.
        self._form_pending = False
        self._current: str | None = None
        self._current_state: str | None = None
        self._resetting = False
        self._refreshing = False
        self._starting = False
        self._ready = False
        self._daemon_text = ""

        self.model = VMListModel(self)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        self.table.selectionModel().selectionChanged.connect(self._on_selection)

        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.details.setPlainText("Selecione uma VM.")
        self.snapshot_list = QListWidget()
        self.btn_snap_create = QPushButton("Criar")
        self.btn_snap_apply = QPushButton("Restaurar")
        self.btn_snap_delete = QPushButton("Apagar")
        self.btn_snap_create.clicked.connect(self._snapshot_create)
        self.btn_snap_apply.clicked.connect(self._snapshot_apply)
        self.btn_snap_delete.clicked.connect(self._snapshot_delete)
        self.snapshot_list.itemSelectionChanged.connect(self._update_actions)

        snap_buttons = QHBoxLayout()
        for button in (self.btn_snap_create, self.btn_snap_apply, self.btn_snap_delete):
            snap_buttons.addWidget(button)
        snap_buttons.addStretch(1)
        snap_page = QWidget()
        snap_layout = QVBoxLayout(snap_page)
        snap_layout.addWidget(self.snapshot_list)
        snap_layout.addLayout(snap_buttons)

        self.tabs = QTabWidget()
        self.tabs.addTab(self.details, "Detalhes")
        self.tabs.addTab(snap_page, "Snapshots")

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.table)
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        self.setCentralWidget(splitter)
        self.brand = BrandHeader()
        self.setMenuWidget(self.brand)  # faixa no topo, acima da barra de ações

        self.act: dict[str, QAction] = {}
        toolbar = QToolBar("Ações")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)
        self._add_action(toolbar, "new", "Nova VM", self._new_vm)
        self._add_action(toolbar, "import", "Importar", self._import_vm)
        toolbar.addSeparator()
        self._add_action(toolbar, "start", "Iniciar", self._start_vm)
        self._add_action(toolbar, "stop", "Desligar", self._stop_vm)
        self._add_action(toolbar, "force", "Forçar desligamento", self._force_vm)
        self._add_action(toolbar, "pause", "Pausar", self._pause_vm)
        self._add_action(toolbar, "resume", "Retomar", self._resume_vm)
        toolbar.addSeparator()
        self._add_action(toolbar, "show", "Mostrar", self._show_vm)
        self._add_action(toolbar, "serial", "Console serial", self._serial_vm)
        self._add_action(toolbar, "edit", "Editar", self._edit_vm)
        if current().supports(CAP_BRIDGE) or current().name == "windows":
            self._add_action(toolbar, "bridge", "Ponte", self._bridge_vm)
        self._add_action(toolbar, "rename", "Renomear", self._rename_vm)
        self._add_action(toolbar, "export", "Exportar", self._export_vm)
        self._add_action(toolbar, "delete", "Apagar", self._delete_vm)
        self._update_actions()

        self.timer = QTimer(self)
        self.timer.setInterval(refresh_ms)
        self.timer.timeout.connect(self._tick)

    # -- avisos (métodos próprios para os testes poderem trocar) --------------
    def _warn(self, text: str) -> None:
        QMessageBox.warning(self, "EdenVirt", text)

    def _confirm(self, text: str) -> bool:
        box = QMessageBox(QMessageBox.Icon.Question, "EdenVirt", text, parent=self)
        yes = box.addButton("Sim", QMessageBox.ButtonRole.YesRole)
        no = box.addButton("Não", QMessageBox.ButtonRole.NoRole)
        box.setDefaultButton(no)  # Enter sem querer não confirma uma ação irreversível
        box.setEscapeButton(no)
        box.exec()
        return box.clickedButton() is yes

    def _ask_text(self, title: str, label: str, default: str) -> str | None:
        value, ok = QInputDialog.getText(self, title, label, text=default)
        return value if ok else None

    # -- ciclo de vida -------------------------------------------------------
    def begin(self) -> None:
        """Liga o daemon e começa a atualizar a lista."""
        self.timer.start()
        self._tick()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 - nome do Qt
        self.timer.stop()
        for window in list(self._serial_windows.values()):
            window.close()
        self.backend.shutdown()
        super().closeEvent(event)

    def _tick(self) -> None:
        self._viewers = [p for p in self._viewers if p.poll() is None]
        if not self._ready:
            self._start_daemon()
        else:
            self.refresh()

    def _start_daemon(self) -> None:
        if self._starting:
            return
        self._starting = True
        self.statusBar().showMessage("Conectando ao daemon edenvirtd...")

        def ok(info: dict[str, Any]) -> None:
            self._starting = False
            self._ready = True
            self._daemon_text = daemon_summary(info, __version__)
            self.statusBar().showMessage(self._daemon_text)
            self.refresh()

        def fail(_code: str, message: str) -> None:
            self._starting = False
            self.statusBar().showMessage(f"Daemon indisponível: {message}")

        self.backend.start(ok, fail)

    def refresh(self) -> None:
        if self._refreshing:
            return
        self._refreshing = True
        self.backend.call("vm.list", None, self._on_list, self._on_refresh_error)

    def _on_refresh_error(self, _code: str, message: str) -> None:
        self._refreshing = False
        self._ready = False
        self.statusBar().showMessage(f"Daemon indisponível: {message}")

    def _on_list(self, items: list[dict[str, Any]]) -> None:
        self._refreshing = False
        if self._daemon_text and self.statusBar().currentMessage().startswith("Daemon"):
            self.statusBar().showMessage(self._daemon_text)
        self._resetting = True
        try:
            self.model.set_items(items)
            if self._current is not None:
                row = self.model.row_of(self._current)
                if row < 0:
                    self._current = None
                    self._current_state = None
                    self._clear_panels()
                else:
                    index = self.model.index(row, 0)
                    self.table.selectionModel().select(
                        index,
                        QItemSelectionModel.SelectionFlag.ClearAndSelect
                        | QItemSelectionModel.SelectionFlag.Rows,
                    )
        finally:
            self._resetting = False
        if self._current is not None:
            state = self.model.state_of(self._current)
            if state != self._current_state:
                self._current_state = state
                self._load_panels(self._current)
        self._update_actions()

    # -- seleção e painéis -----------------------------------------------------
    def _on_selection(self) -> None:
        if self._resetting:
            return
        rows = self.table.selectionModel().selectedRows()
        name = self.model.name_at(rows[0].row()) if rows else None
        if name == self._current:
            return
        self._current = name
        self._current_state = self.model.state_of(name) if name else None
        if name is None:
            self._clear_panels()
        else:
            self._load_panels(name)
        self._update_actions()

    def _clear_panels(self) -> None:
        self.details.setPlainText("Selecione uma VM.")
        self.snapshot_list.clear()

    def _load_panels(self, name: str) -> None:
        def show_details(info: dict[str, Any]) -> None:
            if self._current == name:
                self.details.setPlainText(describe_vm(info))

        def fail(_code: str, message: str) -> None:
            if self._current == name:
                self.details.setPlainText(f"Não foi possível ler a VM: {message}")

        self.backend.call("vm.get", {"name": name}, show_details, fail)
        self._load_snapshots(name)

    def _load_snapshots(self, name: str) -> None:
        self.snapshot_list.clear()
        if self.model.state_of(name) != "stopped":
            item = QListWidgetItem(SNAPSHOT_HINT)
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.snapshot_list.addItem(item)
            return

        def show(items: list[dict[str, Any]]) -> None:
            if self._current != name:
                return
            self.snapshot_list.clear()
            if not items:
                empty = QListWidgetItem("Nenhum snapshot.")
                empty.setFlags(Qt.ItemFlag.NoItemFlags)
                self.snapshot_list.addItem(empty)
            for snap in items:
                row = QListWidgetItem(f"{snap['name']}    ({format_created(snap['created_at'])})")
                row.setData(Qt.ItemDataRole.UserRole, snap["name"])
                self.snapshot_list.addItem(row)
            self._update_actions()

        def fail(_code: str, message: str) -> None:
            if self._current == name:
                self.snapshot_list.clear()
                self.snapshot_list.addItem(QListWidgetItem(f"Erro: {message}"))

        self.backend.call("snapshot.list", {"name": name}, show, fail)

    def _selected_snapshot(self) -> str | None:
        items = self.snapshot_list.selectedItems()
        if not items:
            return None
        value = items[0].data(Qt.ItemDataRole.UserRole)
        return str(value) if value else None

    # -- ações -----------------------------------------------------------------
    def _add_action(self, toolbar: QToolBar, key: str, text: str, slot: Callable[[], None]) -> None:
        action = QAction(text, self)
        action.triggered.connect(slot)
        toolbar.addAction(action)
        self.act[key] = action

    def _update_actions(self) -> None:
        name = self._current
        state = self.model.state_of(name) if name else None
        allowed = available_actions(state or "unknown", busy=name in self._busy)
        for key, action in self.act.items():
            if key == "bridge":
                supported = current().supports(CAP_BRIDGE)
                action.setEnabled(supported and bool(name) and name not in self._busy)
                if not supported:
                    action.setToolTip(
                        "A ponte precisa do EdenVirt instalado para todos os usuários. "
                        "Desinstale e instale de novo escolhendo essa opção."
                    )
            else:
                action.setEnabled(key in ("new", "import") or key in allowed)
        can_snap = "snapshots" in allowed
        has_item = can_snap and self._selected_snapshot() is not None
        self.btn_snap_create.setEnabled(can_snap)
        self.btn_snap_apply.setEnabled(has_item)
        self.btn_snap_delete.setEnabled(has_item)

    def _run(
        self,
        name: str,
        method: str,
        params: dict[str, Any],
        done_text: str,
        *,
        timeout: float | None = None,
        decorate_error: Callable[[str, str], str] | None = None,
        on_success: Callable[[], None] | None = None,
    ) -> None:
        self._busy.add(name)
        self._update_actions()

        def ok(result: Any) -> None:
            self._busy.discard(name)
            self._update_actions()
            self.statusBar().showMessage(done_text, 6000)
            if on_success is not None:
                on_success()
            if isinstance(result, dict) and result.get("warnings"):
                self._warn("\n\n".join(result["warnings"]))
            self._refreshing = False
            self.refresh()
            if self._current == name:
                self._load_panels(name)

        def fail(code: str, message: str) -> None:
            self._busy.discard(name)
            self._update_actions()
            self._warn(decorate_error(code, message) if decorate_error else message)
            self._refreshing = False
            self.refresh()

        self.backend.call(method, params, ok, fail, timeout=timeout)

    def _fetch_choices(self, then: Callable[[list[str], list[str], list[str]], None]) -> None:
        """Lê taps, redes internas e redes host-only do usuário (sem travar a janela)."""

        def got_taps(result: Any) -> None:
            self._fetch_networks([item["name"] for item in result], then)

        def no_taps(_code: str, _message: str) -> None:
            self._fetch_networks([], then)

        self.backend.call("net.list", {}, got_taps, no_taps)

    def _fetch_networks(
        self, taps: list[str], then: Callable[[list[str], list[str], list[str]], None]
    ) -> None:
        def got(result: Any) -> None:
            self._fetch_hostonly(taps, [item["name"] for item in result], then)

        def none(_code: str, _message: str) -> None:
            self._fetch_hostonly(taps, [], then)

        self.backend.call("network.list", {}, got, none)

    def _fetch_hostonly(
        self,
        taps: list[str],
        networks: list[str],
        then: Callable[[list[str], list[str], list[str]], None],
    ) -> None:
        def got(result: Any) -> None:
            then(taps, networks, [item["name"] for item in result])

        def none(_code: str, _message: str) -> None:
            then(taps, networks, [])

        self.backend.call("net.hostonly", {}, got, none)

    def _create_networks(self, names: list[str], then: Callable[[], None]) -> None:
        """Cria, em sequência, as redes novas escolhidas no formulário e segue."""
        if not names:
            then()
            return

        def ok(_result: Any) -> None:
            self._create_networks(names[1:], then)

        def fail(_code: str, message: str) -> None:
            self._warn(f"Não foi possível criar a rede interna '{names[0]}': {message}")

        self.backend.call("network.create", {"name": names[0]}, ok, fail)

    def _begin_form(self) -> bool:
        """Reserva o direito de abrir um formulário; False se já há um a caminho ou aberto."""
        if self._form_pending:
            return False
        self._form_pending = True
        return True

    def _new_vm(self) -> None:
        if not self._begin_form():
            return
        self._fetch_choices(self._open_new_vm)

    def _open_new_vm(self, taps: list[str], networks: list[str], hostonly: list[str]) -> None:
        try:
            wizard = NewVMWizard(self.model.names(), self, taps, networks, hostonly)
            accepted = wizard.exec() == NewVMWizard.DialogCode.Accepted
        finally:
            self._form_pending = False
        if not accepted:
            return
        params = wizard.params()
        name = params["name"]
        start_after = wizard.start_after()

        def created() -> None:
            def start() -> None:
                if start_after:
                    self._run(name, "vm.start", {"name": name}, f"VM '{name}' iniciada.")

            if params.get("network_mode") == "bridge":
                self._bridge_setup(name, only_if_needed=True, then=start)
            else:
                start()

        self._create_networks(
            wizard.new_networks(),
            lambda: self._run(
                name, "vm.create", params, f"VM '{name}' criada.", on_success=created
            ),
        )

    def _edit_vm(self) -> None:
        """Lê a VM, os taps e as redes e só então abre o formulário (sem travar a janela)."""
        name = self._current
        if not name or not self._begin_form():
            return

        def got_info(info: dict[str, Any]) -> None:
            self._fetch_choices(
                lambda taps, networks, hostonly: self._open_edit_vm(info, taps, networks, hostonly)
            )

        def fail(_code: str, message: str) -> None:
            self._form_pending = False
            self._warn(f"Não foi possível ler a VM: {message}")

        self.backend.call("vm.get", {"name": name}, got_info, fail)

    def _open_edit_vm(
        self, info: dict[str, Any], taps: list[str], networks: list[str], hostonly: list[str]
    ) -> None:
        try:
            dialog = EditVMDialog(info, self, taps, networks, hostonly)
            accepted = dialog.exec() == EditVMDialog.DialogCode.Accepted
        finally:
            self._form_pending = False
        if not accepted:
            return
        changes = dialog.params()
        name = info["name"]
        new_size = changes.get("disk_gb")
        if new_size is not None and not self._confirm(
            disk_grow_question(name, info["disk"]["size_gb"], new_size)
        ):
            return

        def updated() -> None:
            if changes.get("network_mode") == "bridge":
                self._bridge_setup(name, only_if_needed=True)

        self._create_networks(
            dialog.new_networks(),
            lambda: self._run(
                name,
                "vm.update",
                {"name": name, **changes},
                f"VM '{name}' atualizada.",
                on_success=updated,
            ),
        )

    # -- ponte (VM na rede física) ------------------------------------------------
    def _bridge_vm(self) -> None:
        if self._current:
            self._bridge_setup(self._current)

    def _bridge_setup(
        self,
        name: str,
        *,
        only_if_needed: bool = False,
        then: Callable[[], None] | None = None,
    ) -> None:
        """Mostra a janela da ponte; `then` roda quando a ponte fica (ou já está) pronta."""

        def got(info: dict[str, Any]) -> None:
            vm = info.get("vm")
            if not info.get("supported") or vm is None:
                self._warn("O modo ponte ainda não está disponível neste sistema.")
                return
            if only_if_needed and vm["ready"]:
                if then is not None:
                    then()
                return
            # Com a VM em outro modo, a janela só serve para remover uma ponte que sobrou.
            if vm["mode"] != "bridge" and not (vm["card"] or vm.get("adapters")):
                self._warn("Primeiro escolha a rede 'Ponte' em Editar, com a VM desligada.")
                return
            self._open_bridge(info, then)

        def fail(_code: str, message: str) -> None:
            self._warn(f"Não foi possível consultar a ponte: {message}")

        self.backend.call("net.bridge", {"name": name}, got, fail)

    def _open_bridge(self, info: dict[str, Any], then: Callable[[], None] | None) -> None:
        if not info["vm"].get("per_vm", True):
            self._open_windows_bridge(info, then)
            return
        dialog = BridgeDialog(info, self)
        choice = dialog.exec()
        if choice not in (BridgeDialog.ACTIVATE, BridgeDialog.REMOVE):
            return
        card = dialog.card.currentData() if choice == BridgeDialog.ACTIVATE else ""
        self._change_bridge(info["vm"]["mac"], card, then)

    def _open_windows_bridge(self, info: dict[str, Any], then: Callable[[], None] | None) -> None:
        dialog = WindowsBridgeDialog(info, self)
        dialog.exec()
        if not dialog.verb:
            return
        verb = dialog.verb
        try:
            arguments = windows_bridge_arguments(verb, dialog.card_id(), dialog.count.value())
        except EdenVirtError as exc:
            self._warn(str(exc))
            return

        def done(result: tuple[str, bool]) -> None:
            error, by_hand = result
            if by_hand:
                open_network_connections()
            if error:
                self._warn(error if by_hand else f"Não foi possível alterar a ponte: {error}")
                return
            self.statusBar().showMessage(WINDOWS_BRIDGE_DONE[verb], 6000)
            if verb in ("setup", "on") and then is not None:
                then()

        def fail(_code: str, message: str) -> None:
            self._warn(message)

        self.backend.run(lambda: run_windows_bridge(arguments), done, fail)

    def _change_bridge(self, mac: str, card: str, then: Callable[[], None] | None = None) -> None:
        """Ativa (com `card`) ou remove a ponte; pede a senha de administrador."""
        try:
            command = bridge_command(mac, card)
        except EdenVirtError as exc:
            self._warn(str(exc))
            return

        def done(error: str) -> None:
            if error:
                self._warn(f"Não foi possível alterar a ponte: {error}")
                return
            self.statusBar().showMessage("Ponte ativada." if card else "Ponte removida.", 6000)
            if card and then is not None:
                then()

        def fail(_code: str, message: str) -> None:
            self._warn(message)

        self.backend.run(lambda: run_bridge_command(command), done, fail)

    # -- exportar e importar (arquivo .evm) --------------------------------------
    def _pick_save_file(self, name: str) -> str:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar VM",
            os.path.join(os.path.expanduser("~"), f"{name}.evm"),
            "VM do EdenVirt (*.evm)",
        )
        return path

    def _pick_open_file(self) -> str:
        path, _ = QFileDialog.getOpenFileName(
            self, "Importar VM", os.path.expanduser("~"), "VM do EdenVirt (*.evm)"
        )
        return path

    def _export_vm(self) -> None:
        name = self._current
        if not name:
            return
        picked = self._pick_save_file(name)
        if not picked:
            return
        path, added = ensure_evm_suffix(picked)
        if added and os.path.exists(path) and not self._confirm(f"{path} já existe. Sobrescrever?"):
            return
        self.statusBar().showMessage(f"Exportando '{name}'... pode levar alguns minutos.")
        self._run(
            name,
            "vm.export",
            {"name": name, "path": path, "overwrite": True},
            f"VM '{name}' exportada para {path}.",
            timeout=COPY_TIMEOUT,
        )

    def _import_vm(self) -> None:
        path = self._pick_open_file()
        if not path:
            return

        def got(info: dict[str, Any]) -> None:
            name = info["name"]
            if info["name_taken"]:
                text = self._ask_text(
                    "Importar VM",
                    f"Já existe uma VM '{name}'. Nome para a VM importada:",
                    info["suggested_name"],
                )
                if text is None:
                    return
                name = text.strip()
            self.statusBar().showMessage(f"Importando '{name}'... pode levar alguns minutos.")
            self._run(
                name,
                "vm.import",
                {"path": path, "name": name},
                f"VM '{name}' importada.",
                timeout=COPY_TIMEOUT,
            )

        self.backend.call(
            "vm.import_info", {"path": path}, got, lambda _c, message: self._warn(message)
        )

    def _rename_vm(self) -> None:
        name = self._current
        if not name:
            return
        text = self._ask_text("Renomear VM", f"Novo nome para '{name}':", name)
        if text is None:
            return
        try:
            new_name = validate_rename(text, name, self.model.names())
        except EdenVirtError as exc:
            self._warn(str(exc))
            return

        def select_new() -> None:
            # A seleção acompanha a VM, que agora tem outro nome.
            if self._current == name:
                self._current = new_name
                self._current_state = None

        self._run(
            name,
            "vm.rename",
            {"name": name, "new_name": new_name},
            f"VM '{name}' renomeada para '{new_name}'.",
            on_success=select_new,
        )

    def _start_vm(self) -> None:
        if self._current:
            self._run(self._current, "vm.start", {"name": self._current}, "VM iniciada.")

    def _stop_vm(self) -> None:
        if self._current:
            self._run(
                self._current,
                "vm.stop",
                {"name": self._current, "force": False, "timeout": STOP_TIMEOUT},
                "VM desligada.",
                timeout=STOP_TIMEOUT + 30,
                decorate_error=stop_error_hint,
            )

    def _force_vm(self) -> None:
        if not self._current:
            return
        if not self._confirm(
            f"Forçar o desligamento de '{self._current}'? É como tirar da tomada: "
            "dados não gravados podem ser perdidos."
        ):
            return
        self._run(
            self._current,
            "vm.stop",
            {"name": self._current, "force": True, "timeout": 10.0},
            "VM desligada à força.",
            timeout=60,
        )

    def _pause_vm(self) -> None:
        if self._current:
            self._run(self._current, "vm.pause", {"name": self._current}, "VM pausada.")

    def _resume_vm(self) -> None:
        if self._current:
            self._run(self._current, "vm.resume", {"name": self._current}, "VM retomada.")

    def _delete_vm(self) -> None:
        if not self._current:
            return
        dialog = DeleteDialog(self._current, self)
        if dialog.exec() != DeleteDialog.DialogCode.Accepted:
            return
        name = self._current
        with_disk = dialog.delete_disk()
        message = f"VM '{name}' apagada" + (
            " com o disco." if with_disk else "; o disco foi mantido."
        )

        def delete(leftover_mac: str = "") -> None:
            def deleted() -> None:
                if leftover_mac and self._confirm(
                    "A ponte desta VM continua configurada no computador. Remover agora?"
                ):
                    self._change_bridge(leftover_mac, "")

            self._run(
                name,
                "vm.delete",
                {"name": name, "delete_disk": with_disk},
                message,
                on_success=deleted,
            )

        if not current().supports(CAP_BRIDGE):
            delete()
            return

        def got(info: dict[str, Any]) -> None:
            vm = info.get("vm")
            delete(vm["mac"] if vm and vm["card"] and vm.get("per_vm", True) else "")

        self.backend.call("net.bridge", {"name": name}, got, lambda _c, _m: delete())

    def _show_vm(self) -> None:
        name = self._current
        if not name:
            return

        if current().display_mode().startswith("gtk"):
            self._warn(
                "Neste sistema o console gráfico é a janela do próprio QEMU, aberta quando a "
                "VM inicia. Para desligar a VM use o botão Desligar; "
                "fechar essa janela não faz nada."
            )
            return

        def ok(info: dict[str, str]) -> None:
            try:
                proc = self._launcher(viewer_command(info["spice"]))
            except (EdenVirtError, OSError) as exc:
                self._warn(str(exc))
                return
            if proc is not None:
                self._viewers.append(proc)
            self.statusBar().showMessage(f"Console de '{name}' aberto.", 6000)

        self.backend.call("vm.console", {"name": name}, ok, lambda _c, m: self._warn(m))

    def _serial_vm(self) -> None:
        name = self._current
        if not name:
            return
        existing = self._serial_windows.get(name)
        if existing is not None:
            existing.raise_()
            existing.activateWindow()
            return

        def ok(info: dict[str, str]) -> None:
            try:
                path = serial_socket_path(info["serial"])
                window = SerialConsoleWindow(name, path, self)
            except (EdenVirtError, OSError) as exc:
                self._warn(str(exc))
                return
            self._serial_windows[name] = window
            window.closed.connect(lambda n: self._serial_windows.pop(n, None))
            window.show()
            self.statusBar().showMessage(f"Console serial de '{name}' aberto.", 6000)

        self.backend.call("vm.console", {"name": name}, ok, lambda _c, m: self._warn(m))

    # -- snapshots ---------------------------------------------------------------
    def _snapshot_create(self) -> None:
        name = self._current
        if not name:
            return
        text = self._ask_text("Novo snapshot", "Nome do snapshot:", default_snapshot_name())
        if text is None:
            return
        try:
            snap = validate_snapshot(text)
        except EdenVirtError as exc:
            self._warn(str(exc))
            return
        self._run(
            name, "snapshot.create", {"name": name, "snapshot": snap}, f"Snapshot '{snap}' criado."
        )

    def _snapshot_apply(self) -> None:
        name, snap = self._current, self._selected_snapshot()
        if not name or not snap:
            return
        if not self._confirm(
            f"Restaurar o snapshot '{snap}'? O estado atual do disco de '{name}' será substituído."
        ):
            return
        self._run(
            name,
            "snapshot.apply",
            {"name": name, "snapshot": snap},
            f"Snapshot '{snap}' restaurado.",
        )

    def _snapshot_delete(self) -> None:
        name, snap = self._current, self._selected_snapshot()
        if not name or not snap:
            return
        if not self._confirm(f"Apagar o snapshot '{snap}'?"):
            return
        self._run(
            name,
            "snapshot.delete",
            {"name": name, "snapshot": snap},
            f"Snapshot '{snap}' apagado.",
        )
