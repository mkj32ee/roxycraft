"""Téléchargements : client HTTP partagé, vérification SHA-1, téléchargements parallèles."""

from __future__ import annotations

import hashlib
import os
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.parse import unquote, urlparse

import httpx

from . import __version__

USER_AGENT = f"RoxyCraft-Launcher/{__version__} (+https://github.com)"
WORKERS = 16

client = httpx.Client(
    follow_redirects=True,
    timeout=httpx.Timeout(30.0, read=120.0),
    headers={"User-Agent": USER_AGENT},
    limits=httpx.Limits(max_connections=WORKERS * 2, max_keepalive_connections=WORKERS * 2),
)


class Cancelled(Exception):
    pass


class Progress:
    """Rapporteur de progression ; l'interface branche ses propres callbacks."""

    def __init__(self, on_status: Callable[[str], None] | None = None,
                 on_progress: Callable[[int, int], None] | None = None,
                 on_log: Callable[[str], None] | None = None):
        self._status = on_status or (lambda s: None)
        self._progress = on_progress or (lambda d, t: None)
        self._log = on_log or (lambda s: None)
        self.cancel_event = threading.Event()

    def status(self, text: str) -> None:
        self._status(text)
        self._log(text)

    def progress(self, done: int, total: int) -> None:
        self._progress(done, total)

    def log(self, text: str) -> None:
        self._log(text)

    def check(self) -> None:
        if self.cancel_event.is_set():
            raise Cancelled()


NULL = Progress()


def get_json(url: str, **kw):
    r = client.get(url, **kw)
    r.raise_for_status()
    return r.json()


def sha1_file(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class Download:
    url: str
    dest: Path
    sha1: str | None = None
    size: int | None = None


def is_present(d: Download, verify: bool = False) -> bool:
    """Vérification rapide (taille) par défaut ; SHA-1 complet seulement si demandé."""
    try:
        st = d.dest.stat()
    except OSError:
        return False
    if d.size is not None and st.st_size != d.size:
        return False
    if verify and d.sha1:
        return sha1_file(d.dest) == d.sha1
    return st.st_size > 0 or d.size == 0


def fetch(d: Download, progress: Progress = NULL) -> Path:
    d.dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = d.dest.with_name(d.dest.name + f".part{threading.get_ident()}")
    last_err: Exception | None = None
    for _attempt in range(3):
        progress.check()
        try:
            h = hashlib.sha1()
            with client.stream("GET", d.url) as r:
                r.raise_for_status()
                with open(tmp, "wb") as f:
                    for chunk in r.iter_bytes(1 << 16):
                        f.write(chunk)
                        h.update(chunk)
            if d.sha1 and h.hexdigest() != d.sha1:
                raise IOError(f"Somme SHA-1 incorrecte pour {d.url}")
            os.replace(tmp, d.dest)
            return d.dest
        except (httpx.HTTPError, IOError) as e:
            last_err = e
            if isinstance(e, httpx.HTTPStatusError) and e.response.status_code in (401, 403, 404):
                break
        finally:
            tmp.unlink(missing_ok=True)
    raise IOError(f"Échec du téléchargement : {d.url} ({last_err})")


def fetch_many(items: list[Download], progress: Progress = NULL, label: str = "Téléchargement",
               verify: bool = False) -> list[tuple[Download, Exception]]:
    """Télécharge en parallèle ce qui manque. Renvoie la liste des échecs."""
    seen: set[Path] = set()
    todo = []
    for d in items:
        if d.dest in seen:
            continue
        seen.add(d.dest)
        if not is_present(d, verify):
            todo.append(d)
    if not todo:
        return []
    total = len(todo)
    progress.status(f"{label} ({total} fichiers)")
    progress.progress(0, total)
    errors: list[tuple[Download, Exception]] = []
    done = 0
    with ThreadPoolExecutor(WORKERS) as pool:
        futures = {pool.submit(fetch, d, progress): d for d in todo}
        for fut in as_completed(futures):
            try:
                fut.result()
            except Cancelled:
                for f in futures:
                    f.cancel()
                raise
            except Exception as e:  # noqa: BLE001 — on collecte toutes les erreurs
                errors.append((futures[fut], e))
            done += 1
            progress.progress(done, total)
    return errors


def resolve_redirect(url: str) -> tuple[str, str]:
    """Suit les redirections sans télécharger. Renvoie (url finale, nom de fichier)."""
    for _ in range(6):
        with client.stream("GET", url, follow_redirects=False) as r:  # corps jamais lu
            if r.is_redirect:
                url = str(r.next_request.url) if r.next_request else r.headers["location"]
                continue
            r.raise_for_status()
            break
    return url, unquote(Path(urlparse(url).path).name)
