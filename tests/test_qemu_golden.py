"""Trava de regressão: a linha de comando do QEMU não pode mudar sem querer.

O arquivo tests/golden/qemu_commands.json foi gerado a partir do código da 1.0.0, antes da
camada de plataforma (1.1.0). Cada caso é uma combinação de sistema, firmware, ISO, rede,
rede interna e aceleração. Se uma mudança de código alterar qualquer argumento, este teste
falha e mostra o caso. Quando a mudança for intencional, regere com
EDENVIRT_UPDATE_GOLDEN=1 e explique no CHANGELOG.
"""

import itertools
import json
import os
from pathlib import Path

from edenvirt.backend.layout import VMRuntime
from edenvirt.backend.qemu import BackendSettings, OVMFFiles, build_command
from edenvirt.core.errors import EdenVirtError
from edenvirt.core.models import VMConfig

GOLDEN = Path(__file__).parent / "golden" / "qemu_commands.json"

MAC1 = "52:54:00:aa:bb:01"
MAC2 = "52:54:00:aa:bb:02"


def _vm(os_type: str, uefi: bool, iso: bool, net: str, internal: bool) -> VMConfig:
    data: dict = {
        "name": "vm1",
        "os_type": os_type,
        "memory_mb": 2048,
        "cpus": 2,
        "uefi": uefi,
        "disk": {"path": "/d/vms/vm1/disk.qcow2", "size_gb": 20, "format": "qcow2"},
        "network": {"mode": net, "mac": MAC1},
    }
    if net == "tap":
        data["network"]["tap"] = "tap-lab"
    if net == "none":
        data["network"].pop("mac")
    if iso:
        data["iso"] = "/iso/install.iso"
    if internal:
        data["internal"] = {"network": "lab", "mac": MAC2}
    return VMConfig.from_dict(data)


def _runtime() -> VMRuntime:
    run = Path("/r/vm1")
    return VMRuntime(
        name="vm1",
        run_dir=run,
        qmp_sock=run / "qmp.sock",
        spice_sock=run / "spice.sock",
        serial_sock=run / "serial.sock",
        pidfile=run / "qemu.pid",
        log_file=run / "qemu.log",
        vars_path=Path("/d/vms/vm1/OVMF_VARS.fd"),
        net_root=Path("/r/.net"),
    )


def _cases() -> dict[str, list[str] | dict[str, str]]:
    rt = _runtime()
    ovmf = OVMFFiles(code=Path("/o/CODE.fd"), vars_template=Path("/o/VARS.fd"))
    out: dict[str, list[str] | dict[str, str]] = {}
    nets = (("nat", False), ("tap", False), ("nat", True), ("none", True))
    for os_type, uefi, iso, (net, internal), accel in itertools.product(
        ("linux", "windows", "other"), (True, False), (False, True), nets, ("kvm", "tcg")
    ):
        key = f"{os_type}|uefi={uefi}|iso={iso}|net={net}|internal={internal}|{accel}"
        settings = BackendSettings(
            qemu_binary="qemu-system-x86_64", accel=accel, ovmf=ovmf if uefi else None
        )
        out[key] = build_command(_vm(os_type, uefi, iso, net, internal), rt, settings)
    # recusas que fazem parte do comportamento
    for key, net in (("erro|hostonly", "hostonly"), ("erro|bridge", "bridge")):
        data = {
            "name": "vm1",
            "os_type": "linux",
            "memory_mb": 1024,
            "cpus": 1,
            "disk": {"path": "/d/vms/vm1/disk.qcow2", "size_gb": 10},
            "network": {"mode": net, "mac": MAC1},
        }
        if net == "hostonly":
            data["network"]["hostonly"] = "lab"
        try:
            vm = VMConfig.from_dict(data)
            build_command(vm, rt, BackendSettings(ovmf=ovmf))
        except EdenVirtError as exc:
            out[key] = {"erro": str(exc)}
    return out


def test_golden_matches_current_code():
    cases = _cases()
    if os.environ.get("EDENVIRT_UPDATE_GOLDEN") == "1":
        GOLDEN.write_text(json.dumps(cases, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert set(cases) == set(golden)
    for key in sorted(cases):
        assert cases[key] == golden[key], key


def test_golden_covers_expected_matrix():
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert len(golden) == 3 * 2 * 2 * 4 * 2 + 2
