import json
import subprocess
from pathlib import Path

import pytest

from edenvm_manager.backend import disk
from edenvm_manager.backend.qemu import BackendSettings
from edenvm_manager.core.errors import BackendError, ValidationError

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
