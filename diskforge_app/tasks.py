"""Úlohy na vysoké úrovni (čtení, vypálení, kopie, ISO, součty). Nezávislé na Qt – dostávají objekt ctl
s metodami progress(podíl|None, text), log(text), cancelled()."""
import os
import shutil
import time

from . import plat, audio, burner, drives, dvdrip, dvdvideo, transcode, images, mkiso, ripper
from .config import CACHE_DIR
from .i18n import tr
from .images import Cancelled, human_size, safe_name, unique_base, unique_path
from .procs import human_time


class TaskError(Exception):
    pass


def _rate_text(done, total, speed):
    left = (total - done) / speed if speed else 0
    s = tr('{done} z {total} · {speed}/s').format(done=human_size(done), total=human_size(total), speed=human_size(speed))
    if speed and left > 1:
        s += " · " + tr('zbývá {t}').format(t=human_time(left))
    return s


def _busy(ctl):
    """Windows (IMAPI2) nehlásí průběh zápisu – ukazujeme aspoň uplynulý čas."""
    return lambda sec: ctl.progress(None, tr('Vypaluji… {t}').format(t=human_time(sec)))


def disc_name(info):
    if info.get("label"):
        return safe_name(info["label"])
    return safe_name(tr('Audio CD') if info.get("audio_tracks") else tr('Disk') + time.strftime("-%Y%m%d-%H%M"))


