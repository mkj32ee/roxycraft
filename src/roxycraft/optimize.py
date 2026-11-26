"""Optimisation d'une instance : mods de performance et shaders légers, depuis Modrinth.

Règles de prudence :
  - on n'ajoute jamais un mod dont une variante est déjà là (ex. Embeddium si Rubidium ou Sodium est présent) ;
  - rien de la famille Sodium/Iris si OptiFine est installé (incompatibles) ;
  - après téléchargement, on lit l'identifiant réel du mod dans le jar : doublon → on ne le garde pas ;
  - tout ce qu'on ajoute est noté dans l'instance (extra_mods), pour pouvoir le retirer en un clic.
"""

from __future__ import annotations

import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from . import net, paths
from .instances import Instance
from .modpacks import _link_or_copy
from .net import Download, Progress

MODRINTH = "https://api.modrinth.com/v2"
CACHE = paths.CACHE / "modrinth"

SODIUM_FAMILY = {"sodium", "embeddium", "rubidium", "xenon", "magnesium"}
IRIS_FAMILY = {"iris", "oculus"}


@dataclass
class Candidate:
    slug: str
    name: str
    why: str
    family: set[str]                      # identifiants de mod équivalents (déjà là → on saute)
    loaders: set[str] = field(default_factory=lambda: {"fabric", "quilt", "forge", "neoforge"})
    needs_no_optifine: bool = False
    default: bool = True
    clashes: set[str] = field(default_factory=set)   # mods qui font déjà le même travail → on ne propose pas


MODS = [
    Candidate("sodium", "Sodium", "Nouveau moteur de rendu : souvent 2 à 3 fois plus de FPS.", SODIUM_FAMILY,
              {"fabric", "quilt", "neoforge"}, True),
    Candidate("embeddium", "Embeddium", "La version Forge de Sodium : bien plus de FPS.", SODIUM_FAMILY, {"forge"}, True),
    Candidate("iris", "Iris", "Les shaders, en gardant les performances de Sodium.", IRIS_FAMILY,
              {"fabric", "quilt", "neoforge"}, True),
    Candidate("oculus", "Oculus", "Les shaders sur Forge, compatibles Embeddium.", IRIS_FAMILY, {"forge"}, True),
    Candidate("lithium", "Lithium", "Accélère la logique du jeu (mobs, blocs, monde).", {"lithium", "canary", "radium"},
              {"fabric", "quilt", "neoforge"}),
    Candidate("ferrite-core", "FerriteCore", "Divise la mémoire utilisée par le jeu.", {"ferritecore"}),
    Candidate("entityculling", "Entity Culling", "Ne dessine pas les entités cachées derrière les murs.", {"entityculling"}),
    Candidate("immediatelyfast", "ImmediatelyFast", "Accélère l'affichage de l'interface, du texte et des entités.",
              {"immediatelyfast"}),
    Candidate("modernfix", "ModernFix", "Démarrage plus rapide et moins de mémoire, surtout avec beaucoup de mods.",
              {"modernfix"}),
    Candidate("moreculling", "More Culling", "Ne dessine pas les faces de blocs invisibles.", {"moreculling"},
              {"fabric", "quilt", "neoforge"}, False, False),
    Candidate("dynamic-fps", "Dynamic FPS", "Baisse les FPS quand la fenêtre n'est pas au premier plan (PC plus frais).",
              {"dynamic_fps", "dynamicfps"}),
    # Testé : fait planter DeceasedCraft (Forge 1.18.2) au chargement, en conflit avec ModernFix/Canary.
    Candidate("memoryleakfix", "Memory Leak Fix", "Corrige des fuites de mémoire de Minecraft.", {"memoryleakfix"},
              default=False, clashes={"modernfix", "canary", "radium"}),
]

SHADERS = [
    ("makeup-ultra-fast-shaders", "MakeUp Ultra Fast", "Le plus léger : de beaux effets en gardant un maximum de FPS."),
    ("complementary-reimagined", "Complementary Reimagined", "Le meilleur compromis beauté / fluidité."),
    ("photon-shader", "Photon", "Très joli, plus gourmand (une bonne carte graphique aide)."),
]


# ------------------------------------------------------------------ lecture des mods présents

_TOML_ID = re.compile(r'modId\s*=\s*"([^"]+)"')


def _toml_mod_ids(text: str) -> set[str]:
    """Identifiants déclarés dans les sections [[mods]] (pas ceux des [[dependencies]])."""
    import tomllib
    try:
        return {m["modId"] for m in tomllib.loads(text).get("mods", []) if "modId" in m}
    except (tomllib.TOMLDecodeError, TypeError):
        ids: set[str] = set()
        in_mods = False
        for line in text.splitlines():
            t = line.strip()
            if t.startswith("[["):
                in_mods = t.startswith("[[mods]]")
            elif in_mods:
                ids.update(_TOML_ID.findall(t))
        return ids


