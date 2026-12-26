"""Família da distribuição Linux, para mostrar o comando de instalação certo.

Segurança por Design
- Privilégios: nenhum. Só lê o os-release do sistema.
- Arquivos sensíveis: nenhum é escrito.
- Mitigação: o os-release é tratado como texto, sem `source` nem `eval`. O conteúdo dele
  só escolhe uma mensagem entre as fixas deste módulo: nada dele vira comando.
"""

from __future__ import annotations

from pathlib import Path

_OS_RELEASE = (Path("/etc/os-release"), Path("/usr/lib/os-release"))

# componente -> (pacote no Debian e derivados, pacote no Arch e derivados)
_PACKAGES = {
    "qemu": ("qemu-system-x86", "qemu-desktop"),
    "qemu-img": ("qemu-utils", "qemu-img"),
    "firmware": ("ovmf", "edk2-ovmf"),
    "socat": ("socat", "socat"),
    "viewer": ("virt-viewer", "virt-viewer"),
}


def parse_os_release(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and not key.startswith("#"):
            values[key] = value.strip().strip("\"'")
    return values


def family(candidates: tuple[Path, ...] = _OS_RELEASE) -> str:
    """ "debian", "arch" ou "other". ID_LIKE cobre os derivados (Manjaro, CachyOS, Mint)."""
    for path in candidates:
        try:
            values = parse_os_release(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        names = {values.get("ID", ""), *values.get("ID_LIKE", "").split()}
        if names & {"debian", "ubuntu"}:
            return "debian"
        if "arch" in names:
            return "arch"
        return "other"
    return "other"


def install_hint(component: str, name: str | None = None) -> str:
    """Frase "instale o pacote X", com o comando quando a distribuição é conhecida."""
    debian, arch = _PACKAGES[component]
    kind = name or family()
    if kind == "arch":
        return f"instale com: sudo pacman -S {arch}"
    if kind == "debian":
        return f"instale com: sudo apt-get install {debian}"
    return f"instale o pacote '{debian}' pelo gerenciador da sua distribuição"
