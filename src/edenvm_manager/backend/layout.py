"""Caminhos de runtime de cada VM (sockets, pidfile, variáveis UEFI).

Segurança por Design
- Privilégios: nenhum.
- Arquivos sensíveis: sockets QMP, SPICE e serial dão controle total da VM.
  Ficam em XDG_RUNTIME_DIR/edenvm-manager/<vm>/, diretório 700.
- Mitigação: nome validado (sem travessia) e limite de 100 bytes no caminho do
  socket, porque o kernel recusa caminhos Unix acima de 107.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..core.errors import BackendError
from ..core.validation import validate_name

_MAX_SOCKET_PATH = 100


@dataclass(frozen=True)
class VMRuntime:
    name: str
    run_dir: Path
    qmp_sock: Path
    spice_sock: Path
    serial_sock: Path
    pidfile: Path
    log_file: Path
    vars_path: Path

    @classmethod
    def for_vm(cls, name: str, *, runtime_root: Path, data_root: Path) -> VMRuntime:
        validate_name(name)
        run_dir = Path(runtime_root) / name
        rt = cls(
            name=name,
            run_dir=run_dir,
            qmp_sock=run_dir / "qmp.sock",
            spice_sock=run_dir / "spice.sock",
            serial_sock=run_dir / "serial.sock",
            pidfile=run_dir / "qemu.pid",
            log_file=run_dir / "qemu.log",
            vars_path=Path(data_root) / "vms" / name / "OVMF_VARS.fd",
        )
        for sock in (rt.qmp_sock, rt.spice_sock, rt.serial_sock):
            if len(str(sock).encode()) > _MAX_SOCKET_PATH:
                raise BackendError(
                    f"caminho de socket longo demais ({len(str(sock))} caracteres); "
                    "use um XDG_RUNTIME_DIR mais curto"
                )
        return rt
