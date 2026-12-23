#!/usr/bin/env python3
"""Gera os logos e ícones do EdenVirt a partir das artes em SVG da marca.

Uso (na raiz do repositório):
    pip install cairosvg pillow
    python3 scripts/gerar-icones.py

Entradas (versionadas):
    packaging/icons/edenvirt-logo.svg    símbolo do EdenVirt (hexágono com EV)
    packaging/icons/edencore-logo.svg    logo da EdenCore (hexágono EC e nome)

Saídas (versionadas, para quem só quer compilar não precisar rodar este script):
    src/edenvirt/gui/resources/edenvirt-marca.png        símbolo verde, para o topo da janela
    src/edenvirt/gui/resources/edencore-logo-claro.png   arte clara, para tema escuro
    src/edenvirt/gui/resources/edencore-logo-escuro.png  arte escura, para tema claro
    src/edenvirt/gui/resources/icone-N.png               ícone da janela e do menu (N = 16..256)
    packaging/icons/edenvirt.ico                         ícone dos .exe e do instalador (Windows)

Segurança por Design
- Privilégios: nenhum. Só lê os SVG de packaging/icons e grava os arquivos acima.
- Arquivos sensíveis: nenhum.
- Mitigação: os SVG são da própria marca, dentro do repositório; os caminhos de saída são
  fixos (não vêm de argumento) e a saída é determinística, então rodar duas vezes dá os
  mesmos bytes.
- O nome e a logo da EdenCore e do EdenVirt são marca da EdenCore e não estão cobertos pela
  licença MIT do código.
"""

from __future__ import annotations

import io
import re
from pathlib import Path

import cairosvg
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
EDENVIRT_SVG = ROOT / "packaging" / "icons" / "edenvirt-logo.svg"
EDENCORE_SVG = ROOT / "packaging" / "icons" / "edencore-logo.svg"
RES = ROOT / "src" / "edenvirt" / "gui" / "resources"
ICO = ROOT / "packaging" / "icons" / "edenvirt.ico"

GREEN = "#039869"  # cor da marca EdenVirt
WHITE = "#F0EFED"
EDENCORE_DARK = "#141414"  # preto da logo da EdenCore
EDENCORE_LIGHT = "#F2F2F2"
TILE_EDGE = (255, 255, 255, 46)

# Recortes (viewBox) que pegam só a arte, sem a margem do arquivo original.
EDENVIRT_BOX = "352 352 320 320"  # símbolo, quadrado e centrado
EDENCORE_BOX = "30 138 322 108"  # hexágono e nome "EdenCore"

LOGO_HEIGHT = 96
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)
PNG_SIZES = (16, 32, 48, 64, 128, 256)


def _recolor(src: str, color: str, stroke: float = 0.0) -> str:
    """Troca a cor de todos os preenchimentos; `stroke` engrossa o traço (ícones pequenos)."""
    src = re.sub(r'fill="#[0-9A-Fa-f]{6}"', f'fill="{color}"', src)
    if stroke:
        src = src.replace(
            f'<path fill="{color}"',
            f'<path fill="{color}" stroke="{color}" stroke-width="{stroke}"'
            ' stroke-linejoin="round"',
        )
    return src


def _render(svg: Path, box: str, color: str, width: int, height: int, stroke: float = 0.0):
    src = svg.read_text(encoding="utf-8")
    src = re.sub(r'viewBox="[^"]*"', f'viewBox="{box}"', src, count=1)
    data = _recolor(src, color, stroke).encode("utf-8")
    png = cairosvg.svg2png(bytestring=data, output_width=width, output_height=height)
    return Image.open(io.BytesIO(png)).convert("RGBA")


def edencore_logo(color: str) -> Image.Image:
    width = round(LOGO_HEIGHT * 322 / 108)
    return _render(EDENCORE_SVG, EDENCORE_BOX, color, width, LOGO_HEIGHT)


def edenvirt_mark() -> Image.Image:
    return _render(EDENVIRT_SVG, EDENVIRT_BOX, GREEN, LOGO_HEIGHT, LOGO_HEIGHT)


def icon(size: int) -> Image.Image:
    """Símbolo branco sobre quadrado arredondado verde: legível em tema claro e escuro."""
    scale = 4  # desenha o fundo em 4x e reduz, para o canto sair suave
    big = size * scale
    tile = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(tile)
    radius = round(big * 0.22)
    draw.rounded_rectangle((0, 0, big - 1, big - 1), radius=radius, fill=GREEN)
    if size >= 48:
        inner = scale
        draw.rounded_rectangle(
            (inner // 2, inner // 2, big - 1 - inner // 2, big - 1 - inner // 2),
            radius=radius,
            outline=TILE_EDGE,
            width=inner,
        )
    tile = tile.resize((size, size), Image.Resampling.LANCZOS)
    mark_size = round(size * (0.86 if size < 64 else 0.8))
    stroke = 10.0 if size <= 24 else 4.0 if size <= 32 else 0.0
    mark = _render(EDENVIRT_SVG, EDENVIRT_BOX, WHITE, mark_size, mark_size, stroke)
    offset = (size - mark_size) // 2
    tile.alpha_composite(mark, (offset, offset))
    return tile


def main() -> None:
    RES.mkdir(parents=True, exist_ok=True)
    edenvirt_mark().save(RES / "edenvirt-marca.png")
    edencore_logo(EDENCORE_LIGHT).save(RES / "edencore-logo-claro.png")
    edencore_logo(EDENCORE_DARK).save(RES / "edencore-logo-escuro.png")
    for size in PNG_SIZES:
        icon(size).save(RES / f"icone-{size}.png")
    frames = [icon(size) for size in ICON_SIZES]
    frames[-1].save(
        ICO,
        format="ICO",
        sizes=[(size, size) for size in ICON_SIZES],
        append_images=frames[:-1],
    )
    print(f"{len(PNG_SIZES) + 3} PNG e 1 ICO gravados")


if __name__ == "__main__":
    main()
