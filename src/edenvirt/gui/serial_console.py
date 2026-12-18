"""Janela de console serial da VM, com teclado direto e sem terminal externo.

Segurança por Design
- Privilégios: nenhum. Conecta no socket serial da VM (modo do QEMU, dentro do runtime do
  usuário, pasta 700); quem tem acesso a ele controla o console da VM.
- Arquivos sensíveis: nenhum é criado. O texto da tela não é gravado em disco.
- Mitigação: o caminho do socket é conferido por `logic.serial_socket_path` antes de abrir.
  A saída do guest é só exibida (nunca interpretada como comando da GUI). Sem teclas de saída
  especiais: fechar a janela só desconecta, a VM continua ligada.
"""

from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt, QTimer, Signal
from PySide6.QtGui import QFontDatabase, QKeyEvent, QTextCursor
from PySide6.QtNetwork import QLocalSocket
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QMenu,
    QPlainTextEdit,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .terminal import COLS, ROWS, Terminal

_SPECIAL = {
    Qt.Key.Key_Return: b"\r",
    Qt.Key.Key_Enter: b"\r",
    Qt.Key.Key_Backspace: b"\x7f",
    Qt.Key.Key_Tab: b"\t",
    Qt.Key.Key_Escape: b"\x1b",
    Qt.Key.Key_Up: b"\x1b[A",
    Qt.Key.Key_Down: b"\x1b[B",
    Qt.Key.Key_Right: b"\x1b[C",
    Qt.Key.Key_Left: b"\x1b[D",
    Qt.Key.Key_Home: b"\x1b[H",
    Qt.Key.Key_End: b"\x1b[F",
    Qt.Key.Key_Delete: b"\x1b[3~",
    Qt.Key.Key_PageUp: b"\x1b[5~",
    Qt.Key.Key_PageDown: b"\x1b[6~",
    Qt.Key.Key_F1: b"\x1bOP",
    Qt.Key.Key_F2: b"\x1bOQ",
    Qt.Key.Key_F3: b"\x1bOR",
    Qt.Key.Key_F4: b"\x1bOS",
}


def key_to_bytes(key: int, text: str) -> bytes:
    """Bytes que o terminal serial espera para uma tecla. Vazio se não há o que enviar."""
    special = _SPECIAL.get(key)
    if special is not None:
        return special
    if text and "\x7f" not in text and "\x00" not in text:
        return text.encode("utf-8")  # inclui Ctrl+letra, que o Qt entrega como \x01 a \x1a
    return b""


def paste_bytes(text: str) -> bytes:
    """Texto colado: quebra de linha vira Enter (\\r) e controles são removidos."""
    text = text.replace("\r\n", "\r").replace("\n", "\r")
    return "".join(c for c in text if c == "\r" or c == "\t" or ord(c) >= 32).encode("utf-8")


class _ScreenView(QPlainTextEdit):
    """Mostra a tela e repassa o teclado como bytes (não edita texto nenhum)."""

    sendBytes = Signal(bytes)  # noqa: N815

    def __init__(self) -> None:
        super().__init__()
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.setStyleSheet("QPlainTextEdit { background: #101010; color: #d8d8d8; }")
        self.setUndoRedoEnabled(False)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.enabled_input = True

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if not self.enabled_input:
            return
        mods = event.modifiers()
        ctrl_shift = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
        if mods & ctrl_shift == ctrl_shift and event.key() == Qt.Key.Key_V:
            self.paste_clipboard()
            return
        if mods & ctrl_shift == ctrl_shift and event.key() == Qt.Key.Key_C:
            self.copy()
            return
        data = key_to_bytes(event.key(), event.text())
        if data:
            self.sendBytes.emit(data)

    def paste_clipboard(self) -> None:
        data = paste_bytes(QApplication.clipboard().text())
        if data and self.enabled_input:
            self.sendBytes.emit(data)

    def contextMenuEvent(self, event) -> None:  # noqa: N802, ANN001
        menu = QMenu(self)
        copy = menu.addAction("Copiar")
        copy.setEnabled(self.textCursor().hasSelection())
        paste = menu.addAction("Colar")
        paste.setEnabled(self.enabled_input)
        chosen = menu.exec(event.globalPos())
        if chosen is copy:
            self.copy()
        elif chosen is paste:
            self.paste_clipboard()

    def focusNextPrevChild(self, _next: bool) -> bool:  # noqa: N802, FBT001
        return False  # Tab vai para a VM, não troca o foco


