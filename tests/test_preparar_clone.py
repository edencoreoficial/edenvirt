"""Script que troca a identidade de um Linux clonado, sobre uma raiz falsa."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "edenvirt-preparar-clone"
UUID = "11111111-2222-4333-8444-555555555555"
OLD_ID = "a" * 32
TOOLS = ("bash", "ssh-keygen", "awk")
pytestmark = pytest.mark.skipif(
    os.name == "nt" or any(shutil.which(t) is None for t in TOOLS),
    reason="precisa de bash, awk e ssh-keygen",
)
# Só o que exige um sistema de verdade é trocado: root, detecção de VM e o systemd.
FAKES = """
id() { echo 0; }
systemd-detect-virt() { return "${NOT_A_VM:-0}"; }
systemd-machine-id-setup() { printf 'b%.0s' {1..32} >"${SYSROOT}/etc/machine-id"; }
"""


@pytest.fixture
def root(tmp_path: Path) -> Path:
    files = {
        "etc/machine-id": OLD_ID + "\n",
        "var/lib/dbus/machine-id": OLD_ID + "\n",
        "etc/hostname": "modelo\n",
        "etc/hosts": "127.0.0.1\tlocalhost\n127.0.1.1\tmodelo.lan modelo\n192.0.2.5\tservidor\n",
        "etc/ssh/ssh_host_ed25519_key": "chave privada antiga\n",
        "etc/ssh/ssh_host_ed25519_key.pub": "chave publica antiga\n",
        "etc/ssh/sshd_config": "Port 22\n",
        "var/lib/dhcp/dhclient.eth0.leases": "lease\n",
        "sys/class/dmi/id/product_uuid": UUID + "\n",
    }
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return tmp_path


def run(root: Path, *args: str, before: str = "", stdin: str = "") -> subprocess.CompletedProcess:
    body = f'source "{SCRIPT}"; SYSROOT="{root}"; {FAKES}\n{before}\nmain "$@"'
    return subprocess.run(
        ["bash", "-c", body, "teste", *args], input=stdin, capture_output=True, text=True
    )


def test_changes_the_identity_and_keeps_a_private_backup(root):
    done = run(root, "web-02", "--yes")
    assert done.returncode == 0, done.stderr
    key = root / "etc/ssh/ssh_host_ed25519_key"
    assert "OPENSSH PRIVATE KEY" in key.read_text() and key.stat().st_mode & 0o777 == 0o600
    assert key.with_suffix(".pub").stat().st_mode & 0o777 == 0o644
    publics = list((root / "etc/ssh").glob("ssh_host_*_key.pub"))
    assert publics and all(p.read_text().endswith(" root@web-02\n") for p in publics)
    assert (root / "etc/machine-id").read_text().strip() == "b" * 32
    assert os.readlink(root / "var/lib/dbus/machine-id") == "/etc/machine-id"
    assert (root / "etc/hostname").read_text() == "web-02\n"
    assert (root / "etc/hosts").read_text() == (
        "127.0.0.1\tlocalhost\n127.0.1.1\tweb-02\n192.0.2.5\tservidor\n"
    )
    assert (root / "etc/ssh/sshd_config").read_text() == "Port 22\n"
    assert not (root / "var/lib/dhcp/dhclient.eth0.leases").exists()
    assert not list((root / "etc/ssh").glob(".novas-*"))
    (backup,) = (root / "var/backups").iterdir()
    assert backup.stat().st_mode & 0o777 == 0o700
    assert (backup / "etc/machine-id").read_text() == OLD_ID + "\n"
    assert (backup / "etc/ssh/ssh_host_ed25519_key").read_text() == "chave privada antiga\n"
    assert (backup / "etc").stat().st_mode == (root / "etc").stat().st_mode  # ver Rollback
    log = (root / "var/log/edenvirt-preparar-clone.log").read_text()
    assert "PRIVATE" not in log + done.stdout and "chave" not in done.stderr


def test_second_run_does_nothing_but_a_clone_of_the_clone_runs(root):
    assert run(root, "web-02", "--yes").returncode == 0
    key = (root / "etc/ssh/ssh_host_ed25519_key").read_text()
    again = run(root, "web-02", "--yes")
    assert again.returncode == 0 and "já foi preparado" in again.stdout
    assert (root / "etc/ssh/ssh_host_ed25519_key").read_text() == key
    (root / "sys/class/dmi/id/product_uuid").write_text(UUID.replace("1", "9") + "\n")
    assert run(root, "web-03", "--yes").returncode == 0
    assert (root / "etc/ssh/ssh_host_ed25519_key").read_text() != key
    assert (root / "etc/hostname").read_text() == "web-03\n"


@pytest.mark.parametrize("bad", ["", "-x", "Web", "a b", "a;reboot", "a" * 64, "fim-"])
def test_invalid_hostname_changes_nothing(root, bad):
    done = run(root, bad, "--yes")
    assert done.returncode == 1 and (root / "etc/hostname").read_text() == "modelo\n"
    assert not (root / "var/backups").exists()


def test_refuses_outside_a_vm_and_without_confirmation(root):
    done = run(root, "web-02", "--yes", before="NOT_A_VM=1")
    assert done.returncode == 1 and "não é uma máquina virtual" in done.stderr
    done = run(root, "web-02", stdin="s\n")
    assert done.returncode == 1 and "nada foi alterado" in done.stderr
    assert (root / "etc/machine-id").read_text() == OLD_ID + "\n"


def test_ssh_failure_keeps_the_old_keys(root):
    done = run(root, "web-02", "--yes", before="ssh-keygen() { return 1; }")
    assert done.returncode == 1 and "continuam no lugar" in done.stderr
    key = root / "etc/ssh/ssh_host_ed25519_key"
    assert key.read_text() == "chave privada antiga\n"
    assert not list((root / "etc/ssh").glob(".novas-*"))


def test_old_ssh_keygen_still_gets_new_keys(root):
    # Antes do OpenSSH 7.8 o `-c` recusa chaves em formato PEM: só o rótulo fica como estava.
    fake = 'ssh-keygen() { [[ " $* " != *" -c "* ]] && command ssh-keygen "$@"; }'
    done = run(root, "web-02", "--yes", before=fake)
    assert done.returncode == 0 and "mantido" in done.stdout
    assert "OPENSSH PRIVATE KEY" in (root / "etc/ssh/ssh_host_ed25519_key").read_text()
    assert (root / "etc/hostname").read_text() == "web-02\n"


def test_machine_id_failure_restores_the_old_one(root):
    done = run(root, "web-02", "--yes", before="systemd-machine-id-setup() { return 1; }")
    assert done.returncode == 1
    assert (root / "etc/machine-id").read_text() == OLD_ID + "\n"


def test_documented_rollback_restores_the_original(root):
    mode = (root / "etc").stat().st_mode
    assert run(root, "web-02", "--yes").returncode == 0
    (backup,) = (root / "var/backups").iterdir()
    subprocess.run(["cp", "-af", f"{backup}/etc/.", f"{root}/etc/"], check=True)
    assert (root / "etc").stat().st_mode == mode
    assert (root / "etc/machine-id").read_text() == OLD_ID + "\n"
    assert (root / "etc/hostname").read_text() == "modelo\n"
    assert (root / "etc/ssh/ssh_host_ed25519_key").read_text() == "chave privada antiga\n"
