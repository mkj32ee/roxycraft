"""Thème Roxy : palette (reprise du rice « roxy »), police, fond illustré et verre dépoli."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFontDatabase, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
                           QRadialGradient)
from PySide6.QtWidgets import QWidget

from .. import paths, settings

# ------------------------------------------------------------------ palette (rice roxy)
NIGHT = "#0d1a36"       # fond
NIGHT_DEEP = "#0a142b"
NIGHT_DEEPER = "#070f21"
NIGHT_LIGHT = "#182a52"
SKY = "#7db8ff"         # accent : la gemme du bâton
SKY_LIGHT = "#a9cbff"
SKY_DEEP = "#3f73e6"
SELECTION = "#2a4a8a"
MUTED = "#8fa9d6"
TEXT = "#eef4ff"
TEXT_SOFT = "#c5d6f5"
RIBBON = "#f08aa0"      # rose des rubans, pour les petits signaux
RIBBON_LIGHT = "#ffb3c2"
SAND = "#e3c796"        # cape

RADIUS = 16
FONT = "Nunito"
MONO = "JetBrainsMono Nerd Font"

_UI_DIR = Path(__file__).parent
THEME_DIR = paths.DATA / "theme"


def load_fonts() -> str:
    """Nunito (licence OFL), une graisse par fichier : Qt gère mal les polices variables."""
    family = None
    for f in sorted((_UI_DIR / "fonts").glob("*.ttf")):
        fid = QFontDatabase.addApplicationFont(str(f))
        if fid >= 0 and not family:
            family = (QFontDatabase.applicationFontFamilies(fid) or [None])[0]
    return family or "Sans Serif"


def _gaussian(pm: QPixmap, radius: float) -> QPixmap:
    """Vrai flou gaussien, calculé une fois par taille de fenêtre (sur une image réduite : rapide)."""
    from PySide6.QtWidgets import QGraphicsBlurEffect, QGraphicsPixmapItem, QGraphicsScene
    from PySide6.QtGui import QImage
    scene = QGraphicsScene()
    item = QGraphicsPixmapItem(pm)
    eff = QGraphicsBlurEffect()
    eff.setBlurRadius(radius)
    eff.setBlurHints(QGraphicsBlurEffect.QualityHint)
    item.setGraphicsEffect(eff)
    scene.addItem(item)
    img = QImage(pm.size(), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    scene.render(p, QRectF(img.rect()), QRectF(0, 0, pm.width(), pm.height()))
    p.end()
    return QPixmap.fromImage(img)


# ------------------------------------------------------------------ fond


def background_path() -> Path | None:
    custom = settings.get("background") or ""
    for cand in (Path(custom).expanduser() if custom else None, THEME_DIR / "fond.jpg", THEME_DIR / "fond.png"):
        if cand and cand.exists():
            return cand
    return None


def fallback_sky(w: int = 1920, h: int = 1080) -> QPixmap:
    """Ciel d'été peint, utilisé quand aucune illustration n'est choisie."""
    pm = QPixmap(w, h)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    sky = QLinearGradient(0, 0, 0, h)
    sky.setColorAt(0.0, QColor("#5f8ff0"))
    sky.setColorAt(0.55, QColor("#a9c8ff"))
    sky.setColorAt(0.70, QColor("#d9e6ff"))
    sky.setColorAt(0.71, QColor("#4f86e8"))
    sky.setColorAt(1.0, QColor("#2a56b8"))
    p.fillRect(pm.rect(), sky)
    # nuages : quelques ellipses très douces
    for cx, cy, rx, ry, a in ((0.22, 0.42, 0.30, 0.10, 200), (0.70, 0.30, 0.26, 0.08, 170),
                              (0.48, 0.55, 0.38, 0.09, 210), (0.90, 0.50, 0.20, 0.07, 160)):
        g = QRadialGradient(QPointF(cx * w, cy * h), rx * w)
        g.setColorAt(0, QColor(255, 255, 255, a))
        g.setColorAt(1, QColor(255, 255, 255, 0))
        p.save()
        p.translate(cx * w, cy * h)
        p.scale(1, ry / rx)
        p.translate(-cx * w, -cy * h)
        p.setBrush(QBrush(g))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(cx * w, cy * h), rx * w, rx * w)
        p.restore()
    # reflets sur la mer
    p.setPen(QColor(255, 255, 255, 60))
    for i in range(40):
        y = h * (0.73 + 0.25 * ((i * 37) % 100) / 100)
        x = w * (((i * 53) % 100) / 100)
        p.drawLine(QPointF(x, y), QPointF(x + 30 + (i % 5) * 12, y))
    p.end()
    return pm


CURRENT: "Backdrop | None" = None   # fond de la fenêtre principale, réutilisé par les dialogues


class Backdrop:
    """Garde l'illustration à la taille de la fenêtre, nette et floutée (pour le verre)."""

    def __init__(self):
        self.source: QPixmap | None = None
        self.sharp = QPixmap()
        self.blur = QPixmap()
        self.focus = (0.5, 0.3)   # point à garder visible quand on recadre (le visage, en général)
        self.reload()

    def reload(self) -> None:
        path = background_path()
        pm = QPixmap(str(path)) if path else QPixmap()
        if pm.isNull():
            pm = fallback_sky()
        if pm.width() > 2560:
            pm = pm.scaledToWidth(2560, Qt.SmoothTransformation)
        self.source = pm
        self.sharp = QPixmap()
        # image claire (fond blanc…) : le verre doit être plus foncé pour garder le texte lisible
        tiny = pm.scaled(32, 20, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).toImage()
        lum = [QColor(tiny.pixel(x, y)).lightnessF() for x in range(tiny.width()) for y in range(tiny.height())]
        self.brightness = sum(lum) / len(lum)
        self.tint_boost = int(max(0.0, min(1.0, (self.brightness - 0.45) / 0.35)) * 60)

    def resize(self, w: int, h: int) -> None:
        if w <= 0 or h <= 0 or (self.sharp.width() == w and self.sharp.height() == h):
            return
        src = self.source
        scaled = src.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        fx, fy = self.focus
        x = int(max(0, min(scaled.width() - w, scaled.width() * fx - w / 2)))
        y = int(max(0, min(scaled.height() - h, scaled.height() * fy - h / 2)))
        self.sharp = scaled.copy(x, y, w, h)
        # flou sur une version 4× plus petite (même rendu, 16× moins de calcul), puis remise à l'échelle.
        # On agrandit un peu l'image avant de flouter pour que les bords ne s'assombrissent pas.
        small = self.sharp.scaled(max(1, w // 4), max(1, h // 4), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        pad = 12
        padded = QPixmap(small.width() + 2 * pad, small.height() + 2 * pad)
        pp = QPainter(padded)
        pp.drawPixmap(QRectF(0, 0, padded.width(), padded.height()), small, QRectF(small.rect()))
        pp.drawPixmap(pad, pad, small)
        pp.end()
        blurred = _gaussian(padded, 14).copy(pad, pad, small.width(), small.height())
        self.blur = blurred.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


def paint_backdrop(p: QPainter, rect, backdrop: Backdrop) -> None:
    p.drawPixmap(0, 0, backdrop.sharp)
    # voile bleu nuit en bas, pour que le texte reste lisible sur l'illustration
    g = QLinearGradient(0, 0, 0, rect.height())
    g.setColorAt(0.0, QColor(7, 15, 33, 40))
    g.setColorAt(0.45, QColor(7, 15, 33, 0))
    g.setColorAt(1.0, QColor(7, 15, 33, 150))
    p.fillRect(rect, g)


def paint_glass(widget: QWidget, p: QPainter, backdrop: Backdrop, radius: float = RADIUS,
                tint_alpha: int = 150, top: QWidget | None = None) -> None:
    """Verre dépoli : la portion floutée du fond, teintée bleu nuit, liseré clair."""
    top = top or widget.window()
    off = widget.mapTo(top, widget.rect().topLeft())
    r = QRectF(widget.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    p.setRenderHint(QPainter.Antialiasing)
    p.save()
    p.setClipPath(path)
    if not backdrop.blur.isNull():
        p.drawPixmap(0, 0, backdrop.blur, off.x(), off.y(), widget.width(), widget.height())
    p.fillRect(widget.rect(), QColor(13, 26, 54, min(235, tint_alpha + getattr(backdrop, "tint_boost", 0))))
    sheen = QLinearGradient(0, 0, 0, min(120, widget.height()))
    sheen.setColorAt(0, QColor(255, 255, 255, 22))
    sheen.setColorAt(1, QColor(255, 255, 255, 0))
    p.fillRect(widget.rect(), sheen)
    p.restore()
    edge = QLinearGradient(0, 0, 0, widget.height())
    edge.setColorAt(0, QColor(255, 255, 255, 70))
    edge.setColorAt(1, QColor(143, 196, 255, 25))
    p.setPen(QPen(QBrush(edge), 1))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)


def rounded(pm: QPixmap, size: int, radius: float) -> QPixmap:
    """Image recadrée en carré aux coins arrondis."""
    ratio = 2.0
    px = int(size * ratio)
    src = pm.scaled(px, px, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    out = QPixmap(px, px)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, px, px), radius * ratio, radius * ratio)
    p.setClipPath(path)
    p.drawPixmap((px - src.width()) // 2, (px - src.height()) // 2, src)
    p.end()
    out.setDevicePixelRatio(ratio)
    return out
