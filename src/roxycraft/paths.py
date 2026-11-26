"""Emplacements des fichiers du launcher.

Tout est rangé dans ~/.local/share/roxycraft :
  meta/        bibliothèques, versions et assets partagés par toutes les instances
               (même structure que .minecraft, pour que les installeurs Forge s'y retrouvent)
  java/        runtimes Java téléchargés automatiquement (un par version majeure)
  instances/   une instance = un modpack ou une version jouable
  cache/       fichiers temporaires (installeurs, packs téléchargés)
"""

from __future__ import annotations

import json
import os
from pathlib import Path

DATA = Path(os.environ.get("ROXYCRAFT_HOME") or (Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "roxycraft"))
META = DATA / "meta"
VERSIONS = META / "versions"
LIBRARIES = META / "libraries"
ASSETS = META / "assets"
NATIVES = META / "natives"
JAVA = DATA / "java"
INSTANCES = DATA / "instances"
CACHE = DATA / "cache"
ACCOUNTS_FILE = DATA / "accounts.json"
SETTINGS_FILE = DATA / "settings.json"

for _d in (VERSIONS, LIBRARIES, ASSETS, NATIVES, JAVA, INSTANCES, CACHE):
    _d.mkdir(parents=True, exist_ok=True)

# Les installeurs Forge/NeoForge refusent de s'exécuter sans ce fichier.
_profiles = META / "launcher_profiles.json"
if not _profiles.exists():
    _profiles.write_text('{"profiles": {}}')


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default


def write_json(path: Path, data, private: bool = False) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600 if private else 0o644)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def safe_join(root: Path, rel: str) -> Path:
    """Joint un chemin venant d'un modpack en refusant toute sortie du dossier racine."""
    root = Path(root).resolve()
    target = (root / rel).resolve()
    if target != root and root not in target.parents:
        raise ValueError(f"Chemin refusé (hors de l'instance) : {rel}")
    return target
