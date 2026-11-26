"""Java automatique : télécharge le bon runtime Temurin (Adoptium) selon la version du jeu."""

from __future__ import annotations

import platform
import shutil
import tarfile
from pathlib import Path

from . import net, paths
from .net import Download, Progress

_ARCH = {"x86_64": "x64", "amd64": "x64", "aarch64": "aarch64", "arm64": "aarch64"}.get(platform.machine().lower(), "x64")


def required_major(version: dict) -> int:
    return int(version.get("javaVersion", {}).get("majorVersion", 8))


def _find_java(root: Path) -> Path | None:
    for cand in root.glob("*/bin/java"):
        return cand
    cand = root / "bin" / "java"
    return cand if cand.exists() else None


def ensure_java(major: int, progress: Progress = net.NULL) -> Path:
    root = paths.JAVA / str(major)
    found = _find_java(root) if root.exists() else None
    if found:
        return found
    progress.status(f"Téléchargement de Java {major} (une seule fois)")
    kind = "jre"
    url = f"https://api.adoptium.net/v3/binary/latest/{major}/ga/linux/{_ARCH}/{kind}/hotspot/normal/eclipse"
    archive = paths.CACHE / f"java-{major}.tar.gz"
    try:
        net.fetch(Download(url, archive), progress)
    except IOError:  # certaines versions n'ont pas de JRE seul : on prend le JDK
        url = url.replace("/jre/", "/jdk/")
        net.fetch(Download(url, archive), progress)
    tmp = paths.JAVA / f".{major}.tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    progress.status(f"Installation de Java {major}")
    with tarfile.open(archive) as tar:
        tar.extractall(tmp, filter="data")
    shutil.rmtree(root, ignore_errors=True)
    tmp.rename(root)
    archive.unlink(missing_ok=True)
    found = _find_java(root)
    if not found:
        raise RuntimeError(f"Java {major} téléchargé mais introuvable dans {root}")
    found.chmod(0o755)
    return found
