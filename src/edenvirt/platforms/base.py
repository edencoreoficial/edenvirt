"""Contrato entre o EdenVirt e o sistema operacional do computador.

Segurança por Design
- Privilégios: nenhum. Este módulo só descreve a interface.
- Arquivos sensíveis: nenhum é lido ou criado aqui.
- Mitigação: as operações que decidem acesso (`peer_is_self`, `owned_by_self`,
  `acquire_instance_lock`) têm o contrato "recusar na dúvida": quando a plataforma não
  consegue identificar o outro lado, o resultado é negativo, nunca positivo. Uma
  implementação nova (Windows, macOS) só entra com os testes de contrato passando
  (tests/test_platforms_contract.py).

Tudo o que muda de um sistema para outro fica atrás desta interface. O restante do código
não importa `fcntl`, não lê `/proc`, não usa `SO_PEERCRED` nem chama `os.getuid` direto
(o teste tests/test_platforms_static.py garante isso).
"""

from __future__ import annotations

import socket
import subprocess
from pathlib import Path
from typing import IO, Protocol

# Recursos que uma plataforma pode oferecer. A GUI e a CLI escondem o que faltar.
CAP_SANDBOX = "sandbox"  # sandbox seccomp do QEMU (-sandbox)
CAP_TAP = "tap"  # rede em modo tap, com bridge criada pelo administrador
CAP_HOSTONLY = "hostonly"  # rede host-only (bridge isolada com taps reservados)


class InstanceLockedError(Exception):
    """Outra instância já segura a trava."""


class Platform(Protocol):
    name: str
    capabilities: frozenset[str]

    def supports(self, capability: str) -> bool:
        """True se a plataforma oferece o recurso (CAP_*)."""
        ...

    # -- pastas ---------------------------------------------------------------
    def config_dir(self) -> Path: ...

    def data_dir(self) -> Path: ...

    def state_dir(self) -> Path: ...

    def runtime_dir(self) -> Path:
        """Pasta dos sockets e das travas. Levanta EdenVirtError se não houver uma segura."""
        ...

    # -- identidade e acesso ---------------------------------------------------
    def user_id(self) -> int: ...

    def is_privileged(self) -> bool:
        """True se o processo roda com privilégio de administrador (root)."""
        ...

    def peer_is_self(self, conn: socket.socket) -> bool:
        """True só se o outro lado da conexão é o mesmo usuário. False se não souber."""
        ...

    def owned_by_self(self, path: Path) -> bool:
        """True se o caminho pertence ao usuário. FileNotFoundError se não existir."""
        ...

    def acquire_instance_lock(self, path: Path) -> IO[str]:
        """Trava exclusiva enquanto o arquivo devolvido ficar aberto.

        Levanta InstanceLockedError se outra instância já a segura.
        """
        ...

    def restrict_dir(self, path: Path) -> None:
        """Deixa a pasta acessível só ao dono (700 no Linux)."""
        ...

    def restrict_file(self, path: Path) -> None:
        """Deixa o arquivo acessível só ao dono (600 no Linux)."""
        ...

    # -- processos -------------------------------------------------------------
    def process_matches(self, pid: int, marker: str) -> bool:
        """True se o processo `pid` existe e a sua linha de comando contém `marker`."""
        ...

    def spawn_detached(
        self, cmd: list[str], *, output: int | IO[bytes] | None = None
    ) -> subprocess.Popen[bytes]:
        """Inicia um programa sem shell, em sessão própria (sobrevive a quem o iniciou).

        A entrada é vazia. `output` recebe stdout e stderr; None descarta.
        """
        ...

    # -- computador e QEMU -----------------------------------------------------
    def host_resources(self) -> tuple[int, int]:
        """(memória total em MB, CPUs). (0, 0) se não der para saber."""
        ...

    def qemu_binary(self) -> str: ...

    def default_accel(self) -> str: ...

    def check_accel(self, accel: str) -> None:
        """Levanta BackendError, com a ação corretiva, se a aceleração não estiver acessível."""
        ...

    def ovmf_candidates(self) -> tuple[tuple[str, str], ...]:
        """Pares (código, variáveis) onde o firmware UEFI costuma estar, do mais provável."""
        ...

    def sandbox_option(self) -> str | None:
        """Valor do `-sandbox` do QEMU, ou None se a plataforma não tem sandbox."""
        ...
