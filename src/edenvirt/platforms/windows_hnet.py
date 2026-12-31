"""Cria e apaga a ponte de rede pela mesma interface que "Conexões de Rede" usa (IHNetCfgMgr).

O `netsh bridge create` só existe no Windows 11. Esta interface existe também no Windows 10,
mas não é documentada: as assinaturas foram lidas do proxy COM registrado pelo Windows. Se uma
versão futura mudar, as chamadas falham com OSError e o configurador pede a ponte à mão.

Segurança por Design
- Privilégios: criar, juntar e apagar exigem administrador; só o edenvirt-bridge.exe chama.
- Arquivos sensíveis: nenhum.
- Mitigação: recebe apenas GUIDs já conferidos pelo configurador; não passa um INetCfg
  próprio, então o Windows abre e fecha a sua sessão de configuração de rede.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Sequence
from typing import Any

CLSID_MGR = "46C166AA-3108-11D4-9348-00C04F8EEB71"
IID_MGR = "85D18B6C-3032-11D4-9348-00C04F8EEB71"
IID_SETTINGS = "85D18B6D-3032-11D4-9348-00C04F8EEB71"
ATTEMPTS = 6  # o Windows recusa um adaptador enquanto ainda aplica a mudança anterior
WAIT = 5  # segundos entre as tentativas


class HNetBridge:
    """Uma ponte por computador, como o Windows permite."""

    def __init__(self, pause: Callable[[float], None] = time.sleep) -> None:
        self.pause = pause
        self._mgr: Any = None
        self._settings: Any = None
        self._created: Any = None  # a ponte recém-criada demora a aparecer na listagem

    # -- COM --------------------------------------------------------------------
    @staticmethod
    def _guid(value: str) -> Any:
        import ctypes

        return ctypes.create_string_buffer(uuid.UUID(value).bytes_le, 16)

    @staticmethod
    def _call(obj: Any, slot: int, types: tuple[Any, ...], *args: Any) -> None:
        """Método COM pela posição na tabela; HRESULT negativo vira OSError."""
        import ctypes

        pointer = ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))
        table = ctypes.cast(obj, pointer)[0]
        prototype = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)  # type: ignore[attr-defined,unused-ignore]
        code = prototype(table[slot])(obj, *args)
        if code < 0:
            raise OSError(f"HRESULT 0x{code & 0xFFFFFFFF:08X} no método {slot}")

    def _open(self) -> None:
        if self._settings is not None:
            return
        import ctypes

        ole32 = ctypes.OleDLL("ole32")  # type: ignore[attr-defined,unused-ignore]
        ole32.CoInitialize(None)
        try:  # o WMI usado por baixo exige personificação; só pode ser definido uma vez
            ole32.CoInitializeSecurity(None, -1, None, None, 0, 3, None, 0, None)
        except OSError:
            pass
        mgr, settings = ctypes.c_void_p(), ctypes.c_void_p()
        ole32.CoCreateInstance(
            self._guid(CLSID_MGR), None, 1, self._guid(IID_MGR), ctypes.byref(mgr)
        )
        self._call(
            mgr,
            0,
            (ctypes.c_void_p, ctypes.c_void_p),
            self._guid(IID_SETTINGS),
            ctypes.byref(settings),
        )
        self._mgr, self._settings = mgr, settings

    def _listed(self) -> list[Any]:
        import ctypes

        enum, found = ctypes.c_void_p(), []
        self._call(self._settings, 3, (ctypes.c_void_p,), ctypes.byref(enum))  # EnumBridges
        while True:
            item, count = ctypes.c_void_p(), ctypes.c_ulong()
            types = (ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p)
            self._call(enum, 3, types, 1, ctypes.byref(item), ctypes.byref(count))
            if not count.value:
                return found
            found.append(item)

    def _connection(self, adapter: str) -> Any:
        import ctypes

        out = ctypes.c_void_p()
        types = (ctypes.c_void_p, ctypes.c_ubyte, ctypes.c_ubyte, ctypes.c_void_p)
        # GetIHNetConnectionForGuid(GUID, é conexão de rede local, criar o registro, saída)
        self._call(self._mgr, 4, types, self._guid(adapter.strip("{}")), 1, 1, ctypes.byref(out))
        return out

    # -- operações ----------------------------------------------------------------
    def create(self, adapters: Sequence[str]) -> None:
        """Cria a ponte e junta os adaptadores, nesta ordem (o primeiro dá o MAC da ponte)."""
        import ctypes

        self._open()
        bridge = ctypes.c_void_p()
        types = (ctypes.c_void_p, ctypes.c_size_t)
        self._call(self._settings, 4, types, ctypes.byref(bridge), 0)  # CreateBridge
        self._created = bridge
        for adapter in adapters:
            self.add(adapter)

    def add(self, adapter: str) -> None:
        import ctypes

        self._open()
        for attempt in range(1, ATTEMPTS + 1):
            try:
                listed = self._listed()
                use_listed = listed and (self._created is None or attempt % 2 == 0)
                bridge = listed[0] if use_listed else self._created
                if bridge is None:
                    raise OSError("não há ponte para receber o adaptador")
                member = ctypes.c_void_p()
                types = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t)
                connection = self._connection(adapter)
                self._call(bridge, 4, types, connection, ctypes.byref(member), 0)  # AddMember
                return
            except OSError:
                if attempt == ATTEMPTS:
                    raise
                self.pause(WAIT)

    def destroy(self) -> None:
        import ctypes

        self._open()
        for attempt in range(1, ATTEMPTS + 1):
            found = self._listed() or ([self._created] if self._created is not None else [])
            if found:
                break
            if attempt == ATTEMPTS:
                raise OSError("o Windows não listou a ponte para apagar")
            self.pause(WAIT)
        for bridge in found:
            self._call(bridge, 5, (ctypes.c_size_t,), 0)  # Destroy
        self._created = None
