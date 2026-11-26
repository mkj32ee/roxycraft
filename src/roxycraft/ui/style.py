"""Feuille de style : palette du rice Roxy, police Nunito, formes arrondies."""

from .theme import (FONT, MONO, MUTED, NIGHT, NIGHT_DEEP, RIBBON, RIBBON_LIGHT, SELECTION, SKY,
                    SKY_DEEP, SKY_LIGHT, TEXT, TEXT_SOFT)

BORDER = "rgba(143, 196, 255, 0.22)"
GLASS_BTN = "rgba(238, 244, 255, 0.08)"
GLASS_BTN_HOVER = "rgba(238, 244, 255, 0.16)"


def qss(font: str = FONT) -> str:
    return f"""
* {{ font-family: "{font}"; font-size: 14px; color: {TEXT}; }}
QMainWindow {{ background: {NIGHT}; }}
QDialog {{ background: {NIGHT}; }}
QToolTip {{ background: {NIGHT_DEEP}; color: {TEXT}; border: 1px solid {BORDER}; border-radius: 8px; padding: 6px 9px; }}

QLabel#wordmark {{ font-size: 21px; font-weight: 900; letter-spacing: 0.5px; }}
QLabel#tagline {{ font-size: 16px; font-weight: 800; color: {SKY_LIGHT}; }}
QLabel#title {{ font-size: 30px; font-weight: 900; }}
QLabel#cardtitle {{ font-size: 24px; font-weight: 900; }}
QLabel#dlgtitle {{ font-size: 24px; font-weight: 900; }}
QLabel#subtitle {{ color: {TEXT_SOFT}; font-size: 15px; font-weight: 600; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#small {{ color: {MUTED}; font-size: 12px; font-weight: 600; }}
QLabel#section {{ color: {MUTED}; font-size: 12px; font-weight: 800; letter-spacing: 1.5px; }}
QLabel#bigcode {{ font-size: 36px; font-weight: 900; letter-spacing: 6px; color: {SKY_LIGHT}; }}
QLabel#warning {{
  background: rgba(240, 138, 160, 0.14); border: 1px solid rgba(240, 138, 160, 0.45);
  border-radius: 10px; padding: 8px 12px; color: {RIBBON_LIGHT}; font-weight: 600;
}}
QLabel#quote {{ color: {TEXT_SOFT}; font-style: italic; font-size: 13px; }}

/* ---- boutons ---- */
QPushButton, QToolButton {{
  background: {GLASS_BTN}; border: 1px solid {BORDER}; border-radius: 12px;
  padding: 8px 16px; font-weight: 700;
}}
QPushButton:hover, QToolButton:hover {{ background: {GLASS_BTN_HOVER}; border-color: rgba(169, 203, 255, 0.45); }}
QPushButton:pressed {{ background: rgba(238, 244, 255, 0.05); }}
QPushButton:disabled {{ color: #5d77a6; background: rgba(238, 244, 255, 0.04); }}
QToolButton::menu-indicator {{ image: none; width: 0; }}

QPushButton#round {{ border-radius: 21px; padding: 0; min-width: 42px; max-width: 42px; min-height: 42px; max-height: 42px; }}
QPushButton#roundDanger {{ border-radius: 21px; padding: 0; min-width: 42px; max-width: 42px; min-height: 42px; max-height: 42px; }}
QPushButton#roundDanger:hover {{ background: rgba(240, 138, 160, 0.20); border-color: rgba(240, 138, 160, 0.6); }}
QPushButton#round:checked {{ background: rgba(125, 184, 255, 0.28); border-color: {SKY}; }}

QPushButton#play {{
  border: 1px solid rgba(255, 255, 255, 0.55); border-radius: 16px;
  padding: 0 34px 0 26px; min-height: 54px; font-size: 20px; font-weight: 900; letter-spacing: 1px; color: white;
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #b9d6ff, stop:0.48 {SKY}, stop:0.52 #6aa6fb, stop:1 {SKY_DEEP});
}}
QPushButton#play:hover {{
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #cfe3ff, stop:0.48 #93c5ff, stop:0.52 #7bb3ff, stop:1 #4f80ec);
}}
QPushButton#play:pressed {{ background: {SKY_DEEP}; }}
QPushButton#play:disabled {{ background: rgba(125, 184, 255, 0.25); color: rgba(255,255,255,0.6); border-color: transparent; }}
QPushButton#stop {{
  border: 1px solid rgba(255, 255, 255, 0.45); border-radius: 16px;
  padding: 0 34px 0 26px; min-height: 54px; font-size: 20px; font-weight: 900; letter-spacing: 1px; color: white;
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffc4cf, stop:0.5 {RIBBON}, stop:1 #d9607a);
}}
QPushButton#primary {{
  border: 1px solid rgba(255, 255, 255, 0.45); color: white; font-weight: 800;
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #9cc8ff, stop:1 {SKY_DEEP});
}}
QPushButton#primary:hover {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #b9d6ff, stop:1 #5288f0); }}
QPushButton#primary:disabled {{ background: rgba(125, 184, 255, 0.2); color: rgba(255,255,255,0.5); border-color: transparent; }}
QPushButton#add {{
  background: transparent; border: 1.5px dashed rgba(169, 203, 255, 0.45); border-radius: 14px;
  padding: 12px; color: {TEXT_SOFT}; font-weight: 800;
}}
QPushButton#add:hover {{ border-color: {SKY_LIGHT}; color: white; background: rgba(125, 184, 255, 0.10); }}
QPushButton#link {{ background: transparent; border: none; color: {SKY_LIGHT}; padding: 2px 6px; font-weight: 700; }}
QPushButton#link:hover {{ color: white; text-decoration: underline; }}
QPushButton#pill, QToolButton#pill {{ border-radius: 21px; padding: 0 16px 0 12px; min-height: 42px; border-color: transparent; background: transparent; }}
QToolButton#pill:hover {{ background: rgba(238, 244, 255, 0.12); }}

/* ---- listes ---- */
QListWidget {{ background: transparent; border: none; outline: none; }}
QListWidget::item {{ border: none; }}

/* ---- champs ---- */
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {{
  background: rgba(7, 15, 33, 0.55); border: 1px solid {BORDER}; border-radius: 10px; padding: 8px 11px;
  selection-background-color: {SELECTION};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {SKY}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox QAbstractItemView {{ background: {NIGHT_DEEP}; border: 1px solid {BORDER}; border-radius: 8px;
  selection-background-color: {SELECTION}; outline: none; padding: 4px; }}
QPlainTextEdit#console {{ font-family: "{MONO}"; font-size: 11px; background: transparent; border: none; color: {TEXT_SOFT}; }}

/* ---- onglets (fenêtre Ajouter) ---- */
QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 14px; top: -1px; background: rgba(24, 42, 82, 0.55); padding: 8px; }}
QTabBar::tab {{ background: transparent; padding: 10px 18px; color: {MUTED}; font-weight: 800; border-radius: 10px; margin-right: 4px; }}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:selected {{ color: white; background: rgba(125, 184, 255, 0.18); }}

/* ---- progression : un filet d'eau ---- */
QProgressBar {{ background: rgba(7, 15, 33, 0.5); border: none; border-radius: 4px; max-height: 8px; min-height: 8px; }}
QProgressBar::chunk {{ border-radius: 4px;
  background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {SKY_DEEP}, stop:0.7 {SKY}, stop:1 #d9ecff); }}
QSlider::groove:horizontal {{ height: 6px; background: rgba(7, 15, 33, 0.6); border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {SKY}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: white; width: 18px; height: 18px; margin: -6px 0; border-radius: 9px; border: 2px solid {SKY}; }}
QCheckBox {{ spacing: 9px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 6px; border: 1px solid {BORDER}; background: rgba(7,15,33,0.55); }}
QCheckBox::indicator:checked {{ background: {SKY}; border-color: {SKY}; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 4px 0; }}
QScrollBar::handle:vertical {{ background: rgba(169, 203, 255, 0.3); border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: rgba(169, 203, 255, 0.5); }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}
QScrollBar:horizontal {{ height: 0; }}
QMenu {{ background: {NIGHT_DEEP}; border: 1px solid {BORDER}; border-radius: 12px; padding: 6px; }}
QMenu::item {{ padding: 8px 18px 8px 12px; border-radius: 8px; }}
QMenu::item:selected {{ background: rgba(125, 184, 255, 0.18); }}
QMenu::indicator {{ width: 14px; height: 14px; margin-left: 6px; }}
QMenu::indicator:checked {{ background: {SKY}; border-radius: 7px; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 5px 10px; }}
QMessageBox QLabel {{ font-size: 14px; }}
"""
