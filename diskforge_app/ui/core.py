"""Stav aplikace sdílený všemi stránkami: připojené obrazy, mechaniky, běžící úloha, protokol."""
import os
import shutil
import subprocess
import traceback

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, QTimer, pyqtSignal

from .. import drives as drv
from .. import mount
from ..config import cfg
from ..history import Catalog, OpLog
from ..i18n import tr
from ..jobs import Job


class _Sig(QObject):
    done = pyqtSignal(object)
    error = pyqtSignal(str)


class _Task(QRunnable):
    def __init__(self, fn, args, kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.sig = _Sig()

    def run(self):
        try:
            r = self.fn(*self.args, **self.kwargs)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.sig.error.emit(str(e))
            return
        self.sig.done.emit(r)


_alive = set()


def run_async(fn, *args, on_done=None, on_error=None, **kwargs):
    t = _Task(fn, args, kwargs)
    _alive.add(t.sig)
    if on_done:
        t.sig.done.connect(on_done)
    if on_error:
        t.sig.error.connect(on_error)
    t.sig.done.connect(lambda *_: _alive.discard(t.sig))
    t.sig.error.connect(lambda *_: _alive.discard(t.sig))
    QThreadPool.globalInstance().start(t)
    return t


def notify(title, body, urgency="normal"):
    if shutil.which("notify-send"):
        try:
            subprocess.Popen(["notify-send", "-a", "DiskForge", "-i", "diskforge", "-u", urgency, title, body],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass


class Core(QObject):
    mounts_changed = pyqtSignal(list)
    drives_changed = pyqtSignal(list)
    catalog_changed = pyqtSignal()
    log_changed = pyqtSignal()
    toast = pyqtSignal(str, str)
    navigate = pyqtSignal(str)
    job_started = pyqtSignal(object)
    job_progress = pyqtSignal(object, str)
    job_finished = pyqtSignal(object, bool, str, object)
    busy_changed = pyqtSignal(bool)

    def __init__(self):
        super().__init__()
        self.c = cfg()
        self.catalog = Catalog()
        self.oplog = OpLog()
        self.mounts = []
        self.drives = []
        self.job = None
        self._polling = {"mounts": False, "drives": False}
        self.mount_timer = QTimer(self)
        self.mount_timer.timeout.connect(self.refresh_mounts)
        self.drive_timer = QTimer(self)
        self.drive_timer.timeout.connect(self._poll_drives)

    def start_polling(self):
        self.mount_timer.start(3000)
        self.drive_timer.start(4000)
        self.refresh_mounts()
        self.refresh_drives()

    # ------------------------------------------------------------ stav
    def busy(self):
        return self.job is not None

    def refresh_mounts(self):
        if self._polling["mounts"]:
            return
        self._polling["mounts"] = True

        def done(lst):
            self._polling["mounts"] = False
            key = lambda l: [(m["dev"], m["mount"]) for m in l]  # noqa: E731
            if key(lst) != key(self.mounts):
                self.mounts = lst
                self.mounts_changed.emit(lst)

        def err(_m):
            self._polling["mounts"] = False
        run_async(mount.mounted, on_done=done, on_error=err)

    def refresh_drives(self, force=True):
        if self._polling["drives"]:
            return
        self._polling["drives"] = True

        def done(lst):
            self._polling["drives"] = False
            key = lambda l: [(d["dev"], d["text"], d["has_media"], d["blank"]) for d in l]  # noqa: E731
            if force or key(lst) != key(self.drives):
                changed = key(lst) != key(self.drives)
                self.drives = lst
                if changed or force:
                    self.drives_changed.emit(lst)

        def err(_m):
            self._polling["drives"] = False
        run_async(drv.list_drives, on_done=done, on_error=err)

    def _poll_drives(self):
        if not self.busy():             # během čtení/vypalování mechaniku nevyrušujeme
            self.refresh_drives(force=False)

    def drive(self, dev):
        return next((d for d in self.drives if d["dev"] == dev), None)

    # ------------------------------------------------------------ úlohy
    def start_job(self, kind, title, fn, *args, view=None, **kwargs):
        if self.job is not None:
            self.toast.emit(tr('Právě probíhá jiná úloha. Počkejte na její dokončení.'), "warn")
            return None
        job = Job(kind, title, fn, *args, **kwargs)
        self.job = job
        if view is not None:
            view.bind(job)
        job.progress.connect(self.job_progress)
        job.done.connect(lambda ok, msg, res, j=job: self._job_done(j, ok, msg, res))
        self.job_started.emit(job)
        self.busy_changed.emit(True)
        job.start()
        return job

    def cancel_job(self):
        if self.job:
            self.job.cancel()

    def _job_done(self, job, ok, msg, res):
        job.wait(2000)
        self.job = None
        res = res or {}
        cancelled = bool(res.get("cancelled"))
        self.log_op(job.kind, job.title, ok, msg)
        path = res.get("path")
        if ok and path and job.kind in ("rip", "iso", "convert"):
            self.catalog.add(path, res.get("sha256", ""))
            self.catalog_changed.emit()
        self.job_finished.emit(job, ok, msg, res)
        self.busy_changed.emit(False)
        self.toast.emit(msg, "ok" if ok else ("info" if cancelled else "danger"))
        if self.c.get("notify") and not cancelled:
            notify(job.title, msg, "normal" if ok else "critical")
        self.refresh_drives()

    def log_op(self, kind, title, ok, detail=""):
        self.oplog.add(kind, title, ok, detail)
        self.log_changed.emit()

    # ------------------------------------------------------------ virtuální disky
    def mount_images(self, paths):
        from ..images import is_image
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices
        paths = [p for p in paths if p]
        if not paths:
            return
        bad = [p for p in paths if not os.path.exists(p)]
        for p in bad:
            self.toast.emit(tr('Soubor neexistuje: {p}').format(p=p), "danger")
        for p in [p for p in paths if p not in bad]:
            if not is_image(p) or not os.path.isfile(p):
                self.toast.emit(tr('Toto není obraz disku: {p}').format(p=os.path.basename(p)), "warn")
                continue
            name = os.path.basename(p)
            self.toast.emit(tr('Připojuji {name}…').format(name=name), "info")

            def done(mp, p=p, name=name):
                self.log_op("mount", tr('Připojení {name}').format(name=name), True, mp)
                self.toast.emit(tr('{name} připojen: {mp}').format(name=name, mp=mp), "ok")
                if self.c.get("open_after_mount") and mp:
                    QDesktopServices.openUrl(QUrl.fromLocalFile(mp))
                self.catalog.add(p)
                self.catalog_changed.emit()
                self.refresh_mounts()

            def err(msg, p=p, name=name):
                self.log_op("mount", tr('Připojení {name}').format(name=name), False, msg)
                self.toast.emit(f"{name}: {msg}", "danger")
            run_async(mount.attach, p, on_done=done, on_error=err)

    def unmount(self, info):
        def done(_):
            self.toast.emit(tr('Odpojeno: {name}').format(name=os.path.basename(info["image"]) or info["dev"]), "ok")
            self.log_op("mount", tr('Odpojení {name}').format(name=os.path.basename(info["image"]) or info["dev"]), True)
            self.refresh_mounts()

        def err(msg):
            self.toast.emit(mount.friendly(msg), "danger")
            self.refresh_mounts()
        run_async(mount.detach, info, on_done=done, on_error=err)

    def unmount_all(self):
        def done(n):
            self.toast.emit(tr('Odpojeno obrazů: {n}').format(n=n), "ok")
            self.refresh_mounts()

        def err(msg):
            self.toast.emit(mount.friendly(msg), "danger")
            self.refresh_mounts()
        run_async(mount.detach_all, on_done=done, on_error=err)
