"""Versions Minecraft : manifeste Mojang, fichiers JSON de version, bibliothèques, assets, natives."""

from __future__ import annotations

import platform
import shutil
import time
import zipfile
from pathlib import Path

from . import net, paths
from .net import Download, Progress

MANIFEST_URL = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
LIBRARIES_URL = "https://libraries.minecraft.net/"
RESOURCES_URL = "https://resources.download.minecraft.net/"

OS_NAME = {"Linux": "linux", "Darwin": "osx", "Windows": "windows"}.get(platform.system(), "linux")
ARCH = "x86" if platform.machine() in ("i386", "i686") else "x64"
IS_ARM = platform.machine() in ("aarch64", "arm64")

# ---------------------------------------------------------------- manifeste


def version_manifest(max_age: float = 3600) -> dict:
    cache = paths.META / "version_manifest_v2.json"
    try:
        if not cache.exists() or time.time() - cache.stat().st_mtime > max_age:
            data = net.get_json(MANIFEST_URL)
            paths.write_json(cache, data)
            return data
    except Exception:  # hors-ligne : on se rabat sur le cache
        if not cache.exists():
            raise
    return paths.read_json(cache)


def release_versions(include_snapshots: bool = False) -> list[str]:
    return [v["id"] for v in version_manifest()["versions"]
            if v["type"] == "release" or (include_snapshots and v["type"] == "snapshot")]


# ---------------------------------------------------------------- JSON de version


def version_json_path(vid: str) -> Path:
    return paths.VERSIONS / vid / f"{vid}.json"


def ensure_version_json(vid: str) -> dict:
    path = version_json_path(vid)
    data = paths.read_json(path)
    if data:
        return data
    entry = next((v for v in version_manifest(max_age=0 if not path.exists() else 3600)["versions"]
                  if v["id"] == vid), None)
    if entry is None:
        raise ValueError(f"Version Minecraft inconnue : {vid}")
    net.fetch(Download(entry["url"], path, entry.get("sha1")))
    return paths.read_json(path)


def _lib_key(lib: dict) -> str:
    parts = lib["name"].split(":")
    key = parts[0] + ":" + parts[1]
    if len(parts) > 3:  # classificateur (ex. natives-linux)
        key += ":" + parts[3]
    return key


def resolve(vid: str) -> dict:
    """Charge une version en fusionnant la chaîne inheritsFrom (Forge/Fabric → vanilla)."""
    data = ensure_version_json(vid)
    parent_id = data.get("inheritsFrom")
    if not parent_id:
        data = dict(data)
        data["_chain"] = [vid]
        return data
    parent = resolve(parent_id)
    merged = dict(parent)
    for k, v in data.items():
        if k in ("libraries", "arguments", "inheritsFrom"):
            continue
        merged[k] = v
    # bibliothèques : celles de l'enfant priment, puis celles du parent non redéfinies
    child_libs = data.get("libraries", [])
    keys = {_lib_key(l) for l in child_libs}
    merged["libraries"] = child_libs + [l for l in parent.get("libraries", []) if _lib_key(l) not in keys]
    if "arguments" in data or "arguments" in parent:
        pa, ca = parent.get("arguments", {}), data.get("arguments", {})
        merged["arguments"] = {
            "game": pa.get("game", []) + ca.get("game", []),
            "jvm": pa.get("jvm", []) + ca.get("jvm", []),
        }
    merged["_chain"] = [vid] + parent["_chain"]
    merged["id"] = vid
    return merged


# ---------------------------------------------------------------- règles


def rules_allow(rules: list | None, features: dict | None = None) -> bool:
    if not rules:
        return True
    features = features or {}
    allowed = False
    for rule in rules:
        ok = True
        os_rule = rule.get("os")
        if os_rule:
            if "name" in os_rule and os_rule["name"] != OS_NAME:
                ok = False
            if "arch" in os_rule and os_rule["arch"] != ARCH:
                ok = False
        for feat, val in rule.get("features", {}).items():
            if bool(features.get(feat)) != val:
                ok = False
        if ok:
            allowed = rule["action"] == "allow"
    return allowed


# ---------------------------------------------------------------- bibliothèques


def maven_path(name: str) -> str:
    """group:artifact:version[:classifier][@ext] → chemin relatif maven."""
    ext = "jar"
    if "@" in name:
        name, ext = name.split("@", 1)
    parts = name.split(":")
    group, artifact, version = parts[0], parts[1], parts[2]
    classifier = f"-{parts[3]}" if len(parts) > 3 else ""
    return f"{group.replace('.', '/')}/{artifact}/{version}/{artifact}-{version}{classifier}.{ext}"


def _native_classifier(lib: dict) -> str | None:
    natives = lib.get("natives")
    if not natives or OS_NAME not in natives:
        return None
    return natives[OS_NAME].replace("${arch}", "32" if ARCH == "x86" else "64")


