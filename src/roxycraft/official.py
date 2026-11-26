"""Lancer via le launcher officiel de Minecraft (comme le fait CurseForge).

Le launcher officiel s'occupe de la connexion Microsoft ; RoxyCraft lui prépare une « installation »
(un profil) qui pointe vers le dossier de l'instance, la bonne version, Java et la RAM.
Le dossier de travail du launcher officiel est meta/ : il y retrouve les versions, bibliothèques et
assets déjà téléchargés par RoxyCraft. La connexion y est mémorisée après la première fois.
"""

from __future__ import annotations

import base64
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from . import java, launch, mojang, net, paths
from .instances import Instance
from .net import Progress

CANDIDATES = [
    "minecraft-launcher",
    str(Path.home() / "Documents/curseforge/minecraft/Install/minecraft-launcher"),
    "/opt/minecraft-launcher/minecraft-launcher",
]


def find_launcher() -> str | None:
    for c in CANDIDATES:
        found = shutil.which(c) or (c if os.access(c, os.X_OK) else None)
        if found:
            return found
    return None


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _icon(inst: Instance) -> str:
    if inst.icon_path.exists() and inst.icon_path.stat().st_size < 400_000:
        return "data:image/png;base64," + base64.b64encode(inst.icon_path.read_bytes()).decode()
    return "Grass"


def write_profile(inst: Instance, progress: Progress = net.NULL) -> None:
    version = mojang.install(inst.version_id, progress)
    jv = Path(inst.java_path) if inst.java_path else java.ensure_java(java.required_major(version), progress)
    ram = launch.instance_ram(inst)
    jvm = [f"-Xms{min(ram, 2048)}M", f"-Xmx{ram}M"] + launch.GC_FLAGS
    if inst.jvm_args.strip():
        jvm.append(inst.jvm_args.strip())
    pf = paths.META / "launcher_profiles.json"
    data = paths.read_json(pf, {}) or {}
    profiles = data.setdefault("profiles", {})
    # profils laissés par les installeurs Forge/NeoForge : ils pointent vers meta/, pas vers une instance
    for k in [k for k, v in profiles.items()
              if not k.startswith("roxycraft-") and v.get("name", "").lower() in ("forge", "neoforge")]:
        del profiles[k]
    key = f"roxycraft-{inst.id}"
    old = profiles.get(key, {})
    profiles[key] = {
        **old,
        "name": inst.name,
        "type": "custom",
        "created": old.get("created", _now()),
        "lastUsed": _now(),            # le plus récent est présélectionné par le launcher officiel
        "lastVersionId": inst.version_id,
        "gameDir": str(inst.game_dir),
        "javaDir": str(jv),
        "javaArgs": " ".join(jvm),
        "icon": _icon(inst),
    }
    data.setdefault("version", 3)
    paths.write_json(pf, data)


def other_launcher_running() -> str | None:
    """Le launcher officiel n'accepte qu'une copie ouverte : renvoie le dossier d'une autre copie lancée."""
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            args = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        if not args or not args[0].endswith(b"minecraft-launcher") or b"--type=zygote" in args:
            continue
        if b"--workDir" in args:
            i = args.index(b"--workDir")
            work = args[i + 1].decode(errors="replace") if i + 1 < len(args) else ""
        else:
            work = str(Path.home() / ".minecraft")
        if Path(work).resolve() != paths.META.resolve():
            return work
    return None


def start(inst: Instance, progress: Progress = net.NULL) -> None:
    other = other_launcher_running()
    if other:
        who = "de CurseForge" if "curseforge" in other.lower() else "officiel"
        raise RuntimeError(f"Le launcher Minecraft {who} est déjà ouvert, et il n'en accepte qu'un à la fois.\n"
                           "Ferme-le (et le jeu s'il tourne), puis clique à nouveau sur JOUER.")
    exe = find_launcher()
    if not exe:
        raise RuntimeError("Le launcher officiel de Minecraft n'est pas installé.\n"
                           "Sur Arch : yay -S minecraft-launcher")
    progress.status("Préparation du jeu pour le launcher officiel")
    write_profile(inst, progress)
    progress.status("Ouverture du launcher officiel")
    subprocess.Popen([exe, "--workDir", str(paths.META)], stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