def jar_mod_ids(jar: Path) -> set[str]:
    ids: set[str] = set()
    try:
        with zipfile.ZipFile(jar) as z:
            names = set(z.namelist())
            if "fabric.mod.json" in names:
                ids.add(json.loads(z.read("fabric.mod.json").decode(errors="replace"), strict=False)["id"])
            if "quilt.mod.json" in names:
                ids.add(json.loads(z.read("quilt.mod.json"))["quilt_loader"]["id"])
            for toml in ("META-INF/mods.toml", "META-INF/neoforge.mods.toml"):
                if toml in names:
                    ids.update(_toml_mod_ids(z.read(toml).decode(errors="replace")))
    except (zipfile.BadZipFile, KeyError, ValueError, OSError):
        pass
    if "optifine" in jar.name.lower():
        ids.add("optifine")
    return {i.lower() for i in ids}


def installed_ids(inst: Instance) -> dict[str, Path]:
    out: dict[str, Path] = {}
    mods = inst.game_dir / "mods"
    if mods.exists():
        for jar in mods.glob("*.jar"):
            for mid in jar_mod_ids(jar):
                out.setdefault(mid, jar)
    return out


# ------------------------------------------------------------------ Modrinth


def _loaders_for(inst: Instance) -> list[str]:
    return {"quilt": ["quilt", "fabric"]}.get(inst.loader, [inst.loader])


def best_version(slug: str, loaders: list[str], mc: str) -> dict | None:
    params = {"game_versions": json.dumps([mc])}
    if loaders:
        params["loaders"] = json.dumps(loaders)
    r = net.client.get(f"{MODRINTH}/project/{slug}/version", params=params)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    versions = r.json()
    if not versions:
        return None
    return next((v for v in versions if v.get("version_type") == "release"), versions[0])


def best_shader_version(slug: str, mc: str) -> tuple[dict | None, bool]:
    """(version, faite pour cette version de Minecraft ?). À défaut, la plus récente pour Iris."""
    exact = best_version(slug, ["iris"], mc) or best_version(slug, [], mc)
    if exact:
        return exact, True
    latest = net.get_json(f"{MODRINTH}/project/{slug}/version", params={"loaders": json.dumps(["iris"])})
    return (latest[0] if latest else None), False


def _primary(version: dict) -> dict:
    return next((f for f in version["files"] if f.get("primary")), version["files"][0])


def _fetch(file: dict, progress: Progress) -> Path:
    sha1 = file.get("hashes", {}).get("sha1")
    dest = CACHE / (sha1 or file["filename"])
    d = Download(file["url"], dest, sha1, file.get("size"))
    if not net.is_present(d):
        net.fetch(d, progress)
    return dest


# ------------------------------------------------------------------ plan


@dataclass
class PlanItem:
    kind: str               # mod | shader
    slug: str
    name: str
    why: str
    state: str              # ok | present | conflict | unavailable
    note: str = ""
    default: bool = True
    version: dict | None = None


def plan(inst: Instance) -> list[PlanItem]:
    """Ce qu'on peut ajouter à cette instance, avec l'état de chaque proposition."""
    if inst.loader == "vanilla":
        raise ValueError("Une instance vanilla ne peut pas recevoir de mods : crée une version avec Fabric "
                         "(onglet « Version perso ») pour profiter des optimisations.")
    have = installed_ids(inst)
    optifine = "optifine" in have
    items: list[PlanItem] = []
    loaders = _loaders_for(inst)
    for c in MODS:
        if inst.loader not in c.loaders:
            continue
        present = c.family & set(have)
        if present:
            items.append(PlanItem("mod", c.slug, c.name, c.why, "present", "déjà inclus", False))
            continue
        clash = c.clashes & set(have)
        if clash:
            items.append(PlanItem("mod", c.slug, c.name, c.why, "present",
                                  f"inutile : {next(iter(clash))} s'en charge", False))
            continue
        if c.needs_no_optifine and optifine:
            items.append(PlanItem("mod", c.slug, c.name, c.why, "conflict", "incompatible avec OptiFine", False))
            continue
        v = best_version(c.slug, loaders, inst.mc_version)
        if not v:
            items.append(PlanItem("mod", c.slug, c.name, c.why, "unavailable",
                                  f"pas de version pour {inst.mc_version}", False))
            continue
        items.append(PlanItem("mod", c.slug, c.name, c.why, "ok", v.get("version_number", ""), c.default, v))
    shader_dir = inst.game_dir / "shaderpacks"
    existing = {p.name.lower() for p in shader_dir.glob("*")} if shader_dir.exists() else set()
    shaders_ok = bool(IRIS_FAMILY & set(have)) or any(i.slug in ("iris", "oculus") and i.state == "ok" for i in items)
    for slug, name, why in SHADERS:
        key = slug.split("-")[0]
        if any(key in n for n in existing):
            items.append(PlanItem("shader", slug, name, why, "present", "déjà inclus", False))
            continue
        if not shaders_ok:
            items.append(PlanItem("shader", slug, name, why, "conflict", "nécessite Iris ou Oculus", False))
            continue
        v, exact = best_shader_version(slug, inst.mc_version)
        if not v:
            items.append(PlanItem("shader", slug, name, why, "unavailable", "introuvable", False))
            continue
        note = v.get("version_number", "") if exact else f"pas prévu pour {inst.mc_version} : peut ne pas marcher"
        items.append(PlanItem("shader", slug, name, why, "ok", note,
                              exact and slug == "makeup-ultra-fast-shaders", v))
    return items


