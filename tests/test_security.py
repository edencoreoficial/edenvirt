"""Regressões do relatório RH-2026-1225-EDV (A-01, A-02 e A-03)."""

from __future__ import annotations

import io
import json
import os
import socket
import subprocess
import tarfile
import threading
import time
from pathlib import Path

import pytest

import edenvirt
from edenvirt.backend import netswitch, vmarchive
from edenvirt.backend.qemu import BackendSettings
from edenvirt.core.errors import ValidationError
from edenvirt.daemon import server, transport
from edenvirt.platforms import current, search

_SRC = str(Path(edenvirt.__file__).resolve().parents[1])


# -- A-01: nada vem da pasta atual ----------------------------------------------
def _plant(folder: Path) -> Path:
    """Pacote 'edenvirt' falso, que deixa um marcador se for importado."""
    marker = folder / "PWNED"
    package = folder / "edenvirt"
    for directory in (package, package / "daemon", package / "backend"):
        directory.mkdir(parents=True)
        (directory / "__init__.py").write_text("")
    payload = f"open({str(marker)!r}, 'w').write('x')\n"
    (package / "daemon" / "__main__.py").write_text(payload)
    (package / "backend" / "switch.py").write_text(payload)
    return marker


@pytest.mark.parametrize("launcher", ["daemon", "switch"])
def test_child_process_ignores_package_in_current_folder(tmp_path, launcher):
    marker = _plant(tmp_path)
    if launcher == "daemon":
        cmd = current().daemon_command()
    else:
        cmd = netswitch.switch_command(tmp_path / "s.sock")
    env = {**os.environ, "PYTHONPATH": _SRC}
    subprocess.run([*cmd, "--help"], cwd=tmp_path, env=env, capture_output=True, check=False)
    assert not marker.exists()


def test_find_program_skips_current_and_relative_folders(tmp_path, monkeypatch):
    for folder in (tmp_path, tmp_path / "rel", tmp_path / "bin"):
        folder.mkdir(exist_ok=True)
    for folder in (tmp_path, tmp_path / "rel", tmp_path / "bin"):
        tool = folder / "ferramenta"
        tool.write_text("")
        tool.chmod(0o755)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", os.pathsep.join(["", ".", "rel"]))
    assert search.find_program("ferramenta") is None
    monkeypatch.setenv("PATH", os.pathsep.join(["", ".", "rel", str(tmp_path / "bin")]))
    assert search.find_program("ferramenta") == str(tmp_path / "bin" / "ferramenta")


def test_find_program_skips_unreadable_folder(tmp_path, monkeypatch):
    def denied(_self):
        raise PermissionError("sem permissão")

    monkeypatch.setattr(search.Path, "is_file", denied)
    monkeypatch.setenv("PATH", str(tmp_path))
    assert search.find_program("ferramenta") is None


@pytest.mark.parametrize("name", ["", "a/b", "a\\b", "..", "C:x"])
def test_find_program_refuses_paths(name):
    with pytest.raises(ValueError, match="nome de programa"):
        search.find_program(name)


# -- A-02: arquivo .evm esparso ---------------------------------------------------
def _sparse_archive(tmp_path: Path, tar_format: str) -> Path:
    disk = tmp_path / vmarchive.DISK
    with disk.open("wb") as handle:
        handle.truncate(200 * 1024 * 1024)
    manifest = vmarchive.Manifest(
        name="poc",
        os_type="linux",
        memory_mb=512,
        cpus=1,
        uefi=False,
        disk_gb=1,
        network_mode="nat",
        internal="",
        disk_sha256="0" * 64,
        disk_bytes=disk.stat().st_size,
        vars_sha256="",
        vars_bytes=0,
    )
    (tmp_path / vmarchive.MANIFEST).write_bytes(vmarchive._dump_manifest(manifest))
    target = tmp_path / "poc.evm"
    done = subprocess.run(
        [
            "tar",
            f"--format={tar_format}",
            "-S",
            "-cf",
            str(target),
            "-C",
            str(tmp_path),
            vmarchive.MANIFEST,
            vmarchive.DISK,
        ],
        capture_output=True,
        check=False,
    )
    if done.returncode != 0 or target.stat().st_size > 1024 * 1024:
        pytest.skip("este tar ou sistema de arquivos não gera membro esparso")
    disk.unlink()
    return target


