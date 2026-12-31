"""Ponte no Windows: leitura das placas e adaptadores, sem privilégio.

Segurança por Design
- Privilégios: nenhum. Só lê o registro (o que qualquer usuário pode ler), consulta
  `netsh bridge list` e, quando a pessoa pede, chama o configurador pelo UAC.
- Arquivos sensíveis: nenhum. A configuração da ponte fica em
  HKLM\\SOFTWARE\\EdenCore\\EdenVirt\\Bridge, que só administradores alteram.
- Mitigação: o configurador só é oferecido quando o EdenVirt foi instalado em
  `Program Files`; um executável em pasta do usuário nunca é elevado.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core.errors import EdenVirtError

CLASS_KEY = r"SYSTEM\CurrentControlSet\Control\Class\{4D36E972-E325-11CE-BFC1-08002BE10318}"
NETWORK_KEY = r"SYSTEM\CurrentControlSet\Control\Network\{4D36E972-E325-11CE-BFC1-08002BE10318}"
CONFIG_KEY = r"SOFTWARE\EdenCore\EdenVirt\Bridge"

CONFIGURATOR = "edenvirt-bridge.exe"
MAX_ADAPTERS = 4
ADAPTER_NAMES = ("EdenVirtTap", "EdenVirtTap2", "EdenVirtTap3", "EdenVirtTap4")
GUID_RE = re.compile(r"\{[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\}")

_NCF_PHYSICAL = 0x4
_IF_ETHERNET = 6
_MEDIA_WIRED = (0, 14)  # não informado ou 802.3 (9 é Wi-Fi, 10 é Bluetooth)
_ERROR_CANCELLED = 1223


@dataclass(frozen=True, slots=True)
class NetDevice:
    guid: str
    name: str
    component_id: str
    if_type: int
    media: int
    characteristics: int
    instance_id: str

    @property
    def is_tap(self) -> bool:
        return self.component_id.lower().endswith("tap0901")

    @property
    def is_wired_card(self) -> bool:
        return (
            bool(self.characteristics & _NCF_PHYSICAL)
            and self.if_type == _IF_ETHERNET
            and self.media in _MEDIA_WIRED
            and not self.is_tap
        )


@dataclass(frozen=True, slots=True)
class BridgeConfig:
    adapters: tuple[str, ...] = ()  # GUIDs dos adaptadores que o EdenVirt criou
    card: str = ""  # GUID da placa física escolhida
    created_bridge: str = ""  # GUID da ponte de rede, se fomos nós que a criamos
    enabled: bool = False
    bridged: tuple[str, ...] = ()  # adaptadores que já estão na ponte de rede
    offload: tuple[str, ...] = ()  # "propriedade=valor" que a placa tinha antes da ponte


def _value(key: Any, name: str, default: Any) -> Any:
    import winreg

    try:
        return winreg.QueryValueEx(key, name)[0]  # type: ignore[attr-defined,unused-ignore]
    except OSError:
        return default


def _device_present(instance_id: str) -> bool:
    """False para dispositivo "fantasma" (removido, mas ainda no registro)."""
    import ctypes

    node = ctypes.c_uint32()
    cfgmgr = ctypes.WinDLL("cfgmgr32")  # type: ignore[attr-defined,unused-ignore]
    locate = cfgmgr.CM_Locate_DevNodeW
    locate.argtypes = [ctypes.POINTER(ctypes.c_uint32), ctypes.c_wchar_p, ctypes.c_uint32]
    locate.restype = ctypes.c_uint32
    return bool(locate(ctypes.byref(node), instance_id, 0) == 0)


def net_devices() -> list[NetDevice]:
    """Adaptadores de rede presentes, com o nome que aparece em "Conexões de Rede"."""
    import winreg

    hklm = winreg.HKEY_LOCAL_MACHINE  # type: ignore[attr-defined,unused-ignore]
    access = winreg.KEY_READ | winreg.KEY_WOW64_64KEY  # type: ignore[attr-defined,unused-ignore]
    found: list[NetDevice] = []
    try:
        root = winreg.OpenKey(hklm, CLASS_KEY, 0, access)  # type: ignore[attr-defined,unused-ignore]
    except OSError:
        return found
    with root:
        index = 0
        while True:
            try:
                sub = winreg.EnumKey(root, index)  # type: ignore[attr-defined,unused-ignore]
            except OSError:
                break
            index += 1
            if not sub.isdigit():
                continue
            try:
                with winreg.OpenKey(root, sub, 0, access) as key:  # type: ignore[attr-defined,unused-ignore]
                    guid = str(_value(key, "NetCfgInstanceId", ""))
                    instance = str(_value(key, "DeviceInstanceID", ""))
                    if not GUID_RE.fullmatch(guid) or not instance:
                        continue
                    component = str(_value(key, "ComponentId", ""))
                    if_type = int(_value(key, "*IfType", 0))
                    media = int(_value(key, "*PhysicalMediaType", 0))
                    chars = int(_value(key, "Characteristics", 0))
                path = rf"{NETWORK_KEY}\{guid}\Connection"
                with winreg.OpenKey(hklm, path, 0, access) as conn:  # type: ignore[attr-defined,unused-ignore]
                    name = str(_value(conn, "Name", ""))
            except (OSError, ValueError):
                continue
            if name and _device_present(instance):
                found.append(NetDevice(guid, name, component, if_type, media, chars, instance))
    return found


def read_config() -> BridgeConfig:
    import winreg

    access = winreg.KEY_READ | winreg.KEY_WOW64_64KEY  # type: ignore[attr-defined,unused-ignore]
    try:
        with winreg.OpenKey(  # type: ignore[attr-defined,unused-ignore]
            winreg.HKEY_LOCAL_MACHINE,  # type: ignore[attr-defined,unused-ignore]
            CONFIG_KEY,
            0,
            access,
        ) as key:
            return BridgeConfig(
                adapters=tuple(_value(key, "Adapters", []) or []),
                card=str(_value(key, "Card", "")),
                created_bridge=str(_value(key, "CreatedBridge", "")),
                enabled=bool(_value(key, "Enabled", 0)),
                bridged=tuple(_value(key, "Bridged", []) or []),
                offload=tuple(_value(key, "Offload", []) or []),
            )
    except OSError:
        return BridgeConfig()


def bridge_exists() -> bool | None:
    """Há uma ponte de rede no Windows? None quando não dá para saber (sem `netsh bridge`)."""
    system = os.environ.get("SYSTEMROOT", r"C:\Windows")
    try:
        done = subprocess.run(  # noqa: S603
            [os.path.join(system, "System32", "netsh.exe"), "bridge", "list"],
            capture_output=True,
            timeout=15,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return bool(GUID_RE.search(done.stdout.decode("utf-8", errors="replace")))


def wired_cards(devices: Sequence[NetDevice]) -> list[NetDevice]:
    return sorted((d for d in devices if d.is_wired_card), key=lambda d: d.name)


def own_adapters(devices: Sequence[NetDevice]) -> list[NetDevice]:
    """Só os adaptadores TAP com o nosso nome; os de VPN e outros programas ficam de fora."""
    mine = [d for d in devices if d.is_tap and d.name in ADAPTER_NAMES]
    return sorted(mine, key=lambda d: ADAPTER_NAMES.index(d.name))


def _is_inside(path: Path, parent: str) -> bool:
    if not parent:
        return False
    child = os.path.normcase(os.path.abspath(path))
    base = os.path.normcase(os.path.abspath(parent))
    return child.startswith(base + os.sep)


def configurator() -> Path | None:
    """O configurador instalado, ou None (instalação só do usuário, ou fora do instalador)."""
    if not getattr(sys, "frozen", False):
        return None
    path = Path(sys.executable).with_name(CONFIGURATOR)
    roots = (os.environ.get("ProgramW6432", ""), os.environ.get("ProgramFiles", ""))
    if path.is_file() and any(_is_inside(path, root) for root in roots):
        return path
    return None


def run_elevated(program: Path, arguments: Sequence[str]) -> int:
    """Roda `program` pelo UAC, espera terminar e devolve o código de saída."""
    import ctypes
    from ctypes import wintypes

    for argument in arguments:
        if not re.fullmatch(r"[A-Za-z0-9{}-]{1,64}", argument):
            raise EdenVirtError("argumento inválido para o configurador da ponte")

    class _Info(ctypes.Structure):
        _fields_ = [  # noqa: RUF012
            ("cbSize", wintypes.DWORD),
            ("fMask", wintypes.ULONG),
            ("hwnd", wintypes.HWND),
            ("lpVerb", wintypes.LPCWSTR),
            ("lpFile", wintypes.LPCWSTR),
            ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR),
            ("nShow", ctypes.c_int),
            ("hInstApp", wintypes.HINSTANCE),
            ("lpIDList", ctypes.c_void_p),
            ("lpClass", wintypes.LPCWSTR),
            ("hkeyClass", wintypes.HKEY),
            ("dwHotKey", wintypes.DWORD),
            ("hIcon", wintypes.HANDLE),
            ("hProcess", wintypes.HANDLE),
        ]

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)  # type: ignore[attr-defined,unused-ignore]
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined,unused-ignore]
    execute = shell32.ShellExecuteExW
    execute.argtypes = [ctypes.POINTER(_Info)]
    execute.restype = wintypes.BOOL
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    info = _Info()
    info.cbSize = ctypes.sizeof(_Info)
    info.fMask = 0x40  # SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = "runas"
    info.lpFile = str(program)
    info.lpParameters = " ".join(arguments)
    info.lpDirectory = str(program.parent)
    info.nShow = 0
    if not execute(ctypes.byref(info)):
        if ctypes.get_last_error() == _ERROR_CANCELLED:  # type: ignore[attr-defined,unused-ignore]
            return _ERROR_CANCELLED
        raise EdenVirtError("o Windows não abriu o configurador da ponte")
    try:
        if kernel32.WaitForSingleObject(info.hProcess, 180_000) != 0:
            raise EdenVirtError("o configurador da ponte não respondeu a tempo")
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code)):
            raise EdenVirtError("não foi possível ler o resultado do configurador")
        return int(code.value)
    finally:
        kernel32.CloseHandle(info.hProcess)


RESULTS = {
    0: "",
    2: "o configurador recusou os parâmetros",
    3: "o configurador precisa de permissão de administrador",
    4: "a placa escolhida não foi encontrada ou não é uma placa cabeada",
    5: "os arquivos do driver não conferem; reinstale o EdenVirt",
    6: "o driver do adaptador virtual não pôde ser instalado",
    7: (
        "os adaptadores foram criados, mas o Windows não montou a ponte sozinho. Em "
        '"Conexões de Rede", selecione a placa e os adaptadores EdenVirtTap, clique com o '
        "botão direito e escolha 'Conexões de Ponte'. Se eles já estiverem na ponte, "
        "nada mais precisa ser feito"
    ),
    8: "o configurador falhou; veja o Visualizador de Eventos, origem EdenVirt",
    9: (
        "a ponte deixaria este computador sem internet e foi desfeita. Confira a conexão. "
        "Se a placa usa IP fixo, a ponte não herda essa configuração"
    ),
    10: "já há uma alteração da ponte em andamento; espere até dois minutos",
    11: (
        'a ponte de rede tem outros adaptadores e nada foi alterado. Em "Conexões de Rede", '
        "clique com o botão direito na Ponte de Rede, escolha Excluir e depois em Remover ponte"
    ),
    _ERROR_CANCELLED: "a autorização foi cancelada",
}
BRIDGE_BY_HAND = 7
NETWORK_LOST = 9
BUSY = 10
BRIDGE_IN_USE = 11
