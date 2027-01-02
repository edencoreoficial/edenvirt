"""GUI com Qt em modo offscreen e o serviço real com QEMU falso no lugar do daemon."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from conftest import create_vm_with_disk  # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialogButtonBox  # noqa: E402

from edenvirt.backend import bridged, disk  # noqa: E402
from edenvirt.core.errors import EdenVirtError  # noqa: E402
from edenvirt.daemon.client import DaemonError, DaemonUnavailableError  # noqa: E402
from edenvirt.daemon.server import _error_code  # noqa: E402
from edenvirt.gui import logic  # noqa: E402
from edenvirt.gui.backend import Backend  # noqa: E402
from edenvirt.gui.bridge_dialog import BridgeDialog, WindowsBridgeDialog  # noqa: E402
from edenvirt.gui.dialogs import DeleteDialog, NewVMDialog  # noqa: E402
from edenvirt.gui.main_window import MainWindow  # noqa: E402
from edenvirt.gui.wizard import NewVMWizard  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


class FakeClient:
    """Client que chama o VMService direto e traduz erros como o daemon faz."""

    def __init__(self, service, overrides=None):
        self.service = service
        self.overrides = overrides or {}
        self.calls: list[tuple[str, dict | None]] = []

    def call(self, method, params=None, *, timeout=None):
        self.calls.append((method, params))
        try:
            if method in self.overrides:
                return self.overrides[method](params)
            return self.service.handle(method, params or {})
        except DaemonError:
            raise
        except EdenVirtError as exc:
            code, message = _error_code(exc)
            raise DaemonError(code, message) from exc


def wait_until(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QCoreApplication.processEvents()
        if cond():
            return
        time.sleep(0.01)
    raise AssertionError("condição não atendida a tempo")


def settle(window, timeout=5.0):
    """Espera as chamadas em andamento (e as respostas já enfileiradas) terminarem."""
    window.backend.wait(int(timeout * 1000))
    for _ in range(5):
        QCoreApplication.processEvents()


class Harness:
    def __init__(self, qapp, svc, overrides=None, ensure=None):
        self.client = FakeClient(svc.service, overrides)
        backend = Backend(lambda: self.client, ensure or (lambda: self.client))
        self.launched: list[list[str]] = []
        self.warnings: list[str] = []
        self.answers: list[object] = []
        self.window = MainWindow(backend, launcher=self._launch, refresh_ms=50)
        self.window._warn = self.warnings.append
        self.window._confirm = lambda _t: self.answers.pop(0) if self.answers else True
        self.window._ask_text = lambda _t, _l, _d: self.answers.pop(0)

    def _launch(self, cmd):
        self.launched.append(cmd)

    def open(self):
        self.window.show()
        self.window.begin()
        wait_until(lambda: self.window._ready)
        return self

    def select(self, name):
        wait_until(lambda: self.window.model.row_of(name) >= 0)
        self.window.table.selectRow(self.window.model.row_of(name))
        wait_until(lambda: self.window._current == name)
        settle(self.window)

    def close(self):
        self.window.close()
        self.window.deleteLater()
        self.window.backend.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QCoreApplication.processEvents()


@pytest.fixture
def harness(qapp, svc):
    created: list[Harness] = []

    def make(overrides=None, ensure=None):
        h = Harness(qapp, svc, overrides, ensure)
        created.append(h)
        return h

    yield make
    for h in created:
        h.close()


def enabled(window):
    # "bridge" só existe no Linux e tem teste próprio; "about" está sempre ligada
    return {k for k, a in window.act.items() if a.isEnabled() and k not in ("bridge", "about")}


def trigger(window, key):
    """Espera a ação liberar (a lista atualiza antes de a operação terminar) e dispara."""
    wait_until(lambda: window.act[key].isEnabled())
    window.act[key].trigger()


def wait_actions(window, expected):
    wait_until(lambda: enabled(window) == expected)


def names_in_table(window):
    return [window.model.name_at(r) for r in range(window.model.rowCount())]


def test_lists_vms_and_shows_daemon_in_status_bar(harness, svc):
    create_vm_with_disk(svc, "vm1")
    create_vm_with_disk(svc, "vm2")
    h = harness().open()
    wait_until(lambda: names_in_table(h.window) == ["vm1", "vm2"])
    assert "edenvirtd" in h.window.statusBar().currentMessage()
    assert h.window.model.data(h.window.model.index(0, 4)) == "parada"


def test_actions_follow_selected_state(harness, svc):
    create_vm_with_disk(svc, "vm1")
    h = harness().open()
    w = h.window
    assert enabled(w) == {"new", "import"}
    h.select("vm1")
    wait_actions(w, {"new", "import", "start", "edit", "rename", "clone", "delete", "export"})
    assert "Memória:   1024 MB" in w.details.toPlainText()


def test_start_pause_resume_stop_cycle(harness, svc):
    create_vm_with_disk(svc, "vm1")
    h = harness().open()
    w = h.window
    h.select("vm1")

    trigger(w, "start")
    wait_until(lambda: w.model.state_of("vm1") == "running")
    wait_actions(
        w,
        {
            "new",
            "import",
            "stop",
            "force",
            "pause",
            "show",
            "serial",
        },
    )

    trigger(w, "pause")
    wait_until(lambda: w.model.state_of("vm1") == "paused")
    wait_actions(w, {"new", "import", "resume", "force"})

    trigger(w, "resume")
    wait_until(lambda: w.model.state_of("vm1") == "running")

    trigger(w, "stop")
    wait_until(lambda: w.model.state_of("vm1") == "stopped")
    assert h.warnings == []


def test_force_stop_asks_for_confirmation(harness, svc):
    create_vm_with_disk(svc, "vm1")
    h = harness().open()
    w = h.window
    h.select("vm1")
    trigger(w, "start")
    wait_until(lambda: w.model.state_of("vm1") == "running")

    h.answers.append(False)
    trigger(w, "force")
    settle(w)
    assert w.model.state_of("vm1") == "running"
    assert not any(m == "vm.stop" for m, _ in h.client.calls)

    h.answers.append(True)
    trigger(w, "force")
    wait_until(lambda: w.model.state_of("vm1") == "stopped")
    stop_calls = [p for m, p in h.client.calls if m == "vm.stop"]
    assert stop_calls and stop_calls[-1]["force"] is True


def test_error_from_daemon_is_shown_and_ui_recovers(harness, svc):
    create_vm_with_disk(svc, "vm1")

    def refuse(_params):
        raise DaemonError("backend", "a VM 'vm1' não desligou a tempo")

    h = harness({"vm.stop": refuse}).open()
    w = h.window
    h.select("vm1")
    trigger(w, "start")
    wait_until(lambda: w.model.state_of("vm1") == "running")
    trigger(w, "stop")
    wait_until(lambda: bool(h.warnings))
    assert "Forçar desligamento" in h.warnings[0]
    wait_until(lambda: "stop" in {k for k, a in w.act.items() if a.isEnabled()})
    assert w._busy == set()


def test_start_error_does_not_leave_vm_busy(harness, svc):
    create_vm_with_disk(svc, "vm1")

    def boom(_params):
        raise DaemonError("backend", "qemu não encontrado")

    h = harness({"vm.start": boom}).open()
    h.select("vm1")
    trigger(h.window, "start")
    wait_until(lambda: bool(h.warnings))
    wait_until(lambda: h.window.act["start"].isEnabled())
    assert h.warnings == ["qemu não encontrado"]


def test_unexpected_exception_is_masked(harness, svc):
    create_vm_with_disk(svc, "vm1")

    def boom(_params):
        raise RuntimeError("segredo interno /home/x")

    h = harness({"vm.start": boom}).open()
    h.select("vm1")
    trigger(h.window, "start")
    wait_until(lambda: bool(h.warnings))
    assert "segredo" not in h.warnings[0] and "inesperado" in h.warnings[0]


def test_daemon_down_shows_message_and_recovers(harness, svc):
    state = {"up": False}
    client_holder = {}

    def ensure():
        if not state["up"]:
            raise DaemonUnavailableError("não consegui iniciar o daemon")
        return client_holder["c"]

    h = harness(ensure=ensure)
    client_holder["c"] = h.client
    h.window.show()
    h.window.begin()
    wait_until(lambda: "Daemon indisponível" in h.window.statusBar().currentMessage())
    assert h.warnings == []  # sem diálogo repetido a cada ciclo
    state["up"] = True
    wait_until(lambda: h.window._ready)


def test_delete_keeps_disk_by_default(harness, svc):
    info = create_vm_with_disk(svc, "vm1")
    h = harness().open()
    h.select("vm1")

    class Accepting(DeleteDialog):
        def exec(self):
            return self.DialogCode.Accepted

    import edenvirt.gui.main_window as mw

    mw.DeleteDialog = Accepting
    try:
        trigger(h.window, "delete")
        wait_until(lambda: names_in_table(h.window) == [])
    finally:
        mw.DeleteDialog = DeleteDialog
    assert Path(info["disk"]["path"]).exists()
    assert h.window._current is None
    assert h.window.details.toPlainText() == "Selecione uma VM."


def test_show_opens_viewer_for_running_vm(harness, svc, monkeypatch):
    create_vm_with_disk(svc, "vm1")
    monkeypatch.setattr(logic, "find_program", lambda _n: "/usr/bin/remote-viewer")
    monkeypatch.setattr(logic.paths, "runtime_dir", lambda: svc.run_root / "r")
    h = harness().open()
    h.select("vm1")
    trigger(h.window, "start")
    wait_until(lambda: h.window.model.state_of("vm1") == "running")
    trigger(h.window, "show")
    wait_until(lambda: bool(h.launched))
    cmd = h.launched[0]
    assert cmd[0] == "/usr/bin/remote-viewer"
    assert cmd[1].startswith("spice+unix://") and cmd[1].endswith("spice.sock")


def test_show_refuses_socket_outside_runtime(harness, svc, monkeypatch):
    create_vm_with_disk(svc, "vm1")
    monkeypatch.setattr(logic, "find_program", lambda _n: "/usr/bin/remote-viewer")
    monkeypatch.setattr(logic.paths, "runtime_dir", lambda: svc.run_root / "r")
    h = harness({"vm.console": lambda _p: {"spice": "/tmp/alheio/spice.sock", "serial": "x"}})
    h.open()
    h.select("vm1")
    h.window._show_vm()
    wait_until(lambda: bool(h.warnings))
    assert h.launched == [] and "fora do diretório" in h.warnings[0]


def snapshot_overrides():
    store: list[dict] = [{"name": "base", "created_at": 1_700_000_000}]

    def create(p):
        store.append({"name": p["snapshot"], "created_at": 1_700_000_100})
        return {"snapshot": p["snapshot"]}

    def apply(p):
        return {"snapshot": p["snapshot"]}

    def delete(p):
        store[:] = [s for s in store if s["name"] != p["snapshot"]]
        return {"snapshot": p["snapshot"]}

    return store, {
        "snapshot.list": lambda _p: list(store),
        "snapshot.create": create,
        "snapshot.apply": apply,
        "snapshot.delete": delete,
    }


def test_snapshots_disabled_while_running(harness, svc):
    create_vm_with_disk(svc, "vm1")
    _, overrides = snapshot_overrides()
    h = harness(overrides).open()
    w = h.window
    h.select("vm1")
    wait_until(lambda: w.snapshot_list.count() == 1 and w.snapshot_list.item(0).text() != "")
    assert not w.btn_snap_create.isEnabled() or w.snapshot_list.item(0).data(256) is not None
    trigger(w, "start")
    wait_until(lambda: w.model.state_of("vm1") == "running")
    wait_until(lambda: "Desligue a VM" in w.snapshot_list.item(0).text())
    assert not w.btn_snap_create.isEnabled()


def test_snapshot_create_apply_delete(harness, svc):
    create_vm_with_disk(svc, "vm1")
    store, overrides = snapshot_overrides()
    h = harness(overrides).open()
    w = h.window
    h.select("vm1")
    wait_until(lambda: w.snapshot_list.count() == 1 and "base" in w.snapshot_list.item(0).text())
    assert w.btn_snap_create.isEnabled() and not w.btn_snap_apply.isEnabled()

    h.answers.append("antes-update")
    w.btn_snap_create.click()
    wait_until(lambda: w.snapshot_list.count() == 2)
    assert [s["name"] for s in store] == ["base", "antes-update"]

    w.snapshot_list.setCurrentRow(1)
    assert w.btn_snap_apply.isEnabled() and w.btn_snap_delete.isEnabled()
    h.answers.append(False)
    w.btn_snap_apply.click()
    settle(w)
    assert not any(m == "snapshot.apply" for m, _ in h.client.calls)
    h.answers.append(True)
    w.btn_snap_apply.click()
    wait_until(lambda: any(m == "snapshot.apply" for m, _ in h.client.calls))
    wait_until(lambda: w._busy == set() and w.snapshot_list.count() == 2)
    settle(w)

    w.snapshot_list.setCurrentRow(1)
    wait_until(lambda: w.btn_snap_delete.isEnabled())
    h.answers.append(True)
    w.btn_snap_delete.click()
    wait_until(lambda: [s["name"] for s in store] == ["base"])


def test_snapshot_invalid_name_is_rejected_before_calling_daemon(harness, svc):
    create_vm_with_disk(svc, "vm1")
    _, overrides = snapshot_overrides()
    h = harness(overrides).open()
    h.select("vm1")
    h.answers.append("nome inválido")
    h.window.btn_snap_create.click()
    settle(h.window)
    assert h.warnings and not any(m == "snapshot.create" for m, _ in h.client.calls)


def test_selection_survives_refresh_and_names_change(harness, svc):
    create_vm_with_disk(svc, "vm1")
    h = harness().open()
    w = h.window
    h.select("vm1")
    create_vm_with_disk(svc, "vm2")
    wait_until(lambda: names_in_table(w) == ["vm1", "vm2"])
    settle(w)
    assert w._current == "vm1"
    assert [i.row() for i in w.table.selectionModel().selectedRows()] == [0]


# -- diálogos ------------------------------------------------------------------
def test_new_vm_dialog_enables_create_only_when_valid(qapp):
    dialog = NewVMDialog({"existente"})
    ok = dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert not ok.isEnabled()
    dialog.name.setText("Inválido!")
    assert not ok.isEnabled() and "nome inválido" in dialog.message.text()
    dialog.name.setText("existente")
    assert not ok.isEnabled() and "já existe" in dialog.message.text()
    dialog.name.setText("minha-vm")
    assert ok.isEnabled() and dialog.message.text() == ""
    params = dialog.params()
    assert params["name"] == "minha-vm" and params["memory_mb"] == 2048
    assert params["uefi"] is True and params["network_mode"] == "nat"


def test_new_vm_dialog_tap_and_iso(qapp, tmp_path):
    dialog = NewVMDialog(set(), None, ["tap-lab", "tap-b"])
    ok = dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)
    dialog.name.setText("vm-b")
    assert not dialog.tap.isEnabled()
    dialog.network.setCurrentIndex(1)
    assert dialog.tap.isEnabled() and dialog.tap.currentText() == "tap-lab" and ok.isEnabled()
    dialog.tap.setEditText("")
    assert not ok.isEnabled()
    dialog.tap.setEditText("tap-b")
    assert ok.isEnabled()
    dialog.iso.setText(str(tmp_path / "faltando.iso"))
    assert not ok.isEnabled() and "ISO não encontrada" in dialog.message.text()
    iso = tmp_path / "ok.iso"
    iso.write_bytes(b"x")
    dialog.iso.setText(str(iso))
    dialog.firmware.setCurrentIndex(1)
    params = dialog.params()
    assert params["tap"] == "tap-b" and params["iso"] == str(iso) and params["uefi"] is False


def test_new_vm_dialog_params_refuses_invalid(qapp):
    with pytest.raises(ValueError, match="inválido"):
        NewVMDialog(set()).params()


def test_create_vm_through_window(harness, svc, monkeypatch):
    import edenvirt.gui.main_window as mw

    class Prefilled(NewVMWizard):
        def exec(self):
            self.name_page.name.setText("criada-gui")
            self.resources_page.memory.setValue(512)
            return self.DialogCode.Accepted

    monkeypatch.setattr(mw, "NewVMWizard", Prefilled)
    h = harness().open()
    trigger(h.window, "new")
    wait_until(lambda: names_in_table(h.window) == ["criada-gui"])
    assert h.warnings == []
    assert svc.service.handle("vm.get", {"name": "criada-gui"})["memory_mb"] == 512


def test_delete_dialog_requires_name_for_disk(qapp):
    dialog = DeleteDialog("vm1")
    ok = dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert ok.isEnabled() and not dialog.delete_disk()
    dialog.also_disk.setChecked(True)
    assert not ok.isEnabled()
    dialog.confirm.setText("outra")
    assert not ok.isEnabled()
    dialog.confirm.setText(" vm1 ")
    assert ok.isEnabled() and dialog.delete_disk()
    dialog.also_disk.setChecked(False)
    assert ok.isEnabled() and not dialog.delete_disk()


def test_status_bar_warns_when_daemon_version_differs(harness, svc):
    old = {"daemon": "edenvirtd", "version": "0.0.1", "protocol": 1, "accel": "tcg", "pid": 1}
    h = harness({"hello": lambda _p: old}).open()
    message = h.window.statusBar().currentMessage()
    assert "edenvirtd 0.0.1" in message and "AVISO" in message


def test_interrupt_handler_closes_windows(harness, svc, qapp):
    import signal

    from edenvirt.gui.app import install_interrupt_handler

    h = harness().open()
    previous = (signal.getsignal(signal.SIGINT), signal.getsignal(signal.SIGTERM))
    timer = install_interrupt_handler(qapp)
    try:
        assert h.window.isVisible()
        signal.getsignal(signal.SIGINT)(signal.SIGINT, None)
        assert not h.window.isVisible()
    finally:
        timer.stop()
        signal.signal(signal.SIGINT, previous[0])
        signal.signal(signal.SIGTERM, previous[1])


# -- edição de VM ------------------------------------------------------------
from edenvirt.gui.dialogs import EditVMDialog  # noqa: E402


def vm_info(svc, name="vm1"):
    return svc.service.handle("vm.get", {"name": name})


def test_edit_dialog_locks_fixed_fields_and_needs_a_change(qapp, svc):
    create_vm_with_disk(svc, "vm1")
    dialog = EditVMDialog(vm_info(svc), None, ["tap-lab"])
    ok = dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert dialog.windowTitle() == "Editar VM 'vm1'" and ok.text() == "Salvar"
    assert dialog.name.isReadOnly() and dialog.name.text() == "vm1"
    assert not dialog.os_type.isEnabled() and not dialog.firmware.isEnabled()
    assert dialog.disk.minimum() == 10 and dialog.disk.value() == 10
    assert not ok.isEnabled() and dialog.message.text() == "Nenhuma alteração."
    dialog.memory.setValue(4096)
    assert ok.isEnabled() and dialog.message.text() == ""
    assert dialog.params() == {"memory_mb": 4096}
    dialog.memory.setValue(1024)
    assert not ok.isEnabled()


def test_edit_dialog_network_iso_and_disk(qapp, svc, tmp_path):
    create_vm_with_disk(svc, "vm1")
    dialog = EditVMDialog(vm_info(svc), None, ["tap-lab"])
    ok = dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert not dialog.tap.isEnabled()
    dialog.network.setCurrentIndex(1)
    assert dialog.tap.isEnabled() and ok.isEnabled()
    assert dialog.params() == {"network_mode": "tap", "tap": "tap-lab"}
    dialog.network.setCurrentIndex(0)
    iso = tmp_path / "a.iso"
    iso.write_bytes(b"x")
    dialog.iso.setText(str(iso))
    dialog.disk.setValue(30)
    assert dialog.params() == {"iso": str(iso), "disk_gb": 30}
    dialog.iso.setText(str(tmp_path / "nao.iso"))
    assert not ok.isEnabled() and "ISO não encontrada" in dialog.message.text()


def test_edit_dialog_params_refuses_when_invalid_or_unchanged(qapp, svc):
    create_vm_with_disk(svc, "vm1")
    dialog = EditVMDialog(vm_info(svc))
    assert dialog.params() == {}


def test_edit_action_only_when_stopped(harness, svc):
    create_vm_with_disk(svc, "vm1")
    h = harness().open()
    h.select("vm1")
    wait_until(lambda: h.window.act["edit"].isEnabled())
    h.window.act["start"].trigger()
    wait_until(lambda: h.window.model.state_of("vm1") == "running")
    wait_until(lambda: not h.window.act["edit"].isEnabled())


def test_edit_vm_through_window(harness, svc, monkeypatch):
    import edenvirt.gui.main_window as mw

    class Prefilled(EditVMDialog):
        def exec(self):
            self.memory.setValue(3072)
            self.cpus.setValue(3)
            return self.DialogCode.Accepted

    monkeypatch.setattr(mw, "EditVMDialog", Prefilled)
    create_vm_with_disk(svc, "vm1")
    h = harness().open()
    h.select("vm1")
    trigger(h.window, "edit")
    wait_until(lambda: vm_info(svc)["memory_mb"] == 3072)
    settle(h.window)
    assert vm_info(svc)["cpus"] == 3 and h.warnings == []
    # os detalhes são relidos depois da edição, em outra chamada: espera em vez de supor
    wait_until(lambda: "Memória:   3072 MB" in h.window.details.toPlainText())


def test_repeated_clicks_open_a_single_new_vm_wizard(harness, svc, monkeypatch):
    import edenvirt.gui.main_window as mw

    opened = []

    class Cancelled(NewVMWizard):
        def exec(self):
            opened.append(1)
            return self.DialogCode.Rejected

    monkeypatch.setattr(mw, "NewVMWizard", Cancelled)
    h = harness().open()
    for _ in range(4):  # cliques seguidos, antes de a leitura de redes terminar
        h.window.act["new"].trigger()
    wait_until(lambda: opened)
    settle(h.window)
    assert len(opened) == 1
    h.window.act["new"].trigger()  # depois de fechar, um novo clique abre de novo
    wait_until(lambda: len(opened) == 2)
    settle(h.window)
    assert len(opened) == 2


def test_repeated_clicks_open_a_single_edit_dialog(harness, svc, monkeypatch):
    import edenvirt.gui.main_window as mw

    opened = []

    class Cancelled(EditVMDialog):
        def exec(self):
            opened.append(1)
            return self.DialogCode.Rejected

    monkeypatch.setattr(mw, "EditVMDialog", Cancelled)
    create_vm_with_disk(svc, "vm1")
    h = harness().open()
    h.select("vm1")
    wait_until(lambda: h.window.act["edit"].isEnabled())
    for _ in range(4):
        h.window.act["edit"].trigger()
    wait_until(lambda: opened)
    settle(h.window)
    assert len(opened) == 1
    h.window.act["edit"].trigger()
    wait_until(lambda: len(opened) == 2)
    settle(h.window)
    assert len(opened) == 2


def test_edit_form_released_when_vm_cannot_be_read(harness, svc):
    create_vm_with_disk(svc, "vm1")

    def broken(_params):
        raise DaemonError("not_found", "sumiu")

    h = harness({"vm.get": broken}).open()
    h.select("vm1")
    wait_until(lambda: h.window.act["edit"].isEnabled())
    h.window.act["edit"].trigger()
    wait_until(lambda: h.warnings)
    settle(h.window)
    assert h.window._form_pending is False


def test_edit_vm_cancelled_changes_nothing(harness, svc, monkeypatch):
    import edenvirt.gui.main_window as mw

    class Cancelled(EditVMDialog):
        def exec(self):
            self.memory.setValue(3072)
            return self.DialogCode.Rejected

    monkeypatch.setattr(mw, "EditVMDialog", Cancelled)
    create_vm_with_disk(svc, "vm1")
    h = harness().open()
    h.select("vm1")
    trigger(h.window, "edit")
    settle(h.window)
    assert vm_info(svc)["memory_mb"] == 1024
    assert not [c for c in h.client.calls if c[0] == "vm.update"]


def test_edit_disk_grow_asks_confirmation_and_shows_warning(harness, svc, monkeypatch):
    import edenvirt.gui.main_window as mw
    from edenvirt.backend import disk as disk_mod

    grown = []
    monkeypatch.setattr(disk_mod, "virtual_size_bytes", lambda path, settings: 10 * 2**30)
    monkeypatch.setattr(disk_mod, "grow_disk", lambda path, gb, settings: grown.append(gb) or True)
    monkeypatch.setattr(disk_mod, "list_snapshots", lambda path, settings: [])

    class Growing(EditVMDialog):
        def exec(self):
            self.disk.setValue(25)
            return self.DialogCode.Accepted

    monkeypatch.setattr(mw, "EditVMDialog", Growing)
    create_vm_with_disk(svc, "vm1")
    h = harness().open()
    h.select("vm1")

    h.answers.append(False)  # recusa na confirmação: nada é enviado
    trigger(h.window, "edit")
    wait_until(lambda: not h.answers)  # a confirmação foi feita: o primeiro formulário fechou
    settle(h.window)
    assert grown == [] and not [c for c in h.client.calls if c[0] == "vm.update"]

    h.answers.append(True)
    trigger(h.window, "edit")
    wait_until(lambda: grown == [25])
    wait_until(lambda: any("estenda a partição" in w for w in h.warnings))
    settle(h.window)
    assert vm_info(svc)["disk"]["size_gb"] == 25


def test_edit_error_from_daemon_is_shown(harness, svc, monkeypatch):
    import edenvirt.gui.main_window as mw

    class Prefilled(EditVMDialog):
        def exec(self):
            self.network.setCurrentIndex(1)
            self.tap.setEditText("tap-nada")
            return self.DialogCode.Accepted

    monkeypatch.setattr(mw, "EditVMDialog", Prefilled)
    create_vm_with_disk(svc, "vm1")
    h = harness().open()
    h.select("vm1")
    trigger(h.window, "edit")
    wait_until(lambda: any("tap" in w for w in h.warnings))
    settle(h.window)
    assert vm_info(svc)["network"]["mode"] == "nat"
    assert not h.window._busy


# -- renomear ----------------------------------------------------------------
def test_rename_vm_through_window_keeps_selection(harness, svc):
    create_vm_with_disk(svc, "antiga")
    h = harness().open()
    h.select("antiga")
    h.answers.append("nova")
    trigger(h.window, "rename")
    wait_until(lambda: names_in_table(h.window) == ["nova"])
    wait_until(lambda: h.window._current == "nova")
    wait_until(lambda: "Nome:      nova" in h.window.details.toPlainText())
    assert h.warnings == [] and not h.window._busy


def test_rename_vm_invalid_or_cancelled_changes_nothing(harness, svc):
    create_vm_with_disk(svc, "a")
    create_vm_with_disk(svc, "b")
    h = harness().open()
    h.select("a")
    for answer in ("b", "a", "Inválido!"):
        h.answers.append(answer)
        trigger(h.window, "rename")
    h.answers.append(None)  # cancelou o diálogo
    trigger(h.window, "rename")
    settle(h.window)
    assert len(h.warnings) == 3
    assert not [c for c in h.client.calls if c[0] == "vm.rename"]
    assert names_in_table(h.window) == ["a", "b"]


def test_rename_error_from_daemon_is_shown(harness, svc):
    create_vm_with_disk(svc, "a")
    h = harness().open()
    h.select("a")
    leftover = Path(svc.service.handle("vm.get", {"name": "a"})["disk"]["path"]).parent.with_name(
        "z"
    )
    leftover.mkdir()
    h.answers.append("z")
    trigger(h.window, "rename")
    wait_until(lambda: any("já existe" in w for w in h.warnings))
    settle(h.window)
    assert names_in_table(h.window) == ["a"] and not h.window._busy


# -- clonar -------------------------------------------------------------------
def test_clone_vm_through_window(harness, svc, monkeypatch):
    monkeypatch.setattr(disk, "list_snapshots", lambda *_: [])
    monkeypatch.setattr(disk, "copy_disk", lambda src, dst, _s: dst.write_bytes(b"copia"))
    create_vm_with_disk(svc, "modelo")
    h = harness().open()
    h.select("modelo")
    suggested = []
    h.window._ask_text = lambda _t, _l, default: suggested.append(default) or default
    trigger(h.window, "clone")
    wait_until(lambda: names_in_table(h.window) == ["modelo", "modelo-clone"])
    wait_until(lambda: any("machine-id" in w for w in h.warnings))
    assert suggested == ["modelo-clone"] and not h.window._busy


def test_clone_vm_invalid_or_cancelled_changes_nothing(harness, svc):
    create_vm_with_disk(svc, "a")
    h = harness().open()
    h.select("a")
    for answer in ("a", "Inválido!", None):
        h.answers.append(answer)
        trigger(h.window, "clone")
    settle(h.window)
    assert len(h.warnings) == 2 and names_in_table(h.window) == ["a"]
    assert not [c for c in h.client.calls if c[0] == "vm.clone"]


def test_dialog_internal_network_choose_and_create(qapp, monkeypatch):
    import edenvirt.gui.dialogs as dlg

    dialog = NewVMDialog(set(), None, [], None, ["lab1"])
    dialog.name.setText("vm-i")
    assert [dialog.internal.itemData(i) for i in range(dialog.internal.count())] == ["", "lab1"]
    assert "internal" not in dialog.params()
    dialog.internal.setCurrentIndex(1)
    assert dialog.params()["internal"] == "lab1" and dialog.new_networks() == []
    monkeypatch.setattr(dlg.QInputDialog, "getText", staticmethod(lambda *a, **k: ("nova", True)))
    dialog._new_internal()
    assert dialog.params()["internal"] == "nova" and dialog.new_networks() == ["nova"]
    dialog.internal.setCurrentIndex(1)  # voltou para uma existente: nada a criar
    assert dialog.new_networks() == []


def test_dialog_internal_network_refuses_bad_name(qapp, monkeypatch):
    import edenvirt.gui.dialogs as dlg

    dialog = NewVMDialog(set())
    monkeypatch.setattr(dlg.QInputDialog, "getText", staticmethod(lambda *a, **k: ("../x", True)))
    dialog._new_internal()
    assert dialog.internal.count() == 1 and "nome inválido" in dialog.message.text()


def test_edit_dialog_shows_and_removes_internal(qapp):
    info = {
        "name": "v",
        "os_type": "linux",
        "uefi": True,
        "memory_mb": 1024,
        "cpus": 1,
        "disk": {"size_gb": 10},
        "network": {"mode": "nat", "mac": "52:54:00:00:00:02"},
        "internal": {"network": "lab1", "mac": "52:54:00:00:00:01"},
    }
    dialog = EditVMDialog(info, None, [], ["lab1", "lab2"])
    assert dialog.internal.currentData() == "lab1" and dialog.params() == {}
    dialog.internal.setCurrentIndex(0)
    assert dialog.params() == {"internal": None}


def test_serial_button_opens_one_window_per_vm(harness, svc, monkeypatch):
    create_vm_with_disk(svc, "vm1")
    monkeypatch.setattr(logic.paths, "runtime_dir", lambda: svc.run_root / "r")
    h = harness().open()
    h.select("vm1")
    trigger(h.window, "start")
    wait_until(lambda: h.window.model.state_of("vm1") == "running")
    trigger(h.window, "serial")
    wait_until(lambda: "vm1" in h.window._serial_windows)
    first = h.window._serial_windows["vm1"]
    h.window._serial_vm()  # segundo clique: traz a mesma janela para a frente
    assert h.window._serial_windows["vm1"] is first
    first.close()
    assert "vm1" not in h.window._serial_windows


def test_serial_refuses_socket_outside_runtime(harness, svc, monkeypatch):
    create_vm_with_disk(svc, "vm1")
    monkeypatch.setattr(logic.paths, "runtime_dir", lambda: svc.run_root / "r")
    h = harness({"vm.console": lambda _p: {"spice": "x", "serial": "/tmp/alheio/serial.sock"}})
    h.open()
    h.select("vm1")
    h.window._serial_vm()
    wait_until(lambda: bool(h.warnings))
    assert "fora do diretório" in h.warnings[0]
    assert h.window._serial_windows == {}


def test_cancel_wizard_creates_nothing(harness, svc, monkeypatch):
    import edenvirt.gui.main_window as mw

    class Cancelled(NewVMWizard):
        def exec(self):
            self.name_page.name.setText("cancelada")
            self.network_page.advanced.setChecked(True)
            self.network_page._new_networks.append("rede-cancelada")
            self.network_page.internal.addItem("rede-cancelada", "rede-cancelada")
            self.network_page.internal.setCurrentIndex(1)
            self.reject()
            return self.result()

    monkeypatch.setattr(mw, "NewVMWizard", Cancelled)
    h = harness().open()
    trigger(h.window, "new")
    settle(h.window)
    assert "cancelada" not in names_in_table(h.window)
    assert svc.service.handle("network.list", {}) == []
    assert h.warnings == []


# -- exportar e importar ---------------------------------------------------------
def _real_disk(path):
    import shutil as _shutil
    import subprocess as _subprocess

    qemu_img = _shutil.which("qemu-img")
    if qemu_img is None:
        pytest.skip("precisa do qemu-img")
    path.unlink(missing_ok=True)
    _subprocess.run(
        [qemu_img, "create", "-f", "qcow2", str(path), "1G"], check=True, capture_output=True
    )  # noqa: S603


def test_export_and_import_through_window(harness, svc, monkeypatch, tmp_path):
    info = create_vm_with_disk(svc, "vm1", disk_gb=1)
    _real_disk(Path(info["disk"]["path"]))
    out = tmp_path / "vm1"  # sem extensão: a GUI acrescenta .evm
    h = harness().open()
    w = h.window
    monkeypatch.setattr(w, "_pick_save_file", lambda _name: str(out))
    assert "export" not in enabled(w)
    h.select("vm1")
    wait_actions(w, {"new", "import", "start", "edit", "rename", "clone", "delete", "export"})
    trigger(w, "export")
    wait_until(lambda: (tmp_path / "vm1.evm").is_file())
    settle(w)
    assert h.warnings == [] and not w._busy

    # importar com o nome já em uso: a GUI pergunta outro nome, sugerindo vm1-2
    asked = []

    def ask(title, label, default):
        asked.append((label, default))
        return "copia"

    monkeypatch.setattr(w, "_pick_open_file", lambda: str(tmp_path / "vm1.evm"))
    monkeypatch.setattr(w, "_ask_text", ask)
    trigger(w, "import")
    wait_until(lambda: "copia" in names_in_table(w))
    assert asked and asked[0][1] == "vm1-2" and "vm1" in asked[0][0]
    assert svc.service.handle("vm.get", {"name": "copia"})["memory_mb"] == 1024


def test_import_cancel_and_bad_file(harness, svc, monkeypatch, tmp_path):
    h = harness().open()
    w = h.window
    monkeypatch.setattr(w, "_pick_open_file", lambda: "")
    trigger(w, "import")
    settle(w)
    assert h.warnings == [] and names_in_table(w) == []
    junk = tmp_path / "lixo.evm"
    junk.write_bytes(b"nao e tar" * 100)
    monkeypatch.setattr(w, "_pick_open_file", lambda: str(junk))
    trigger(w, "import")
    wait_until(lambda: bool(h.warnings))
    assert "inválido" in h.warnings[0] and names_in_table(w) == []


def test_export_cancel_does_nothing(harness, svc, monkeypatch):
    create_vm_with_disk(svc, "vm1", disk_gb=1)
    h = harness().open()
    w = h.window
    monkeypatch.setattr(w, "_pick_save_file", lambda _name: "")
    h.select("vm1")
    wait_actions(w, {"new", "import", "start", "edit", "rename", "clone", "delete", "export"})
    trigger(w, "export")
    settle(w)
    assert h.warnings == [] and not w._busy


def test_edit_dialog_hostonly_choice_and_current_value(qapp, svc):
    create_vm_with_disk(svc, "vm1")
    dialog = EditVMDialog(vm_info(svc), None, [], [], ["lab", "dev"])
    ok = dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert not dialog.hostonly.isEnabled()
    dialog.network.setCurrentIndex(dialog.network.findData("hostonly"))
    assert dialog.hostonly.isEnabled() and ok.isEnabled()
    dialog.hostonly.setCurrentIndex(dialog.hostonly.findData("dev"))
    assert dialog.params() == {"network_mode": "hostonly", "hostonly": "dev"}
    # sem nenhuma rede: o diálogo explica como criar e não deixa salvar
    empty = EditVMDialog(vm_info(svc), None, [], [], [])
    empty.network.setCurrentIndex(empty.network.findData("hostonly"))
    assert not empty.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()
    assert "hostonly create" in empty.message.text()


def test_new_vm_dialog_hostonly_params(qapp):
    dialog = NewVMDialog(set(), None, [], None, None, ["lab"])
    dialog.name.setText("vm-ho")
    dialog.network.setCurrentIndex(dialog.network.findData("hostonly"))
    params = dialog.params()
    assert params["network_mode"] == "hostonly" and params["hostonly"] == "lab"


def test_edit_dialog_marks_a_host_only_network_that_no_longer_exists(qapp, svc):
    create_vm_with_disk(svc, "vm1")
    info = vm_info(svc)
    info["network"] = {**info["network"], "mode": "hostonly", "hostonly": "gone"}
    dialog = EditVMDialog(info, None, [], [], [])
    assert dialog.network.currentData() == "hostonly"
    assert dialog.hostonly.currentData() == "gone"
    assert "não existe mais" in dialog.hostonly.currentText()


# -- identidade visual (1.2.1) --------------------------------------------------------------
def test_window_has_brand_header_and_icon(harness):
    window = harness().window
    assert window.menuWidget() is window.brand
    assert window.brand.title.text() == "EdenVirt"
    assert not window.brand.mark.pixmap().isNull()
    assert not window.windowIcon().isNull()


def test_header_shows_only_the_edenvirt_brand(harness):
    from PySide6.QtWidgets import QLabel

    brand = harness().window.brand
    images = [w for w in brand.findChildren(QLabel) if w.pixmap() and not w.pixmap().isNull()]
    assert images == [brand.mark]


def test_about_tells_the_project_and_links_to_github(harness, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from edenvirt import __version__

    shown: list[str] = []
    monkeypatch.setattr(QMessageBox, "about", lambda parent, title, text: shown.append(text))
    window = harness().window
    assert window.act["about"].isEnabled()
    window.act["about"].trigger()
    assert 'href="https://github.com/edencoreoficial/edenvirt"' in shown[0]
    assert __version__ in shown[0] and "EdenCore" in shown[0]


def test_bridge_button_activates_with_the_chosen_card(harness, svc, monkeypatch):
    from edenvirt.gui import main_window
    from edenvirt.platforms import CAP_BRIDGE, current

    if not current().supports(CAP_BRIDGE):
        pytest.skip("ponte por VM só no Linux")
    create_vm_with_disk(svc, "vm1")
    svc.service.handle("vm.update", {"name": "vm1", "network_mode": "bridge"})
    monkeypatch.setattr(bridged, "list_cards", lambda: ["enp3s0"])
    commands: list[list[str]] = []
    monkeypatch.setattr(
        main_window, "bridge_command", lambda mac, card="": ["pkexec", "x", card, mac]
    )
    monkeypatch.setattr(
        main_window, "run_bridge_command", lambda command: commands.append(command) or ""
    )
    monkeypatch.setattr(BridgeDialog, "exec", lambda _self: BridgeDialog.ACTIVATE)
    h = harness().open()
    assert not h.window.act["bridge"].isEnabled()
    h.select("vm1")
    trigger(h.window, "bridge")
    wait_until(lambda: commands)
    assert commands[0][2] == "enp3s0" and commands[0][3].startswith("52:54:00:")
    assert h.warnings == []


def test_windows_bridge_dialog_enables_buttons_by_state(qapp):
    info = {
        "cards": ["Ethernet"],
        "card_ids": {"Ethernet": "{92145683-D1AD-4887-BA44-9B2A6A29B8F1}"},
        "vm": {"name": "vm1", "mode": "bridge", "card": "Ethernet", "ready": False, "adapters": 1},
    }
    dialog = WindowsBridgeDialog(info)
    states = {verb: button.isEnabled() for verb, button in dialog.buttons.items()}
    assert states == {"setup": True, "on": True, "off": False, "remove": True}
    dialog.buttons["on"].click()
    assert dialog.verb == "on"
    dialog.deleteLater()
