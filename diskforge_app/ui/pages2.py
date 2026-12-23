"""Další stránky: datový disk, audio CD (vypálit / převést), DVD-Video (vypálit). DVD → video je v pages_new.py."""
import os
import sys

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                             QMenu, QSlider, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import audio, burner, cddb, drives as drv, dvdrip, dvdvideo, images, mkiso, tasks, transcode
from ..config import DEFAULT_IMAGE_DIR
from ..i18n import tr
from .common import DriveCombo, FileList, JobView, Page, StatusLine, btn, item, pick_folder, table
from .core import run_async
from .dialogs import confirm, info
from .pages import field_card, open_path, row
from .theme import T
from .widgets import Card, SettingRow, Toggle, label


class JobPage(Page):
    """Základ stránek s úlohou: obsah uprostřed, parametry a tlačítka vpravo, průběh dole uprostřed."""
    kinds = ()
    side = True

    def make_job_bar(self, *buttons):
        self.stop = btn(tr('Zrušit'), "x", "Danger", self.core.cancel_job)
        self.stop.setVisible(False)
        self.open_btn = btn(tr('Otevřít složku'), "folder", None, lambda: open_path(self._folder))
        self.open_btn.setVisible(False)
        self._folder = ""
        self.buttons = list(buttons)
        self.side_lay.addStretch()
        for b in (*buttons, self.stop, self.open_btn):
            self.side_lay.addWidget(b)
        self.jv = JobView()
        self.lay.addWidget(self.jv)
        self.lay.addStretch()
        self.core.job_finished.connect(self._finished)

    def _finished(self, job, ok, msg, res):
        if job.kind in self.kinds and ok and res and res.get("folder"):
            self._folder = res["folder"]
            self.open_btn.setVisible(True)

    def on_busy(self, busy):
        j = self.core.job
        self.stop.setVisible(busy and j is not None and j.kind in self.kinds)
        if busy:
            self.open_btn.setVisible(False)
        for b in self.buttons:
            b.setEnabled(not busy)


def speed_combo(core, key="burn_speed"):
    c = QComboBox()
    c.addItem(tr('Nejvyšší možná'), "auto")
    for s in (2, 4, 8, 16, 24, 32, 48):
        c.addItem(f"{s}×", str(s))
    c.setCurrentIndex(max(0, c.findData(str(core.c.get(key)))))
    return c


