"""Janela de console serial: tela, teclado e conexão, com um servidor Unix no lugar do QEMU."""

from __future__ import annotations

import os
import socket
import tempfile
import threading
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
pytest.importorskip("pyte")

from PySide6.QtCore import QCoreApplication, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from edenvirt.gui.serial_console import (  # noqa: E402
    SerialConsoleWindow,
    key_to_bytes,
    paste_bytes,
)


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def pump(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QCoreApplication.processEvents()
        if cond():
            return
        time.sleep(0.01)
    raise AssertionError("condição não atendida a tempo")


class FakeSerial:
    """Imita o chardev do QEMU: um cliente por vez, escreve para ele e guarda o que recebe."""

    def __init__(self):
        self.dir = Path(tempfile.mkdtemp(prefix="evser", dir="/tmp"))
        self.path = str(self.dir / "serial.sock")
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(self.path)
        self.server.listen(1)
        self.received = b""
        self.conn: socket.socket | None = None
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self):
        try:
            self.conn, _ = self.server.accept()
            while True:
                data = self.conn.recv(4096)
                if not data:
                    return
                self.received += data
        except OSError:
            return

    def send(self, data: bytes):
        pump(lambda: self.conn is not None)
        assert self.conn is not None
        self.conn.sendall(data)

    def close(self):
        for sock in (self.conn, self.server):
            if sock is not None:
                sock.close()


@pytest.fixture
def serial():
    fake = FakeSerial()
    yield fake
    fake.close()


def test_key_mapping():
    assert key_to_bytes(Qt.Key.Key_Return, "\r") == b"\r"
    assert key_to_bytes(Qt.Key.Key_Backspace, "\x08") == b"\x7f"
    assert key_to_bytes(Qt.Key.Key_Up, "") == b"\x1b[A"
    assert key_to_bytes(Qt.Key.Key_Delete, "\x7f") == b"\x1b[3~"
    assert key_to_bytes(Qt.Key.Key_A, "a") == b"a"
    assert key_to_bytes(Qt.Key.Key_C, "\x03") == b"\x03"  # Ctrl+C chega à VM
    assert key_to_bytes(Qt.Key.Key_BracketRight, "\x1d") == b"\x1d"  # Ctrl+] também
    assert key_to_bytes(Qt.Key.Key_Shift, "") == b""
    assert key_to_bytes(Qt.Key.Key_E, "é") == "é".encode()


def test_paste_bytes_normalizes_newlines_and_strips_controls():
    assert paste_bytes("a\nb\r\nc") == b"a\rb\rc"
    assert paste_bytes("x\x1b[31my\x00") == b"x[31my"
    assert paste_bytes("\tz") == b"\tz"


def test_window_shows_output_and_wakes_prompt(qapp, serial):
    win = SerialConsoleWindow("vm1", serial.path)
    try:
        pump(lambda: "Conectado" in win.status.text())
        pump(lambda: serial.received == b"\r")  # acorda o prompt
        serial.send(b"Shell> \x1b[2;1Hlinha2")
        pump(lambda: "linha2" in win.view.toPlainText())
        assert "Shell>" in win.view.toPlainText()
    finally:
        win.close()


def test_typing_and_paste_reach_the_vm(qapp, serial):
    win = SerialConsoleWindow("vm1", serial.path)
    try:
        pump(lambda: "Conectado" in win.status.text())
        pump(lambda: serial.received == b"\r")
        QTest.keyClicks(win.view, "ls")
        QTest.keyClick(win.view, Qt.Key.Key_Return)
        QTest.keyClick(win.view, Qt.Key.Key_Up)
        pump(lambda: serial.received.endswith(b"ls\r\x1b[A"))
        QApplication.clipboard().setText("ping 10.10.0.2\nx")
        win.view.paste_clipboard()
        pump(lambda: serial.received.endswith(b"ping 10.10.0.2\rx"))
    finally:
        win.close()


def test_disconnect_disables_input(qapp, serial):
    win = SerialConsoleWindow("vm1", serial.path)
    try:
        pump(lambda: "Conectado" in win.status.text())
        pump(lambda: serial.conn is not None)
        # shutdown acorda o recv da thread do servidor; só close() pode deixar a conexão aberta
        serial.conn.shutdown(socket.SHUT_RDWR)
        pump(lambda: "Desconectado" in win.status.text())
        assert win.view.enabled_input is False
    finally:
        win.close()


def test_missing_socket_has_clear_message(qapp, tmp_path):
    gone = SerialConsoleWindow("vm1", str(tmp_path / "nao-existe.sock"))
    try:
        pump(lambda: "não existe" in gone.status.text())
        assert gone.view.enabled_input is False
    finally:
        gone.close()


def test_silent_console_shows_hint_about_other_client(qapp, serial, monkeypatch):
    monkeypatch.setattr(SerialConsoleWindow, "NO_DATA_HINT_MS", 100)
    win = SerialConsoleWindow("vm1", serial.path)
    try:
        pump(lambda: "Sem resposta" in win.status.text())
        assert "um cliente por vez" in win.status.text()
    finally:
        win.close()


def test_hint_not_shown_when_console_answers(qapp, serial, monkeypatch):
    monkeypatch.setattr(SerialConsoleWindow, "NO_DATA_HINT_MS", 200)
    win = SerialConsoleWindow("vm1", serial.path)
    try:
        pump(lambda: "Conectado" in win.status.text())
        serial.send(b"Shell> ")
        time.sleep(0.4)
        QCoreApplication.processEvents()
        assert "Sem resposta" not in win.status.text()
    finally:
        win.close()


def test_close_emits_signal(qapp, serial):
    win = SerialConsoleWindow("vm1", serial.path)
    seen: list[str] = []
    win.closed.connect(seen.append)
    win.close()
    assert seen == ["vm1"]
