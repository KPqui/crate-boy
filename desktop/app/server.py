"""
Crate Boy - local server. Opens the UI in its own window, runs only on this PC (127.0.0.1).
"""
import collections
import csv
import datetime as dt
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import uuid
import webbrowser
import xml.etree.ElementTree as ET
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse, unquote

APP = Path(__file__).resolve().parent
BASE = APP.parent
IN = BASE / "IN"
OUT = BASE / "OUT"
DATA = OUT / ".crateboy"
SESS = DATA / "sessions"
for d in (IN, OUT, DATA, SESS):
    d.mkdir(parents=True, exist_ok=True)

# pythonw has no console: send all output to a log file
_log = open(DATA / "log.txt", "a", encoding="utf-8", buffering=1)
if sys.stdout is None or not sys.stdout.isatty():
    sys.stdout = sys.stderr = _log

sys.path.insert(0, str(APP))
import engine as E  # noqa: E402
import intake as I  # noqa: E402
import trackid as T  # noqa: E402
import sync as G  # noqa: E402
import rbread as RR  # noqa: E402
import devices as DV  # noqa: E402
import mastering as MS
import quality as Q  # noqa: E402
import listen as LS  # noqa: E402

PHONE = OUT / "phone"
PHONE.mkdir(parents=True, exist_ok=True)
LEGEND_FILE = DATA / "legend.json"


E.load_private(LEGEND_FILE)

PORT = 8818
VERSION = (Path(__file__).resolve().parent / "VERSION").read_text().strip() if (Path(__file__).resolve().parent / "VERSION").exists() else "dev"
AUDIO = {".m4a", ".mp3", ".wav", ".aac", ".ogg", ".flac", ".3gp", ".amr", ".opus", ".wma", ".mp4"}
MODELS = {"accurate": "large-v3", "fast": "small", "turbo": "large-v3-turbo"}
LEVELS = ["CRATE ROOKIE", "DIGGER", "SELECTOR", "CRATE KEEPER", "SELECTA", "RECORD SAGE", "CRATE WIZARD"]
HIGHER = [(250, "VINYL PROPHET"), (500, "GROOVE ORACLE"), (1000, "WAX LEGEND")]      # tracks needed, on top of LEVELS

LOCK = threading.RLock()
STATE = {"lib": None, "lib_error": "", "live": None, "job": {"state": "idle"}, "ping": time.time()}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ---------------------------------------------------------------- library
def library():
    """The collection as Crate Boy knows it: read from Rekordbox directly if that is on and works, else the newest export."""
    with LOCK:
        x, live = xml_library(), STATE["live"]
        if live is None:
            return x
        if live.xml is not x:                       # a new export knows more tracks by their number
            live = STATE["live"] = LiveLibrary(live.rows, x, live.lists)
        return live


def path_key(p):
    return str(p).replace("\\", "/").rstrip("/").lower()


class LiveLibrary(E.Library):
    """Rekordbox's own track list in the same form as an export. A track keeps the number it has in the export (found by
    its file), so ratings, sessions and the import file all mean the same track."""
    def __init__(self, rows, xml, lists=()):
        self.rows, self.xml, self.lists, self.own = rows, xml, list(lists), {}       # own: Rekordbox's number -> track
        self.path, self.mtime = Path("Rekordbox"), time.time()
        nums = {path_key(track_file(t)): t.get("TrackID") for t in (xml.tracks if xml else [])}
        self.tracks, self.alias, self.known = [], {}, 0       # alias: number before the export knew it -> number now
        for r in rows:
            d = dict(zip(RR.FIELDS, r))
            own, num = "rb" + str(d["id"]), nums.get(path_key(d["path"]))
            if num:
                self.alias[own] = num
                self.known += 1
            p = str(d["path"]).replace("\\", "/")
            t = ET.Element("TRACK", {k: str(d[k] if d[k] is not None else "") for k in
                                     ("Name", "Artist", "Album", "Genre", "Comments", "Tonality", "DateAdded", "TotalTime")})
            t.set("TrackID", num or own)
            t.set("Rating", str(51 * int(d["Rating"] or 0)))
            t.set("AverageBpm", f"{(d['AverageBpm'] or 0) / 100:.2f}")
            t.set("Location", "file://localhost" + ("" if p.startswith("/") else "/") + urllib.parse.quote(p, safe="/:"))
            t.set("Size", str(d.get("Size") or 0))
            t.set("Year", str(d.get("Year") or 0))
            self.own[str(d["id"])] = t
            self.tracks.append(t)
        self.by_id = {t.get("TrackID"): t for t in self.tracks}
        self._norm = [(E.norm(t.get("Name")), E.norm(t.get("Artist")), t) for t in self.tracks]
        self.h = self.health()


# ---------------------------------------------------------------- reading Rekordbox directly (a copy, never the original)
RB = {"state": "off", "msg": "", "at": 0.0, "seen": 0.0, "sig": None, "now": False}      # at: last read, seen: last look


def rb_direct(on):
    st = settings()
    st["rb_direct"] = bool(on)
    E.save_json(DATA / "settings.json", st)
    RB.update(state="starting" if on else "off", msg="", sig=None, now=bool(on), at=0.0)
    if not on:
        STATE["live"] = None


def console_python():
    py = Path(sys.executable)
    return str(py.with_name("python.exe") if py.name.lower() == "pythonw.exe" and py.with_name("python.exe").exists() else py)


def rb_read():
    """One look at Rekordbox. Changes the collection only if something in it is different."""
    db = rb_master_db()
    if db is None:
        raise RuntimeError("no Rekordbox 6 or 7 database found on this PC")
    flags = {"creationflags": 0x08000000} if os.name == "nt" else {}
    sig = RR.signature(db)
    for attempt in (1, 2):
        with tempfile.TemporaryDirectory(prefix="crateboy-") as tmp:
            out = Path(tmp) / "tracks.json"
            subprocess.run([console_python(), str(APP / "rbread.py"), str(db), str(out)], capture_output=True, timeout=180, **flags)
            res = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {"error": "the reader stopped unexpectedly"}
        if not res.get("install") or attempt == 2:
            break
        if sys.version_info < (3, 11):
            raise RuntimeError("this needs Python 3.11 or newer")
        RB.update(state="installing", msg="")
        r = subprocess.run([console_python(), "-m", "pip", "install", RR.PACKAGE], capture_output=True, text=True, timeout=600, **flags)
        log("rekordbox reader install", r.returncode, r.stdout[-300:], r.stderr[-300:])
        if r.returncode:
            raise RuntimeError("the reader could not be installed: " + (r.stderr.strip().splitlines() or ["?"])[-1][:200])
    if res.get("error"):
        raise RuntimeError(res["error"])
    rows, x = res["rows"], xml_library()
    if not rows:
        raise RuntimeError("Rekordbox's collection is empty")
    old = STATE["live"]
    if old is None or old.rows != rows:
        new = LiveLibrary(rows, x, res.get("lists") or [])
        if x and len(x.tracks) >= 20 and new.known < 0.3 * min(len(x.tracks), len(rows)):
            raise RuntimeError("Rekordbox holds another collection than your last export. Export once from Rekordbox into IN")
        with LOCK:
            if settings().get("rb_direct"):             # not switched off meanwhile
                STATE["live"] = new
        log("rekordbox read directly:", len(rows), "tracks")
    else:
        old.lists = res.get("lists") or []
    if res.get("lists_error"):
        log("rekordbox playlists not read:", res["lists_error"])
    RB.update(state="ok", msg="", sig=sig, at=time.time())


def rb_loop():
    """Looks when Rekordbox wrote something, at most once a minute. If it fails, the last export is used instead."""
    tried = 0.0
    while True:
        try:
            if settings().get("rb_direct"):
                db, now = rb_master_db(), RB["now"]
                if now or time.time() - tried > (60 if RB["state"] == "ok" else 300) and (RB["state"] != "ok" or RR.signature(db) != RB["sig"]):
                    tried, RB["now"] = time.time(), False
                    rb_read()
                if RB["state"] == "ok":
                    RB["seen"] = time.time()
        except Exception as ex:
            log("reading rekordbox failed", ex)
            RB.update(state="error", msg=str(ex) or type(ex).__name__)
            STATE["live"] = None
        time.sleep(2)


def rb_info():
    L = STATE["live"]
    return {"state": RB["state"], "msg": RB["msg"], "n": len(L.tracks) if L else 0,
            "at": dt.datetime.fromtimestamp(RB["seen"] or RB["at"]).isoformat(timespec="seconds") if RB["at"] else ""}


def xml_library():
    """The newest collection export in IN. The import file is always made from this one: only an export has the cues."""
    with LOCK:
        p = E.find_library(IN)
        lib = STATE["lib"]
        if p is None:
            STATE.update(lib=None, lib_error="")
            return None
        if lib is None or lib.path != p or lib.mtime != p.stat().st_mtime:
            try:
                lib = E.Library(p)
                lib.h = lib.health()
                STATE.update(lib=lib, lib_error="")
                log("library loaded", p.name, len(lib.tracks))
            except Exception as ex:  # broken export
                STATE.update(lib=None, lib_error=f"Could not read {p.name}: {ex}")
                return None
        return STATE["lib"]


# ---------------------------------------------------------------- damaged files, daily backup
BACKUPS = OUT / "backups"
BACKUP = {"error": ""}


def damaged():
    """Files that cannot be read right now (looked at again each time, so a repaired one drops out by itself)."""
    for p in list(E.DAMAGED):
        try:
            E.load_json(p, None)
        except E.DamagedFile:
            pass
    return sorted(p.name for p in E.DAMAGED)


def backup():
    """One zip per day of everything Crate Boy knows (not the audio), the last 14 are kept. While a file is
    damaged nothing is added or thrown away, so the good copies stay."""
    dst = BACKUPS / f"crateboy-{E.today()}.zip"
    if dst.exists():
        return
    try:
        BACKUPS.mkdir(exist_ok=True)
        files = [p for p in DATA.rglob("*") if p.is_file() and p.relative_to(DATA).parts[0] != "window"
                 and p.suffix in (".json", ".jsonl", ".csv", ".txt") and p.name != "log.txt"]
        for p in files:
            if p.suffix == ".json":
                try:
                    E.load_json(p, None)
                except E.DamagedFile as ex:
                    log("backup:", ex)
        if E.DAMAGED:
            BACKUP["error"] = "no new backup while a file is damaged, the older ones are kept"
            return
        tmp = dst.with_suffix(".tmp")
        with SESS_LOCK, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for p in files + [OUT / "descriptions.csv"]:
                if p.exists():
                    z.write(p, p.relative_to(OUT))
        tmp.replace(dst)
        for old in sorted(BACKUPS.glob("crateboy-????-??-??.zip"))[:-14]:
            old.unlink()
        BACKUP["error"] = ""
        log("backup", dst.name)
    except Exception as ex:
        BACKUP["error"] = f"the backup failed: {ex}"
        log("backup failed", traceback.format_exc())


def backup_loop():
    while True:
        backup()
        time.sleep(600)


def backup_info():
    z = sorted(BACKUPS.glob("crateboy-????-??-??.zip"))
    return {"last": z[-1].stem[9:] if z else "", "n": len(z), "error": BACKUP["error"], "dir": str(BACKUPS), "data": str(DATA)}


# ---------------------------------------------------------------- sessions / cards
def all_sessions(strict=False):
    """Every session. A damaged one is left out (and reported), or stops the work if strict."""
    for p in sorted(SESS.glob("*.json"), reverse=True):
        try:
            s = E.load_json(p, None)
        except E.DamagedFile:
            if strict:
                raise
            continue
        if s:
            yield s


def card_when(c, s):
    """When this rating was made, as local ISO time: the newest one wins in the import file."""
    if c.get("at"):
        return c["at"]
    created = (s or {}).get("created") or ""
    m = re.match(r"(\d\d)\.(\d\d) (\d\d:\d\d:\d\d)$", c.get("t") or "")       # desk and phone notes: "31.12 23:59:00"
    if m and created:
        at = f"{created[:4]}-{m[2]}-{m[1]}T{m[3]}"
        return at if at[:10] <= created[:10] else f"{int(created[:4]) - 1}{at[4:]}"     # noted before New Year
    m = re.match(r"(\d+):(\d\d):(\d\d)$", c.get("t") or "")                            # a recording: time since its start
    if m and created:
        return (dt.datetime.fromisoformat(created) + dt.timedelta(hours=int(m[1]), minutes=int(m[2]), seconds=int(m[3]))).isoformat()
    return created


def settings():
    return E.load_json(DATA / "settings.json", {"model": "accurate", "language": "en", "sound": True})


def new_card(text, t=""):
    d = E.draft_from_note(text)
    c = {"id": uuid.uuid4().hex[:6], "t": t, "text": text, "status": "new", "exported": False,
         "source": "draft", **d, "match": None, "cands": []}
    rematch(c)
    return c


def rematch(c, force=False):
    lib = library()
    if lib is None:
        return
    if c.get("match") and not force:
        return
    if not (c.get("title") or c.get("artist") or c.get("text")):
        return
    text = " ".join(x for _, x in (c.get("said") or [])) or c.get("text", "")
    c["cands"] = lib.find_in_speech(text, c.get("title", ""), c.get("artist", ""))
    sure = E.Library.sure_speech(c["cands"])
    c["match"] = sure


def cards_from_notes(notes, playing=None):
    """Notes -> one draft card per track. Afterthoughts/rambling join the track before; tests are dropped."""
    cards = []
    for tr in E.segment_notes(notes, playing):
        text = " ".join(x for _, x in tr["said"])
        c = new_card(text, tr["t"])
        c["said"] = tr["said"]
        if tr.get("play"):                      # no track named: the one that was playing on the phone
            heard = c["match"]
            c.update(title=tr["play"][0], artist=tr["play"][1], match=None)
            c["match"] = exact_track(c)
            if not c["match"]:
                rematch(c)
                c["note"] = "The track that was playing is not in your collection just once: please check"
            if heard and (c["match"] or {}).get("trackid") != heard["trackid"]:
                c["note"] = f"You may mean {heard['name']}, but this one was playing"
        if re.search(r"(?i)\bgrid\b", text):
            c["flags"] = ["grid"]
        if c.get("match"):
            pass                            # the track was found in what you said: nothing to flag
        elif tr["orphan"]:
            c["note"] = "No track name heard - an add-on to an earlier track, or rambling?"
        elif not (c.get("title") or "").strip():
            c["note"] = "Couldn't pick out the title"
        prev = next((x for x in reversed(cards) if (x.get("title") or "").strip()), None)
        if prev and c.get("title") and E.norm(prev["title"]) == E.norm(c["title"]):
            # same track named again (e.g. said twice): merge into the earlier card instead of a duplicate
            prev["said"] += c["said"]
            merged = E.draft_from_note(" ".join(x for _, x in prev["said"]))
            for k in ("rating", "tags", "genre_spec"):
                prev[k] = merged[k]
            prev["text"] = " ".join(x for _, x in prev["said"])
            continue
        cards.append(c)
    for c in cards:
        auto_keep(c)
    return cards


def auto_keep(c):
    """The owner doesn't want to check every card: a card whose track was found for sure and that has stars
    is kept right away. CARDS then only stops at the cards that really need a look."""
    if c.get("status") != "new" or c.get("exported"):
        return
    if c.get("match") is None and (c.get("title") or c.get("artist")):
        rematch(c, force=True)
    if c.get("match") and c.get("rating") is not None and not c.get("note"):
        c["status"] = "keep"
        c["auto"] = True


def exact_track(c):
    """The one track in the collection with exactly this title and artist (only capitals and spaces may differ).
    None if there is none, or more than one."""
    lib = library()
    if lib is None or not c.get("title") or not c.get("artist"):
        return None
    key = lambda a, t: (" ".join((a or "").lower().split()), " ".join((t or "").lower().split()))
    if getattr(lib, "_exact", None) is None:
        lib._exact = collections.defaultdict(list)
        for t in lib.tracks:
            lib._exact[key(t.get("Artist"), t.get("Name"))].append(t)
    hit = lib._exact.get(key(c["artist"], c["title"])) or []
    return dict(lib.info(hit[0]), score=1.0) if len(hit) == 1 else None


def tap_card(i):
    """A tapped rating (inbox item) as a card: taken exactly as entered."""
    tp = i["tap"]
    c = {"id": uuid.uuid4().hex[:6], "pid": i.get("pid") or i["id"], "t": f"{i['day'][8:10]}.{i['day'][5:7]} {i['t']}", "at": f"{i['day']}T{i['t']}",
         "text": i["text"], "status": "new", "exported": False, "source": "tap", "fix": bool(i.get("fixes")), "title": tp["title"],
         "artist": tp["artist"], "rating": tp["rating"], "tags": tp["tags"], "genre_spec": tp["genre_spec"], "misc": tp.get("misc") or "",
         "match": None, "cands": []}
    tap_ready(c)
    return c


def tap_ready(c):
    """Title and artist exactly one track of the collection, with stars and no remark to read: nothing left to check."""
    m = exact_track(c)
    if m and c.get("rating") is not None and not c.get("misc"):
        c.update(match=m, status="keep", auto=True)
        return True
    rematch(c)
    return False


def note_cards(day, items):
    """The spoken notes of one day as cards, worked out again with every new, corrected or deleted note, so an add-on lands
    on its track. A card you changed, or that is in Rekordbox, stays as it is."""
    sid = day.replace("-", "") + "-notes"
    s = E.load_json(SESS / f"{sid}.json", None) or {
        "id": sid, "name": f"Notes {day[8:10]}.{day[5:7]}.", "created": day + "T00:00", "source": "desk", "cards": [], "notes": []}
    if any(c.get("exported") for c in s["cards"]):
        rb_unburn()                                     # not imported yet: comes back out, so the add-on goes along
        s = E.load_json(SESS / f"{sid}.json", None) or s
    s["notes"] = [[f"{day[8:10]}.{day[5:7]} {i['t']}", i["text"]] for i in sorted(items, key=lambda i: i["t"])
                  if i.get("auto") and i["day"] == day and i["text"] != "(heard nothing)"]
    mine = [c for c in s["cards"] if c.get("exported") or c.get("edited") or c.get("held") or c["status"] not in ("new", "keep")]
    heard = {tuple(x) for c in mine for x in c.get("said") or []}
    names = {E.norm(c.get("title") or "") for c in mine} - {""}
    old = {json.dumps(c.get("said")): c for c in s["cards"] if c not in mine}
    cards = []
    playing = {(f"{day[8:10]}.{day[5:7]} {i['t']}", i["text"]): tuple(i["playing"]) for i in items if i.get("playing")}
    for c in cards_from_notes(s["notes"], playing):
        more = [x for x in c["said"] if tuple(x) not in heard]
        if not more:
            continue
        if len(more) < len(c["said"]) or E.norm(c.get("title") or "") in names:
            c.update(note="You said more about this track after you sorted it", status="new", auto=False)
        cards.append(old.get(json.dumps(c["said"])) or c)
    stay = {c["id"] for c in mine + cards}
    s["replaced"] = s.get("replaced", []) + [c["id"] for c in s["cards"] if c["id"] not in stay]      # an open window must not bring them back
    s["cards"] = mine + cards
    save_session(s)


def pile(most=50):
    """Every card that needs a look, from all sessions, newest first. Tracks you do not own yet wait silently."""
    out = []
    for s in sorted(all_sessions(), key=lambda s: s.get("created") or "", reverse=True):
        out += [dict(c, sid=s["id"], of=s["name"]) for c in s["cards"] if c["status"] == "new" and not c.get("exported")]
    for c in out[:most]:
        rematch(c)
    return {"id": "pile", "name": "ALL OPEN CARDS", "created": "", "source": "pile", "cards": out[:most], "total": len(out)}


SORTED = {"sig": None}


def auto_sort():
    """Tapped ratings and spoken notes become cards by themselves, one session per day. Certain ones are ready at once, the others wait
    in CARDS. With a new collection export, cards whose track was missing are looked at again. Waits for a collection."""
    lib = library()
    if lib is None:
        return
    with SESS_LOCK:
        items = inbox()
        for i in [i for i in items if i.get("tap") and not i.get("used")]:
            if i.get("fixes"):
                rb_unburn()                             # the first try may already sit in an import file that is still waiting
            sid = i["day"].replace("-", "") + "-taps"
            s = E.load_json(SESS / f"{sid}.json", None) or {
                "id": sid, "name": f"Ratings {i['day'][8:10]}.{i['day'][5:7]}.", "created": i["day"] + "T00:00", "source": "tap", "cards": [], "notes": []}
            c = tap_card(i)
            if i.get("fixes"):                          # FIX LAST: the first try goes, wherever it was sorted
                for o in [s, {"id": "pending", "cards": E.load_json(DATA / "pending.json", [])}] + [o for o in all_sessions() if o["id"] != sid]:
                    old = [x["id"] for x in o["cards"] if x.get("pid") == i["fixes"] and not x.get("exported")]
                    if old:
                        o["cards"] = [x for x in o["cards"] if x["id"] not in old]
                        o["replaced"] = o.get("replaced", []) + old       # an open window must not bring it back
                        if o is not s:
                            save_session(o)
            if not any(x.get("pid") and x["pid"] == c["pid"] for x in s["cards"]):
                s["cards"].append(c)
                s["notes"].append([c["t"], c["text"]])
            save_session(s)
            i["used"] = True
            E.save_json(INBOX, items)
        for day in sorted({i["day"] for i in items if i.get("auto") and not i.get("used")}):
            note_cards(day, items)
            for i in items:
                i["used"] = i.get("used") or bool(i.get("auto") and i["day"] == day)
            E.save_json(INBOX, items)
        sig = (str(lib.path), lib.mtime)
        if SORTED["sig"] == sig:
            return
        for s in list(all_sessions()) + [{"id": "pending", "cards": E.load_json(DATA / "pending.json", [])}]:
            n = 0
            for c in s["cards"]:
                if c.get("exported"):
                    continue
                m = c.get("match")
                if m and m["trackid"] not in lib.by_id and getattr(lib, "alias", {}).get(m["trackid"]):    # the export knows it now
                    m["trackid"] = lib.alias[m["trackid"]]
                    n += 1
                if m and m["trackid"].startswith("rb") and STATE["live"] is None:      # known from Rekordbox, which cannot be read right now
                    c["match"] = exact_track(c) or m
                    n += c["match"] is not m
                    continue
                if c["status"] == "keep" and m and m["trackid"] not in lib.by_id:      # gone from the collection
                    c.update(match=exact_track(c))
                    if not c["match"]:
                        c.update(status="new", auto=False)
                    n += 1
                    continue
                if c.get("held"):
                    continue
                if c.get("source") == "tap" and c["status"] == "new":
                    n += tap_ready(c)
                elif c["status"] == "pending" or (s["id"] == "pending" and c["status"] == "new"):     # you approved it, only the track was missing
                    m = exact_track(c)
                    if m:
                        c.update(match=m, status="keep", auto=True)
                        n += 1
            if n:
                save_session(s)
        SORTED["sig"] = sig


def make_session(name, cards, source, notes=None):
    s = {"id": time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4], "name": name,
         "created": dt.datetime.now().isoformat(timespec="minutes"), "source": source, "cards": cards,
         "notes": notes if notes is not None else [[c.get("t", ""), c["text"]] for c in cards]}
    E.save_json(SESS / f"{s['id']}.json", s)
    return s


def get_session(sid):
    if sid == "pile":
        return pile()
    if sid == "pending":
        cards = E.load_json(DATA / "pending.json", [])
        s = {"id": "pending", "name": "PENDING (not in crate yet)", "created": "", "source": "pending", "cards": cards}
    else:
        s = E.load_json(SESS / f"{safe(sid)}.json", None)
    if s is None:
        return None
    for c in s["cards"]:
        if not c.get("match") and c.get("status") != "skip":
            rematch(c)
    return s


def session_notes(s):
    """The raw transcript lines of a session (older sessions: rebuilt from the cards, deduplicated)."""
    if s.get("notes"):
        out, seen = [], set()
        for n in s["notes"]:
            if tuple(n) not in seen:
                seen.add(tuple(n)); out.append(n)
        return out
    f = OUT / f"{s.get('name', '')}_notes.txt"          # sessions from before v1.1: use the saved transcript
    if f.exists():
        out = []
        for line in f.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\[(.*?)\]\s*(.*)", line)
            if m:
                out.append([m.group(1), m.group(2)])
        if out:
            return out
    seen, out = set(), []
    for c in s["cards"]:
        for t, txt in c.get("said") or [[c.get("t", ""), c["text"]]]:
            if (t, txt) not in seen:
                seen.add((t, txt)); out.append([t, txt])
    return out


def save_session(s):
    if s["id"] == "pending":
        E.save_json(DATA / "pending.json", s["cards"])
    else:
        E.save_json(SESS / f"{safe(s['id'])}.json", s)


def store_cards(s):
    """Cards from the window. It may be older than what is stored here, so what changed meanwhile wins over it."""
    with SESS_LOCK:
        if s["id"] == "pile":                           # each card goes back into its own session
            for sid in {c["sid"] for c in s["cards"]}:
                o = get_session(sid)
                mine = {c["id"]: {k: v for k, v in c.items() if k not in ("sid", "of")} for c in s["cards"] if c["sid"] == sid}
                if o:
                    store_cards({**o, "cards": [mine.get(c["id"], c) for c in o["cards"]]})
            return len(s["cards"])
        srv = get_session(s["id"]) if s["id"] != "pending" else None
        if srv:
            ids = {c["id"] for c in s["cards"]}
            s["replaced"] = srv.get("replaced", [])
            s["cards"] = [c for c in s["cards"] if c["id"] not in s["replaced"]]
            s["cards"] += [c for c in srv["cards"] if c["id"] not in ids and not s.get("_rebuilt")]
            s["notes"] = srv.get("notes", s.get("notes"))
        was = {c["id"]: c for c in (srv or get_session("pending"))["cards"]}
        if not srv:                                     # the pending pile: cards that left it meanwhile stay gone, new ones stay
            mine = {c["id"] for c in s["cards"]}
            s["cards"] = [c for c in s["cards"] if c["id"] in was] + [c for k, c in was.items() if k not in mine]
        for c in s["cards"]:
            c["comment"] = E.format_tags(c["tags"])
            o = was.get(c["id"])
            if o and o.get("at"):
                c["at"] = o["at"]
            if o:                                       # what is in the import file is decided here, not by an older window
                c["exported"] = o.get("exported", False)
            if o and any(c.get(k) != o.get(k) for k in ("rating", "tags", "genre_spec", "status", "match", "title", "artist", "flags")):
                c["edited"] = True                      # yours now: later notes do not rebuild it
            if o and not c.get("exported") and any(c.get(k) != o.get(k) for k in ("rating", "tags", "genre_spec")):
                c["at"] = dt.datetime.now().isoformat(timespec="seconds")     # changed here and now
        save_session(s)
        return len(s["cards"])


def list_sessions():
    out = []
    for s in all_sessions():
        cs = s["cards"]
        out.append({"id": s["id"], "name": s["name"], "created": s["created"], "n": len(cs),
                    "done": sum(c["status"] != "new" for c in cs),
                    "ready": sum(c["status"] == "keep" and bool(c.get("match")) and not c["exported"] for c in cs),
                    "topend": sum((c["status"] == "pending" or (c["status"] == "keep" and not c.get("match")))
                                  and not c["exported"] for c in cs)})
    pend = E.load_json(DATA / "pending.json", [])
    if pend:
        out.insert(0, {"id": "pending", "name": "PENDING (not in crate yet)", "created": "", "n": len(pend),
                       "done": sum(c["status"] != "new" for c in pend),
                       "ready": sum(c["status"] == "keep" and bool(c.get("match")) for c in pend), "topend": 0})
    return out


def safe(name):
    return re.sub(r"[^\w.\- ()]", "_", Path(name).name)


# ---------------------------------------------------------------- xp
def xp():
    rows = []
    p = DATA / "history.csv"
    if p.exists():
        with open(p, encoding="utf-8", newline="") as f:
            rows = list(csv.reader(f))
    n = len(rows)
    days = sorted({r[0] for r in rows if r}, reverse=True)
    streak, d = 0, dt.date.today()
    for day in days:
        if day == d.isoformat():
            streak += 1
            d -= dt.timedelta(days=1)
        elif streak == 0 and day == (d - dt.timedelta(days=1)).isoformat():
            d -= dt.timedelta(days=1)
            streak += 1
            d -= dt.timedelta(days=1)
        else:
            break
    level = n // 25
    return {"xp": n, "level": level + 1, "title": next((t for at, t in HIGHER[::-1] if n >= at), LEVELS[min(level, len(LEVELS) - 1)]),
            "into": n % 25, "need": 25, "streak": streak,
            "today": sum(1 for r in rows if r and r[0] == E.today())}


# ---------------------------------------------------------------- transcription job
def job_set(**kw):
    with LOCK:
        STATE["job"] = {**STATE["job"], **kw}


_MODEL = {"name": None, "obj": None}
_MODEL_LOCK = threading.Lock()


def get_model(model_key):
    from faster_whisper import WhisperModel
    name = MODELS.get(model_key, "large-v3")
    with _MODEL_LOCK:
        if _MODEL["name"] != name:
            _MODEL.update(name=name, obj=WhisperModel(name, device="cpu", compute_type="int8"))
        return _MODEL["obj"]


JOBS = []


def listen(fname):
    """Write a recording from IN down, one after the other."""
    with LOCK:
        JOBS.append(fname)
        if len(JOBS) > 1:
            return
        STATE["job"] = {**STATE["job"], "state": "loading"}

    def work():
        while JOBS:
            st = settings()
            transcribe_job(JOBS[0], st.get("model", "accurate"), st.get("language", "en"))
            with LOCK:
                JOBS.pop(0)
    threading.Thread(target=work, daemon=True).start()


