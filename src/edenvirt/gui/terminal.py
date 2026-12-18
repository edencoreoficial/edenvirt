"""Emulador de terminal do console serial (sem Qt, testável sem tela).

Segurança por Design
- Privilégios: nenhum. Só interpreta bytes que a VM envia.
- Arquivos sensíveis: nenhum.
- Mitigação: o conteúdo vem do guest, então é tratado como não confiável: só vira texto
  em uma grade fixa (colunas x linhas) e nada é executado. O histórico é limitado
  (SCROLLBACK linhas) e uma sequência desconhecida é ignorada pelo pyte, sem exceção.
"""

from __future__ import annotations

import re
from typing import Any

from ..core.errors import EdenVirtError

COLS = 80
ROWS = 25
SCROLLBACK = 2000

# O firmware UEFI manda "ESC [ = 3 h" (modo de tela), que o pyte não entende e mostraria como
# texto ("3h"). Essas sequências com "=" são descartadas antes de chegar ao emulador.
_EQ_SEQ = re.compile(rb"\x1b\[=[0-9;]*[A-Za-z]")
_PARTIAL = re.compile(rb"\x1b(?:\[(?:=[0-9;]*)?)?$")


class Terminal:
    def __init__(self, cols: int = COLS, rows: int = ROWS, scrollback: int = SCROLLBACK) -> None:
        try:
            import pyte
        except ImportError as exc:
            raise EdenVirtError(
                "o console serial da GUI precisa do pacote pyte; "
                "rode ./install.sh --gui de novo para instalá-lo"
            ) from exc
        self.cols = cols
        self.rows = rows
        self._screen: Any = pyte.HistoryScreen(cols, rows, history=scrollback, ratio=1.0)
        self._screen.set_mode(pyte.modes.LNM)  # \n também volta ao início da linha
        self._stream: Any = pyte.ByteStream(self._screen)
        self._pending = b""

    def feed(self, data: bytes) -> None:
        data = self._pending + data
        self._pending = b""
        data = _EQ_SEQ.sub(b"", data)
        partial = _PARTIAL.search(data)
        if partial is not None:  # sequência cortada entre dois pacotes: espera o resto
            self._pending = data[partial.start() :]
            data = data[: partial.start()]
        self._stream.feed(data)

    def _row(self, line: Any) -> str:
        return "".join(line[x].data for x in range(self.cols)).rstrip()

    def lines(self) -> list[str]:
        """Histórico (rolou para fora da tela) seguido da tela atual."""
        history = [self._row(line) for line in self._screen.history.top]
        return history + [line.rstrip() for line in self._screen.display]

    def history_length(self) -> int:
        return len(self._screen.history.top)

    def cursor(self) -> tuple[int, int]:
        """(coluna, linha) do cursor dentro de lines()."""
        return self._screen.cursor.x, self.history_length() + self._screen.cursor.y