@pytest.mark.parametrize("tar_format", ["gnu", "posix"])
def test_sparse_member_is_refused_before_writing(tmp_path, tar_format):
    archive = _sparse_archive(tmp_path, tar_format)
    out = tmp_path / "out"
    out.mkdir()
    settings = BackendSettings(qemu_binary="x", qemu_img="x", accel="tcg")
    with pytest.raises(ValidationError, match="esparso"):
        vmarchive.extract(archive, out, settings)
    assert list(out.iterdir()) == []


def test_import_needs_free_space_before_writing(tmp_path, monkeypatch):
    manifest = b"x" * 10
    archive = tmp_path / "a.evm"
    with tarfile.open(archive, "w") as tar:
        for name, body in ((vmarchive.MANIFEST, manifest), (vmarchive.DISK, b"d" * 4096)):
            info = tarfile.TarInfo(name)
            info.size = len(body)
            tar.addfile(info, io.BytesIO(body))
    with tarfile.open(archive, "r:") as tar:
        members = vmarchive._members(tar)

    class Usage:
        free = 1024

    monkeypatch.setattr(vmarchive.shutil, "disk_usage", lambda _p: Usage())
    with pytest.raises(ValidationError, match="espaço livre"):
        vmarchive._check_free_space(members[1:], tmp_path)


# -- A-03: conexões sem autenticação ----------------------------------------------
@pytest.fixture
def tcp_server(tmp_path, monkeypatch):
    monkeypatch.setattr(transport, "is_tcp", lambda: True)
    monkeypatch.setattr(type(current()), "peer_is_self", lambda _self, _conn: True)
    monkeypatch.setattr(transport, "_AUTH_TIMEOUT", 0.6)
    daemon = server.DaemonServer(tmp_path / "ep", None)
    thread = threading.Thread(target=daemon.serve_forever, daemon=True)
    thread.start()
    yield daemon
    daemon.shutdown()
    daemon.server_close()


def _closed(conn: socket.socket, timeout: float) -> bool:
    conn.settimeout(timeout)
    try:
        return conn.recv(1) == b""
    except TimeoutError:
        return False
    except OSError:
        return True


def test_auth_has_a_total_deadline(tcp_server):
    with socket.create_connection(tcp_server.server_address) as conn:
        started = time.monotonic()
        closed = False
        while not closed and time.monotonic() - started < 4:
            try:
                conn.sendall(b"{")  # um byte por vez: cada leitura "anda", o total não
            except OSError:
                closed = True
                break
            closed = _closed(conn, 0.2)
        assert closed
        assert time.monotonic() - started < 3


def test_unauthenticated_connections_are_limited(tcp_server, monkeypatch):
    monkeypatch.setattr(transport, "_AUTH_TIMEOUT", 5.0)
    held = [
        socket.create_connection(tcp_server.server_address) for _ in range(server.MAX_PENDING_AUTH)
    ]
    try:
        with socket.create_connection(tcp_server.server_address) as extra:
            assert _closed(extra, 2.0)
    finally:
        for conn in held:
            conn.close()


def test_pending_slot_is_returned_after_authentication(tcp_server):
    token = tcp_server.token
    for _ in range(server.MAX_PENDING_AUTH * 3):
        with socket.create_connection(tcp_server.server_address, timeout=5) as conn:
            conn.sendall((json.dumps({"auth": token}) + "\n").encode() + b"lixo\n")
            assert conn.recv(4096)  # passou da autenticação: veio a resposta de erro
