"""Suporte a Arch e derivados: detecção, firmware, instalador e PKGBUILD."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

from edenvirt.platforms import distro

ROOT = Path(__file__).resolve().parent.parent
posix_only = pytest.mark.skipif(os.name == "nt", reason="precisa de bash")


def release(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "os-release"
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ID=arch\n", "arch"),
        ('ID=cachyos\nID_LIKE="arch"\n', "arch"),
        ("ID=manjaro\nID_LIKE=arch\n", "arch"),
        ("ID=debian\n", "debian"),
        ('ID=linuxmint\nID_LIKE="ubuntu debian"\n', "debian"),
        ("ID=opensuse\n", "other"),
        ("ID=notarch\n", "other"),
    ],
)
def test_family(tmp_path, text, expected):
    assert distro.family((release(tmp_path, text),)) == expected


def test_family_without_file(tmp_path):
    assert distro.family((tmp_path / "nao-existe",)) == "other"


def test_hints_use_the_right_manager():
    assert distro.install_hint("firmware", "arch") == "instale com: sudo pacman -S edk2-ovmf"
    assert distro.install_hint("qemu", "debian").endswith("apt-get install qemu-system-x86")
    assert "apt-get" not in distro.install_hint("viewer", "other")


@posix_only
def test_arch_firmware_path():
    from edenvirt.platforms.linux import LinuxPlatform

    assert (
        "/usr/share/edk2/x64/OVMF_CODE.4m.fd",
        "/usr/share/edk2/x64/OVMF_VARS.4m.fd",
    ) in LinuxPlatform().ovmf_candidates()


def run_installer(tmp_path: Path, os_release: str, body: str) -> subprocess.CompletedProcess[str]:
    script = f'source "{ROOT}/install.sh"; check_os "{release(tmp_path, os_release)}"; {body}'
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=False)


@posix_only
def test_installer_uses_pacman_only_for_missing(tmp_path):
    fakes = 'pacman() { [[ "$2" != edk2-ovmf ]]; }; sudo() { echo "SUDO $*"; }; install_packages'
    done = run_installer(tmp_path, "ID=cachyos\nID_LIKE=arch\n", fakes)
    assert done.returncode == 0, done.stderr
    assert "SUDO pacman -S --needed edk2-ovmf\n" in done.stdout
    assert "apt-get" not in done.stdout


@posix_only
def test_installer_refuses_unknown_system(tmp_path):
    done = run_installer(tmp_path, "ID=opensuse\n", "true")
    assert done.returncode == 1 and "não suportado" in done.stderr


def test_pkgbuild_version_matches_project():
    project = re.search(r'^version = "(.*)"$', (ROOT / "pyproject.toml").read_text("utf-8"), re.M)
    pkgbuild = (ROOT / "packaging/arch/PKGBUILD").read_text("utf-8")
    assert f"pkgver={project.group(1).replace('.dev', 'dev')}\n" in pkgbuild


@posix_only
def test_pkgbuild_package_tree(tmp_path):
    """Roda o package() sem o makepkg e confere os caminhos que o polkit e o systemd usam."""
    pkg = tmp_path / "pkg"
    script = (
        f'set -e; startdir="{ROOT}/packaging/arch"; pkgdir="{pkg}"; '
        'source "$startdir/PKGBUILD"; python() { python3 "$@"; }; package'
    )
    done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert os.access(pkg / "usr/bin/edenvirt-net", os.X_OK)
    unit = (pkg / "usr/lib/systemd/system/edenvirt-net.service").read_text()
    assert "ExecStart=/usr/bin/edenvirt-net apply" in unit
    policy = pkg / "usr/share/polkit-1/actions/br.com.edencore.edenvirt.policy"
    assert ">/usr/bin/edenvirt-net<" in policy.read_text()
    assert (pkg / "usr/bin/edenvirtd").read_text().startswith("#!/usr/bin/python\n")
    assert list(pkg.rglob("*.pyc"))
    assert (pkg / "usr/lib/edenvirt/edenvirt/__init__.py").is_file()
    assert not (pkg / "usr/lib/python3").exists()
    launcher = (pkg / "usr/bin/edenvirt").read_text()
    assert 'os.environ["PYTHONPATH"] = "/usr/lib/edenvirt"' in launcher


def test_pkgbuild_is_not_tied_to_a_python_minor_version():
    pkgbuild = (ROOT / "packaging/arch/PKGBUILD").read_text("utf-8")
    assert "python<" not in pkgbuild
    assert "/usr/lib/python" not in pkgbuild
