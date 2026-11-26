"""Construction de la ligne de commande du jeu."""

from __future__ import annotations

import os
import re
import shlex
import shutil
from pathlib import Path

from . import __version__, java, mojang, net, paths, settings
from .auth import Account
from .instances import Instance
from .net import Progress

# Réglages du ramasse-miettes G1 (« flags d'Aikar ») : moins de saccades sur les gros modpacks.
GC_FLAGS = [
    "-XX:+UseG1GC", "-XX:+ParallelRefProcEnabled", "-XX:MaxGCPauseMillis=200",
    "-XX:+UnlockExperimentalVMOptions", "-XX:+DisableExplicitGC", "-XX:G1NewSizePercent=30",
    "-XX:G1MaxNewSizePercent=40", "-XX:G1HeapRegionSize=8M", "-XX:G1ReservePercent=20",
    "-XX:G1HeapWastePercent=5", "-XX:G1MixedGCCountTarget=4", "-XX:InitiatingHeapOccupancyPercent=15",
    "-XX:G1MixedGCLiveThresholdPercent=90", "-XX:G1RSetUpdatingPauseTimePercent=5",
    "-XX:SurvivorRatio=32", "-XX:+PerfDisableSharedMem", "-XX:MaxTenuringThreshold=1",
]

_VAR = re.compile(r"\$\{([^}]+)\}")


def instance_ram(inst: Instance) -> int:
    if inst.ram_mb:
        return inst.ram_mb
    return settings.get("ram_mb") if inst.loader != "vanilla" else settings.get("vanilla_ram_mb")


def _expand(args: list, features: dict) -> list[str]:
    out: list[str] = []
    for a in args:
        if isinstance(a, str):
            out.append(a)
        elif mojang.rules_allow(a.get("rules"), features):
            v = a["value"]
            out.extend([v] if isinstance(v, str) else v)
    return out


def _subst(arg: str, vars: dict) -> str:
    return _VAR.sub(lambda m: str(vars.get(m.group(1), m.group(0))), arg)


def build(inst: Instance, account: Account, progress: Progress = net.NULL,
          server: str | None = None) -> tuple[list[str], dict, Path]:
    """Prépare tout (téléchargements manquants inclus) et renvoie (commande, env, dossier de travail)."""
    if not inst.version_id:
        raise RuntimeError("Instance pas encore installée.")
    version = mojang.install(inst.version_id, progress)
    _, classpath, native_jars = mojang.library_files(version)
    natives_dir = mojang.extract_natives(version, native_jars)
    index, _ = mojang.asset_files(version)
    gd = inst.game_dir
    gd.mkdir(parents=True, exist_ok=True)
    assets_root = mojang.legacy_assets(version, index, gd) if index else paths.ASSETS
    jar = mojang.ensure_client_jar(version)
    cp = [str(p) for p in classpath if p.exists()] + [str(jar)]

    jv = Path(inst.java_path) if inst.java_path else java.ensure_java(java.required_major(version), progress)
    s = settings.load()
    vars = {
        "auth_player_name": account.name,
        "version_name": version["id"],
        "game_directory": str(gd),
        "assets_root": str(paths.ASSETS),
        "game_assets": str(assets_root),
        "assets_index_name": version.get("assetIndex", {}).get("id", "legacy"),
        "auth_uuid": account.uuid.replace("-", ""),
        "auth_access_token": account.access_token,
        "auth_session": f"token:{account.access_token}:{account.uuid.replace('-', '')}",
        "auth_xuid": account.xuid or "0",
        "clientid": "",
        "user_type": "msa" if account.kind == "msa" else "legacy",
        "user_properties": "{}",
        "version_type": "RoxyCraft",
        "natives_directory": str(natives_dir),
        "library_directory": str(paths.LIBRARIES),
        "classpath": os.pathsep.join(cp),
        "classpath_separator": os.pathsep,
        "launcher_name": "RoxyCraft",
        "launcher_version": __version__,
        "resolution_width": s["width"],
        "resolution_height": s["height"],
    }
    features = {"has_custom_resolution": True}

    ram = instance_ram(inst)
    jvm = [f"-Xms{min(ram, 2048)}M", f"-Xmx{ram}M"] + GC_FLAGS
    if "arguments" in version and version["arguments"].get("jvm"):
        jvm += _expand(version["arguments"]["jvm"], features)
    else:  # anciennes versions
        jvm += ["-Djava.library.path=${natives_directory}", "-cp", "${classpath}"]
    log_arg, _ = mojang.logging_config(version)
    if log_arg:
        jvm.append(log_arg)
    if inst.jvm_args.strip():
        jvm += shlex.split(inst.jvm_args)

    if "arguments" in version and version["arguments"].get("game"):
        game = _expand(version["arguments"]["game"], features)
    else:
        game = shlex.split(version.get("minecraftArguments", ""))
        game += ["--width", "${resolution_width}", "--height", "${resolution_height}"]
    server = server or inst.auto_server.strip()
    if server:
        if "quickPlayMultiplayer" in str(version.get("arguments", {})):  # 1.20+
            game += ["--quickPlayMultiplayer", server]
        else:
            host, _, port = server.partition(":")
            game += ["--server", host, "--port", port or "25565"]

    cmd = [str(jv)] + [_subst(a, vars) for a in jvm] + [version["mainClass"]] + [_subst(a, vars) for a in game]
    if s.get("use_gamemode") and shutil.which("gamemoderun"):
        cmd = ["gamemoderun"] + cmd

    env = dict(os.environ)
    # cache de shaders de la carte graphique plus grand et jamais vidé : moins de saccades avec les shaders
    env.setdefault("__GL_SHADER_DISK_CACHE", "1")
    env.setdefault("__GL_SHADER_DISK_CACHE_SIZE", str(10 * 1024 ** 3))
    env.setdefault("__GL_SHADER_DISK_CACHE_SKIP_CLEANUP", "1")
    env.setdefault("MESA_SHADER_CACHE_MAX_SIZE", "10G")
    env.pop("JAVA_TOOL_OPTIONS", None)
    env.pop("_JAVA_OPTIONS", None)
    return cmd, env, gd


def redact(cmd: list[str], account: Account) -> str:
    """Commande affichable dans le journal sans le jeton de connexion."""
    txt = shlex.join(cmd)
    if account.access_token and account.access_token != "0":
        txt = txt.replace(account.access_token, "<jeton>")
    return txt
