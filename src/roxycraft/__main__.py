"""Point d'entrée : `roxycraft` ouvre l'interface ; quelques commandes texte en plus.

  roxycraft                         ouvre le launcher
  roxycraft list                    liste les instances
  roxycraft play <instance>         lance une instance avec le compte sélectionné
  roxycraft add <lien|fichier>      ajoute un modpack (lien CurseForge/Modrinth, .zip ou .mrpack)
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def _cli_progress():
    from .net import Progress

    def status(t):
        print(f"\n» {t}", flush=True)

    def prog(d, t):
        if t:
            print(f"\r  {d}/{t}", end="", flush=True)

    return Progress(status, prog)


def _find(name: str):
    from . import instances
    for i in instances.all_instances():
        if name.lower() in (i.id.lower(), i.name.lower()):
            return i
    sys.exit(f"Instance introuvable : {name}")


def main() -> None:
    args = sys.argv[1:]
    if not args or args[0].endswith((".zip", ".mrpack")):
        from .ui.app import run
        sys.exit(run())
    cmd = args[0]
    if cmd == "list":
        from . import instances
        for i in instances.all_instances():
            print(f"{i.id:30} {i.name:30} {i.describe()}{'' if i.ready else '  (installation incomplète)'}")
    elif cmd == "play" and len(args) >= 2:
        from . import auth, launch
        inst = _find(args[1])
        acc = auth.selected_account()
        if not acc:
            sys.exit("Aucun compte : ajoute-en un dans le launcher.")
        if acc.kind == "official":
            from . import official
            official.start(inst, _cli_progress())
            print("\nLauncher officiel ouvert : clique sur « Jouer ».")
            return
        acc = auth.ensure_fresh(acc)
        command, env, cwd = launch.build(inst, acc, _cli_progress())
        print("\n" + launch.redact(command, acc))
        sys.exit(subprocess.call(command, env=env, cwd=cwd))
    elif cmd == "add" and len(args) >= 2:
        from . import modpacks
        target = args[1]
        p = _cli_progress()
        if Path(target).exists():
            inst = modpacks.install_pack(Path(target), p)
        else:
            proj = modpacks.cf_project(target)
            files = proj["files"]
            if len(args) >= 3:
                files = [f for f in files if args[2] in f["name"]]
            inst = modpacks.install_curseforge(proj, files[0], p)
        print(f"\nInstance prête : {inst.name} ({inst.describe()})")
        for m in inst.source.get("missing", []):
            print("  manquant :", m)
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
