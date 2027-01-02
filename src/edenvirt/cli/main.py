"""CLI edenvirt: cliente de linha de comando do daemon edenvirtd.

Segurança por Design
- Privilégios: nenhum. Todo controle passa pelo daemon, que roda como o mesmo usuário.
- Arquivos sensíveis: nenhum acessado diretamente. O console abre o socket SPICE
  ou serial que o daemon informa, dentro de XDG_RUNTIME_DIR (700).
- Mitigação: programas externos (remote-viewer, socat) são chamados com lista de
  argumentos, sem shell. Apagar o disco de uma VM exige confirmação digitando o nome
  da VM (ou --yes). Entradas são validadas pelo daemon; a CLI não confia nem repete a validação.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable
from typing import Any

from .. import __version__
from ..core.errors import EdenVirtError
from ..core.validation import NETWORK_MODES, OS_TYPES
from ..daemon.client import Client, DaemonError, ensure_daemon
from ..platforms import current
from ..platforms.distro import install_hint
from ..platforms.search import find_program

STATE_LABELS = {
    "stopped": "parada",
    "running": "ligada",
    "paused": "pausada",
    "error": "erro",
    "unknown": "desconhecido",
}

Command = Callable[[Client, argparse.Namespace], int]

DEFAULT_ESCAPE = "ctrl-q"  # letra: chega em qualquer layout de teclado (ABNT2 não envia Ctrl+])
# NUL, backspace, tab, LF, CR e ESC têm uso no terminal e quebrariam o console.
_FORBIDDEN_ESCAPE_CODES = {0x00, 0x08, 0x09, 0x0A, 0x0D, 0x1B}


def parse_escape(text: str) -> tuple[int, str]:
    """Converte 'ctrl-]', 'ctrl-\\', 'ctrl-q' ou '0x1c' no código do caractere de controle.

    Devolve (código, rótulo legível). O rótulo vem do código (ex.: 0x1c vira Ctrl+\\).
    """
    value = text.strip().lower()
    code = -1
    if value.startswith("ctrl-") and len(value) == 6:
        char = value[5]
        if "a" <= char <= "z" or char in "\\]^_":
            code = ord(char) & 0x1F
    elif value.startswith("0x"):
        try:
            code = int(value, 16)
        except ValueError:
            code = -1
    if not 1 <= code <= 0x1F or code in _FORBIDDEN_ESCAPE_CODES:
        raise EdenVirtError(
            f"tecla de saída inválida: '{text}'. Use ctrl-], ctrl-\\, ctrl-^, ctrl-_ "
            "ou ctrl-<letra>"
        )
    return code, f"Ctrl+{chr(code + 64)}"


def _state(value: str) -> str:
    return STATE_LABELS.get(value, value)


def _print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _table(headers: list[str], rows: list[list[str]]) -> None:
    widths = [
        max(len(h), *(len(r[i]) for r in rows)) if rows else len(h) for i, h in enumerate(headers)
    ]
    print("  ".join(h.ljust(widths[i]) for i, h in enumerate(headers)).rstrip())
    for row in rows:
        print("  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)).rstrip())


# -- comandos ---------------------------------------------------------------
def cmd_list(client: Client, args: argparse.Namespace) -> int:
    items = client.call("vm.list")
    if args.json:
        _print_json(items)
        return 0
    if not items:
        print("Nenhuma VM criada. Crie uma com: edenvirt create NOME --iso /caminho/instalador.iso")
        return 0
    rows = []
    for item in items:
        if item.get("state") == "error":
            rows.append([item["name"], "-", "-", "-", f"erro: {item.get('error', '')}"])
            continue
        rows.append(
            [
                item["name"],
                item["os_type"],
                f"{item['memory_mb']} MB",
                str(item["cpus"]),
                _state(item["state"]),
            ]
        )
    _table(["NOME", "SISTEMA", "MEMÓRIA", "CPUS", "ESTADO"], rows)
    return 0


def cmd_show(client: Client, args: argparse.Namespace) -> int:
    info = client.call("vm.get", {"name": args.name})
    if args.json:
        _print_json(info)
        return 0
    net = info["network"]
    print(f"Nome:      {info['name']}")
    print(f"Estado:    {_state(info['state'])}")
    print(f"Sistema:   {info['os_type']}")
    print(f"Memória:   {info['memory_mb']} MB")
    print(f"CPUs:      {info['cpus']}")
    print(f"Firmware:  {'UEFI' if info['uefi'] else 'BIOS'}")
    if info.get("uuid"):
        print(f"UUID:      {info['uuid']}")
    if info.get("cpu_compat"):
        print("CPU:       modo de compatibilidade (sem XSAVE)")
    print(f"Disco:     {info['disk']['path']} ({info['disk']['size_gb']} GB)")
    print(f"ISO:       {info.get('iso', '-')}")
    extra = net.get("tap") or net.get("bridge") or net.get("hostonly")
    rede = net["mode"] + (f" ({extra})" if extra else "")
    if net["mode"] == "none":
        rede = "nenhuma"
        print(f"Rede:      {rede}")
    else:
        print(f"Rede:      {rede}, MAC {net['mac']}")
    internal = info.get("internal")
    if internal:
        print(f"Rede int.: {internal['network']}, MAC {internal['mac']}")
    return 0


def _print_bridge_hint(client: Client, name: str) -> None:
    """Depois de escolher a ponte, mostra o comando que falta (se faltar)."""
    info = client.call("net.bridge", {"name": name})
    vm = info.get("vm")
    if not vm or vm["ready"]:
        return
    if not vm.get("per_vm", True):
        print("Falta ativar a ponte: abra o EdenVirt, selecione a VM e clique em 'Ponte'.")
        return
    cards = ", ".join(info["cards"]) or "nenhuma placa cabeada encontrada"
    print(f"Falta ativar a ponte (placas: {cards}):")
    print(f"  sudo edenvirt-net bridged add --iface PLACA --mac {vm['mac']}")


def cmd_create(client: Client, args: argparse.Namespace) -> int:
    params: dict[str, Any] = {
        "name": args.name,
        "os_type": args.os,
        "memory_mb": args.memory,
        "cpus": args.cpus,
        "disk_gb": args.disk,
        "network_mode": args.network,
        "uefi": not args.bios,
    }
    if args.cpu_compat:
        params["cpu_compat"] = True
    if args.iso:
        params["iso"] = os.path.abspath(args.iso)
    if args.bridge:
        params["bridge"] = args.bridge
    if args.tap:
        params["tap"] = args.tap
    if args.hostonly:
        params["hostonly"] = args.hostonly
        if args.network == "nat":
            params["network_mode"] = "hostonly"
    if args.internal:
        params["internal"] = args.internal
    info = client.call("vm.create", params)
    print(
        f"VM '{info['name']}' criada ({info['memory_mb']} MB, {info['cpus']} CPUs, "
        f"disco de {info['disk']['size_gb']} GB)."
    )
    print(f"Para ligar: edenvirt start {info['name']}")
    if params["network_mode"] == "bridge":
        _print_bridge_hint(client, args.name)
    return 0


_EDIT_LABELS = {
    "memory_mb": "Memória",
    "cpus": "CPUs",
    "iso": "ISO",
    "network": "Rede",
    "internal": "Rede interna",
    "disk_gb": "Disco",
    "cpu_compat": "CPU sem XSAVE",
}


def _edit_value(field: str, value: Any) -> str:
    if value is None:
        return "nenhuma"
    if field == "cpu_compat":
        return "ligado" if value else "desligado"
    if field == "memory_mb":
        return f"{value} MB"
    if field == "disk_gb":
        return f"{value} GB"
    return str(value)


def _confirm_disk_grow(client: Client, args: argparse.Namespace) -> bool:
    """Aumentar o disco não tem volta: pede confirmação, salvo com --yes."""
    if args.disk_size is None or args.yes:
        return True
    current = client.call("vm.get", {"name": args.name})["disk"]["size_gb"]
    if args.disk_size <= current:
        return True  # igual (nada a fazer) ou menor (o daemon recusa com a explicação)
    if not sys.stdin.isatty():
        raise EdenVirtError("para aumentar o disco sem terminal interativo, use --yes")
    typed = input(
        f"Aumentar o disco de '{args.name}' de {current} GB para {args.disk_size} GB? "
        "Não dá para reduzir depois. Digite 'sim' para continuar: "
    )
    if typed.strip().lower() != "sim":
        print("Cancelado.")
        return False
    return True


def cmd_edit(client: Client, args: argparse.Namespace) -> int:
    params: dict[str, Any] = {"name": args.name}
    if args.memory is not None:
        params["memory_mb"] = args.memory
    if args.cpus is not None:
        params["cpus"] = args.cpus
    if args.cpu_compat:
        params["cpu_compat"] = True
    if args.no_cpu_compat:
        params["cpu_compat"] = False
    if args.iso:
        params["iso"] = os.path.abspath(args.iso)
    if args.no_iso:
        params["iso"] = None
    if args.network:
        params["network_mode"] = args.network
    if args.tap:
        params["tap"] = args.tap
    if args.hostonly:
        params["hostonly"] = args.hostonly
    if args.internal:
        params["internal"] = args.internal
    if args.no_internal:
        params["internal"] = None
    if args.disk_size is not None:
        params["disk_gb"] = args.disk_size
    if args.undo:
        params["undo"] = True
    if len(params) == 1:
        raise EdenVirtError("informe ao menos uma opção de alteração (veja 'edenvirt edit --help')")
    if not _confirm_disk_grow(client, args):
        return 1
    result = client.call("vm.update", params)
    if args.json:
        _print_json(result)
        return 0
    if not result["changed"]:
        print(f"VM '{args.name}': nada a alterar.")
    else:
        verb = "restaurada para a configuração anterior" if args.undo else "atualizada"
        print(f"VM '{args.name}' {verb}:")
        for field, (before, after) in result["changes"].items():
            label = _EDIT_LABELS.get(field, field)
            print(f"  {label}: {_edit_value(field, before)} -> {_edit_value(field, after)}")
    for warning in result["warnings"]:
        print(f"Aviso: {warning}")
    if args.network == "bridge":
        _print_bridge_hint(client, args.name)
    return 0


def cmd_network(client: Client, args: argparse.Namespace) -> int:
    action = args.network_action
    if action == "list":
        items = client.call("network.list")
        if args.json:
            _print_json(items)
            return 0
        if not items:
            print("Nenhuma rede interna. Crie uma com: edenvirt network create NOME")
            return 0
        _table(
            ["REDE", "ESTADO", "VMS"],
            [
                [i["name"], "ativa" if i["active"] else "parada", ", ".join(i["vms"]) or "-"]
                for i in items
            ],
        )
        return 0
    client.call(f"network.{action}", {"name": args.net_name})
    done = {"create": "criada", "delete": "apagada"}[action]
    print(f"Rede interna '{args.net_name}' {done}.")
    if action == "create":
        print(f"Para usar: edenvirt edit NOME --internal {args.net_name}")
    return 0


def cmd_net(client: Client, args: argparse.Namespace) -> int:
    if args.hostonly:
        return _cmd_net_hostonly(client, args)
    items = client.call("net.list")
    if args.json:
        _print_json(items)
        return 0
    if not items:
        print(
            "Nenhum tap seu encontrado. "
            "Crie um com: sudo edenvirt-net setup (veja docs/rede-tap.md)"
        )
        return 0
    _table(["TAP", "BRIDGE"], [[item["name"], item["bridge"] or "-"] for item in items])
    return 0


def _cmd_net_hostonly(client: Client, args: argparse.Namespace) -> int:
    items = client.call("net.hostonly")
    if args.json:
        _print_json(items)
        return 0
    if not items:
        print(
            "Nenhuma rede host-only sua encontrada. "
            "Crie uma com: sudo edenvirt-net hostonly create NOME (veja docs/rede-hostonly.md)"
        )
        return 0
    _table(
        ["REDE", "TAPS", "LIVRES"],
        [[i["name"], str(i["taps"]), str(i["free"])] for i in items],
    )
    return 0


def cmd_delete(client: Client, args: argparse.Namespace) -> int:
    if args.disk and not args.yes:
        if not sys.stdin.isatty():
            raise EdenVirtError("para apagar o disco sem terminal interativo, use --yes")
        typed = input(
            f"Isto apaga o disco de '{args.name}' e não tem volta. Digite o nome para confirmar: "
        )
        if typed.strip() != args.name:
            print("Cancelado.")
            return 1
    bridge = client.call("net.bridge", {"name": args.name}).get("vm") or {}
    result = client.call("vm.delete", {"name": args.name, "delete_disk": args.disk})
    if result["disk_deleted"]:
        note = " O disco também foi apagado."
    elif args.disk:
        note = " Não havia disco para apagar (a VM nunca foi ligada)."
    else:
        note = " O disco foi mantido (use --disk para apagá-lo)."
    print(f"VM '{args.name}' apagada.{note}")
    if bridge.get("card") and bridge.get("per_vm", True):
        print("A ponte desta VM continua configurada. Para remover:")
        print(f"  sudo edenvirt-net bridged remove --mac {bridge['mac']}")
    return 0


def cmd_rename(client: Client, args: argparse.Namespace) -> int:
    result = client.call("vm.rename", {"name": args.name, "new_name": args.new_name})
    print(f"VM '{args.name}' renomeada para '{result['name']}'.")
    return 0


_LONG_CALL_TIMEOUT = 6 * 3600.0  # copiar um disco grande leva minutos


def _print_warnings(result: dict[str, Any]) -> None:
    for warning in result.get("warnings", []):
        print(f"Aviso: {warning}")


def cmd_export(client: Client, args: argparse.Namespace) -> int:
    path = os.path.abspath(args.file)
    print(f"Exportando '{args.name}' (pode levar alguns minutos em discos grandes)...")
    result = client.call(
        "vm.export",
        {"name": args.name, "path": path, "overwrite": args.force},
        timeout=_LONG_CALL_TIMEOUT,
    )
    print(f"VM '{args.name}' exportada para {result['path']} ({result['bytes'] / 2**20:.1f} MiB).")
    _print_warnings(result)
    return 0


def cmd_import(client: Client, args: argparse.Namespace) -> int:
    path = os.path.abspath(args.file)
    params: dict[str, Any] = {"path": path}
    if args.name:
        params["name"] = args.name
    print("Importando (pode levar alguns minutos em discos grandes)...")
    result = client.call("vm.import", params, timeout=_LONG_CALL_TIMEOUT)
    print(f"VM '{result['name']}' importada. Para ligar: edenvirt start {result['name']}")
    _print_warnings(result)
    return 0


def cmd_clone(client: Client, args: argparse.Namespace) -> int:
    # Quem recusa é o daemon; aqui só se evita anunciar uma cópia que não vai começar.
    states = {vm["name"]: vm["state"] for vm in client.call("vm.list")}
    if states.get(args.name) == "stopped" and args.new_name not in states:
        print(f"Clonando '{args.name}' (pode levar alguns minutos em discos grandes)...")
    result = client.call(
        "vm.clone", {"name": args.name, "new_name": args.new_name}, timeout=_LONG_CALL_TIMEOUT
    )
    new_name = result["name"]
    print(f"VM '{args.name}' clonada em '{new_name}'. Para ligar: edenvirt start {new_name}")
    _print_warnings(result)
    return 0


def cmd_start(client: Client, args: argparse.Namespace) -> int:
    result = client.call("vm.start", {"name": args.name})
    print(f"VM '{args.name}' " + ("iniciada." if result["started"] else "já estava ligada."))
    return 0


def cmd_stop(client: Client, args: argparse.Namespace) -> int:
    params: dict[str, Any] = {"name": args.name, "force": args.force, "timeout": args.timeout}
    try:
        result = client.call("vm.stop", params, timeout=args.timeout + 30)
    except DaemonError as exc:
        if exc.code == "backend" and "não desligou" in exc.message:
            raise EdenVirtError(
                f"{exc.message}. Para forçar agora: edenvirt stop {args.name} --force"
            ) from exc
        raise
    print(f"VM '{args.name}' " + ("desligada." if result["stopped"] else "já estava parada."))
    return 0


def cmd_pause(client: Client, args: argparse.Namespace) -> int:
    client.call("vm.pause", {"name": args.name})
    print(f"VM '{args.name}' pausada.")
    return 0


def cmd_resume(client: Client, args: argparse.Namespace) -> int:
    client.call("vm.resume", {"name": args.name})
    print(f"VM '{args.name}' retomada.")
    return 0


def cmd_status(client: Client, args: argparse.Namespace) -> int:
    result = client.call("vm.status", {"name": args.name})
    if args.json:
        _print_json(result)
    else:
        print(f"{result['name']}: {_state(result['state'])}")
    return 0


def cmd_snapshot(client: Client, args: argparse.Namespace) -> int:
    action = args.snapshot_action
    if action == "list":
        items = client.call("snapshot.list", {"name": args.name})
        if not items:
            print(f"A VM '{args.name}' não tem snapshots.")
            return 0
        rows = [
            [s["name"], time.strftime("%Y-%m-%d %H:%M", time.localtime(s["created_at"]))]
            for s in items
        ]
        _table(["SNAPSHOT", "CRIADO EM"], rows)
        return 0
    client.call(f"snapshot.{action}", {"name": args.name, "snapshot": args.snapshot})
    done = {"create": "criado", "apply": "restaurado", "delete": "removido"}[action]
    print(f"Snapshot '{args.snapshot}' da VM '{args.name}' {done}.")
    return 0


def cmd_console(client: Client, args: argparse.Namespace) -> int:
    info = client.call("vm.console", {"name": args.name})
    if args.serial:
        code, label = parse_escape(args.escape)
        print(f"Console serial. Para sair, aperte {label}.")
        return current().serial_console(info["serial"], code)
    if current().display_mode().startswith("gtk"):
        raise EdenVirtError(
            "neste sistema o console gráfico é a janela do próprio QEMU, aberta quando a VM "
            "inicia. Para o console no terminal use 'edenvirt console NOME --serial'."
        )
    viewer = find_program("remote-viewer")
    if viewer is None:
        raise EdenVirtError(f"remote-viewer não encontrado; {install_hint('viewer')}")
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise EdenVirtError(
            "sem ambiente gráfico nesta sessão. Use 'edenvirt console NOME --serial' "
            "ou rode a CLI numa sessão com tela."
        )
    current().spawn_detached([viewer, f"spice+unix://{info['spice']}"])
    print(f"Console da VM '{args.name}' aberto.")
    return 0


# -- parser -----------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="edenvirt",
        description="Gerenciador de máquinas virtuais da EdenCore (QEMU/KVM).",
    )
    parser.add_argument("--version", action="version", version=f"edenvirt {__version__}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMANDO")

    def add(
        name: str, help_text: str, func: Command, *, vm: bool = True
    ) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_text, description=help_text)
        if vm:
            p.add_argument("name", metavar="NOME", help="nome da VM")
        p.set_defaults(func=func)
        return p

    p = add("list", "lista as VMs", cmd_list, vm=False)
    p.add_argument("--json", action="store_true", help="saída em JSON")

    p = add("show", "mostra a configuração de uma VM", cmd_show)
    p.add_argument("--json", action="store_true", help="saída em JSON")

    p = add("create", "cria uma VM", cmd_create)
    p.add_argument(
        "--os", choices=OS_TYPES, default="linux", help="tipo de sistema (padrão: linux)"
    )
    p.add_argument(
        "--memory", type=int, default=2048, metavar="MB", help="memória em MB (padrão: 2048)"
    )
    p.add_argument("--cpus", type=int, default=2, help="número de CPUs (padrão: 2)")
    p.add_argument(
        "--disk", type=int, default=20, metavar="GB", help="tamanho do disco em GB (padrão: 20)"
    )
    p.add_argument("--iso", metavar="ARQUIVO", help="imagem ISO de instalação")
    p.add_argument(
        "--network",
        choices=NETWORK_MODES,
        default="nat",
        help=(
            "modo de rede: nat (padrão), tap, hostonly (rede só com o computador), bridge "
            "(VM na rede local) ou none (só rede interna)"
        ),
    )
    p.add_argument(
        "--tap", metavar="NOME", help="tap do seu usuário (modo tap; veja 'edenvirt net')"
    )
    p.add_argument(
        "--hostonly",
        metavar="REDE",
        help="rede host-only (já implica --network hostonly; veja 'edenvirt net --hostonly')",
    )
    p.add_argument("--bridge", metavar="INTERFACE", help=argparse.SUPPRESS)
    p.add_argument(
        "--internal",
        metavar="REDE",
        help="liga uma segunda placa à rede interna REDE (só entre VMs; crie com 'network create')",
    )
    p.add_argument("--bios", action="store_true", help="usa BIOS em vez de UEFI")
    p.add_argument(
        "--cpu-compat",
        action="store_true",
        help="CPU sem XSAVE, para Windows que trava no logo com o WHPX (o convidado perde AVX)",
    )

    p = add("edit", "altera uma VM parada (memória, CPUs, ISO, rede e disco)", cmd_edit)
    p.add_argument("--memory", type=int, metavar="MB", help="nova memória em MB")
    p.add_argument("--cpus", type=int, help="novo número de CPUs")
    compat_group = p.add_mutually_exclusive_group()
    compat_group.add_argument(
        "--cpu-compat",
        action="store_true",
        help="liga a CPU sem XSAVE (Windows que trava no logo com o WHPX; perde AVX)",
    )
    compat_group.add_argument("--no-cpu-compat", action="store_true", help="volta à CPU padrão")
    iso_group = p.add_mutually_exclusive_group()
    iso_group.add_argument("--iso", metavar="ARQUIVO", help="monta ou troca a imagem ISO")
    iso_group.add_argument("--no-iso", action="store_true", help="ejeta a ISO")
    p.add_argument(
        "--network",
        choices=NETWORK_MODES,
        help="novo modo de rede: nat, tap, hostonly, bridge (VM na rede local) ou none",
    )
    p.add_argument("--tap", metavar="NOME", help="tap do seu usuário (já implica --network tap)")
    p.add_argument(
        "--hostonly", metavar="REDE", help="rede host-only (já implica --network hostonly)"
    )
    internal_group = p.add_mutually_exclusive_group()
    internal_group.add_argument(
        "--internal", metavar="REDE", help="liga a segunda placa à rede interna REDE"
    )
    internal_group.add_argument(
        "--no-internal", action="store_true", help="remove a placa da rede interna"
    )
    p.add_argument(
        "--disk-size",
        type=int,
        metavar="GB",
        help="novo tamanho do disco em GB (só aumenta; não tem volta)",
    )
    p.add_argument("--yes", action="store_true", help="não pede confirmação ao aumentar o disco")
    p.add_argument("--undo", action="store_true", help="desfaz a última edição")
    p.add_argument("--json", action="store_true", help="saída em JSON")

    p = add("net", "lista os taps do seu usuário (rede em modo tap)", cmd_net, vm=False)
    p.add_argument("--hostonly", action="store_true", help="lista as redes host-only")
    p.add_argument("--json", action="store_true", help="saída em JSON")

    p = add("rename", "renomeia uma VM parada (move a pasta e o disco)", cmd_rename)
    p.add_argument("new_name", metavar="NOVO_NOME", help="novo nome da VM")

    p = add("clone", "copia uma VM parada para uma VM nova e independente", cmd_clone)
    p.add_argument("new_name", metavar="NOVO_NOME", help="nome do clone")

    p = add("export", "exporta uma VM parada para um arquivo .evm", cmd_export)
    p.add_argument("file", metavar="ARQUIVO.evm", help="arquivo de destino (termina em .evm)")
    p.add_argument("--force", action="store_true", help="sobrescreve o arquivo se ele já existir")

    p = add("import", "cria uma VM a partir de um arquivo .evm", cmd_import, vm=False)
    p.add_argument("file", metavar="ARQUIVO.evm", help="arquivo exportado pelo EdenVirt")
    p.add_argument("--name", metavar="NOME", help="nome da nova VM (padrão: o nome no arquivo)")

    p = add("delete", "apaga uma VM (o disco é mantido, salvo com --disk)", cmd_delete)
    p.add_argument("--disk", action="store_true", help="apaga também o disco")
    p.add_argument("--yes", action="store_true", help="não pede confirmação ao apagar o disco")

    add("start", "liga uma VM", cmd_start)

    p = add("stop", "desliga uma VM (pedido ACPI)", cmd_stop)
    p.add_argument("--force", action="store_true", help="encerra à força se o sistema não desligar")
    p.add_argument(
        "--timeout", type=int, default=60, metavar="S", help="espera em segundos (padrão: 60)"
    )

    add("pause", "pausa uma VM", cmd_pause)
    add("resume", "retoma uma VM pausada", cmd_resume)

    p = sub.add_parser("network", help="gerencia redes internas (só entre VMs, sem root)")
    nets = p.add_subparsers(dest="network_action", required=True, metavar="AÇÃO")
    for action, text, needs_name in (
        ("list", "lista as redes internas", False),
        ("create", "cria uma rede interna", True),
        ("delete", "apaga uma rede interna sem VMs", True),
    ):
        np_ = nets.add_parser(action, help=text, description=text)
        if needs_name:
            np_.add_argument("net_name", metavar="REDE", help="nome da rede interna")
        else:
            np_.add_argument("--json", action="store_true", help="saída em JSON")
        np_.set_defaults(func=cmd_network)

    p = add("status", "mostra o estado de uma VM", cmd_status)
    p.add_argument("--json", action="store_true", help="saída em JSON")

    p = sub.add_parser("snapshot", help="gerencia snapshots (com a VM desligada)")
    snap = p.add_subparsers(dest="snapshot_action", required=True, metavar="AÇÃO")
    for action, text, needs_name in (
        ("list", "lista os snapshots", False),
        ("create", "cria um snapshot", True),
        ("apply", "restaura um snapshot", True),
        ("delete", "remove um snapshot", True),
    ):
        sp = snap.add_parser(action, help=text, description=text)
        sp.add_argument("name", metavar="NOME", help="nome da VM")
        if needs_name:
            sp.add_argument("snapshot", metavar="SNAPSHOT", help="nome do snapshot")
        sp.set_defaults(func=cmd_snapshot)

    p = add("console", "abre o console da VM", cmd_console)
    p.add_argument("--serial", action="store_true", help="usa o console serial no terminal")
    p.add_argument(
        "--escape",
        default=os.environ.get("EDENVIRT_ESCAPE", DEFAULT_ESCAPE),
        metavar="TECLA",
        help="tecla de saída do console serial: ctrl-q (padrão), ctrl-], ctrl-\\, ctrl-^, ctrl-_ "
        "ou ctrl-<letra>; também pode vir da variável EDENVIRT_ESCAPE",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        client = ensure_daemon()
        return int(args.func(client, args))
    except DaemonError as exc:
        print(f"edenvirt: {exc.message}", file=sys.stderr)
        return 1
    except EdenVirtError as exc:
        print(f"edenvirt: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
