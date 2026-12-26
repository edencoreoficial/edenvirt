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

# componente -> (pacote no Debian e derivados, no Arch e derivados, no Fedora)
_PACKAGES = {
    "qemu": ("qemu-system-x86", "qemu-desktop", "qemu-system-x86"),
    "qemu-img": ("qemu-utils", "qemu-img", "qemu-img"),
    "firmware": ("ovmf", "edk2-ovmf", "edk2-ovmf"),
    "socat": ("socat", "socat", "socat"),
    "viewer": ("virt-viewer", "virt-viewer", "virt-viewer"),
}


def parse_os_release(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and not key.startswith("#"):
            values[key] = value.strip().strip("\"'")
    return values


def family(candidates: tuple[Path, ...] = _OS_RELEASE) -> str:
    """ "debian", "arch", "fedora" ou "other". ID_LIKE cobre os derivados (Manjaro, Mint, Nobara).

    RHEL, AlmaLinux e Rocky declaram `fedora` no ID_LIKE, mas ainda não são suportados.
    """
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
        if "fedora" in names and not names & {"rhel", "centos"}:
            return "fedora"
        return "other"
    return "other"


def install_hint(component: str, name: str | None = None) -> str:
    """Frase "instale o pacote X", com o comando quando a distribuição é conhecida."""
    debian, arch, fedora = _PACKAGES[component]
    kind = name or family()
    if kind == "arch":
        return f"instale com: sudo pacman -S {arch}"
    if kind == "fedora":
        return f"instale com: sudo dnf install {fedora}"
    if kind == "debian":
        return f"instale com: sudo apt-get install {debian}"
    return f"instale o pacote '{debian}' pelo gerenciador da sua distribuição"
