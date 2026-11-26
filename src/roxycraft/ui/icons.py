"""Icônes dessinées pour RoxyCraft (SVG 24×24, trait arrondi).

Toutes partagent le même trait (1.8) et les mêmes arrondis, pour rester cohérentes entre elles.
"""

from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_STROKE = 'fill="none" stroke="{c}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"'


def _gear_path() -> str:
    """Roue dentée générée (8 dents arrondies)."""
    pts = []
    teeth, r_out, r_in = 8, 9.2, 7.0
    for i in range(teeth * 4):
        a = (i / (teeth * 4)) * 2 * math.pi - math.pi / 2
        r = r_out if i % 4 in (1, 2) else r_in
        pts.append(f"{12 + r * math.cos(a):.2f} {12 + r * math.sin(a):.2f}")
    return "M" + " L".join(pts) + " Z"


_ICONS = {
    # Chapeau de mage : bord, cône qui retombe, bandeau et petite gemme.
    "hat": """
      <path d="M2.6 18.2c0-1.5 4.2-2.7 9.4-2.7s9.4 1.2 9.4 2.7-4.2 2.6-9.4 2.6-9.4-1.1-9.4-2.6z" fill="{c}"/>
      <path d="M6.9 17C7.6 12.6 8.6 8.6 10.6 5.9 12 4 14.4 2.9 17.4 3.5c-2.1.9-3.3 2.7-3.5 5.1L16.8 17c-3 .8-6.9.8-9.9 0z" fill="{c}"/>
      <path d="M7.3 14.9c2.9.8 6.6.8 9.2-.1l.4 1.6c-2.8 1-6.8 1-9.9.1z" fill="{a}"/>
      <path d="M12 14.1l1 1.2-1 1.2-1-1.2z" fill="{c}"/>
    """,
    "play": '<path d="M8.2 5.6c0-.9 1-1.4 1.7-.9l8.6 5.9c.7.5.7 1.4 0 1.9l-8.6 5.9c-.7.5-1.7 0-1.7-.9z" fill="{c}"/>',
    "stop": '<rect x="6.5" y="6.5" width="11" height="11" rx="2.6" fill="{c}"/>',
    "folder": f'<path d="M3.5 7.6c0-1.1.9-2 2-2h3.4c.5 0 1 .2 1.4.6l1.3 1.3h6.9c1.1 0 2 .9 2 2v7.4c0 1.1-.9 2-2 2H5.5c-1.1 0-2-.9-2-2z" {_STROKE}/>',
    "sliders": f'''<path d="M4 7.5h8.6M17.4 7.5H20M4 16.5h2.6M11.4 16.5H20" {_STROKE}/>
      <circle cx="15" cy="7.5" r="2.4" {_STROKE}/><circle cx="9" cy="16.5" r="2.4" {_STROKE}/>''',
    "refresh": f'<path d="M19.5 12a7.5 7.5 0 1 1-2.3-5.4M19.6 4.2v4.4h-4.4" {_STROKE}/>',
    # Baguette avec deux étincelles : « Réparer », c'est un petit sort.
    "wand": f'''<path d="M5 19l9.5-9.5M13 8l3 3" {_STROKE}/>
      <path d="M18 3.5v3M16.5 5h3M20 10.5v2M19 11.5h2M9.5 3.8v1.8M8.6 4.7h1.8" {_STROKE}/>''',
    "scroll": f'''<path d="M7 4.5h10a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-11a2 2 0 0 1 2-2z" {_STROKE}/>
      <path d="M8.5 9h7M8.5 12h7M8.5 15h4.5" {_STROKE}/>''',
    "trash": f'<path d="M4.5 7h15M10 7V5.2c0-.4.3-.7.7-.7h2.6c.4 0 .7.3.7.7V7M6.6 7l.9 11.2c.1 1 .9 1.8 2 1.8h5c1.1 0 1.9-.8 2-1.8L17.4 7" {_STROKE}/>',
    "plus": f'<path d="M12 5.5v13M5.5 12h13" {_STROKE}/>',
    "user": f'<circle cx="12" cy="8.3" r="3.6" {_STROKE}/><path d="M5 19.5c1.1-3.3 3.8-5 7-5s5.9 1.7 7 5" {_STROKE}/>',
    "gear": f'<path d="{_gear_path()}" {_STROKE}/><circle cx="12" cy="12" r="2.8" {_STROKE}/>',
    "drop": '<path d="M12 3.2c3.2 4 6.1 7.4 6.1 10.8a6.1 6.1 0 0 1-12.2 0c0-3.4 2.9-6.8 6.1-10.8z" fill="{c}"/>',
    "bolt": f'<path d="M13.2 3L5.8 13.1h5.5l-1 7.9 7.9-10.6h-5.6z" {_STROKE}/>',
    "close": f'<path d="M6.5 6.5l11 11M17.5 6.5l-11 11" {_STROKE}/>',
}


@lru_cache(maxsize=256)
def pixmap(name: str, size: int = 20, color: str = "#eef4ff", accent: str = "#7db8ff", ratio: float = 2.0) -> QPixmap:
    body = _ICONS[name].replace("{c}", color).replace("{a}", accent)
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{body}</svg>'
    r = QSvgRenderer(QByteArray(svg.encode()))
    px = int(size * ratio)
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p, QRectF(0, 0, px, px))
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


def icon(name: str, color: str = "#eef4ff", size: int = 20) -> QIcon:
    ic = QIcon()
    ic.addPixmap(pixmap(name, size, color), QIcon.Normal)
    ic.addPixmap(pixmap(name, size, "#5d77a6"), QIcon.Disabled)
    return ic


ICON_SIZE = QSize(20, 20)
