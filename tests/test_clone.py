"""Clone de VM: cópia independente, com identidade própria e sem sobra em caso de falha."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import create_vm_with_disk
from test_cli import edenvirt  # noqa: F401  (fixture)

from edenvirt.backend import disk
from edenvirt.backend.layout import VMRuntime
from edenvirt.backend.qemu import build_command
from edenvirt.core.errors import BackendError, StoreError, ValidationError
from edenvirt.core.models import VMConfig

needs_qemu_img = pytest.mark.skipif(shutil.which("qemu-img") is None, reason="precisa do qemu-img")
ZERO = "00000000-0000-0000-0000-000000000000"


def call(env, method, **params):
    return env.service.handle(method, params)


def qemu_img(*args: object) -> str:
    done = subprocess.run(["qemu-img", *map(str, args)], check=True, capture_output=True, text=True)
    return done.stdout


@pytest.fixture
def fake_copy(monkeypatch):
    """Troca o qemu-img por uma cópia simples, para testar só a regra do serviço."""
    monkeypatch.setattr(disk, "list_snapshots", lambda *_: [])
    monkeypatch.setattr(disk, "copy_disk", lambda src, dst, _s: shutil.copyfile(src, dst))


def make(svc, name="orig", content=b"disco", **extra) -> dict:
    info = create_vm_with_disk(svc, name, **extra)
    path = Path(info["disk"]["path"])
    path.write_bytes(content)
    (path.parent / "OVMF_VARS.fd").write_bytes(b"vars da vm")
    return info


def leftovers(svc) -> list[str]:
    return sorted(p.name for p in (svc.data_root / "vms").iterdir())


# -- identidade ---------------------------------------------------------------
def test_new_vm_has_its_own_uuid_and_qemu_receives_it(svc):
    first = create_vm_with_disk(svc, "a")
    second = create_vm_with_disk(svc, "b")
    assert first["uuid"] != second["uuid"] and ZERO not in (first["uuid"], second["uuid"])
    vm = VMConfig.from_dict({k: v for k, v in first.items() if k != "state"})
    rt = VMRuntime.for_vm("a", runtime_root=svc.run_root / "r", data_root=svc.data_root)
    cmd = build_command(vm, rt, svc.settings)
    assert cmd[cmd.index("-uuid") + 1] == first["uuid"]


def test_vm_from_older_version_stays_without_uuid():
    data = VMConfig.create("a", "windows", 2048, 2, 20, data_root=Path("/d")).to_dict()
    del data["uuid"]
    old = VMConfig.from_dict(data)
    assert old.uuid == "" and "uuid" not in old.to_dict()


@pytest.mark.parametrize("bad", ["", ZERO, "x", 1, "1" * 32])
def test_uuid_in_config_is_validated(bad):
    data = VMConfig.create("a", "linux", 2048, 2, 20, data_root=Path("/d")).to_dict()
    with pytest.raises(ValidationError):
        VMConfig.from_dict({**data, "uuid": bad})


# -- vm.clone -------------------------------------------------------------------
def test_clone_copies_data_and_changes_identity(svc, fake_copy):
    call(svc, "network.create", name="lab")
    orig = make(svc, internal="lab", memory_mb=2048)
    clone = call(svc, "vm.clone", name="orig", new_name="copia")
    folder = svc.data_root / "vms" / "copia"
    assert clone["source"] == "orig" and clone["state"] == "stopped"
    assert clone["disk"]["path"] == str(folder / "disk.qcow2")
    assert (folder / "disk.qcow2").read_bytes() == b"disco"
    assert (folder / "OVMF_VARS.fd").read_bytes() == b"vars da vm"
    assert folder.stat().st_mode & 0o777 == 0o700
    assert (folder / "OVMF_VARS.fd").stat().st_mode & 0o777 == 0o600
    assert clone["uuid"] != orig["uuid"]
    assert clone["network"]["mac"] != orig["network"]["mac"]
    assert clone["internal"]["network"] == "lab"
    assert clone["internal"]["mac"] != orig["internal"]["mac"]
    same = ("os_type", "memory_mb", "cpus", "uefi")
    assert {k: clone[k] for k in same} == {k: orig[k] for k in same}
    assert call(svc, "vm.get", name="orig") == orig  # o original não muda
    assert leftovers(svc) == ["copia", "orig"]


@pytest.mark.parametrize(
    ("os_type", "word"), [("linux", "machine-id"), ("windows", "Sysprep"), ("other", "licença")]
)
def test_clone_warns_about_guest_identity(svc, fake_copy, os_type, word):
    make(svc, os_type=os_type)
    warnings = call(svc, "vm.clone", name="orig", new_name="copia")["warnings"]
    assert len(warnings) == 1 and word in warnings[0]


def test_clone_of_vm_without_disk_copies_only_the_config(svc):
    info = create_vm_with_disk(svc, "orig")
    Path(info["disk"]["path"]).unlink()
    clone = call(svc, "vm.clone", name="orig", new_name="copia")
    assert not Path(clone["disk"]["path"]).exists()
    assert len(clone["warnings"]) == 1 and "não tem disco" in clone["warnings"][0]


def test_clone_does_not_share_the_tap(svc, fake_copy):
    make(svc, network_mode="tap", tap="tap-lab")
    clone = call(svc, "vm.clone", name="orig", new_name="copia")
    assert clone["network"]["mode"] == "nat" and "tap" not in clone["network"]
    assert any("tap-lab" in w and "internet" in w for w in clone["warnings"])


def test_clone_refuses_bad_names_running_vm_and_occupied_name(svc, fake_copy):
    make(svc, "vm1")
    make(svc, "outra")
    for bad in ("vm1", "../fora", "Inválido!"):
        with pytest.raises(ValidationError):
            call(svc, "vm.clone", name="vm1", new_name=bad)
    with pytest.raises(ValidationError, match="desconhecidos"):
        call(svc, "vm.clone", name="vm1", new_name="x", linked=True)
    with pytest.raises(StoreError, match="já existe"):
        call(svc, "vm.clone", name="vm1", new_name="outra")
    with pytest.raises(StoreError, match="não encontrada"):
        call(svc, "vm.clone", name="fantasma", new_name="x")
    (svc.data_root / "vms" / "pasta").mkdir()
    with pytest.raises(StoreError, match="já existe"):
        call(svc, "vm.clone", name="vm1", new_name="pasta")
    call(svc, "vm.start", name="vm1")
    with pytest.raises(BackendError, match="desligue"):
        call(svc, "vm.clone", name="vm1", new_name="x")
    call(svc, "vm.stop", name="vm1", force=True, timeout=1)


@pytest.mark.parametrize("where", ["copy", "save"])
def test_failed_clone_leaves_nothing_behind(svc, fake_copy, monkeypatch, where):
    make(svc)

    def boom(*_args, **_kwargs):
        raise BackendError("disco cheio")

    target = (disk, "copy_disk") if where == "copy" else (svc.service._store, "save")
    monkeypatch.setattr(*target, boom)
    with pytest.raises(BackendError, match="disco cheio"):
        call(svc, "vm.clone", name="orig", new_name="copia")
    assert leftovers(svc) == ["orig"]
    assert [v["name"] for v in call(svc, "vm.list")] == ["orig"]


# -- cópia real com o qemu-img ----------------------------------------------------
@needs_qemu_img
def test_real_clone_is_identical_and_independent(svc):
    info = make(svc)
    path = Path(info["disk"]["path"])
    path.unlink()
    raw = path.with_name("dados.raw")
    raw.write_bytes(b"edencore" * 65536)
    qemu_img("convert", "-O", "qcow2", raw, path)
    raw.unlink()
    qemu_img("snapshot", "-c", "limpo", path)
    clone = call(svc, "vm.clone", name="orig", new_name="copia")
    copy = Path(clone["disk"]["path"])
    assert "identical" in qemu_img("compare", path, copy)
    assert any("snapshots" in w for w in clone["warnings"])
    assert disk.list_snapshots(copy, svc.settings) == []
    assert "backing" not in qemu_img("info", copy)  # não depende do original
    call(svc, "vm.delete", name="orig", delete_disk=True)
    qemu_img("check", copy)


@needs_qemu_img
def test_copy_refuses_when_it_does_not_fit(svc, tmp_path, monkeypatch):
    source, target = tmp_path / "a.qcow2", tmp_path / "b.qcow2"
    qemu_img("create", "-f", "qcow2", source, "1G")
    usage = shutil.disk_usage(tmp_path)._replace(free=1024)
    monkeypatch.setattr(disk.shutil, "disk_usage", lambda _p: usage)
    with pytest.raises(BackendError, match="sem espaço livre"):
        disk.copy_disk(source, target, svc.settings)
    assert not target.exists()


# -- CLI --------------------------------------------------------------------------
def test_clone_through_cli(edenvirt, fake_copy):  # noqa: F811
    make(edenvirt.svc)
    code, out, _ = edenvirt("clone", "orig", "copia")
    assert (
        code == 0
        and "Clonando 'orig'" in out
        and "clonada em 'copia'" in out
        and "edenvirt start copia" in out
    )
    assert "Aviso:" in out and "edenvirt-preparar-clone" in out
    code, out, _ = edenvirt("show", "copia")
    assert "UUID:" in out
    code, out, err = edenvirt("clone", "orig", "copia")
    assert code == 1 and "já existe" in err and "Clonando" not in out


def test_cli_refuses_running_vm_without_announcing_the_copy(edenvirt, fake_copy):  # noqa: F811
    make(edenvirt.svc)
    call(edenvirt.svc, "vm.start", name="orig")
    code, out, err = edenvirt("clone", "orig", "copia")
    assert code == 1 and "desligue a VM 'orig'" in err and out == ""
    code, out, err = edenvirt("clone", "fantasma", "copia")
    assert code == 1 and "não encontrada" in err and out == ""
    call(edenvirt.svc, "vm.stop", name="orig", force=True, timeout=1)
