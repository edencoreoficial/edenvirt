"""Escrita mínima de TOML para o esquema da VM (a leitura usa tomllib).

Suporta escalares no topo e tabelas de um nível, o que basta para VMConfig e
evita uma dependência externa só para gravar arquivo.
"""

from __future__ import annotations

import re
from typing import Any

_KEY_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _key(key: str) -> str:
    if not _KEY_RE.fullmatch(key):
        raise ValueError(f"chave TOML inválida: {key!r}")
    return key


def _string(value: str) -> str:
    out = []
    for ch in value:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\r":
            out.append("\\r")
        elif ord(ch) < 32 or ord(ch) == 127:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def _value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return _string(value)
    raise TypeError(f"tipo não suportado em TOML: {type(value).__name__}")


def dumps(data: dict[str, Any]) -> str:
    scalars = [(k, v) for k, v in data.items() if not isinstance(v, dict)]
    tables = [(k, v) for k, v in data.items() if isinstance(v, dict)]
    lines = [f"{_key(k)} = {_value(v)}" for k, v in scalars]
    for name, table in tables:
        lines.append("")
        lines.append(f"[{_key(name)}]")
        for k, v in table.items():
            if isinstance(v, dict):
                raise TypeError("tabelas aninhadas não são suportadas")
            lines.append(f"{_key(k)} = {_value(v)}")
    return "\n".join(lines) + "\n"
