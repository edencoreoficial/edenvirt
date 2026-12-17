import json
import shutil
import subprocess
from pathlib import Path

import pytest

from edenvirt.backend import disk
from edenvirt.backend.qemu import BackendSettings
from edenvirt.core.errors import BackendError, ValidationError

SETTINGS = BackendSettings(qemu_img="qemu-img", accel="tcg")


class Recorder:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.calls = []
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr

    def __call__(self, args, **kwargs):
        self.calls.append(args)
        if args[1] == "create":
            Path(args[4]).write_bytes(b"")
        return subprocess.CompletedProcess(args, self.returncode, self.stdout, self.stderr)


@pytest.fixture
def rec(monkeypatch):
    recorder = Recorder()
    monkeypatch.setattr(disk.subprocess, "run", recorder)
    return recorder


def test_create_disk_is_idempotent(tmp_path, rec):
    path = tmp_path / "d" / "disk.qcow2"
    assert disk.create_disk(path, 10, SETTINGS) is True
    assert rec.calls == [["qemu-img", "create", "-f", "qcow2", str(path), "10G"]]
    assert oct(path.stat().st_mode & 0o777) == "0o600"
    assert disk.create_disk(path, 10, SETTINGS) is False
    assert len(rec.calls) == 1


def test_snapshot_commands(tmp_path, rec):
    path = tmp_path / "disk.qcow2"
    disk.create_snapshot(path, "antes", SETTINGS)
    disk.apply_snapshot(path, "antes", SETTINGS)
    disk.delete_snapshot(path, "antes", SETTINGS)
    assert [c[1:3] for c in rec.calls] == [
        ["snapshot", "-c"],
        ["snapshot", "-a"],
        ["snapshot", "-d"],
    ]
    assert all(c[-2] == "antes" and c[-1] == str(path) for c in rec.calls)


def test_invalid_input_never_runs_qemu_img(tmp_path, rec):
    with pytest.raises(ValidationError):
        disk.create_snapshot(tmp_path / "d.qcow2", "a;rm -rf", SETTINGS)
    with pytest.raises(ValidationError):
        disk.create_snapshot("relativo.qcow2", "ok", SETTINGS)
    with pytest.raises(ValidationError):
        disk.create_disk(tmp_path / "d.qcow2", 0, SETTINGS)
    assert rec.calls == []


def test_list_snapshots(tmp_path, rec):
    rec.stdout = json.dumps(
        {"snapshots": [{"id": "1", "name": "antes", "date-sec": 1700000000, "vm-state-size": 0}]}
    )
    snaps = disk.list_snapshots(tmp_path / "d.qcow2", SETTINGS)
    assert [(s.name, s.created_at) for s in snaps] == [("antes", 1700000000)]
    assert "--force-share" in rec.calls[0]


def test_failure_and_missing_binary(tmp_path, monkeypatch, rec):
    rec.returncode, rec.stderr = 1, "Failed to get write lock"
    with pytest.raises(BackendError, match="write lock"):
        disk.create_snapshot(tmp_path / "d.qcow2", "x", SETTINGS)

    def missing(*a, **k):
        raise FileNotFoundError

    monkeypatch.setattr(disk.subprocess, "run", missing)
    with pytest.raises(BackendError, match="qemu-utils"):
        disk.create_snapshot(tmp_path / "d.qcow2", "x", SETTINGS)


GIB = 2**30


def test_grow_disk_runs_resize_only_when_bigger(tmp_path, rec):
    rec.stdout = json.dumps({"virtual-size": 1 * GIB})
    path = tmp_path / "disk.qcow2"
    assert disk.grow_disk(path, 2, SETTINGS) is True
    assert [c[1] for c in rec.calls] == ["info", "resize"]
    assert rec.calls[1][-3:] == ["qcow2", str(path), "2G"] or rec.calls[1][-1] == "2G"
    assert "-f" in rec.calls[1] and "--shrink" not in rec.calls[1]


def test_grow_disk_is_idempotent_for_same_size(tmp_path, rec):
    rec.stdout = json.dumps({"virtual-size": 2 * GIB})
    assert disk.grow_disk(tmp_path / "disk.qcow2", 2, SETTINGS) is False
    assert [c[1] for c in rec.calls] == ["info"]  # o qemu-img recusaria o mesmo tamanho


def test_grow_disk_refuses_to_shrink(tmp_path, rec):
    rec.stdout = json.dumps({"virtual-size": 4 * GIB})
    with pytest.raises(BackendError, match="só pode aumentar"):
        disk.grow_disk(tmp_path / "disk.qcow2", 2, SETTINGS)
    assert [c[1] for c in rec.calls] == ["info"]


def test_grow_disk_validates_input_before_running(tmp_path, rec):
    with pytest.raises(ValidationError):
        disk.grow_disk(tmp_path / "d.qcow2", 0, SETTINGS)
    with pytest.raises(ValidationError):
        disk.grow_disk("relativo.qcow2", 5, SETTINGS)
    assert rec.calls == []


def test_virtual_size_rejects_unexpected_output(tmp_path, rec):
    rec.stdout = json.dumps({"format": "qcow2"})
    with pytest.raises(BackendError, match="tamanho do disco"):
        disk.virtual_size_bytes(tmp_path / "d.qcow2", SETTINGS)
    rec.stdout = "[]"
    with pytest.raises(BackendError, match="saída inesperada"):
        disk.virtual_size_bytes(tmp_path / "d.qcow2", SETTINGS)


@pytest.mark.skipif(shutil.which("qemu-img") is None, reason="qemu-img não instalado")
def test_grow_disk_with_real_qemu_img(tmp_path):
    path = tmp_path / "real.qcow2"
    assert disk.create_disk(path, 1, SETTINGS) is True
    disk.create_snapshot(path, "antes", SETTINGS)
    assert disk.grow_disk(path, 2, SETTINGS) is True  # funciona mesmo com snapshot
    assert disk.virtual_size_bytes(path, SETTINGS) == 2 * GIB
    assert disk.grow_disk(path, 2, SETTINGS) is False
    with pytest.raises(BackendError, match="só pode aumentar"):
        disk.grow_disk(path, 1, SETTINGS)
    disk.apply_snapshot(path, "antes", SETTINGS)  # o snapshot antigo devolve o tamanho antigo
    assert disk.virtual_size_bytes(path, SETTINGS) == 1 * GIB
