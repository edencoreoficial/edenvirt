"""Suporte ao Fedora: detecção, instalador e spec do RPM."""

from __future__ import annotations

import re
import subprocess

import pytest
from test_arch import ROOT, posix_only, release, run_installer

from edenvirt.platforms import distro


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ID=fedora\n", "fedora"),
        ('ID=nobara\nID_LIKE="fedora"\n', "fedora"),
        ('ID="rhel"\nID_LIKE="fedora"\n', "other"),
        ('ID="almalinux"\nID_LIKE="rhel centos fedora"\n', "other"),
        ('ID="rocky"\nID_LIKE="rhel centos fedora"\n', "other"),
    ],
)
def test_family(tmp_path, text, expected):
    assert distro.family((release(tmp_path, text),)) == expected


def test_hint_uses_dnf():
    assert distro.install_hint("firmware", "fedora") == "instale com: sudo dnf install edk2-ovmf"


@posix_only
def test_installer_uses_dnf_only_for_missing(tmp_path):
    fakes = 'rpm() { [[ "$3" != edk2-ovmf ]]; }; sudo() { echo "SUDO $*"; }; install_packages'
    done = run_installer(tmp_path, "ID=fedora\n", fakes)
    assert done.returncode == 0, done.stderr
    assert "SUDO dnf install -y edk2-ovmf\n" in done.stdout
    assert "apt-get" not in done.stdout


@posix_only
def test_installer_refuses_rhel_family(tmp_path):
    done = run_installer(tmp_path, 'ID=rocky\nID_LIKE="rhel centos fedora"\n', "true")
    assert done.returncode == 1 and "ainda não é suportado" in done.stderr


def test_spec_version_matches_project():
    project = re.search(r'^version = "(.*)"$', (ROOT / "pyproject.toml").read_text("utf-8"), re.M)
    spec = (ROOT / "packaging/rpm/edenvirt.spec").read_text("utf-8")
    found = re.search(r"^Version:\s+(\S+)$", spec, re.M)
    assert found.group(1) == project.group(1).replace(".dev", "~dev")


@posix_only
def test_spec_launchers_and_paths():
    """O spec usa o mesmo caminho de código e os mesmos caminhos do polkit e do systemd."""
    spec = (ROOT / "packaging/rpm/edenvirt.spec").read_text("utf-8")
    assert "%global libroot %{_prefix}/lib/edenvirt" in spec
    assert 'os.environ["PYTHONPATH"]' in spec
    assert "s#/usr/sbin/edenvirt-net#%{_bindir}/edenvirt-net#g" in spec
    done = subprocess.run(
        ["bash", "-n", str(ROOT / "install.sh")], capture_output=True, check=False
    )
    assert done.returncode == 0
