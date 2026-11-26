"""Modpacks CurseForge (.zip) et Modrinth (.mrpack) : recherche, import, mise à jour.

CurseForge n'offre pas d'API publique sans clé ; on utilise :
  - api.cfwidget.com pour lire la fiche d'un pack (id, versions, image) à partir de son lien,
  - le lien de téléchargement public du site (www.curseforge.com/api/v1/mods/<p>/files/<f>/download).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from . import instances, java, loaders, mojang, net, paths
from .instances import Instance
from .net import Download, Progress

CF_DOWNLOAD = "https://www.curseforge.com/api/v1/mods/{project}/files/{file}/download"
CF_WIDGET = "https://api.cfwidget.com"
MODRINTH = "https://api.modrinth.com/v2"
CF_CACHE = paths.CACHE / "curseforge"
MR_CACHE = paths.CACHE / "modrinth"

# dossiers gérés par le pack : leurs fichiers sont remplacés lors d'une mise à jour
MANAGED_DIRS = ("mods", "resourcepacks", "shaderpacks")


@dataclass
class PackFile:
    path: str | None          # chemin relatif dans l'instance (None = à deviner après téléchargement)
    url: str | None = None
    sha1: str | None = None
    size: int | None = None
    cf: tuple[int, int] | None = None   # (projectID, fileID)


@dataclass
class PackInfo:
    kind: str                 # curseforge | modrinth
    name: str
    version: str
    mc: str
    loader: str
    loader_version: str | None
    files: list[PackFile] = field(default_factory=list)
    overrides: list[str] = field(default_factory=list)   # préfixes dans le zip


# ================================================================ lecture d'un pack


def read_pack(archive: Path) -> PackInfo:
    with zipfile.ZipFile(archive) as z:
        names = set(z.namelist())
        if "modrinth.index.json" in names:
            return _read_mrpack(json.loads(z.read("modrinth.index.json")))
        if "manifest.json" in names:
            return _read_cf(json.loads(z.read("manifest.json")))
    raise ValueError("Ce fichier n'est pas un modpack reconnu (CurseForge .zip ou Modrinth .mrpack).")


def _read_cf(m: dict) -> PackInfo:
    mc = m["minecraft"]["version"]
    loader, lv = "vanilla", None
    mls = m["minecraft"].get("modLoaders", [])
    primary = next((l for l in mls if l.get("primary")), mls[0] if mls else None)
    if primary:
        loader, _, lv = primary["id"].partition("-")
        loader = {"forge": "forge", "neoforge": "neoforge", "fabric": "fabric", "quilt": "quilt"}.get(loader, loader)
        if loader == "neoforge" and lv.startswith("1.20.1-"):
            lv = lv.split("-", 1)[1]
    files = [PackFile(None, cf=(f["projectID"], f["fileID"]))
             for f in m.get("files", []) if f.get("required", True)]
    return PackInfo("curseforge", m.get("name") or "Modpack", str(m.get("version", "")), mc, loader, lv,
                    files, [m.get("overrides", "overrides")])


def _read_mrpack(idx: dict) -> PackInfo:
    deps = idx.get("dependencies", {})
    mc = deps["minecraft"]
    loader, lv = "vanilla", None
    for key, name in (("forge", "forge"), ("neoforge", "neoforge"), ("fabric-loader", "fabric"), ("quilt-loader", "quilt")):
        if key in deps:
            loader, lv = name, deps[key]
    files = []
    for f in idx.get("files", []):
        if f.get("env", {}).get("client") == "unsupported":
            continue
        files.append(PackFile(f["path"], f["downloads"][0], f.get("hashes", {}).get("sha1"), f.get("fileSize")))
    return PackInfo("modrinth", idx.get("name") or "Modpack", str(idx.get("versionId", "")), mc, loader, lv,
                    files, ["overrides", "client-overrides"])


# ================================================================ installation


def install_pack(archive: Path, progress: Progress = net.NULL, instance: Instance | None = None,
                 source: dict | None = None, name: str | None = None, icon_url: str | None = None) -> Instance:
    """Crée (ou met à jour si `instance` est donné) une instance à partir d'un fichier de modpack."""
    pack = read_pack(archive)
    updating = instance is not None
    if instance is None:
        instance = instances.create(name or pack.name, pack.mc, pack.loader, pack.loader_version, source)
    else:
        instance.mc_version, instance.loader, instance.loader_version = pack.mc, pack.loader, pack.loader_version
        if source:
            instance.source = source
    instance.ready = False
    instance.source.setdefault("type", pack.kind)
    instance.source["version_name"] = pack.version
    instance.save()
    if icon_url and not instance.icon_path.exists():
        try:
            net.fetch(Download(icon_url, instance.icon_path))
        except Exception:
            pass

    gd = instance.game_dir
    if updating:
        progress.status("Suppression des anciens fichiers du modpack")
        for rel in instance.managed_files:
            try:
                paths.safe_join(gd, rel).unlink(missing_ok=True)
            except (ValueError, OSError):
                pass
    managed: list[str] = []

    # 1. fichiers du pack (mods, resource packs...)
    failures = _download_pack_files(pack, gd, progress, managed)

    # 2. overrides (configs, scripts...) — on n'écrase pas les réglages du joueur
    progress.status("Copie des configurations du modpack")
    keep = {"options.txt", "servers.dat"} if updating else set()
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            for prefix in pack.overrides:
                if info.filename.startswith(prefix + "/"):
                    rel = info.filename[len(prefix) + 1:]
                    if not rel or rel in keep:
                        continue
                    dest = paths.safe_join(gd, rel)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(info) as src, open(dest, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    if PurePosixPath(rel).parts[0] in MANAGED_DIRS:
                        managed.append(rel)
    instance.managed_files = sorted(set(managed))
    instance.save()

    # 3. modloader + Minecraft + Java
    prepare(instance, progress)
    if updating:
        from . import optimize
        for name in optimize.dedupe(instance):
            progress.log(f"Optimisation retirée (désormais incluse dans le pack) : {name}")
    if failures:
        progress.log("Fichiers non téléchargés :\n" + "\n".join(failures))
        instance.source["missing"] = failures
    else:
        instance.source.pop("missing", None)
    instance.save()
    return instance


def prepare(instance: Instance, progress: Progress = net.NULL) -> None:
    """Installe le loader, Minecraft et Java pour une instance."""
    instance.version_id = loaders.install(instance.loader, instance.mc_version, instance.loader_version, progress)
    if instance.loader != "vanilla" and not instance.loader_version:
        instance.loader_version = _loader_version_from_id(instance.version_id)
    version = mojang.install(instance.version_id, progress)
    java.ensure_java(java.required_major(version), progress)
    instance.ready = True
    instance.save()


def _loader_version_from_id(vid: str) -> str | None:
    m = re.search(r"(?:forge|neoforge|loader)-([\w.+-]+?)(?:-\d+\.\d+(?:\.\d+)?)?$", vid)
    return m.group(1) if m else None


def _link_or_copy(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.unlink(missing_ok=True)
    try:
        os.link(src, dest)       # lien dur : pas de doublon sur le disque entre instances
    except OSError:
        shutil.copyfile(src, dest)


def _guess_folder(file: Path) -> str:
    """CurseForge ne dit pas (sans clé d'API) si un fichier est un mod, un resource pack ou un shader."""
    if file.suffix == ".jar":
        return "mods"
    try:
        with zipfile.ZipFile(file) as z:
            names = z.namelist()
    except zipfile.BadZipFile:
        return "mods"
    if any(n.startswith("shaders/") for n in names):
        return "shaderpacks"
    if "pack.mcmeta" in names:
        return "resourcepacks"
    return "mods"


def _download_pack_files(pack: PackInfo, gd: Path, progress: Progress, managed: list[str]) -> list[str]:
    total = len(pack.files)
    if not total:
        return []
    progress.status(f"Téléchargement des mods (0/{total})")
    progress.progress(0, total)
    failures: list[str] = []
    done = 0

    def one(pf: PackFile) -> str:
        progress.check()
        if pf.cf:
            pid, fid = pf.cf
            folder = CF_CACHE / str(fid)
            cached = next((p for p in folder.iterdir() if ".part" not in p.name), None) if folder.exists() else None
            if cached is None:
                url, fname = net.resolve_redirect(CF_DOWNLOAD.format(project=pid, file=fid))
                cached = folder / fname
                net.fetch(Download(url, cached), progress)
            rel = f"{_guess_folder(cached)}/{cached.name}"
        else:
            cached = MR_CACHE / (pf.sha1 or hashlib.sha1(pf.url.encode()).hexdigest())
            d = Download(pf.url, cached, pf.sha1, pf.size)
            if not net.is_present(d):
                net.fetch(d, progress)
            rel = pf.path
        _link_or_copy(cached, paths.safe_join(gd, rel))
        return rel

    with ThreadPoolExecutor(net.WORKERS) as pool:
        futures = {pool.submit(one, pf): pf for pf in pack.files}
        for fut in as_completed(futures):
            pf = futures[fut]
            try:
                managed.append(fut.result())
            except net.Cancelled:
                for f in futures:
                    f.cancel()
                raise
            except Exception as e:  # noqa: BLE001
                label = f"CurseForge projet {pf.cf[0]} fichier {pf.cf[1]}" if pf.cf else pf.path
                failures.append(f"{label} : {e}")
            done += 1
            progress.progress(done, total)
            if done % 10 == 0 or done == total:
                progress.status(f"Téléchargement des mods ({done}/{total})")
    return failures


# ================================================================ CurseForge (via cfwidget)


def cf_slug_from_input(text: str) -> str:
    text = text.strip()
    m = re.search(r"curseforge\.com/minecraft/modpacks/([\w-]+)", text)
    if m:
        return m.group(1)
    if text.isdigit():
        return text
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def cf_project(text: str) -> dict:
    """Fiche d'un modpack CurseForge : {id, title, summary, thumbnail, files: [...]} (plus récent d'abord)."""
    slug = cf_slug_from_input(text)
    url = f"{CF_WIDGET}/{slug}" if slug.isdigit() else f"{CF_WIDGET}/minecraft/modpacks/{slug}"
    for _ in range(10):
        r = net.client.get(url)
        if r.status_code == 202:   # cfwidget découvre le projet : il faut patienter
            time.sleep(2)
            continue
        if r.status_code == 404:
            raise ValueError(f"Modpack « {text} » introuvable sur CurseForge. Colle le lien de la page du modpack.")
        r.raise_for_status()
        data = r.json()
        if data.get("type") and data["type"] != "Modpacks":
            raise ValueError(f"« {data.get('title')} » n'est pas un modpack ({data['type']}).")
        data["files"] = sorted(data.get("files", []), key=lambda f: f["id"], reverse=True)
        return data
    raise TimeoutError("CurseForge (cfwidget) met trop de temps à répondre, réessaie dans une minute.")


def cf_download_pack(project_id: int, file_id: int, progress: Progress = net.NULL) -> Path:
    url, fname = net.resolve_redirect(CF_DOWNLOAD.format(project=project_id, file=file_id))
    dest = paths.CACHE / "packs" / f"cf-{file_id}-{fname}"
    if not dest.exists():
        progress.status(f"Téléchargement du modpack {fname}")
        net.fetch(Download(url, dest), progress)
    return dest


def install_curseforge(project: dict, file: dict, progress: Progress = net.NULL,
                       instance: Instance | None = None) -> Instance:
    archive = cf_download_pack(project["id"], file["id"], progress)
    src = {"type": "curseforge", "project": project["id"], "file": file["id"],
           "slug": project.get("urls", {}).get("curseforge", ""), "title": project.get("title")}
    return install_pack(archive, progress, instance, src, name=project.get("title"), icon_url=project.get("thumbnail"))


# ================================================================ Modrinth


def mr_search(query: str, limit: int = 30) -> list[dict]:
    params = {"query": query, "limit": limit, "facets": json.dumps([["project_type:modpack"]]),
              "index": "relevance" if query else "downloads"}
    return net.get_json(f"{MODRINTH}/search", params=params)["hits"]


def mr_versions(project_id: str) -> list[dict]:
    return net.get_json(f"{MODRINTH}/project/{project_id}/version")


def install_modrinth(project: dict, version: dict, progress: Progress = net.NULL,
                     instance: Instance | None = None) -> Instance:
    f = next((f for f in version["files"] if f.get("primary")), version["files"][0])
    dest = paths.CACHE / "packs" / f"mr-{version['id']}-{f['filename']}"
    d = Download(f["url"], dest, f.get("hashes", {}).get("sha1"), f.get("size"))
    if not net.is_present(d):
        progress.status(f"Téléchargement du modpack {f['filename']}")
        net.fetch(d, progress)
    pid = project.get("project_id") or project.get("id")
    src = {"type": "modrinth", "project": pid, "file": version["id"], "title": project.get("title")}
    return install_pack(dest, progress, instance, src, name=project.get("title"), icon_url=project.get("icon_url"))


# ================================================================ mises à jour


def check_update(instance: Instance) -> dict | None:
    """Renvoie {'label', 'install': callable(progress)} si une version plus récente existe."""
    src = instance.source or {}
    if src.get("type") == "curseforge" and src.get("project"):
        proj = cf_project(str(src["project"]))
        current = src.get("file")
        # jamais de changement de version de Minecraft : ça casserait les mondes
        same_mc = [f for f in proj["files"] if instance.mc_version in f.get("versions", [])]
        same_channel = [f for f in same_mc if f.get("type") == "release"] or same_mc
        # même famille de fichiers (ex. ne pas passer de « Beta_DH_Edition » à la version normale)
        stem = lambda n: re.sub(r"[\d.]+\.zip$|[-_\s]+$", "", n)
        cur_file = next((f for f in proj["files"] if f["id"] == current), None)
        if cur_file:
            same_channel = [f for f in same_mc if stem(f["name"]) == stem(cur_file["name"])] or same_channel
        latest = same_channel[0] if same_channel else None
        if latest and latest["id"] != current and latest["id"] > (current or 0):
            return {"label": latest.get("display") or latest["name"],
                    "install": lambda p: install_curseforge(proj, latest, p, instance)}
    if src.get("type") == "modrinth" and src.get("project"):
        versions = mr_versions(src["project"])
        versions = [v for v in versions if instance.mc_version in v.get("game_versions", [])]
        if versions and versions[0]["id"] != src.get("file"):
            latest = versions[0]
            proj = {"project_id": src["project"], "title": instance.name}
            return {"label": latest.get("name") or latest["version_number"],
                    "install": lambda p: install_modrinth(proj, latest, p, instance)}
    return None