# =============================================================== Datový disk
class DataPage(JobPage):
    title = tr('Datový disk')
    subtitle = tr('Vypálí běžné CD nebo DVD se soubory a složkami (zálohy, fotky, dokumenty…).')
    kinds = ("data",)

    def __init__(self, core, win):
        super().__init__(core, win)
        c = field_card(tr('Obsah disku'))
        self.files = FileList(allow_dirs=True)
        self.files.changed.connect(self.recalc)
        c.lay.addWidget(self.files)
        self.size_lbl = label("", "Muted")
        c.lay.addWidget(self.size_lbl)
        self.lay.addWidget(c)
        self.status = StatusLine()
        self.lay.addWidget(self.status)
        self.label = QLineEdit()
        self.label.setPlaceholderText(tr('Popisek disku'))
        self.label.setText("DATA")
        self.field(tr('Popisek'), self.label)
        self.drive = DriveCombo(writers_only=True)
        self.drive.currentIndexChanged.connect(self.recalc)
        self.field(tr('Vypalovačka'), self.drive)
        self.speed = speed_combo(core)
        self.field(tr('Rychlost'), self.speed)
        self.t_verify = Toggle(core.c.get("burn_verify"))
        self.t_eject = Toggle(core.c.get("burn_eject"))
        self.side_lay.addWidget(SettingRow(tr('Ověřit po vypálení'), tr('Porovná disk s obrazem bajt po bajtu.'), self.t_verify))
        self.side_lay.addWidget(SettingRow(tr('Vysunout po dokončení'), "", self.t_eject))
        self.go = btn(tr('Vypálit disk'), "burn", "Primary", self.start)
        self.save = btn(tr('Uložit jako ISO…'), "disc", None, self.save_iso)
        self.make_job_bar(self.go, self.save)
        self.size = 0
        core.drives_changed.connect(self.drive.set_drives)
        self.drive.set_drives(core.drives)
        self.recalc()

    def recalc(self, *_):
        items = self.files.paths()
        gen = self._gen = getattr(self, "_gen", 0) + 1

        def done(n):
            if gen != self._gen:
                return
            self.size = n
            self.size_lbl.setText(tr('Celkem {size}').format(size=images.human_size(n)) if items else tr('Přidejte soubory nebo složky.'))
            lvl, text = burner.check_media(self.drive.current_drive(), int(n * 1.03) + 1048576) if items else ("info", tr('Přidejte soubory nebo složky.'))
            self.status.set(lvl if lvl != "info" else "info", text)
            self.go.setEnabled(bool(items) and lvl == "ok" and not self.core.busy())
            self.save.setEnabled(bool(items) and not self.core.busy())
        run_async(mkiso.items_size, items, on_done=done)

    def on_busy(self, busy):
        super().on_busy(busy)
        if not busy:
            self.recalc()

    def start(self):
        d = self.drive.current_drive()
        items = self.files.paths()
        if not d or not items:
            return
        if not confirm(self, tr('Vypálit disk?'), tr('Vybrané soubory se zapíšou na disk v mechanice {dev}. Zápis nelze vrátit zpět.').format(dev=d["dev"]), tr('Vypálit')):
            return
        self.core.c.set("burn_verify", self.t_verify.isChecked())
        self.core.c.set("burn_eject", self.t_eject.isChecked())
        self.core.start_job("data", tr('Datový disk'), tasks.task_data, items, self.label.text() or "DATA", d["dev"],
                            self.speed.currentData(), "sao", self.t_verify.isChecked(), self.t_eject.isChecked(), False, "",
                            view=self.jv)

    def save_iso(self):
        items = self.files.paths()
        if not items:
            return
        f, _ = QFileDialog.getSaveFileName(self, tr('Uložit jako ISO'), os.path.join(self.core.c.get("image_dir"), (self.label.text() or "data") + ".iso"), "ISO (*.iso)")
        if f:
            self.core.start_job("iso", tr('Datový disk → ISO'), tasks.task_data, items, self.label.text() or "DATA", "", "auto", "sao",
                                False, False, False, f, view=self.jv)


# =============================================================== Audio CD ↔ MP3
RIP_FORMATS = [("mp3:V0", "MP3 – VBR V0 (nejvyšší kvalita)"), ("mp3:320", "MP3 – 320 kb/s"), ("mp3:192", "MP3 – 192 kb/s"),
               ("mp3:128", "MP3 – 128 kb/s"), ("flac:", "FLAC – bezeztrátově"), ("ogg:", "OGG Vorbis"), ("wav:", "WAV – nekomprimovaně")]


