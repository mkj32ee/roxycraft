"""Fenêtre principale : l'illustration en plein fond, l'interface posée dessus en verre dépoli."""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

from PySide6.QtCore import QProcess, QProcessEnvironment, QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontMetrics, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QGraphicsDropShadowEffect, QHBoxLayout, QInputDialog, QLabel,
                               QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPlainTextEdit,
                               QProgressBar, QPushButton, QStackedWidget, QStyle, QStyledItemDelegate, QToolButton,
                               QVBoxLayout, QWidget)

from .. import auth, instances, launch, modpacks
from ..instances import Instance
from . import dialogs, icons, theme, worker
from .style import qss

_EVENT = re.compile(r'<log4j:Event[^>]*?timestamp="(\d+)"[^>]*?level="(\w+)"[^>]*?thread="([^"]*)"[^>]*>(.*?)</log4j:Event>', re.S)
_CDATA = re.compile(r"<!\[CDATA\[(.*?)\]\]>", re.S)

ROLE_ID = Qt.UserRole
ROLE_ICON = Qt.UserRole + 1
ROLE_SUB = Qt.UserRole + 2
ROLE_RUNNING = Qt.UserRole + 3


class LogDecoder:
    """Le jeu écrit son journal en XML (format destiné aux launchers) : on le remet en lignes lisibles."""

    def __init__(self):
        self.buf = ""

    def feed(self, text: str) -> str:
        self.buf += text
        out: list[str] = []
        while True:
            start = self.buf.find("<log4j:Event")
            if start == -1:
                cut = self.buf.rfind("\n")
                if cut == -1:
                    break
                out.append(self.buf[:cut])
                self.buf = self.buf[cut + 1:]
                break
            if start > 0:
                out.append(self.buf[:start].rstrip("\n"))
                self.buf = self.buf[start:]
                continue
            m = _EVENT.match(self.buf)
            if not m:
                break   # évènement incomplet : on attend la suite
            ts, level, thread, inner = m.groups()
            parts = _CDATA.findall(inner)
            hms = time.strftime("%H:%M:%S", time.localtime(int(ts) / 1000))
            out.append(f"[{hms}] [{thread}/{level}] " + "\n".join(p.rstrip() for p in parts))
            self.buf = self.buf[m.end():].lstrip("\n")
        return "\n".join(x for x in out if x.strip())


# ====================================================================== images


def letter_icon(name: str, size: int = 128) -> QPixmap:
    """Icône par défaut : initiale sur un dégradé tiré de la palette."""
    from PySide6.QtGui import QLinearGradient
    pairs = [("#a9cbff", "#3f73e6"), ("#ffb3c2", "#d9607a"), ("#bdf0e0", "#3fa58c"),
             ("#cfcdff", "#6d6ae0"), ("#f4e2bd", "#c08a4e"), ("#b3e9fb", "#2a8fc2")]
    a, b = pairs[sum(map(ord, name)) % len(pairs)]
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, QColor(a))
    g.setColorAt(1, QColor(b))
    p.setBrush(g)
    p.setPen(Qt.NoPen)
    p.drawRect(0, 0, size, size)
    f = QFont(theme.FONT)
    f.setPixelSize(int(size * 0.5))
    f.setWeight(QFont.Black)
    p.setFont(f)
    p.setPen(QColor(255, 255, 255, 235))
    p.drawText(pm.rect(), Qt.AlignCenter, (name[:1] or "?").upper())
    p.end()
    return pm


def instance_pixmap(inst: Instance, size: int, radius: float) -> QPixmap:
    pm = QPixmap(str(inst.icon_path)) if inst.icon_path.exists() else QPixmap()
    if pm.isNull():
        pm = letter_icon(inst.name, 256)
    return theme.rounded(pm, size, radius)


# ====================================================================== widgets de verre


class Stage(QWidget):
    """Fond de la fenêtre : l'illustration plein cadre."""

    def __init__(self, backdrop: theme.Backdrop):
        super().__init__()
        self.backdrop = backdrop

    def resizeEvent(self, e) -> None:
        self.backdrop.resize(self.width(), self.height())
        super().resizeEvent(e)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        theme.paint_backdrop(p, self.rect(), self.backdrop)


class Glass(QWidget):
    def __init__(self, stage: Stage, radius: float = theme.RADIUS, tint: int = 150):
        super().__init__()
        self.stage, self.radius, self.tint = stage, radius, tint

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        theme.paint_glass(self, p, self.stage.backdrop, self.radius, self.tint, top=self.stage)