def session_from_file(p):
    notes = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip():
            m = re.match(r"\s*\[(.*?)\]\s*(.*)", line)
            notes.append([m.group(1), m.group(2)] if m else ["", line.strip()])
    return make_session(p.stem, cards_from_notes(notes), "text", notes)


def transcribe_job(fname, model_key, language):
    src = IN / safe(fname)
    try:
        job_set(state="loading", file=fname, progress=0, msg="Loading the speech model...", session=None)
        fake = os.environ.get("CRATEBOY_FAKE_ASR")
        notes = []
        if fake:
            for line in Path(fake).read_text(encoding="utf-8").splitlines():
                m = re.match(r"\[(.*?)\]\s*(.*)", line)
                if m:
                    notes.append([m.group(1), m.group(2)])
                    time.sleep(0.2)
                    job_set(state="running", progress=min(99, len(notes) * 10), msg=f"{len(notes)} notes found")
        else:
            try:
                import faster_whisper  # noqa: F401
            except ImportError:
                raise RuntimeError("The speech engine is not installed. Close Crate Boy and start CrateBoy.bat again.")
            name = MODELS.get(model_key, "large-v3")
            job_set(msg=f"Loading model {name} (the first time it downloads once, 0.5-3 GB)...")
            model = get_model(model_key)
            job_set(state="running", msg="Reading the recording...")
            audio = load_audio(src)
            job_set(msg="Listening for your voice...")
            segs, info = model.transcribe(
                audio, language=None if language == "auto" else language,
                vad_filter=True, vad_parameters={"min_silence_duration_ms": 1500, "threshold": 0.6},
                initial_prompt=E.VOCAB or None, condition_on_previous_text=False, beam_size=5)
            dur = max(1.0, info.duration)
            last_end = -99.0
            for s in segs:
                txt = s.text.strip()
                if txt and not E.is_hallucination(txt):
                    if notes and s.start - last_end < 1.2 and len(notes[-1][1]) < 240:
                        notes[-1][1] += " " + txt
                    else:
                        notes.append([fmt_t(s.start), txt])
                    last_end = s.end
                job_set(progress=int(100 * s.end / dur), msg=f"{len(notes)} notes found")
        for t, txt in notes:
            record_wishes(txt, "set " + Path(fname).stem)
        cards = cards_from_notes(notes)
        s = make_session(Path(fname).stem, cards, "voice", notes)
        (OUT / f"{Path(fname).stem}_notes.txt").write_text(
            "\n".join(f"[{t}] {x}" for t, x in notes), encoding="utf-8")
        job_set(state="done", progress=100, msg=f"{len(cards)} tracks ready to sort", session=s["id"])
        log("transcribed", fname, len(cards))
    except Exception as ex:
        log("transcribe failed", traceback.format_exc())
        job_set(state="error", msg=str(ex))


def load_audio(path, sr=16000):
    """Decode any audio file to 16 kHz mono float32 ourselves.
    (faster-whisper's own loader passes an option newer PyAV versions no longer accept.)"""
    import av
    import numpy as np
    chunks = []
    with av.open(str(path)) as container:
        stream = container.streams.audio[0]
        res = av.AudioResampler(format="s16", layout="mono", rate=sr)
        for frame in container.decode(stream):
            for f in res.resample(frame):
                chunks.append(f.to_ndarray().reshape(-1))
        for f in res.resample(None):
            chunks.append(f.to_ndarray().reshape(-1))
    if not chunks:
        raise RuntimeError("No audio found in that file.")
    return np.concatenate(chunks).astype(np.float32) / 32768.0


def fmt_t(t):
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}"




# ---------------------------------------------------------------- desk (hold-to-talk)
import desk as D  # noqa: E402
import numpy as np  # noqa: E402

SESS_LOCK = threading.RLock()
DESK = D.Desk(OUT / "desk", lambda p, t: desk_clip(p, t), log)
DESK_STATE = {"busy": 0, "install": "", "last": ""}


INBOX = DATA / "inbox.json"


def inbox():
    return E.load_json(INBOX, [])


class _Quiet(Exception):
    pass


WISHES = DATA / "wishes.json"


def record_wishes(text, source, when=None):
    """Remarks about the app ("Crate Boy should…") go to a wish list instead of a track. The list stays on this PC."""
    if not E.is_wish(text):
        return
    when = when or dt.datetime.now()
    with SESS_LOCK:
        w = E.load_json(WISHES, [])
        if any(x["text"] == text for x in w):
            return
        w.append({"when": when.strftime("%Y-%m-%d %H:%M"), "source": source, "text": text.strip()})
        E.save_json(WISHES, w)
    log("wish noted", text[:60])