class AudioBurnPage(JobPage):
    title = tr('MP3 → Audio CD')
    subtitle = tr('Vypálí MP3, FLAC, OGG nebo WAV jako audio CD, které přehraje i autorádio nebo věž.')
    kinds = ("audio",)

    def __init__(self, core, win):
        super().__init__(core, win)
        self.durations = {}
        c = field_card(tr('Skladby'))
        self.files = FileList(exts=audio.AUDIO_EXT, filter_text=tr('Zvukové soubory') + " (" + " ".join("*" + e for e in audio.AUDIO_EXT) + ")")
        self.files.describer = self.describe
        self.files.changed.connect(self.recalc)
        c.lay.addWidget(self.files)
        self.time_lbl = label("", "Muted")
        c.lay.addWidget(self.time_lbl)
        self.lay.addWidget(c)
        self.status = StatusLine()
        self.lay.addWidget(self.status)

        self.a_title = QLineEdit()
        self.a_title.setPlaceholderText(tr('Název disku (CD-Text)'))
        self.a_artist = QLineEdit()
        self.a_artist.setPlaceholderText(tr('Interpret (CD-Text)'))
        self.field(tr('Název disku (CD-Text)'), self.a_title)
        self.field(tr('Interpret (CD-Text)'), self.a_artist)
        self.drive = DriveCombo(writers_only=True)
        self.drive.currentIndexChanged.connect(self.recalc)
        self.field(tr('Vypalovačka'), self.drive)
        self.speed = speed_combo(core)
        self.field(tr('Rychlost'), self.speed)
        self.t_gap = Toggle(core.c.get("audio_gap"))
        self.t_dummy = Toggle(False)
        self.t_eject = Toggle(core.c.get("burn_eject"))
        self.side_lay.addWidget(SettingRow(tr('Dvousekundová pauza mezi skladbami'), tr('Vypnutím vznikne bezmezerové CD (živá alba, DJ mixy).'), self.t_gap))
        self.side_lay.addWidget(SettingRow(tr('Zkušební průchod'), tr('Simuluje vypalování bez zápisu (jen kontrola).'), self.t_dummy))
        self.side_lay.addWidget(SettingRow(tr('Vysunout po dokončení'), "", self.t_eject))
        self.go = btn(tr('Vypálit audio CD'), "burn", "Primary", self.start_burn)
        self.make_job_bar(self.go)
        core.drives_changed.connect(self.drive.set_drives)
        self.drive.set_drives(core.drives)
        self.recalc()

    def describe(self, p):
        d = self.durations.get(p)
        if d is None:
            run_async(audio.probe, p, on_done=lambda inf, p=p: self._probed(p, inf))
            return os.path.basename(p)
        return f"{d['title']}  ·  {audio.fmt_time(d['duration'])}"

    def _probed(self, p, inf):
        self.durations[p] = inf
        self.files.set_text(p, f"{inf['title']}  ·  {audio.fmt_time(inf['duration'])}")
        self.recalc()

    def recalc(self, *_):
        paths = self.files.paths()
        total = sum(self.durations.get(p, {}).get("duration", 0) for p in paths)
        pending = [p for p in paths if p not in self.durations]
        self.time_lbl.setText(tr('Skladeb: {n} · celkem {t} z 80 min').format(n=len(paths), t=audio.fmt_time(total)) if paths
                              else tr('Přidejte skladby (MP3, FLAC, WAV, OGG…).'))
        d = self.drive.current_drive()
        if not paths:
            self.status.set("info", tr('Přidejte skladby (MP3, FLAC, WAV, OGG…).'))
            self.go.setEnabled(False)
            return
        if pending:
            self.status.set("info", tr('Zjišťuji délku skladeb…'))
            self.go.setEnabled(False)
            return
        if total > audio.CD_MAX_SECONDS:
            self.status.set("error", tr('Skladby jsou dlouhé {t} min, na CD se vejde nejvýše 80 minut.').format(t=int(total // 60)))
            self.go.setEnabled(False)
            return
        lvl, text = burner.check_media(d, int(total * audio.CD_BYTES_PER_SEC), True)
        if lvl == "ok" and d and d.get("kind") != "cd":
            lvl, text = "error", tr('Audio CD lze vypálit jen na CD-R nebo CD-RW.')
        self.status.set(lvl, text)
        self.go.setEnabled(lvl == "ok" and not self.core.busy())

    def start_burn(self):
        d = self.drive.current_drive()
        paths = self.files.paths()
        if not d or not paths:
            return
        if not confirm(self, tr('Vypálit disk?'), tr('Skladby se zapíšou na CD v mechanice {dev}. Zápis nelze vrátit zpět.').format(dev=d["dev"]), tr('Vypálit')):
            return
        c = self.core.c
        c.set("audio_gap", self.t_gap.isChecked())
        c.set("burn_eject", self.t_eject.isChecked())
        self.core.start_job("audio", tr('MP3 → Audio CD'), tasks.task_audio_burn, paths, d["dev"], self.speed.currentData(),
                            2.0 if self.t_gap.isChecked() else 0.0, self.a_title.text(), self.a_artist.text(),
                            self.t_dummy.isChecked(), self.t_eject.isChecked(), view=self.jv)

    def on_busy(self, busy):
        super().on_busy(busy)
        if not busy:
            self.recalc()


class AudioRipPage(JobPage):
    title = tr('Audio CD → MP3')
    subtitle = tr('Převede audio CD na MP3, FLAC, OGG nebo WAV; názvy skladeb najde na internetu (MusicBrainz, GnuDB).')
    kinds = ("arip",)

    def __init__(self, core, win):
        super().__init__(core, win)
        self.year = ""
        self.genre = ""
        self.cands = []
        c = field_card(tr('Skladby na disku'))
        self.cand_combo = QComboBox()
        self.cand_combo.currentIndexChanged.connect(self.apply_cand)
        self.cand_combo.setVisible(False)
        self.lookup_btn = btn(tr('Načíst skladby a vyhledat názvy'), "search", "Primary", self.lookup)
        c.lay.addLayout(row(self.lookup_btn, self.cand_combo, None, stretch=1))
        self.tracks = table([tr('Č.'), tr('Název'), tr('Interpret'), tr('Délka')], stretch_col=1)
        self.tracks.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed)
        self.tracks.setMinimumHeight(240)
        c.lay.addWidget(self.tracks)
        self.lay.addWidget(c)
        self.rstat = StatusLine()
        self.lay.addWidget(self.rstat)

        self.rdrive = DriveCombo()
        self.rdrive.currentIndexChanged.connect(self.rstatus)
        self.field(tr('Mechanika'), self.rdrive)
        self.album = QLineEdit()
        self.album.setPlaceholderText(tr('Album'))
        self.artist = QLineEdit()
        self.artist.setPlaceholderText(tr('Interpret'))
        self.field(tr('Album'), self.album)
        self.field(tr('Interpret'), self.artist)
        self.fmt = QComboBox()
        for k, t in RIP_FORMATS:
            self.fmt.addItem(tr(t), k)
        self.fmt.setCurrentIndex(max(0, self.fmt.findData(core.c.get("audio_fmt"))))
        self.field(tr('Formát'), self.fmt)
        self.outdir = QLineEdit(os.path.join(os.path.dirname(core.c.get("image_dir")), "Hudba" if sys.platform != "win32" else "Music"))
        out_row = QWidget()
        orl = QHBoxLayout(out_row)
        orl.setContentsMargins(0, 0, 0, 0)
        orl.addWidget(self.outdir, 1)
        orl.addWidget(btn("", "folder", None, self.browse))
        self.field(tr('Složka'), out_row)
        self.rgo = btn(tr('Převést disk na soubory'), "download", "Primary", self.start_rip)
        self.make_job_bar(self.rgo)
        core.drives_changed.connect(self.rdrive.set_drives)
        core.drives_changed.connect(lambda *_: self.rstatus())
        self.rdrive.set_drives(core.drives)
        self.rstatus()

    def rstatus(self, *_):
        d = self.rdrive.current_drive()
        if not d:
            self.rstat.set("error", tr('Nenalezena žádná optická mechanika.'))
        elif not d["has_media"]:
            self.rstat.set("warn", tr('Vložte audio CD.'))
        elif not d.get("audio_tracks"):
            self.rstat.set("warn", tr('Vložený disk není audio CD.'))
        else:
            self.rstat.set("ok", d["text"])
        self.rgo.setEnabled(bool(d and d.get("audio_tracks")) and not self.core.busy())
        self.lookup_btn.setEnabled(bool(d and d.get("audio_tracks")))

    def browse(self):
        p = pick_folder(self, self.outdir.text())
        if p:
            self.outdir.setText(p)

    def lookup(self):
        dev = self.rdrive.current_dev()
        self.lookup_btn.setEnabled(False)
        self.toast(tr('Čtu obsah disku a hledám názvy…'), "info")

        def work():
            toc = audio.read_toc(dev)
            try:
                found = cddb.lookup(toc)
                err = ""
            except RuntimeError as e:
                found, err = [], str(e)
            return toc, found, err

        def done(res):
            toc, found, err = res
            self.lookup_btn.setEnabled(True)
            self.fill_tracks(toc)
            self.cands = found
            self.cand_combo.blockSignals(True)
            self.cand_combo.clear()
            for r in found:
                self.cand_combo.addItem(f"{r['artist']} – {r['album']} ({r['source']})")
            self.cand_combo.blockSignals(False)
            self.cand_combo.setVisible(len(found) > 1)
            if found:
                self.apply_cand(0)
                self.toast(tr('Názvy nalezeny.'), "ok")
            else:
                self.toast(err or tr('Pro tento disk nebyly v databázi nalezeny názvy. Můžete je zadat ručně (dvojklik).'), "warn" if err else "info")
        run_async(work, on_done=done, on_error=lambda m: (self.lookup_btn.setEnabled(True), self.toast(m, "danger")))

    def fill_tracks(self, toc):
        self.tracks.setRowCount(len(toc["tracks"]))
        for r, (n, ln, _b) in enumerate(toc["tracks"]):
            self.tracks.setItem(r, 0, item(n))
            self.tracks.setItem(r, 1, QTableWidgetItem(tr('Stopa {n}').format(n=r + 1)))
            self.tracks.setItem(r, 2, QTableWidgetItem(""))
            self.tracks.setItem(r, 3, item(audio.fmt_time(ln / 75)))
            self.tracks.setRowHeight(r, 38)

    def apply_cand(self, i):
        if not (0 <= i < len(self.cands)):
            return
        r = self.cands[i]
        self.album.setText(r["album"])
        self.artist.setText(r["artist"])
        self.year, self.genre = r.get("year", ""), r.get("genre", "")
        for k, t in enumerate(r["titles"][:self.tracks.rowCount()]):
            self.tracks.item(k, 1).setText(t)
            a = (r.get("artists") or [""] * len(r["titles"]))[k]
            self.tracks.item(k, 2).setText(a if a and a != r["artist"] else "")

    def start_rip(self):
        d = self.rdrive.current_drive()
        if not d:
            return
        key = self.fmt.currentData()
        fmt, q = key.split(":")
        self.core.c.set("audio_fmt", key)
        titles = [self.tracks.item(r, 1).text() for r in range(self.tracks.rowCount())] if self.tracks.rowCount() else None
        artists = [self.tracks.item(r, 2).text() for r in range(self.tracks.rowCount())] if self.tracks.rowCount() else None
        self.core.start_job("arip", tr('Audio CD → {f}').format(f=fmt.upper()), tasks.task_audio_rip, d["dev"],
                            self.outdir.text().strip(), fmt, q, self.album.text(), self.artist.text(), titles, artists,
                            self.year, self.genre, view=self.jv)

    def on_busy(self, busy):
        super().on_busy(busy)
        if not busy:
            self.rstatus()


# =============================================================== MP4 → DVD Video
class VideoPage(JobPage):
    title = tr('MP4 → DVD Video')
    subtitle = tr('Vypálí filmy z MP4, AVI, MKV a dalších na DVD, které přehraje obyčejný DVD přehrávač.')
    kinds = ("video",)

    def __init__(self, core, win):
        super().__init__(core, win)
        self.infos = {}
        c = field_card(tr('Videa'))
        self.files = FileList(exts=dvdvideo.VIDEO_EXT, filter_text=tr('Videa') + " (" + " ".join("*" + e for e in dvdvideo.VIDEO_EXT) + ")")
        self.files.describer = self.describe
        self.files.changed.connect(self.recalc)
        c.lay.addWidget(self.files)
        self.info_lbl = label("", "Muted", wrap=True)
        c.lay.addWidget(self.info_lbl)
        self.lay.addWidget(c)
        self.status = StatusLine()
        self.lay.addWidget(self.status)
        self.label = QLineEdit("DVD_VIDEO")
        self.field(tr('Popisek'), self.label)
        self.std = QComboBox()
        self.std.addItem(tr('PAL (Evropa)'), "pal")
        self.std.addItem(tr('NTSC (USA, Japonsko)'), "ntsc")
        self.std.setCurrentIndex(max(0, self.std.findData(core.c.get("dvd_standard"))))
        self.field(tr('Norma'), self.std)
        self.drive = DriveCombo(writers_only=True)
        self.drive.currentIndexChanged.connect(self.recalc)
        self.field(tr('Vypalovačka'), self.drive)
        self.t_verify = Toggle(core.c.get("burn_verify"))
        self.t_eject = Toggle(core.c.get("burn_eject"))
        self.side_lay.addWidget(SettingRow(tr('Ověřit po vypálení'), "", self.t_verify))
        self.side_lay.addWidget(SettingRow(tr('Vysunout po dokončení'), "", self.t_eject))
        self.side_lay.addWidget(label(tr('Disk se přehraje od začátku bez nabídky; filmy následují za sebou. Kódování trvá zhruba tak dlouho jako film.'), "Muted", wrap=True))
        self.go = btn(tr('Vypálit DVD-Video'), "burn", "Primary", self.start)
        self.save = btn(tr('Uložit jako ISO…'), "disc", None, self.save_iso)
        self.make_job_bar(self.go, self.save)
        core.drives_changed.connect(self.drive.set_drives)
        self.drive.set_drives(core.drives)
        self.recalc()

    def describe(self, p):
        d = self.infos.get(p)
        if d is None:
            run_async(dvdvideo.probe, p, on_done=lambda inf, p=p: self._probed(p, inf))
            return os.path.basename(p)
        return f"{os.path.basename(p)}  ·  {audio.fmt_time(d['duration'])}"

    def _probed(self, p, inf):
        self.infos[p] = inf
        self.files.set_text(p, f"{os.path.basename(p)}  ·  {audio.fmt_time(inf['duration'])}")
        self.recalc()

    def recalc(self, *_):
        paths = self.files.paths()
        self.go.setEnabled(False)
        self.save.setEnabled(False)
        if not paths:
            self.info_lbl.setText(tr('Přidejte videa (MP4, AVI, MKV…).'))
            self.status.set("info", tr('Přidejte videa (MP4, AVI, MKV…).'))
            return
        if any(p not in self.infos for p in paths):
            self.status.set("info", tr('Zjišťuji délku videí…'))
            return
        total = sum(self.infos[p]["duration"] for p in paths)
        kbps = dvdvideo.video_kbps(total)
        if not kbps:
            msg = tr('Videa jsou dlouhá {t} min – na jedno DVD se vejde nejvýše asi {m} minut.').format(t=int(total // 60), m=dvdvideo.max_minutes())
            self.info_lbl.setText(msg)
            self.status.set("error", msg)
            return
        self.info_lbl.setText(tr('Celkem {t} · datový tok videa {k} kb/s (přizpůsobí se, aby se vše vešlo).').format(t=audio.fmt_time(total), k=kbps))
        lvl, text = burner.check_media(self.drive.current_drive(), 4_000_000_000)
        self.status.set(lvl, text)
        self.go.setEnabled(lvl == "ok" and not self.core.busy())
        self.save.setEnabled(not self.core.busy())

    def on_busy(self, busy):
        super().on_busy(busy)
        if not busy:
            self.recalc()

    def _args(self):
        self.core.c.set("dvd_standard", self.std.currentData())
        return self.files.paths(), self.label.text().strip() or "DVD_VIDEO"

    def start(self):
        d = self.drive.current_drive()
        files, lab = self._args()
        if not d or not files:
            return
        if not confirm(self, tr('Vypálit disk?'), tr('Videa se překódují a zapíšou na DVD v mechanice {dev}. Zápis nelze vrátit zpět.').format(dev=d["dev"]), tr('Vypálit')):
            return
        self.core.start_job("video", tr('MP4 → DVD Video'), tasks.task_video_dvd, files, lab, d["dev"], self.std.currentData(), "auto",
                            self.t_verify.isChecked(), self.t_eject.isChecked(), False, "", view=self.jv)

    def save_iso(self):
        files, lab = self._args()
        f, _ = QFileDialog.getSaveFileName(self, tr('Uložit jako ISO'), os.path.join(self.core.c.get("image_dir"), lab + ".iso"), "ISO (*.iso)")
        if f:
            self.core.start_job("video", tr('MP4 → DVD Video → ISO'), tasks.task_video_dvd, files, lab, "", self.std.currentData(), "auto",
                                False, False, False, f, view=self.jv)


# =============================================================== DVD → MP4
PROFILE_NAMES = {"balanced": tr('Vyvážená kvalita (H.264, MP4)'), "small": tr('Malý soubor (H.264, MKV)'),
                 "archive": tr('Archivace (H.264, vysoká kvalita)'), "compat": tr('Nejlepší kompatibilita (H.264, MP4)'),
                 "fast": tr('Rychlá komprese (H.264)'), "custom": tr('— Vlastní nastavení —')}
