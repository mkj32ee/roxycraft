"""Paramètres globaux du launcher."""

from __future__ import annotations

import os
import shutil

from . import paths


def total_ram_mb() -> int:
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // (1024 * 1024)
    except (ValueError, OSError):
        return 8192


def _default_ram() -> int:
    # moitié de la RAM, entre 4 et 6 Go : assez pour un gros modpack sans étouffer le reste du PC
    return max(4096, min(6144, (total_ram_mb() // 2) // 512 * 512))


DEFAULTS = {
    "ram_mb": _default_ram(),
    "vanilla_ram_mb": 3072,
    # identifiant de l'application Azure « roxycraft » (public, pas un secret)
    "azure_client_id": "ce77c816-0124-4fd0-b7d5-3c2dd13f5464",
    "close_on_launch": False,
    "use_gamemode": bool(shutil.which("gamemoderun")),
    "width": 1280,
    "height": 720,
}


def load() -> dict:
    data = dict(DEFAULTS)
    data.update(paths.read_json(paths.SETTINGS_FILE, {}) or {})
    return data


def get(key: str):
    return load().get(key, DEFAULTS.get(key))


def set_many(values: dict) -> None:
    data = paths.read_json(paths.SETTINGS_FILE, {}) or {}
    data.update(values)
    paths.write_json(paths.SETTINGS_FILE, data)
