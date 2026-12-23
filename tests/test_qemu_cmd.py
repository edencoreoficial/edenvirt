from dataclasses import replace
from pathlib import Path

import pytest

from edenvirt.backend.layout import VMRuntime
from edenvirt.backend.qemu import BackendSettings, build_command, command_for_display
from edenvirt.core.errors import BackendError
from edenvirt.core.models import InternalConfig, NetworkConfig, VMConfig


def value_after(cmd, flag):
    return cmd[cmd.index(flag) + 1]


def all_values(cmd, flag):
    return [cmd[i + 1] for i, a in enumerate(cmd) if a == flag]


def test_linux_defaults(env):
    cmd = build_command(env.vm, env.rt, env.settings)
    assert cmd[0] == env.settings.qemu_binary
    assert all(isinstance(a, str) for a in cmd)
    for flag in ("-nodefaults", "-no-user-config"):
        assert flag in cmd
    assert "-daemonize" not in cmd  # o fork é bloqueado pelo sandbox seccomp
    assert "spawn=deny" in value_after(cmd, "-sandbox")
    assert value_after(cmd, "-netdev") == "user,id=net0"
    devices = all_values(cmd, "-device")
    assert any(d.startswith("virtio-blk-pci") for d in devices)
    assert any(d.startswith("virtio-net-pci") and env.vm.network.mac in d for d in devices)
    assert "virtio-vga" in devices
    assert not any(d.startswith("nvme") for d in devices)
    assert value_after(cmd, "-rtc") == "base=utc"
    assert value_after(cmd, "-m") == "1024" and value_after(cmd, "-smp") == "2"


def test_kvm_uses_host_cpu(env):
    cmd = build_command(env.vm, env.rt, replace(env.settings, accel="kvm"))
    assert value_after(cmd, "-cpu") == "host"
    assert "accel=kvm" in value_after(cmd, "-machine")
    assert value_after(build_command(env.vm, env.rt, env.settings), "-cpu") == "max"


def test_tap_keeps_full_sandbox(env):
    vm = VMConfig.create(
        "vm1", "linux", 1024, 2, 10, data_root=env.data_root, network_mode="tap", tap="tap-lab"
    )
    cmd = build_command(vm, env.rt, env.settings)
    assert "spawn=deny" in value_after(cmd, "-sandbox")
    assert "elevateprivileges=deny" in value_after(cmd, "-sandbox")
    assert value_after(cmd, "-netdev") == "tap,id=net0,ifname=tap-lab,script=no,downscript=no"


def test_nat_keeps_full_sandbox(env):
    cmd = build_command(env.vm, env.rt, env.settings)
    assert "spawn=deny" in value_after(cmd, "-sandbox")
    assert value_after(cmd, "-netdev") == "user,id=net0"


def test_legacy_bridge_vm_refuses_to_start(env):
    from edenvirt.core.models import NetworkConfig

    vm = replace(env.vm, network=NetworkConfig(mode="bridge", bridge="br0"))
    with pytest.raises(BackendError, match="modo bridge antigo.*Editar.*rede-ponte"):
        build_command(vm, env.rt, env.settings)


def test_bridge_uses_the_netdev_opened_by_the_daemon(env):
    from edenvirt.core.models import NetworkConfig

    vm = replace(env.vm, network=NetworkConfig(mode="bridge", mac="52:54:00:00:00:01"))
    cmd = build_command(vm, env.rt, env.settings, bridge_netdev="tap,id=net0,fd=7")
    assert value_after(cmd, "-netdev") == "tap,id=net0,fd=7"
    assert "spawn=deny" in value_after(cmd, "-sandbox")
    with pytest.raises(BackendError, match="ponte precisa ser aberta"):
        build_command(vm, env.rt, env.settings)


def test_windows_devices(env):
    vm = VMConfig.create("vm1", "windows", 4096, 4, 60, data_root=env.data_root)
    cmd = build_command(vm, env.rt, env.settings)
    devices = all_values(cmd, "-device")
    assert any(d.startswith("nvme,") for d in devices)
    assert any(d.startswith("e1000e,") for d in devices)
    assert "VGA" in devices
    assert not any("virtio" in d for d in devices)
    assert value_after(cmd, "-rtc") == "base=localtime"


