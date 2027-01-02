"""Regras da GUI que não dependem de Qt: ações por estado, validação e comandos externos.

Segurança por Design
- Privilégios: nenhum.
- Arquivos sensíveis: nenhum acessado. Só confere se a ISO escolhida existe.
- Mitigação: reaproveita as validações do núcleo antes de enviar ao daemon (que valida
  de novo). O caminho do socket SPICE que o daemon informa só vira argumento do
  remote-viewer se for absoluto, estiver dentro do diretório de runtime do usuário e
  tiver só caracteres seguros. O programa externo é chamado com lista de argumentos,
  sem shell.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core import paths
from ..core.errors import EdenVirtError, ValidationError
from ..core.validation import (
    MIN_MEMORY_MB,
    NETWORK_MODES,
    OS_TYPES,
    validate_choice,
    validate_cpus,
    validate_disk_gb,
    validate_hostonly,
    validate_iface,
    validate_mac,
    validate_memory_mb,
    validate_name,
    validate_snapshot_name,
)
from ..platforms import CAP_GUI_SERIAL, current, windows_bridge
from ..platforms.distro import install_hint
from ..platforms.search import find_program

STATE_LABELS = {
    "stopped": "parada",
    "running": "ligada",
    "paused": "pausada",
    "error": "erro",
    "unknown": "desconhecido",
}

# Ações por estado. "snapshots" libera criar, restaurar e apagar e "edit" libera a edição
# (o daemon só aceita as duas com a VM parada). Estado "error" ou desconhecido não libera nada.
_ACTIONS_BY_STATE: dict[str, frozenset[str]] = {
    "stopped": frozenset({"start", "edit", "rename", "clone", "delete", "snapshots", "export"}),
    "running": frozenset({"stop", "force", "pause", "show", "serial"}),
    "paused": frozenset({"resume", "force"}),
}

_SAFE_SOCKET_PATH = re.compile(r"^/[A-Za-z0-9_./-]+$")


@dataclass(frozen=True)
class Profile:
    """Sugestão do assistente "Nova VM" para um tipo de sistema. Tudo continua editável."""

    key: str
    label: str
    os_type: str
    memory_mb: int
    cpus: int
    disk_gb: int
    description: str


PROFILES: tuple[Profile, ...] = (
    Profile(
        "linux-server",
        "Linux servidor (Debian/Ubuntu)",
        "linux",
        2048,
        2,
        20,
        "Instalação em modo texto ou mínima, sem área de trabalho. Bom para laboratório de redes.",
    ),
    Profile(
        "linux-desktop",
        "Linux com área de trabalho",
        "linux",
        4096,
        2,
        40,
        "Debian, Ubuntu ou derivados com ambiente gráfico. Pede mais memória e disco.",
    ),
    Profile(
        "windows",
        "Windows",
        "windows",
        4096,
        2,
        64,
        "Windows 10 e similares. O EdenVirt ainda não tem TPM virtual: o Windows 11 não instala.",
    ),
    Profile(
        "other",
        "Outro / genérico",
        "other",
        1024,
        1,
        10,
        "BSD, firewalls, roteadores virtuais e o que não se encaixa acima. Valores mínimos.",
    ),
)
PROFILE_BY_KEY = {p.key: p for p in PROFILES}
DEFAULT_PROFILE = "linux-server"
HOST_MEMORY_WARN_RATIO = 0.75


def suggested_resources(
    profile: Profile, host_memory_mb: int, host_cpus: int
) -> tuple[int, int, int]:
    """Memória, CPUs e disco sugeridos, sem passar de metade da memória nem das CPUs do computador.

    É só sugestão: o usuário pode subir os valores (e vê o aviso). Com o computador
    desconhecido (0), vale o perfil como está.
    """
    memory = profile.memory_mb
    if host_memory_mb > 0:
        half = host_memory_mb // 2 // 256 * 256  # múltiplos de 256 MB, como o seletor
        memory = max(MIN_MEMORY_MB, min(memory, half))
    cpus = profile.cpus
    if host_cpus > 0:
        cpus = max(1, min(cpus, host_cpus))
    return memory, cpus, profile.disk_gb


def ensure_evm_suffix(path: str) -> tuple[str, bool]:
    """Garante a extensão .evm. Devolve (caminho, True se precisou acrescentar)."""
    if path.endswith(".evm"):
        return path, False
    return path + ".evm", True


def host_resources() -> tuple[int, int]:
    """(memória total em MB, CPUs) do computador. (0, 0) se não der para saber."""
    return current().host_resources()


def resource_warnings(memory_mb: int, cpus: int, host_memory_mb: int, host_cpus: int) -> list[str]:
    """Avisos (não bloqueiam) quando a VM pede mais do que o computador tem."""
    warnings: list[str] = []
    if host_memory_mb > 0:
        if memory_mb > host_memory_mb:
            warnings.append(
                f"Memória acima do total do computador ({host_memory_mb} MB): a VM não vai ligar."
            )
        elif memory_mb > host_memory_mb * HOST_MEMORY_WARN_RATIO:
            warnings.append(
                f"Memória acima de 75% do computador ({host_memory_mb} MB): ele pode ficar lento."
            )
    if host_cpus > 0 and cpus > host_cpus:
        warnings.append(f"Mais CPUs do que o computador tem ({host_cpus}): a VM ficará mais lenta.")
    return warnings


def state_label(state: str) -> str:
    return STATE_LABELS.get(state, state)


def available_actions(state: str, *, busy: bool = False) -> frozenset[str]:
    """Ações liberadas para uma VM no estado dado. Com operação em andamento, nenhuma."""
    if busy:
        return frozenset()
    return _ACTIONS_BY_STATE.get(state, frozenset())


_HOSTONLY_MISSING = "escolha uma rede host-only (crie com 'sudo edenvirt-net hostonly create NOME')"


def validate_new_vm(
    *,
    name: str,
    os_type: str,
    memory_mb: int,
    cpus: int,
    disk_gb: int,
    iso: str = "",
    uefi: bool = True,
    network_mode: str = "nat",
    tap: str = "",
    internal: str = "",
    hostonly: str = "",
    cpu_compat: bool = False,
    existing_names: frozenset[str] | set[str] = frozenset(),
) -> tuple[dict[str, Any], dict[str, str]]:
    """Valida o formulário. Devolve (parâmetros para vm.create, erros por campo)."""
    errors: dict[str, str] = {}
    params: dict[str, Any] = {}

    def check(field: str, fn: Any, *args: Any) -> Any:
        try:
            return fn(*args)
        except ValidationError as exc:
            errors[field] = str(exc)
            return None

    name = name.strip()
    value = check("name", validate_name, name)
    if value is not None and name in existing_names:
        errors["name"] = f"já existe uma VM chamada '{name}'"
    params["name"] = name
    params["os_type"] = check("os_type", validate_choice, os_type, "sistema", OS_TYPES)
    params["memory_mb"] = check("memory_mb", validate_memory_mb, memory_mb)
    params["cpus"] = check("cpus", validate_cpus, cpus)
    params["disk_gb"] = check("disk_gb", validate_disk_gb, disk_gb)
    params["uefi"] = bool(uefi)
    if cpu_compat:  # só vai na chamada quando ligado, como no arquivo da VM
        params["cpu_compat"] = True
    params["network_mode"] = check(
        "network_mode", validate_choice, network_mode, "rede", NETWORK_MODES
    )
    if network_mode == "tap":
        tap = tap.strip()
        if not tap:
            errors["tap"] = "escolha um tap (crie com 'sudo edenvirt-net setup')"
        else:
            params["tap"] = check("tap", validate_iface, tap)
    elif network_mode == "hostonly":
        hostonly = hostonly.strip()
        if not hostonly:
            errors["hostonly"] = _HOSTONLY_MISSING
        else:
            params["hostonly"] = check("hostonly", validate_hostonly, hostonly)
    internal = internal.strip()
    if internal:
        params["internal"] = check("internal", validate_name, internal)
    if network_mode == "none" and not internal:
        errors["internal"] = "sem rede principal, escolha uma rede interna"
    iso = iso.strip()
    if iso:
        path = Path(iso)
        if not path.is_file():
            errors["iso"] = f"ISO não encontrada: {iso}"
        params["iso"] = os.path.abspath(iso)
    return params, errors


def validate_edit_vm(
    current: dict[str, Any],
    *,
    memory_mb: int,
    cpus: int,
    disk_gb: int,
    iso: str = "",
    network_mode: str = "nat",
    tap: str = "",
    internal: str = "",
    hostonly: str = "",
    cpu_compat: bool = False,
) -> tuple[dict[str, Any], dict[str, str]]:
    """Valida o formulário de edição contra a VM atual (resposta de vm.get).

    Devolve (só os campos que mudaram, erros por campo). Nome, sistema e firmware não
    entram: só mudam recriando a VM. O disco só pode aumentar.
    """
    errors: dict[str, str] = {}
    changes: dict[str, Any] = {}

    def check(field: str, fn: Any, *args: Any) -> Any:
        try:
            return fn(*args)
        except ValidationError as exc:
            errors[field] = str(exc)
            return None

    value = check("memory_mb", validate_memory_mb, memory_mb)
    if value is not None and value != current["memory_mb"]:
        changes["memory_mb"] = value
    value = check("cpus", validate_cpus, cpus)
    if value is not None and value != current["cpus"]:
        changes["cpus"] = value
    if bool(cpu_compat) != bool(current.get("cpu_compat", False)):
        changes["cpu_compat"] = bool(cpu_compat)
    value = check("disk_gb", validate_disk_gb, disk_gb)
    size = current["disk"]["size_gb"]
    if value is not None and value < size:
        errors["disk_gb"] = f"o disco tem {size} GB e só pode aumentar"
    elif value is not None and value > size:
        changes["disk_gb"] = value

    iso = iso.strip()
    if iso:
        if not Path(iso).is_file():
            errors["iso"] = f"ISO não encontrada: {iso}"
        elif os.path.abspath(iso) != current.get("iso"):
            changes["iso"] = os.path.abspath(iso)
    elif current.get("iso"):
        changes["iso"] = None  # esvaziar o campo ejeta a ISO

    old_net = current["network"]
    if network_mode == "bridge":
        if old_net["mode"] != "bridge" or old_net.get("bridge"):  # ou VM do modo antigo
            changes["network_mode"] = "bridge"
    elif network_mode == "tap":
        tap = tap.strip()
        if not tap:
            errors["tap"] = "escolha um tap (crie com 'sudo edenvirt-net setup')"
        else:
            tap = check("tap", validate_iface, tap)
            if tap is not None and (old_net["mode"] != "tap" or old_net.get("tap") != tap):
                changes["network_mode"] = "tap"
                changes["tap"] = tap
    elif network_mode == "hostonly":
        hostonly = hostonly.strip()
        if not hostonly:
            errors["hostonly"] = _HOSTONLY_MISSING
        else:
            hostonly = check("hostonly", validate_hostonly, hostonly)
            if hostonly is not None and (
                old_net["mode"] != "hostonly" or old_net.get("hostonly") != hostonly
            ):
                changes["network_mode"] = "hostonly"
                changes["hostonly"] = hostonly
    elif network_mode == "nat":
        if old_net["mode"] != "nat":
            changes["network_mode"] = "nat"
    elif network_mode == "none":
        if old_net["mode"] != "none":
            changes["network_mode"] = "none"
    else:
        errors["network_mode"] = "modo de rede inválido"

    internal = internal.strip()
    old_internal = (current.get("internal") or {}).get("network", "")
    if internal:
        value = check("internal", validate_name, internal)
        if value is not None and value != old_internal:
            changes["internal"] = value
    elif old_internal:
        changes["internal"] = None  # "Nenhuma" remove a placa
    if network_mode == "none" and not internal:
        errors["internal"] = "sem rede principal, escolha uma rede interna"
    return changes, errors


# No Arch o pacote instala em /usr/bin, o caminho real que a política do polkit precisa citar.
_HELPERS = ("/usr/bin/edenvirt-net", "/usr/sbin/edenvirt-net", "/usr/local/sbin/edenvirt-net")


def bridge_command(mac: str, card: str = "", *, helpers: tuple[str, ...] = _HELPERS) -> list[str]:
    """Comando que pede a senha de administrador e ativa (com `card`) ou remove a ponte."""
    helper = next((path for path in helpers if os.path.isfile(path)), "")
    if not helper:
        raise ValidationError("edenvirt-net não encontrado; instale o pacote do EdenVirt")
    mac = validate_mac(mac)
    if card:
        tail = ["add", "--iface", validate_iface(card), "--mac", mac]
    else:
        tail = ["remove", "--mac", mac]
    return ["pkexec", helper, "bridged", *tail]


def run_bridge_command(command: list[str]) -> str:
    """Executa o comando da ponte. Devolve a mensagem de erro, ou "" se deu certo."""
    try:
        done = subprocess.run(  # noqa: S603
            command, capture_output=True, text=True, timeout=180, check=False
        )
    except FileNotFoundError:
        return "pkexec não encontrado; instale o pacote 'pkexec' ou use o terminal com sudo"
    except subprocess.TimeoutExpired:
        return "o pedido de autorização não foi respondido a tempo"
    if done.returncode == 0:
        return ""
    # Sem agente gráfico o pkexec falha antes de perguntar a senha (visto no XFCE).
    if done.returncode in (126, 127) and "authentication agent" in done.stderr.lower():
        return (
            "não há agente de autenticação nesta sessão para pedir a senha. No XFCE, instale "
            "o pacote 'mate-polkit' e entre de novo na sessão. Pelo terminal: "
            f"sudo {' '.join(command[1:])}"
        )
    if done.returncode in (126, 127):
        return "a autorização foi cancelada ou recusada"
    lines = done.stderr.strip().splitlines()
    return lines[-1] if lines else f"o configurador falhou (código {done.returncode})"


WINDOWS_BRIDGE_DONE = {
    "setup": "Ponte configurada.",
    "on": "Ponte ligada.",
    "off": "Ponte desligada.",
    "remove": "Ponte removida.",
}


def windows_bridge_arguments(verb: str, card_id: str = "", adapters: int = 1) -> list[str]:
    """Argumentos do configurador elevado; só o formato exato que ele aceita."""
    if verb in ("on", "off", "remove"):
        return [verb]
    if verb != "setup" or not windows_bridge.GUID_RE.fullmatch(card_id):
        raise ValidationError("escolha uma placa de rede cabeada")
    if not 1 <= adapters <= windows_bridge.MAX_ADAPTERS:
        raise ValidationError(f"escolha de 1 a {windows_bridge.MAX_ADAPTERS} adaptadores")
    return ["setup", "--card", card_id, "--adapters", str(adapters)]


def run_windows_bridge(arguments: list[str]) -> tuple[str, bool]:
    """Roda o configurador pelo UAC. Devolve (erro ou "", precisa montar a ponte à mão)."""
    program = windows_bridge.configurator()
    if program is None:
        return "o configurador da ponte não está instalado", False
    try:
        code = windows_bridge.run_elevated(program, arguments)
    except (EdenVirtError, OSError) as exc:
        return str(exc), False
    message = windows_bridge.RESULTS.get(code, windows_bridge.RESULTS[8])
    return message, code == windows_bridge.BRIDGE_BY_HAND


def open_network_connections() -> None:
    """Abre "Conexões de Rede" do Windows, para montar a ponte à mão."""
    system = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
    try:
        subprocess.Popen([str(system / "control.exe"), "ncpa.cpl"])  # noqa: S603
    except OSError:
        pass


def disk_grow_question(name: str, old_gb: int, new_gb: int) -> str:
    return (
        f"Aumentar o disco de '{name}' de {old_gb} GB para {new_gb} GB?\n"
        "Não dá para reduzir depois. O sistema dentro da VM precisará estender a partição."
    )


def validate_rename(new_name: str, current: str, existing_names: frozenset[str] | set[str]) -> str:
    """Valida o nome novo da VM. Levanta ValidationError com a mensagem para mostrar."""
    new_name = validate_name(new_name.strip())
    if new_name == current:
        raise ValidationError("o nome novo é igual ao atual")
    if new_name in existing_names:
        raise ValidationError(f"já existe uma VM chamada '{new_name}'")
    return new_name


def suggest_clone_name(name: str, existing_names: frozenset[str] | set[str]) -> str:
    """Primeiro nome livre no formato NOME-clone, NOME-clone2..., dentro de 32 caracteres."""
    number = 1
    while True:
        suffix = "-clone" if number == 1 else f"-clone{number}"
        candidate = name[: 32 - len(suffix)] + suffix
        if candidate not in existing_names:
            return candidate
        number += 1


def validate_snapshot(name: str) -> str:
    return validate_snapshot_name(name.strip())


def default_snapshot_name(now: float | None = None) -> str:
    return time.strftime("snap-%Y%m%d-%H%M", time.localtime(now))


def describe_vm(info: dict[str, Any]) -> str:
    """Texto de detalhes de uma VM (resposta de vm.get)."""
    net = info["network"]
    extra = net.get("tap") or net.get("bridge") or net.get("hostonly")
    network = net["mode"] + (f" ({extra})" if extra else "")
    lines = [
        f"Nome:      {info['name']}",
        f"Estado:    {state_label(info['state'])}",
        f"Sistema:   {info['os_type']}",
        f"Memória:   {info['memory_mb']} MB",
        f"CPUs:      {info['cpus']}",
        f"Firmware:  {'UEFI' if info['uefi'] else 'BIOS'}",
        *(["CPU:       modo de compatibilidade (sem XSAVE)"] if info.get("cpu_compat") else []),
        f"Disco:     {info['disk']['path']} ({info['disk']['size_gb']} GB)",
        f"ISO:       {info.get('iso', '-')}",
        f"Rede:      {network}, MAC {net['mac']}"
        if net["mode"] != "none"
        else "Rede:      nenhuma",
    ]
    internal = info.get("internal")
    if internal:
        lines.append(f"Rede int.: {internal['network']}, MAC {internal['mac']}")
    return "\n".join(lines)


def format_created(created_at: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(created_at))


def stop_error_hint(code: str, message: str) -> str:
    """Acrescenta a dica de forçar quando o desligamento por ACPI foi ignorado."""
    if code == "backend" and "não desligou" in message:
        base = message.split(";")[0].rstrip(". ")
        return f"{base}. Use 'Forçar desligamento' para cortar agora."
    return message


def daemon_summary(info: dict[str, Any], gui_version: str) -> str:
    """Texto da barra de status. Avisa se o daemon em execução é de outra versão."""
    text = f"edenvirtd {info['version']} (aceleração {info['accel']})"
    if info["version"] != gui_version:
        text += (
            f"  |  AVISO: o daemon é de outra versão que a GUI ({gui_version}). "
            "Para trocar: pkill -f 'edenvirt.daemon|bin/edenvirtd' (as VMs não são afetadas)"
        )
    return text


def spice_uri(socket_path: str) -> str:
    """URI para o remote-viewer. Recusa caminho fora do runtime do usuário ou com
    caractere que mudaria o sentido da URI."""
    if not _SAFE_SOCKET_PATH.fullmatch(socket_path):
        raise EdenVirtError("caminho do socket SPICE com caractere inesperado; recusando")
    real = os.path.realpath(socket_path)
    base = os.path.realpath(paths.runtime_dir())
    if os.path.commonpath([real, base]) != base:
        raise EdenVirtError("o socket SPICE está fora do diretório de runtime; recusando")
    return f"spice+unix://{socket_path}"


def serial_socket_path(socket_path: str) -> str:
    """Caminho do canal serial para a GUI. Recusa caminho fora do runtime do usuário."""
    if not current().supports(CAP_GUI_SERIAL):
        raise EdenVirtError(
            "o console serial dentro da janela ainda não existe neste sistema; "
            "use no terminal: edenvirt console NOME --serial"
        )
    if not _SAFE_SOCKET_PATH.fullmatch(socket_path):
        raise EdenVirtError("caminho do socket serial com caractere inesperado; recusando")
    real = os.path.realpath(socket_path)
    base = os.path.realpath(paths.runtime_dir())
    if os.path.commonpath([real, base]) != base:
        raise EdenVirtError("o socket serial está fora do diretório de runtime; recusando")
    return socket_path


def viewer_command(socket_path: str) -> list[str]:
    viewer = find_program("remote-viewer")
    if viewer is None:
        raise EdenVirtError(f"remote-viewer não encontrado; {install_hint('viewer')}")
    return [viewer, spice_uri(socket_path)]
