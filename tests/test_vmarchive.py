"""Exportar e importar VMs (.evm): ida e volta, recusas e arquivos hostis."""

from __future__ import annotations

import gzip
import hashlib
import io
import os
import shutil
import subprocess
import tarfile
import time
from pathlib import Path

import pytest
from conftest import create_vm_with_disk

from edenvirt.backend import vmarchive
from edenvirt.core.errors import EdenVirtError, StoreError, ValidationError

QEMU_IMG = shutil.which("qemu-img") or "/usr/bin/qemu-img"
pytestmark = pytest.mark.skipif(shutil.which("qemu-img") is None, reason="precisa do qemu-img")


def qimg(*args: str) -> str:
    return subprocess.run(  # noqa: S603
        [QEMU_IMG, *args], check=True, capture_output=True, text=True
    ).stdout


def real_disk(path: Path, size: str = "1G") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    qimg("create", "-f", "qcow2", str(path), size)
    path.chmod(0o600)


def make_vm(svc, name="vm1", **extra) -> dict:
    info = create_vm_with_disk(svc, name, disk_gb=1, **extra)
    real_disk(Path(info["disk"]["path"]))
    return info


def vars_of(svc, name: str) -> Path:
    return svc.data_root / "vms" / name / "OVMF_VARS.fd"


def export(svc, name, target, **extra):
    return svc.service.handle("vm.export", {"name": name, "path": str(target), **extra})


def do_import(svc, path, **extra):
    return svc.service.handle("vm.import", {"path": str(path), **extra})


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def no_leftovers(svc) -> None:
    vms = svc.data_root / "vms"
    if vms.is_dir():
        assert [p.name for p in vms.iterdir() if p.name.startswith(".")] == []


# -- ida e volta ----------------------------------------------------------------
def test_roundtrip_new_mac_no_snapshots_and_permissions(svc, tmp_path):
    info = make_vm(svc)
    vars_of(svc, "vm1").write_bytes(b"minhas variaveis uefi")
    svc.service.handle("snapshot.create", {"name": "vm1", "snapshot": "antes"})
    out = tmp_path / "vm1.evm"
    result = export(svc, "vm1", out)
    assert out.is_file() and (out.stat().st_mode & 0o777) == 0o600
    assert result["has_disk"] and result["snapshots_dropped"] == 1
    assert any("snapshot" in w for w in result["warnings"])
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".evm")] == []

    imported = do_import(svc, out, name="vm2")
    assert imported["name"] == "vm2" and imported["imported"] is True
    assert imported["network"]["mac"] != info["network"]["mac"]
    new_disk = Path(imported["disk"]["path"])
    assert new_disk == svc.data_root / "vms" / "vm2" / "disk.qcow2"
    assert (new_disk.stat().st_mode & 0o777) == 0o600
    assert ((svc.data_root / "vms" / "vm2").stat().st_mode & 0o777) == 0o700
    assert '"snapshots"' not in qimg("info", "--output=json", str(new_disk))
    assert vars_of(svc, "vm2").read_bytes() == b"minhas variaveis uefi"
    assert imported["memory_mb"] == 1024 and imported["cpus"] == 2 and imported["uefi"] is True
    names = [item["name"] for item in svc.service.handle("vm.list", {})]
    assert names == ["vm1", "vm2"]
    no_leftovers(svc)


def test_never_started_vm_exports_config_only(svc, tmp_path):
    create_vm_with_disk(svc, "vm1", disk_gb=1)
    Path(svc.service.handle("vm.get", {"name": "vm1"})["disk"]["path"]).unlink()
    out = tmp_path / "vazia.evm"
    result = export(svc, "vm1", out)
    assert result["has_disk"] is False and any(
        "ainda não foi ligada" in w for w in result["warnings"]
    )
    imported = do_import(svc, out, name="vm2")
    assert not Path(imported["disk"]["path"]).exists() and imported["disk"]["size_gb"] == 1