class ElidedLabel(QLabel):
    """Label sur une ligne qui se termine par « … » quand la place manque (texte complet en infobulle)."""

    def __init__(self, text: str = "", **kw):
        super().__init__(**kw)
        self._full = text
        self.setMinimumWidth(40)
        from PySide6.QtWidgets import QSizePolicy
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802
        self._full = text
        self.setToolTip(text)
        self._elide()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._elide()

    def _elide(self) -> None:
        QLabel.setText(self, self.fontMetrics().elidedText(self._full, Qt.ElideRight, max(10, self.width())))


def split_title(name: str) -> tuple[str, str]:
    """« DeceasedCraft - Urban Zombie Apocalypse » → (« DeceasedCraft », « Urban Zombie Apocalypse »)."""
    for sep in (" - ", " – ", " — ", ": ", " | "):
        if sep in name:
            a, b = name.split(sep, 1)
            if len(a) >= 3:
                return a.strip(), b.strip()
    return name, ""


class CardDelegate(QStyledItemDelegate):
    """Une carte par jeu dans la colonne de gauche."""

    def sizeHint(self, opt, idx) -> QSize:
        return QSize(0, 66)

    def paint(self, p: QPainter, opt, idx) -> None:
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(opt.rect).adjusted(2, 3, -2, -3)
        selected = bool(opt.state & QStyle.State_Selected)
        hover = bool(opt.state & QStyle.State_MouseOver)
        if selected:
            p.setBrush(QColor(125, 184, 255, 52))
            p.setPen(QColor(169, 203, 255, 150))
            p.drawRoundedRect(r, 13, 13)
        elif hover:
            p.setBrush(QColor(238, 244, 255, 20))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(r, 13, 13)

        pm: QPixmap = idx.data(ROLE_ICON)
        if pm:
            p.drawPixmap(int(r.left() + 9), int(r.center().y() - 22), pm)
        x = r.left() + 9 + 44 + 12
        w = r.right() - x - 8
        name_f = QFont(theme.FONT)
        name_f.setPixelSize(14)
        name_f.setWeight(QFont.Bold)
        p.setFont(name_f)
        p.setPen(QColor(theme.TEXT))
        name = QFontMetrics(name_f).elidedText(idx.data(Qt.DisplayRole), Qt.ElideRight, int(w))
        p.drawText(QRectF(x, r.top() + 12, w, 20), Qt.AlignLeft | Qt.AlignVCenter, name)

        sub_f = QFont(theme.FONT)
        sub_f.setPixelSize(12)
        sub_f.setWeight(QFont.DemiBold)
        p.setFont(sub_f)
        sub_rect = QRectF(x, r.top() + 33, w, 18)
        if idx.data(ROLE_RUNNING):
            p.setBrush(QColor(theme.RIBBON))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QRectF(x, sub_rect.center().y() - 3.5, 7, 7))
            p.setPen(QColor(theme.RIBBON_LIGHT))
            p.drawText(sub_rect.adjusted(12, 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, "En jeu")
        else:
            p.setPen(QColor(theme.MUTED))
            sub = QFontMetrics(sub_f).elidedText(idx.data(ROLE_SUB) or "", Qt.ElideRight, int(w))
            p.drawText(sub_rect, Qt.AlignLeft | Qt.AlignVCenter, sub)
        p.restore()


def round_button(icon_name: str, tip: str, slot, danger: bool = False) -> QPushButton:
    b = QPushButton()
    b.setObjectName("roundDanger" if danger else "round")
    b.setIcon(icons.icon(icon_name))
    b.setIconSize(icons.ICON_SIZE)
    b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(slot)
    return b


def glow(widget: QWidget, color: str = theme.SKY, blur: int = 34, alpha: int = 150) -> None:
    eff = QGraphicsDropShadowEffect(widget)
    c = QColor(color)
    c.setAlpha(alpha)
    eff.setColor(c)
    eff.setBlurRadius(blur)
    eff.setOffset(0, 6)
    widget.setGraphicsEffect(eff)


# ====================================================================== fenêtre


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("RoxyCraft")
        self.resize(1180, 740)
        self.setMinimumSize(940, 600)
        self.setAcceptDrops(True)
        self.job: worker.Job | None = None
        self.games: dict[str, tuple[QProcess, float]] = {}   # id d'instance → (processus, début)
        self.current: Instance | None = None
        self._status_timer = QTimer(self, singleShot=True, interval=7000)
        self._status_timer.timeout.connect(lambda: self.job is None and self.status_row.hide())

        self.backdrop = theme.Backdrop()
        theme.CURRENT = self.backdrop
        self.stage = Stage(self.backdrop)
        self.setCentralWidget(self.stage)
        outer = QVBoxLayout(self.stage)
        outer.setContentsMargins(22, 16, 22, 22)
        outer.setSpacing(14)
        outer.addLayout(self._topbar())
        body = QHBoxLayout()
        body.setSpacing(18)
        body.addWidget(self._sidebar())
        body.addLayout(self._main_column(), 1)
        outer.addLayout(body, 1)

        self.refresh_accounts()
        self.refresh_instances()
        self._fit_page(self.pages.currentIndex())

    # ------------------------------------------------------------ construction
    def _topbar(self) -> QHBoxLayout:
        h = QHBoxLayout()
        h.setSpacing(10)
        # logo sur une capsule de verre, comme les boutons de droite : lisible sur une image claire
        logo = Glass(self.stage, radius=25, tint=165)
        lh = QHBoxLayout(logo)
        lh.setContentsMargins(12, 5, 18, 5)
        lh.setSpacing(8)
        hat = QLabel()
        hat.setPixmap(icons.pixmap("hat", 30, color=theme.TEXT, accent=theme.RIBBON))
        lh.addWidget(hat)
        lh.addWidget(QLabel(f'Roxy<span style="color:{theme.SKY_LIGHT}">Craft</span>', objectName="wordmark"))
        h.addWidget(logo)
        h.addStretch()
        # boutons du haut posés sur une capsule de verre : lisibles quel que soit le fond
        capsule = Glass(self.stage, radius=25, tint=165)
        ch = QHBoxLayout(capsule)
        ch.setContentsMargins(4, 4, 4, 4)
        ch.setSpacing(4)
        self.account_btn = QToolButton()
        self.account_btn.setObjectName("pill")
        self.account_btn.setPopupMode(QToolButton.InstantPopup)
        self.account_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.account_btn.setIcon(icons.icon("user"))
        self.account_btn.setIconSize(icons.ICON_SIZE)
        self.account_btn.setCursor(Qt.PointingHandCursor)
        ch.addWidget(self.account_btn)
        ch.addWidget(round_button("gear", "Paramètres", self.open_settings))
        h.addWidget(capsule)
        return h

    def _sidebar(self) -> QWidget:
        g = Glass(self.stage)
        g.setFixedWidth(300)
        v = QVBoxLayout(g)
        v.setContentsMargins(12, 16, 12, 12)
        v.setSpacing(8)
        head = QHBoxLayout()
        head.setContentsMargins(8, 0, 0, 0)
        drop = QLabel()
        drop.setPixmap(icons.pixmap("drop", 14, color=theme.SKY))
        head.addWidget(drop)
        head.addWidget(QLabel("MES JEUX", objectName="section"))
        head.addStretch()
        self.count_lbl = QLabel(objectName="small")
        head.addWidget(self.count_lbl)
        head.addSpacing(6)
        v.addLayout(head)
        self.list = QListWidget()
        self.list.setItemDelegate(CardDelegate(self.list))
        self.list.setMouseTracking(True)
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.currentItemChanged.connect(self._on_select)
        self.list.itemDoubleClicked.connect(lambda _i: self.play())
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._context_menu)
        v.addWidget(self.list, 1)
        add = QPushButton("  Ajouter un modpack", objectName="add")
        add.setIcon(icons.icon("plus", theme.TEXT_SOFT))
        add.setIconSize(QSize(18, 18))
        add.setCursor(Qt.PointingHandCursor)
        add.clicked.connect(self.add_game)
        v.addWidget(add)
        return g

    def _main_column(self) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(14)
        col.addStretch(1)

        # journal (replié par défaut)
        self.journal = Glass(self.stage, tint=185)
        self.journal.setMinimumHeight(150)
        self.journal.setMaximumHeight(260)
        jv = QVBoxLayout(self.journal)
        jv.setContentsMargins(16, 12, 10, 10)
        jh = QHBoxLayout()
        jh.addWidget(QLabel("JOURNAL", objectName="section"))
        jh.addStretch()
        clear = QPushButton("Effacer", objectName="link")
        clear.clicked.connect(lambda: self.console.clear())
        jh.addWidget(clear)
        jv.addLayout(jh)
        self.console = QPlainTextEdit(objectName="console")
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(4000)
        self.console.viewport().setAutoFillBackground(False)
        jv.addWidget(self.console, 1)
        self.journal.hide()
        col.addWidget(self.journal)

        # carte principale
        self.hero = Glass(self.stage)
        self.hero.setMaximumWidth(760)
        hv = QVBoxLayout(self.hero)
        hv.setContentsMargins(24, 22, 24, 18)
        hv.setSpacing(0)
        self.pages = QStackedWidget()
        self.pages.addWidget(self._empty_page())
        self.pages.addWidget(self._detail_page())
        # la carte prend la hauteur de la page affichée, pas celle de la plus grande
        self.pages.currentChanged.connect(self._fit_page)
        hv.addWidget(self.pages)

        self.status_row = QWidget()
        sr = QHBoxLayout(self.status_row)
        sr.setContentsMargins(0, 14, 0, 0)
        sr.setSpacing(12)
        self.status = QLabel(objectName="small")
        self.status.setMinimumWidth(120)
        sr.addWidget(self.status, 1)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedWidth(240)
        self.bar.hide()
        sr.addWidget(self.bar)
        self.cancel_btn = QPushButton("Annuler", objectName="link")
        self.cancel_btn.hide()
        self.cancel_btn.clicked.connect(lambda: self.job and self.job.cancel())
        sr.addWidget(self.cancel_btn)
        self.status_row.hide()
        hv.addWidget(self.status_row)

        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(self.hero, 3)
        col.addLayout(row)
        return col

    def _empty_page(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 6, 0, 6)
        v.setSpacing(6)
        hat = QLabel()
        hat.setPixmap(icons.pixmap("hat", 48, color=theme.TEXT, accent=theme.RIBBON))
        v.addWidget(hat)
        v.addSpacing(6)
        v.addWidget(QLabel("Rien à explorer pour l'instant", objectName="title"))
        s = QLabel("Ajoute un modpack depuis CurseForge ou Modrinth,\nou glisse un fichier .zip ou .mrpack sur la fenêtre.",
                   objectName="subtitle")
        v.addWidget(s)
        v.addSpacing(14)
        b = QPushButton("  Ajouter un modpack", objectName="primary")
        b.setIcon(icons.icon("plus", "#ffffff"))
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(self.add_game)
        b.setMinimumHeight(44)
        h = QHBoxLayout()
        h.addWidget(b)
        h.addStretch()
        v.addLayout(h)
        return w

    def _detail_page(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        head = QHBoxLayout()
        head.setSpacing(18)
        self.icon = QLabel()
        self.icon.setFixedSize(92, 92)
        glow(self.icon, "#000000", 24, 110)
        head.addWidget(self.icon, 0, Qt.AlignTop)
        info = QVBoxLayout()
        info.setSpacing(3)
        self.title = ElidedLabel(objectName="title")
        self.tagline = ElidedLabel(objectName="tagline")
        self.subtitle = ElidedLabel(objectName="subtitle")
        self.stats = ElidedLabel(objectName="muted")
        info.addWidget(self.title)
        info.addWidget(self.tagline)
        info.addSpacing(4)
        info.addWidget(self.subtitle)
        info.addWidget(self.stats)
        info.addStretch()
        head.addLayout(info, 1)
        v.addLayout(head)

        self.warning = QLabel(objectName="warning")
        self.warning.setWordWrap(True)
        self.warning.hide()
        v.addSpacing(12)
        v.addWidget(self.warning)
        v.addSpacing(18)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.play_btn = QPushButton(objectName="play")
        self.play_btn.setIconSize(QSize(22, 22))
        self.play_btn.setCursor(Qt.PointingHandCursor)
        self.play_btn.clicked.connect(self.play)
        glow(self.play_btn)
        row.addWidget(self.play_btn)
        row.addSpacing(8)
        row.addWidget(round_button("bolt", "Optimiser : plus de FPS, même avec des shaders", self.optimize))
        row.addWidget(round_button("folder", "Ouvrir le dossier du jeu", self.open_folder))
        row.addWidget(round_button("sliders", "Réglages du jeu (RAM, serveur…)", self.edit_instance))
        self.update_btn = round_button("refresh", "Chercher une mise à jour du modpack", self.check_update)
        row.addWidget(self.update_btn)
        row.addWidget(round_button("wand", "Réparer : revérifie et retélécharge ce qui manque", self.repair))
        self.journal_btn = round_button("scroll", "Afficher le journal", self.toggle_journal)
        self.journal_btn.setCheckable(True)
        row.addWidget(self.journal_btn)
        row.addStretch()
        row.addWidget(round_button("trash", "Supprimer ce jeu", self.delete_instance, danger=True))
        v.addLayout(row)
        return w

    def _fit_page(self, index: int) -> None:
        from PySide6.QtWidgets import QSizePolicy
        for i in range(self.pages.count()):
            pol = QSizePolicy.Preferred if i == index else QSizePolicy.Ignored
            self.pages.widget(i).setSizePolicy(QSizePolicy.Preferred, pol)
        self.pages.adjustSize()

    # ------------------------------------------------------------ statut
    def set_status(self, text: str, sticky: bool = False) -> None:
        self.status.setText(text)
        self.status_row.show()
        if sticky or self.job is not None:
            self._status_timer.stop()
        else:
            self._status_timer.start()

    def toggle_journal(self) -> None:
        self.journal.setVisible(not self.journal.isVisible())
        self.journal_btn.setChecked(self.journal.isVisible())

    # ------------------------------------------------------------ comptes
    def refresh_accounts(self) -> None:
        accs, _ = auth.load_accounts()
        sel = auth.selected_account()
        menu = QMenu(self)
        for a in accs:
            kind = {"msa": "Microsoft", "official": "connexion Microsoft"}.get(a.kind, "hors-ligne")
            act = menu.addAction(f"{a.name}   ·   {kind}")
            act.setCheckable(True)
            act.setChecked(sel is not None and a.key == sel.key)
            act.triggered.connect(lambda _c=False, k=a.key: self._select_account(k))
        if accs:
            menu.addSeparator()
        if not any(a.kind == "official" for a in accs):
            menu.addAction(icons.icon("play"), "Jouer via le launcher officiel (compte Microsoft)", self.add_official)
        menu.addAction(icons.icon("user"), "Ajouter un compte Microsoft…", self.add_microsoft)
        menu.addAction(icons.icon("plus"), "Ajouter un compte hors-ligne…", self.add_offline)
        if sel:
            menu.addSeparator()
            menu.addAction(icons.icon("close", theme.RIBBON_LIGHT), f"Retirer {sel.name}",
                           lambda: (auth.remove(sel.key), self.refresh_accounts()))
        self.account_btn.setMenu(menu)
        self.account_btn.setText(f" {sel.name}" if sel else " Se connecter")
        self._accounts_menu = menu

    def add_official(self) -> None:
        from .. import official
        if not official.find_launcher():
            dialogs.error_box(self, "Le launcher officiel de Minecraft n'est pas installé.\nSur Arch : yay -S minecraft-launcher")
            return
        auth.upsert(auth.official_account())
        self.refresh_accounts()
        QMessageBox.information(
            self, "Launcher officiel",
            "Quand tu cliqueras sur JOUER, RoxyCraft préparera le jeu puis ouvrira le launcher officiel "
            "de Minecraft avec ce jeu déjà sélectionné.\n\nLa première fois, connecte-toi avec ton compte "
            "Microsoft dans ce launcher, puis clique sur « Jouer ». Les fois suivantes, il s'en souvient.")

    def _select_account(self, key: str) -> None:
        accs, _ = auth.load_accounts()
        auth.save_accounts(accs, key)
        self.refresh_accounts()

    def add_microsoft(self) -> None:
        dialogs.MicrosoftLogin(self).exec()
        self.refresh_accounts()

    def add_offline(self) -> None:
        name, ok = QInputDialog.getText(self, "Compte hors-ligne",
                                        "Pseudo (solo et serveurs en mode hors-ligne uniquement) :")
        if ok and name:
            try:
                auth.upsert(auth.offline_account(name))
            except auth.AuthError as e:
                dialogs.error_box(self, str(e))
            self.refresh_accounts()

    # ------------------------------------------------------------ instances
    def refresh_instances(self, select: str | None = None) -> None:
        keep = select or (self.current.id if self.current else None)
        self.list.blockSignals(True)
        self.list.clear()
        target = None
        all_ = instances.all_instances()
        for inst in all_:
            item = QListWidgetItem(inst.name)
            item.setData(ROLE_ID, inst.id)
            item.setData(ROLE_ICON, instance_pixmap(inst, 44, 11))
            sub = inst.describe().replace("Minecraft ", "MC ") if inst.ready else "Installation incomplète"
            item.setData(ROLE_SUB, sub)
            item.setData(ROLE_RUNNING, inst.id in self.games)
            self.list.addItem(item)
            if target is None or inst.id == keep:
                target = item
        self.list.blockSignals(False)
        self.count_lbl.setText(str(len(all_)) if all_ else "")
        if target:
            self.list.setCurrentItem(target)
            self._on_select(target)
        else:
            self.current = None
            self.pages.setCurrentIndex(0)

    def _on_select(self, item, _prev=None) -> None:
        if not item:
            return
        inst = Instance.load(instances.paths.INSTANCES / item.data(ROLE_ID))
        if not inst:
            return
        self.current = inst
        self.pages.setCurrentIndex(1)
        self.icon.setPixmap(instance_pixmap(inst, 92, 20))
        main, tag = split_title(inst.name)
        self.title.setText(main)
        self.tagline.setText(tag)
        self.tagline.setVisible(bool(tag))
        ver = inst.source.get("version_name")
        self.subtitle.setText(inst.describe() + (f"   ·   v{ver.lstrip('v')}" if ver else ""))
        bits = [f"{inst.mod_count()} mods", dialogs.relative_time(inst.last_played)]
        if inst.playtime > 60:
            bits.append(dialogs.fmt_playtime(inst.playtime))
        self.stats.setText("   ·   ".join(bits))
        missing = inst.source.get("missing")
        if missing:
            self.warning.setText(f"{len(missing)} fichier(s) n'ont pas pu être téléchargés automatiquement. "
                                 "Ouvre le journal pour la liste ; tu peux les ajouter à la main dans le dossier mods.")
            self.warning.show()
        elif not inst.ready:
            self.warning.setText("Installation incomplète : clique sur la baguette (Réparer) pour la terminer.")
            self.warning.show()
        else:
            self.warning.hide()
        self.update_btn.setEnabled(inst.source.get("type") in ("curseforge", "modrinth"))
        self._update_play_button()

    def _update_play_button(self) -> None:
        running = self.current is not None and self.current.id in self.games
        self.play_btn.setText("  ARRÊTER" if running else "  JOUER")
        self.play_btn.setIcon(icons.icon("stop" if running else "play", "#ffffff", 22))
        self.play_btn.setObjectName("stop" if running else "play")
        self.play_btn.style().unpolish(self.play_btn)
        self.play_btn.style().polish(self.play_btn)
        self.play_btn.setEnabled(running or self.job is None)
        eff = self.play_btn.graphicsEffect()
        if eff:
            c = QColor(theme.RIBBON if running else theme.SKY)
            c.setAlpha(150 if self.play_btn.isEnabled() else 0)
            eff.setColor(c)

    def _context_menu(self, pos) -> None:
        if not self.list.itemAt(pos):
            return
        m = QMenu(self)
        m.addAction(icons.icon("play"), "Jouer", self.play)
        m.addAction(icons.icon("folder"), "Ouvrir le dossier", self.open_folder)
        m.addAction(icons.icon("sliders"), "Réglages", self.edit_instance)
        m.addSeparator()
        m.addAction(icons.icon("trash", theme.RIBBON_LIGHT), "Supprimer", self.delete_instance)
        m.exec(self.list.mapToGlobal(pos))

    # ------------------------------------------------------------ tâches longues
    def start_job(self, label: str, fn, on_done=None) -> None:
        if self.job is not None:
            QMessageBox.information(self, "RoxyCraft", "Une installation est déjà en cours, patiente un peu.")
            return
        self.job = worker.Job(fn)
        self.set_status(label, sticky=True)
        self.bar.setRange(0, 0)
        self.bar.show()
        self.cancel_btn.show()
        self.job.status.connect(lambda t: self.set_status(t, sticky=True))
        self.job.progress.connect(self._on_progress)
        self.job.log.connect(self.log)
        self.job.done.connect(lambda r: self._job_end(None, on_done, r))
        self.job.failed.connect(lambda e: self._job_end(e, None, None))
        self.log(f"— {label}")
        self.job.start()
        self._update_play_button()

    def _on_progress(self, done: int, total: int) -> None:
        if total <= 0:
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, total)
            self.bar.setValue(done)

    def _job_end(self, error, on_done, result) -> None:
        self.job = None
        self.bar.hide()
        self.cancel_btn.hide()
        if error:
            self.set_status(f"Erreur : {error.splitlines()[0][:140]}")
            self.log(f"ERREUR : {error}")
            if error != "Annulé.":
                dialogs.error_box(self, error)
        else:
            self.set_status("Terminé.")
            if on_done:
                on_done(result)
        self.refresh_instances()
        self._update_play_button()

    def log(self, text: str) -> None:
        self.console.appendPlainText(text)

    # ------------------------------------------------------------ actions
    def add_game(self) -> None:
        dlg = dialogs.AddDialog(self)
        if dlg.exec() and dlg.task:
            label, fn = dlg.task
            self.start_job(label, fn, self._installed)

    def _installed(self, inst: Instance) -> None:
        self.refresh_instances(select=inst.id)
        self.set_status(f"« {inst.name} » est prêt. Bonne aventure !")
        missing = inst.source.get("missing")
        if missing:
            self.log("Fichiers manquants :\n" + "\n".join(missing))

    def import_file(self, path: Path) -> None:
        self.start_job(f"Installation de {path.name}", lambda p: modpacks.install_pack(path, p), self._installed)

    def play(self) -> None:
        inst = self.current
        if not inst:
            return
        if inst.id in self.games:
            proc, _ = self.games[inst.id]
            proc.terminate()
            if not proc.waitForFinished(5000):
                proc.kill()
            return
        acc = auth.selected_account()
        if not acc:
            QMessageBox.information(self, "RoxyCraft", "Ajoute d'abord un compte (en haut à droite).")
            self.account_btn.showMenu()
            return
        if not inst.ready:
            self.repair()
            return
        if acc.kind == "official":
            from .. import official

            def via_official(p):
                official.start(inst, p)
                inst.last_played = time.time()
                inst.save()
                return inst

            self.start_job(f"Préparation de {inst.name}…", via_official,
                           lambda _i: self.set_status("Le launcher officiel s'ouvre : clique sur « Jouer » dedans. "
                                                      "Bonne aventure !", sticky=True))
            return

        def prepare(p):
            a = auth.ensure_fresh(acc)
            return launch.build(inst, a, p), a

        self.start_job(f"Préparation de {inst.name}…", prepare, lambda r: self._start_game(inst, *r))

    def _start_game(self, inst: Instance, built, acc) -> None:
        cmd, env, cwd = built
        proc = QProcess(self)
        penv = QProcessEnvironment()
        for k, v in env.items():
            penv.insert(k, v)
        proc.setProcessEnvironment(penv)
        proc.setWorkingDirectory(str(cwd))
        proc.setProcessChannelMode(QProcess.MergedChannels)
        decoder = LogDecoder()
        proc.readyReadStandardOutput.connect(
            lambda: self._game_output(inst.id, decoder.feed(bytes(proc.readAllStandardOutput()).decode(errors="replace"))))
        proc.finished.connect(lambda code, _st: self._game_finished(inst.id, code))
        self.log(f"$ {launch.redact(cmd, acc)}")
        proc.start(cmd[0], cmd[1:])
        if not proc.waitForStarted(10000):
            dialogs.error_box(self, f"Impossible de démarrer Java : {proc.errorString()}")
            return
        self.games[inst.id] = (proc, time.time())
        inst.last_played = time.time()
        inst.save()
        self.set_status(f"{inst.name} se lance. Bonne aventure, {acc.name} !")
        if launch.settings.get("close_on_launch"):
            self.hide()
        self.refresh_instances()

    def _game_output(self, iid: str, text: str) -> None:
        if text and self.current and self.current.id == iid:
            self.console.appendPlainText(text)

    def _game_finished(self, iid: str, code: int) -> None:
        _proc, start = self.games.pop(iid, (None, time.time()))
        inst = Instance.load(instances.paths.INSTANCES / iid)
        if inst:
            inst.playtime += time.time() - start
            inst.save()
        if getattr(self, "_quit_after_game", False):
            if not self.games:
                QApplication.quit()
            return
        if self.isHidden():
            self.show()
        ok = code in (0, 15, 143)
        self.set_status("Partie terminée. À bientôt !" if ok else f"Le jeu s'est arrêté avec une erreur (code {code}).")
        self.refresh_instances()
        if not ok and inst and inst.source.get("extra_mods") and time.time() - start < 600:
            # plantage peu après le lancement alors que des optimisations ont été ajoutées : proposer de les retirer
            r = QMessageBox.question(self, "Le jeu a planté",
                                     "Le jeu a planté. Ça peut venir des optimisations ajoutées.\n\n"
                                     "Les retirer pour revenir au modpack d'origine ?")
            if r == QMessageBox.Yes:
                from .. import optimize
                n = optimize.remove_all(inst)
                self.set_status(f"{n} optimisation(s) retirée(s). Relance le jeu.")
                return
        if not ok and inst and time.time() - start > 3:
            crash = inst.game_dir / "crash-reports"
            box = QMessageBox(QMessageBox.Warning, "RoxyCraft",
                              "Le jeu a planté. Le rapport est dans le journal et dans le dossier crash-reports.", parent=self)
            open_btn = box.addButton("Ouvrir le dossier", QMessageBox.ActionRole)
            box.addButton(QMessageBox.Ok)
            box.exec()
            if box.clickedButton() is open_btn:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(crash if crash.exists() else inst.game_dir)))

    def optimize(self) -> None:
        if not self.current:
            return
        if self.current.id in self.games:
            QMessageBox.information(self, "RoxyCraft", "Ferme d'abord le jeu.")
            return
        if self.current.loader == "vanilla":
            QMessageBox.information(self, "RoxyCraft",
                                    "Une version vanilla ne peut pas recevoir de mods. Crée une version avec Fabric "
                                    "(Ajouter → Version perso) pour profiter des optimisations.")
            return
        dlg = dialogs.OptimizeDialog(self.current, self)
        if dlg.exec() and dlg.task:
            label, fn = dlg.task
            self.start_job(label, fn, lambda inst: (self._installed(inst),
                                                    self.set_status(f"{inst.name} est optimisé. Bonne aventure !")))

    def open_folder(self) -> None:
        if self.current:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.current.game_dir)))

    def edit_instance(self) -> None:
        if self.current and dialogs.InstanceSettings(self.current, self).exec():
            self.refresh_instances()

    def repair(self) -> None:
        inst = self.current
        if not inst:
            return

        def task(p):
            import shutil

            from .. import mojang, paths
            if inst.version_id:
                shutil.rmtree(paths.NATIVES / inst.version_id, ignore_errors=True)
            modpacks.prepare(inst, p)
            mojang.install(inst.version_id, p, verify=True)
            return inst

        self.start_job(f"Vérification de {inst.name}", task, self._installed)

    def check_update(self) -> None:
        inst = self.current
        if not inst:
            return
        self.set_status("Recherche de mise à jour…", sticky=True)

        def got(upd):
            if not upd:
                self.set_status(f"{inst.name} est à jour.")
                return
            self.set_status(f"Nouvelle version disponible : {upd['label']}")
            r = QMessageBox.question(self, "Mise à jour disponible",
                                     f"Nouvelle version : {upd['label']}\n\nTes mondes, réglages et captures sont conservés.\n"
                                     "Attention : si tu joues sur un serveur, il doit avoir la même version.\n\nMettre à jour ?")
            if r == QMessageBox.Yes:
                self.start_job(f"Mise à jour de {inst.name}", upd["install"], self._installed)

        worker.run(lambda: modpacks.check_update(inst), got,
                   lambda e: self.set_status(f"Impossible de vérifier : {e}"))

    def delete_instance(self) -> None:
        inst = self.current
        if not inst:
            return
        if inst.id in self.games:
            QMessageBox.information(self, "RoxyCraft", "Ferme d'abord le jeu.")
            return
        r = QMessageBox.warning(self, "Supprimer",
                                f"Supprimer « {inst.name} » ?\nSes mondes et réglages seront définitivement effacés.",
                                QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        if r == QMessageBox.Yes:
            instances.delete(inst)
            self.current = None
            self.refresh_instances()

    def open_settings(self) -> None:
        if dialogs.SettingsDialog(self).exec():
            self.backdrop.reload()
            self.backdrop.resize(self.stage.width(), self.stage.height())
            self.stage.update()

    # ------------------------------------------------------------ glisser-déposer
    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls() and any(u.toLocalFile().endswith((".zip", ".mrpack")) for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        for u in e.mimeData().urls():
            p = Path(u.toLocalFile())
            if p.suffix in (".zip", ".mrpack") and p.exists():
                self.import_file(p)
                break

    def closeEvent(self, e) -> None:
        if self.job is not None:
            r = QMessageBox.question(self, "RoxyCraft", "Une installation est en cours. Quitter quand même ?")
            if r != QMessageBox.Yes:
                e.ignore()
                return
            self.job.cancel()
        if self.games:
            # le jeu tourne : on cache le launcher, il se fermera tout seul à la fin de la partie
            self._quit_after_game = True
            self.hide()
            e.ignore()
            return
        e.accept()


def make_app(argv=None) -> QApplication:
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("RoxyCraft")
    app.setDesktopFileName("roxycraft")
    app.setStyle("Fusion")
    family = theme.load_fonts()
    theme.FONT = family
    f = QFont(family)
    f.setPixelSize(14)
    app.setFont(f)
    app.setStyleSheet(qss(family))
    icon = Path(__file__).with_name("roxycraft.svg")
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    return app


def run() -> int:
    app = make_app()
    w = MainWindow()
    w.show()
    for arg in sys.argv[1:]:
        if arg.endswith((".zip", ".mrpack")) and Path(arg).exists():
            w.import_file(Path(arg))
    return app.exec()