def test_iso_boots_first(env):
    vm = VMConfig.create("vm1", "linux", 1024, 2, 10, data_root=env.data_root, iso="/srv/d.iso")
    devices = all_values(build_command(vm, env.rt, env.settings), "-device")
    assert "ide-cd,drive=cd0,bootindex=1" in devices
    assert any(d.startswith("virtio-blk-pci") and d.endswith("bootindex=2") for d in devices)


def test_disk_boots_first_without_iso(env):
    devices = all_values(build_command(env.vm, env.rt, env.settings), "-device")
    assert any(d.startswith("virtio-blk-pci") and d.endswith("bootindex=1") for d in devices)


def test_uefi_pflash_and_bios(env):
    cmd = build_command(env.vm, env.rt, env.settings)
    drives = all_values(cmd, "-drive")
    assert sum(d.startswith("if=pflash") for d in drives) == 2
    bios = replace(env.vm, uefi=False)
    assert not any(
        d.startswith("if=pflash")
        for d in all_values(build_command(bios, env.rt, env.settings), "-drive")
    )


def test_uefi_requires_ovmf(env):
    with pytest.raises(BackendError):
        build_command(env.vm, env.rt, replace(env.settings, ovmf=None))


def test_commas_are_escaped_in_option_values(env):
    run_dir = Path("/run/a,b/vm1")
    rt = VMRuntime(
        name="vm1",
        run_dir=run_dir,
        qmp_sock=run_dir / "qmp.sock",
        spice_sock=run_dir / "spice.sock",
        serial_sock=run_dir / "serial.sock",
        pidfile=run_dir / "qemu.pid",
        log_file=run_dir / "qemu.log",
        vars_path=env.rt.vars_path,
        net_root=run_dir.parent / ".net",
    )
    cmd = build_command(env.vm, rt, env.settings)
    assert value_after(cmd, "-qmp") == "unix:/run/a,,b/vm1/qmp.sock,server=on,wait=off"
    assert value_after(cmd, "-pidfile") == "/run/a,b/vm1/qemu.pid"


def test_invalid_accel():
    with pytest.raises(BackendError):
        BackendSettings(accel="whpx")


def test_display_string_is_quoted(env):
    text = command_for_display(build_command(env.vm, env.rt, env.settings))
    assert text.startswith(env.settings.qemu_binary)


def test_internal_nic_uses_stream_netdev_on_private_socket(env):
    vm = replace(env.vm, internal=InternalConfig(network="lab1"))
    cmd = build_command(vm, env.rt, env.settings)
    netdevs = all_values(cmd, "-netdev")
    assert netdevs[0] == "user,id=net0"
    sock = env.rt.net_root / "lab1" / "switch.sock"
    assert netdevs[1] == f"stream,id=net1,server=off,addr.type=unix,addr.path={sock}"
    nics = [d for d in all_values(cmd, "-device") if d.startswith("virtio-net-pci")]
    assert len(nics) == 2
    assert vm.network.mac in nics[0] and vm.internal.mac in nics[1]
    assert vm.network.mac != vm.internal.mac


def test_internal_only_vm_has_a_single_nic(env):
    vm = replace(
        env.vm, network=NetworkConfig(mode="none"), internal=InternalConfig(network="lab1")
    )
    cmd = build_command(vm, env.rt, env.settings)
    assert all_values(cmd, "-netdev") == [
        f"stream,id=net1,server=off,addr.type=unix,addr.path={env.rt.net_root}/lab1/switch.sock"
    ]
    assert not any("net0" in d for d in all_values(cmd, "-device"))


def test_vm_without_internal_has_no_stream_netdev(env):
    cmd = build_command(env.vm, env.rt, env.settings)
    assert not any(n.startswith("stream") for n in all_values(cmd, "-netdev"))


def test_cpu_compat_removes_xsave_and_default_is_unchanged(env):
    plain = build_command(env.vm, env.rt, env.settings)
    assert "-xsave" not in value_after(plain, "-cpu")
    compat = replace(env.vm, cpu_compat=True)
    tcg = build_command(compat, env.rt, env.settings)
    assert value_after(tcg, "-cpu") == "max,-xsave"
    kvm = build_command(compat, env.rt, replace(env.settings, accel="kvm"))
    assert value_after(kvm, "-cpu") == "host,-xsave"
    # só a opção -cpu muda: o resto da linha de comando é igual
    without = [a for i, a in enumerate(tcg) if tcg[i - 1] != "-cpu" and a != "-cpu"]
    base = [a for i, a in enumerate(plain) if plain[i - 1] != "-cpu" and a != "-cpu"]
    assert without == base