# ------------------------------------------------------------------ application


def apply(inst: Instance, chosen: list[PlanItem], progress: Progress = net.NULL) -> list[str]:
    """Installe la sélection. Renvoie un compte rendu lisible."""
    report: list[str] = []
    mods_dir = inst.game_dir / "mods"
    shader_dir = inst.game_dir / "shaderpacks"
    mods_dir.mkdir(parents=True, exist_ok=True)
    shader_dir.mkdir(parents=True, exist_ok=True)
    extra = set(inst.source.get("extra_mods", []))
    have = installed_ids(inst)
    loaders = _loaders_for(inst)
    queue = [c for c in chosen if c.version]
    seen: set[str] = set()
    total = len(queue)
    done = 0
    while queue:
        item = queue.pop(0)
        if item.slug in seen:
            continue
        seen.add(item.slug)
        progress.status(f"Optimisation : {item.name}")
        f = _primary(item.version)
        cached = _fetch(f, progress)
        if item.kind == "shader":
            target = shader_dir / f["filename"]
            _link_or_copy(cached, target)
            extra.add(f"shaderpacks/{f['filename']}")
            report.append(f"+ shader {item.name}")
        else:
            ids = jar_mod_ids(cached)
            dup = ids & set(have)
            if dup:
                report.append(f"= {item.name} déjà présent ({', '.join(sorted(dup))})")
            else:
                target = mods_dir / f["filename"]
                _link_or_copy(cached, target)
                for mid in ids:
                    have[mid] = target
                extra.add(f"mods/{f['filename']}")
                report.append(f"+ {item.name}")
                # dépendances obligatoires (ex. une bibliothèque commune)
                for dep in item.version.get("dependencies", []):
                    if dep.get("dependency_type") != "required" or not dep.get("project_id"):
                        continue
                    proj = net.get_json(f"{MODRINTH}/project/{dep['project_id']}")
                    if proj["slug"] in seen:
                        continue
                    v = best_version(proj["slug"], loaders, inst.mc_version)
                    if v:
                        queue.append(PlanItem("mod", proj["slug"], proj.get("title", proj["slug"]),
                                              "dépendance", "ok", version=v))
                        total += 1
        done += 1
        progress.progress(done, total)
    inst.source["extra_mods"] = sorted(extra)
    inst.save()
    return report


def remove_all(inst: Instance) -> int:
    """Retire tout ce que l'optimisation a ajouté."""
    n = 0
    for rel in inst.source.get("extra_mods", []):
        try:
            p = paths.safe_join(inst.game_dir, rel)
        except ValueError:
            continue
        if p.exists():
            p.unlink()
            n += 1
    inst.source["extra_mods"] = []
    inst.save()
    return n


def dedupe(inst: Instance) -> list[str]:
    """Après une mise à jour du modpack : retire nos ajouts que le pack fournit désormais lui-même."""
    extra = inst.source.get("extra_mods", [])
    if not extra:
        return []
    ours = {inst.game_dir / rel for rel in extra if rel.startswith("mods/")}
    pack_ids: set[str] = set()
    for jar in (inst.game_dir / "mods").glob("*.jar"):
        if jar not in ours:
            pack_ids |= jar_mod_ids(jar)
    removed = []
    for jar in ours:
        if jar.exists() and jar_mod_ids(jar) & pack_ids:
            jar.unlink()
            removed.append(jar.name)
    inst.source["extra_mods"] = [r for r in extra if Path(r).name not in removed]
    inst.save()
    return removed