class SerialConsoleWindow(QWidget):
    """Console serial de uma VM ligada: digite na janela, sem Ctrl+]."""

    closed = Signal(str)
    NO_DATA_HINT_MS = 3000

    def __init__(self, vm_name: str, socket_path: str, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.vm_name = vm_name
        self.setWindowTitle(f"Console serial: {vm_name}")
        self.term = Terminal(COLS, ROWS)
        self.view = _ScreenView()
        self.status = QLabel("Conectando...")
        self.status.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addWidget(self.view, 1)
        layout.addWidget(self.status)
        metrics = self.view.fontMetrics()
        self.resize(metrics.horizontalAdvance("M") * (COLS + 6), metrics.height() * (ROWS + 6))

        self._dirty = False
        self._follow = True
        self._got_data = False
        self.socket = QLocalSocket(self)
        self.socket.readyRead.connect(self._on_data)
        self.socket.connected.connect(self._on_connected)
        self.socket.disconnected.connect(self._on_disconnected)
        self.socket.errorOccurred.connect(self._on_error)
        self.view.sendBytes.connect(self._send)
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._redraw)
        self._timer.start()
        self.socket.connectToServer(socket_path)

    # -- conexão ------------------------------------------------------------------
    def _on_connected(self) -> None:
        self.status.setText(
            "Conectado. Digite aqui; Ctrl+Shift+V cola e o botão direito copia. "
            "Fechar a janela não desliga a VM."
        )
        self.view.setFocus()
        self._send(b"\r")  # acorda o prompt (o UEFI e o getty só redesenham com uma tecla)
        QTimer.singleShot(self.NO_DATA_HINT_MS, self._no_data_hint)

    def _no_data_hint(self) -> None:
        # O QEMU aceita um cliente por vez e deixa os outros esperando na fila: sem nenhuma
        # resposta, o mais provável é que outro console serial já esteja aberto.
        if (
            not self._got_data
            and self.socket.state() == QLocalSocket.LocalSocketState.ConnectedState
        ):
            self.status.setText(
                "Sem resposta do console. A VM pode estar sem saída serial ainda; se "
                "'edenvirt console NOME --serial' estiver aberto em outro terminal, feche-o "
                "(o QEMU aceita um cliente por vez) e abra esta janela de novo."
            )

    def _on_disconnected(self) -> None:
        self.view.enabled_input = False
        self.status.setText("Desconectado: a VM foi desligada ou fechou o console serial.")

    def _on_error(self, error: QLocalSocket.LocalSocketError) -> None:
        if error == QLocalSocket.LocalSocketError.ServerNotFoundError:
            text = "O console serial não existe: a VM está ligada?"
        elif error == QLocalSocket.LocalSocketError.ConnectionRefusedError:
            text = (
                "O console serial já está aberto em outro lugar (por exemplo "
                "'edenvirt console NOME --serial'). Feche o outro e abra de novo: "
                "o QEMU aceita um cliente por vez."
            )
        else:
            text = f"Erro no console serial: {self.socket.errorString()}"
        self.view.enabled_input = False
        self.status.setText(text)

    def _send(self, data: bytes) -> None:
        if self.socket.state() == QLocalSocket.LocalSocketState.ConnectedState:
            self.socket.write(QByteArray(data))

    # -- tela ----------------------------------------------------------------------
    def _on_data(self) -> None:
        self._got_data = True
        self.term.feed(bytes(self.socket.readAll().data()))
        self._dirty = True

    def _redraw(self) -> None:
        if not self._dirty:
            return
        self._dirty = False
        bar = self.view.verticalScrollBar()
        self._follow = bar.value() >= bar.maximum() - 2
        lines = self.term.lines()
        self.view.setPlainText("\n".join(lines))
        col, row = self.term.cursor()
        cursor = QTextCursor(self.view.document().findBlockByNumber(row))
        cursor.movePosition(QTextCursor.MoveOperation.Right, n=col)
        cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor, 1)
        extra = QTextEdit.ExtraSelection()
        extra.cursor = cursor
        extra.format.setBackground(Qt.GlobalColor.lightGray)
        extra.format.setForeground(Qt.GlobalColor.black)
        self.view.setExtraSelections([extra])
        if self._follow:
            bar.setValue(bar.maximum())

    def closeEvent(self, event) -> None:  # noqa: N802, ANN001
        self._timer.stop()
        self.socket.abort()
        self.closed.emit(self.vm_name)
        super().closeEvent(event)
