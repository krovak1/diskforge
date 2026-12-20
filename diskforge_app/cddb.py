"""Názvy skladeb audio CD z internetu: MusicBrainz (disc ID) a CDDB (GnuDB, kompatibilní s FreeDB)."""
import base64
import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from .i18n import tr

UA = "DiskForge/2.0 (https://github.com/krovak1/diskforge)"
GNUDB = "https://gnudb.gnudb.org/~cddb/cddb.cgi"
MUSICBRAINZ = "https://musicbrainz.org/ws/2/discid/"
TOC_LINE = re.compile(r"^\s*(\d+)\.\s+(\d+)\s+\[[^\]]*\]\s+(\d+)\s+\[")


def parse_toc(text):
    """Z výstupu 'cdparanoia -Q' udělá dict(tracks=[(číslo, délka, začátek)], leadout) – vše v sektorech."""
    tracks = [(int(m.group(1)), int(m.group(2)), int(m.group(3)))
              for m in (TOC_LINE.match(l) for l in text.splitlines()) if m]
    if not tracks:
        return None
    num, ln, begin = tracks[-1]
    return {"tracks": tracks, "leadout": begin + ln}


def offsets(toc):
    return [b + 150 for _n, _l, b in toc["tracks"]], toc["leadout"] + 150


def _digit_sum(n):
    return sum(int(c) for c in str(n))


def cddb_id(toc):
    offs, lead = offsets(toc)
    n = sum(_digit_sum(o // 75) for o in offs)
    t = lead // 75 - offs[0] // 75
    return "%08x" % (((n % 255) << 24) | (t << 8) | len(offs))


def musicbrainz_id(toc):
    offs, lead = offsets(toc)
    first, last = toc["tracks"][0][0], toc["tracks"][-1][0]
    sha = hashlib.sha1()
    sha.update(b"%02X%02X%08X" % (first, last, lead))
    table = {n: o for (n, _l, _b), o in zip(toc["tracks"], offs)}
    for i in range(1, 100):
        sha.update(b"%08X" % table.get(i, 0))
    return base64.b64encode(sha.digest()).decode().replace("+", ".").replace("/", "_").replace("=", "-")


def fetch(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json, text/plain"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _credit(parts):
    return "".join((p.get("name", "") + p.get("joinphrase", "")) for p in (parts or []))


def lookup_musicbrainz(toc, get=fetch):
    disc = musicbrainz_id(toc)
    url = MUSICBRAINZ + urllib.parse.quote(disc) + "?fmt=json&inc=recordings+artist-credits"
    try:
        data = json.loads(get(url))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return []
        raise
    out = []
    for rel in data.get("releases", []):
        for med in rel.get("media", []):
            if not any(d.get("id") == disc for d in med.get("discs", [])):
                continue
            tr_list = med.get("tracks", [])
            if len(tr_list) != len(toc["tracks"]):
                continue
            artist = _credit(rel.get("artist-credit"))
            out.append({"source": "MusicBrainz", "album": rel.get("title", ""), "artist": artist,
                        "year": (rel.get("date") or "")[:4], "genre": "",
                        "titles": [t.get("title", "") for t in tr_list],
                        "artists": [_credit(t.get("artist-credit")) or artist for t in tr_list]})
    return out


def _cddb_cmd(cmd, get):
    q = urllib.parse.urlencode({"cmd": cmd, "hello": "user localhost DiskForge 2.0", "proto": "6"})
    return get(GNUDB + "?" + q).replace("\r", "")


def parse_cddb_read(text):
    fields = {}
    for line in text.splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            fields[k] = fields.get(k, "") + v
    titles = []
    i = 0
    while f"TTITLE{i}" in fields:
        titles.append(fields[f"TTITLE{i}"].strip())
        i += 1
    dt = fields.get("DTITLE", "")
    artist, album = (dt.split(" / ", 1) + [""])[:2] if " / " in dt else ("", dt)
    artists = []
    for t in titles:                                    # kompilace: „Interpret / Název“ u každé stopy
        artists.append("")
    if titles and all(" / " in t for t in titles) and artist.lower().startswith("various"):
        artists = [t.split(" / ", 1)[0] for t in titles]
        titles = [t.split(" / ", 1)[1] for t in titles]
    artists = [a or artist for a in artists]
    return {"source": "CDDB", "album": album.strip(), "artist": artist.strip(), "year": fields.get("DYEAR", "").strip(),
            "genre": fields.get("DGENRE", "").strip(), "titles": titles, "artists": artists}


def lookup_cddb(toc, get=fetch):
    offs, lead = offsets(toc)
    disc = cddb_id(toc)
    cmd = f"cddb query {disc} {len(offs)} " + " ".join(str(o) for o in offs) + f" {lead // 75}"
    resp = _cddb_cmd(cmd, get)
    lines = [l for l in resp.splitlines() if l.strip()]
    if not lines:
        return []
    code = lines[0][:3]
    hits = []
    if code == "200":
        p = lines[0].split(" ", 3)
        hits.append((p[1], p[2]))
    elif code in ("210", "211"):
        for l in lines[1:]:
            if l.strip() == ".":
                break
            p = l.split(" ", 2)
            if len(p) >= 2:
                hits.append((p[0], p[1]))
    out = []
    for cat, did in hits[:5]:
        text = _cddb_cmd(f"cddb read {cat} {did}", get)
        r = parse_cddb_read(text)
        if r["titles"] and len(r["titles"]) == len(offs):
            out.append(r)
    return out


def lookup(toc, get=fetch):
    """Zkusí MusicBrainz, potom CDDB. Vrací seznam kandidátů (může být prázdný). Chyba sítě → RuntimeError."""
    results, errors = [], []
    for fn in (lookup_musicbrainz, lookup_cddb):
        try:
            results += fn(toc, get)
        except (urllib.error.URLError, OSError, ValueError) as e:
            errors.append(str(getattr(e, "reason", e)))
    if not results and len(errors) == 2:
        raise RuntimeError(tr('Nelze se připojit k databázi názvů ({err}). Zkontrolujte připojení k internetu.').format(err=errors[0]))
    return results
