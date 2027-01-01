"""
Plugged-in gear, read only: XDJ USB sticks (what was played, from the stick's play history) and the
Zoom H6 SD card (the set recordings). Nothing on a stick or the card is ever changed.

XDJ history: the player writes it into the stick's legacy rekordbox/export.pdb (DeviceSQL pages):
table 11 = history lists ("HISTORY 001"...), table 12 = entries (track id, list id, position).
Order only, no clock times. Each stick only knows what was loaded from that stick.

H6: MULTI/FOLDER01/ZOOM00NN/ZOOM00NN_TrLR.WAV is the stereo mixer feed (STEREO/FOLDER01 in stereo
mode). The H6 clock is often wrong, so the newest take is the highest ZOOM number.
"""
import os
import re
import string
import struct
import sys
from pathlib import Path

PS = 4096


# ---------------------------------------------------------------- export.pdb
def _dstr(b, o):
    if o >= len(b):
        return ""
    k = b[o]
    if k & 1:
        n = (k >> 1) - 1
        return b[o + 1:o + 1 + n].decode("latin-1", "replace")
    n = struct.unpack_from("<H", b, o + 1)[0] - 4
    if k == 0x40:
        return b[o + 4:o + 4 + n].decode("latin-1", "replace")
    if k == 0x90:
        return b[o + 4:o + 4 + n].decode("utf-16-le", "replace")
    return ""


def _tables(b):
    n = struct.unpack_from("<I", b, 8)[0]
    out = {}
    for i in range(n):
        t, empty, first, last = struct.unpack_from("<IIII", b, 0x1c + 16 * i)
        out[t] = (first, last)
    return out


