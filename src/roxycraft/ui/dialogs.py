"""Fenêtres secondaires : ajouter un jeu, réglages, comptes."""

from __future__ import annotations

import time
import webbrowser
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
                               QPushButton, QSlider, QTabWidget, QVBoxLayout, QWidget)

from .. import auth, instances, loaders, modpacks, mojang, net, settings
from ..instances import Instance
from . import icons, theme, worker

# ---------------------------------------------------------------- utilitaires

_pix_cache: dict[str, QPixmap] = {}


def load_pixmap(url: str | None, cb) -> None:
    if not url:
        return
    if url in _pix_cache:
        cb(_pix_cache[url])
        return

    def done(data):
        pm = QPixmap()
        if data and pm.loadFromData(data):
            _pix_cache[url] = pm
            cb(pm)

    worker.run(lambda: net.client.get(url).content, done)


def fmt_count(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f} M".replace(".", ",")
    if n >= 1000:
        return f"{n / 1000:.0f} k"
    return str(n)


def error_box(parent, text: str) -> None:
    QMessageBox.critical(parent, "RoxyCraft", text)


# ================================================================ base : dialogue en verre


def save_cancel() -> QDialogButtonBox:
    bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
    save, cancel = bb.button(QDialogButtonBox.Save), bb.button(QDialogButtonBox.Cancel)
    save.setText("Enregistrer")
    save.setObjectName("primary")
    cancel.setText("Annuler")
    for b in (save, cancel):
        b.setIcon(QIcon())
        b.setMinimumWidth(120)
        b.setCursor(Qt.PointingHandCursor)
    return bb


