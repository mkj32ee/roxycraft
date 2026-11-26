"""Instances : chaque modpack (ou version) vit dans son propre dossier, avec ses mondes et réglages."""

from __future__ import annotations

import re
import shutil
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import paths
from .loaders import LOADER_NAMES


@dataclass
class Instance:
    id: str
    name: str
    mc_version: str
    loader: str = "vanilla"
    loader_version: str | None = None
    version_id: str | None = None        # version à lancer (ex. 1.18.2-forge-40.2.4)
    ram_mb: int | None = None            # None = valeur par défaut des paramètres
    jvm_args: str = ""
    java_path: str = ""                  # vide = Java automatique
    auto_server: str = ""                # serveur rejoint directement au lancement (optionnel)
    source: dict = field(default_factory=dict)   # {type: curseforge|modrinth, project, file, version_name, ...}
    managed_files: list[str] = field(default_factory=list)  # fichiers posés par le modpack (pour les mises à jour)
    created: float = field(default_factory=time.time)
    last_played: float = 0
    playtime: float = 0
    ready: bool = False                  # installation terminée

    # -------------------------------------------------------------- chemins
    @property
    def dir(self) -> Path:
        return paths.INSTANCES / self.id

    @property
    def game_dir(self) -> Path:
        return self.dir / "minecraft"

    @property
    def icon_path(self) -> Path:
        return self.dir / "icon.png"

    # -------------------------------------------------------------- affichage
    def describe(self) -> str:
        s = f"Minecraft {self.mc_version}"
        if self.loader != "vanilla":
            s += f" • {LOADER_NAMES.get(self.loader, self.loader)}"
            if self.loader_version:
                s += f" {self.loader_version}"
        return s

    def mod_count(self) -> int:
        mods = self.game_dir / "mods"
        return sum(1 for p in mods.glob("*.jar")) if mods.exists() else 0

    # -------------------------------------------------------------- persistance
    def save(self) -> None:
        paths.write_json(self.dir / "instance.json", asdict(self))

    @classmethod
    def load(cls, folder: Path) -> "Instance | None":
        data = paths.read_json(folder / "instance.json")
        if not data:
            return None
        known = {f for f in cls.__dataclass_fields__}
        inst = cls(**{k: v for k, v in data.items() if k in known})
        inst.id = folder.name
        return inst


def _slug(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", name).strip("-").lower()[:40]
    return s or "instance"


def create(name: str, mc_version: str, loader: str = "vanilla", loader_version: str | None = None,
           source: dict | None = None) -> Instance:
    base = _slug(name)
    iid = base
    n = 2
    while (paths.INSTANCES / iid).exists():
        iid = f"{base}-{n}"
        n += 1
    inst = Instance(id=iid, name=name, mc_version=mc_version, loader=loader,
                    loader_version=loader_version, source=source or {})
    inst.game_dir.mkdir(parents=True)
    inst.save()
    return inst


def all_instances() -> list[Instance]:
    out = []
    for d in paths.INSTANCES.iterdir():
        if d.is_dir() and not d.name.startswith("."):
            inst = Instance.load(d)
            if inst:
                out.append(inst)
    out.sort(key=lambda i: (-(i.last_played or 0), -i.created))
    return out


def delete(inst: Instance) -> None:
    # renommage d'abord : la suppression (parfois longue) ne laisse pas d'instance à moitié visible
    trash = paths.INSTANCES / f".del-{inst.id}-{uuid.uuid4().hex[:6]}"
    inst.dir.rename(trash)
    shutil.rmtree(trash, ignore_errors=True)