def library_files(version: dict) -> tuple[list[Download], list[Path], list[Path]]:
    """Renvoie (téléchargements, classpath, jars de natives à extraire)."""
    downloads: list[Download] = []
    classpath: list[Path] = []
    natives: list[Path] = []
    seen_cp: set[Path] = set()
    for lib in version.get("libraries", []):
        if not rules_allow(lib.get("rules")):
            continue
        dl = lib.get("downloads", {})
        art = dl.get("artifact")
        name = lib["name"]
        is_native_jar = ":natives-" in name
        if art is not None or "downloads" not in lib:
            if art and art.get("url"):
                path = paths.LIBRARIES / art.get("path", maven_path(name))
                downloads.append(Download(art["url"], path, art.get("sha1"), art.get("size")))
            elif art is not None:  # url vide : fichier généré par l'installeur (Forge)
                path = paths.LIBRARIES / art.get("path", maven_path(name))
            else:  # format ancien : name + url de dépôt maven
                rel = maven_path(name)
                path = paths.LIBRARIES / rel
                base = lib.get("url") or LIBRARIES_URL
                if not base.endswith("/"):
                    base += "/"
                downloads.append(Download(base + rel, path, lib.get("sha1"), lib.get("size")))
            if is_native_jar:  # format 1.19+ : LWJGL extrait lui-même ses natives depuis le classpath
                natives.append(path)
            if path not in seen_cp:
                seen_cp.add(path)
                classpath.append(path)
        classifier = _native_classifier(lib)
        if classifier:
            nat = dl.get("classifiers", {}).get(classifier)
            if nat:
                path = paths.LIBRARIES / nat["path"]
                downloads.append(Download(nat["url"], path, nat.get("sha1"), nat.get("size")))
            else:
                rel = maven_path(f"{name}:{classifier}")
                path = paths.LIBRARIES / rel
                downloads.append(Download((lib.get("url") or LIBRARIES_URL) + rel, path))
            natives.append(path)
    return downloads, classpath, natives


def client_jar(version: dict) -> Path:
    """Le jar du jeu porte le nom de la version lancée (comme le launcher officiel)."""
    vid = version["id"]
    return paths.VERSIONS / vid / f"{vid}.jar"


def ensure_client_jar(version: dict) -> Path:
    """Copie le jar vanilla (déjà téléchargé par install) sous le nom de la version lancée."""
    target = client_jar(version)
    if target.exists():
        return target
    base_id = version["_chain"][-1]
    base = paths.VERSIONS / base_id / f"{base_id}.jar"
    if base != target:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(base, target)
    return target


def extract_natives(version: dict, native_jars: list[Path]) -> Path:
    out = paths.NATIVES / version["id"]
    marker = out / ".ok"
    if marker.exists():
        return out
    out.mkdir(parents=True, exist_ok=True)
    for jar in native_jars:
        if not jar.exists():
            continue
        with zipfile.ZipFile(jar) as z:
            for info in z.infolist():
                n = info.filename
                if n.startswith("META-INF") or info.is_dir():
                    continue
                if not n.endswith((".so", ".dylib", ".dll", ".jnilib")):
                    continue
                dest = paths.safe_join(out, Path(n).name)
                with z.open(info) as src, open(dest, "wb") as dst:
                    shutil.copyfileobj(src, dst)
    marker.touch()
    return out


# ---------------------------------------------------------------- assets


def asset_files(version: dict) -> tuple[dict, list[Download]]:
    ai = version.get("assetIndex")
    if not ai:
        return {}, []
    index_path = paths.ASSETS / "indexes" / f"{ai['id']}.json"
    d = Download(ai["url"], index_path, ai.get("sha1"), ai.get("size"))
    if not net.is_present(d):
        net.fetch(d)
    index = paths.read_json(index_path)
    downloads = []
    for obj in index.get("objects", {}).values():
        h = obj["hash"]
        downloads.append(Download(f"{RESOURCES_URL}{h[:2]}/{h}", paths.ASSETS / "objects" / h[:2] / h, h, obj["size"]))
    return index, downloads


def legacy_assets(version: dict, index: dict, game_dir: Path) -> Path:
    """Très vieilles versions (< 1.7.10) : assets copiés sous leur vrai nom."""
    ai_id = version["assetIndex"]["id"]
    if index.get("map_to_resources"):
        target = game_dir / "resources"
    elif index.get("virtual"):
        target = paths.ASSETS / "virtual" / ai_id
    else:
        return paths.ASSETS
    for name, obj in index.get("objects", {}).items():
        dest = paths.safe_join(target, name)
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            h = obj["hash"]
            shutil.copyfile(paths.ASSETS / "objects" / h[:2] / h, dest)
    return target


def logging_config(version: dict) -> tuple[str | None, Download | None]:
    cfg = version.get("logging", {}).get("client")
    if not cfg:
        return None, None
    f = cfg["file"]
    d = Download(f["url"], paths.ASSETS / "log_configs" / f["id"], f.get("sha1"), f.get("size"))
    return cfg["argument"].replace("${path}", str(d.dest)), d


# ---------------------------------------------------------------- installation complète


def install(vid: str, progress: Progress = net.NULL, verify: bool = False) -> dict:
    """Vérifie/télécharge tout ce qu'il faut pour lancer `vid`. Renvoie la version fusionnée."""
    progress.status(f"Préparation de Minecraft {vid}")
    version = resolve(vid)
    libs, _, _ = library_files(version)
    _, assets = asset_files(version)
    _, log_dl = logging_config(version)
    items = libs + assets + ([log_dl] if log_dl else [])
    client = version.get("downloads", {}).get("client")
    base_id = version["_chain"][-1]
    if client:
        items.append(Download(client["url"], paths.VERSIONS / base_id / f"{base_id}.jar",
                              client.get("sha1"), client.get("size")))
    errors = net.fetch_many(items, progress, "Téléchargement de Minecraft", verify=verify)
    if errors:
        raise IOError(f"{len(errors)} fichier(s) n'ont pas pu être téléchargés, ex. : {errors[0][1]}")
    ensure_client_jar(version)
    return version