def test_export_refusals(svc, tmp_path):
    make_vm(svc)
    with pytest.raises(ValidationError, match=r"\.evm"):
        export(svc, "vm1", tmp_path / "x.tar")
    with pytest.raises(ValidationError, match="pasta de destino"):
        export(svc, "vm1", tmp_path / "nao-existe" / "x.evm")
    with pytest.raises(ValidationError, match="absoluto"):
        svc.service.handle("vm.export", {"name": "vm1", "path": "x.evm"})
    out = tmp_path / "ok.evm"
    export(svc, "vm1", out)
    first = digest(out)
    with pytest.raises(ValidationError, match="já existe"):
        export(svc, "vm1", out)
    assert digest(out) == first
    export(svc, "vm1", out, overwrite=True)
    with pytest.raises(StoreError):
        export(svc, "naoexiste", tmp_path / "y.evm")
    link = tmp_path / "link.evm"
    link.symlink_to(out)
    with pytest.raises(ValidationError, match="destino inválido"):
        export(svc, "vm1", link, overwrite=True)


def test_export_refuses_running_vm(svc, tmp_path, monkeypatch):
    make_vm(svc)
    from edenvirt.backend import runtime

    monkeypatch.setattr(runtime, "is_running", lambda _rt: True)
    with pytest.raises(EdenVirtError, match="desligue"):
        export(svc, "vm1", tmp_path / "x.evm")
    assert not (tmp_path / "x.evm").exists()


def test_export_failure_leaves_nothing(svc, tmp_path, monkeypatch):
    make_vm(svc)
    from edenvirt.backend import disk

    def boom(*_a, **_k):
        raise EdenVirtError("falhou")

    monkeypatch.setattr(disk, "convert_compact", boom)
    dest = tmp_path / "saida"
    dest.mkdir()
    with pytest.raises(EdenVirtError, match="falhou"):
        export(svc, "vm1", dest / "x.evm")
    assert list(dest.iterdir()) == []


# -- nomes -----------------------------------------------------------------------
def test_import_name_conflict_suggests_free_name(svc, tmp_path):
    make_vm(svc)
    out = tmp_path / "a.evm"
    export(svc, "vm1", out)
    info = svc.service.handle("vm.import_info", {"path": str(out)})
    assert info["name"] == "vm1" and info["name_taken"] is True
    assert info["suggested_name"] == "vm1-2" and info["has_disk"] is True
    with pytest.raises(StoreError, match="vm1-2"):
        do_import(svc, out)
    do_import(svc, out, name="vm1-2")
    info = svc.service.handle("vm.import_info", {"path": str(out)})
    assert info["suggested_name"] == "vm1-3"
    with pytest.raises(ValidationError, match="nome inválido"):
        do_import(svc, out, name="../x")
    no_leftovers(svc)


def test_import_refuses_existing_data_dir(svc, tmp_path):
    make_vm(svc)
    out = tmp_path / "a.evm"
    export(svc, "vm1", out)
    (svc.data_root / "vms" / "sobra").mkdir(parents=True)
    with pytest.raises(StoreError, match="já existe"):
        do_import(svc, out, name="sobra")
    assert (svc.data_root / "vms" / "sobra").is_dir()


# -- rede ------------------------------------------------------------------------
def test_import_drops_tap_and_missing_internal(svc, tmp_path, monkeypatch):
    from edenvirt.backend import nettap

    monkeypatch.setattr(nettap, "check_tap", lambda *_a, **_k: None, raising=False)
    svc.service.handle("network.create", {"name": "lab1"})
    make_vm(svc, "vm1", internal="lab1")
    out = tmp_path / "n.evm"
    export(svc, "vm1", out)
    ok = do_import(svc, out, name="vm2")
    assert ok["internal"]["network"] == "lab1" and ok["warnings"] == []
    assert ok["internal"]["mac"] != svc.service.handle("vm.get", {"name": "vm1"})["internal"]["mac"]
    svc.service.handle("vm.delete", {"name": "vm2", "delete_disk": True})
    svc.service.handle("vm.delete", {"name": "vm1", "delete_disk": True})
    svc.service.handle("network.delete", {"name": "lab1"})
    moved = do_import(svc, out, name="vm3")
    assert "internal" not in moved and any("lab1" in w for w in moved["warnings"])


def test_import_tap_becomes_nat(svc, tmp_path):
    make_vm(svc)
    out = tmp_path / "t.evm"
    export(svc, "vm1", out)
    manifest = vmarchive.peek_manifest(out)
    assert manifest.network_mode == "nat"
    hacked = build_archive(
        tmp_path / "tap.evm",
        disk=None,
        manifest=replace_manifest(
            manifest, network_mode="tap", disk_sha256="", disk_bytes=0, vars_sha256="", vars_bytes=0
        ),
    )
    result = do_import(svc, hacked, name="vm2")
    assert result["network"]["mode"] == "nat" and result["network"].get("tap") is None
    assert any("tap" in w for w in result["warnings"])


