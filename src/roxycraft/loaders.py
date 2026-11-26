"""Modloaders : Forge, NeoForge, Fabric, Quilt.

Chaque fonction installe le loader dans meta/versions et renvoie l'identifiant de version à lancer.
"""

from __future__ import annotations

import json
import re
import subprocess
import zipfile
import xml.etree.ElementTree as ET

from . import java, mojang, net, paths
from .net import Download, Progress

LOADERS = ["vanilla", "forge", "neoforge", "fabric", "quilt"]
LOADER_NAMES = {"vanilla": "Vanilla", "forge": "Forge", "neoforge": "NeoForge", "fabric": "Fabric", "quilt": "Quilt"}

FABRIC_META = "https://meta.fabricmc.net/v2"
QUILT_META = "https://meta.quiltmc.org/v3"
FORGE_MAVEN = "https://maven.minecraftforge.net/net/minecraftforge/forge"
NEOFORGE_MAVEN = "https://maven.neoforged.net/releases/net/neoforged"


# ---------------------------------------------------------------- listes de versions


def list_versions(loader: str, mc: str) -> list[str]:
    """Versions disponibles du loader pour une version de Minecraft (la plus récente d'abord)."""
    if loader == "fabric":
        return [v["loader"]["version"] for v in net.get_json(f"{FABRIC_META}/versions/loader/{mc}")]
    if loader == "quilt":
        return [v["loader"]["version"] for v in net.get_json(f"{QUILT_META}/versions/loader/{mc}")]
    if loader == "forge":
        xml = net.client.get(f"{FORGE_MAVEN}/maven-metadata.xml").text
        out = [v.text.split("-", 1)[1] for v in ET.fromstring(xml).iter("version")
               if v.text and v.text.startswith(mc + "-")]
        return sorted(out, key=_vkey, reverse=True)
    if loader == "neoforge":
        if mc == "1.20.1":
            data = net.get_json("https://maven.neoforged.net/api/maven/versions/releases/net/neoforged/forge")
            out = [v.split("-", 1)[1] for v in data["versions"] if v.startswith("1.20.1-")]
        else:
            data = net.get_json("https://maven.neoforged.net/api/maven/versions/releases/net/neoforged/neoforge")
            prefix = _neoforge_prefix(mc)
            out = [v for v in data["versions"] if v.startswith(prefix)]
        return sorted(out, key=_vkey, reverse=True)
    return []


def recommended_version(loader: str, mc: str) -> str | None:
    if loader == "forge":
        try:
            promos = net.get_json("https://files.minecraftforge.net/net/minecraftforge/forge/promotions_slim.json")["promos"]
            return promos.get(f"{mc}-recommended") or promos.get(f"{mc}-latest")
        except Exception:
            pass
    versions = list_versions(loader, mc)
    if loader in ("fabric", "quilt"):
        stable = [v for v in versions if not re.search(r"beta|alpha|pre|rc", v)]
        return (stable or versions or [None])[0]
    return versions[0] if versions else None


def _neoforge_prefix(mc: str) -> str:
    parts = mc.split(".")
    if parts[0] == "1":  # 1.21.1 → 21.1.  /  1.21 → 21.0.
        return f"{parts[1]}.{parts[2] if len(parts) > 2 else '0'}."
    return mc + "."  # nouvelles versions (26.1 → 26.1.)


def _vkey(v: str):
    return [int(x) if x.isdigit() else -1 for x in re.split(r"[.\-+]", v)]


# ---------------------------------------------------------------- installation


def install(loader: str, mc: str, loader_version: str | None, progress: Progress = net.NULL) -> str:
    if loader in ("vanilla", "", None):
        mojang.ensure_version_json(mc)
        return mc
    if not loader_version:
        loader_version = recommended_version(loader, mc)
        if not loader_version:
            raise ValueError(f"Aucune version de {LOADER_NAMES[loader]} pour Minecraft {mc}")
    if loader in ("fabric", "quilt"):
        return _install_profile_loader(loader, mc, loader_version, progress)
    if loader in ("forge", "neoforge"):
        return _install_forge_like(loader, mc, loader_version, progress)
    raise ValueError(f"Modloader inconnu : {loader}")


def _install_profile_loader(loader: str, mc: str, lv: str, progress: Progress) -> str:
    base = FABRIC_META if loader == "fabric" else QUILT_META
    progress.status(f"Installation de {LOADER_NAMES[loader]} {lv}")
    profile = net.get_json(f"{base}/versions/loader/{mc}/{lv}/profile/json")
    vid = profile["id"]
    paths.write_json(mojang.version_json_path(vid), profile)
    mojang.ensure_version_json(mc)
    return vid


def _installer_url(loader: str, mc: str, lv: str) -> str:
    if loader == "forge":
        full = f"{mc}-{lv}"
        return f"{FORGE_MAVEN}/{full}/forge-{full}-installer.jar"
    if mc == "1.20.1":
        return f"{NEOFORGE_MAVEN}/forge/1.20.1-{lv}/forge-1.20.1-{lv}-installer.jar"
    return f"{NEOFORGE_MAVEN}/neoforge/{lv}/neoforge-{lv}-installer.jar"


def _install_forge_like(loader: str, mc: str, lv: str, progress: Progress) -> str:
    url = _installer_url(loader, mc, lv)
    installer = paths.CACHE / url.rsplit("/", 1)[1]
    if not installer.exists():
        progress.status(f"Téléchargement de l'installeur {LOADER_NAMES[loader]} {lv}")
        net.fetch(Download(url, installer), progress)
    with zipfile.ZipFile(installer) as z:
        names = z.namelist()
        if "version.json" not in names:
            raise RuntimeError(f"Cet installeur {LOADER_NAMES[loader]} est trop ancien (avant 1.12.2) et n'est pas pris en charge.")
        vid = json.loads(z.read("version.json"))["id"]
    if mojang.version_json_path(vid).exists():
        return vid

    # vanilla d'abord (l'installeur réutilise le jar et les bibliothèques déjà présentes)
    mojang.install(mc, progress)
    jvm = java.ensure_java(java.required_major(mojang.resolve(mc)), progress)
    progress.status(f"Installation de {LOADER_NAMES[loader]} {lv} (peut prendre 1 à 2 minutes)")
    progress.progress(0, 0)
    last = ""
    for flag in ("--installClient", "--install-client"):
        proc = subprocess.Popen([str(jvm), "-jar", str(installer), flag, str(paths.META)],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                cwd=paths.CACHE)
        tail: list[str] = []
        for line in proc.stdout:
            line = line.rstrip()
            tail = (tail + [line])[-30:]
            progress.log(line)
            progress.check()
        proc.wait()
        last = "\n".join(tail)
        if proc.returncode == 0 and mojang.version_json_path(vid).exists():
            return vid
        if "UnrecognizedOptionException" not in last and "is not a recognized option" not in last:
            break
    raise RuntimeError(f"L'installation de {LOADER_NAMES[loader]} a échoué :\n{last}")