def task_rip(ctl, dev, outdir, name="", fmt="auto", skip_errors=True, trim=True, want_hash=True, span=(0.0, 1.0)):
    info = drives.drive_info(dev)
    if not info["has_media"]:
        raise TaskError(tr('V mechanice není žádný disk.'))
    kind = ripper.choose_format(info, fmt)
    name = safe_name(name) if name else disc_name(info)
    os.makedirs(outdir, exist_ok=True)
    a, b = span

    def prog(frac, text):
        ctl.progress(None if frac is None else a + (b - a) * frac, text)

    if kind == "iso":
        out = unique_path(outdir, name, ".iso")
        ctl.log(tr('Čtu {dev} do {out}').format(dev=dev, out=out))
        res = ripper.rip_iso(
            dev, out, on_progress=lambda d, t, sp: prog(d / t, _rate_text(d, t, sp)),
            cancel=ctl.cancelled, skip_errors=skip_errors, trim=trim, want_hash=want_hash)
        msg = tr('Obraz {name} vytvořen ({size}).').format(name=os.path.basename(out), size=human_size(res["bytes"]))
        if res["bad"]:
            msg += " " + tr('Pozor: {n} nečitelných sektorů bylo nahrazeno nulami.').format(n=res["bad"])
            for off, cnt in res["bad_ranges"][:10]:
                ctl.log(tr('Nečitelné: pozice {mb} MB, {n} sektorů').format(mb=off // 1048576, n=cnt))
        if res["sha256"]:
            ctl.log("SHA-256: " + res["sha256"])
        return {"path": out, "sha256": res["sha256"], "bad": res["bad"], "message": msg, "kind": "iso"}
    base = unique_base(outdir, name, (".bin", ".cue"))
    ctl.log(tr('Čtu {dev} do BIN/CUE (cdrdao)…').format(dev=dev))
    binf = base + ".bin"

    def tick():
        if os.path.exists(binf):
            prog(None, tr('Načteno {size}').format(size=human_size(os.path.getsize(binf))))

    res = ripper.rip_bincue(dev, base, on_text=ctl.log, cancel=ctl.cancelled, tick=tick)
    return {"path": res["cue"], "sha256": "", "bad": 0, "kind": "bincue",
            "message": tr('Obraz {name} vytvořen ({size}).').format(name=os.path.basename(res["cue"]),
                                                                 size=human_size(res["bytes"]))}


def task_burn(ctl, image, dev, speed="auto", mode="sao", verify=True, eject_after=True, dummy=False, span=(0.0, 1.0)):
    a, b = span
    if not os.path.exists(image):
        raise TaskError(tr('Soubor obrazu neexistuje.'))
    if os.path.splitext(image)[1].lower() in (".mdf", ".nrg"):
        ctl.progress(None, tr('Převádím obraz na ISO…'))
        image = images.prepare(image)
    drive = drives.drive_info(dev)
    size = os.path.getsize(image) if os.path.splitext(image)[1].lower() != ".cue" else images.image_info(image)["size"]
    level, text = burner.check_media(drive, size)
    if level == "error":
        raise TaskError(text)
    if level == "warn":
        raise TaskError(text)
    do_verify = verify and not dummy and os.path.splitext(image)[1].lower() != ".cue"
    burn_end = a + (b - a) * (0.88 if do_verify else 1.0)

    def on_prog(w, total, speed_x):
        frac = w / total if total else None
        t = tr('Zapsáno {w} z {t} MB').format(w=w, t=total)
        if speed_x:
            t += f" · {speed_x:g}×"
        ctl.progress(None if frac is None else a + (burn_end - a) * frac, t)

    ctl.log(tr('Vypaluji {img} na {dev}…').format(img=os.path.basename(image), dev=dev))
    burner.burn(image, dev, speed, mode, dummy, eject_after and not do_verify and not dummy,
                on_progress=on_prog, on_text=ctl.log, cancel=ctl.cancelled, on_busy=_busy(ctl))
    msg = tr('Vypalování dokončeno.')
    if dummy:
        return {"message": tr('Testovací vypálení proběhlo bez chyb (nic nebylo zapsáno).'), "verified": None}
    verified = None
    if do_verify:
        ctl.log(tr('Ověřuji zapsaná data…'))
        res = burner.verify(image, dev, on_progress=lambda d, t: ctl.progress(
            burn_end + (b - burn_end) * d / t, tr('Ověřuji {done} z {total}').format(done=human_size(d), total=human_size(t))),
            cancel=ctl.cancelled)
        verified = res["ok"]
        if res["ok"] is False:
            raise TaskError(tr('Ověření selhalo: data na disku se liší od obrazu (pozice {mb} MB).').format(
                mb=(res["mismatch_at"] or 0) // 1048576))
        msg += " " + tr('Data na disku jsou shodná s obrazem.')
        if eject_after:
            drives.eject(dev)
    return {"message": msg, "verified": verified}


def task_copy(ctl, src, dst, keep_image=False, keep_dir="", verify=True, speed="auto", mode="sao"):
    """Kopie disku: přečte do obrazu, vyzve k vložení prázdného disku a vypálí."""
    tmp = os.path.join(CACHE_DIR, "kopie-" + time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(tmp, exist_ok=True)
    try:
        ctl.log(tr('Krok 1/3: čtení zdrojového disku'))
        ctl.step(1)
        rip = task_rip(ctl, src, tmp, fmt="auto", skip_errors=True, trim=True, want_hash=False, span=(0.0, 0.45))
        image = rip["path"]
        if rip["bad"]:
            ctl.log(tr('Pozor: zdrojový disk měl nečitelné sektory ({n}).').format(n=rip["bad"]))
        ctl.log(tr('Krok 2/3: vložte prázdný disk'))
        ctl.step(2)
        if src == dst:
            drives.eject(dst)
        else:
            drives.unmount(dst)
        ctl.progress(0.46, tr('Vložte prázdný zapisovatelný disk do mechaniky {dev}…').format(dev=dst))
        got = drives.wait_for_media(dst, want_blank=True, cancel=ctl.cancelled,
                                    on_wait=lambda i: None)
        if not got:
            if ctl.cancelled():
                raise Cancelled()
            raise TaskError(tr('Prázdný disk nebyl vložen včas.'))
        ctl.log(tr('Krok 3/3: vypalování'))
        ctl.step(3)
        res = task_burn(ctl, image, dst, speed, mode, verify=verify, eject_after=True, span=(0.5, 1.0))
        final = {"message": tr('Disk byl zkopírován.') + " " + res["message"], "verified": res["verified"]}
        if keep_image:
            os.makedirs(keep_dir, exist_ok=True)
            for f in os.listdir(tmp):
                shutil.move(os.path.join(tmp, f), os.path.join(keep_dir, f))
            final["kept"] = keep_dir
        return final
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def task_erase(ctl, dev, mode="fast"):
    drive = drives.drive_info(dev)
    if not drive["has_media"]:
        raise TaskError(tr('V mechanice není žádný disk.'))
    if not drive["rewritable"]:
        raise TaskError(tr('Tento disk ({media}) nelze přepsat. Mazat lze jen CD-RW, DVD±RW, DVD-RAM a BD-RE.').format(media=drive["media"]))
    ctl.progress(None, tr('Mažu disk… (může trvat i několik minut)'))
    burner.erase(dev, mode, on_text=ctl.log, cancel=ctl.cancelled)
    return {"message": tr('Disk byl vymazán.')}


def task_iso(ctl, folder, out, label):
    if not out.lower().endswith(".iso"):
        out += ".iso"
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    res = mkiso.folder_to_iso(folder, out, label,
                              on_progress=lambda f: ctl.progress(f, tr('Vytvářím ISO…')),
                              on_text=ctl.log, cancel=ctl.cancelled)
    return {"path": res["path"], "message": tr('Obraz {name} vytvořen ({size}).').format(
        name=os.path.basename(out), size=human_size(res["bytes"]))}


def task_checksum(ctl, path, algo="sha256", expected=""):
    h = images.checksum(path, algo, on_progress=lambda d, t: ctl.progress(d / t if t else None,
                        tr('Počítám {algo}: {done} z {total}').format(algo=algo.upper(), done=human_size(d), total=human_size(t))),
                        cancel=ctl.cancelled)
    expected = (expected or "").strip().lower().replace(" ", "")
    match = None if not expected else (h == expected)
    ctl.log(f"{algo.upper()}: {h}")
    if match is True:
        msg = tr('Kontrolní součet souhlasí.')
    elif match is False:
        msg = tr('Kontrolní součet NESOUHLASÍ s očekávanou hodnotou!')
    else:
        msg = f"{algo.upper()}: {h}"
    return {"hash": h, "match": match, "message": msg}


def task_convert(ctl, path, outdir):
    ctl.progress(None, tr('Převádím obraz na ISO…'))
    iso = images.prepare(path)
    if iso == path:
        raise TaskError(tr('Tento soubor není potřeba převádět.'))
    os.makedirs(outdir, exist_ok=True)
    out = unique_path(outdir, os.path.splitext(os.path.basename(path))[0], ".iso")
    shutil.copyfile(iso, out)
    return {"path": out, "message": tr('Převedeno: {name} ({size}).').format(name=os.path.basename(out), size=human_size(os.path.getsize(out)))}


# ------------------------------------------------------------------ datový disk, audio CD, DVD-Video
def _tmpdir(prefix):
    d = os.path.join(CACHE_DIR, prefix + time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(d, exist_ok=True)
    return d


def _burn_or_save(ctl, iso, dev, save_iso, speed, mode, verify, eject_after, dummy, span):
    """Buď uloží ISO do souboru (save_iso), nebo ho vypálí na disk v mechanice dev."""
    if save_iso:
        if not save_iso.lower().endswith(".iso"):
            save_iso += ".iso"
        os.makedirs(os.path.dirname(os.path.abspath(save_iso)), exist_ok=True)
        shutil.move(iso, save_iso)
        return {"path": save_iso, "message": tr('Obraz {name} vytvořen ({size}).').format(
            name=os.path.basename(save_iso), size=human_size(os.path.getsize(save_iso)))}
    res = task_burn(ctl, iso, dev, speed, mode, verify, eject_after, dummy, span=span)
    return {"message": res["message"], "verified": res.get("verified")}


def task_data(ctl, items, label, dev="", speed="auto", mode="sao", verify=True, eject_after=True, dummy=False,
              save_iso=""):
    """Datové CD/DVD ze souborů a složek."""
    items = [p for p in items if os.path.exists(p)]
    if not items:
        raise TaskError(tr('Není vybrán žádný soubor.'))
    if not save_iso:
        size = int(mkiso.items_size(items) * 1.03) + 1048576
        level, text = burner.check_media(drives.drive_info(dev), size)
        if level != "ok":
            raise TaskError(text)
    tmp = _tmpdir("data-")
    try:
        iso = os.path.join(tmp, "data.iso")
        ctl.log(tr('Vytvářím ISO…'))
        mkiso.items_to_iso(items, iso, label, on_progress=lambda f: ctl.progress(f * 0.25, tr('Vytvářím ISO…')),
                           on_text=ctl.log, cancel=ctl.cancelled)
        return _burn_or_save(ctl, iso, dev, save_iso, speed, mode, verify, eject_after, dummy, (0.25, 1.0))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _win_audio_burn(ctl, files, infos, total, dev, drive, eject_after):
    from . import winplat
    if drive.get("kind") != "cd":
        raise TaskError(tr('Audio CD lze vypálit jen na CD-R nebo CD-RW.'))
    if total > audio.CD_MAX_SECONDS + 1:
        raise TaskError(tr('Skladby jsou dlouhé {t} min, na CD se vejde nejvýše 80 minut.').format(t=int(total // 60)))
    tmp = _tmpdir("audio-")
    try:
        pcms, done = [], 0.0
        for n, (f, inf) in enumerate(zip(files, infos), 1):
            ctl.log(tr('Převádím {name}').format(name=os.path.basename(f)))
            pcm = os.path.join(tmp, f"{n:02d}.pcm")
            base = done / max(total, 1)

            def pr(fr, inf=inf, base=base, n=n):
                ctl.progress(0.4 * (base + fr * inf["duration"] / max(total, 1)),
                             tr('Převádím skladby… {n}/{m}').format(n=n, m=len(files)))
            audio.to_pcm(f, pcm, inf["duration"], pr, ctl.cancelled)
            done += inf["duration"]
            pcms.append(pcm)
        ctl.log(tr('Vypaluji audio CD ({n} skladeb, {t})…').format(n=len(pcms), t=audio.fmt_time(total)))
        ctl.log(tr('Windows nezapisuje CD-Text a vkládá mezi skladby dvousekundové pauzy.'))

        def on_track(i):
            ctl.progress(0.4 + 0.6 * (i - 1) / len(pcms), tr('Zapisuji skladbu {n} z {m}').format(n=i, m=len(pcms)))
        rc, out, cancelled = winplat.run_burn_script(winplat.audio_burn_script(dev, pcms, eject_after), dev,
                                                     ctl.log, ctl.cancelled, on_track=on_track)
        if cancelled:
            raise Cancelled()
        if rc != 0 or "DF:DONE" not in out:
            raise TaskError(tr('Vypalování selhalo. {tail}').format(tail=winplat.friendly(out, dev)))
        return {"message": tr('Audio CD bylo vypáleno ({n} skladeb, {t}).').format(n=len(pcms), t=audio.fmt_time(total))}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def task_audio_burn(ctl, files, dev, speed="auto", gap=2.0, title="", performer="", dummy=False, eject_after=True):
    """Audio CD ze souborů MP3/FLAC/WAV/OGG… (cdrdao, CD-Text)."""
    files = [f for f in files if os.path.exists(f)]
    if not files:
        raise TaskError(tr('Přidejte aspoň jednu skladbu.'))
    ctl.progress(None, tr('Zjišťuji délku skladeb…'))
    infos = [audio.probe(f) for f in files]
    total = sum(i["duration"] for i in infos)
    drive = drives.drive_info(dev)
    level, text = burner.check_media(drive, int(total * audio.CD_BYTES_PER_SEC), True)
    if level != "ok":
        raise TaskError(text)
    if plat.IS_WIN:
        return _win_audio_burn(ctl, files, infos, total, dev, drive, eject_after)
    if drive.get("kind") != "cd":
        raise TaskError(tr('Audio CD lze vypálit jen na CD-R nebo CD-RW.'))
    if total > audio.CD_MAX_SECONDS + 1:
        raise TaskError(tr('Skladby jsou dlouhé {t} min, na CD se vejde nejvýše 80 minut.').format(t=int(total // 60)))
    tmp = _tmpdir("audio-")
    try:
        tracks, done = [], 0.0
        for n, (f, inf) in enumerate(zip(files, infos), 1):
            ctl.log(tr('Převádím {name}').format(name=os.path.basename(f)))
            wav = os.path.join(tmp, f"{n:02d}.wav")
            base = done / max(total, 1)

            def pr(fr, inf=inf, base=base):
                ctl.progress(0.4 * (base + fr * inf["duration"] / max(total, 1)),
                             tr('Převádím skladby… {n}/{m}').format(n=n, m=len(files)))
            audio.to_wav(f, wav, inf["duration"], pr, ctl.cancelled)
            done += inf["duration"]
            tracks.append({"wav": wav, "title": inf["title"], "artist": inf["artist"]})
        toc = audio.write_toc(tracks, os.path.join(tmp, "disc.toc"), title, performer, gap)
        ctl.log(tr('Vypaluji audio CD ({n} skladeb, {t})…').format(n=len(tracks), t=audio.fmt_time(total)))

        def on_prog(w, t, sp):
            txt = tr('Zapsáno {w} z {t} MB').format(w=w, t=t)
            if sp:
                txt += f" · {sp:g}×"
            ctl.progress(0.4 + 0.6 * (w / t if t else 0), txt)
        burner.burn(toc, dev, speed, "sao", dummy, eject_after and not dummy, on_progress=on_prog,
                    on_text=ctl.log, cancel=ctl.cancelled)
        if dummy:
            return {"message": tr('Testovací vypálení proběhlo bez chyb (nic nebylo zapsáno).')}
        return {"message": tr('Audio CD bylo vypáleno ({n} skladeb, {t}).').format(n=len(tracks), t=audio.fmt_time(total))}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def task_audio_rip(ctl, dev, outdir, fmt="mp3", quality="V0", album="", artist="", titles=None, artists=None, year="", genre=""):
    """Audio CD → MP3 / FLAC / OGG / WAV."""
    info = drives.drive_info(dev)
    if not info["has_media"]:
        raise TaskError(tr('V mechanice není žádný disk.'))
    if not info.get("audio_tracks"):
        raise TaskError(tr('Vložený disk není audio CD.'))
    if fmt != "wav" and not audio.which("ffmpeg"):
        raise TaskError(tr('Chybí nástroj „ffmpeg“ (balíček „ffmpeg“).'))
    ctl.progress(None, tr('Čtu obsah disku…'))
    res = audio.rip_tracks(dev, outdir, fmt, quality, album, artist, titles=titles, artists=artists, year=year,
                           genre=genre, on_progress=lambda f: ctl.progress(f, tr('Čtu a kóduji… {p} %').format(p=int(f * 100))),
                           on_text=ctl.log, cancel=ctl.cancelled)
    return {"path": "", "folder": res["folder"], "files": res["files"],
            "message": tr('Hotovo: {n} skladeb uloženo do {folder}.').format(n=len(res["files"]), folder=res["folder"])}


def task_video_dvd(ctl, files, label, dev="", standard="pal", speed="auto", verify=True, eject_after=True,
                   dummy=False, save_iso=""):
    """DVD-Video z video souborů (MP4, AVI, MKV…)."""
    files = [f for f in files if os.path.exists(f)]
    if not files:
        raise TaskError(tr('Přidejte aspoň jedno video.'))
    for tool, pkg in (("ffmpeg", "ffmpeg"), ("dvdauthor", "dvdauthor")):
        if not audio.which(tool):
            raise TaskError(tr('Chybí nástroj „{tool}“ (balíček „{pkg}“).').format(tool=tool, pkg=pkg))
    if not save_iso:
        level, text = burner.check_media(drives.drive_info(dev), 4_000_000_000)
        if level != "ok":
            raise TaskError(text)
    ctl.progress(None, tr('Zjišťuji délku videí…'))
    infos = [dvdvideo.probe(f) for f in files]
    total = sum(i["duration"] for i in infos)
    kbps = dvdvideo.video_kbps(total)
    if not kbps:
        raise TaskError(tr('Videa jsou dlouhá {t} min – na jedno DVD se vejde nejvýše asi {m} minut.').format(
            t=int(total // 60), m=dvdvideo.max_minutes()))
    est = total * (kbps + dvdvideo.AUDIO_KBPS) / 8 * 1000
    tmp = _tmpdir("dvd-")
    try:
        if dvdvideo.free_space(tmp) < est * 2.3:
            raise TaskError(tr('Na disku není dost místa pro dočasné soubory (potřeba asi {need}).').format(
                need=human_size(int(est * 2.3))))
        movies, done = [], 0.0
        for n, (f, inf) in enumerate(zip(files, infos), 1):
            ctl.log(tr('Kóduji {name} ({kbps} kb/s)').format(name=os.path.basename(f), kbps=kbps))
            mpg = os.path.join(tmp, f"film{n:02d}.mpg")
            base = done / max(total, 1)

            def pr(fr, inf=inf, base=base, n=n):
                ctl.progress(0.6 * (base + fr * inf["duration"] / max(total, 1)),
                             tr('Kóduji video {n}/{m}… {p} %').format(n=n, m=len(files), p=int((base + fr * inf["duration"] / max(total, 1)) * 100)))
            audio.ffmpeg_run(dvdvideo.ffmpeg_command(f, mpg, standard, kbps), inf["duration"], pr, ctl.log, ctl.cancelled)
            done += inf["duration"]
            movies.append((mpg, inf["duration"]))
        ctl.progress(0.62, tr('Vytvářím strukturu DVD…'))
        ctl.log(tr('Vytvářím strukturu DVD…'))
        dest = os.path.join(tmp, "dvd")
        dvdvideo.author(movies, dest, standard, tmp, ctl.log, ctl.cancelled)
        for mpg, _d in movies:
            os.unlink(mpg)
        iso = os.path.join(tmp, "dvd.iso")
        mkiso.folder_to_iso(dest, iso, label or "DVD_VIDEO",
                            on_progress=lambda f: ctl.progress(0.65 + 0.1 * f, tr('Vytvářím ISO…')),
                            on_text=ctl.log, cancel=ctl.cancelled, dvd_video=True)
        shutil.rmtree(dest, ignore_errors=True)
        return _burn_or_save(ctl, iso, dev, save_iso, speed, "sao", verify, eject_after, dummy, (0.75, 1.0))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def task_dvd_to_video(ctl, source, outdir, vts_list, settings, gpu="auto", name=""):
    """DVD (disk / ISO / složka VIDEO_TS) → MP4, MKV nebo AVI (H.264 nebo Xvid), na GPU nebo CPU."""
    if not audio.which("ffmpeg"):
        raise TaskError(tr('Chybí nástroj „ffmpeg“ (balíček „ffmpeg“).'))
    ext = "." + settings.get("container", "mp4")
    os.makedirs(outdir, exist_ok=True)
    base = safe_name(name) if name else safe_name(os.path.splitext(os.path.basename(source.rstrip("/")))[0] or tr('Disk'))
    ctl.progress(None, tr('Otevírám DVD…'))
    outputs = []
    probe_results = {}
    with dvdrip.opened(source) as vts:
        allt = {t["vts"]: t for t in dvdrip.titles(vts)}
        chosen = [allt[v] for v in vts_list if v in allt]
        if not chosen:
            raise TaskError(tr('Nebyl vybrán žádný titul.'))
        for t in chosen:
            t["duration"] = dvdrip.probe_duration(t["files"])
            if dvdrip.looks_encrypted(t["files"]):
                raise TaskError(tr('Disk je chráněný proti kopírování (CSS). DiskForge ochranu neobchází, '
                                   'takový disk nelze převést. Funguje to u vlastních a nechráněných DVD.'))
        total = sum(t["duration"] for t in chosen) or 1
        done = 0.0
        for n, t in enumerate(chosen, 1):
            stem = base if len(chosen) == 1 else f"{base} - " + tr('titul {n}').format(n=n)
            dst = unique_path(outdir, stem, ext)
            ctl.log(tr('Titul {n}/{m}: {d}').format(n=n, m=len(chosen), d=dvdrip.describe(t)))
            st = dict(settings, _probe_results=probe_results)
            if st.get("audio_all"):
                st["audio_streams"] = ["0:a?"]
            else:
                st["audio_streams"] = ["0:a:0?"]
            frac0 = done / total

            def pr(f, t=t, frac0=frac0, n=n, m=len(chosen)):
                p = frac0 + f * t["duration"] / total
                ctl.progress(p, tr('Kóduji titul {n}/{m}… {p} %').format(n=n, m=m, p=int(p * 100)))
            used = transcode.convert(t["files"], dst, st, t["duration"], gpu, pr, ctl.log, ctl.cancelled)
            done += t["duration"]
            if not os.path.isfile(dst) or os.path.getsize(dst) == 0:
                raise TaskError(tr('Převod nevytvořil platný soubor.'))
            if os.path.getsize(dst) < 10_000 and not transcode.has_frame(dst):
                raise TaskError(tr('Převod nevytvořil platný soubor.'))
            ctl.log(tr('Hotovo: {f} ({s}), kodér {g}').format(f=os.path.basename(dst), s=human_size(os.path.getsize(dst)),
                                                              g=transcode.gpu_label(used)))
            outputs.append(dst)
    return {"files": outputs, "folder": outdir, "message": tr('Převedeno titulů: {n}. Uloženo do {folder}.').format(
        n=len(outputs), folder=outdir)}