class GlassDialog(QDialog):
    """Fenêtre secondaire posée sur le même fond flouté que la fenêtre principale, avec un en-tête."""

    def __init__(self, parent, title: str, subtitle: str = "", icon_name: str = "hat"):
        super().__init__(parent)
        self.setWindowTitle(title)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(26, 22, 26, 22)
        outer.setSpacing(16)
        head = QHBoxLayout()
        head.setSpacing(14)
        ic = QLabel()
        ic.setPixmap(icons.pixmap(icon_name, 34, color=theme.TEXT, accent=theme.RIBBON))
        head.addWidget(ic, 0, Qt.AlignTop)
        tv = QVBoxLayout()
        tv.setSpacing(0)
        tv.addWidget(QLabel(title, objectName="dlgtitle"))
        if subtitle:
            sub = QLabel(subtitle, objectName="muted")
            sub.setWordWrap(True)
            tv.addWidget(sub)
        head.addLayout(tv, 1)
        outer.addLayout(head)
        self.body = QWidget()
        outer.addWidget(self.body, 1)
        self._bg = QPixmap()

    def paintEvent(self, _e) -> None:
        from PySide6.QtGui import QColor, QLinearGradient, QPainter
        p = QPainter(self)
        bd = theme.CURRENT
        if bd is not None and not bd.blur.isNull():
            if self._bg.size() != self.size():
                self._bg = bd.blur.scaled(self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            p.drawPixmap(0, 0, self._bg)
            p.fillRect(self.rect(), QColor(13, 26, 54, 205))
        else:
            p.fillRect(self.rect(), QColor(theme.NIGHT))
        sheen = QLinearGradient(0, 0, 0, 160)
        sheen.setColorAt(0, QColor(169, 203, 255, 26))
        sheen.setColorAt(1, QColor(169, 203, 255, 0))
        p.fillRect(self.rect(), sheen)


# ================================================================ Ajouter un jeu


class AddDialog(GlassDialog):
    """Renvoie dans self.task un couple (libellé, fonction(progress) -> Instance)."""

    def __init__(self, parent=None):
        super().__init__(parent, "Ajouter un jeu",
                         "Un modpack depuis CurseForge ou Modrinth, un fichier téléchargé, ou une version à ta façon.",
                         "plus")
        self.resize(760, 600)
        self.task = None
        lay = QVBoxLayout(self.body)
        lay.setContentsMargins(0, 0, 0, 0)
        tabs = QTabWidget()
        tabs.addTab(self._cf_tab(), "CurseForge")
        tabs.addTab(self._mr_tab(), "Modrinth")
        tabs.addTab(self._file_tab(), "Fichier")
        tabs.addTab(self._custom_tab(), "Version perso")
        lay.addWidget(tabs)

    def _finish(self, label: str, fn) -> None:
        self.task = (label, fn)
        self.accept()

    # ------------------------------------------------------------ CurseForge
    def _cf_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(QLabel("Colle le lien de la page CurseForge du modpack (ou son nom) :"))
        row = QHBoxLayout()
        self.cf_input = QLineEdit(placeholderText="https://www.curseforge.com/minecraft/modpacks/deceasedcraft")
        self.cf_input.returnPressed.connect(self._cf_lookup)
        btn = QPushButton("Chercher")
        btn.clicked.connect(self._cf_lookup)
        row.addWidget(self.cf_input, 1)
        row.addWidget(btn)
        v.addLayout(row)

        self.cf_card = QWidget()
        cl = QHBoxLayout(self.cf_card)
        self.cf_icon = QLabel()
        self.cf_icon.setFixedSize(96, 96)
        cl.addWidget(self.cf_icon, 0, Qt.AlignTop)
        info = QVBoxLayout()
        self.cf_title = QLabel(objectName="cardtitle")
        self.cf_title.setWordWrap(True)
        self.cf_tag = QLabel(objectName="tagline")
        self.cf_tag.setWordWrap(True)
        self.cf_summary = QLabel(objectName="muted")
        self.cf_summary.setWordWrap(True)
        self.cf_summary.setMinimumHeight(64)
        self.cf_summary.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        info.addWidget(self.cf_title)
        info.addWidget(self.cf_tag)
        info.addWidget(self.cf_summary)
        info.addWidget(QLabel("Version :"))
        self.cf_versions = QComboBox()
        info.addWidget(self.cf_versions)
        cl.addLayout(info, 1)
        self.cf_card.hide()
        v.addWidget(self.cf_card)
        self.cf_msg = QLabel(objectName="muted")
        self.cf_msg.setWordWrap(True)
        v.addWidget(self.cf_msg)
        v.addStretch()
        tip = QLabel("Astuce : tu peux aussi télécharger le .zip du modpack sur curseforge.com et le glisser sur la fenêtre de RoxyCraft.",
                     objectName="muted")
        tip.setWordWrap(True)
        v.addWidget(tip)
        self.cf_install = QPushButton("Installer", objectName="primary")
        self.cf_install.setEnabled(False)
        self.cf_install.clicked.connect(self._cf_go)
        v.addWidget(self.cf_install, 0, Qt.AlignRight)
        self.cf_project = None
        return w

    def _cf_lookup(self) -> None:
        text = self.cf_input.text().strip()
        if not text:
            return
        self.cf_msg.setText("Recherche sur CurseForge…")
        self.cf_card.hide()
        self.cf_install.setEnabled(False)
        worker.run(lambda: modpacks.cf_project(text), self._cf_show, self.cf_msg.setText)

    def _cf_show(self, proj: dict) -> None:
        self.cf_project = proj
        self.cf_msg.setText("")
        from .app import split_title
        main, tag = split_title(proj.get("title", "?"))
        self.cf_title.setText(main)
        dl = f"{fmt_count(proj.get('downloads', {}).get('total', 0))} téléchargements"
        self.cf_tag.setText(f"{tag}   ·   {dl}" if tag else dl)
        summary = proj.get("summary", "")
        if len(summary) > 170:
            summary = summary[:165].rsplit(" ", 1)[0] + "…"
        self.cf_summary.setText(summary)
        self.cf_versions.clear()
        for f in proj["files"]:
            mc = ", ".join(x for x in f.get("versions", []) if x[:1].isdigit())
            tag = {"beta": " (bêta)", "alpha": " (alpha)"}.get(f.get("type"), "")
            self.cf_versions.addItem(f"{f.get('display') or f['name']}  —  MC {mc}{tag}", f)
        self.cf_icon.clear()
        load_pixmap(proj.get("thumbnail"), lambda pm: self.cf_icon.setPixmap(
            pm.scaled(96, 96, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
        # par défaut : la dernière version stable (les « alpha »/« bêta » restent au choix)
        first_release = next((i for i, f in enumerate(proj["files"]) if f.get("type") == "release"), 0)
        self.cf_versions.setCurrentIndex(first_release)
        self.cf_card.show()
        self.cf_install.setEnabled(bool(proj["files"]))

    def _cf_go(self) -> None:
        proj, f = self.cf_project, self.cf_versions.currentData()
        self._finish(f"Installation de {proj['title']}", lambda p: modpacks.install_curseforge(proj, f, p))

    # ------------------------------------------------------------ Modrinth
    def _mr_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        row = QHBoxLayout()
        self.mr_input = QLineEdit(placeholderText="Rechercher un modpack sur Modrinth…")
        self.mr_input.returnPressed.connect(self._mr_search)
        btn = QPushButton("Chercher")
        btn.clicked.connect(self._mr_search)
        row.addWidget(self.mr_input, 1)
        row.addWidget(btn)
        v.addLayout(row)
        self.mr_list = QListWidget()
        self.mr_list.setIconSize(QSize(48, 48))
        self.mr_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.mr_list.setTextElideMode(Qt.ElideRight)
        self.mr_list.setUniformItemSizes(True)
        self.mr_list.currentItemChanged.connect(self._mr_selected)
        v.addWidget(self.mr_list, 1)
        bottom = QHBoxLayout()
        bottom.addWidget(QLabel("Version :"))
        self.mr_versions = QComboBox()
        bottom.addWidget(self.mr_versions, 1)
        self.mr_install = QPushButton("Installer", objectName="primary")
        self.mr_install.setEnabled(False)
        self.mr_install.clicked.connect(self._mr_go)
        bottom.addWidget(self.mr_install)
        v.addLayout(bottom)
        self._mr_search()
        return w

    def _mr_search(self) -> None:
        q = self.mr_input.text().strip()
        self.mr_list.clear()
        self.mr_list.addItem("Recherche…")
        worker.run(lambda: modpacks.mr_search(q), self._mr_fill, lambda e: (self.mr_list.clear(), self.mr_list.addItem(f"Erreur : {e}")))

    def _mr_fill(self, hits: list) -> None:
        self.mr_list.clear()
        for h in hits:
            mc = h.get("versions", [])
            item = QListWidgetItem(f"{h['title']}   ·   {fmt_count(h.get('downloads', 0))} téléchargements"
                                   f"{'   ·   MC ' + mc[-1] if mc else ''}\n{h.get('description', '')[:110]}")
            item.setData(Qt.UserRole, h)
            self.mr_list.addItem(item)
            load_pixmap(h.get("icon_url"), lambda pm, it=item: it.setIcon(QIcon(pm)))
        if not hits:
            self.mr_list.addItem("Aucun résultat.")

    def _mr_selected(self, item) -> None:
        self.mr_versions.clear()
        self.mr_install.setEnabled(False)
        h = item.data(Qt.UserRole) if item else None
        if not h:
            return
        self.mr_versions.addItem("Chargement…")
        worker.run(lambda: modpacks.mr_versions(h["project_id"]), self._mr_fill_versions)

    def _mr_fill_versions(self, versions: list) -> None:
        self.mr_versions.clear()
        for ver in versions:
            mc = ", ".join(ver.get("game_versions", [])[-2:])
            ld = ", ".join(ver.get("loaders", []))
            self.mr_versions.addItem(f"{ver.get('name') or ver['version_number']}  —  MC {mc} ({ld})", ver)
        self.mr_install.setEnabled(bool(versions))

    def _mr_go(self) -> None:
        item = self.mr_list.currentItem()
        h, ver = item.data(Qt.UserRole), self.mr_versions.currentData()
        if h and ver:
            self._finish(f"Installation de {h['title']}", lambda p: modpacks.install_modrinth(h, ver, p))

    # ------------------------------------------------------------ Fichier
    def _file_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addStretch()
        lbl = QLabel("Choisis un modpack téléchargé :\n• .zip CurseForge\n• .mrpack Modrinth\n\n"
                     "Tu peux aussi le glisser directement sur la fenêtre principale.")
        lbl.setAlignment(Qt.AlignCenter)
        v.addWidget(lbl)
        btn = QPushButton("Choisir un fichier…", objectName="primary")
        btn.clicked.connect(self._file_pick)
        v.addWidget(btn, 0, Qt.AlignCenter)
        v.addStretch()
        return w

    def _file_pick(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Modpack", str(Path.home() / "Téléchargements"),
                                              "Modpacks (*.zip *.mrpack)")
        if path:
            self._finish(f"Installation de {Path(path).name}", lambda p: modpacks.install_pack(Path(path), p))

    # ------------------------------------------------------------ Version perso
    def _custom_tab(self) -> QWidget:
        w = QWidget()
        f = QFormLayout(w)
        f.setVerticalSpacing(12)
        self.cu_name = QLineEdit(placeholderText="Mon monde")
        self.cu_mc = QComboBox()
        self.cu_snap = QCheckBox("Afficher les snapshots")
        self.cu_loader = QComboBox()
        for key in loaders.LOADERS:
            self.cu_loader.addItem(loaders.LOADER_NAMES[key], key)
        self.cu_lv = QComboBox()
        f.addRow("Nom", self.cu_name)
        f.addRow("Minecraft", self.cu_mc)
        f.addRow("", self.cu_snap)
        f.addRow("Modloader", self.cu_loader)
        f.addRow("Version du loader", self.cu_lv)
        go = QPushButton("Créer", objectName="primary")
        go.clicked.connect(self._custom_go)
        f.addRow("", go)
        self.cu_snap.toggled.connect(self._fill_mc)
        self.cu_mc.currentIndexChanged.connect(self._fill_lv)
        self.cu_loader.currentIndexChanged.connect(self._fill_lv)
        self._fill_mc()
        return w

    def _fill_mc(self) -> None:
        snaps = self.cu_snap.isChecked()
        worker.run(lambda: mojang.release_versions(snaps), self._set_mc)

    def _set_mc(self, versions: list) -> None:
        self.cu_mc.blockSignals(True)
        self.cu_mc.clear()
        self.cu_mc.addItems(versions)
        self.cu_mc.blockSignals(False)
        self._fill_lv()

    def _fill_lv(self) -> None:
        loader, mc = self.cu_loader.currentData(), self.cu_mc.currentText()
        self.cu_lv.clear()
        if loader == "vanilla" or not mc:
            self.cu_lv.setEnabled(False)
            return
        self.cu_lv.setEnabled(True)
        self.cu_lv.addItem("Chargement…")
        key = (loader, mc)

        def fill(vs):
            if (self.cu_loader.currentData(), self.cu_mc.currentText()) != key:
                return
            self.cu_lv.clear()
            if not vs:
                self.cu_lv.addItem(f"Pas de {loaders.LOADER_NAMES[loader]} pour {mc}")
                return
            self.cu_lv.addItem("Recommandée (automatique)", None)
            for x in vs[:80]:
                self.cu_lv.addItem(x, x)

        worker.run(lambda: loaders.list_versions(loader, mc), fill, lambda e: fill([]))

    def _custom_go(self) -> None:
        mc = self.cu_mc.currentText()
        if not mc:
            return
        loader, lv = self.cu_loader.currentData(), self.cu_lv.currentData()
        name = self.cu_name.text().strip() or (f"{loaders.LOADER_NAMES[loader]} {mc}" if loader != "vanilla" else f"Minecraft {mc}")

        def task(p):
            inst = instances.create(name, mc, loader, lv)
            modpacks.prepare(inst, p)
            return inst

        self._finish(f"Création de {name}", task)


# ================================================================ Réglages d'une instance


def _ram_slider(value_mb: int) -> tuple[QWidget, QSlider]:
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    s = QSlider(Qt.Horizontal)
    top = max(4096, settings.total_ram_mb() - 1024) // 512
    s.setRange(2, top)            # en pas de 512 Mo
    s.setValue(max(2, min(top, round(value_mb / 512))))
    lbl = QLabel()
    lbl.setMinimumWidth(70)
    upd = lambda v: lbl.setText(f"{v * 512 / 1024:.1f} Go".replace(".0 ", " ").replace(".", ","))
    s.valueChanged.connect(upd)
    upd(s.value())
    h.addWidget(s, 1)
    h.addWidget(lbl)
    return w, s


class InstanceSettings(GlassDialog):
    def __init__(self, inst: Instance, parent=None):
        super().__init__(parent, "Réglages", inst.name, "sliders")
        from ..launch import instance_ram
        self.inst = inst
        self.resize(580, 0)
        f = QFormLayout(self.body)
        f.setContentsMargins(0, 0, 0, 0)
        f.setVerticalSpacing(12)
        self.name = QLineEdit(inst.name)
        f.addRow("Nom", self.name)
        ram_w, self.ram = _ram_slider(instance_ram(inst))
        f.addRow("Mémoire (RAM)", ram_w)
        hint = QLabel(f"Ton PC a {settings.total_ram_mb() / 1024:.0f} Go. 6 à 8 Go suffisent pour un gros modpack ; "
                      "en mettre trop ne rend pas le jeu plus rapide.", objectName="muted")
        hint.setWordWrap(True)
        f.addRow("", hint)
        self.server = QLineEdit(inst.auto_server, placeholderText="ex. play.monserveur.fr:25565 (vide = menu principal)")
        f.addRow("Rejoindre un serveur", self.server)
        self.jvm = QLineEdit(inst.jvm_args, placeholderText="(facultatif)")
        f.addRow("Arguments Java", self.jvm)
        self.java = QLineEdit(inst.java_path, placeholderText="Automatique")
        f.addRow("Java", self.java)
        bb = save_cancel()
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _save(self) -> None:
        from ..launch import instance_ram
        i = self.inst
        i.name = self.name.text().strip() or i.name
        ram = self.ram.value() * 512
        if ram != instance_ram(i) or i.ram_mb:
            i.ram_mb = ram
        i.auto_server = self.server.text().strip()
        i.jvm_args = self.jvm.text().strip()
        i.java_path = self.java.text().strip()
        i.save()
        self.accept()


# ================================================================ Paramètres généraux


class SettingsDialog(GlassDialog):
    def __init__(self, parent=None):
        super().__init__(parent, "Paramètres", "Valables pour tous tes jeux.", "gear")
        self.resize(640, 0)
        s = settings.load()
        f = QFormLayout(self.body)
        f.setContentsMargins(0, 0, 0, 0)
        f.setVerticalSpacing(12)
        f.addRow(QLabel("JEU", objectName="section"))
        ram_w, self.ram = _ram_slider(s["ram_mb"])
        f.addRow("RAM modpacks", ram_w)
        vram_w, self.vram = _ram_slider(s["vanilla_ram_mb"])
        f.addRow("RAM vanilla", vram_w)
        res = QHBoxLayout()
        from PySide6.QtGui import QIntValidator
        self.w = QLineEdit(str(s["width"]))
        self.h = QLineEdit(str(s["height"]))
        for le, top in ((self.w, 7680), (self.h, 4320)):
            le.setValidator(QIntValidator(320, top, le))
            le.setFixedWidth(90)
            le.setAlignment(Qt.AlignCenter)
        res.addWidget(self.w)
        res.addWidget(QLabel("×"))
        res.addWidget(self.h)
        res.addStretch()
        f.addRow("Taille de la fenêtre", res)
        self.hide_on = QCheckBox("Cacher le launcher pendant que je joue")
        self.hide_on.setChecked(s["close_on_launch"])
        f.addRow("", self.hide_on)
        self.gm = QCheckBox("Utiliser GameMode (performances)")
        self.gm.setChecked(s["use_gamemode"])
        import shutil
        if not shutil.which("gamemoderun"):
            self.gm.setEnabled(False)
            self.gm.setText("GameMode (non installé : sudo pacman -S gamemode)")
        f.addRow("", self.gm)

        f.addRow(QLabel("APPARENCE", objectName="section"))
        self.bg_path = s.get("background") or ""
        bg_row = QHBoxLayout()
        self.bg_lbl = QLabel(objectName="muted")
        self._show_bg()
        pick = QPushButton("Choisir une image…")
        pick.clicked.connect(self._pick_bg)
        reset = QPushButton("Par défaut")
        reset.clicked.connect(lambda: (setattr(self, "bg_path", ""), self._show_bg()))
        bg_row.addWidget(self.bg_lbl, 1)
        bg_row.addWidget(pick)
        bg_row.addWidget(reset)
        f.addRow("Image de fond", bg_row)

        sec = QLabel("COMPTE MICROSOFT", objectName="section")
        f.addRow(sec)
        self.cid = QLineEdit(s["azure_client_id"], placeholderText="Identifiant d'application (client) Azure")
        f.addRow("Client ID Azure", self.cid)
        help_ = QLabel("Nécessaire pour se connecter avec ton compte Microsoft. "
                       "La marche à suivre (5 min + validation par Mojang) est dans le README du projet.",
                       objectName="muted")
        help_.setWordWrap(True)
        f.addRow("", help_)
        bb = save_cancel()
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _save(self) -> None:
        settings.set_many({
            "ram_mb": self.ram.value() * 512, "vanilla_ram_mb": self.vram.value() * 512,
            "width": max(320, int(self.w.text() or 1280)), "height": max(240, int(self.h.text() or 720)),
            "close_on_launch": self.hide_on.isChecked(), "use_gamemode": self.gm.isChecked(),
            "azure_client_id": self.cid.text().strip(), "background": self.bg_path,
        })
        self.accept()

    def _show_bg(self) -> None:
        if self.bg_path:
            self.bg_lbl.setText(Path(self.bg_path).name)
        else:
            d = theme.background_path() if not settings.get("background") else None
            self.bg_lbl.setText(d.name if d else "Ciel d'été (intégré)")

    def _pick_bg(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Image de fond", str(Path.home() / "Images"),
                                              "Images (*.png *.jpg *.jpeg *.webp)")
        if path:
            self.bg_path = path
            self._show_bg()


# ================================================================ Connexion Microsoft


class MicrosoftLogin(GlassDialog):
    def __init__(self, parent=None):
        super().__init__(parent, "Connexion Microsoft", "Pour jouer en ligne avec ton compte Minecraft.", "user")
        self.resize(500, 0)
        self.account = None
        self._cancelled = False
        v = QVBoxLayout(self.body)
        v.setContentsMargins(0, 0, 0, 0)
        self.info = QLabel("Demande d'un code à Microsoft…")
        self.info.setWordWrap(True)
        self.info.setAlignment(Qt.AlignCenter)
        v.addWidget(self.info)
        self.code = QLabel(objectName="bigcode")
        self.code.setAlignment(Qt.AlignCenter)
        self.code.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(self.code)
        self.open_btn = QPushButton("Ouvrir la page de connexion", objectName="primary")
        self.open_btn.hide()
        v.addWidget(self.open_btn, 0, Qt.AlignCenter)
        cancel = QPushButton("Annuler")
        cancel.clicked.connect(self.reject)
        v.addWidget(cancel, 0, Qt.AlignCenter)
        worker.run(auth.start_device_login, self._got_code, self._fail)

    def reject(self) -> None:
        self._cancelled = True
        super().reject()

    def _got_code(self, flow: dict) -> None:
        url = flow["verification_uri"]
        self.code.setText(flow["user_code"])
        QGuiApplication.clipboard().setText(flow["user_code"])
        self.info.setText(f"1. Ouvre {url}\n2. Colle ce code (il est déjà copié) et connecte-toi.\n\nEn attente de ta connexion…")
        self.open_btn.show()
        self.open_btn.clicked.connect(lambda: webbrowser.open(url))
        webbrowser.open(url)
        worker.run(lambda: auth.poll_device_login(flow, lambda: self._cancelled), self._ok, self._fail)

    def _ok(self, acc) -> None:
        auth.upsert(acc)
        self.account = acc
        self.accept()

    def _fail(self, msg: str) -> None:
        if not self._cancelled:
            self.info.setText(msg)
            self.code.clear()
            self.open_btn.hide()


def relative_time(ts: float) -> str:
    if not ts:
        return "jamais joué"
    d = time.time() - ts
    if d < 60:
        return "joué à l'instant"
    if d < 3600:
        return f"joué il y a {int(d // 60)} min"
    if d < 86400:
        return f"joué il y a {int(d // 3600)} h"
    days = int(d // 86400)
    return "joué hier" if days == 1 else f"joué il y a {days} jours"


def fmt_playtime(sec: float) -> str:
    h, m = int(sec // 3600), int(sec % 3600 // 60)
    return f"{h} h {m:02d} de jeu" if h else f"{m} min de jeu"


# ================================================================ Optimiser


class OptimizeDialog(GlassDialog):
    """Propose les mods de performance et shaders adaptés à l'instance ; renvoie self.task comme AddDialog."""

    def __init__(self, inst: Instance, parent=None):
        super().__init__(parent, "Optimiser", f"Plus de FPS pour {inst.name}, même avec des shaders.", "bolt")
        from .. import optimize
        self.inst = inst
        self.task = None
        self.checks: list[tuple[QCheckBox, object]] = []
        self.setMinimumSize(680, 620)
        self.resize(700, 720)
        from PySide6.QtWidgets import QScrollArea
        outer = QVBoxLayout(self.body)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(12)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        inner = QWidget()
        scroll.setWidget(inner)
        self.v = QVBoxLayout(inner)
        self.v.setContentsMargins(0, 0, 8, 0)
        self.v.setSpacing(4)
        self.loading = QLabel("Recherche des optimisations adaptées à ce modpack…", objectName="muted")
        self.v.addWidget(self.loading)
        self.v.addStretch()
        outer.addWidget(scroll, 1)
        bottom = QHBoxLayout()
        self.remove_btn = QPushButton("Retirer mes optimisations", objectName="link")
        self.remove_btn.setVisible(bool(inst.source.get("extra_mods")))
        self.remove_btn.clicked.connect(self._remove)
        bottom.addWidget(self.remove_btn)
        bottom.addStretch()
        cancel = QPushButton("Annuler")
        cancel.clicked.connect(self.reject)
        self.go = QPushButton("Optimiser", objectName="primary")
        self.go.setEnabled(False)
        self.go.setMinimumWidth(130)
        self.go.clicked.connect(self._go)
        bottom.addWidget(cancel)
        bottom.addWidget(self.go)
        outer.addLayout(bottom)
        worker.run(lambda: optimize.plan(inst), self._show, lambda e: self.loading.setText(e))

    def _row(self, item) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(4, 4, 4, 4)
        h.setSpacing(12)
        cb = QCheckBox()
        cb.setChecked(item.default and item.state == "ok")
        cb.setEnabled(item.state == "ok")
        h.addWidget(cb, 0, Qt.AlignTop)
        txt = QVBoxLayout()
        txt.setSpacing(0)
        name = QLabel(f"<b>{item.name}</b>")
        why = QLabel(item.why, objectName="muted")
        why.setWordWrap(True)
        txt.addWidget(name)
        txt.addWidget(why)
        h.addLayout(txt, 1)
        color = {"ok": theme.SKY_LIGHT, "present": "#8fdcc6", "conflict": theme.RIBBON_LIGHT}.get(item.state, theme.MUTED)
        note = QLabel(item.note)
        note.setStyleSheet(f"color: {color}; font-size: 12px; font-weight: 700;")
        note.setWordWrap(True)
        note.setFixedWidth(170)
        note.setAlignment(Qt.AlignRight | Qt.AlignTop)
        h.addWidget(note)
        # clic sur toute la ligne = coche
        for lbl in (name, why):
            lbl.mousePressEvent = lambda _e, c=cb: c.isEnabled() and c.toggle()
        self.checks.append((cb, item))
        cb.toggled.connect(self._refresh)
        return w

    def _show(self, items) -> None:
        self.loading.hide()
        pos = 1
        for kind, title in (("mod", "MODS DE PERFORMANCE"), ("shader", "SHADERS")):
            group = [i for i in items if i.kind == kind]
            if not group:
                continue
            self.v.insertWidget(pos, QLabel(title, objectName="section"))
            pos += 1
            for it in group:
                self.v.insertWidget(pos, self._row(it))
                pos += 1
            self.v.insertSpacing(pos, 10)
            pos += 1
        import shutil
        tips = ["Dans le jeu : Options → Vidéo → Shader Packs pour choisir un shader. "
                "Avec Complementary, le profil « Low » double souvent les FPS."]
        if not shutil.which("gamemoderun"):
            tips.append("Bonus : installe GameMode (<code>sudo pacman -S gamemode</code>), RoxyCraft l'utilisera tout seul.")
        tip = QLabel("<br>".join(tips), objectName="muted")
        tip.setWordWrap(True)
        tip.setTextFormat(Qt.RichText)
        self.v.insertWidget(pos, tip)
        if not any(i.state == "ok" for i in items):
            self.loading.setText("Ce modpack est déjà au maximum : rien de plus à ajouter.")
            self.loading.show()
        self._refresh()

    def _refresh(self) -> None:
        n = sum(cb.isChecked() for cb, _ in self.checks)
        self.go.setEnabled(n > 0)
        self.go.setText(f"Optimiser ({n})" if n else "Optimiser")

    def _go(self) -> None:
        from .. import optimize
        chosen = [it for cb, it in self.checks if cb.isChecked()]
        inst = self.inst

        def task(p):
            report = optimize.apply(inst, chosen, p)
            for line in report:
                p.log(line)
            return inst

        self.task = (f"Optimisation de {inst.name}", task)
        self.accept()

    def _remove(self) -> None:
        from .. import optimize
        if QMessageBox.question(self, "Retirer", "Retirer tous les mods et shaders ajoutés par l'optimisation ?") \
                == QMessageBox.Yes:
            n = optimize.remove_all(self.inst)
            QMessageBox.information(self, "RoxyCraft", f"{n} fichier(s) retiré(s).")
            self.reject()