def my_set_tracklists(most=30):
    """The owner's own sets (Track-ID 'my sets'): [{name, tracks: [{t, artist, title, to?, other?}]}], newest first. For the phone player.
    After "to" the track is over; "other" = not off your sticks (Shazam found it)."""
    out = trackid_out()
    if not out or not (out / "my sets").is_dir():
        return []
    sets = []
    for d in (out / "my sets").iterdir():
        f = d / "tracklist.csv"
        if not f.is_file():
            continue
        rows = []
        with open(f, encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                try:
                    h, m, sec = [int(x) for x in (r.get("start") or "0:0:0").split(":")]
                except ValueError:
                    continue
                rows.append({"t": h * 3600 + m * 60 + sec, "artist": r.get("artist", ""), "title": r.get("title", ""),
                             "shazam": int(r.get("hits") or 0) > 0 and r.get("providers") not in ("crate boy", "rekordbox")})
        name = d.name[:-8] if d.name.endswith("_trackid") else d.name
        sets.append({"name": name, "mtime": f.stat().st_mtime, "tracks": rows})
    sets.sort(key=lambda x: -x["mtime"])
    # where Crate Boy's listening check heard the tracks, its minutes win (they are measured, Track-ID's
    # list-only times are spread out)
    heard = {}
    for rec in E.load_json(SETS_IN, {}).values():
        tr = [t for t in rec.get("tracks") or [] if t.get("heard_at") is not None]
        if rec.get("listened") and tr:
            rows = []
            for t in sorted(tr, key=lambda t: t["heard_at"]):
                row = {"t": int(t["heard_at"]), "artist": t.get("artist", ""), "title": t.get("title", "")}
                end = t.get("heard_to") or (t["length"] and t["heard_at"] + t["length"] * 1.1 if t.get("length") else None)
                if end:                                 # 30 s on top: a fade or a filter is not the end
                    row["to"] = int(end) + 30
                rows.append(row)
            heard[rec.get("name")] = rows
    for x in sets:
        rows = x["tracks"]
        shazam = [r.pop("shazam") for r in rows]
        if x["name"] in heard:
            mine = heard[x["name"]]
            have = {E.norm(t["title"]) for t in mine}
            other = [dict(r, other=1, **({"to": rows[i + 1]["t"]} if i + 1 < len(rows) else {}))       # a partner's track, by Shazam
                     for i, r in enumerate(rows) if shazam[i] and E.norm(r["title"]) not in have
                     and not any(t["t"] <= r["t"] < t.get("to", t["t"] + 60) - 30 for t in mine)]
            x["tracks"] = sorted(mine + other, key=lambda t: t["t"])
    partners = E.load_json(PARTNERS, {})
    for x in sets:
        if partners.get(x["name"]):
            x["tracks"] = merge_partner(x["tracks"], partner_rows(partners[x["name"]]), set_secs(x["name"]))
    if most:                                    # the ones on the phone need their list there, however old they are
        there = {v["tid"][4:] for v in E.load_json(POOL_FILE, {}).values() if v["tid"].startswith("set:")}
        sets = sets[:most] + [x for x in sets[most:] if x["name"] in there]
    return [{"name": x["name"], "tracks": x["tracks"]} for x in sets]


# ---------------------------------------------------------------- b2b: the other one's list, pasted in, fills the stretches that are not yours
def partner_rows(text):
    """One track per line, "Artist - Title", numbers in front allowed."""
    out = []
    for line in (text or "").splitlines():
        line = re.sub(r"^\s*\d{1,3}[.)]\s+", "", line).strip()
        if line:
            a = re.split(r"\s+[-–—]\s+", line, maxsplit=1)
            out.append({"artist": a[0] if len(a) > 1 else "", "title": a[-1]})
    return out


def set_secs(name):
    try:
        with DV.open_audio(myset_dir() / f"{name}.mp3") as c:
            return c.duration / 1e6
    except Exception:
        return 0


def merge_partner(rows, theirs, secs):
    """Their tracks have an order but no times. One that the set already knows (Shazam) gets its real minute; the
    rest are spread over the stretches nothing else covers, and marked "est"."""
    key = lambda t: E.norm(re.sub(r"[(\[].*", "", t["title"]))
    end = {id(r): r.get("to") or (rows[i + 1]["t"] if i + 1 < len(rows) else r["t"] + 360) for i, r in enumerate(rows)}
    known = [dict(r, to=end[id(r)]) for r in rows if not (r["title"] == "ID" and r["artist"] == "ID")]
    secs = max([secs] + [r["to"] for r in known])
    wait, after, out = [], 0, []

    def place(until):
        free, at = [], after
        for r in known + [{"t": secs, "to": secs}]:
            if min(r["t"], until) - at >= 90:
                free.append((at, min(r["t"], until)))
            at = max(at, min(r["to"], until))
        if not free:                                    # no room known: between the two anchors
            free = [(after, max(until, after + len(wait)))]
        total = sum(b - a for a, b in free)
        for k, t in enumerate(wait):
            left = total * k / len(wait)
            for a, b in free:
                if left < b - a:
                    break
                left -= b - a
            out.append(dict(t, t=int(a + left), to=int(min(b, a + left + total / len(wait))), other=1, theirs=1, est=1))
        wait.clear()

    for t in theirs:
        hit = next((r for r in known if r["t"] >= after and key(r) == key(t) and not r.get("theirs") and not r.get("both")), None)
        if not hit:
            wait.append(t)
            continue
        place(hit["t"])
        if hit.get("other"):
            hit.update(theirs=1, artist=t["artist"], title=t["title"])
        else:
            hit["both"] = 1                             # on your stick too: listed once
        after = hit["to"]
    place(secs)
    return sorted(known + out, key=lambda t: t["t"])


def full_list(name):
    """The whole set in order, who played what, and a few numbers."""
    s = next((s for s in my_set_tracklists(None) if s["name"] == name), None)
    if not s:
        return {"error": "This set has no tracklist yet"}
    rows = [dict(t, who="both" if t.get("both") else "partner" if t.get("theirs") else "not your stick" if t.get("other") else "you")
            for t in s["tracks"]]
    secs = max([set_secs(name)] + [r.get("to") or r["t"] for r in rows])
    real = [r for r in rows if not (r["title"] == "ID" and r["artist"] == "ID")]
    mine = [r for r in real if r["who"] in ("you", "both")]
    them = [r for r in real if r not in mine]
    time_of = {"you": 0, "them": 0}
    runs, last = [], None
    for i, r in enumerate(rows):
        if r not in real:
            last = None
            continue
        side = "you" if r in mine else "them"
        time_of[side] += (rows[i + 1]["t"] if i + 1 < len(rows) else secs) - r["t"]
        if side != last:
            runs.append([side, 0])
        runs[-1][1] += 1
        last = side
    artists = {}
    for r in real:
        for a in re.split(r"\s*(?:,|&| x )\s*", r["artist"]):
            if a:
                artists.setdefault(E.norm(a), [a, 0])[1] += 1
    rec = next((v for v in E.load_json(SETS_IN, {}).values() if v.get("name") == name), {})
    info = {E.norm(t.get("title")): t for t in rec.get("tracks") or []}
    got = [info[E.norm(r["title"])] for r in mine if E.norm(r["title"]) in info]
    bpm = [t["bpm"] for t in got if t.get("bpm")]
    idx = _rated_index()
    stars = [x for x in (_stars_of(idx, r["artist"], r["title"]) for r in mine) if x]
    labels = {}
    for t in got:
        if t.get("label"):
            labels[t["label"]] = labels.get(t["label"], 0) + 1
    stats = [["Length", DV.nice_len(secs)], ["Tracks", f"{len(real)}: you {len(mine)}, others {len(them)}"],
             ["Time", f"you {DV.nice_len(time_of['you']) or '0 min'}, others {DV.nice_len(time_of['them']) or '0 min'}"],
             ["Average per track", f"{(time_of['you'] + time_of['them']) / max(1, len(real)) / 60:.1f} min"],
             ["Handovers", str(max(0, len(runs) - 1))],
             ["Longest run", " · ".join(f"{w} {max([n for x, n in runs if x == k] or [0])} tracks" for k, w in (("you", "you"), ("them", "others")))],
             ["Artists more than once", ", ".join(f"{a} ×{n}" for a, n in sorted(artists.values(), key=lambda v: -v[1]) if n > 1) or "none"]]
    if bpm:
        stats.append(["Your BPM", f"{min(bpm):.0f}–{max(bpm):.0f}"])
    if stars:
        stats.append(["Your stars", f"{sum(stars) / len(stars):.1f}★ on average ({len(stars)} rated)"])
    if labels:
        stats.append(["Your top labels", ", ".join(f"{a} ×{n}" for a, n in sorted(labels.items(), key=lambda v: -v[1])[:3])])
    return {"rows": rows, "stats": stats, "partner": E.load_json(PARTNERS, {}).get(name, "")}


def save_partner(name, text):
    all_ = E.load_json(PARTNERS, {})
    all_.pop(name, None)
    if partner_rows(text):
        all_[name] = str(text)[:20000]
    E.save_json(PARTNERS, all_)
    return full_list(name)


def note_lists():
    """Spoken notes that are (mostly) just track names, in the order they were said: one list per day of
    unsorted notes, plus recent sessions with open cards. Only tracks without stars yet. For the phone's LIST tab."""
    out = []
    by_day = collections.defaultdict(list)
    for i in inbox():
        if i.get("src") != "tap" and i.get("text"):
            by_day[i.get("day", "")].append([i.get("t", ""), i["text"]])
    for day in sorted(by_day, reverse=True)[:10]:
        notes = sorted(by_day[day], key=lambda x: x[0])
        tr = []
        for tk in E.segment_notes(notes):
            d = E.draft_from_note(" ".join(x for _, x in tk["said"]))
            if (d.get("title") or "").strip() and d.get("rating") is None:
                tr.append({"title": d["title"], "artist": d.get("artist", ""), "at": tk["t"]})
        if tr:
            out.append({"name": f"NOTES {day}", "kind": "notes", "tracks": tr})
    cut = (dt.datetime.now() - dt.timedelta(days=14)).isoformat(timespec="minutes")
    for ss in itertools.islice(all_sessions(), 30):
        if (ss.get("created") or "") < cut:
            continue
        tr = [{"title": c["title"], "artist": c.get("artist", ""), "at": c.get("t", "")} for c in ss.get("cards", [])
              if (c.get("title") or "").strip() and c.get("rating") is None and c.get("status") != "skip" and c.get("source") != "tap"]
        if tr:
            out.append({"name": "TO SORT: " + (ss.get("name") or ss["id"]), "kind": "notes", "tracks": tr})
    return out


def send_tracklists(link):
    """Your own set tracklists (and name-only note lists) go to the PRIVATE data repo, for the phone."""
    sets = my_set_tracklists()
    try:
        lists = note_lists()
    except Exception:
        log("note lists failed", traceback.format_exc())
        lists = []
    if not sets and not lists:
        return
    text = json.dumps({"sets": sets, "lists": lists, "couch": couch_url() if COUCH["srv"] else ""}, ensure_ascii=False)
    import hashlib
    h = hashlib.sha1(text.encode("utf-8")).hexdigest()
    mark = DATA / "tracklists_sent.txt"
    if mark.exists() and mark.read_text() == h:
        return
    link.put_file("tracklists.json", text, "set tracklists from Crate Boy")
    mark.write_text(h)
    log("tracklists sent to phone", len(sets))


# ---------------------------------------------------------------- phone lookup: your genre words + tracks to find fast
STICKS_SEEN = DATA / "pocket_sticks.json"
POCKET = {"t": 0}


def genre_items(g):
    """The owner's genre field -> [[Genre, [descriptor, ...]], ...]. Genres are Capitalised and split by ",";
    descriptors are lower case and hang on the genre before them with "/" (e.g. "Techno/hypnotic/deep, Dub")."""
    out = []
    for part in (g or "").split(","):
        for tok in [x.strip() for x in part.split("/") if x.strip()]:
            if tok[:1].isupper() or tok[:1].isdigit() or not out:
                out.append([tok[:1].upper() + tok[1:], []])
            elif tok.lower() not in out[-1][1]:
                out[-1][1].append(tok.lower())
    return out


def genre_vocab(genre_fields):
    """How often each genre, each descriptor per genre, which genres go together and the most used
    whole fields, from every genre field in the collection. For the phone's genre picker."""
    spell, gn, first, desc, pair, whole = {}, collections.Counter(), collections.Counter(), {}, {}, collections.Counter()
    for g in genre_fields:
        it = genre_items(g)
        if not it:
            continue
        whole[g.strip()] += 1
        names = []
        for i, (name, ds) in enumerate(it):
            k = name.lower()
            spell.setdefault(k, collections.Counter())[name] += 1
            gn[k] += 1
            if i == 0:
                first[k] += 1
            dc = desc.setdefault(k, collections.Counter())
            for d in ds:
                dc[d] += 1
            names.append(k)
        for a in names:
            for b in names:
                if a != b:
                    pair.setdefault(a, collections.Counter())[b] += 1
    nice = {k: c.most_common(1)[0][0] for k, c in spell.items()}
    genres = [{"g": nice[k], "n": n, "f": first[k],
               "d": [[d, c] for d, c in desc[k].most_common(40)],
               "w": [[nice[b], c] for b, c in pair.get(k, collections.Counter()).most_common(12)]}
              for k, n in gn.most_common(400)]
    return {"genres": genres, "combos": [[g, n] for g, n in whole.most_common(60) if n >= 2]}


def remember_sticks():
    """Tracks on every XDJ stick seen lately (unrated ones are what you rate while playing), kept after
    the stick is unplugged so the phone knows them during a set."""
    seen = E.load_json(STICKS_SEEN, {})
    changed = False
    for r in DV.roots():
        try:
            st = DV.stick(r) if r.exists() else None
        except Exception:
            st = None
        if not st or "db" not in st:
            continue
        key = st.get("label") or st["root"]
        tr = [[t.get("title", ""), t.get("artist", ""), t.get("stars") or 0, t.get("genre", "")]
              for t in st["db"]["tracks"].values() if t.get("title")]
        if seen.get(key, {}).get("tracks") != tr:
            seen[key] = {"seen": dt.datetime.now().isoformat(timespec="minutes"), "tracks": tr}
            changed = True
    if changed:
        E.save_json(STICKS_SEEN, seen)
    return seen


def pocket_lib():
    """Compact lookup for the phone: genre vocabulary + every track you might name, with where it is from
    (s = on a stick, unrated / i = intake / w = wants / c = collection). Titles, artists, stars, genre and your letters only,
    plus your ten biggest labels as [name, tracks, rated, sum of stars]."""
    lib = library()
    rows, at, labels = [], {}, {}

    def add(title, artist, flag, stars=0, genre="", letters=""):
        title, artist = (title or "").strip(), (artist or "").strip()
        if not title:
            return
        k = E.norm(title) + "|" + E.norm(artist)
        if k in at:
            r = rows[at[k]]
            if flag not in r[2]:
                r[2] += flag
            r[3] = r[3] or stars
            r[4] = r[4] or genre
            r[5] = r[5] or letters
            return
        at[k] = len(rows)
        rows.append([title, artist, flag, stars or 0, genre or "", letters])

    for st in sorted(remember_sticks().values(), key=lambda x: x.get("seen", ""), reverse=True):
        for t, a, stars, g in st.get("tracks", []):
            add(t, a, "s" if not stars else "c", stars, g)
    for x in ARR.get("data") or []:
        for a, t in x.get("tracks") or []:
            add(t, a or x.get("artist", ""), "i")
    for a in WANTS_CACHE.get("data") or []:
        for t in a.get("tracks") or []:
            add(t.get("title"), t.get("artist"), "w")
    fields = []
    if lib is not None:
        for t in lib.tracks:
            g = t.get("Genre", "")
            fields.append(g)
            if (t.get("Label") or "").strip():
                stars, row = E.xml_to_stars(t.get("Rating")) or 0, labels.setdefault(E.norm(t.get("Label")), [t.get("Label").strip(), 0, 0, 0])
                row[1:] = [row[1] + 1, row[2] + bool(stars), row[3] + stars]
            c = (t.get("Comments") or "").strip()
            add(t.get("Name"), t.get("Artist"), "c", E.xml_to_stars(t.get("Rating")), g, c if E.is_tag_like(c) else "")
    gs, pool = {}, E.load_json(POOL_FILE, {})
    for r in rows:
        r[4] = gs.setdefault(r[4], len(gs)) if r[4] else -1
        if not r[5]:
            r.pop()
    return {"v": 1, "made": dt.datetime.now().isoformat(timespec="minutes"), **genre_vocab(fields),
            "gs": list(gs), "tracks": rows, "labels": sorted(labels.values(), key=lambda x: -x[1])[:10], "done": done_rows(), "pool": sorted((n for n in pool if "/" not in n), key=lambda n: pool[n].get("rank", 0))}


def send_pocket_lib(link, force=False):
    """pocket_lib.json.gz to the PRIVATE data repo, at most every 10 minutes and only when it changed."""
    if not force and time.time() - POCKET["t"] < 600:
        return
    POCKET["t"] = time.time()
    import gzip
    import hashlib
    d = pocket_lib()
    h = hashlib.sha1(json.dumps({k: v for k, v in d.items() if k != "made"}, ensure_ascii=False).encode("utf-8")).hexdigest()
    text = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
    mark = DATA / "pocket_lib_sent.txt"
    if mark.exists() and mark.read_text() == h:
        return
    link.put_bytes("pocket_lib.json.gz", gzip.compress(text.encode("utf-8"), 9, mtime=0), "phone lookup from Crate Boy")
    mark.write_text(h)
    log("phone lookup sent", len(text) // 1024, "KB")


def add_inbox(item):
    if item.get("text") and item.get("src") != "tap":
        record_wishes(item["text"], "phone" if item.get("src") == "phone" else "desk")
    if item.get("tap") and item["tap"].get("misc"):
        record_wishes(item["tap"]["misc"], "tap")
    with SESS_LOCK:
        items = inbox()
        # FIX LAST on the phone: takes the place of the first try (auto_sort does the same with its card)
        old = next((k for k, x in enumerate(items) if item.get("fixes") and x.get("pid") == item["fixes"]), None)
        if old is not None:
            del items[old]
        items.append(item if item.get("tap") else dict(item, auto=True))      # notes from before 2.35 stay in the list, unsorted
        E.save_json(INBOX, items)
    try:
        auto_sort()
    except Exception:                                   # the note itself is stored: it is sorted later
        log("sorting failed", traceback.format_exc())
    DESK_STATE["last"] = item["text"]
    log("desk note", item["t"], item["text"][:60])


def desk_clip(path, stamp):
    DESK_STATE["busy"] += 1
    try:
        fake = os.environ.get("CRATEBOY_FAKE_DESK")
        if fake:
            text = fake
        else:
            st = settings()
            model = get_model(st.get("model", "accurate"))
            lang = st.get("language", "en")
            raw = D.read_wav(path)
            if D.db(float(np.max(np.abs(raw))) if len(raw) else 0) < -60:
                text = "(too quiet - turn up BOOST or the interface gain)"
                raise _Quiet()
            audio = D.normalize(raw)
            segs, _ = model.transcribe(audio, language=None if lang == "auto" else lang,
                                       vad_filter=False, initial_prompt=E.VOCAB or None,
                                       condition_on_previous_text=False, beam_size=5)
            text = " ".join(x.text.strip() for x in segs if not E.is_hallucination(x.text)).strip()
        item = {"id": uuid.uuid4().hex[:8], "day": time.strftime("%Y-%m-%d"), "t": stamp,
                "text": text or "(heard nothing)", "wav": Path(path).name, "used": False}
        add_inbox(item)
    except _Quiet:
        add_inbox({"id": uuid.uuid4().hex[:8], "day": time.strftime("%Y-%m-%d"), "t": stamp,
                   "text": "(too quiet - turn up BOOST or the interface gain)", "wav": Path(path).name, "used": False})
    except Exception:
        log("desk clip failed", traceback.format_exc())
        DESK_STATE["last"] = "(transcription failed - see log)"
    finally:
        DESK_STATE["busy"] -= 1


def desk_cfg():
    st = settings()
    return st.get("desk", {})


def desk_start(cfg):
    ok, why = D.parts_available()
    if not ok:
        raise RuntimeError("Desk parts are not installed yet.")
    refresh = bool(cfg.pop("refresh", False))
    picked = "device" in cfg
    cfg = {**desk_cfg(), **cfg}
    if picked:                                   # chosen in the dropdown: forget the old name
        cfg.pop("device_name", None); cfg.pop("device_api", None)
    if cfg.get("device") is None:
        cfg["device"] = D.Desk.default_device(D.Desk.devices())
    cfg.setdefault("channel", 1)
    cfg.setdefault("key", "ctrl_r")
    DESK.start(cfg, refresh=refresh)
    cfg = {k: v for k, v in DESK.cfg.items()}
    st = settings(); st["desk"] = cfg; st["desk_auto"] = True; E.save_json(DATA / "settings.json", st)
    threading.Thread(target=get_model, args=(st.get("model", "accurate"),), daemon=True).start()  # warm up


def desk_install():
    DESK_STATE["install"] = "installing"
    try:
        flags = 0x08000000 if os.name == "nt" else 0          # no console window
        r = subprocess.run([console_python(), "-m", "pip", "install", "sounddevice", "pynput"],
                           capture_output=True, text=True, creationflags=flags)
        log("desk install", r.returncode, r.stdout[-400:], r.stderr[-400:])
        DESK_STATE["install"] = "done" if r.returncode == 0 else "failed: " + (r.stderr.strip().splitlines() or ["?"])[-1]
    except Exception as ex:
        DESK_STATE["install"] = f"failed: {ex}"


def desk_state():
    if DESK.on and not DESK.capture and DESK.cfg.get("key") and DESK.cfg.get("key") != desk_cfg().get("key"):
        st = settings(); st.setdefault("desk", {}).update(DESK.cfg); E.save_json(DATA / "settings.json", st)
    ok, why = D.parts_available()
    s = None
    out = {"available": ok, "why": why, "on": DESK.on, "rec": DESK.rec, "level": round(DESK.level, 4),
           "peak": round(DESK.peak, 4), "cfg": DESK.cfg if DESK.on else desk_cfg(), "capture": DESK.capture,
           "busy": DESK_STATE["busy"], "install": DESK_STATE["install"], "last": DESK_STATE["last"],
           "err": DESK.err, "rms_db": D.db(DESK.level), "peak_db": D.db(DESK.peak),
           "inbox_n": sum(not i["used"] for i in inbox()), "devices": []}
    if ok:
        try:
            out["devices"] = D.Desk.devices()
            if out["cfg"].get("device") is None:
                out["cfg"] = {**out["cfg"], "device": D.Desk.default_device(out["devices"])}
        except Exception as ex:
            out["why"] = str(ex)
    return out


# ---------------------------------------------------------------- phone link (private GitHub repo)
LINK = {"state": "off", "msg": "", "last": "", "ok_at": "", "pulled": 0, "busy": 0, "legend_sha": None, "problems": []}
SEEN_FILE = DATA / "phone_seen.json"
PHONE_LOG = DATA / "phone_log.json"      # what arrived from the phone, newest last: {name, kind, label, got, state, why}
PC_STATUS = {"h": "", "t": 0}
PRIVATE_OK = set()
PHONE_Q = []
PHONE_LOCK = threading.Lock()


def link_cfg():
    return settings().get("github", {})


def make_link():
    c = link_cfg()
    if not (c.get("owner") and c.get("repo") and c.get("token")):
        return None
    return G.Link(c["owner"], c["repo"], c["token"], log)


def phone_note(name, **kw):
    """Add or update one line of the arrivals list."""
    with PHONE_LOCK:
        rows = E.load_json(PHONE_LOG, [])
        row = next((x for x in rows if x["name"] == name), None)
        if row is None:
            row = {"name": name, "got": dt.datetime.now().isoformat(timespec="seconds")}
            rows.append(row)
        row.update(kw)
        # what is not finished is never dropped from the list, however old
        E.save_json(PHONE_LOG, [x for x in rows[:-500] if x["state"] != "done"] + rows[-500:])


def phone_item(path, meta):
    """One download from the inbox. True if it was new. It only counts as received once it is safely stored here."""
    seen = set(E.load_json(SEEN_FILE, []))
    if path.name in seen:
        return False
    E.load_json(PHONE_LOG, [])                 # if this list is damaged, stop before anything is stored twice
    kind = meta.get("kind") or "note"
    if kind == "tap":
        if not str(meta.get("title") or "").strip():
            raise ValueError("a rating without a title")
        phone_process(path, meta)
        phone_note(path.name, kind=kind, state="done", why="",
                   label=" · ".join(str(x) for x in (meta["title"], meta.get("artist"), meta.get("fixes") and "corrected") if x))
    else:
        phone_note(path.name, kind=kind, state="waiting", why="",
                   label=meta.get("name") or ("voice note" if kind == "note" else "set recording"))
        with PHONE_LOCK:
            PHONE_Q.append((path, meta))
    seen.add(path.name)
    E.save_json(SEEN_FILE, sorted(seen)[-5000:])
    return True


def phone_resume():
    """Recordings that were not finished when Crate Boy closed (or failed) are tried again at the next start."""
    for x in E.load_json(PHONE_LOG, []):
        p = PHONE / x["name"]
        if x["state"] != "done" and p.exists():
            try:
                meta = json.loads(p.with_suffix(".json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                meta = {}
            with PHONE_LOCK:
                PHONE_Q.append((p, meta))


def phone_worker():
    while True:
        time.sleep(1)
        with PHONE_LOCK:
            job = PHONE_Q.pop(0) if PHONE_Q else None
        if not job:
            continue
        LINK["busy"] += 1
        try:
            phone_process(*job)
            phone_note(job[0].name, state="done", why="")
        except Exception as ex:
            log("phone item failed", traceback.format_exc())
            try:
                phone_note(job[0].name, state="error", why=f"could not be written down: {ex}")
            except E.DamagedFile:
                pass                                    # stays "waiting" and is tried again at the next start
        finally:
            LINK["busy"] -= 1


def link_info():
    """The phone link in plain facts, for the window."""
    rows = E.load_json(PHONE_LOG, [])
    c = link_cfg()
    return {**{k: v for k, v in LINK.items() if k != "now"}, "owner": c.get("owner", ""),
            "repo": c.get("repo", "crate-boy-data"), "has_token": bool(c.get("token")),
            "queue": len(PHONE_Q), "legend": E.PRIVATE["loaded"], "arrived": rows[-40:][::-1],
            "failed": sum(x["state"] == "error" for x in rows) + len(LINK["problems"]),
            "unsorted": sum(1 for i in inbox() if i.get("src") in ("tap", "phone") and not i.get("used"))}


def send_status(link):
    """pc_status.json in the PRIVATE data repo: what this PC received, so the phone can say "arrived".
    Written when something changed, and once an hour so the phone knows the PC is looking."""
    got = sorted((Path(n).stem for n in E.load_json(SEEN_FILE, [])), key=lambda n: n.split("_", 1)[-1])[-1000:]
    failed = [{"name": Path(x["name"]).stem, "why": x["why"]} for x in E.load_json(PHONE_LOG, []) if x["state"] == "error"]
    body = {"version": VERSION, "got": got, "failed": failed + LINK["problems"], "xp": xp()}
    h = json.dumps(body)
    if h == PC_STATUS["h"] and time.time() - PC_STATUS["t"] < 3600:
        return
    now = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    link.put_file("pc_status.json", json.dumps({"seen": now, **body}, ensure_ascii=False), "status from Crate Boy")
    PC_STATUS.update(h=h, t=time.time())


def _local(iso):
    try:
        return dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone()
    except Exception:
        return dt.datetime.now()


def tap_text(m):
    """Readable line for a tapped entry (shown on the card, marked [TAPPED])."""
    bits = [f"[TAPPED] Next: {m.get('title', '')}" + (f" by {m['artist']}" if m.get("artist") else "") + "."]
    if m.get("rating"):
        bits.append(f"{m['rating']} stars.")
    if m.get("comment"):
        bits.append(f"Tags: {m['comment']}.")
    if m.get("genre_spec"):
        bits.append(f"Genre: {m['genre_spec']}.")
    if m.get("misc"):
        bits.append(f"Misc: {m['misc']}")
    return " ".join(bits)


def phone_process(audio_path, meta):
    if meta.get("kind") == "tap":
        when = _local(meta.get("recordedAt") or "")
        tags = E.parse_tags(meta.get("comment", ""))[0]
        add_inbox({"id": uuid.uuid4().hex[:8], "day": when.strftime("%Y-%m-%d"), "t": when.strftime("%H:%M:%S"),
                   "text": tap_text(meta), "wav": "", "src": "tap", "used": False, "pid": meta.get("id") or "", "fixes": meta.get("fixes") or "",
                   "tap": {"title": meta.get("title", ""), "artist": meta.get("artist", ""), "rating": meta.get("rating"),
                           "tags": tags, "genre_spec": meta.get("genre_spec", ""), "misc": meta.get("misc", "")}})
        return
    st = settings()
    lang = st.get("language", "en")
    if os.environ.get("CRATEBOY_FAKE_DESK"):
        segs = [(0.0, 3.0, os.environ["CRATEBOY_FAKE_DESK"])]
    else:
        model = get_model(st.get("model", "accurate"))
        audio = D.normalize(load_audio(audio_path))
        res, _ = model.transcribe(audio, language=None if lang == "auto" else lang,
                                  vad_filter=meta.get("kind") == "set",
                                  vad_parameters={"min_silence_duration_ms": 1500, "threshold": 0.6},
                                  initial_prompt=E.VOCAB or None, condition_on_previous_text=False, beam_size=5)
        segs = [(x.start, x.end, x.text.strip()) for x in res if x.text.strip() and not E.is_hallucination(x.text)]
    when = _local(meta.get("recordedAt") or meta.get("partStarted") or "")
    if meta.get("kind") == "set":
        offset = float(meta.get("offsetSec", 0))
        notes = []
        last_end = -99.0
        for a, b, txt in segs:
            if notes and a - last_end < 1.2 and len(notes[-1][2]) < 240:
                notes[-1][2] += " " + txt
            else:
                notes.append([offset + a, offset + b, txt])
            last_end = b
        sid = "phone-" + safe(str(meta.get("set", "set")))
        with SESS_LOCK:
            s = E.load_json(SESS / f"{sid}.json", None)
            if s is None:
                started = _local(meta.get("setStarted") or "")
                s = {"id": sid, "name": (meta.get("name") or "Phone set") + started.strftime(" %d.%m %H:%M"),
                     "created": started.isoformat(timespec="minutes"), "source": "phone", "cards": [], "notes": []}
            for a, b, txt in notes:
                s["notes"].append([fmt_t(a), txt])
                record_wishes(txt, "phone set")
            s["notes"].sort(key=lambda n: [int(x) for x in n[0].split(":")])
            touched = [c for c in s["cards"] if c.get("exported") or c.get("status") != "new" or c.get("source") == "claude"]
            if not touched:                      # nothing sorted yet: rebuild all drafts so add-ons land right
                s["cards"] = cards_from_notes(s["notes"])
            else:
                s["cards"] += cards_from_notes([[fmt_t(a), txt] for a, b, txt in notes])
            s.setdefault("parts", []).append(meta.get("part"))
            save_session(s)
        log("phone set part", sid, meta.get("part"), len(notes))
    else:
        text = " ".join(t for _, _, t in segs).strip() or "(heard nothing)"
        add_inbox({"id": uuid.uuid4().hex[:8], "day": when.strftime("%Y-%m-%d"), "t": when.strftime("%H:%M:%S"),
                   "text": text, "wav": audio_path.name, "src": "phone", "used": False,
                   **({"playing": [meta["playingTitle"], meta.get("playingArtist") or ""]} if meta.get("playingTitle") else {})})


def link_round():
    link = make_link()
    if link is None:
        LINK.update(state="off", msg="Not connected")
        return
    if (link.owner, link.repo) not in PRIVATE_OK:       # looked up once per start
        if not link.test().get("private"):
            LINK.update(state="error", msg="Stopped: that repo is PUBLIC. Use the private crate-boy-data.", last=time.strftime("%H:%M:%S"))
            return
        PRIVATE_OK.add((link.owner, link.repo))

    def legend():
        sha, how = link.pull_legend(LEGEND_FILE, LINK["legend_sha"])
        if sha and sha != LINK["legend_sha"]:
            LINK["legend_sha"] = sha
            E.load_private(LEGEND_FILE)
        elif not sha:
            LINK["msg"] = "legend: " + how

    def pull():
        n, LINK["problems"] = G.pull_inbox(link, PHONE, phone_item, log)
        LINK["pulled"] += n

    # each step on its own: a broken legend or tracklist must never stop the ratings from arriving
    LINK["msg"] = "connected"
    bad = []
    for what, step in (("Legend", legend), ("Phone inbox", pull),
                       ("Tracklists for the phone", lambda: send_tracklists(link)),
                       ("Track lookup for the phone", lambda: send_pocket_lib(link)),
                       ("Report to the phone", lambda: send_status(link))):
        try:
            step()
        except Exception as ex:
            if not isinstance(ex, G.GitHubError):
                log("link step failed:", what, traceback.format_exc())
            bad.append(f"{what}: {ex if isinstance(ex, G.GitHubError) else type(ex).__name__ + ': ' + str(ex)}")
            if what == "Phone inbox" and isinstance(ex, G.GitHubError):
                break                                   # no way through to GitHub: the rest would fail the same way
    LINK["last"] = time.strftime("%H:%M:%S")
    if bad:
        if bad != LINK.get("bad"):
            log("phone link problem:", " | ".join(bad))
        LINK.update(state="error", msg=bad[-1] if bad[-1].startswith("Phone inbox") else " · ".join(bad))
    else:
        LINK.update(state="ok", ok_at=dt.datetime.now().isoformat(timespec="seconds"))
    LINK["bad"] = bad


def link_loop():
    while True:
        try:
            link_round()
        except Exception as ex:                         # e.g. damaged settings: say so and keep looking
            log("link round failed", traceback.format_exc())
            LINK.update(state="error", msg=str(ex), last=time.strftime("%H:%M:%S"))
        for _ in range(60):
            time.sleep(1)
            if LINK.get("now"):
                LINK["now"] = False
                break


# ---------------------------------------------------------------- export
def export(fixes):
    lib = xml_library()
    if lib is None:
        raise RuntimeError("No collection loaded. Export your collection from Rekordbox into IN first.")
    burned, pile = [], []                       # ids of the session cards / whole cards of the pending pile that go in
    updates, hist, pend_new, descs, grid = {}, [], [], [], []
    rated = []                                  # (when, card, already burned?) of every rating of a track
    pending = E.load_json(DATA / "pending.json", [])
    keep_pending = []
    sources = [(s, s["cards"]) for s in all_sessions(strict=True)] + [(None, pending)]
    waiting = {c["id"]: "" for c in pending}      # cards on the pending pile, with the time of the card they came from
    for s, cards in sources:
        for c in cards:
            if c.get("exported") and c["id"] in waiting:
                waiting[c["id"]] = card_when(c, s)          # its copy on the pile is the one that counts
            elif c.get("exported") and c["status"] == "keep" and c.get("match"):
                rated.append((card_when(c, s), c, True))
            if s is None:                        # card from the pending pile
                if c["status"] == "keep" and c.get("match"):
                    pass
                else:
                    if c["status"] != "skip":
                        keep_pending.append(c)
                    continue
            elif c.get("exported") or c["status"] not in ("keep", "pending"):
                continue
            if c["status"] == "keep" and c.get("match"):
                m = c["match"]
                t = lib.by_id.get(m["trackid"])
                if t is None:
                    if s is None:
                        keep_pending.append(c)
                    continue
                comment = E.format_tags(c["tags"])
                rated.append((card_when(c, s) or waiting.get(c["id"], ""), c, False))
                if "grid" in (c.get("flags") or []):
                    grid.append(m["trackid"])
                hist.append([E.today(), m["trackid"], t.get("Artist", ""), t.get("Name", ""),
                             c.get("rating") if c.get("rating") is not None else "", comment])
                said = " / ".join(x for _, x in (c.get("said") or [[c.get("t", ""), c.get("text", "")]]))
                descs.append([E.today(), m["trackid"], t.get("Artist", ""), t.get("Name", ""),
                              c.get("rating") if c.get("rating") is not None else "", comment, said])
            else:
                pc = dict(c, status="new", exported=False, match=None, cands=[], at=card_when(c, s))
                pend_new.append(pc)
                c["exported"] = True
                continue
            (pile if s is None else burned).append(c if s is None else c["id"])
            c["exported"] = True
    # one track rated more than once: per field (stars, letters, genre) the newest word counts, also over an older
    # card that is only burned now
    taken = set()
    order = sorted(range(len(rated)), key=lambda k: (rated[k][0], not rated[k][2], k), reverse=True)
    for _, c, burned_before in (rated[k] for k in order):
        tid = c["match"]["trackid"]
        spec = c.get("genre_spec")
        for k, v in (("rating", c.get("rating")), ("comment", E.format_tags(c["tags"]) or None), ("genre", spec or None)):
            if v is None or (tid, k) in taken:
                continue
            taken.add((tid, k))
            if not burned_before:
                u = updates.setdefault(tid, {"trackid": tid, "rating": None, "comment": None, "genre": None})
                u[k] = E.apply_genre(lib.by_id[tid].get("Genre", ""), spec) if k == "genre" else v
        if c.get("fix"):                        # FIX LAST replaces the whole older rating, also what was taken out
            taken |= {(tid, k) for k in ("rating", "comment", "genre")}
    updates = list(updates.values())
    for f in fixes:                             # new letters for the same track say more than a tidied comment
        u = next((u for u in updates if u["trackid"] == f["trackid"]), None)
        if u is None:
            updates.append(u := {"trackid": f["trackid"], "rating": None, "comment": None, "genre": None})
        if u["comment"] is None:
            u["comment"] = f["comment"]
    path = ""
    n = 0
    if updates:
        stamp = time.strftime("%Y%m%d-%H%M")
        path = OUT / f"crateboy_import_{stamp}.xml"
        n = E.build_import_xml(lib, updates, path, f"Crate Boy {stamp}",
                               {f"Crate Boy - fix grid {stamp}": grid})
        try:                        # the same file under one fixed name, so Rekordbox only has to be pointed at it once
            shutil.copyfile(path, RB_FIXED)
        except OSError as ex:
            log("export: fixed copy failed", ex)
    for s, _ in sources:                        # only now: if the import file failed, nothing counts as burned
        if s is not None:
            save_session(s)
    E.save_json(DATA / "pending.json", keep_pending + pend_new)
    if hist:                        # a file that is made again before the import does not count twice
        last = {}
        if (DATA / "history.csv").exists():
            with open(DATA / "history.csv", encoding="utf-8", newline="") as f:
                last = {r[1]: r[4:] for r in csv.reader(f) if len(r) > 5}
        new = [last.get(h[1]) != [str(x) for x in h[4:]] for h in hist]
        hist, descs = [h for h, k in zip(hist, new) if k], [x for x, k in zip(descs, new) if k]
        with open(DATA / "history.csv", "a", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(hist)
    if descs:                       # the owner's own words per track, kept for later use
        p = OUT / "descriptions.csv"
        new_file = not p.exists()
        with open(p, "a", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            if new_file:
                w.writerow(["date", "trackid", "artist", "title", "rating", "tags", "you said"])
            w.writerows(descs)
    log("export", n, "tracks", len(pend_new), "pending")
    return {"n": n, "pending": len(pend_new), "path": str(path), "file": Path(path).name if path else "",
            "burned": burned, "pile": pile, "updates": updates, "ratings": {u["trackid"]: int(u["rating"]) for u in updates if u["rating"] is not None}}


# ---------------------------------------------------------------- folder for the phone: tracks that still need stars
RATE = {"busy": False, "done": 0, "total": 0, "path": "", "msg": ""}


def track_file(t):
    p = unquote(t.get("Location") or "").replace("file://localhost", "", 1)
    return Path(p[1:] if re.match(r"/[A-Za-z]:", p) else p)


def rated_here():
    """Rated in Crate Boy but not in Rekordbox yet: (track numbers, {(title, artist)})."""
    ids, names = set(), set()
    cards = E.load_json(DATA / "pending.json", []) + [c for s in all_sessions() for c in s["cards"]]
    for c in cards + [i["tap"] for i in inbox() if i.get("tap")]:
        if c.get("rating") and c.get("status") != "skip":
            ids.add((c.get("match") or {}).get("trackid"))
            names.add((E.norm(c.get("title")), E.norm(c.get("artist"))))
    return ids, names


def done_rows():
    """The same as [title, artist, stars], for the player on the PC and on the phone: rated on one, done on both."""
    out = {}
    cards = E.load_json(DATA / "pending.json", []) + [c for s in all_sessions() for c in s["cards"]]
    for c in cards + [i["tap"] for i in inbox() if i.get("tap")]:
        m = c.get("match") or {}
        if c.get("rating") and c.get("status") != "skip":
            for t, a in {(c.get("title") or "", c.get("artist") or ""), (m.get("name") or "", m.get("artist") or "")}:
                if t:
                    out[t, a] = c["rating"]
    return [[t, a, r] for (t, a), r in sorted(out.items())]


def to_rate(lib, only=None):
    """Collection tracks without stars, newest first, minus those already rated in Crate Boy but not burned yet."""
    ids, names = rated_here()
    out = [t for t in (lib.tracks if only is None else only) if not E.xml_to_stars(t.get("Rating")) and t.get("TrackID") not in ids
           and (E.norm(t.get("Name")), E.norm(t.get("Artist"))) not in names and track_file(t).suffix.lower() == ".mp3"]
    return sorted(out, key=lambda t: t.get("DateAdded") or "", reverse=True)


def rate_folder(n):
    """Copy up to n unrated MP3s into a new folder in OUT. Originals are only read."""
    try:
        lib = library()
        if lib is None:
            raise RuntimeError("Load your collection first: export it from Rekordbox into IN.")
        files, missing = [], 0
        for t in to_rate(lib):
            f = track_file(t)
            if f.is_file():
                files.append(f)
                if len(files) == n:
                    break
            else:
                missing += 1
        gone = f" {missing} files were not found where Rekordbox says they are (drive not plugged in?)." if missing else ""
        if not files:
            raise RuntimeError("No MP3 without stars found." + gone)
        need, free = sum(f.stat().st_size for f in files), shutil.disk_usage(OUT).free
        if need > free - 1e9:
            raise RuntimeError(f"Not enough space on this PC: {need / 1e9:.1f} GB needed, {free / 1e9:.1f} GB free.")
        dst = OUT / ("to rate " + time.strftime("%Y-%m-%d %H%M%S"))
        dst.mkdir()
        RATE.update(total=len(files), path=str(dst))
        for f in files:
            to = dst / f.name
            if to.exists():
                to = dst / f"{f.stem} ({RATE['done']}){f.suffix}"
            shutil.copyfile(f, to)
            RATE["done"] += 1
        RATE["msg"] = f"{len(files)} tracks ready ({need / 1e9:.1f} GB)." + gone
        if os.name == "nt":
            os.startfile(str(dst))
    except Exception as ex:
        log("rate folder failed", traceback.format_exc())
        RATE["msg"] = f"⚠ {ex}"
    finally:
        RATE["busy"] = False


# ---------------------------------------------------------------- the "2 rate" folder: always the unrated tracks of chosen playlists
POOL_DIR = OUT / "2 rate"                   # a sync tool carries it to the phone
POOL_FILE = DATA / "pool.json"              # {file name: {"tid", "size"}}: the copies made here, only these are ever removed
POOL = {"busy": False, "msg": "", "at": "", "now": False}


def pool_cfg():
    return {"lists": [], "gb": 20, "max": 0, "sets": 5, "on": False, **settings().get("pool", {})}


def prio(kinds, pocket, new):
    """The order everything new is offered in: 0 heard in a club, 1 found in a set online, 2 new this year, 3 the rest."""
    return 0 if "pocket" in kinds else 1 if pocket or "web" in kinds else 2 if new else 3


def pool_tracks(lib, lists):
    """[(priority, track)] of the MP3s without stars in these playlists (None = the whole collection), each once, in NEW MUSIC's order. Within
    club and web finds: most independent DJs, then old ones that are still played (5+ years, more than once), then newest."""
    ids = {i for p in lib.lists if p["id"] in lists and not p["error"] for i in p["ids"]} if lists is not None else ()
    found = T.load(trackid_out(), dj_table()) if trackid_out() else {}
    pocket = {T.key(*h.split(" - ", 1)) for e in pocket_index() for h in e["heard"] if " - " in h}
    names, year, out = T.names() if found else {}, time.strftime("%Y"), []
    for t in to_rate(lib, None if lists is None else [lib.own[i] for i in ids if i in lib.own]):      # newest first already, the sort keeps that
        k, f = T.key(t.get("Artist"), t.get("Name")), T.found_for([(t.get("Artist"), t.get("Name"))], found) or {}
        p = prio(f.get("kinds", []), k in pocket, (t.get("DateAdded") or "").startswith(year))
        y = re.search(r"\d{4}", t.get("Year") or "") or re.search(r"\d{4}", (names.get(k) or {}).get("released", ""))
        old = bool(y) and int(year) - int(y[0]) >= 5 and max(f.get("indep", 0), f.get("repeat", 0)) >= 2
        out.append((p, -f.get("indep", 0) if p < 2 else 0, p < 2 and not old, t))
    return [(x[0], x[3]) for x in sorted(out, key=lambda x: x[:3])]


VERSIONS = 3                                # remixes, instrumentals … of one song in the folder at the same time


def pool_sets(most):
    """Your own sets with the highest share of tracks without stars, to listen to and rate along. One that is in the
    folder stays while at least a quarter is open, so it does not vanish halfway through."""
    if not most:
        return []
    have = {v["tid"][4:] for v in E.load_json(POOL_FILE, {}).values() if v["tid"].startswith("set:")}
    if not myset_dir().is_dir():                        # drive away: what is in the folder stays
        return [{"name": n, "audio": str(myset_dir() / f"{n}.mp3"), "open": 0, "of": 0, "gb": 0} for n in have]
    idx, mine, out = _rated_index(), rated_here()[1], []
    for s in my_set_tracklists(None):
        f = myset_dir() / f"{s['name']}.mp3"
        stars = [5 if (E.norm(t["title"]), E.norm(t["artist"])) in mine else _stars_of(idx, t["artist"], t["title"]) for t in s["tracks"] if t["title"] and not t.get("other")]
        known = [x for x in stars if x is not None]     # a track that is not in the collection cannot be rated there
        todo = sum(not x for x in known)
        if len(known) >= 5 and todo and f.is_file():
            out.append({"name": s["name"], "audio": str(f), "open": todo, "of": len(known), "gb": round(f.stat().st_size / 1e9, 2)})
    out.sort(key=lambda x: (not (x["name"] in have and x["open"] / x["of"] >= 0.25), -x["open"] / x["of"], -x["open"]))
    return out[:most]


def pool_fit(tracks, gb, most=0):
    """As many as fit: up to gb gigabytes and most tracks (0 = no limit), and at most 3 versions of one song."""
    out, left, songs = [], gb * 1e9 if gb else float("inf"), collections.defaultdict(list)
    for p, t in tracks:
        s = I.song(t.get("Artist"), t.get("Name"))
        if s[0] and sum(I.same_song(s, x) for x in songs[s[0]]) >= VERSIONS:
            continue                                    # its turn comes when one of the three is rated
        songs[s[0]].append(s)
        left -= int(t.get("Size") or 0)
        if left < 0 or most and len(out) >= most:
            break
        out.append((p, t))
    return out


def pool_info():
    lib, cfg = library(), pool_cfg()
    live = STATE["live"] is not None and lib is STATE["live"]
    total = lambda ts: {"n": len(ts), "gb": round(sum(int(t.get("Size") or 0) for t in ts) / 1e9, 1)}
    out = {"live": live, **cfg, **{k: POOL[k] for k in ("busy", "msg", "at")}, "dir": str(POOL_DIR), "have": len(E.load_json(POOL_FILE, {})), "playlists": []}
    if live:
        ready = {id(t) for t in to_rate(lib)}
        for p in lib.lists:
            ts = [lib.own[i] for i in p["ids"] if i in lib.own]
            out["playlists"].append({"id": p["id"], "name": p["name"], "folder": p["folder"], "smart": p["smart"], "error": p["error"], "all": len(ts),
                                     **total([t for t in ts if id(t) in ready])})
        want = pool_tracks(lib, cfg["lists"])
        fit = pool_fit(want, cfg["gb"], cfg["max"])
        out["mysets"] = [{k: x[k] for k in ("name", "open", "of", "gb")} for x in pool_sets(cfg["sets"])]
        out.update(total=total([t for _, t in want]), fits=total([t for _, t in fit]), prio=[sum(p == k for p, _ in fit) for k in range(4)])
    return out


def pool_sync():
    """Make the folder match the playlists. Only with a fresh look into Rekordbox: if that fails, nothing is touched."""
    lib, cfg = library(), pool_cfg()
    if not cfg["on"] or STATE["live"] is None or lib is not STATE["live"]:
        return
    broken = [p["name"] for p in lib.lists if p["id"] in cfg["lists"] and p["error"]]
    gone = set(cfg["lists"]) - {p["id"] for p in lib.lists}
    if broken or gone:
        POOL["msg"] = "⚠ paused: " + (f"the rules of {', '.join(broken)} can't be read" if broken else "a chosen playlist is no longer in Rekordbox. Choose again")
        return
    want = {t.get("TrackID"): (track_file(t), track_file(t).name) for _, t in pool_fit(pool_tracks(lib, cfg["lists"]), cfg["gb"], cfg["max"])}
    want.update({"set:" + x["name"]: (Path(x["audio"]), f"my sets/{x['name']}.mp3") for x in pool_sets(cfg["sets"])})
    have, added, removed, missing = E.load_json(POOL_FILE, {}), 0, 0, 0
    POOL_DIR.mkdir(exist_ok=True)
    now = {lib.alias.get(v["tid"], v["tid"]): k for k, v in have.items()}
    for tid, name in now.items():
        f = POOL_DIR / name
        if tid not in want or not f.exists():
            if f.exists() and f.stat().st_size == have[name]["size"]:       # changed since: not ours any more, it stays
                f.unlink()
                removed += 1
            del have[name]
            E.save_json(POOL_FILE, have)
        else:
            have[name]["tid"] = tid
    todo = [(tid, *w) for tid, w in want.items() if tid not in now or now[tid] not in have]
    try:
        POOL["busy"] = bool(todo)
        for k, (tid, src, name) in enumerate(todo):
            if not pool_cfg()["on"]:
                break
            if not src.is_file():
                missing += 1
                continue
            size = src.stat().st_size
            if size > shutil.disk_usage(OUT).free - 2e9:
                POOL["msg"] = "⚠ stopped: less than 2 GB would be left on this PC. Choose a smaller limit"
                return
            if (POOL_DIR / name).exists():
                name = f"{src.stem} ({tid}){src.suffix}" if not tid.startswith("set:") else name
            (POOL_DIR / name).parent.mkdir(exist_ok=True)
            tmp = DATA / "pool.part"                    # only whole files appear in the folder
            shutil.copyfile(src, tmp)
            os.replace(tmp, POOL_DIR / name)
            have[name] = {"tid": tid, "size": size}
            E.save_json(POOL_FILE, have)
            added += 1
            POOL["msg"] = f"copying {k + 1} of {len(todo)}"
        rank = {tid: k for k, tid in enumerate(want)}
        for v in have.values():
            v["rank"] = rank.get(v["tid"], len(rank))       # the phone plays them in this order
        if have != E.load_json(POOL_FILE, {}):
            E.save_json(POOL_FILE, have)
        n = sum(v["tid"].startswith("set:") for v in have.values())
        POOL["msg"] = f"{len(have) - n} tracks in the folder" + (f" + {n} of your sets" if n else "") + (f" · {missing} not found where Rekordbox says they are" if missing else "")
        POOL["at"] = dt.datetime.now().isoformat(timespec="seconds")
        if added or removed:
            log("2 rate folder:", added, "added", removed, "removed")
    finally:
        POOL["busy"] = False


def pool_loop():
    last = 0.0
    while True:
        time.sleep(2)
        if POOL["now"] or time.time() - last > 60:
            last, POOL["now"] = time.time(), False
            try:
                pool_sync()
            except Exception as ex:
                log("2 rate folder failed", traceback.format_exc())
                POOL["msg"] = f"⚠ {ex}"


# ---------------------------------------------------------------- want list (digging list)
WANTS_TICKS = DATA / "wants.json"
WANTS_CACHE = {"sig": None, "data": None}


def wants_csv():
    """The Track-ID tool's TIDAL export with album fields (or a copy dropped into IN)."""
    cands = [Path(p) for p in [settings().get("wants_csv", "")] if p]
    cands += [IN / "tidal_all_nights_albums.csv",
              BASE.parent.parent / "Track ID Tool" / "SO808" / "OUT" / "tidal_all_nights_albums.csv"]
    return next((p for p in cands if p.is_file()), None)


def artist_love(lib):
    """normalized artist -> (number of 4-5 star tracks in the owner's collection, artist as written). Local only."""
    out = {}
    if lib is None:
        return out
    for t in lib.tracks:
        try:
            r = int(t.get("Rating") or 0)
        except ValueError:
            r = 0
        if r < 204:                        # 204 = 4 stars, 255 = 5 stars
            continue
        for x in E._artists(t.get("Artist", "")):
            n, name = out.get(x, (0, t.get("Artist", "")))
            out[x] = (n + 1, name)
    return out


_FOLDER_TAGS = {}


def _folder_album(d):
    """Album info from the audio files of one filed MP3 folder (cached by folder mtime)."""
    d = Path(d)
    try:
        sig = (str(d), d.stat().st_mtime)
    except OSError:
        return None
    if sig not in _FOLDER_TAGS:
        files = sorted(f for f in d.rglob("*") if f.is_file() and f.suffix.lower() in I.AUDIO)
        tags = [I.read_tags(f) for f in files[:60]]
        first = lambda k: collections.Counter(t[k] for t in tags if t.get(k)).most_common(1)[0][0] if any(t.get(k) for t in tags) else ""
        _FOLDER_TAGS[sig] = {"album": first("album") or d.name, "artist": first("albumartist") or first("artist"),
                             "files": len(files), "tracks": [(t.get("artist") or "", t.get("title") or "") for t in tags if t.get("title")]}
    return _FOLDER_TAGS[sig]


def arrived_albums():
    """Albums that came in but may not be in the collection export yet: waiting in the drop folder, or filed."""
    out = []
    st = intake_paths()
    if st.get("drop"):
        for a in I.scan(st["drop"]):
            out.append(dict(a, where="in your drop folder"))
    for e in intake_log()[-200:]:
        info = _folder_album(e.get("mp3") or "") if e.get("mp3") else None
        if info:
            out.append(dict(info, where="filed " + (e.get("t") or "")[:10]))
    return out


_VERSIONY = re.compile(r"(?i)\b(remix|mix|edit|version|dub|vip|rework|live|instrumental|refix|bootleg)\b")


def _rel_norm(s):
    """Release / track name for matching: drops [cat no] / (2024) / (FLAC) / - EP, keeps (X Remix) etc."""
    s = re.sub(r"[(\[]([^)\]]*)[)\]]", lambda m: " " + m.group(1) + " " if _VERSIONY.search(m.group(1)) else " ", s or "")
    return re.sub(r"\s+(ep|lp|single)$", "", E.norm(s)).strip()


ARR = {"busy": False, "data": None}


def arrived_refresh():
    """Read the drop folder + filed albums in the background (a big drop folder takes a while the first time),
    so the DIG LIST opens right away and fills in GOT / PART when this is done."""
    if ARR["busy"]:
        return
    ARR["busy"] = True

    def run():
        try:
            ARR["data"] = arrived_albums()
        except Exception:
            log("wants: reading the drop folder failed", traceback.format_exc())
        finally:
            ARR["busy"] = False
    threading.Thread(target=run, daemon=True).start()


def mark_arrived(data):
    """Wants you already got: the release (or every track you heard from it) is in the drop folder or was filed.
    Complete (enough audio files for the whole release) -> GOT by itself, no ticking needed."""
    arr = [dict(x) for x in ARR["data"] or []]
    arrived_refresh()
    if not arr:
        for a in data:
            a.pop("arrived", None)
        return
    for x in arr:
        x["_an"] = _rel_norm(x.get("album") or "")
        x["_ar"] = E._artists(x.get("artist") or "")
        x["_tk"] = [(E._artists(ar), _rel_norm(ti)) for ar, ti in x.get("tracks") or []]
    for a in data:
        a["status"], a["got_on"] = a.get("status0", a["status"]), a.get("got0", a.get("got_on", ""))
        a.pop("arrived", None)
        if a["status"] == "have":
            continue
        an, aa = _rel_norm(a["album"]), E._artists(a["artist"])
        heard = [(E._artists(t["artist"]), _rel_norm(t["title"])) for t in a["tracks"]]
        best = None
        for x in arr:
            same_alb = bool(an) and (x["_an"] == an or (len(an) > 5 and I._close(x["_an"], an) >= 0.9)) and (a["va"] or not x["_ar"] or
                                                       any(E._sim(p, q) >= 0.8 for p in aa for q in x["_ar"]))
            hit = sum(1 for ha, ht in heard if any(ht and ht == xt and (not ha or not xa or any(E._sim(p, q) >= 0.8 for p in ha for q in xa))
                                                     for xa, xt in x["_tk"]))
            if not same_alb and not (heard and hit == len(heard)):
                continue
            try:
                full = int(a.get("ntracks") or 0)
            except ValueError:
                full = 0
            # strict: only when the release's track count is known and that many DIFFERENT tracks are there
            # (a FLAC + MP3 of the same track, or a doubled download, counts once)
            # different tracks = different artist + title pairs (a VA can have two "Untitled"s by different artists);
            # only when every audio file has a title tag, else simply the number of audio files
            n = x["files"]
            if len(x["_tk"]) == n and all(t for _, t in x["_tk"]):
                n = len({(" ".join(ar), t) for ar, t in x["_tk"]})
            complete = (bool(full) and n >= full) or (a.get("src") == "trackid" and hit >= 1)
            cand = {"where": x["where"], "files": n, "complete": complete, "heard": hit}
            if best is None or (cand["complete"], cand["heard"]) > (best["complete"], best["heard"]):
                best = cand
        if best:
            a["arrived"] = best
            if best["complete"]:                      # whole release there: wanted no more
                a["status"], a["got_on"] = "got", best["where"]
            elif a["status"] == "dig":                # only some of it: shows under PART with the 📥 note
                a["status"] = "part"


def wants_why(key):
    """For one row of the DIG LIST: the closest albums in the drop folder / filed, and why they did or didn't count."""
    a = next((x for x in WANTS_CACHE.get("data") or [] if x["key"] == key), None)
    if a is None:
        return {"error": "Not found - press REFRESH"}
    an = _rel_norm(a["album"])
    heard = [_rel_norm(t["title"]) for t in a["tracks"]]
    rows = []
    for x in ARR["data"] or []:
        xn = _rel_norm(x.get("album") or "")
        titles = {_rel_norm(t) for _, t in x.get("tracks") or [] if t}
        pairs = {(_rel_norm(ar), _rel_norm(t)) for ar, t in x.get("tracks") or []}
        hit = sum(1 for h in heard if h in titles)
        sim = I._close(xn, an) if an else 0
        if sim < 0.6 and not hit:
            continue
        rows.append({"where": x["where"], "folder": x.get("folder") or "", "album": x.get("album") or "", "artist": x.get("artist") or "",
                     "files": x["files"], "different": len(pairs) if len(x.get("tracks") or []) == x["files"] and all(t for _, t in x.get("tracks") or []) else x["files"],
                     "name_match": round(sim, 2), "heard_found": hit})
    rows.sort(key=lambda r: (-r["heard_found"], -r["name_match"]))
    return {"album": a["album"], "artist": a["artist"], "ntracks": a.get("ntracks", ""), "heard": len(heard),
            "status": a["status"], "candidates": rows[:5], "drop": intake_paths().get("drop", "")}


RELEASES = DATA / "releases.json"        # Track-ID track key -> Discogs release (or {} = nothing sure found)
RELJOB = {"busy": False, "done": 0, "total": 0}


def release_lookup(keys):
    """Background: find the release of each Track-ID-only track on Discogs (about 2-3 requests per track)."""
    tok = settings().get("discogs_token", "")
    if not tok or RELJOB["busy"] or not keys:
        return
    RELJOB.update(busy=True, done=0, total=len(keys))

    def run():
        try:
            for k in keys:
                n = T.names().get(k)
                if n:
                    try:
                        r = I.discogs_release(n["artist"], n["title"], n.get("label", ""), n.get("released", ""), tok)
                        r["checked"] = time.strftime("%Y-%m-%d")
                    except Exception as ex:
                        log("discogs release lookup failed", n.get("artist"), n.get("title"), ex)
                        r = None
                    if r is not None:
                        cache = E.load_json(RELEASES, {})
                        cache[k] = r
                        E.save_json(RELEASES, cache)
                RELJOB["done"] += 1
        finally:
            RELJOB["busy"] = False
            log("discogs release lookup done", RELJOB["done"])
    threading.Thread(target=run, daemon=True).start()


def trackid_wants(lib, tidal, idx):
    """Track-ID is the main source: every sure ID from club / web set recordings that the TIDAL list doesn't
    have (Bandcamp- or Discogs-only tracks) becomes its own row, so nothing is missed."""
    have = {T.key(t["artist"], t["title"]) for a in tidal for t in a["tracks"]}
    out = []
    for k, n in T.names().items():
        hits = idx.get(k) or []
        weak = n.get("weak") and not hits
        if k in have or (not weak and not any(h["kind"] != "mine" for h in hits)):
            continue                                   # already in the TIDAL list / only from your own sets
        t, same = E.find_exact(lib, n["artist"], n["title"]) if lib else (None, False)
        own = ("yes" if same else "version") if t is not None else ""
        year = (n.get("released") or "")[:4]
        out.append({"key": "tid:" + k, "album": n["title"], "artist": n["artist"], "va": False, "type": "TRACK ID",
                    "year": year if year.isdigit() else "", "ntracks": "", "url": n.get("url", ""), "src": "trackid",
                    "label": n.get("label", ""), "first": 100000 + len(out),
                    "tracks": [{"artist": n["artist"], "title": n["title"], "own": own,
                                "coll": f'{t.get("Artist")} - {t.get("Name")}' if t is not None else "",
                                "stars": E.xml_to_stars(t.get("Rating")) if t is not None else None}],
                    "in_coll": 0, "owned": 1 if own == "yes" else 0,
                    "status": "have" if own == "yes" else ("maybe" if weak else ("part" if own else "dig")),
                    "weak_recs": n.get("recs", []) if weak else [],
                    "q": re.sub(r"\s+", " ", re.sub(r"[(\[].*?[)\]]", " ", n["artist"] + " " + n["title"])).strip()})
    # group by the Discogs release each track came out on (only verified matches), or join a TIDAL album row
    rel = E.load_json(RELEASES, {})
    grouped, by_id = [], {}
    for a in out:
        r = rel.get(a["key"][4:]) or {}
        if not r.get("id") or a["status"] == "maybe":
            grouped.append(a)
            continue
        tid_row = next((x for x in tidal if _rel_norm(x["album"]) == _rel_norm(r["title"]) and
                        (x["va"] or any(E._sim(p, q) >= 0.8 for p in E._artists(x["artist"]) for q in E._artists(r["artist"])))), None)
        if tid_row is not None:                         # the TIDAL list has that release: add the track there
            tid_row["tracks"] += a["tracks"]
            if tid_row["status"] == "have" and a["tracks"][0]["own"] != "yes":
                tid_row["status"] = "part"              # a heard track you don't own yet: never hide it under HAVE
            continue
        g = by_id.get(r["id"])
        if g is None:
            va = E.norm(r["artist"]) in ("various", "various artists")
            g = by_id[r["id"]] = dict(a, key="dg:" + str(r["id"]), album=r["title"], artist="Various Artists" if va else r["artist"],
                                      va=va, type=(r.get("kind") or "release").upper(), year=r.get("year") or a["year"],
                                      ntracks=str(r.get("ntracks") or ""), url=r.get("url", ""), src="discogs",
                                      label=" ".join(x for x in (r.get("label", ""), r.get("catno", "")) if x),
                                      format=r.get("format", ""), tracks=[], owned=0,
                                      q=re.sub(r"\s+", " ", ("" if va else r["artist"] + " ") + r["title"]).strip())
            grouped.append(g)
        g["tracks"] += a["tracks"]
        g["owned"] += a["owned"]
        g["first"] = min(g["first"], a["first"])
    for g in by_id.values():                            # status of a grouped release from its heard tracks
        own = [t["own"] for t in g["tracks"]]
        g["status"] = "have" if all(o == "yes" for o in own) else ("part" if any(own) else "dig")
    out = grouped
    ticks = E.load_json(WANTS_TICKS, {})
    for a in out:
        a["got_on"] = ticks.get(a["key"], "")
        if a["got_on"] and a["status"] != "have":
            a["status"] = "got"
    return out


def wants():
    """Dig list. Track-ID (every sure ID from club and web set recordings) is the main source; the TIDAL
    playlist export, when there is one, adds album names, track counts and links."""
    p = wants_csv()
    out_dir = trackid_out()
    if p is None and not out_dir:
        return {"albums": [], "source": "", "error": "No Track-ID results or TIDAL album list found yet."}
    lib = library()
    ticks = E.load_json(WANTS_TICKS, {})
    idx = T.load(out_dir, dj_table()) if out_dir else {}
    rel_m = RELEASES.stat().st_mtime if RELEASES.exists() else 0
    if RELJOB["busy"]:
        rel_m = WANTS_CACHE.get("rel_m", rel_m)        # don't rebuild for every finished lookup, only at the end
    sig = (str(p), p.stat().st_mtime if p else 0, lib.path.name if lib else "", lib.mtime if lib else 0,
           json.dumps(ticks, sort_keys=True), id(idx), len(idx), rel_m)
    if WANTS_CACHE["sig"] != sig:
        data = E.build_wants(lib, p, ticks) if p else []
        data += trackid_wants(lib, data, idx)
        love = artist_love(lib)
        for a in data:
            a["found"] = T.found_for([(t["artist"], t["title"]) for t in a["tracks"]], idx)
            names = set(E._artists(a.get("artist", ""))) | {x for t in a["tracks"] for x in E._artists(t.get("artist", ""))}
            names.discard("various artists")
            best = max(names, key=lambda x: love.get(x, (0, ""))[0], default="")
            a["love"], a["love_artist"] = love.get(best, (0, ""))
        for a in data:
            a["status0"], a["got0"] = a["status"], a.get("got_on", "")
        WANTS_CACHE.update(sig=sig, data=data, rel_m=rel_m)
        done = E.load_json(RELEASES, {})
        todo = [a["key"][4:] for a in data if a.get("src") == "trackid" and a["status"] != "maybe" and a["key"][4:] not in done]
        release_lookup(todo)
    try:
        mark_arrived(WANTS_CACHE["data"])
    except Exception:
        log("wants: arrived check failed", traceback.format_exc())
    n_tid = sum(len(a["tracks"]) for a in WANTS_CACHE["data"] if a.get("src") in ("trackid", "discogs"))
    return {"albums": WANTS_CACHE["data"], "source": ("Track-ID" + (f" ({n_tid} not on TIDAL)" if n_tid else "")) + (" + " + p.name if p else ""),
            "updated": time.strftime("%d.%m.%Y %H:%M", time.localtime(p.stat().st_mtime)) if p else time.strftime("%d.%m.%Y %H:%M"),
            "collection": lib.path.name if lib else "", "lookup": dict(RELJOB),
            "arrived_busy": ARR["busy"] and ARR["data"] is None,
            "has_discogs": bool(settings().get("discogs_token"))}


# ---------------------------------------------------------------- intake (new albums -> FLAC master + MP3 mirror)
INTAKE_LOG = DATA / "intake_log.jsonl"
INTAKE = {"busy": False, "queue": [], "now": "", "step": "", "done": [], "errors": []}
INTAKE_LOCK = threading.Lock()


def intake_paths():
    st = settings().get("intake", {})
    if not st.get("mp3"):                   # first guess: the folder that holds the genre folders of the MP3 tree
        lib = library()
        if lib is not None:
            from collections import Counter
            c = Counter()
            for t in lib.tracks[:4000]:
                loc = unquote(t.get("Location") or "").replace("file://localhost/", "")
                parts = loc.split("/")
                if len(parts) > 4:
                    c["/".join(parts[:-3])] += 1
            if c:
                st = dict(st, mp3_guess=c.most_common(1)[0][0].replace("/", "\\"))
    return st


def intake_log():
    if not INTAKE_LOG.exists():
        return []
    return [json.loads(x) for x in INTAKE_LOG.read_text(encoding="utf-8").splitlines() if x.strip()]


INTAKE_RB = DATA / "intake_in_rekordbox.json"  # {log time: date} filed albums the owner ticked off as imported into Rekordbox


_CF = {}


def collection_folders():
    """{mp3 folder (lowercase, /): number of tracks in the newest collection export} - stays on this PC."""
    lib = library()
    if lib is None:
        return None
    if _CF.get("k") != (str(lib.path), lib.mtime):
        n = {}
        for t in lib.tracks:
            loc = urllib.parse.unquote(t.get("Location") or "").replace("file://localhost/", "").replace("\\", "/")
            d = loc.rsplit("/", 1)[0].lower()
            n[d] = n.get(d, 0) + 1
        _CF.update(k=(str(lib.path), lib.mtime), n=n, name=lib.path.name,
                   date=time.strftime("%Y-%m-%d %H:%M", time.localtime(lib.mtime)))
    return _CF["n"]


def filed_log():
    """Every filed album not yet ticked off as in Rekordbox, plus the last 15 that were (newest first)."""
    rb = E.load_json(INTAKE_RB, {})
    ents = intake_log()[::-1]
    locs = collection_folders()
    for e in ents:
        e["rb"] = rb.get(e.get("t"), "")
        if locs is not None:                   # how many of its MP3s the newest collection export in IN already has
            e["inxml"] = locs.get(str(e.get("mp3") or "").replace("\\", "/").rstrip("/").lower(), 0)
    return [e for e in ents if not e["rb"]] + [e for e in ents if e["rb"]][:15]


DUP = {"idx": None, "busy": False, "sig": None, "at": 0.0}


def dup_index(st):
    """Every track of the library: the collection export, plus the folders in the MP3 and FLAC trees the export does
    not know yet (just filed, or never imported). Only reads."""
    lib, rows = library(), []
    for t in (lib.tracks if lib else []):
        rows.append((I.track_key(t.get("Artist"), t.get("Name"), t.get("TotalTime")), str(track_file(t).parent)))
    low = lambda p: str(p).replace("\\", "/").rstrip("/").lower()
    known = {low(w) for _, w in rows}
    known |= {k.rsplit("/", 1)[0] for k in known if I.DISC.match(k.rsplit("/", 1)[-1])}      # .../Album/CD1 -> .../Album
    seen = set()                                    # genre/release that is covered: the FLAC twin needs no second look
    for root in (st["mp3"], st["flac"]):
        def skip(d):
            rel = low(d.relative_to(root))
            hit = low(d) in known if root == st["mp3"] else rel in seen
            seen.add(rel)
            return hit
        for a in I.scan(root, skip, limit=None):
            rows += [(k, a["path"]) for k in a["keys"]]
    return I.index_tracks(rows)


def dup_refresh(st, fresh=False):
    """Builds the index in the background: the first look through a big library takes a while."""
    lib = library()
    sig = (st["mp3"], st["flac"], str(lib.path) if lib else "", lib.mtime if lib else 0, INTAKE_LOG.stat().st_size if INTAKE_LOG.exists() else 0)
    with INTAKE_LOCK:
        if DUP["busy"] or (DUP["idx"] is not None and DUP["sig"] == sig and time.time() - DUP["at"] < 600 and not fresh):
            return
        DUP["busy"] = True

    def work():
        try:
            DUP.update(idx=dup_index(st), sig=sig, error="")
        except Exception as ex:
            log("doubles check failed", traceback.format_exc())
            DUP.update(error=str(ex) or type(ex).__name__, sig=sig, idx=DUP["idx"] or {})
        finally:
            DUP.update(busy=False, at=time.time())
    threading.Thread(target=work, daemon=True).start()


def dup_for(a, st, new_idx):
    """Is this new album already in the library, or a second time in NEW MUSIC?"""
    out = {"lib": I.find_doubles(a["keys"], DUP["idx"] or {}), "new": I.find_doubles(a["keys"], new_idx, a["path"])}
    if out["lib"]:                                  # only an MP3 there and lossless here: the new one is the better copy
        w = Path(out["lib"]["where"])
        try:
            w = Path(st["flac"]) / w.relative_to(st["mp3"])
        except ValueError:
            pass
        try:
            there = any(f.suffix.lower() in I.LOSSLESS for f in w.rglob("*")) if w.is_dir() else False
        except OSError:
            there = False
        out["lib"]["better"] = not there and any("." + k in I.LOSSLESS for k in a["kinds"])
    return out if out["lib"] or out["new"] else None


def intake_state(fresh=False):
    st = intake_paths()
    out = {"has_discogs": bool(settings().get("discogs_token")), "paths": st, "job": {k: INTAKE[k] for k in ("busy", "now", "step", "done", "errors")},
           "queue": len(INTAKE["queue"]), "log": filed_log(), "export": {k: _CF.get(k) for k in ("name", "date")}, "albums": [], "folders": [], "words": []}
    if not (st.get("drop") and st.get("flac") and st.get("mp3")):
        return out
    folders = I.genre_folders(st["flac"], st["mp3"])
    learned = I.learn(library(), st["mp3"])
    queued = {q["path"] for q in INTAKE["queue"]} | ({INTAKE["now"]} if INTAKE["now"] else set())
    pocket = pocket_index()
    found_idx = T.load(trackid_out(), dj_table()) if trackid_out() else {}
    year = time.strftime("%Y")
    web = E.load_json(WEB_GENRES, {})
    marks = E.load_json(INTAKE_MARKS, {})
    dup_refresh(st, fresh)
    waiting = I.scan(st["drop"])
    new_idx = I.index_tracks([(k, a["path"]) for a in waiting for k in a["keys"]])
    albums = []
    for a in waiting:
        a = dict(a)
        a["dup"] = dup_for(a, st, new_idx)
        a["sug"] = I.suggest(a, learned, folders)
        a["queued"] = a["path"] in queued
        a["pocket"] = pocket_match(a, pocket)
        a["mark"] = marks.get(a["path"], {}).get("m", "")
        a["mark_t"] = marks.get(a["path"], {}).get("t", "")
        heard = [tuple(x.split(" - ", 1)) for x in (a["pocket"] or {}).get("all", []) if " - " in x]
        a["found"] = T.found_for(list(a.get("tracks", [])) + heard, found_idx)
        # "new this year": came into NEW MUSIC this year and the files aren't years old (gifted/old copies)
        a["new"] = bool(a.get("added", "").startswith(year) and a.get("filedate", "") >= str(int(year) - 1))
        a["web"] = web.get(web_key(a["artist"], a["album"]))
        albums.append(a)
    # Pocket ID albums first (newest night = latest in the playlist first), the rest as they were
    # pushed back ("later") go below the rest, "discard?" at the very bottom
    # order: club finds (pocket) first, then web-set finds, then new this year (newest first), then the rest
    for a in albums:
        a["prio"] = prio((a["found"] or {}).get("kinds", []), a["pocket"], a["new"])
    albums.sort(key=lambda a: ({"": 0, "later": 1, "discard": 2}.get(a["mark"], 0), a["prio"],
                               -(a["pocket"] or {}).get("pos", 0), -int((a.get("added") or "0").replace("-", "") or 0), a["mark_t"]))
    for a in albums:
        a.pop("tracks", None)
        a.pop("keys", None)
    out.update(dupcheck={"busy": DUP["busy"], "error": DUP.get("error", "")}, albums=albums, folders=folders, words=learned["words"], all_words=learned.get("all_words", []), groups=learned.get("groups", []), pocket_total=sum(1 for a in albums if a["pocket"]))
    return out


WEB_GENRES = DATA / "web_genres.json"
INTAKE_MARKS = DATA / "intake_marks.json"      # {album path: {"m": "later"|"discard", "t": date}} - only marks, nothing moved


def web_key(artist, album):
    return E.norm(artist) + "|" + E.norm(album)


POCKET_CACHE = {"sig": None, "idx": []}


def pocket_index():
    """Albums from the 'Pocket IDs · All Nights' TIDAL list: [(norm album, norm artist, va, heard, last position)]."""
    p = wants_csv()
    if p is None:
        return []
    sig = (str(p), p.stat().st_mtime)
    if POCKET_CACHE["sig"] != sig:
        import csv
        idx = {}
        with open(p, encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                alb = (r.get("album") or "").strip()
                if not alb:
                    continue
                aart = (r.get("album_artist") or r.get("artist") or "").strip()
                k = r.get("album_id") or (E.norm(aart) + "|" + E.norm(alb))
                e = idx.setdefault(k, {"album": alb, "artist": aart, "na": _alb_norm(alb),
                                       "nar": E.norm(aart), "va": E.norm(aart) in ("various artists", "various", "va"),
                                       "heard": [], "pos": 0})
                e["heard"].append(f'{r.get("artist", "")} - {r.get("title", "")}')
                e["pos"] = max(e["pos"], int(r.get("position") or 0))
        POCKET_CACHE.update(sig=sig, idx=list(idx.values()))
    return POCKET_CACHE["idx"]


def _alb_norm(s):
    """'Midnight Sequence - EP' / 'Murmur EP [2017]' -> 'midnight sequence' / 'murmur'"""
    s = E.norm(re.sub(r"[(\[].*?[)\]]", " ", s or ""))
    return re.sub(r"\s+(ep|lp|single)$", "", s).strip()


def pocket_match(a, idx):
    """Is this new album one of the Pocket ID albums? Album name must match, artist too unless it's a compilation."""
    hay = _alb_norm(a.get("album") or ""), E.norm(a.get("folder") or "")
    art = E.norm(a.get("artist") or "") + " " + hay[1]
    for e in idx:
        na = e["na"]
        if len(na) < 3:
            continue
        if not (na == hay[0] or (len(na) >= 6 and (na in hay[0] or na in hay[1]))):
            continue
        if e["va"] or (e["nar"] and e["nar"].split(" ")[0] in art) or E.norm(a.get("artist") or "") in ("various artists", "va", "various"):
            return {"album": e["album"], "artist": e["artist"], "heard": e["heard"][:6], "all": e["heard"],
                    "n": len(e["heard"]), "pos": e["pos"]}
    return None


def dj_table():
    """The owner's recording -> DJs list. Private: kept only on this PC (dropped into IN or OUT/.crateboy), never in the repo."""
    for p in (DATA / "djs.json", IN / "djs.json"):
        if p.is_file():
            return E.load_json(p, {})
    return {}


def trackid_out():
    p = BASE.parent.parent / "Track ID Tool" / "SO808" / "OUT"
    return p if p.is_dir() else None


def in_drop(p):
    """A path, only if it lies inside the NEW MUSIC folder (the player may read nothing else)."""
    drop = intake_paths().get("drop")
    if not drop or not p:
        return None
    try:
        f, d = Path(p).resolve(), Path(drop).resolve()
        f.relative_to(d)
        return f
    except (ValueError, OSError):
        return None


def tick_wants_for(entry):
    """A filed album that is on the dig list gets scratched off automatically."""
    try:
        w = wants()
        name = E.norm(Path(entry["src"]).name)
        ticks = E.load_json(WANTS_TICKS, {})
        for a in w["albums"]:
            na = E.norm(a["album"])
            if na and len(na) > 2 and na in name and (a["va"] or E.norm(a["artist"]).split(" ")[0] in name):
                ticks.setdefault(a["key"], time.strftime("%Y-%m-%d"))
        E.save_json(WANTS_TICKS, ticks)
    except Exception as ex:
        log("intake: dig list tick failed", ex)


def intake_worker():
    while True:
        with INTAKE_LOCK:
            if not INTAKE["queue"]:
                INTAKE.update(busy=False, now="", step="")
                return
            it = INTAKE["queue"].pop(0)
            INTAKE.update(busy=True, now=it["path"], step="starting")
        st = intake_paths()
        try:
            r = I.run_album(it["path"], it["genre"], it["folder"], st["flac"], st["mp3"], st["drop"], INTAKE_LOG,
                            progress=lambda a, b: INTAKE.update(step=f"{a} · {b}"), tidy=it.get("tidy", True))
        except Exception as ex:
            r = {"ok": False, "error": str(ex)}
        name = Path(it["path"]).name
        if r.get("ok"):
            INTAKE["done"].append(name)
            tick_wants_for(r)
            log("intake ok", name, r.get("files"), "files ->", it["folder"])
        else:
            INTAKE["errors"].append(f"{name}: {r.get('error')}")
            log("intake FAILED", name, r.get("error"))


# ---------------------------------------------------------------- http
# ---------------------------------------------------------------- gear: XDJ sticks + H6 card (read only)
SETS_IN = DATA / "sets_in.json"
PARTNERS = DATA / "partner_lists.json"      # {set name: the pasted list of the one you played b2b with}
PREVIEW = {}   # take id -> analysis plan (with the BEFORE picture)
GEAR = {"busy": False, "step": "", "done": 0, "total": 0, "name": "", "error": "", "result": None}


def myset_dir():
    return BASE.parent.parent / "Track ID Tool" / "SO808" / "IN" / "my sets"


def _winname(s):
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", s or "")
    return re.sub(r"\s+", " ", s).strip(" .")[:150]


def _take_key(t):
    return t.get("key") or f"{t['name']}|{t['bytes']}"


def gear_scan():
    """Sticks and recorder cards. A recording is known by its name and size; but the H6 counts from 1 again on an empty card
    and cuts long nights into parts of exactly the same size. So one that began at another time than the one brought in
    under that name is a new one, with a key of its own."""
    sticks, recs = DV.scan()
    done, clk, new = E.load_json(SETS_IN, {}), E.load_json(H6_CLOCK, {}).get("off"), set(settings().get("gear_new", []))
    for t in (t for r in recs for t in r.get("takes", [])):
        k, c = _take_key(t), t.get("clock")
        rec = done.get(k)
        if not rec or not c:
            continue
        was = (rec.get("clocks") or {}).get(k)
        if was is not None:
            other = abs(was - c) > 12 * 3600
        else:                                           # brought in by an older version: its date has to fit
            try:
                m = re.match(r"(\d{2})\.(\d{2})\.(\d{4})", rec.get("day") or rec.get("name") or "")
                day = dt.date(int(m[3]), int(m[2]), int(m[1])) if m else None
                other = clk is not None and bool(day) and abs((dt.datetime.fromtimestamp(c).date() + dt.timedelta(days=clk) - day).days) > 2
            except (ValueError, OverflowError, OSError):
                other = False
        if other or f"{k}|{int(c)}" in new:             # new: you said so (NOT THE SAME)
            t["key"] = f"{k}|{int(c)}"
    return sticks, recs


def _fits(h, secs):
    return h["n"] >= 5 and (not secs or 0.6 * secs <= h["total"] <= 4 * secs)


GEAR_SEEN = DATA / "gear_seen.json"
GEAR_PINS = DATA / "gear_pins.json"
H6_CLOCK = DATA / "h6_clock.json"      # last known clock offset (days), kept for after the card is cleared


def gear_pins():
    """Pairings confirmed by hand: {"ZOOM0013|835172352": {"hists": [["H:\\", 63], ["E:\\", 8]],
    "day": "19.12.2026", "b2b": ""}}. hists [] = this recording has no stick list. They beat every guess."""
    return E.load_json(GEAR_PINS, {})


def clock_offset(takes, done):
    """The H6 clock is years off but keeps running, so one recording with a known date fixes all of them.
    Known dates: a WAV renamed by hand ("16.11.2026 - ...") or a set already brought in under a dated name.
    Returns the offset in days (median of all anchors), or None."""
    def anchors(use_brought):
        out = []
        for t in takes:
            if not t.get("clock"):
                continue
            n = done.get(_take_key(t), {}).get("name", "") if use_brought else t.get("file", "")
            m = re.match(r"(\d{2})\.(\d{2})\.(\d{4})", n or "")
            if m:
                try:
                    real = dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
                except ValueError:
                    continue
                out.append((real - dt.datetime.fromtimestamp(t["clock"]).date()).days)
        return out
    offs = anchors(False) or anchors(True)      # a WAV you renamed yourself beats a name Crate Boy guessed
    if not offs:
        return None
    offs.sort()
    return offs[len(offs) // 2]


def clock_ok(t, off):
    """A date weeks ago or in the future for something not brought in yet: the H6 lost its clock (battery change)."""
    ago = (dt.datetime.now() - dt.datetime.fromtimestamp(t["clock"]) - dt.timedelta(days=off)).days
    return -2 <= ago <= 21 or _take_key(t) in E.load_json(SETS_IN, {})


def take_day(t, seen, off=None):
    """The set's date: the recorder's own clock corrected by clock_offset(); without any known date, the day the
    card was first plugged in with this recording (before noon counts as the night before)."""
    if off is not None and t.get("clock"):
        # sets start late: a start before noon (also one pushed past midnight by the clock's hour drift) is the night before
        when = dt.datetime.fromtimestamp(t["clock"]) + dt.timedelta(days=off)
        if clock_ok(t, off):
            return (when - dt.timedelta(days=1) if when.hour < 12 else when).strftime("%d.%m.%Y")
    k = _take_key(t)
    if k not in seen:
        seen[k] = dt.datetime.now().isoformat(timespec="minutes")
    when = dt.datetime.fromisoformat(seen[k])
    return (when - dt.timedelta(days=1) if when.hour < 12 else when).strftime("%d.%m.%Y")


def _title_hit(title, text):
    """A (misheard) spoken note names this track: most of the title's longer words are in it."""
    w = [x for x in E.norm(title).split() if len(x) >= 4]
    if not w:
        return False
    return sum(1 for x in w if x in text) >= max(1, round(0.6 * len(w)), 2 if len(w) >= 2 else 1)


def gear_anchors(sticks, takes, day_of, span_of=None):
    """Pairings of recordings and stick histories that are KNOWN, not guessed from lengths:
    sets already brought in, spoken phone notes (they carry the day), and the tracklists (.txt) of your
    dated sets in Track-ID's my sets. span_of(take) -> (start, end) datetimes on the corrected clock, or None.
    Returns {take_id: [(root, hid), ...]}."""
    fixed = collections.defaultdict(set)
    done = E.load_json(SETS_IN, {})
    by_day = collections.defaultdict(list)
    for t in takes:
        by_day[day_of[t["id"]]].append(t["id"])
        rec = done.get(_take_key(t)) or {}
        if rec.get("sure"):          # only pairings that were certain when brought in (GO's guesses were not)
            for r, h in rec.get("hists", []):
                fixed[t["id"]].add((r, int(h)))
    hist = [(s["root"], h["id"], DV.history_tracks(s, h["id"])) for s in sticks for h in DV.history_list(s) if h["n"] >= 3]

    def pin(day, root, hid):
        for tid in by_day.get(day, []):
            if not any(r == root for r, _ in fixed[tid]):
                fixed[tid].add((root, hid))

    # spoken notes, grouped by the night they were said in (before noon = the night before)
    notes = list(inbox())
    try:
        for f in myset_dir().glob("*.crateboy.json"):
            notes += E.load_json(f, [])
    except OSError:
        pass
    nights = collections.defaultdict(list)
    for n in notes:
        try:
            when = dt.datetime.fromisoformat(f"{n['day']} {n.get('t') or '12:00:00'}")
        except (KeyError, ValueError, TypeError):
            continue
        if n.get("text"):
            nights[(when - dt.timedelta(days=1) if when.hour < 12 else when).strftime("%d.%m.%Y")].append(
                (when, set(E.norm(n["text"]).split())))
    for night, ns in nights.items():
        def hits(tr):
            # distinct tracks named (a title like "Stars" would otherwise match every "three stars")
            got = len({E.norm(t.get("title")) for t in tr if any(_title_hit(t.get("title"), x) for _, x in ns)})
            return (got, got / max(1, len(tr)))      # more tracks named, then the tighter list
        best = max(((hits(tr), r, hid) for r, hid, tr in hist), key=lambda b: b[0], default=((0, 0), None, None))
        if best[0][0] < 3 or best[0][0] < 0.4 * len(ns):
            continue
        # the recording running closest to when the notes were said (the card's clock is only right to the day)
        t0, t1 = min(w for w, _ in ns), max(w for w, _ in ns)
        cands = []
        for t in takes:
            sp = span_of(t) if span_of else None
            if sp:
                gap = max(0.0, (sp[0] - t1).total_seconds(), (t0 - sp[1]).total_seconds())
                if gap < 8 * 3600:
                    cands.append((gap, t["id"]))
        if cands:
            tid = min(cands)[1]
            if not any(r == best[1] for r, _ in fixed[tid]):
                fixed[tid].add((best[1], best[2]))
    # tracklists of your own dated sets ("DD.MM.YYYY - ....txt", exported from rekordbox)
    try:
        lists = list(myset_dir().glob("*.txt"))
    except OSError:
        lists = []
    for f in lists:
        m = re.match(r"(\d{2}\.\d{2}\.\d{4})", f.name)
        if not m or m.group(1) not in by_day:
            continue
        try:
            raw = f.read_bytes()
            txt = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8", "replace")
        except (OSError, UnicodeDecodeError):
            continue
        rows = [r.split("\t") for r in txt.splitlines()[1:] if r.strip()]
        titles = {E.norm(r[7]) for r in rows if len(r) > 7 and r[7].strip()}
        if len(titles) < 3:
            continue
        best = max(((len(titles & {E.norm(t.get("title")) for t in tr}), r, hid) for r, hid, tr in hist), default=(0, None, None))
        if best[0] >= 0.6 * len(titles):
            pin(m.group(1), best[1], best[2])
    return {k: sorted(v) for k, v in fixed.items() if v}


def gear_state():
    sticks, recs = gear_scan()
    done = E.load_json(SETS_IN, {})
    seen = E.load_json(GEAR_SEEN, {})
    n_seen = len(seen)
    out_s = []
    for s in sticks:
        if s.get("error"):
            out_s.append({"root": s["root"], "error": s["error"], "histories": []})
            continue
        out_s.append({"root": s["root"], "label": s.get("label", ""), "histories": DV.history_list(s)})
    out_r = []
    pins = gear_pins()
    for r in recs:
        takes = []
        off = clock_offset(r.get("takes", []), done)
        clk = E.load_json(H6_CLOCK, {})
        if off is not None and clk.get("off") != off:
            E.save_json(H6_CLOCK, {"off": off, "on": time.strftime("%Y-%m-%d %H:%M")})
        elif off is None and clk.get("off") is not None:
            off = clk["off"]                # card cleared: the H6 clock is still off by the same amount
        raw = r.get("takes", [])
        day_of = {t["id"]: (pins.get(_take_key(t)) or {}).get("day") or take_day(t, seen, off) for t in raw}
        good = [s for s in sticks if not s.get("error")]
        try:
            # sticks with the most histories first: the main stick leads, a "to rate" stick can add to a night
            good.sort(key=lambda s: -len(s["db"]["history"]))
            span = (lambda t: (dt.datetime.fromtimestamp(t["clock"]) + dt.timedelta(days=off),
                               dt.datetime.fromtimestamp(t["clock"]) + dt.timedelta(days=off, seconds=t.get("secs") or 0))
                    if off is not None and t.get("clock") else None)
            hl = [(s["root"], DV.history_list(s)) for s in good]
            roots = {s["root"] for s in good}
            pinned = {t["id"]: [(r, int(h)) for r, h in pins[_take_key(t)]["hists"] if r in roots]
                      for t in raw if _take_key(t) in pins}
            anc = gear_anchors(good, raw, day_of, span)
            for tid, hs in pinned.items():
                anc[tid] = hs
            # known pairings first; if they contradict each other, your pins alone; last, lengths only (never sure)
            chain = DV.chain_match(raw, hl, anc) or (DV.chain_match(raw, hl, pinned) if pinned else {})
            if not chain:
                chain = {k: [dict(x, sure=False) for x in v] for k, v in DV.chain_match(raw, hl).items()}
                log("gear: matching fell back to lengths only")
            for tid, hs in pinned.items():
                chain[tid] = [{"root": r, "id": h, "sure": True, "pinned": True} for r, h in hs]
        except Exception:
            log("gear: matching histories failed", traceback.format_exc())
            chain = {}
        for i, t in enumerate(raw):
            t = dict(t, brought=done.get(_take_key(t)), length=DV.nice_len(t.get("secs")), day=day_of[t["id"]],
                     when=(dt.datetime.fromtimestamp(t["clock"]) + dt.timedelta(days=off)).strftime("%a %d.%m. %H:%M") if off is not None and t.get("clock") and clock_ok(t, off) else "")
            t["day_guess"] = bool(t.get("clock")) and off is not None and not clock_ok(t, off)
            t["suggest"] = chain.get(t["id"], [])
            pin = pins.get(_take_key(t))
            if pin is not None:
                t["pin"] = pin
            if not t["suggest"] and i == 0 and pin is None:   # no chain (no clock): the newest history that fits its length
                t["suggest"] = [{"root": s["root"], "id": h["id"], "sure": False} for s in out_s
                                for h in [next((h for h in reversed(s["histories"]) if _fits(h, t.get("secs"))), None)] if h]
            takes.append(t)
        out_r.append({"root": r["root"], "label": r.get("label", ""), "takes": takes, "other": r.get("other", []), "error": r.get("error", "")})
    if len(seen) != n_seen:
        E.save_json(GEAR_SEEN, seen)
    return {"me": settings().get("dj_name", ""), "b2b_partners": settings().get("b2b_partners", []), "sticks": out_s, "recorders": out_r, "dest": str(myset_dir()), "dest_ok": myset_dir().is_dir(),
            "job": {k: v for k, v in GEAR.items()}}


def _stick(root):
    for s in gear_scan()[0]:
        if s["root"] == root and not s.get("error"):
            return s
    return None


def gear_history(root, hid, root2="", hid2=""):
    tr, _, err = _pick_tracks({"root": root, "hid": hid, "root2": root2, "hid2": hid2})
    if err:
        return {"error": err}
    return {"tracks": tr, "bpm": DV.bpm_range(tr), "style": DV.style_words(tr), "arc": DV.arc_word(tr)}


def gear_name(take, tracks, word=""):
    day = dt.date.today().strftime("%d.%m.%Y")
    parts = [day, word or "set", DV.bpm_range(tracks), DV.nice_len(take.get("secs"))]
    return " - ".join(p for p in parts if p)


def _master_set(src, dst, master=True, trim=True, cut_in=None, cut_out=None):
    """Raw recording -> MP3 320 with the owner's Ableton set chain and a tidy start/end (see mastering.py)."""
    tmp = dst.with_name(dst.name + ".part")
    GEAR.update(step="LISTENING", done=0, total=100)
    plan = PREVIEW.get(str(src)) or MS.analyze(src, lambda f: GEAR.update(done=int(f * 15)))
    PREVIEW[str(src)] = plan
    plan = dict(plan)
    if cut_in is not None:                  # set by hand in FUSE: a soft start there
        plan.update(cut_in=max(0.0, float(cut_in)), fade_in=4.0, manual=True)
    if cut_out is not None:                 # set by hand: a soft landing there
        plan.update(cut_out=min(plan.get("secs") or 1e9, float(cut_out)), fade_out=10.0, manual=True)
    if (cut_in is not None or cut_out is not None) and not trim:
        trim = True
    GEAR.update(step="MASTERING" if master else "COPYING")
    res = MS.render(src, tmp, plan, lambda f: GEAR.update(done=15 + int(f * 85)), master=master, trim=trim)
    os.replace(tmp, dst)
    return dict(plan, out_secs=res["length"], master=master, trim=trim, env_after=res["env"])


def set_check(raw, mp3, how):
    """Listen through the finished MP3: planned length, no broken data, no holes or clicks of silence. A hole
    is then looked up in the raw recording too, to tell the card's own glitch from one made here."""
    try:
        qc = Q.check_set(mp3, how.get("out_secs"))
        qc.pop("peak_db", None)
        qc["problems"] = [p for p in qc["problems"] if not p.startswith("peak")]   # the limiter keeps -1 dB
        found = []
        for t, l in qc.get("holes", [])[:10]:
            at = (how.get("cut_in") or 0.0) + t if how.get("trim") else t
            r = Q.scan_holes(raw, t0=max(0.0, at - 2), t1=at + 2)
            found.append({"t": t, "ms": int(l * 1000), "in_recording": bool(r["holes"])})
        qc["holes"] = found
        qc["ok"] = not qc["problems"]
        qc["made_here"] = sum(1 for h in found if not h["in_recording"])
        log("gear check", Path(mp3).name, "ok" if qc["ok"] else qc["problems"])
        return qc
    except Exception as ex:
        log("gear check failed", ex)
        return {"ok": None, "problems": [f"check could not run: {ex}"]}


def gear_preview(take_id):
    """Listen through a recording (read only) and say where it would cut and fade, with a level picture."""
    if GEAR["busy"]:
        return {"error": "Busy bringing a set in, try again in a moment."}
    take = next((t for r in gear_scan()[1] for t in r.get("takes", []) if t["id"] == take_id), None)
    if not take:
        return {"error": "That recording is not on a plugged-in card any more."}

    def job():
        GEAR.update(busy=True, step="LISTENING", done=0, total=100, name=take["name"], error="", result=None)
        try:
            PREVIEW[take["wav"]] = MS.analyze(take["wav"], lambda f: GEAR.update(done=int(f * 100)))
        except Exception as ex:
            log("gear preview error", traceback.format_exc())
            GEAR["error"] = str(ex)
        finally:
            GEAR.update(busy=False, step="")

    threading.Thread(target=job, daemon=True).start()
    return {"ok": True}


def _pick_tracks(d):
    """The tracklist picked in FUSE: one history, plus optionally one from a second stick (merged in by BPM)."""
    out, hists = [], []
    for rk, hk in (("root", "hid"), ("root2", "hid2")):
        if d.get(rk) and d.get(hk) not in (None, ""):
            s = _stick(d[rk])
            if not s:
                return [], [], "That stick is not plugged in any more."
            tr = DV.history_tracks(s, int(d[hk]))
            out = DV.merge_tracks(out, tr) if out else tr
            hists.append([d[rk], int(d[hk])])
    return out, hists, ""


def gear_retrack(d):
    """Swap the tracklist of a set that was already brought in (wrong history picked). The MP3 stays as it is;
    the old list is kept next to it as .csv.old. Track-ID has to run again on the set afterwards."""
    take = next((t for r in gear_scan()[1] for t in r.get("takes", []) if t["id"] == d.get("take")), None)
    done = E.load_json(SETS_IN, {})
    rec = done.get(_take_key(take)) if take else None
    if not rec or not Path(rec.get("mp3", "")).is_file():
        return {"error": "That set isn't in Track-ID's folder (brought in sets only)."}
    tracks, hists, err = _pick_tracks(d)
    if err:
        return {"error": err}
    mp3 = Path(rec["mp3"])
    csvf = mp3.with_suffix(".csv")
    if csvf.exists():
        k = 1
        while mp3.with_name(f"{mp3.stem}.csv.old{k if k > 1 else ''}").exists():
            k += 1
        csvf.rename(mp3.with_name(f"{mp3.stem}.csv.old{k if k > 1 else ''}"))
    if tracks:
        csvf.write_text(DV.csv_text(tracks), encoding="utf-8-sig")
    rec.update(history=f"{d.get('root')} {d.get('hname', '')}".strip() if tracks else "", hists=hists,
               tracks=[{k2: t.get(k2) for k2 in ("n", "artist", "title", "album", "label", "bpm", "key", "length", "stars", "path", "placed")}
                       for t in tracks], retracked=time.strftime("%Y-%m-%d %H:%M"))
    done[_take_key(take)] = rec
    E.save_json(SETS_IN, done)
    log("gear: new tracklist for", mp3.name, len(tracks), "tracks")
    return {"ok": True, "name": mp3.stem, "tracks": len(tracks)}


LISTEN_V = 2      # sets checked by an older listening check are offered again


def listen_check(mp3, tracks):
    """Listening check: each stick track is looked for by its sound in the finished set MP3 (all on this PC).
    Found ones get their real minute (heard_at); ones that were checked but not heard (loaded, not played) are
    left out of the list; ones whose file couldn't be read stay in without a time."""
    chk = [t for t in tracks if t.get("file") and Path(t["file"]).is_file()]
    if not chk:
        return tracks, None
    GEAR.update(step="LISTENING CHECK", done=0, total=100)
    res = LS.place(mp3, chk, lambda f: GEAR.update(done=int(f * 100)))
    at = {id(t): r for t, r in zip(chk, res)}
    keep, dropped = [], []
    for t in tracks:
        r = at.get(id(t))
        if r is None:
            keep.append(dict(t, heard_at=None))
        elif r["start"] is None:
            dropped.append(f"{t.get('artist', '')} - {t.get('title', '')}")
        else:
            keep.append(dict(t, heard_at=r["start"], heard_to=r.get("end") if r.get("sure") else None, heard_sure=r.get("sure", False)))
    found = sum(1 for t in keep if t.get("heard_at") is not None)
    if found < max(1, 0.4 * len(chk)):
        # heard too little to trust (wrong list for this recording, or a recording it can't follow): the stick list
        # stays exactly as it was, nothing is dropped, and Track-ID spreads it as before
        log("listening check unsure", Path(mp3).name, f"only {found}/{len(chk)} heard: list kept as it was", "not heard:", dropped)
        log("listening check detail", [(t.get("title", "")[:24], r["start"], r.get("end"), r["score"], r["ratio"]) for t, r in zip(chk, res)])
        return [dict(t, heard_at=None) for t in tracks], {"found": found, "of": len(chk), "dropped": [], "unsure": True,
                                                         "on": time.strftime("%Y-%m-%d %H:%M"), "v": LISTEN_V}
    for i, t in enumerate(keep):
        t["n"] = i + 1
    summ = {"found": found, "of": len(chk), "dropped": dropped, "on": time.strftime("%Y-%m-%d %H:%M"), "v": LISTEN_V}
    log("listening check", Path(mp3).name, f"{found}/{len(chk)} heard", "not heard:", dropped)
    log("listening check detail", [(t.get("title", "")[:24], r["start"], r.get("end"), r["score"], r["ratio"]) for t, r in zip(chk, res)])
    return keep, summ


AUTO_MOST = 400                 # tracks looked for in one recording, newest lists first


def auto_lists():
    """Every track of every list on the plugged-in sticks, each once, newest lists first: [track], [(root, list id, {files})]."""
    out, lists, seen = [], [], set()
    for s in gear_scan()[0]:
        for h in [] if s.get("error") else reversed(DV.history_list(s)):
            tr = [t for t in DV.history_tracks(s, h["id"]) if t.get("file")]
            lists.append((s["root"], h["id"], {t["file"] for t in tr}))
            for t in tr:
                k = (E.norm(t.get("title")), E.norm(t.get("artist")), t.get("length"))       # the same track on both sticks
                if k not in seen:
                    seen.add(k)
                    out.append(dict(t, _key=k))
    return out[:AUTO_MOST], lists


def listen_auto(mp3, tracks, lists):
    """Which of these tracks play in the set, and when. No list has to be chosen: what is heard is in, in the order it is
    heard. Returns (tracks with heard_at, summary, [[root, list]] that explain them)."""
    GEAR.update(step="LISTENING CHECK", done=0, total=100)
    res = LS.find(mp3, tracks, lambda f: GEAR.update(done=int(f * 100)))
    got = sorted((dict(t, heard_at=r["start"], heard_to=r["end"], heard_sure=True, _r=r) for t, r in zip(tracks, res) if r), key=lambda t: t["_r"]["start"])
    keep = []
    for t in got:                                       # two versions of one song at the same spot: the better match
        twin = next((x for x in keep if min(x["_r"]["end"], t["_r"]["end"]) - t["_r"]["start"] > 0.6 * min(x["_r"]["end"] - x["_r"]["start"], t["_r"]["end"] - t["_r"]["start"])
                     and I.same_song(I.song(x.get("artist"), x.get("title")), I.song(t.get("artist"), t.get("title")))), None)
        if twin is None:
            keep.append(t)
        elif t["_r"]["score"] > twin["_r"]["score"]:
            keep[keep.index(twin)] = t
    left, hists = {t["file"] for t in keep}, []
    while left and lists:                               # the fewest lists that hold them all
        root, hid, files = max(lists, key=lambda x: len(x[2] & left))
        if not files & left:
            break
        hists.append([root, hid])
        left -= files
    log("auto lists", Path(mp3).name, f"{len(keep)} of {len(tracks)} tracks heard, lists", hists)
    log("auto lists detail", [(t.get("title", "")[:24], t["_r"]["start"], t["_r"]["end"], t["_r"]["score"]) for t in keep])
    keep = [{k: v for k, v in dict(t, n=i + 1).items() if k not in ("_r", "_key")} for i, t in enumerate(keep)]
    return keep, {"found": len(keep), "of": len(keep), "looked": len(tracks), "auto": True, "dropped": [], "on": time.strftime("%Y-%m-%d %H:%M"), "v": LISTEN_V}, hists


def heard_ends(mp3):
    """A set brought in before 2.36.5 knows when its tracks start, not how long they were heard. Before Shazam is asked,
    they are listened for once more (here on the PC, sticks plugged in), so it is only asked about the rest."""
    done = E.load_json(SETS_IN, {})
    rec = next((r for r in done.values() if r.get("mp3") == str(mp3)), None)
    todo = [t for t in (rec or {}).get("tracks") or [] if t.get("heard_at") is not None and t.get("heard_to") is None]
    if not todo:
        return
    roots = [Path(s["root"]) for s in gear_scan()[0] if not s.get("error")]
    have = [(t, f) for t in todo for f in [next((r / t["path"].lstrip("/\\") for r in roots if t.get("path") and (r / t["path"].lstrip("/\\")).is_file()), None)] if f]
    if not have:
        return
    res = LS.find(mp3, [dict(t, file=str(f)) for t, f in have])
    end = {id(t): r["end"] for (t, _), r in zip(have, res) if r and abs(r["start"] - t["heard_at"]) < 30}
    tracks = [dict(t, heard_to=end.get(id(t), t.get("heard_to"))) for t in rec["tracks"]]
    Path(mp3).with_suffix(".csv").write_text(DV.csv_text(tracks), encoding="utf-8-sig")
    for r in done.values():
        if r.get("mp3") == str(mp3):
            r["tracks"] = tracks
    E.save_json(SETS_IN, done)
    log("heard ends", Path(mp3).name, f"{len(end)} of {len(todo)}")


def _rec_tracks(tracks):
    return [{k2: t.get(k2) for k2 in ("n", "artist", "title", "album", "label", "bpm", "key", "length", "stars", "path", "placed", "heard_at", "heard_to")}
            for t in tracks]


def _relocate(hists, tracks):
    """Stick histories by content, not by drive letter: if a stick now sits on another letter (or the history
    is on a copy of it), the history whose tracks match the set's list best is used."""
    sticks = [x for x in gear_scan()[0] if not x.get("error")]
    want = {E.norm(t.get("title")) for t in tracks if t.get("title")}
    out = []
    for root, hid in hists:
        s0 = next((x for x in sticks if x["root"] == root), None)
        if s0 and int(hid) in s0["db"]["history"]:
            got = {E.norm(t.get("title")) for t in DV.history_tracks(s0, int(hid))}
            if not want or len(got & want) >= 0.5 * min(len(got), len(want)):
                out.append([root, int(hid)])
                continue
        best = (0, None)
        for x in sticks:
            for h in x["db"]["history"]:
                got = {E.norm(t.get("title")) for t in DV.history_tracks(x, h)}
                sc = len(got & want)
                if sc > best[0] and sc >= 0.5 * min(len(got), len(want) or 1):
                    best = (sc, [x["root"], h])
        if best[1] and best[1] not in out:
            out.append(best[1])
    return out


def gear_listen(rec_key):
    """The listening check for a set brought in earlier: its stick list again (sticks plugged in), placed by ear,
    the list next to the MP3 rewritten (old one kept as .csv.old). Returns the result or {"error"}."""
    done = E.load_json(SETS_IN, {})
    rec = done.get(rec_key)
    if not rec or not Path(rec.get("mp3", "")).is_file():
        return {"error": "That set isn't in Track-ID's my sets any more."}
    hs = _relocate(rec.get("hists") or [], rec.get("tracks") or [])
    d = {}
    if hs:
        d.update(root=hs[0][0], hid=hs[0][1])
    if len(hs) > 1:
        d.update(root2=hs[1][0], hid2=hs[1][1])
    tracks, _, err = _pick_tracks(d)
    if err or not tracks:
        return {"error": err or "Its stick history was not found on the plugged-in sticks."}
    mp3 = Path(rec["mp3"])
    keep, summ = listen_check(mp3, tracks)
    if not summ:
        return {"error": "The stick's audio files were not found."}
    csvf = mp3.with_suffix(".csv")
    if csvf.exists():
        b = mp3.with_name(mp3.stem + ".csv.old")
        k = 2
        while b.exists():
            b = mp3.with_name(f"{mp3.stem}.csv.old{k}")
            k += 1
        csvf.rename(b)
    csvf.write_text(DV.csv_text(keep), encoding="utf-8-sig")
    done = E.load_json(SETS_IN, {})
    for k2, v in done.items():
        if v.get("mp3") == rec["mp3"]:
            v.update(tracks=_rec_tracks(keep), listened=summ)
    E.save_json(SETS_IN, done)
    return {"ok": True, "mp3": str(mp3), "tracks": len(keep), "listened": summ}


def _join_takes(parts, dst):
    """Several recordings of one night, end to end, into one lossless file (Wave64: no 4 GB limit)."""
    import av
    total = sum(t.get("secs") or 0 for t in parts) or 1
    done = 0.0
    GEAR.update(step="JOINING", done=0, total=100)
    with DV.open_audio(parts[0]["wav"]) as c0:
        rate = c0.streams.audio[0].rate
    rs = av.AudioResampler(format="flt", layout="stereo", rate=rate)
    with av.open(str(dst), "w", format="w64") as out:
        st = out.add_stream("pcm_f32le", rate=rate)
        st.layout = "stereo"
        for t in parts:
            with DV.open_audio(t["wav"]) as c:
                for fr in c.decode(c.streams.audio[0]):
                    for f in rs.resample(fr):
                        f.pts = None
                        for pk in st.encode(f):
                            out.mux(pk)
                        done += f.samples / rate
                    GEAR["done"] = int(100 * min(1.0, done / total))
        for pk in st.encode(None):
            out.mux(pk)
    return str(dst)


def _b2b_name(name, partner):
    me = (settings().get("dj_name") or "").strip()
    return _winname(name.replace(" - ", f" - {me} b2b {partner} - ".replace("  ", " "), 1))


def gear_bring(d, wait=False):
    """Recording from the card + tracklist from a stick -> Track-ID's IN\\my sets. The card and stick are only read.
    wait=True (GO) runs it right here and returns the result instead of starting a background job."""
    if GEAR["busy"]:
        return {"error": "Already bringing a set in."}
    alltakes = {t["id"]: t for r in gear_scan()[1] for t in r.get("takes", [])}
    take = alltakes.get(d.get("take"))
    if not take:
        return {"error": "That recording is not on a plugged-in card any more."}
    more = [alltakes.get(i) for i in d.get("more") or []]     # one night the H6 split into several recordings
    if None in more:
        return {"error": "A recording of that night is not on a plugged-in card any more."}
    parts = sorted([take] + more, key=lambda t: (t.get("folder", ""), t.get("num", 0)))
    pool, lists = auto_lists() if d.get("auto") else ([], [])
    tracks, hists, err = ([], [], "") if d.get("auto") else _pick_tracks(d)
    if err:
        return {"error": err}
    name = _winname(d.get("name") or gear_name(take, tracks))
    partner = re.sub(r"\s+", " ", str(d.get("b2b") or "")).strip()[:60]
    if d.get("me"):
        st = settings()
        st["dj_name"] = str(d["me"]).strip()[:40]
        E.save_json(DATA / "settings.json", st)
    if partner:     # remember b2b partners for next time (most recent first)
        st = settings()
        st["b2b_partners"] = [partner] + [p for p in st.get("b2b_partners", []) if p.lower() != partner.lower()][:19]
        E.save_json(DATA / "settings.json", st)
    dest = myset_dir()
    if not dest.is_dir():
        return {"error": f"Track-ID's folder was not found: {dest}"}
    olds = [E.load_json(SETS_IN, {}).get(_take_key(t)) for t in parts]
    for old in olds:
        if not (d.get("replace") and old and Path(old.get("mp3", "")).is_file()):
            continue
        # make it again in place of the earlier one; the earlier MP3 and list are kept as .old next to it
        om = Path(old["mp3"])
        for f, ext in ((om, ".mp3.old"), (om.with_suffix(".csv"), ".csv.old")):
            if f.exists():
                b = om.with_name(om.stem + ext)
                k = 2
                while b.exists():
                    b = om.with_name(f"{om.stem}{ext}{k}")
                    k += 1
                f.rename(b)
        log("gear: replacing", om.name)
    mp3 = dest / f"{name}.mp3"
    k = 2
    while mp3.exists() or mp3.with_suffix(".csv").exists():   # never overwrite a set that is already there
        mp3 = dest / f"{name} ({k}).mp3"
        k += 1

    def job():
        nonlocal mp3, tracks, hists
        GEAR.update(busy=True, step="LISTENING", done=0, total=100, name=mp3.stem, error="", result=None)
        try:
            if tracks:
                mp3.with_suffix(".csv").write_text(DV.csv_text(tracks), encoding="utf-8-sig")
            num = lambda v: float(v) if v not in (None, "") else None
            src = take["wav"] if len(parts) == 1 else _join_takes(parts, DATA / "join.tmp.w64")
            how = _master_set(src, mp3, master=d.get("master", True) is not False, trim=d.get("trim", True) is not False,
                              cut_in=num(d.get("cut_in")), cut_out=num(d.get("cut_out")))
            GEAR.update(step="CHECKING", done=95, total=100)
            qc = set_check(src, mp3, how)
            heard = None
            if pool:
                try:
                    tracks, heard, hists = listen_auto(mp3, pool, lists)
                    if tracks:
                        full = _winname(_go_name({"day": d.get("day"), "secs": d.get("secs")}, tracks))
                        if partner:
                            full = _b2b_name(full, partner)
                        new = mp3.with_name(full + ".mp3")
                        if d.get("autoname") and not new.exists() and not new.with_suffix(".csv").exists():
                            mp3 = mp3.rename(new)           # now the tempo and the styles are known
                        mp3.with_suffix(".csv").write_text(DV.csv_text(tracks), encoding="utf-8-sig")
                except Exception:
                    log("auto lists failed", traceback.format_exc())      # Track-ID then finds the tracks with Shazam
            elif tracks:
                try:
                    tracks2, heard = listen_check(mp3, tracks)
                    if heard:
                        tracks[:] = tracks2
                        mp3.with_suffix(".csv").write_text(DV.csv_text(tracks), encoding="utf-8-sig")
                except Exception:
                    log("listening check failed", traceback.format_exc())
            rec = {"name": mp3.stem, "on": time.strftime("%Y-%m-%d %H:%M"), "take": " + ".join(t["name"] for t in parts), "mp3": str(mp3), "check": qc,
                   "sure": bool(tracks) if pool else bool(d.get("sure")), "day": d.get("day", ""), "listened": heard,
                   "history": f"{d.get('root')} {d.get('hname', '')}".strip() if tracks else "", "hists": hists,
                   "b2b": partner, "shazam": bool(d.get("shazam")), "tracks": _rec_tracks(tracks), "mastered": how["master"], "plan": how,
                   "clocks": {_take_key(t): t.get("clock") for t in parts}}
            done = E.load_json(SETS_IN, {})
            for t in parts:
                done[_take_key(t)] = rec
            E.save_json(SETS_IN, done)
            GEAR["result"] = {"name": mp3.stem, "tracks": len(tracks), "plan": how, "check": qc, "listened": heard}
            log("gear: brought in", mp3.name, len(tracks), "tracks")
        except Exception as ex:
            log("gear error", traceback.format_exc())
            GEAR["error"] = str(ex)
            for p in (mp3.with_name(mp3.name + ".part"), mp3.with_suffix(".csv")):
                try:
                    p.unlink()
                except OSError:
                    pass
        finally:
            GEAR["busy"] = False
            GEAR["step"] = ""
            if len(parts) > 1:
                try:
                    (DATA / "join.tmp.w64").unlink()
                except OSError:
                    pass

    if wait:
        job()
        if GEAR["error"]:
            return {"error": GEAR["error"]}
        return dict(GEAR["result"] or {}, ok=True, mp3=str(mp3))
    threading.Thread(target=job, daemon=True).start()
    return {"ok": True, "name": mp3.stem}


# ---------------------------------------------------------------- GO: every new recording in, Track-ID by itself
GO = {"running": False, "items": [], "started": "", "finished": ""}
GO_MIN_SECS = 15 * 60          # shorter recordings are tests or sound checks: GO leaves them out
SO808_URL = "http://127.0.0.1:8808/"


def so808_dir():
    return myset_dir().parent.parent


def _go_name(take, tracks):
    """The set's name, the way FUSE builds it: date - BPM range - style words - length ramp up/wind down."""
    tail = " ".join(x for x in (DV.nice_len(take.get("secs")), DV.arc_word(tracks) if tracks else "") if x)
    style = DV.style_words(tracks) if tracks else ""
    bpm = DV.bpm_range(tracks) if tracks else ""
    return _winname(" - ".join(x for x in (take.get("day") or dt.date.today().strftime("%d.%m.%Y"), bpm,
                                           style or ("" if bpm else "set"), tail) if x))


def _analysed(name):
    o = trackid_out()
    return bool(o) and (o / "my sets" / f"{name}_trackid" / "tracklist.csv").is_file()


def _tid_rows(name):
    o = trackid_out()
    tl = (o / "my sets" / f"{name}_trackid" / "tracklist.csv") if o else None
    if not tl or not tl.is_file():
        return None
    try:
        with open(tl, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    except (OSError, csv.Error):
        return []


def _tid_times_off(rows, listed):
    """Track-ID's starts disagree with the minutes Crate Boy heard (more than 20 s for over 30 % of the tracks)."""
    by = {E.norm(t.get("title")): t["heard_at"] for t in listed if t.get("heard_at") is not None}
    off = [abs(_hms_s(r.get("start")) - by[E.norm(r.get("title"))]) for r in rows or []
           if E.norm(r.get("title")) in by and _hms_s(r.get("start")) is not None]
    return bool(off) and sum(1 for o in off if o > 20) > 0.3 * len(off)


TID_REDONE = DATA / "trackid_redone.json"      # {set name: Track-ID version that ran on it again}


def _go_pending_trackid():
    """Sets Crate Boy brought in that Track-ID has not analysed yet (still in my sets, no tracklist in OUT), plus
    analysed ones whose Track-ID result is older than their list or ignored the heard minutes (made by an older
    Track-ID): those run again (force), once per Track-ID version."""
    out, seen = [], set()
    v, redone = so808_version(), E.load_json(TID_REDONE, {})
    try:
        current = tuple(int(x) for x in v.split(".")[:3]) >= SO808_NEED
    except ValueError:
        current = False
    for rec in E.load_json(SETS_IN, {}).values():
        mp3 = Path(rec.get("mp3", ""))
        if not rec.get("name") or rec["name"] in seen or not mp3.is_file() or mp3.parent != myset_dir():
            continue
        seen.add(rec["name"])
        lst = mp3.with_suffix(".csv")
        if not _analysed(rec["name"]):
            out.append({"name": rec["name"], "mp3": str(mp3), "list": lst.is_file() and not rec.get("shazam")})
            continue
        if not current or redone.get(rec["name"]) == v:
            continue
        tl = trackid_out() / "my sets" / f"{rec['name']}_trackid" / "tracklist.csv"
        try:
            stale = lst.is_file() and lst.stat().st_mtime > tl.stat().st_mtime + 30
        except OSError:
            stale = False
        if stale or _tid_times_off(_tid_rows(rec["name"]), rec.get("tracks") or []):
            out.append({"name": rec["name"], "mp3": str(mp3), "list": lst.is_file() and not rec.get("shazam"), "force": True, "again": True})
    return out


def _sticks_with_lists(g):
    return [x for x in g["sticks"] if not x.get("error") and x.get("histories")]


def _goes_on(a, b):
    """b is the recording a going on: a part of the same folder, or a full file (the H6 cuts at 2 GB) with b right after it."""
    if a.get("folder") != b.get("folder"):
        return False
    if a.get("num") == b.get("num"):
        return True
    if not a.get("clock") or not b.get("clock") or (a.get("bytes") or 0) < 1.9e9:
        return False
    return abs(b["clock"] - a["clock"] - (a.get("secs") or 0)) < 120


def go_plan(g=None):
    """What GO would do right now: the new recordings on the card (a night the H6 split into several recordings
    comes in as one set), sets whose list or date you pinned differently from how they came in (FIX), and the
    brought-in sets still waiting for Track-ID. Nothing is changed by asking."""
    g = g or gear_state()
    st = settings()
    skip = set(st.get("go_skip", []))
    me = (st.get("dj_name") or "").strip()
    takes = [dict(t, root=r["root"]) for r in g["recorders"] for t in r["takes"]]
    prev = prev_k = None
    hk = lambda t: (t.get("day", ""), tuple((x["root"], int(x["id"])) for x in (t.get("suggest") or [])))
    groups = collections.OrderedDict()
    for t in sorted(takes, key=lambda t: (t.get("folder", ""), t.get("num", 0))):
        k = hk(t)
        k = k if k[1] else ("one", t["id"])
        if prev and prev["root"] == t["root"] and _goes_on(prev, t):
            k = prev_k                                  # the next part of the same night, whatever list fits it
        prev, prev_k = t, k
        groups.setdefault(k, []).append(t)
    items, left = [], []
    for k, ts in groups.items():
        fresh = [t for t in ts if not t.get("brought")]
        pinned = all(t.get("pin") is not None for t in ts)
        redo, was = False, []
        if pinned:
            want_h = sorted([r, int(h)] for r, h in ts[0]["pin"].get("hists", []))
            for t in ts:
                b = t.get("brought")
                if b:
                    was.append(b.get("name", ""))
                    if sorted([r, int(h)] for r, h in b.get("hists", [])) != want_h or not str(b.get("name", "")).startswith(t.get("day", "")):
                        redo = True
            if len({(t.get("brought") or {}).get("mp3") for t in ts}) > 1:
                redo = True                       # one night that came in as separate sets
        if not fresh and not redo:
            continue
        ts = ts if redo else fresh
        secs = sum(t.get("secs") or 0 for t in ts)
        if secs < GO_MIN_SECS:
            left.append({"rec": " + ".join(t["name"] for t in ts), "length": DV.nice_len(secs), "gb": round(sum(t.get("bytes") or 0 for t in ts) / 1e9, 1)})
            continue
        t0 = ts[0]
        sg = t0.get("suggest") or []
        d = {}
        if sg:
            d.update(root=sg[0]["root"], hid=sg[0]["id"])
        if len(sg) > 1:
            d.update(root2=sg[1]["root"], hid2=sg[1]["id"])
        tracks, _, err = _pick_tracks(d) if sg else ([], [], "")
        auto = not redo and not pinned and bool(_sticks_with_lists(g))
        name = _go_name(dict(t0, secs=secs), [] if auto else tracks)
        b2b = ((t0.get("pin") or {}).get("b2b") or "").strip()
        if b2b:
            name = name.replace(" - ", f" - {me} b2b {b2b} - ".replace("  ", " "), 1)
        sure = bool(sg) and all(x.get("sure") for x in sg)
        items.append({"take": t0["id"], "more": [t["id"] for t in ts[1:]], "key": _take_key(t0), "rec": " + ".join(t["name"] for t in ts),
                      "length": DV.nice_len(secs), "secs": secs, "day_guess": bool(t0.get("day_guess")), "when": t0.get("when", ""), "day": t0.get("day", ""), "lists": sg, "sure": sure,
                      "tracks": len(tracks), "to_rate": sum(1 for x in tracks if not x.get("stars")), "name": name, "b2b": b2b,
                      "kind": "fix" if redo else "new", "was": sorted({w for w in was if w}), "pinned": pinned,
                      "auto": auto, "on": _take_key(t0) not in skip and t0["id"] not in skip and (auto or (bool(sg) and (pinned or sure)) or (redo and pinned and not sg)),
                      "note": err or ("" if sg else ("your pin says this night has no stick list: the wrong list goes (kept as .csv.old), Track-ID finds the tracks with Shazam"
                                                     if redo and pinned else "no stick list" + ("" if pinned else " fits") + ": Track-ID would have to use Shazam"))})
    items.sort(key=lambda x: x["rec"])
    # sets brought in before the listening check: place their tracks by ear now (sticks must be plugged in)
    roots = {x["root"] for x in g["sticks"] if not x.get("error")}
    busy_keys = {_take_key(t) for x in items for t in takes if t["id"] in [x["take"]] + x["more"]}
    seen_mp3 = set()
    pins = gear_pins()
    for k, rec in E.load_json(SETS_IN, {}).items():
        mp3 = rec.get("mp3", "")
        pin = pins.get(k)
        if pin is not None and sorted([r, int(h)] for r, h in pin.get("hists", [])) != sorted([r, int(h)] for r, h in rec.get("hists", [])):
            continue                     # came in with a list you pinned differently: FIX remakes it, no point listening to the wrong one
        L = rec.get("listened") or {}
        # checked by 2.25/2.26.0 but almost nothing heard: that check emptied the list, so it is offered again to bring it back
        emptied = bool(L) and not L.get("unsure") and L.get("found", 0) < max(1, 0.4 * L.get("of", 0))
        if k in busy_keys or mp3 in seen_mp3 or (L.get("v", 1) >= LISTEN_V and not emptied) or not rec.get("hists") or not Path(mp3).is_file():
            continue
        seen_mp3.add(mp3)
        if not roots:
            continue
        items.append({"take": "listen:" + k, "more": [], "key": k, "rec": rec.get("take", ""), "length": "", "when": "", "day": "",
                      "lists": [], "sure": True, "tracks": len(rec.get("tracks", [])), "to_rate": 0, "name": rec["name"],
                      "b2b": "", "kind": "listen", "was": [], "pinned": False, "on": k not in skip, "note": ""})
    redone = {w for x in items if x["kind"] == "fix" for w in x["was"]}
    return {"new": items, "trackid": [x for x in _go_pending_trackid() if x["name"] not in redone], "dest_ok": g["dest_ok"], "dest": g["dest"],
            "cards": len(g["recorders"]), "sticks": len(g["sticks"]), "busy": GEAR["busy"],
            "so808": (so808_dir() / "app" / "trackid.py").is_file(), "go": go_state(),
            "left": left, "other": [x for r in g["recorders"] for x in r.get("other", [])], "have": [{"take": t["id"], "rec": t["name"], "length": t.get("length", ""), "set": t["brought"].get("name", "")} for t in takes if t.get("brought")],
            "me": me, "partners": st.get("b2b_partners", []),
            "hist": [{"root": x["root"], "label": x.get("label", ""), "lists": [{"id": h["id"], "name": h["name"], "n": h["n"], "first": h.get("first", "")} for h in reversed(x["histories"])][:12]}
                     for x in g["sticks"] if not x.get("error")],
            "chips": {"cards": [{"root": r["root"], "n": len(r["takes"])} for r in g["recorders"]],
                      "sticks": [{"root": x["root"], "label": x.get("label", ""), "n": len(x["histories"]), "error": x.get("error", "")}
                                 for x in g["sticks"]]}}


def go_state():
    return {k: GO[k] for k in ("running", "items", "started", "finished")}


def _go_item(**kw):
    it = dict(state="waiting", msg="", **kw)
    GO["items"].append(it)
    return it


def _so808_call(path, body=None, timeout=3):
    import urllib.request
    req = urllib.request.Request(SO808_URL + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="GET" if body is None else "POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8") or "{}")


def _so808_python():
    """The Python Track-ID itself runs on (SO808.bat uses the py launcher)."""
    if sys.platform == "win32" and shutil.which("py"):
        return ["py", "-3"]
    return [shutil.which("python3") or shutil.which("python") or sys.executable]


def run_trackid(mp3, it, no_shazam, force=False):
    """Track-ID on one set in my sets. If Pocket Track-ID is open, it runs there (its window shows it);
    otherwise Crate Boy starts Track-ID's engine itself, hidden. Returns "" when done, else what went wrong."""
    mp3 = Path(mp3)
    if not no_shazam:                              # only ask Shazam about what was not heard already
        rec = next((r for r in E.load_json(SETS_IN, {}).values() if r.get("mp3") == str(mp3)), {})
        if any(t.get("heard_at") is not None for t in rec.get("tracks") or []):
            if _ver(so808_version()) < SO808_SKIPS:
                return "Pocket Track-ID is not up to date, it would ask Shazam about every track. Open it once (it updates itself), close it, and press GO again"
            try:
                heard_ends(mp3)
            except Exception:
                log("heard ends failed", traceback.format_exc())
    rel = f"my sets/{mp3.name}"
    for _ in range(240):                           # Track-ID busy with another batch: wait up to ~2 h for it
        try:
            r = _so808_call("api/start", {"files": [rel], "no_shazam": no_shazam, "force": force})
        except Exception as ex:
            code = getattr(ex, "code", None)
            if code == 409:
                it.update(msg="waiting for Pocket Track-ID to finish what it is doing")
                time.sleep(30)
                continue
            if code:
                try:
                    return "Pocket Track-ID said: " + json.loads(ex.read().decode()).get("error", str(ex))
                except Exception:
                    return f"Pocket Track-ID said: {ex}"
            r = None                                  # not running: start the engine ourselves
        if r and r.get("ok"):
            it.update(msg="running in Pocket Track-ID")
            t0 = time.time()
            while time.time() - t0 < 6 * 3600:
                time.sleep(5)
                try:
                    st = _so808_call("api/state")
                except Exception:
                    break                             # window closed mid-way: fall back to checking the files
                f = next((x for x in st.get("files", []) if x.get("name") == rel), None)
                busy = st.get("running") or (st.get("side") or {}).get("running")
                if f and f.get("done") and not (busy and st.get("current") == mp3.name):
                    return ""
                if not busy and time.time() - t0 > 20:
                    return "" if (f and f.get("done")) else "Track-ID stopped before it finished"
            return "" if _analysed(mp3.stem) else "Track-ID did not finish"
        break
    eng = so808_dir() / "app" / "trackid.py"
    if not eng.is_file():
        return f"Track-ID was not found ({eng})"
    cmd = _so808_python() + ["-u", str(eng), str(mp3), "--out", str(so808_dir() / "OUT")] + (["--no-shazam"] if no_shazam else []) + (["--force"] if force else [])
    env = {**os.environ, "SO808_EVENTS": "1", "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
    kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    log("go: track-id", " ".join(cmd))
    p = subprocess.Popen(cmd, cwd=str(eng.parent), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, **kw)
    last, err = "", ""
    for raw in p.stdout:
        line = raw.decode("utf-8", "replace").strip()
        if line.startswith("@@"):
            try:
                ev = json.loads(line[2:])
            except ValueError:
                continue
            if ev.get("ev") == "phase":
                it.update(msg=ev.get("text", "").capitalize())
            elif ev.get("ev") == "window" and ev.get("total"):
                it.update(msg=f"Shazam {ev.get('done', 0)}/{ev['total']}")
            elif ev.get("ev") in ("error", "fatal"):
                err = ev.get("text", "")
        elif line:
            last = line
    code = p.wait()
    if code == 0 and not err and _analysed(mp3.stem):
        return ""
    log("go: track-id failed", code, err or last)
    return err or last or f"Track-ID stopped (code {code})"


def go_start(d):
    """GO: bring in the picked recordings one after another (stick list, name, master, tidy, check), and
    start Track-ID on each as soon as it is in, plus on brought-in sets still waiting for it."""
    if GO["running"]:
        return {"error": "GO is already running."}
    if GEAR["busy"]:
        return {"error": "A set is being brought in by hand right now. Try again when it is done."}
    plan = go_plan()
    pick = set(d.get("takes") or [])
    st = settings()
    skip = set(st.get("go_skip", []))
    for n in plan["new"]:                         # remember what you leave out, so it stays out next time
        (skip.discard if n["take"] in pick else skip.add)(n["key"])
        skip.discard(n["take"])
    st["go_skip"] = sorted(skip)
    E.save_json(DATA / "settings.json", st)
    todo = [n for n in plan["new"] if n["take"] in pick]
    names = d.get("names") or {}
    for n in todo:                                # a b2b: only your own stick, the other one's tracks stay out or are found with Shazam
        o = (d.get("opts") or {}).get(n["take"]) or {}
        if n["kind"] == "listen":
            continue
        n["auto"] = n.get("auto") and o.get("list", "auto") == "auto" and "list2" not in o
        if n["auto"]:
            n.update(lists=[], tracks=0, to_rate=0, autoname=not str(names.get(n["take"]) or "").strip())
        elif "list" in o or "list2" in o:
            now = [f"{x['root']}|{x['id']}" for x in n["lists"]] + ["", ""]
            both = [str(o.get("list", now[0]) or ""), str(o.get("list2", now[1]) or "")]
            n["lists"] = [{"root": r, "id": int(h)} for r, _, h in (x.partition("|") for x in both) if h]
            hid = bool(n["lists"])
            trs, _, err = _pick_tracks({k + s: x[v] for x, s in zip(n["lists"], ("", "2")) for k, v in (("root", "root"), ("hid", "id"))}) if hid else ([], [], "")
            if err:
                return {"error": err}
            n.update(tracks=len(trs), to_rate=sum(1 for x in trs if not x.get("stars")), sure=bool(hid))
            n["name"] = _go_name({"day": n["day"], "secs": n["secs"]}, trs)
        if o.get("b2b"):
            n["b2b"] = re.sub(r"\s+", " ", str(o.get("with") or "")).strip()[:60] or "a friend"
            n["shazam"] = bool(o.get("shazam"))
            n["name"] = _b2b_name(n["name"], n["b2b"])
    for n in todo:                                # a name you changed on the GO list wins
        if str(names.get(n["take"]) or "").strip():
            n["name"] = _winname(str(names[n["take"]]))
    if not todo and not plan["trackid"]:
        return {"error": "Nothing new to bring in."}
    if todo and not plan["dest_ok"]:
        return {"error": f"Track-ID's folder was not found: {plan['dest']}"}
    GO.update(running=True, items=[], started=time.strftime("%H:%M"), finished="")
    items = [(_go_item(kind="set", fix=n["kind"] == "fix", listen=n["kind"] == "listen", was=n["was"], name=n["name"], rec=n["rec"], tracks=n["tracks"], to_rate=n["to_rate"]), n) for n in todo]
    gone = {w for n in todo for w in n["was"]}       # sets a FIX replaces get Track-ID as the new set
    tid_items = [_go_item(kind="trackid", name=p["name"], list=p["list"], mp3=p["mp3"], force=p.get("force", False))
                 for p in plan["trackid"] if p["name"] not in gone]      # list: no Shazam needed
    q = __import__("queue").Queue()
    for it in tid_items:
        q.put((it, it["mp3"], it["list"], it["force"]))

    def tid_worker():
        while True:
            job = q.get()
            if job is None:
                return
            it, mp3, has_list, force = job
            it.update(state="trackid", msg="starting Track-ID" + ("" if has_list else " (with Shazam)"))
            try:
                err = run_trackid(mp3, it, no_shazam=has_list, force=force and _analysed(Path(mp3).stem))
                if not err and it.get("force"):      # once per Track-ID version, so a set that still differs is not redone forever
                    E.save_json(TID_REDONE, {**E.load_json(TID_REDONE, {}), it["name"]: so808_version()})
            except Exception as ex:
                log("go: track-id error", traceback.format_exc())
                err = str(ex)
            it.update(state="error" if err else "ready", msg=err or "ready to play")

    def bring_all():
        tw = threading.Thread(target=tid_worker, daemon=True)
        tw.start()
        try:
            for it, n in items:
                if n["kind"] == "listen":
                    it.update(state="bringing", msg="listening check")
                    GEAR.update(busy=True, name=n["name"])
                    try:
                        r = gear_listen(n["key"])
                    except Exception as ex:
                        log("go: listen error", traceback.format_exc())
                        r = {"error": str(ex)}
                    finally:
                        GEAR.update(busy=False, step="")
                    if r.get("error"):
                        it.update(state="error", msg=r["error"])
                        continue
                    L = r["listened"]
                    it.update(state="trackid", listened=L, msg=f"heard {L['found']} of {L['of']} tracks, Track-ID is next")
                    q.put((it, r["mp3"], True, True))
                    continue
                it.update(state="bringing", msg="bringing in")
                sg = n["lists"]
                req = {"take": n["take"], "more": n["more"], "name": n["name"], "master": True, "trim": True,
                       "sure": n["sure"] or n["pinned"], "day": n["day"], "replace": n["kind"] == "fix", "b2b": n.get("b2b", ""), "shazam": n.get("shazam", False),
                       "auto": n.get("auto", False), "autoname": n.get("autoname", False), "secs": n.get("secs"),
                       "root": sg[0]["root"] if sg else "", "hid": sg[0]["id"] if sg else "",
                       "root2": sg[1]["root"] if len(sg) > 1 else "", "hid2": sg[1]["id"] if len(sg) > 1 else ""}
                try:
                    r = gear_bring(req, wait=True)
                except Exception as ex:
                    log("go: bring error", traceback.format_exc())
                    r = {"error": str(ex)}
                if r.get("error"):
                    it.update(state="error", msg=r["error"])
                    continue
                qc = r.get("check") or {}
                it.update(name=r.get("name", it["name"]), check=qc, state="trackid", listened=r.get("listened"), msg="in my sets, Track-ID is next")
                q.put((it, r["mp3"], bool(r.get("tracks")) and not n.get("shazam"), True))
        finally:
            q.put(None)
            tw.join()
            GO.update(running=False, finished=time.strftime("%H:%M"))
            log("go: done", [(i["name"], i["state"]) for i in GO["items"]])
            try:
                h = set_health()
                log("check-up", f"{h['ok']} ok, {h['warn']} to look at, {h['bad']} wrong",
                    [(x["name"], x["bad"] + x["warn"]) for x in h["sets"] if not x["ok"]])
            except Exception:
                log("check-up failed", traceback.format_exc())

    threading.Thread(target=bring_all, daemon=True).start()
    return go_state()


# ---------------------------------------------------------------- CHECK-UP: is every set really right?
SO808_SKIPS = (2, 3, 5)        # Track-ID that leaves out what Crate Boy heard
SO808_NEED = (2, 3, 4)          # Track-ID that takes Crate Boy's heard minutes
HEALTH = DATA / "health.json"


def _hms_s(x):
    try:
        p = [int(v) for v in str(x).split(":")]
        return p[0] * 3600 + p[1] * 60 + p[2] if len(p) == 3 else p[0] * 60 + p[1]
    except (ValueError, IndexError):
        return None


def _ver(v):
    try:
        return tuple(int(x) for x in v.split(".")[:3])
    except ValueError:
        return ()


def so808_version():
    try:
        return (so808_dir() / "app" / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def set_health():
    """Plain checks on every set brought in, so mistakes show up without listening through them:
    list emptied, Track-ID found nothing, listening check heard too little, Track-ID not using the heard
    minutes, date not matching your pin, starts out of order, a track count that can't be right for the length.
    Writes health.json. Nothing is changed."""
    pins = gear_pins()
    out_dir = trackid_out()
    v = so808_version()
    try:
        old_tid = tuple(int(x) for x in v.split(".")[:3]) < SO808_NEED
    except ValueError:
        old_tid = False
    waiting = {x["name"] for x in _go_pending_trackid()}
    sets, seen = [], set()
    for k, rec in E.load_json(SETS_IN, {}).items():
        mp3 = Path(rec.get("mp3", ""))
        if str(mp3) in seen or not mp3.is_file():
            continue
        seen.add(str(mp3))
        name, bad, warn = rec.get("name") or mp3.stem, [], []
        keys = [kk for kk, r in E.load_json(SETS_IN, {}).items() if r.get("mp3") == str(mp3)]
        pin = next((pins[kk] for kk in keys if kk in pins), None)
        hours = max(0.1, (mp3.stat().st_size * 8 / 320000) / 3600)        # MP3 320: length from size
        listed = rec.get("tracks") or []
        if rec.get("hists") and not listed:
            bad.append("the stick list is empty")
        if pin is not None:
            if pin.get("day") and not name.startswith(pin["day"]):
                bad.append(f"date should be {pin['day']} (your pin)")
            want = sorted([r, int(h)] for r, h in pin.get("hists", []))
            if want != sorted([r, int(h)] for r, h in rec.get("hists", [])):
                bad.append("came in with a different stick list than your pin (GO offers FIX)")
        L = rec.get("listened") or {}
        if L.get("unsure"):
            warn.append(f"listening check heard only {L.get('found')} of {L.get('of')}: is the stick list right?")
        elif L and L.get("of") and L.get("found", 0) < 0.6 * L["of"]:
            warn.append(f"listening check heard {L.get('found')} of {L.get('of')} only")
        if listed and not L and rec.get("hists"):
            warn.append("no listening check yet (times are spread evenly)")
        if listed and not ((0.2 if rec.get("b2b") else 0.5) * hours * 6 <= len(listed) <= hours * 45):
            warn.append(f"{len(listed)} tracks for {hours:.1f} h looks odd")
        heard = [t.get("heard_at") for t in listed if t.get("heard_at") is not None]
        if any(b < a - 1 for a, b in zip(heard, heard[1:])):
            bad.append("heard minutes are out of order")
        rows = _tid_rows(name)
        ids = None
        if rows is not None:
            ids = sum(1 for r in rows if (r.get("artist") or "").strip() not in ("", "ID"))
            if rows and not ids:
                bad.append("Track-ID named no track at all (all ID - ID)")
            elif listed and ids < 0.5 * len(listed):
                warn.append(f"Track-ID named only {ids} of {len(listed)} listed tracks")
            if heard and _tid_times_off(rows, listed):
                warn.append("Track-ID's times differ from the heard minutes" +
                            (f" (Pocket Track-ID is {v}: restart it to update)" if old_tid else " (GO runs Track-ID on it again)" if name in waiting else ""))
        elif name in waiting:
            warn.append("Track-ID has not run yet")
        sets.append({"name": name, "ok": not bad and not warn, "bad": bad, "warn": warn, "tracks": len(listed),
                     "heard": len(heard), "named": ids})
    sets.sort(key=lambda x: (x["ok"], not x["bad"], x["name"]))
    res = {"on": time.strftime("%Y-%m-%d %H:%M"), "so808": v, "so808_old": old_tid, "sets": sets,
           "ok": sum(1 for x in sets if x["ok"]), "bad": sum(1 for x in sets if x["bad"]), "warn": sum(1 for x in sets if x["warn"] and not x["bad"])}
    E.save_json(HEALTH, res)
    return res


# ---------------------------------------------------------------- CARD: clear the H6 card after GO
CARD = {"busy": False, "step": "", "done": 0, "total": 0, "result": None, "error": ""}
CARD_LOG = DATA / "card_cleared.json"


def raw_dir():
    return Path(settings().get("raw_dir") or (OUT / "raw sets"))


def _take_files(t):
    """What clearing one recording deletes: its whole ZOOMnnnn folder (MULTI: stereo mix, inputs, project file),
    or the single WAV (STEREO mode). None if the path does not look like an H6 recording."""
    w = Path(t["wav"])
    if t.get("mode") == "multi":
        d = w.parent
        if re.fullmatch(r"ZOOM\d+", d.name, re.I) and d.parent.name.upper().startswith("FOLDER") and d.parent.parent.name.upper() == "MULTI":
            return w if sum(x.suffix.lower() == ".wav" and not re.search(r"_Tr\d", x.name, re.I) for x in d.iterdir()) > 1 and w.is_file() else d      # a part never takes the others along
        return None
    if re.match(r"ZOOM\d+", w.name, re.I) and w.suffix.lower() == ".wav" and w.parent.name.upper().startswith("FOLDER"):
        return w
    return None


def _set_safe(rec):
    """A brought-in set is safe once its MP3 is in my sets and long enough to be the whole set."""
    try:
        mp3 = Path((rec or {}).get("mp3", ""))
        return mp3.is_file() and mp3.stat().st_size > 1_000_000
    except OSError:
        return False


def _check_bad(rec):
    """Why the finished MP3 may not replace the recording, "" if it may. A hole that is in the recording too is no reason."""
    qc = rec.get("check") or {}
    if qc.get("ok"):
        return ""
    if qc.get("ok") is None:
        return "the MP3 was never checked"
    if qc.get("made_here") == 0 and len(qc.get("holes", [])) < 10 and all(p.startswith("hole of") for p in qc["problems"]):
        return ""
    return "the MP3 did not pass its check: " + "; ".join(qc["problems"][:2])


def card_plan(g=None):
    """Recordings on the H6 card that can go: brought in by GO (their MP3 is safe in my sets, unticked if it did not pass its check) and not waiting for a
    FIX, plus short bits and recordings you never brought in (offered unticked, nothing of them exists elsewhere).
    Nothing is changed by asking."""
    g = g or gear_state()
    plan = go_plan(g)
    waiting = set()
    for x in plan["new"]:
        if x["kind"] != "listen" and x["on"]:
            waiting.update([x["take"]] + x["more"])
    keep_def = bool(settings().get("card_keep_raw", False))
    rows = []
    for r in g["recorders"]:
        for t in r["takes"]:
            if t["id"] in waiting or _take_files(t) is None:
                continue
            rec = t.get("brought")
            gb = round((t.get("bytes") or 0) / 1e9, 2)
            row = {"take": t["id"], "key": _take_key(t), "rec": t["name"], "root": r["root"], "length": t.get("length", ""),
                   "gb": gb, "day": t.get("day", ""), "set": "", "brought": False}
            if rec:
                if not _set_safe(rec):
                    continue                 # brought in but the MP3 is gone: keep the recording
                bad = _check_bad(rec)
                if not bad and not rec.get("clocks") and (t.get("bytes") or 0) >= 1.9e9:
                    bad = "only name and size match, and long nights are cut into parts of the same size: make sure it is really in"
                row.update(set=rec.get("name", ""), brought=True, on=not bad, keep=keep_def or bool(bad),
                           note="⚠ " + bad if bad else "in my sets as MP3")
            else:
                short = (t.get("secs") or 0) < GO_MIN_SECS
                row.update(on=False, keep=not short,
                           note="short bit, never brought in" if short else "never brought in: only on this card")
            rows.append(row)
    rows.sort(key=lambda x: (not x["brought"], x["rec"]))
    free = None
    try:
        rd = raw_dir()
        probe = rd if rd.is_dir() else rd.parent
        free = round(shutil.disk_usage(probe).free / 1e9, 1)
    except OSError:
        pass
    return {"rows": rows, "raw_dir": str(raw_dir()), "free_gb": free, "job": dict(CARD),
            "go_busy": GO["running"] or GEAR["busy"], "waiting": len(waiting)}


def _copy_verified(src, dst, step):
    """Copy src to dst (via .part), size checked. Returns dst."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_name(dst.name + ".part")
    size = src.stat().st_size
    with open(src, "rb") as fi, open(part, "wb") as fo:
        got = 0
        while True:
            b = fi.read(8 << 20)
            if not b:
                break
            fo.write(b)
            got += len(b)
            step(got, size)
        fo.flush()
        os.fsync(fo.fileno())
    if part.stat().st_size != size:
        part.unlink()
        raise OSError(f"copy of {src.name} came out the wrong size")
    part.replace(dst)
    return dst


def card_clear(d):
    """Clear the ticked recordings from the H6 card. For each: check again that it is the same recording and (if
    brought in) that its MP3 is safe; copy the untouched WAV to raw sets first when KEEP RAW is ticked (size
    checked); only then delete it from the card. Every deletion is written to card_cleared.json and the log."""
    if CARD["busy"]:
        return {"error": "The card is being cleared already."}
    if GO["running"] or GEAR["busy"]:
        return {"error": "GO is still bringing sets in. Clear the card when it is done."}
    want = list(dict.fromkeys(d.get("clear") or []))
    keep = set(d.get("keep") or [])
    if not want:
        return {"error": "Nothing ticked."}
    plan = card_plan()
    rows = {r["take"]: r for r in plan["rows"]}
    bad = [x for x in want if x not in rows]
    if bad:
        return {"error": "The card changed since you looked. Have a look again."}
    need = sum(rows[x]["gb"] for x in want if x in keep)
    if need and plan["free_gb"] is not None and plan["free_gb"] < need + 2:
        return {"error": f"Not enough space on this PC for the raw WAVs ({need:.1f} GB needed, {plan['free_gb']} GB free)."}
    st = settings()
    if any(rows[x]["on"] for x in want):
        st["card_keep_raw"] = any(rows[x]["on"] and x in keep for x in want)
        E.save_json(DATA / "settings.json", st)
    takes = {t["id"]: t for r in gear_scan()[1] for t in r.get("takes", [])}
    CARD.update(busy=True, step="CLEARING CARD", done=0, total=len(want), result=None, error="")

    def work():
        cleared, kept, problems = [], [], []
        hist = E.load_json(CARD_LOG, [])
        try:
            for i, tid in enumerate(want):
                row, t = rows[tid], takes.get(tid)
                CARD.update(done=i, step=f"CLEARING {row['rec']}")
                try:
                    if not t or _take_key(t) != row["key"]:
                        raise OSError("not on the card any more, or changed")
                    if row["brought"] and not _set_safe(E.load_json(SETS_IN, {}).get(row["key"])):
                        raise OSError("its MP3 is not in my sets any more, so it stays on the card")
                    target = _take_files(t)
                    if target is None:
                        raise OSError("does not look like an H6 recording, left alone")
                    copy = ""
                    if tid in keep:
                        base = re.sub(r'[<>:"/\\|?*]', "-", row["set"] or f"{row['day']} - {row['rec']}").strip()
                        parts = [x for x in want if x in keep and rows[x]["set"] and rows[x]["set"] == row["set"]]
                        if len(parts) > 1:
                            base += f" ({parts.index(tid) + 1} of {len(parts)})"
                        dst = raw_dir() / f"{base}.wav"
                        if dst.exists() and dst.stat().st_size != Path(t["wav"]).stat().st_size:
                            dst = dst.with_name(f"{base} - {row['rec']}.wav")
                        CARD.update(step=f"KEEPING RAW {row['rec']}")
                        if not (dst.exists() and dst.stat().st_size == Path(t["wav"]).stat().st_size):
                            _copy_verified(Path(t["wav"]), dst, lambda got, size: CARD.update(done=i + got / max(1, size) * 0.9))
                        copy = str(dst)
                        kept.append(copy)
                    if target.is_dir():
                        shutil.rmtree(target)
                    else:
                        target.unlink()
                    cleared.append(row["rec"])
                    hist.append({"on": time.strftime("%Y-%m-%d %H:%M"), "take": row["key"], "path": str(target), "set": row["set"],
                                 "raw": copy, "brought": row["brought"]})
                    E.save_json(CARD_LOG, hist)
                    log("card: cleared", str(target), "raw kept as " + copy if copy else "")
                except Exception as ex:
                    problems.append(f"{row['rec']}: {ex}")
                    log("card: kept", row["rec"], str(ex))
        finally:
            CARD.update(busy=False, step="", done=len(want),
                        result={"cleared": cleared, "kept": kept, "problems": problems, "at": time.strftime("%H:%M")})

    threading.Thread(target=work, daemon=True).start()
    return {"ok": True, "job": dict(CARD)}


# ---------------------------------------------------------------- BACK: ratings into Rekordbox, sticks refreshed
RB_FLOW = DATA / "rb_flow.json"
RB_FIXED = OUT / "crateboy_import.xml"     # one fixed name: Rekordbox's "Imported Library" is set to it once
RB_FRESH_H = 12                            # a collection export this recent counts as fresh


def unburned_count(lib):
    """Kept cards with a track match that are not in an import file yet (what the next BURN would carry)."""
    return sum(1 for cards in [s["cards"] for s in all_sessions()] + [E.load_json(DATA / "pending.json", [])] for c in cards
               if not c.get("exported") and c.get("status") == "keep" and c.get("match")
               and (lib is None or c["match"]["trackid"] in lib.by_id))


def rb_master_db():
    if os.environ.get("CRATEBOY_RB_DB"):
        p = Path(os.environ["CRATEBOY_RB_DB"])
        return p if p.is_file() else None
    if sys.platform != "win32":
        return None
    home = Path(os.environ.get("APPDATA", "")) / "Pioneer"
    try:                                                # where Rekordbox itself says its database is (it can be moved)
        opts = json.loads((home / "rekordboxAgent" / "storage" / "options.json").read_text(encoding="utf-8"))["options"]
        p = Path(dict(o[:2] for o in opts)["db-path"])
        if p.is_file():
            return p
    except (OSError, ValueError, KeyError, TypeError):
        pass
    p = home / "rekordbox" / "master.db"
    return p if p.is_file() else None


FIXES = DATA / "fixes.json"                 # tidied comments, waiting for the next import file


def rb_waiting(f):
    """The import file was made here but not brought into Rekordbox yet: it can still be changed."""
    return bool(f.get("burned_at")) and f.get("imported_at", 0) < f["burned_at"] and "cards" in f


def rb_unburn():
    """Take everything back out of an import file that was not imported yet, so it can be made again."""
    with SESS_LOCK:
        f = E.load_json(RB_FLOW, {})
        if not rb_waiting(f):
            return
        ids = set(f["cards"])
        for s in list(all_sessions(strict=True)):
            hit = [c for c in s["cards"] if c["id"] in ids and c.get("exported")]
            for c in hit:
                c["exported"] = False
            if hit:
                save_session(s)
        pile = E.load_json(DATA / "pending.json", [])
        have = {c["id"] for c in pile}
        E.save_json(DATA / "pending.json", pile + [dict(c, exported=False) for c in f["pile"] if c["id"] not in have])
        fixes = E.load_json(FIXES, [])
        have = {x["trackid"] for x in fixes}
        E.save_json(FIXES, fixes + [x for x in f["fixes"] if x["trackid"] not in have])
        E.save_json(RB_FLOW, {"set_up": f.get("set_up", False)})
        RB_FIXED.unlink(missing_ok=True)


def rb_ready():
    """Every rating on its way to Rekordbox, newest first, for the list on HOME."""
    f = E.load_json(RB_FLOW, {})
    infile = set(f["cards"]) if rb_waiting(f) else set()
    pile = E.load_json(DATA / "pending.json", [])
    rows = []
    for s in list(all_sessions()) + [{"id": "pending", "cards": pile + (f["pile"] if rb_waiting(f) else [])}]:
        for c in s["cards"]:
            if c.get("status") == "keep" and c.get("match") and (not c.get("exported") or c["id"] in infile or s["id"] == "pending"):
                rows.append({"id": c["id"], "sid": s["id"], "title": c["match"].get("name") or c.get("title"), "artist": c["match"].get("artist") or c.get("artist"),
                             "rating": c.get("rating"), "tags": E.format_tags(c["tags"]), "genre": c.get("genre_spec") or "", "auto": bool(c.get("auto")),
                             "at": card_when(c, s)})
    rows.sort(key=lambda x: x["at"], reverse=True)
    return {"ready": rows[:300], "ready_n": len(rows), "pending": sum(1 for c in pile if c["status"] != "skip" and not c.get("match")),
            "fixes": len(E.load_json(FIXES, [])) + (len(f["fixes"]) if rb_waiting(f) else 0)}


def rb_take_back(cid):
    """CHANGE on HOME: the card goes back to CARDS and stays there until you decide."""
    rb_unburn()
    with SESS_LOCK:
        for s in list(all_sessions(strict=True)) + [{"id": "pending", "cards": E.load_json(DATA / "pending.json", [])}]:
            c = next((c for c in s["cards"] if c["id"] == cid and not c.get("exported")), None)
            if c:
                c.update(status="new", held=True, auto=False)
                save_session(s)
                return {"ok": True, "sid": s["id"]}
    return {"error": "That one is in Rekordbox already. Rate the track again to change it."}


def rb_landed(f):
    """Is everything from the import file in the newest collection export?"""
    lib = library()
    same = lambda t, u: t is not None and all(have == u[k] for k, have in (
        ("rating", E.xml_to_stars(t.get("Rating"))), ("comment", (t.get("Comments") or "").strip()), ("genre", t.get("Genre") or "")) if u[k] is not None)
    return bool(lib and f.get("updates")) and all(same(lib.by_id.get(u["trackid"]), u) for u in f["updates"])


def rb_state():
    """Where the way back stands: fresh export -> import file -> Rekordbox import -> sticks synced -> new export."""
    f = E.load_json(RB_FLOW, {})
    lib_p = E.find_library(IN)
    now = time.time()
    xm = lib_p.stat().st_mtime if lib_p else 0
    live = STATE["live"]
    if rb_waiting(f) and (live or xm > f["burned_at"]) and rb_landed(f):      # it is in Rekordbox: no need to say so
        f.update(imported_at=f["burned_at"], set_up=True)
        E.save_json(RB_FLOW, f)
        RB["now"] = True
    burned, imported = f.get("burned_at", 0), f.get("imported_at", 0)
    out = {"todo": unburned_count(library()) + len(E.load_json(FIXES, [])), "live": rb_info(), "ts": burned, "in_dir": str(IN), "fixed": str(RB_FIXED), "set_up": bool(f.get("set_up")),
           "export": {"name": lib_p.name if lib_p else "", "age_min": int((now - xm) / 60) if xm else None},
           "burned": {"at": time.strftime("%d.%m. %H:%M", time.localtime(burned)) if burned else "", "n": f.get("n", 0),
                      "playlist": f.get("playlist", "")},
           "imported": bool(imported and imported >= burned), "sticks": [], "verified": None, "done": False,
           "burned_age_h": round((now - burned) / 3600, 1) if burned else None}
    out["fresh"] = bool(xm) and now - xm < RB_FRESH_H * 3600 and (not imported or xm > imported or not burned)
    db = rb_master_db()
    out["rb_changed"] = bool(db and xm and db.stat().st_mtime - xm > 15 * 60)   # edits in Rekordbox since the export
    if out["imported"]:
        for s in gear_scan()[0]:
            try:
                pm = (Path(s["root"]) / "PIONEER" / "rekordbox" / "export.pdb").stat().st_mtime
            except OSError:
                continue
            out["sticks"].append({"root": s["root"], "label": s.get("label", ""), "synced": pm > imported})
        out["synced_any"] = bool(f.get("synced")) or any(x["synced"] for x in out["sticks"])
        if out["synced_any"] and not f.get("synced"):
            f["synced"] = [x["root"] for x in out["sticks"] if x["synced"]]
            E.save_json(RB_FLOW, f)
        if xm > imported or (live and RB["at"] > imported):      # did the stars really land?
            lib = library()
            want = f.get("ratings", {})
            got = sum(1 for tid, r in want.items() if lib and lib.by_id.get(tid) is not None
                      and E.xml_to_stars(lib.by_id[tid].get("Rating")) == r)
            out["verified"] = {"ok": got, "of": len(want)}
            if got == len(want) and not f.get("done"):
                f["done"] = True                        # stays done, also when you change those stars in Rekordbox later
                E.save_json(RB_FLOW, f)
            if f.get("done"):
                out["verified"]["ok"], out["done"] = len(want), True
    # new ratings also go into a file that was made but not imported yet: it is made again with all of them
    x = xml_library()
    can = unburned_count(x) + sum(1 for fx in E.load_json(FIXES, []) if fx["trackid"] in x.by_id) if x else 0
    out["newer"] = out["todo"] - can                    # came into Rekordbox after the last export: they need a new one
    out["can_burn"] = bool(xm and (can and (not burned or out["done"]) or rb_waiting(f) and (can or xm > burned)))
    return out


def rb_burn(anyway=False):
    """The way back, step 2: the import file, only from a fresh export (it copies whole tracks, cues included)."""
    st = rb_state()
    if not st["can_burn"]:
        return {"error": "First finish bringing the last import file into Rekordbox." if st["todo"] else "No new ratings to bring into Rekordbox."}
    if not st["fresh"] and not anyway:
        return {"error": "First export the collection from Rekordbox into Crate Boy's IN (it must be fresh)."}
    with SESS_LOCK:
        rb_unburn()
        x, fixes, later = xml_library(), [], []
        for fx in E.load_json(FIXES, []):               # a track the export does not have yet waits for the next one
            (fixes if x and fx["trackid"] in x.by_id else later).append(fx)
        r = export(fixes)
        f = E.load_json(RB_FLOW, {})
        if not r.get("n"):
            return {"error": "Nothing could be written (the tracks were not found in the export)."}
        f.update(cards=r["burned"], pile=r["pile"], fixes=fixes, updates=r["updates"])
        E.save_json(FIXES, later)
        f.update(burned_at=time.time(), n=r["n"], file=r["path"], playlist=f"Crate Boy {Path(r['path']).stem[-13:]}",
                 ratings=r["ratings"], imported_at=0, synced=[], done=False)
        E.save_json(RB_FLOW, f)
    return dict(r, ok=True)


def rb_mark(d):
    f = E.load_json(RB_FLOW, {})
    if d.get("imported"):
        if d.get("ts") and d["ts"] != f.get("burned_at"):
            return dict(rb_state(), error="New ratings were added to the file in the meantime. Refresh the list in Rekordbox and import once more.")
        f.update(imported_at=time.time(), set_up=True, synced=[])
        RB["now"] = True                                # look into Rekordbox right away
    if d.get("reset"):
        rb_unburn()                                     # what was not imported yet stays on the list
        f = {"set_up": f.get("set_up", False)}
    E.save_json(RB_FLOW, f)
    return rb_state()


# ---------------------------------------------------------------- PLAY: a set on the PC, the phone can follow
PLAY = {"state": "stopped", "set": "", "audio": "", "pos_s": 0.0, "at_ms": 0, "rate": 1.0, "seq": 0}


def _now_ms():
    return int(time.time() * 1000)


def _pn(s):
    s = re.sub(r"\(.*?\)|\[.*?\]", " ", (s or "").lower())
    return " ".join(re.findall(r"[a-z0-9]+", s))


def _rated_index():
    lib = library()
    idx = {}
    for t in (lib.tracks if lib else []):
        try:
            r = int(t.get("Rating") or 0)
        except ValueError:
            r = 0
        k = _pn(t.get("Name", ""))
        if not k:
            continue
        for a in E._artists(t.get("Artist", "")) or [""]:
            idx[(a, k)] = max(idx.get((a, k), 0), r)
        idx[("", k)] = max(idx.get(("", k), 0), r)
    return idx


def _stars_of(idx, artist, title):
    k = _pn(title)
    for a in E._artists(artist or "") or []:
        if (a, k) in idx:
            return idx[(a, k)] // 51
    return idx.get(("", k), 0) // 51 if ("", k) in idx else None


def play_sets():
    """The owner's own sets that have an MP3 in Track-ID's my sets: name, audio, tracklist with ratings."""
    src = myset_dir()
    res = []
    if not src.is_dir():
        return res
    tl = {s["name"]: s["tracks"] for s in my_set_tracklists()}
    idx = _rated_index()
    brought = {v.get("name"): v for v in E.load_json(SETS_IN, {}).values()}
    for f in sorted(src.glob("*.mp3"), key=lambda p: -p.stat().st_mtime):
        tracks = []
        for t in tl.get(f.stem, []):
            stars = _stars_of(idx, t.get("artist"), t.get("title"))
            tracks.append(dict(t, stars=stars, rate=not stars and not t.get("other")))
        res.append({"name": f.stem, "audio": str(f),
                    "tracks": tracks, "brought": f.stem in brought, "analysed": f.stem in tl,
                    "to_rate": sum(1 for t in tracks if t["rate"])})
    return res[:40]


# ---------------------------------------------------------------- RATE: the phone page itself, inside Crate Boy, fed from this disk
def player_tracks():
    """[number, file, size, title, artist] in the phone's order. The same pool as the phone's folder if playlists are
    chosen for it, else the newest of the whole collection. Second: how many files are not there (drive away?)."""
    lib, cfg, out, away = library(), pool_cfg(), [], 0
    if lib is None:
        return out, away
    lists = cfg["lists"] if lib is STATE["live"] and any(p["id"] in cfg["lists"] for p in lib.lists) else None
    for _, t in pool_fit(pool_tracks(lib, lists), cfg["gb"] if lists else 0, cfg["max"] if lists else 500):
        try:
            f = track_file(t)
            out.append([t.get("TrackID"), f.name, f.stat().st_size, t.get("Name") or f.stem, t.get("Artist") or ""])
        except OSError:
            away += 1
    return out, away


def player_info():
    tracks, away = player_tracks()
    return {"legend": {"order": {"energy": E.ENERGY, "vibe": E.VIBE, "elem": E.ELEM, "role": E.ROLE}, "legend": E.LEGEND, "short": E.SHORT,
                       "genre_clusters": E.GENRES}, "lib": pocket_lib(), "sets": my_set_tracklists(None), "lists": note_lists(),
            "own": [s["name"] for s in play_sets()], "tracks": tracks, "away": away, "xp": xp()}


def player_file(tid):
    lib = library()
    t = lib and lib.by_id.get(getattr(lib, "alias", {}).get(tid, tid))
    return track_file(t) if t is not None else None


def player_rate(d):
    """A rating from the player goes the same way as one from the phone. Sent twice, it counts once."""
    r = d.get("rating")
    d = {**{k: str(d.get(k) or "").strip()[:300] for k in ("id", "recordedAt", "title", "artist", "comment", "genre_spec", "misc", "fixes")},
         "rating": r if isinstance(r, int) and 1 <= r <= 5 else None, "kind": "tap"}
    if not d["id"] or not d["title"] or not (d["rating"] or d["comment"] or d["genre_spec"] or d["misc"]):
        return {"error": "Nothing to save in this rating"}
    if not any(i.get("pid") == d["id"] for i in inbox()):
        phone_process(None, d)
        try:
            auto_sort()
        except Exception:                               # the rating itself is stored: it is sorted later
            log("sorting ratings failed", traceback.format_exc())
    return {"ok": True}


def play_set(name):
    return next((s for s in play_sets() if s["name"] == name), None)


def play_clock():
    c = dict(PLAY)
    if c["state"] == "playing" and _now_ms() - c["at_ms"] > 5000:   # PLAY screen closed: stop following
        c["state"] = "stopped"
    return c


def play_report(d):
    """The PLAY screen's player reports what it does; this is the clock the phone follows. Nothing here is for lights."""
    jump = d.get("set") != PLAY["set"] or d.get("state") != PLAY["state"] or d.get("seek")
    if d.get("set") != PLAY["set"]:
        s = play_set(d.get("set", ""))
        PLAY.update(set=d.get("set", ""), audio=s["audio"] if s else "")
    PLAY.update(state=d.get("state", "stopped") if d.get("state") in ("stopped", "playing", "paused") else "stopped",
                pos_s=round(float(d.get("pos_s") or 0), 3), at_ms=_now_ms())
    if jump:
        PLAY["seq"] += 1
    return play_clock()


# ---------------------------------------------------------------- COUCH: the phone follows PLAY over home Wi-Fi
# A second, tiny server that only knows: the page, the clock + tracklist, a star rating, play/pause/skip.
# Every request needs the pairing key from the link; nothing else of Crate Boy is reachable from the network.
COUCH_PORT = PORT + 1
COUCH = {"srv": None, "cmds": [], "err": ""}


def couch_key():
    st = settings()
    if not st.get("couch_key"):
        st["couch_key"] = uuid.uuid4().hex[:12]
        E.save_json(DATA / "settings.json", st)
    return st["couch_key"]


def lan_ip():
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))      # no packet is sent; this only picks the Wi-Fi/LAN address
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def couch_url():
    return f"http://{lan_ip()}:{COUCH_PORT}/?k={couch_key()}"


class CouchH(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, obj, code=200, ctype="application/json"):
        b = obj if isinstance(obj, bytes) else json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def _ok(self):
        q = parse_qs(urlparse(self.path).query)
        return q.get("k", [""])[0] == couch_key()

    def do_GET(self):
        if not self._ok():
            return self._send({"error": "wrong key"}, 403)
        p = urlparse(self.path).path
        if p in ("/", "/index.html"):
            return self._send((APP / "couch.html").read_bytes(), ctype="text/html; charset=utf-8")
        if p == "/clock":
            return self._send(couch_clock())
        if p == "/lib":
            return self._send(couch_vocab())
        self._send({"error": "not found"}, 404)

    def do_POST(self):
        if not self._ok():
            return self._send({"error": "wrong key"}, 403)
        p = urlparse(self.path).path
        n = int(self.headers.get("Content-Length") or 0)
        try:
            d = json.loads(self.rfile.read(min(n, 20000)) or b"{}")
        except ValueError:
            return self._send({"error": "bad"}, 400)
        if p in ("/rate", "/control"):
            r = couch_post(p, d)
            return self._send(r, 400 if r.get("error") else 200)
        self._send({"error": "not found"}, 404)


COUCH_LIB = {"key": None, "vocab": None, "genre": {}}


def _couch_lib():
    """Genre words (for the genre check) and each track's genre now, from the collection export and the sticks."""
    lib = library()
    key = (id(lib), STICKS_SEEN.stat().st_mtime if STICKS_SEEN.exists() else 0)
    if COUCH_LIB["key"] != key:
        fields, genre = [], {}
        for st in remember_sticks().values():
            for t, a, _stars, g in st.get("tracks", []):
                if g:
                    genre.setdefault(E.norm(t) + "|" + E.norm(a), g)
        for t in (lib.tracks if lib else []):
            g = t.get("Genre", "")
            fields.append(g)
            if g:
                genre[E.norm(t.get("Name")) + "|" + E.norm(t.get("Artist"))] = g
        COUCH_LIB.update(key=key, vocab=genre_vocab(fields), genre=genre)
    return COUCH_LIB


def couch_clock():
    c = play_clock()
    s = play_set(c["set"]) if c.get("set") else None
    g = _couch_lib()["genre"] if s else {}
    return {"state": c["state"], "set": c["set"], "pos_s": c["pos_s"], "at_ms": c["at_ms"], "now_ms": _now_ms(), "seq": c["seq"],
            "tracks": [dict({k: t.get(k) for k in ("t", "to", "artist", "title", "stars", "rate")},
                            genre=g.get(E.norm(t.get("title")) + "|" + E.norm(t.get("artist")), ""))
                       for t in (s["tracks"] if s else [])]}


def couch_vocab():
    """What the couch page needs for its genre check and feel letters: your genre words and the legend's short names."""
    return {**_couch_lib()["vocab"], "short": dict(E.SHORT)}


def couch_post(p, d):
    """Taps from the couch page: on the phone (home network).
    Genre check first, then feel letters and stars together; any of them may be left out."""
    if p == "/rate":
        r = d.get("rating")
        r = r if isinstance(r, int) and 1 <= r <= 5 else None
        comment, genre, misc = (str(d.get(k) or "").strip()[:300] for k in ("comment", "genre_spec", "misc"))
        if not d.get("title") or not (r or comment or genre or misc):
            return {"error": "bad"}
        phone_process(None, {"kind": "tap", "title": str(d["title"])[:200], "artist": str(d.get("artist", ""))[:200],
                             "rating": r, "misc": misc, "comment": comment, "genre_spec": genre,
                             "recordedAt": dt.datetime.now().astimezone().isoformat()})
        log("couch: rated", d.get("title"), r, comment, genre)
        return {"ok": True}
    if p == "/control":
        if d.get("cmd") in ("toggle", "next", "prev"):
            COUCH["cmds"].append(d["cmd"])
            del COUCH["cmds"][:-5]
        return {"ok": True}
    return {"error": "not found"}


def couch_start():
    """Open the couch page on the home network (only while PLAY is in use)."""
    if COUCH["srv"]:
        return True
    try:
        srv = ThreadingHTTPServer(("0.0.0.0", COUCH_PORT), CouchH)
    except OSError as ex:
        COUCH["err"] = str(ex)
        log("couch: could not open", ex)
        return False
    COUCH["srv"] = srv
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    log("couch: open on port", COUCH_PORT)
    return True


def couch_stop():
    srv, COUCH["srv"] = COUCH["srv"], None
    if srv:
        threading.Thread(target=srv.shutdown, daemon=True).start()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def parse_request(self):
        """A website open in this PC's browser must not get in: not under its own name (Origin), not under a name it
        points at this PC (Host), not through pictures, frames or forms (Sec-Fetch-Site)."""
        if not super().parse_request():
            return False
        h, host = self.headers, self.headers.get("Host") or ""
        if (host.split(":")[0] not in ("127.0.0.1", "localhost") or h.get("Origin", f"http://{host}") != f"http://{host}"
                or h.get("Sec-Fetch-Site") == "cross-site" and not (self.path == "/" and h.get("Sec-Fetch-Dest") == "document")):
            self.close_connection = True
            self.send_error(403)
            return False
        return True

    def send(self, obj, code=200, ctype="application/json"):
        body = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_audio(self, f):
        """Stream an audio file from the NEW MUSIC folder, with Range support so the player can jump."""
        if f is None or not f.is_file() or f.suffix.lower() not in I.AUDIO:
            return self.send({"error": "not found"}, 404)
        size = f.stat().st_size
        ctype = {".flac": "audio/flac", ".mp3": "audio/mpeg", ".wav": "audio/wav",
                 ".aif": "audio/aiff", ".aiff": "audio/aiff"}.get(f.suffix.lower(), "application/octet-stream")
        start, end = 0, size - 1
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if m:
            if m.group(1):
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else end
            elif m.group(2):
                start = max(0, size - int(m.group(2)))
            end = min(end, size - 1)
        self.send_response(206 if m else 200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if m:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        try:
            with open(f, "rb") as fh:
                fh.seek(start)
                left = end - start + 1
                while left > 0:
                    b = fh.read(min(1 << 16, left))
                    if not b:
                        break
                    self.wfile.write(b)
                    left -= len(b)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path in ("/icon.png", "/favicon.ico"):
                f = APP / ("icon.png" if u.path == "/icon.png" else "crateboy.ico")
                return self.send(f.read_bytes(), ctype="image/png" if f.suffix == ".png" else "image/x-icon")
            if u.path in ("/fonts/press-start-2p.woff2", "/fonts/vt323.woff2"):
                return self.send((APP / u.path[1:]).read_bytes(), ctype="font/woff2")
            if re.fullmatch(r"/ui/[a-z]+\.js", u.path) and (APP / u.path[1:]).is_file():
                return self.send((APP / u.path[1:]).read_bytes(), ctype="text/javascript; charset=utf-8")
            if u.path in ("/", "/index.html"):
                return self.send((APP / "ui.html").read_bytes(), ctype="text/html; charset=utf-8")
            if u.path == "/api/intake":
                return self.send(intake_state(fresh=q.get("fresh") == "1"))
            if u.path == "/api/intake/folderfor":
                st = intake_paths()
                folders = I.genre_folders(st.get("flac"), st.get("mp3"))
                return self.send({"folder": I.folder_for(q.get("g", ""), I.learn(library(), st.get("mp3")), folders)})
            if u.path == "/api/intake/tracks":
                d = in_drop(q.get("path", ""))
                if d is None or not d.is_dir():
                    return self.send({"error": "Album not in the NEW MUSIC folder"}, 400)
                _, audio = I.album_files(d)
                return self.send([{"path": str(f), "name": f.stem, "kind": f.suffix.lower().lstrip(".")} for f in audio])
            if u.path == "/api/intake/audio":
                return self.send_audio(in_drop(q.get("path", "")))
            if u.path == "/api/busy":
                # for the little loading bar on top: what is working right now
                return self.send({"intake": {"busy": INTAKE["busy"], "done": len(INTAKE["done"]), "queue": len(INTAKE["queue"]),
                                             "now": (INTAKE["now"] or "").replace("\\", "/").split("/")[-1], "step": INTAKE["step"]},
                                  "lookup": dict(RELJOB), "arrived": ARR["busy"],
                                  "gear": {k: GEAR[k] for k in ("busy", "step", "done", "total", "name")},
                                  "card": {k: CARD[k] for k in ("busy", "step", "done", "total")},
                                  "go": {"running": GO["running"], "n": len(GO["items"]),
                                         "left": sum(1 for i in GO["items"] if i["state"] not in ("ready", "error"))}})
            if u.path == "/api/gear":
                return self.send(gear_state())
            if u.path == "/api/go":
                return self.send(go_plan())
            if u.path == "/api/card":
                return self.send(card_plan())
            if u.path == "/api/health":
                return self.send(set_health())
            m = re.fullmatch(r"/phone/(|app\.js|fonts/[\w-]+\.woff2|icons/icon-\d+\.png)", u.path)
            if m:                                       # the phone page, copied from the top of this project (a test keeps both alike)
                n = m.group(1) or "index.html"
                f = APP / "icon.png" if n.startswith("icons/") else APP / n if n.startswith("fonts/") else APP / "phone" / n
                if f.is_file():
                    return self.send(f.read_bytes(), ctype={".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".woff2": "font/woff2"}.get(f.suffix, "image/png"))
            if u.path == "/api/player":
                return self.send(player_info())
            if u.path == "/api/player/done":
                return self.send({"done": done_rows(), "xp": xp()})
            if u.path == "/api/player/audio":
                return self.send_audio(player_file(q.get("id", "")))
            if u.path == "/api/back":
                return self.send(dict(rb_state(), **rb_ready()))
            if u.path == "/api/pool":
                return self.send(pool_info())
            if u.path == "/api/play/cmd":
                cmds, COUCH["cmds"] = COUCH["cmds"], []
                return self.send({"cmds": cmds, "couch": bool(COUCH["srv"])})
            if u.path == "/api/play/couch":
                return self.send({"on": bool(COUCH["srv"]), "url": couch_url() if COUCH["srv"] else "", "error": COUCH["err"]})
            if u.path == "/api/play/full":
                r = full_list(q.get("set", ""))
                return self.send(r, 400 if r.get("error") else 200)
            if u.path == "/api/play/sets":
                return self.send({"sets": play_sets()})
            if u.path == "/api/play/audio":
                s = play_set(q.get("set", ""))
                return self.send_audio(Path(s["audio"]) if s else None)
            if u.path == "/api/gear/preview":
                done = E.load_json(SETS_IN, {})
                tk = next((t for r in gear_scan()[1] for t in r.get("takes", []) if t["id"] == q.get("take")), None)
                rec = done.get(_take_key(tk)) if tk else None
                return self.send({"before": PREVIEW.get(q.get("take", "")) or (rec or {}).get("plan"),
                                  "after": ((rec or {}).get("plan") or {}).get("env_after")})
            if u.path == "/api/gear/history":
                return self.send(gear_history(q.get("root", ""), q.get("id", "0"), q.get("root2", ""), q.get("id2", "")))
            if u.path == "/api/wants/why":
                return self.send(wants_why(parse_qs(u.query).get("key", [""])[0]))
            if u.path == "/api/wants":
                return self.send(wants())
            if u.path == "/api/wishes":
                return self.send(E.load_json(WISHES, [])[-30:])
            if u.path == "/api/version":
                return self.send({"version": VERSION})
            if u.path == "/api/state":
                STATE["ping"] = time.time()
                STATE["bye"] = False
                lib = library()
                auto_sort()
                h = lib.h if lib else None
                files, xml = [], xml_library()
                for p in sorted(IN.iterdir(), key=lambda p: -p.stat().st_mtime):
                    if p.is_file() and not p.name.startswith("."):
                        ext = p.suffix.lower()
                        kind = ("audio" if ext in AUDIO else "notes" if ext == ".txt"
                                else "crate" if xml and p == xml.path else "xml" if ext == ".xml" else "other")
                        files.append({"name": p.name, "kind": kind, "mb": round(p.stat().st_size / 1e6, 1)})
                return self.send({
                    "library": {"loaded": lib is not None, "name": lib.path.name if lib else "",
                                "stats": h[0] if h else None, "error": STATE["lib_error"]},
                    "files": files, "sessions": list_sessions(), "job": STATE["job"], "xp": xp(),
                    "settings": {k: v for k, v in settings().items() if k != "github"}, "legend": E.LEGEND,
                    "short": E.SHORT, "syn": E.SYN, "version": VERSION, "legend_loaded": E.PRIVATE["loaded"],
                    "link": link_info(), "rate": RATE, "damaged": damaged(), "backup": backup_info()})
            if u.path == "/api/desk":
                STATE["ping"] = time.time()
                return self.send(desk_state())
            if u.path == "/api/inbox":
                items = inbox()[-1000:]
                for i in items:                       # short label: just the track, details stay folded
                    if i.get("tap"):
                        i["label"] = i["tap"].get("title", "") + (" · " + i["tap"]["artist"] if i["tap"].get("artist") else "")
                    else:
                        d0 = E.draft_from_note(i.get("text", ""))
                        i["label"] = (d0["title"] + (" · " + d0["artist"] if d0["artist"] else "")) if d0["title"] else ""
                return self.send(items)
            if u.path == "/api/link":
                return self.send(link_info())
            if u.path == "/api/clip":
                f = (PHONE if q.get("src") == "phone" else OUT / "desk") / safe(q.get("name", ""))
                if not f.exists():
                    return self.send({"error": "clip not found"}, 404)
                return self.send(f.read_bytes(), ctype="audio/wav" if f.suffix == ".wav" else "audio/webm")
            if u.path == "/api/session":
                s = get_session(q.get("id", ""))
                return self.send(s if s else {"error": "not found"}, 200 if s else 404)
            if u.path == "/api/search":
                lib = library()
                return self.send(lib.search(q.get("q", ""), q.get("a", ""), 8) if lib else [])
            if u.path == "/api/check":
                lib = library()
                h = lib.h if lib else None
                if not h:
                    return self.send({"stats": None, "issues": []})
                return self.send({"stats": h[0], "issues": h[1][:3000], "total_issues": len(h[1])})
            self.send({"error": "not found"}, 404)
        except E.DamagedFile as ex:
            if u.path == "/api/state":                  # the window still opens and says what is wrong
                return self.send({"damaged": damaged(), "backup": backup_info(), "version": VERSION, "stopped": str(ex)})
            self.send({"error": str(ex)}, 500)
        except Exception as ex:
            log("GET error", traceback.format_exc())
            self.send({"error": str(ex)}, 500)

    def do_POST(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path == "/api/upload":
                name = safe(unquote(q.get("name", "upload.bin")))
                data = self.body()
                (IN / name).write_bytes(data)
                library()
                ext = Path(name).suffix.lower()
                if ext in AUDIO:
                    listen(name)
                return self.send({"ok": True, "name": name, "listening": ext in AUDIO,
                                  "cards": len(session_from_file(IN / name)["cards"]) if ext == ".txt" else 0})
            d = json.loads(self.body() or b"{}")
            if u.path == "/api/desk/start":
                try:
                    desk_start(d)
                except Exception as ex:
                    DESK.err = str(ex)
                    log("desk start failed", traceback.format_exc())
                    return self.send({"error": f"Mic could not start: {ex}"}, 500)
                return self.send(desk_state())
            if u.path == "/api/desk/stop":
                DESK.stop()
                st = settings(); st["desk_auto"] = False; E.save_json(DATA / "settings.json", st)
                return self.send(desk_state())
            if u.path == "/api/desk/key":
                DESK.capture = True
                if not DESK.on:
                    return self.send({"error": "Switch the desk mic on first, then set the key."}, 400)
                return self.send({"ok": True})
            if u.path == "/api/link/save":
                st = settings()
                g = st.get("github", {})
                g.update({"owner": d.get("owner", "").strip(), "repo": (d.get("repo") or "crate-boy-data").strip()})
                if d.get("token"):
                    g["token"] = d["token"].strip()
                if not (g["owner"] and g.get("token")):
                    return self.send({"error": "Fill in account, repo and token."}, 400)
                try:
                    info = G.Link(g["owner"], g["repo"], g["token"], log).test()
                except G.GitHubError as ex:
                    return self.send({"error": str(ex)}, 400)
                if not info.get("private"):
                    return self.send({"error": "That repo is PUBLIC. Use the private crate-boy-data. Nothing was saved."}, 400)
                st["github"] = g                        # only now: the link sends to whatever is saved here
                E.save_json(DATA / "settings.json", st)
                LINK["now"] = True
                return self.send({"ok": True})
            if u.path == "/api/bye":
                STATE["bye"] = True
                return self.send({"ok": True})
            if u.path == "/api/link/sync":
                LINK["now"] = True
                return self.send({"ok": True})
            if u.path == "/api/desk/gain":
                g = max(0.0, min(40.0, float(d.get("gain_db", 0))))
                DESK.cfg["gain_db"] = g
                st = settings(); st.setdefault("desk", {})["gain_db"] = g; E.save_json(DATA / "settings.json", st)
                return self.send({"ok": True, "gain_db": g})
            if u.path == "/api/inbox/delete":
                ids = set(d.get("ids", []))
                with SESS_LOCK:
                    items = inbox()
                    for i in items:
                        if i["id"] in ids and i.get("wav"):
                            (OUT / "desk" / safe(i["wav"])).unlink(missing_ok=True)
                    left = [i for i in items if i["id"] not in ids]
                    E.save_json(INBOX, left)
                    for day in {i["day"] for i in items if i["id"] in ids and i.get("auto") and i.get("used")}:
                        note_cards(day, left)
                return self.send({"ok": True})
            if u.path == "/api/inbox/edit":
                with SESS_LOCK:
                    items = inbox()
                    for i in items:
                        if i["id"] == d["id"]:
                            i["text"] = d.get("text", i["text"]).strip()
                            i["used"] = i.get("used") and not i.get("auto")       # its card is worked out again
                    E.save_json(INBOX, items)
                    auto_sort()
                return self.send({"ok": True})
            if u.path == "/api/inbox/session":
                ids = d.get("ids", [])
                with SESS_LOCK:
                    items = inbox()
                    pick = [i for i in items if i["id"] in set(ids)]
                    if not pick:
                        return self.send({"error": "Select some notes first."}, 400)
                    pick.sort(key=lambda i: (i["day"], i["t"]))
                    notes = [[f"{i['day'][8:10]}.{i['day'][5:7]} {i['t']}", i["text"]] for i in pick]
                    cards = []
                    spoken = [[t, txt] for i, (t, txt) in zip(pick, notes) if not i.get("tap")]
                    for i, (t, txt) in zip(pick, notes):
                        if i.get("tap"):                    # tapped: take it exactly as entered
                            c = tap_card(i)
                            cards.append(c)
                    cards += cards_from_notes(spoken)
                    days = sorted({i["day"] for i in pick})
                    name = d.get("name") or ("Desk " + (days[0][8:10] + "." + days[0][5:7] if len(days) == 1
                                                        else days[0][8:10] + "." + days[0][5:7] + "-" + days[-1][8:10] + "." + days[-1][5:7]))
                    sess_ = make_session(name, cards, "desk", notes)
                    for i in items:
                        if i["id"] in set(ids):
                            i["used"] = True
                    E.save_json(INBOX, items)
                return self.send(sess_)
            if u.path == "/api/desk/install":
                threading.Thread(target=desk_install, daemon=True).start()
                return self.send({"ok": True})
            if u.path == "/api/quit":
                threading.Timer(0.3, lambda: os._exit(0)).start()
                return self.send({"ok": True})
            if u.path == "/api/transcribe":
                listen(safe(d["file"]))
                return self.send({"ok": True})
            if u.path == "/api/winsize":
                w, h = int(d.get("w") or 0), int(d.get("h") or 0)
                if 600 <= w <= 8000 and 400 <= h <= 5000:
                    st = settings(); st["window"] = [w, h]; E.save_json(DATA / "settings.json", st)
                return self.send({"ok": True})
            if u.path == "/api/settings":
                st = settings(); st.update(d); E.save_json(DATA / "settings.json", st)
                return self.send(st)
            if u.path == "/api/session/from_file":
                return self.send(session_from_file(IN / safe(d["file"])))
            if u.path == "/api/session/from_tracks":
                lib = library()
                cards = []
                for tid in d.get("trackids", [])[:300]:
                    t = lib.by_id.get(tid)
                    if t is None:
                        continue
                    info = lib.info(t)
                    com = info["comment"] if E.is_tag_like(info["comment"]) else ""
                    cards.append({"id": uuid.uuid4().hex[:6], "t": "", "text": "(from your crate)", "status": "new",
                                  "exported": False, "source": "crate", "title": info["name"], "artist": info["artist"],
                                  "rating": info["rating"] or None, "tags": E.parse_tags(com)[0], "genre_spec": "",
                                  "match": dict(info, score=1.0), "cands": []})
                if not cards:
                    return self.send({"error": "No tracks selected."}, 400)
                s = make_session(d.get("name") or "Crate pick " + time.strftime("%d.%m %H:%M"), cards, "crate")
                return self.send(s)
            if u.path == "/api/session/save":
                return self.send({"ok": True, "n": store_cards(d["session"])})
            if u.path == "/api/pickfolder":
                # the normal Windows "choose folder" window, opened in a helper process so the server never blocks
                code = ("import tkinter as t,tkinter.filedialog as f,sys;r=t.Tk();r.withdraw();r.attributes('-topmost',1);"
                        "p=f.askdirectory(title=sys.argv[1],initialdir=sys.argv[2] or None,mustexist=True);"
                        "sys.stdout.write(p or '')")
                start = d.get("start") or ""
                if start and not Path(start).is_dir():
                    start = ""
                r = subprocess.run([sys.executable, "-c", code, d.get("title") or "Choose a folder", start],
                                   capture_output=True, text=True, timeout=600,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                p = (r.stdout or "").strip()
                return self.send({"path": str(Path(p)) if p else ""})
            if u.path == "/api/intake/paths":
                st = settings()
                st["intake"] = {k: (d.get(k) or "").strip().strip('"') for k in ("drop", "flac", "mp3")}
                bad = [v for v in st["intake"].values() if v and not Path(v).is_dir()]
                if bad:
                    return self.send({"error": "Folder not found: " + bad[0]}, 400)
                E.save_json(DATA / "settings.json", st)
                return self.send(intake_state())
            if u.path == "/api/intake/run":
                st = intake_paths()
                items = [x for x in d.get("items", []) if x.get("genre", "").strip() and x.get("folder")]
                if not items:
                    return self.send({"error": "Give each album a genre and a folder first."}, 400)
                for x in items:
                    if x["folder"] not in I.genre_folders(st["flac"], st["mp3"]):
                        return self.send({"error": "Unknown genre folder: " + x["folder"]}, 400)
                with INTAKE_LOCK:
                    INTAKE.update(done=[], errors=[]) if not INTAKE["busy"] else None
                    INTAKE["queue"] += [{"path": x["path"], "genre": x["genre"].strip(), "folder": x["folder"],
                                         "tidy": bool(x.get("tidy", True))} for x in items]
                    if not INTAKE["busy"]:
                        INTAKE["busy"] = True
                        threading.Thread(target=intake_worker, daemon=True).start()
                return self.send({"ok": True, "queued": len(items)})
            if u.path == "/api/intake/plan":
                st = intake_paths()
                return self.send([dict(I.plan(x["path"], x["folder"], st["flac"], st["mp3"], tidy=x.get("tidy", True)),
                                       genre=x.get("genre", ""))
                                  for x in d.get("items", [])])
            if u.path == "/api/intake/mark":
                marks = E.load_json(INTAKE_MARKS, {})
                for pth in d.get("paths", []):
                    if d.get("mark") in ("later", "discard"):
                        marks[pth] = {"m": d["mark"], "t": time.strftime("%Y-%m-%d %H:%M:%S")}
                    else:
                        marks.pop(pth, None)
                E.save_json(INTAKE_MARKS, marks)
                return self.send(intake_state())
            if u.path == "/api/intake/discogs":
                st = settings()
                st["discogs_token"] = (d.get("token") or "").strip()
                E.save_json(DATA / "settings.json", st)
                return self.send({"ok": True, "has_token": bool(st["discogs_token"])})
            if u.path == "/api/intake/web":
                st = intake_paths()
                learned = I.learn(library(), st.get("mp3"))
                r = I.web_genres(d.get("artist", ""), d.get("album", ""), learned.get("all_words", []),
                                 settings().get("discogs_token", ""))
                if r["tags"]:
                    web = E.load_json(WEB_GENRES, {})
                    web[web_key(d.get("artist", ""), d.get("album", ""))] = r
                    E.save_json(WEB_GENRES, web)
                log("intake web lookup", r.get("source") or r.get("note"))
                return self.send(r)
            if u.path == "/api/intake/show":
                # open Explorer on the filed MP3 album, so it can be dragged into Rekordbox
                ent = next((e for e in intake_log() if e.get("t") == d.get("t") and e.get("mp3")), None)
                if not ent or not Path(ent["mp3"]).exists():
                    return self.send({"error": "Folder not found"}, 404)
                if os.name == "nt":
                    subprocess.Popen(["explorer", "/select,", str(Path(ent["mp3"]))])
                return self.send({"ok": True})
            if u.path == "/api/intake/showfolder":
                # open the MP3 genre folder itself (to drag the whole folder onto its playlist in Rekordbox)
                root = intake_paths().get("mp3") or ""
                f = Path(root) / str(d.get("folder") or "")
                if not root or not d.get("folder") or "/" in d["folder"] or "\\" in d["folder"] or ".." in d["folder"] or not f.is_dir():
                    return self.send({"error": "Folder not found"}, 404)
                if os.name == "nt":
                    subprocess.Popen(["explorer", str(f)])
                return self.send({"ok": True})
            if u.path == "/api/intake/inrb":
                # tick filed albums off as imported into Rekordbox (or take the tick back); only this list changes
                rb = E.load_json(INTAKE_RB, {})
                for t in d.get("ts") or []:
                    if d.get("on", True):
                        rb[t] = time.strftime("%Y-%m-%d")
                    else:
                        rb.pop(t, None)
                E.save_json(INTAKE_RB, rb)
                return self.send(intake_state())
            if u.path == "/api/intake/undo":
                if INTAKE["busy"]:
                    return self.send({"error": "Wait until the running intake is finished."}, 400)
                entries = intake_log()
                hit = [e for e in entries if e["t"] == d.get("t") and e["flac"] == d.get("flac")]
                if not hit:
                    return self.send({"error": "Not in the log."}, 400)
                I.undo(hit[0])
                INTAKE_LOG.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries if e is not hit[0]),
                                      encoding="utf-8")
                log("intake undo", hit[0]["src"])
                return self.send(intake_state())
            if u.path == "/api/play/couch":
                if d.get("on"):
                    ok = couch_start()
                    if d.get("new_key"):
                        st = settings()
                        st["couch_key"] = ""
                        E.save_json(DATA / "settings.json", st)
                    return self.send({"on": ok, "url": couch_url() if ok else "", "error": COUCH["err"]})
                couch_stop()
                return self.send({"on": False, "url": ""})
            if u.path == "/api/player/rate":
                r = player_rate(d)
                return self.send(r, 400 if r.get("error") else 200)
            if u.path == "/api/play/partner":
                r = save_partner(str(d.get("set", "")), d.get("text", ""))
                return self.send(r, 400 if r.get("error") else 200)
            if u.path == "/api/play/report":
                return self.send(play_report(d))
            if u.path == "/api/gear/preview":
                return self.send(gear_preview(d.get("take", "")))
            if u.path == "/api/gear/new":               # NOT THE SAME: this recording only has the name and size of an older one
                t = next((t for r in gear_scan()[1] for t in r.get("takes", []) if t["id"] == d.get("take")), None)
                if not t or not t.get("clock"):
                    return self.send({"error": "That recording is not on a plugged-in card any more."}, 400)
                st = settings()
                st["gear_new"] = sorted({*st.get("gear_new", []), f"{t['name']}|{t['bytes']}|{int(t['clock'])}"})[-200:]
                E.save_json(DATA / "settings.json", st)
                return self.send({"ok": True})
            if u.path == "/api/gear/retrack":
                return self.send(gear_retrack(d))
            if u.path == "/api/gear/bring":
                return self.send(gear_bring(d))
            if u.path == "/api/go":
                return self.send(go_start(d))
            if u.path == "/api/card":
                return self.send(card_clear(d))
            if u.path == "/api/back/burn":
                return self.send(rb_burn(bool(d.get("anyway"))))
            if u.path == "/api/back/change":
                return self.send(rb_take_back(d.get("id")))
            if u.path == "/api/pool":
                st, c = settings(), pool_cfg()
                c.update(lists=[str(x) for x in d.get("lists", c["lists"])], gb=max(0, min(2000, float(d.get("gb", c["gb"])))), max=max(0, int(d.get("max", c["max"]))), sets=max(0, min(20, int(d.get("sets", c["sets"])))), on=bool(d.get("on", c["on"])))
                st["pool"] = c
                E.save_json(DATA / "settings.json", st)
                POOL.update(now=True, msg="" if not c["on"] else POOL["msg"])
                return self.send(pool_info())
            if u.path == "/api/back/direct":
                rb_direct(d.get("on"))
                return self.send(rb_info())
            if u.path == "/api/fixes":                  # tidied comments: add some, or drop all that wait
                with SESS_LOCK:
                    if d.get("clear"):
                        rb_unburn()
                        E.save_json(FIXES, [])
                    else:
                        have = {x["trackid"]: x for x in E.load_json(FIXES, [])}
                        have.update({x["trackid"]: {"trackid": x["trackid"], "comment": x.get("comment", "")} for x in d.get("add", [])})
                        E.save_json(FIXES, list(have.values()))
                return self.send({"ok": True})
            if u.path == "/api/back/mark":
                return self.send(rb_mark(d))
            if u.path == "/api/wants/tick":
                ticks = E.load_json(WANTS_TICKS, {})
                if d.get("got"):
                    ticks[d["key"]] = time.strftime("%Y-%m-%d")
                else:
                    ticks.pop(d["key"], None)
                E.save_json(WANTS_TICKS, ticks)
                return self.send({"ok": True})
            if u.path == "/api/session/delete":
                if d["id"] == "pending":
                    E.save_json(DATA / "pending.json", [])
                else:
                    (SESS / f"{safe(d['id'])}.json").unlink(missing_ok=True)
                return self.send({"ok": True})
            if u.path == "/api/ratefolder":
                n = max(1, min(500, int(d.get("n") or 50)))
                with LOCK:
                    if RATE["busy"]:
                        return self.send({"error": "Already copying."}, 409)
                    RATE.update(busy=True, done=0, total=0, path="", msg="")
                threading.Thread(target=rate_folder, args=(n,), daemon=True).start()
                return self.send({"ok": True})
            if u.path == "/api/open":
                target = {"out": OUT, "in": IN, "pool": POOL_DIR}.get(d.get("what"), OUT)
                if os.name == "nt":
                    os.startfile(str(target))
                return self.send({"ok": True})
            self.send({"error": "not found"}, 404)
        except Exception as ex:
            log("POST error", traceback.format_exc())
            self.send({"error": str(ex)}, 500)


class ExclusiveServer(ThreadingHTTPServer):
    """Windows lets a second program bind the same port when SO_REUSEADDR is on (Python's default for
    HTTP servers). Then an old Crate Boy keeps answering the window. Claim the port exclusively instead."""
    allow_reuse_address = os.name != "nt"          # on Windows the exclusive flag below is used instead

    def server_bind(self):
        import socket
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def open_window(url):
    if os.environ.get("CRATEBOY_NO_BROWSER"):
        return
    edge = shutil.which("msedge")
    for c in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
        if not edge and os.path.exists(c):
            edge = c
    if edge:
        try:
            try:
                w, h = (settings().get("window") or [1180, 920])[:2]
            except E.DamagedFile:
                w, h = 1180, 920
            subprocess.Popen([edge, f"--app={url}", f"--window-size={int(w)},{int(h)}",
                              f"--user-data-dir={DATA / 'window'}", "--no-first-run"])
            return
        except OSError:
            pass
    webbrowser.open(url)


def watchdog():
    """Quit only when the window was really closed (it says goodbye), or after 30 min without any sign of it.
    A minimized window pings rarely (the browser slows it down), so a short timeout would kill the phone sync."""
    while True:
        time.sleep(15)
        busy = STATE["job"].get("state") in ("loading", "running") or DESK.on or DESK_STATE["busy"] or LINK["busy"] or PHONE_Q or RATE["busy"] or POOL["busy"]
        quiet = time.time() - STATE["ping"]
        if busy:
            continue
        if (STATE.get("bye") and quiet > 20) or quiet > 1800:
            log("window closed, quitting")
            os._exit(0)


def main():
    url = f"http://127.0.0.1:{PORT}/"
    srv = None
    for attempt in range(6):
        try:
            srv = ExclusiveServer(("127.0.0.1", PORT), H)
            break
        except OSError:
            # Something is already running. Same version: just show its window.
            # Older version (after an update): ask it to quit, then take over.
            import urllib.request
            try:
                v = json.load(urllib.request.urlopen(url + "api/version", timeout=3)).get("version")
            except Exception:
                v = None
            if v == VERSION or attempt == 5:
                open_window(url)
                return
            try:
                urllib.request.urlopen(urllib.request.Request(url + "api/quit", data=b"{}"), timeout=3)
            except Exception:
                pass
            time.sleep(1.5)
    if srv is None:
        return
    log("Crate Boy started", url)
    threading.Thread(target=library, daemon=True).start()
    threading.Thread(target=watchdog, daemon=True).start()
    backup()                                            # before anything is written today
    threading.Thread(target=backup_loop, daemon=True).start()
    threading.Thread(target=rb_loop, daemon=True).start()
    threading.Thread(target=pool_loop, daemon=True).start()
    try:
        phone_resume()
        desk_auto = settings().get("desk_auto")
    except E.DamagedFile as ex:
        log("start:", ex)
        desk_auto = False
    threading.Thread(target=phone_worker, daemon=True).start()
    threading.Thread(target=link_loop, daemon=True).start()
    if desk_auto and D.parts_available()[0]:
        try:
            desk_start({})
        except Exception as ex:
            DESK.err = str(ex)
            log("desk autostart failed", ex)
    open_window(url)
    srv.serve_forever()


if __name__ == "__main__":
    main()
