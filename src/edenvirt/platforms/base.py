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
CAP_SPICE = "spice"  # console gráfico por SPICE (senão, a janela do próprio QEMU)
CAP_INTERNAL_NET = "internal-net"  # rede interna por switch em espaço de usuário
CAP_GUI_SERIAL = "gui-serial"  # console serial dentro da janela da GUI (QLocalSocket)
CAP_BRIDGE = "bridge"  # modo ponte: a VM aparece na rede física como outro computador


class InstanceLockedError(Exception):
    """Outra instância já segura a trava."""


class Channel(Protocol):
    """Canal de texto linha a linha com o QEMU (QMP). Levanta TimeoutError e OSError."""

    def readline(self, limit: int) -> bytes: ...

    def write(self, data: bytes) -> None: ...

    def flush(self) -> None: ...

    def close(self) -> None: ...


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

    def privileged_name(self) -> str:
        """Como o sistema chama o privilégio recusado ("root", "administrador"), para mensagens."""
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
        self,
        cmd: list[str],
        *,
        output: int | IO[bytes] | None = None,
        pass_fds: tuple[int, ...] = (),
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

    def daemon_command(self) -> list[str]:
        """Comando para iniciar o edenvirtd em segundo plano."""
        ...

    def qemu_img_binary(self) -> str:
        """Caminho (ou nome) do qemu-img."""
        ...

    def qemu_install_hint(self) -> str:
        """Frase curta de como instalar o QEMU neste sistema."""
        ...

    def firmware_install_hint(self) -> str:
        """Frase curta de como obter o firmware UEFI neste sistema."""
        ...

    def daemon_transport(self) -> str:
        """'unix' (socket Unix) ou 'tcp' (127.0.0.1 com token, para quem não tem AF_UNIX)."""
        ...

    def accelerators(self) -> tuple[str, ...]:
        """Aceleradores do QEMU que a plataforma aceita (o primeiro costuma ser o padrão)."""
        ...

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

    # -- canais com o QEMU (QMP e serial) -----------------------------------------
    def channel_path(self, run_dir: Path, kind: str, vm: str) -> Path:
        """Endereço do canal `kind` ("qmp", "spice", "serial") da VM `vm`.

        Nos dois sistemas é um socket Unix (AF_UNIX) dentro de `run_dir`.
        """
        ...

    def max_channel_path(self) -> int | None:
        """Tamanho máximo do endereço do canal em bytes, ou None se não há limite."""
        ...

    def connect_channel(self, path: Path, timeout: float) -> Channel:
        """Conecta no canal `path`. Levanta OSError se não conseguir."""
        ...

    def channel_exists(self, path: Path) -> bool: ...

    def remove_channel(self, path: Path) -> None:
        """Apaga o canal velho se existir; não falha se não existir."""
        ...

    def qmp_args(self, path: Path) -> list[str]:
        """Argumentos do QEMU que abrem o QMP em `path`."""
        ...

    def serial_args(self, path: Path) -> list[str]:
        """Argumentos do QEMU que ligam a porta serial ao canal `path`."""
        ...

    def display_args(self, spice_path: Path) -> list[str]:
        """Argumentos do QEMU para o vídeo: SPICE em `spice_path` ou janela própria."""
        ...

    def has_graphical_session(self) -> bool:
        """True se esta sessão tem tela para abrir a GUI (no Linux depende do ambiente)."""
        ...

    def display_mode(self) -> str:
        """Valor do `-display` do QEMU ("none" quando o vídeo vai por SPICE)."""
        ...

    def cpu_model(self, accel: str) -> str: ...

    def rng_args(self) -> list[str]:
        """Argumentos do QEMU para o gerador de números aleatórios do convidado."""
        ...

    def serial_console(self, serial_path: str, escape_code: int) -> int:
        """Console serial interativo no terminal. Devolve o código de saída."""
        ...