def _rows(b, ttype):
    t = _tables(b).get(ttype)
    if not t:
        return
    first, last = t
    page, seen = first, set()
    while page not in seen and (page + 1) * PS <= len(b):
        seen.add(page)
        base = page * PS
        nxt = struct.unpack_from("<I", b, base + 0x0c)[0]
        flags = b[base + 0x1b]
        small = b[base + 0x18]
        large = struct.unpack_from("<H", b, base + 0x22)[0]
        n = large if (large > small and large != 0x1fff) else small
        if not (flags & 0x40):
            heap = base + 0x28
            for g in range((n + 15) // 16):
                gend = base + PS - g * 0x24
                present = struct.unpack_from("<H", b, gend - 4)[0]
                for i in range(min(16, n - g * 16)):
                    if present & (1 << i):
                        yield heap + struct.unpack_from("<H", b, gend - 6 - 2 * i)[0]
        if page == last:
            break
        page = nxt


def _idname(b, ttype, name_at=4):
    out = {}
    for o in _rows(b, ttype):
        try:
            out[struct.unpack_from("<I", b, o)[0]] = _dstr(b, o + name_at).strip()
        except (struct.error, IndexError):
            pass
    return out


def read_pdb(path):
    """{"tracks": {id: {...}}, "history": {list id: {"name", "items": [track ids in play order]}}}"""
    b = Path(path).read_bytes()
    artists = {}
    for o in _rows(b, 2):
        try:
            sub = struct.unpack_from("<H", b, o)[0]
            no = struct.unpack_from("<H", b, o + 0x0a)[0] if sub == 0x64 else b[o + 9]
            artists[struct.unpack_from("<I", b, o + 4)[0]] = _dstr(b, o + no).strip()
        except (struct.error, IndexError):
            pass
    albums = {}
    for o in _rows(b, 3):
        try:
            sub = struct.unpack_from("<H", b, o)[0]
            no = struct.unpack_from("<H", b, o + 0x16)[0] if sub == 0x84 else b[o + 0x15]
            albums[struct.unpack_from("<I", b, o + 0x0c)[0]] = _dstr(b, o + no).strip()
        except (struct.error, IndexError):
            pass
    genres, labels, keys = _idname(b, 1), _idname(b, 4), _idname(b, 5, 8)
    tracks = {}
    for o in _rows(b, 0):
        try:
            (key_id,) = struct.unpack_from("<I", b, o + 0x20)
            (label_id,) = struct.unpack_from("<I", b, o + 0x28)
            (bpm100, genre_id, album_id, artist_id, tid) = struct.unpack_from("<5I", b, o + 0x38)
            (dur,) = struct.unpack_from("<H", b, o + 0x54)
            rating = b[o + 0x59]
            s = struct.unpack_from("<21H", b, o + 0x5e)
            tracks[tid] = {"artist": artists.get(artist_id, ""), "title": _dstr(b, o + s[17]).strip(),
                           "album": albums.get(album_id, ""), "label": labels.get(label_id, ""),
                           "genre": genres.get(genre_id, ""), "key": keys.get(key_id, ""),
                           "bpm": round(bpm100 / 100, 2) if bpm100 else None, "length": dur or None,
                           "stars": rating if rating <= 5 else None, "path": _dstr(b, o + s[20])}
        except (struct.error, IndexError):
            pass
    hist = {}
    for o in _rows(b, 11):
        pid = struct.unpack_from("<I", b, o)[0]
        hist[pid] = {"name": _dstr(b, o + 4).strip(), "items": []}
    for o in _rows(b, 12):
        tid, pid, idx = struct.unpack_from("<III", b, o)
        hist.setdefault(pid, {"name": f"HISTORY {pid:03d}", "items": []})["items"].append((idx, tid))
    for h in hist.values():
        h["items"] = [tid for _, tid in sorted(h["items"])]
    return {"tracks": tracks, "history": hist}


# ---------------------------------------------------------------- wav length
def wav_secs(path):
    """Length of a WAV (RIFF, RF64/BW64) from its header, without reading the audio."""
    try:
        with open(path, "rb") as f:
            head = f.read(12)
            if len(head) < 12 or head[8:12] != b"WAVE":
                return None
            rf64 = head[:4] in (b"RF64", b"BW64")
            big_data, rate = None, None
            while True:
                ch = f.read(8)
                if len(ch) < 8:
                    return None
                cid, size = ch[:4], struct.unpack("<I", ch[4:])[0]
                if cid == b"ds64":
                    d = f.read(size)
                    big_data = struct.unpack_from("<Q", d, 8)[0]
                    size = 0
                elif cid == b"fmt ":
                    d = f.read(size)
                    rate = struct.unpack_from("<I", d, 8)[0]
                    size = 0
                elif cid == b"data":
                    n, there = size, os.path.getsize(path) - f.tell()
                    if rf64 and size == 0xFFFFFFFF and big_data:
                        n = big_data
                    elif size == 0xFFFFFFFF or not size and there > 1e6:      # the recorder never wrote the size (battery, card pulled)
                        n = there
                    elif there - size >= 2 ** 32 - 1e6:                       # longer than the 4 GB the header can say
                        n = size + round((there - size) / 2 ** 32) * 2 ** 32
                    return round(n / rate, 1) if rate else None
                f.seek(size + (size & 1), 1)
    except (OSError, struct.error):
        return None


def open_audio(path):
    """av.open, but a WAV whose header says much less than the file holds is read to its end."""
    import av
    opt = {}
    if str(path).lower().endswith(".wav"):
        secs = wav_secs(path)
        try:
            with av.open(str(path)) as c:
                s = c.streams.audio[0]
                if secs and s.duration and secs - float(s.duration * s.time_base) > 5:
                    opt = {"ignore_length": "1"}
        except (av.FFmpegError, IndexError):
            opt = {"ignore_length": "1"}
    return av.open(str(path), options=opt)


# ---------------------------------------------------------------- finding the gear
def roots():
    env = os.environ.get("CB_DEVICE_ROOTS")
    if env:
        return [Path(p) for p in env.split(os.pathsep) if p]
    if sys.platform != "win32":
        return []
    out = []
    try:
        import ctypes
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        letters = [c for i, c in enumerate(string.ascii_uppercase) if mask >> i & 1]
    except Exception:
        letters = list(string.ascii_uppercase)
    for c in letters:
        if c in "AB":
            continue
        out.append(Path(f"{c}:\\"))
    return out


def label(root):
    if sys.platform != "win32":
        return ""
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(261)
        ok = ctypes.windll.kernel32.GetVolumeInformationW(str(root), buf, 261, None, None, None, None, 0)
        return buf.value if ok else ""
    except Exception:
        return ""


def _ci(p, *parts):
    """Path join that also works on case-sensitive file systems (tests)."""
    for part in parts:
        q = p / part
        if not q.exists() and p.is_dir():
            try:
                q = next((c for c in p.iterdir() if c.name.lower() == part.lower()), q)
            except OSError:
                pass
        p = q
    return p


_CACHE = {}


def stick(root):
    pdb = _ci(root, "PIONEER", "rekordbox", "export.pdb")
    if not pdb.is_file():
        return None
    st = pdb.stat()
    k = (str(pdb), st.st_mtime, st.st_size)
    if k not in _CACHE:
        _CACHE[k] = read_pdb(pdb)
    return {"root": str(root), "pdb": str(pdb), "label": label(root), "db": _CACHE[k]}


def history_list(s):
    out = []
    for pid, h in sorted(s["db"]["history"].items()):
        tr = [s["db"]["tracks"].get(t, {}) for t in h["items"]]
        out.append({"id": pid, "name": h["name"], "n": len(tr),
                    "total": round(sum(t.get("length") or 0 for t in tr)),
                    "first": " - ".join(x for x in (tr[0].get("artist"), tr[0].get("title")) if x) if tr else "",
                    "unrated": sum(1 for t in tr if not t.get("stars"))})
    return out


def history_tracks(s, pid):
    h = s["db"]["history"].get(pid)
    if not h:
        return []
    out = []
    for i, tid in enumerate(h["items"]):
        t = dict(s["db"]["tracks"].get(tid, {"artist": "", "title": f"track {tid}"}))
        p = t.get("path") or ""
        t["file"] = str(Path(s["root"]) / p.lstrip("/\\")) if p else ""
        t["n"] = i + 1
        t["stick"] = s["root"]
        out.append(t)
    return out


def recorder(root):
    takes = []
    for mode in ("MULTI", "STEREO"):
        top = _ci(root, mode)
        if not top.is_dir():
            continue
        try:
            folders = [d for d in top.iterdir() if d.is_dir() and d.name.upper().startswith("FOLDER")]
        except OSError:
            continue
        for fd in folders:
            try:
                items = list(fd.iterdir())
            except OSError:
                continue
            # MULTI: one ZOOMnnnn folder per take; STEREO: ZOOMnnnn*.WAV files straight in the folder
            cands = []
            for it in items:
                m = re.match(r"ZOOM(\d+)", it.name, re.I)
                if not m:
                    continue
                if it.is_dir():
                    wavs = [w for w in it.iterdir() if w.suffix.lower() == ".wav"]
                    # the stereo mix; a long night is split into numbered parts (…_0001.wav) in the same folder
                    picks = next((p for rx in (r"_TrLR[^a-z]*\.wav$", r"_LR[^a-z]*\.wav$")
                                  if (p := sorted((w for w in wavs if re.search(rx, w.name, re.I)), key=lambda w: w.stem.lower()))), None) or \
                        sorted((w for w in wavs if not re.search(r"_Tr\d", w.name, re.I)), key=lambda w: w.stem.lower())   # renamed by hand
                    for k, w in enumerate(picks):
                        cands.append((int(m.group(1)), it.name + (f" part {k + 1}" if k else ""), w))
                elif it.suffix.lower() == ".wav" and not re.search(r"_Tr\d", it.name, re.I):
                    cands.append((int(m.group(1)), it.stem, it))
            for num, name, w in cands:
                try:
                    size = w.stat().st_size
                except OSError:
                    continue
                secs = wav_secs(w)
                try:
                    st = w.stat()
                    # start of the recording by the H6 clock: creation time on Windows, else end minus length
                    began = st.st_ctime if sys.platform == "win32" else st.st_mtime - (secs or 0)
                except OSError:
                    began = None
                takes.append({"id": str(w), "num": num, "name": name, "file": w.name, "mode": mode.lower(), "folder": fd.name,
                              "wav": str(w), "bytes": size, "secs": secs, "clock": began})
    # anything else that is long enough to be a set is named, so a recording never goes missing without a word
    known, other = {t["wav"] for t in takes}, []
    for mode in ("MULTI", "STEREO"):
        top = _ci(root, mode)
        for w in (top.rglob("*") if top.is_dir() else ()):
            try:
                if w.suffix.lower() == ".wav" and str(w) not in known and w.stat().st_size > 1e8:
                    if not (re.search(r"_Tr\d", w.name, re.I) and any(Path(k).parent == w.parent for k in known)):      # the inputs next to a stereo mix
                        other.append({"file": str(w.relative_to(root)), "gb": round(w.stat().st_size / 1e9, 1)})
            except OSError:
                continue
    if not takes and not other:
        return None
    takes.sort(key=lambda t: (t["folder"], t["num"]), reverse=True)
    return {"root": str(root), "label": label(root), "takes": takes, "other": other}


def scan():
    sticks, recs = [], []
    for r in roots():
        try:
            if not r.exists():
                continue
        except OSError:
            continue
        try:
            s = stick(r)
        except Exception as ex:  # a damaged stick must not stop the rest
            s = {"root": str(r), "error": str(ex)}
        if s:
            sticks.append(s)
        try:
            c = recorder(r)
        except Exception as ex:
            c = {"root": str(r), "error": str(ex), "takes": []}
        if c:
            recs.append(c)
    return sticks, recs


# ---------------------------------------------------------------- set name + tracklist file
def nice_len(secs):
    if not secs:
        return ""
    h = round(secs / 1800) / 2
    if h < 0.5:
        return f"{round(secs / 60)} min"
    return f"{h:g}h"


def bpm_range(tracks):
    b = sorted(t["bpm"] for t in tracks if t.get("bpm"))
    if not b:
        return ""
    lo, hi = b[max(0, len(b) // 20)], b[min(len(b) - 1, len(b) - 1 - len(b) // 20)]   # ignore odd outliers
    lo, hi = int(round(lo / 5) * 5), int(round(hi / 5) * 5)
    return f"{lo} BPM" if lo == hi else f"{lo}-{hi}"


def csv_text(tracks):
    import csv
    import io
    f = io.StringIO()
    w = csv.writer(f)
    heard = any(t.get("heard_at") is not None for t in tracks)
    hms = lambda h: f"{int(h) // 3600}:{int(h) % 3600 // 60:02d}:{int(h) % 60:02d}" if h is not None else ""
    w.writerow(["#", "Track Title", "Artist", "Album", "Label", "Genre", "BPM", "Key", "Time", "Rating"] + (["Start In Set", "Heard To In Set"] if heard else []))
    for t in tracks:
        L = t.get("length") or 0
        h = t.get("heard_at")
        w.writerow([t["n"], t.get("title", ""), t.get("artist", ""), t.get("album", ""), t.get("label", ""),
                    t.get("genre", ""), t.get("bpm") or "", t.get("key", ""),
                    f"{L // 60}:{L % 60:02d}" if L else "", t.get("stars") or 0]
                   + ([hms(h), hms(t.get("heard_to"))] if heard else []))
    return f.getvalue()


STYLES = ["techno", "breaks", "dub", "bass", "jungle", "d&b", "drum & bass", "garage", "house", "ambient", "idm", "electro",
          "dubstep", "grime", "footwork", "trance", "tribal", "minimal", "disco", "acid", "hardcore", "downtempo", "reggae"]


def style_words(tracks, most=3):
    """What the set was, from the tracks' genre tags, in the owner's naming style ("techno, breaks, dub")."""
    from collections import Counter
    c = Counter()
    for t in tracks:
        g = (t.get("genre") or "").lower()
        hit = {s for s in STYLES if re.search(r"(?<![a-z])" + re.escape(s) + r"(?![a-z])", g)}
        if "drum & bass" in hit:
            hit = (hit - {"drum & bass"}) | {"d&b"}
        c.update(hit)
    n = max(1, len(tracks))
    return ", ".join(s for s, k in c.most_common(most) if k / n >= 0.15)


def arc_word(tracks):
    """'ramp up' / 'wind down' when the tempo clearly climbs or drops over the set (track BPMs in play order)."""
    b = [t["bpm"] for t in tracks if t.get("bpm")]
    if len(b) < 8:
        return ""
    q = max(2, len(b) // 4)
    a, z = sorted(b[:q])[q // 2], sorted(b[-q:])[q // 2]
    return "ramp up" if z - a >= 8 else ("wind down" if a - z >= 8 else "")


# ---------------------------------------------------------------- which history belongs to which recording
# The XDJ keeps no times, but it numbers its histories in play order, and the recorder numbers its takes in
# order too. So recordings and histories line up as two chains: walk both from old to new and pick the pairing
# whose lengths fit best. Takes less than 6 h apart are one session (one history can span several takes).
# A second stick (e.g. the "to rate" stick) can add its own history to the same session.

SESSION_GAP = 6 * 3600


def sessions(takes):
    """Takes (with clock + secs) -> list of sessions [{"takes": [...], "secs": n}], oldest first."""
    ts = sorted((t for t in takes if t.get("clock")), key=lambda t: t["clock"])
    out = []
    for t in ts:
        if out and t["clock"] - out[-1]["end"] < SESSION_GAP:
            out[-1]["takes"].append(t)
            out[-1]["secs"] += t.get("secs") or 0
            out[-1]["end"] = t["clock"] + (t.get("secs") or 0)
        else:
            out.append({"takes": [t], "secs": t.get("secs") or 0, "start": t["clock"], "end": t["clock"] + (t.get("secs") or 0)})
    return out


def _fit(total, secs):
    """1.0 = the history's tracks fill the recording well; 0 = can't be this recording."""
    import math
    if not secs or total <= 0:
        return 0.0
    r = total / secs
    if 0.85 <= r <= 1.6:      # tracks are rarely played to their very end
        return 1.0
    x = math.log(r / 0.85) if r < 0.85 else math.log(r / 1.6)
    return max(0.0, 1.0 - abs(x) / 1.0)


def chain_match(takes, sticks, fixed=None):
    """sticks: [(root, history_list)] in any order (at most 2 are matched jointly, more are ignored).
    fixed: {take_id: [(root, hid), ...]} pairings already known (brought in). Returns
    {take_id: [{"root", "id", "sure"}]}: the histories that most likely belong to each take's session.
    sure is False when the same history fits other recordings about as well."""
    fixed = fixed or {}
    ses = sessions(takes)
    sts = [(root, [h for h in hl if h.get("n")]) for root, hl in sticks][:2]
    while len(sts) < 2:
        sts.append(("", []))
    (ra, A), (rb, B) = sts
    WIN = 14   # how far ahead a history may be (histories that were never recorded are skipped)
    known = []
    for s in ses:
        k = set()
        for t in s["takes"]:
            k |= set(map(tuple, fixed.get(t["id"], [])))
        known.append(k)

    def score(i, a, b):
        s = ses[i]
        picks = [(ra, A[a])] if a is not None else []
        if b is not None:
            picks.append((rb, B[b]))
        have = set((r, h["id"]) for r, h in picks)
        bonus = 0.0
        if known[i]:
            if not known[i] <= have:
                return None
            bonus = 3.0
        if not picks:
            return 0.0
        # small add-on histories (a few tracks from the other stick) don't count for the length fit, so they
        # can't pull a night towards them; on a tie they go to the newest night that can take them
        tot = sum(h["total"] for _, h in picks if h["n"] >= 5)
        f = _fit(tot, s["secs"])
        if f <= 0 and not known[i]:
            return None
        big = sum(1 for _, h in picks if h["n"] >= 5)
        if not big:
            return None   # a session needs at least one real history; small ones only join another
        return bonus + f + 0.35 * len(picks) - (0.25 if len(picks) > 1 else 0)

    from functools import lru_cache
    import sys as _s
    _s.setrecursionlimit(10000)

    SKIP = 0.12   # a history between two matched ones that no recording got (played without recording)

    @lru_cache(maxsize=None)
    def best(i, pa, pb):
        """Sessions i..0 (newest first), histories below pa / pb still free."""
        if i < 0:
            return (0.0, ())
        # (None = no pairing possible from here, e.g. a known pairing can't be reached)
        res = None
        # histories before None: on a tie the newer night keeps the history
        oa = list(range(pa - 1, max(-1, pa - 1 - WIN), -1)) + [None]
        ob = list(range(pb - 1, max(-1, pb - 1 - WIN), -1)) + [None]
        for a in oa:
            for b in ob:
                sc = score(i, a, b)
                if sc is None:
                    continue
                sk = (pa - 1 - a if a is not None else 0) + (pb - 1 - b if b is not None else 0)
                rest = best(i - 1, a if a is not None else pa, b if b is not None else pb)
                if rest is None:
                    continue
                tot = sc - SKIP * sk + rest[0]
                if res is None or tot > res[0] + 1e-9:
                    res = (tot, rest[1] + ((a, b),))
        return res

    got = best(len(ses) - 1, len(A), len(B))
    if got is None:
        return {}
    total, path = got
    out = {}
    for i, (a, b) in enumerate(path):
        picks = []
        for root, L, x in ((ra, A, a), (rb, B, b)):
            if x is None:
                continue
            h = L[x]
            # sure = no other session fits this history nearly as well
            others = [_fit(h["total"], ses[j]["secs"]) for j in range(len(ses)) if j != i]
            mine = _fit(h["total"], ses[i]["secs"])
            sure = (root, h["id"]) in known[i] or (h["n"] >= 5 and all(o < mine - 0.3 for o in others[max(0, i - 2):i + 2]))
            picks.append({"root": root, "id": h["id"], "sure": sure, "n": h["n"]})
        for t in ses[i]["takes"]:
            out[t["id"]] = picks
    return out


def merge_tracks(main, extra):
    """Tracks from a second stick go in where their BPM fits the main list (their real position is unknown)."""
    out = [dict(t) for t in main]
    for e in extra:
        e = dict(e, placed="bpm")
        b = e.get("bpm") or 0
        pos = len(out)
        if b:
            diffs = [abs((t.get("bpm") or 0) - b) for t in out]
            if diffs:
                k = min(range(len(diffs)), key=lambda i: diffs[i])
                pos = k + 1
        out.insert(pos, e)
    for i, t in enumerate(out):
        t["n"] = i + 1
    return out
