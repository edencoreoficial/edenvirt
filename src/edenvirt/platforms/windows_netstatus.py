"""Endereço IPv4 das placas no Windows (GetAdaptersInfo), sem privilégio.

Segurança por Design
- Privilégios: nenhum; só consulta a API iphlpapi.
- Arquivos sensíveis: nenhum. Os endereços lidos não são gravados em log.
- Mitigação: falha na leitura vira erro, para o configurador não mexer na rede às cegas.
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass

_ERROR_BUFFER_OVERFLOW = 111
_ERROR_NO_DATA = 232


@dataclass(frozen=True, slots=True)
class NetStatus:
    guid: str
    mac: str
    dhcp: bool
    address: str  # "" quando não há IPv4 utilizável (0.0.0.0 ou 169.254.x.x)
    gateway: str  # "" quando não há gateway


class _Address(ctypes.Structure):
    pass


_Address._fields_ = [
    ("next", ctypes.POINTER(_Address)),
    ("ip", ctypes.c_char * 16),
    ("mask", ctypes.c_char * 16),
    ("context", ctypes.c_uint32),
]


class _Adapter(ctypes.Structure):
    pass


_Adapter._fields_ = [
    ("next", ctypes.POINTER(_Adapter)),
    ("combo_index", ctypes.c_uint32),
    ("name", ctypes.c_char * 260),
    ("description", ctypes.c_char * 132),
    ("address_length", ctypes.c_uint32),
    ("address", ctypes.c_ubyte * 8),
    ("index", ctypes.c_uint32),
    ("type", ctypes.c_uint32),
    ("dhcp_enabled", ctypes.c_uint32),
    ("current_address", ctypes.c_void_p),
    ("addresses", _Address),
    ("gateways", _Address),
    ("dhcp_server", _Address),
    ("have_wins", ctypes.c_int32),
    ("primary_wins", _Address),
    ("secondary_wins", _Address),
    ("lease_obtained", ctypes.c_int64),
    ("lease_expires", ctypes.c_int64),
]


def _usable(raw: bytes) -> str:
    text = raw.decode("ascii", errors="replace")
    unset = text in ("", "0.0.0.0")  # noqa: S104
    return "" if unset or text.startswith("169.254.") else text


def _first(node: _Address) -> str:
    while True:
        found = _usable(node.ip)
        if found or not node.next:
            return found
        node = node.next.contents


def net_status() -> list[NetStatus]:
    """Um item por adaptador com IPv4; membros de uma ponte não aparecem."""
    api = ctypes.WinDLL("iphlpapi")  # type: ignore[attr-defined,unused-ignore]
    query = api.GetAdaptersInfo
    query.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    query.restype = ctypes.c_uint32
    size = ctypes.c_uint32(16 * ctypes.sizeof(_Adapter))
    for _ in range(3):
        buffer = ctypes.create_string_buffer(size.value)
        code = query(buffer, ctypes.byref(size))
        if code != _ERROR_BUFFER_OVERFLOW:
            break
    if code == _ERROR_NO_DATA:
        return []
    if code != 0:
        raise OSError(f"GetAdaptersInfo falhou com o código {code}")
    found: list[NetStatus] = []
    node = ctypes.cast(buffer, ctypes.POINTER(_Adapter))
    while node:
        item = node.contents
        found.append(
            NetStatus(
                guid=item.name.decode("ascii", errors="replace"),
                mac=bytes(item.address[: min(item.address_length, 8)]).hex(),
                dhcp=bool(item.dhcp_enabled),
                address=_first(item.addresses),
                gateway=_first(item.gateways),
            )
        )
        node = item.next
    return found
