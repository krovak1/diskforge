"""Spouštění úloh na pozadí (QThread) s průběhem, protokolem a zrušením."""
from PyQt6.QtCore import QThread, pyqtSignal

from .i18n import tr
from .images import Cancelled


class Ctl:
    """Rozhraní, které úlohy dostávají (viz tasks.py)."""

    def __init__(self, job):
        self.job = job

    def progress(self, frac, text=""):
        self.job.progress.emit(frac, text)

    def log(self, text):
        self.job.line.emit(str(text))

    def step(self, n):
        self.job.step.emit(int(n))

    def cancelled(self):
        return self.job._cancel


class Job(QThread):
    progress = pyqtSignal(object, str)      # podíl 0–1 nebo None, text
    line = pyqtSignal(str)
    step = pyqtSignal(int)
    done = pyqtSignal(bool, str, object)    # úspěch, zpráva, výsledek (dict)

    def __init__(self, kind, title, fn, *args, **kwargs):
        super().__init__()
        self.kind, self.title = kind, title
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            res = self.fn(Ctl(self), *self.args, **self.kwargs) or {}
            self.done.emit(True, res.get("message", tr('Hotovo.')), res)
        except Cancelled:
            self.done.emit(False, tr('Zrušeno.'), {"cancelled": True})
        except Exception as e:  # noqa: BLE001 - chyby ukážeme uživateli, nic nespadne
            self.done.emit(False, str(e) or e.__class__.__name__, {"error": True})