# -- arquivos hostis --------------------------------------------------------------
def replace_manifest(m, **changes):
    import dataclasses

    return dataclasses.replace(m, **changes)


def good_manifest(disk: Path | None) -> vmarchive.Manifest:
    sha, size = ("", 0)
    if disk is not None:
        raw = disk.read_bytes()
        sha, size = hashlib.sha256(raw).hexdigest(), len(raw)
    return vmarchive.Manifest(
        name="hostil",
        os_type="linux",
        memory_mb=512,
        cpus=1,
        uefi=False,
        disk_gb=1,
        network_mode="nat",
        internal="",
        disk_sha256=sha,
        disk_bytes=size,
        vars_sha256="",
        vars_bytes=0,
    )


def build_archive(
    path: Path,
    *,
    disk: Path | None,
    manifest=None,
    raw_manifest: bytes | None = None,
    extra=(),
    compress=False,
    order=None,
):
    manifest = manifest or good_manifest(disk)
    payload = raw_manifest if raw_manifest is not None else vmarchive._dump_manifest(manifest)
    items: list[tuple[tarfile.TarInfo, bytes | None]] = []
    info = tarfile.TarInfo(vmarchive.MANIFEST)
    info.size = len(payload)
    items.append((info, payload))
    if disk is not None:
        body = disk.read_bytes()
        info = tarfile.TarInfo(vmarchive.DISK)
        info.size = len(body)
        items.append((info, body))
    for extra_info, extra_body in extra:
        items.append((extra_info, extra_body))
    if order:
        items = [items[i] for i in order]
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        for member, body in items:
            tar.addfile(member, io.BytesIO(body) if body is not None else None)
    data = buffer.getvalue()
    path.write_bytes(gzip.compress(data) if compress else data)
    return path


def refused(svc, path, match):
    with pytest.raises(EdenVirtError, match=match):
        do_import(svc, path, name="hostil")
    assert svc.service.handle("vm.list", {}) == []
    assert not (svc.data_root / "vms" / "hostil").exists()
    no_leftovers(svc)


def test_hostile_not_a_tar_and_compressed(svc, tmp_path):
    junk = tmp_path / "lixo.evm"
    junk.write_bytes(b"isto nao e um tar" * 100)
    refused(svc, junk, "inválido")
    real_disk(tmp_path / "d.qcow2")
    refused(
        svc,
        build_archive(tmp_path / "gz.evm", disk=tmp_path / "d.qcow2", compress=True),
        "inválido",
    )
    missing = tmp_path / "nao-existe.evm"
    refused(svc, missing, "não encontrado")
    link = tmp_path / "link.evm"
    good = build_archive(tmp_path / "bom.evm", disk=tmp_path / "d.qcow2")
    link.symlink_to(good)
    refused(svc, link, "não encontrado")


def test_hostile_members(svc, tmp_path):
    real_disk(tmp_path / "d.qcow2")
    cases = {
        "traversal": tarfile.TarInfo("../fora"),
        "absoluto": tarfile.TarInfo("/etc/passwd"),
        "extra": tarfile.TarInfo("outro.bin"),
    }
    for label, info in cases.items():
        info.size = 1
        archive = build_archive(
            tmp_path / f"{label}.evm", disk=tmp_path / "d.qcow2", extra=[(info, b"x")]
        )
        refused(svc, archive, "inesperado")
    sym = tarfile.TarInfo("OVMF_VARS.fd")
    sym.type = tarfile.SYMTYPE
    sym.linkname = "/etc/passwd"
    archive = build_archive(tmp_path / "sym.evm", disk=tmp_path / "d.qcow2", extra=[(sym, None)])
    refused(svc, archive, "inesperado")
    dup = tarfile.TarInfo(vmarchive.DISK)
    dup.size = 1
    archive = build_archive(tmp_path / "dup.evm", disk=tmp_path / "d.qcow2", extra=[(dup, b"x")])
    refused(svc, archive, "inesperado")
    archive = build_archive(tmp_path / "ordem.evm", disk=tmp_path / "d.qcow2", order=[1, 0])
    refused(svc, archive, "fora de ordem")


