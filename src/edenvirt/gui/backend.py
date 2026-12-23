"""Ponte entre a GUI e o daemon: cada chamada roda numa thread, fora da interface.

Segurança por Design
- Privilégios: nenhum. Fala só com o daemon do próprio usuário, pelo socket modo 600.
- Arquivos sensíveis: nenhum acessado diretamente.
- Mitigação: cada tarefa usa um Client novo (sem estado compartilhado entre threads).
  Erros inesperados viram uma mensagem genérica; o detalhe vai para o log da aplicação,
  nunca para a tela.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

from ..core.errors import EdenVirtError
from ..daemon.client import Client, DaemonError, ensure_daemon

log = logging.getLogger("edenvirt.gui")

OnDone = Callable[[Any], None]
OnError = Callable[[str, str], None]


class _Task(QRunnable):
    def __init__(self, token: int, work: Callable[[], Any], backend: Backend) -> None:
        super().__init__()
        self._token = token
        self._work = work
        self._backend = backend

    def run(self) -> None:
        try:
            result = self._work()
        except DaemonError as exc:
            self._backend.finished.emit(self._token, None, (exc.code, exc.message))
        except EdenVirtError as exc:
            self._backend.finished.emit(self._token, None, ("error", str(exc)))
        except Exception:  # noqa: BLE001 - nada pode escapar da thread
            log.exception("erro inesperado numa tarefa da GUI")
            self._backend.finished.emit(
                self._token, None, ("internal", "erro inesperado; veja o log da aplicação")
            )
        else:
            self._backend.finished.emit(self._token, result, None)


class Backend(QObject):
    """Executa chamadas ao daemon em segundo plano e devolve o resultado na thread da GUI."""

    finished = Signal(int, object, object)

    def __init__(
        self,
        make_client: Callable[[], Client] = Client,
        ensure: Callable[[], Client] = ensure_daemon,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._make_client = make_client
        self._ensure = ensure
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(4)
        self._callbacks: dict[int, tuple[OnDone, OnError]] = {}
        # O Python guarda as tarefas até o resultado chegar: o dono é só um, sem
        # autoDelete do lado C++ (evita liberação dupla e uso depois de liberar).
        self._tasks: dict[int, _Task] = {}
        self._closed = False
        self._next_token = 1
        self.finished.connect(self._dispatch)

    def _submit(self, work: Callable[[], Any], on_done: OnDone, on_error: OnError) -> None:
        token = self._next_token
        self._next_token += 1
        if self._closed:
            return
        self._callbacks[token] = (on_done, on_error)
        task = _Task(token, work, self)
        task.setAutoDelete(False)
        self._tasks[token] = task
        self._pool.start(task)

    def run(self, work: Callable[[], Any], on_done: OnDone, on_error: OnError) -> None:
        """Executa `work` fora da janela (ex.: um comando que espera a senha)."""
        self._submit(work, on_done, on_error)

    def start(self, on_done: OnDone, on_error: OnError) -> None:
        """Garante o daemon (inicia se preciso) e devolve o resultado de `hello`."""
        self._submit(lambda: self._ensure().call("hello"), on_done, on_error)

    def call(
        self,
        method: str,
        params: dict[str, Any] | None,
        on_done: OnDone,
        on_error: OnError,
        *,
        timeout: float | None = None,
    ) -> None:
        def work() -> Any:
            return self._make_client().call(method, params, timeout=timeout)

        self._submit(work, on_done, on_error)

    @Slot(int, object, object)
    def _dispatch(self, token: int, result: Any, error: Any) -> None:
        self._tasks.pop(token, None)
        callbacks = self._callbacks.pop(token, None)
        if callbacks is None or self._closed:
            return
        on_done, on_error = callbacks
        if error is None:
            on_done(result)
        else:
            on_error(error[0], error[1])

    def shutdown(self, msecs: int = 5000) -> None:
        """Para de aceitar tarefas, espera as em andamento e descarta respostas tardias."""
        self._closed = True
        self._pool.waitForDone(msecs)
        self._callbacks.clear()

    def wait(self, msecs: int = 5000) -> None:
        """Espera as tarefas em andamento (usado ao fechar a janela e nos testes)."""
        self._pool.waitForDone(msecs)
