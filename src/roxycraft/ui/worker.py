"""Tâches en arrière-plan : l'interface ne gèle jamais pendant un téléchargement.

Les signaux publics sont toujours émis dans le thread de l'interface : le thread de travail passe
par un relais (_relay) connecté à un slot du Job, ce qui force une connexion en file d'attente.
"""

from __future__ import annotations

import threading
import traceback

from PySide6.QtCore import QObject, Signal, Slot

from ..net import Cancelled, Progress

_alive: set["Job"] = set()   # garde une référence tant que la tâche tourne


class Job(QObject):
    status = Signal(str)
    progress = Signal(int, int)
    log = Signal(str)
    done = Signal(object)
    failed = Signal(str)
    _relay = Signal(str, object)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn
        self._relay.connect(self._on_relay)
        self.p = Progress(lambda t: self._relay.emit("status", (t,)),
                          lambda d, t: self._relay.emit("progress", (d, t)),
                          lambda t: self._relay.emit("log", (t,)))

    @Slot(str, object)
    def _on_relay(self, name: str, args: tuple) -> None:
        getattr(self, name).emit(*args)
        if name in ("done", "failed"):
            _alive.discard(self)

    def start(self) -> "Job":
        _alive.add(self)
        threading.Thread(target=self._run, daemon=True).start()
        return self

    def cancel(self) -> None:
        self.p.cancel_event.set()

    def _run(self) -> None:
        try:
            result = self.fn(self.p)
        except Cancelled:
            self._relay.emit("failed", ("Annulé.",))
        except Exception as e:  # noqa: BLE001
            self._relay.emit("log", (traceback.format_exc(),))
            self._relay.emit("failed", (str(e) or e.__class__.__name__,))
        else:
            self._relay.emit("done", (result,))


def run(fn, on_done=None, on_fail=None) -> Job:
    """Petite tâche (recherche, liste de versions…) : fn() sans argument."""
    job = Job(lambda _p: fn())
    if on_done:
        job.done.connect(on_done)
    if on_fail:
        job.failed.connect(on_fail)
    return job.start()
