"""Pacote .deb: conteúdo, permissões, dependências e saída reprodutível."""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "packaging" / "build-deb.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("dpkg-deb") is None or os.getuid() == 0,
    reason="precisa do dpkg-deb e de um usuário comum (o script recusa root)",
)


def build(dist: Path) -> Path:
    env = {**os.environ, "EDENVIRT_DIST": str(dist)}
    subprocess.run([str(BUILD)], check=True, capture_output=True, text=True, env=env)  # noqa: S603
    debs = list(dist.glob("edenvirt_*_all.deb"))
    assert len(debs) == 1
    return debs[0]


def dpkg(*args: str) -> str:
    return subprocess.run(  # noqa: S603
        ["dpkg-deb", *args], check=True, capture_output=True, text=True
    ).stdout


@pytest.fixture(scope="module")
def deb(tmp_path_factory) -> Path:
    return build(tmp_path_factory.mktemp("dist"))


def test_control_fields(deb):
    control = dpkg("-f", str(deb))
    assert "Package: edenvirt" in control and "Architecture: all" in control
    version = re.search(r'^version = "(.*)"$', (ROOT / "pyproject.toml").read_text(), re.M)
    assert f"Version: {version.group(1).replace('.dev', '~dev')}" in control
    depends = re.search(r"^Depends: (.*)$", control, re.M).group(1)
    for needed in (
        "python3 (>= 3.11)",
        "qemu-system-x86",
        "qemu-utils",
        "ovmf",
        "socat",
        "iproute2",
    ):
        assert needed in depends
    assert "python3-pyside6.qtwidgets" in control  # GUI vem como recomendada


def test_contents_and_permissions(deb):
    listing = dpkg("-c", str(deb)).splitlines()
    entries = {line.split()[-1].lstrip("."): line for line in listing}
    for path in (
        "/usr/bin/edenvirt",
        "/usr/bin/edenvirtd",
        "/usr/bin/edenvirt-gui",
        "/usr/sbin/edenvirt-net",
        "/usr/lib/systemd/system/edenvirt-net.service",
        "/usr/share/applications/edenvirt.desktop",
        "/usr/share/icons/hicolor/48x48/apps/edenvirt.png",
        "/usr/share/icons/hicolor/256x256/apps/edenvirt.png",
        "/usr/lib/python3/dist-packages/edenvirt/gui/resources/edencore-logo-claro.png",
        "/usr/share/man/man1/edenvirt.1.gz",
        "/usr/share/man/man8/edenvirt-net.8.gz",
        "/usr/lib/python3/dist-packages/edenvirt/cli/main.py",
    ):
        assert path in entries, path
    for line in listing:
        mode, owner = line.split()[0], line.split()[1]
        assert owner == "root/root", line
        assert mode[5] == "-" and mode[8] == "-", f"gravável por grupo ou outros: {line}"
    assert "__pycache__" not in "".join(listing)
    assert entries["/usr/sbin/edenvirt-net"].startswith("-rwxr-xr-x")


def test_systemd_unit_points_to_the_installed_path(deb, tmp_path):
    subprocess.run(["dpkg-deb", "-x", str(deb), str(tmp_path)], check=True)  # noqa: S603
    unit = (tmp_path / "usr/lib/systemd/system/edenvirt-net.service").read_text()
    assert "ExecStart=/usr/sbin/edenvirt-net apply" in unit
    assert "/usr/local/sbin" not in unit
    launcher = (tmp_path / "usr/bin/edenvirtd").read_text()
    assert launcher.startswith("#!/usr/bin/python3\n") and "edenvirt.daemon.__main__" in launcher


def test_boot_service_can_hand_the_bridge_device_to_the_user(deb, tmp_path):
    subprocess.run(["dpkg-deb", "-x", str(deb), str(tmp_path)], check=True)  # noqa: S603
    unit = (tmp_path / "usr/lib/systemd/system/edenvirt-net.service").read_text()
    assert "\nCapabilityBoundingSet=CAP_NET_ADMIN CAP_CHOWN\n" in unit
    script = (tmp_path / "usr/sbin/edenvirt-net").read_text()
    # Sem CAP_FOWNER, o chmod só funciona enquanto o dispositivo ainda é do root.
    assert script.index('chmod 600 -- "${device}"') < script.index('chown -- "${user}" "${device}"')


def test_maintainer_scripts_do_not_touch_network_or_services(deb, tmp_path):
    subprocess.run(["dpkg-deb", "-e", str(deb), str(tmp_path)], check=True)  # noqa: S603
    for name in ("postinst", "prerm", "postrm"):
        text = (tmp_path / name).read_text()
        for forbidden in (
            "systemctl enable",
            "systemctl start",
            "ip link",
            "nft",
            "iptables",
            "useradd",
        ):
            assert forbidden not in text, f"{name}: {forbidden}"


def test_prerm_disables_unit_only_on_remove(deb, tmp_path):
    subprocess.run(["dpkg-deb", "-e", str(deb), str(tmp_path)], check=True)  # noqa: S603
    text = (tmp_path / "prerm").read_text()
    assert "systemctl disable edenvirt-net.service" in text
    assert "remove|deconfigure" in text
    assert "upgrade" not in text


def test_build_is_reproducible(deb, tmp_path):
    again = build(tmp_path / "again")
    assert deb.read_bytes() == again.read_bytes()