def test_hostile_manifest(svc, tmp_path):
    real_disk(tmp_path / "d.qcow2")
    good = vmarchive._dump_manifest(good_manifest(tmp_path / "d.qcow2")).decode()
    bad = {
        "versao": (good.replace("version = 1", "version = 4"), "não suportado"),
        "campo-extra": (good + '\nextra = "x"\n', "campos desconhecidos"),
        "formato": (good.replace(vmarchive.FORMAT_NAME, "outro"), "não é um arquivo"),
        "nome": (good.replace('name = "hostil"', 'name = "../x"'), "nome inválido"),
        "memoria": (good.replace("memory_mb = 512", "memory_mb = 99999999999"), "memória"),
        "toml": ("isto = [nao fecha", "ilegível"),
    }
    for label, (text, match) in bad.items():
        archive = build_archive(
            tmp_path / f"{label}.evm", disk=tmp_path / "d.qcow2", raw_manifest=text.encode()
        )
        refused(svc, archive, match)


def test_hostile_hash_mismatch(svc, tmp_path):
    real_disk(tmp_path / "d.qcow2")
    manifest = replace_manifest(good_manifest(tmp_path / "d.qcow2"), disk_sha256="0" * 64)
    refused(
        svc,
        build_archive(tmp_path / "h.evm", disk=tmp_path / "d.qcow2", manifest=manifest),
        "não confere",
    )
    manifest = replace_manifest(good_manifest(tmp_path / "d.qcow2"), disk_bytes=5)
    refused(
        svc,
        build_archive(tmp_path / "s.evm", disk=tmp_path / "d.qcow2", manifest=manifest),
        "não confere",
    )
    manifest = good_manifest(tmp_path / "d.qcow2")
    refused(svc, build_archive(tmp_path / "f.evm", disk=None, manifest=manifest), "não está nele")


def test_hostile_backing_file_is_refused(svc, tmp_path):
    secret = tmp_path / "segredo.raw"
    secret.write_bytes(b"dados do computador" * 1000)
    evil = tmp_path / "evil.qcow2"
    qimg("create", "-f", "qcow2", "-b", str(secret), "-F", "raw", str(evil))
    refused(svc, build_archive(tmp_path / "b.evm", disk=evil), "backing|depende")
    raw = tmp_path / "cru.img"
    raw.write_bytes(b"\0" * 1024 * 1024)
    refused(svc, build_archive(tmp_path / "r.evm", disk=raw), "qcow2")


