"""Uma alteração da ponte por vez, e registro do que foi visto quando a ponte é desfeita."""

from typing import Any

import pytest
from test_windows_bridge import CARD, FakeSystem, card

from edenvirt.platforms import windows_bridge as wb
from edenvirt.platforms import windows_bridge_admin as admin


def test_second_configurator_is_refused_while_one_runs(monkeypatch):
    monkeypatch.setattr(admin, "_is_admin", lambda: True)
    monkeypatch.setattr(admin, "_acquire_lock", lambda: False)
    monkeypatch.setattr(admin, "Configurator", lambda *a, **k: pytest.fail("mexeu na rede"))
    monkeypatch.setattr(admin, "_event", lambda *a, **k: None)
    assert admin.main(["remove"]) == wb.BUSY
    assert "em andamento" in wb.RESULTS[wb.BUSY]


def test_rollback_records_what_was_seen_without_addresses(tmp_path):
    system = FakeSystem([card()])
    system.bridge_gets_ip = False
    with pytest.raises(admin.ConfigureError):
        system.configurator(tmp_path).setup(CARD, 1)
    report = next(w for w in system.warnings if "diagnóstico" in w)
    assert "ipv4=não" in report and "192.168." not in report


def test_window_allows_one_bridge_change_at_a_time(monkeypatch):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from edenvirt.gui import main_window

    app = QApplication.instance() or QApplication([])
    running: list[Any] = []

    class Backend:
        def call(self, *args: Any, **kwargs: Any) -> None:
            pass

        def run(self, work: Any, done: Any, fail: Any) -> None:
            running.append(done)

    class Dialog:
        verb = "setup"

        def __init__(self, *args: Any) -> None:
            self.count = type("C", (), {"value": lambda _s: 1})()

        def exec(self) -> None:
            pass

        def card_id(self) -> str:
            return CARD

    monkeypatch.setattr(main_window, "WindowsBridgeDialog", Dialog)
    window = main_window.MainWindow(Backend())
    warned: list[str] = []
    window._warn = warned.append
    window._open_windows_bridge({}, None)
    window._open_windows_bridge({}, None)
    assert len(running) == 1 and "em andamento" in warned[0]
    running[0](("", False))
    window._open_windows_bridge({}, None)
    assert len(running) == 2
    window.deleteLater()
    app.processEvents()