def test_hostile_external_data_file_is_refused(svc, tmp_path):
    evil = tmp_path / "evil2.qcow2"
    result = subprocess.run(  # noqa: S603
        [
            QEMU_IMG,
            "create",
            "-f",
            "qcow2",
            "-o",
            f"data_file={tmp_path / 'dados.raw'}",
            str(evil),
            "1M",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        pytest.skip("este qemu-img não cria data_file")
    refused(svc, build_archive(tmp_path / "d.evm", disk=evil), "externo|arquivo de dados")


def test_import_rolls_back_when_save_fails(svc, tmp_path, monkeypatch):
    make_vm(svc)
    out = tmp_path / "a.evm"
    export(svc, "vm1", out)

    def boom(*_a, **_k):
        raise StoreError("disco cheio")

    monkeypatch.setattr(svc.service._store, "save", boom)
    with pytest.raises(StoreError, match="disco cheio"):
        do_import(svc, out, name="vm2")
    assert not (svc.data_root / "vms" / "vm2").exists()
    no_leftovers(svc)


def test_peek_is_fast_on_big_archive(svc, tmp_path):
    make_vm(svc)
    out = tmp_path / "a.evm"
    export(svc, "vm1", out)
    start = time.monotonic()
    assert vmarchive.peek_manifest(out).name == "vm1"
    assert time.monotonic() - start < 1.0
    assert os.path.getsize(out) > 0


# -- rede host-only ------------------------------------------------------------------
def test_hostonly_roundtrip_keeps_the_network_name_in_a_version_2_manifest(
    svc, tmp_path, monkeypatch
):
    from edenvirt.backend import nettap

    monkeypatch.setattr(nettap, "check_hostonly", lambda *_a, **_k: [])
    monkeypatch.setattr(nettap, "list_hostonly", lambda _uid: [{"name": "lab"}])
    make_vm(svc, "vm1")
    svc.service.handle("vm.update", {"name": "vm1", "network_mode": "hostonly", "hostonly": "lab"})
    out = tmp_path / "h.evm"
    export(svc, "vm1", out)
    manifest = vmarchive.peek_manifest(out)
    assert manifest.network_mode == "hostonly" and manifest.hostonly == "lab"
    with tarfile.open(out) as tar:
        assert b"version = 2" in tar.extractfile("manifest.toml").read()
    got = do_import(svc, out, name="vm2")
    assert got["network"]["mode"] == "hostonly" and got["network"]["hostonly"] == "lab"
    assert got["warnings"] == []


def test_hostonly_import_without_the_network_falls_back_to_nat(svc, tmp_path, monkeypatch):
    from edenvirt.backend import nettap

    monkeypatch.setattr(nettap, "check_hostonly", lambda *_a, **_k: [])
    monkeypatch.setattr(nettap, "list_hostonly", lambda _uid: [{"name": "lab"}])
    make_vm(svc, "vm1")
    svc.service.handle("vm.update", {"name": "vm1", "network_mode": "hostonly", "hostonly": "lab"})
    out = tmp_path / "h.evm"
    export(svc, "vm1", out)
    monkeypatch.setattr(nettap, "list_hostonly", lambda _uid: [])  # outro computador
    got = do_import(svc, out, name="vm3")
    assert got["network"]["mode"] == "nat"
    assert any("host-only" in w and "hostonly create lab" in w for w in got["warnings"])


def test_manifest_rejects_inconsistent_hostonly_fields(svc, tmp_path):
    make_vm(svc)
    out = tmp_path / "x.evm"
    export(svc, "vm1", out)
    manifest = vmarchive.peek_manifest(out)
    raw = vmarchive._dump_manifest(manifest).decode()
    with pytest.raises(EdenVirtError, match="exige o modo hostonly"):
        vmarchive.parse_manifest(
            raw.replace('mode = "nat"', 'mode = "nat"\nhostonly = "lab"').encode()
        )
    v1 = raw.replace('mode = "nat"', 'mode = "hostonly"\nhostonly = "lab"')
    with pytest.raises(EdenVirtError, match="versão 2"):
        vmarchive.parse_manifest(v1.encode())
    v2 = v1.replace("version = 1", "version = 2")
    assert vmarchive.parse_manifest(v2.encode()).hostonly == "lab"
    with pytest.raises(EdenVirtError, match="host-only"):
        vmarchive.parse_manifest(v2.replace('hostonly = "lab"', 'hostonly = "../x"').encode())


def manifest_text(path: Path) -> str:
    with tarfile.open(path, "r:") as tar:
        member = tar.extractfile(vmarchive.MANIFEST)
        assert member is not None
        return member.read().decode()


def test_cpu_compat_travels_in_evm_version_3(svc, tmp_path):
    make_vm(svc, "vm1", cpu_compat=True)
    make_vm(svc, "vm2")
    with_opt = tmp_path / "com.evm"
    without = tmp_path / "sem.evm"
    export(svc, "vm1", with_opt)
    export(svc, "vm2", without)
    assert "version = 3" in manifest_text(with_opt)
    assert "cpu_compat = true" in manifest_text(with_opt)
    text = manifest_text(without)
    assert "version = 1" in text and "cpu_compat" not in text  # quem não usa continua na versão 1
    do_import(svc, with_opt, name="copia")
    assert svc.service.handle("vm.get", {"name": "copia"})["cpu_compat"] is True
    do_import(svc, without, name="normal")
    assert "cpu_compat" not in svc.service.handle("vm.get", {"name": "normal"})
    no_leftovers(svc)


def test_cpu_compat_needs_version_3_in_manifest(svc, tmp_path):
    real_disk(tmp_path / "d.qcow2")
    manifest = replace_manifest(good_manifest(tmp_path / "d.qcow2"), cpu_compat=True)
    text = vmarchive._dump_manifest(manifest).decode()
    assert "version = 3" in text
    old = text.replace("version = 3", "version = 2")
    archive = build_archive(
        tmp_path / "v2.evm", disk=tmp_path / "d.qcow2", raw_manifest=old.encode()
    )
    refused(svc, archive, "exige a versão 3")
    bad = text.replace("cpu_compat = true", 'cpu_compat = "sim"')
    archive = build_archive(
        tmp_path / "tipo.evm", disk=tmp_path / "d.qcow2", raw_manifest=bad.encode()
    )
    refused(svc, archive, "cpu_compat")
