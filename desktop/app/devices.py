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
                    n = big_data if (rf64 and size == 0xFFFFFFFF and big_data) else size
                    if size == 0xFFFFFFFF and not big_data:
                        n = os.path.getsize(path) - f.tell()
                    return round(n / rate, 1) if rate else None
                f.seek(size + (size & 1), 1)
    except (OSError, struct.error):
        return None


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
                    pick = next((w for w in wavs if re.search(r"_TrLR\.wav$", w.name, re.I)), None) or \
                        next((w for w in wavs if re.search(r"_LR\.wav$", w.name, re.I)), None) or \
                        next((w for w in wavs if not re.search(r"_Tr\d+\.wav$", w.name, re.I)), None)   # renamed by hand
                    if pick:
                        cands.append((int(m.group(1)), it.name, pick))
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
    if not takes:
        return None
    takes.sort(key=lambda t: (t["folder"], t["num"]), reverse=True)
    return {"root": str(root), "label": label(root), "takes": takes}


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


def m3u8(tracks):
    lines = ["#EXTM3U"]
    for t in tracks:
        who = " - ".join(x for x in (t.get("artist"), t.get("title")) if x)
        lines.append(f"#EXTINF:{int(t.get('length') or -1)},{who}")
        lines.append(t.get("file") or who)
    return "\r\n".join(lines) + "\r\n"


def csv_text(tracks):
    import csv
    import io
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(["#", "Track Title", "Artist", "Album", "Label", "Genre", "BPM", "Key", "Time", "Rating"])
    for t in tracks:
        L = t.get("length") or 0
        w.writerow([t["n"], t.get("title", ""), t.get("artist", ""), t.get("album", ""), t.get("label", ""),
                    t.get("genre", ""), t.get("bpm") or "", t.get("key", ""),
                    f"{L // 60}:{L % 60:02d}" if L else "", t.get("stars") or 0])
    return f.getvalue()


STYLES = ["techno", "breaks", "dub", "bass", "jungle", "d&b", "drum & bass", "garage", "house", "ambient", "idm", "electro",
          "dubstep", "grime", "footwork", "trance", "tribal", "minimal", "disco", "acid", "hardcore", "downtempo", "reggae"]


def style_words(tracks, most=3):
    """What the set was, from the tracks' genre tags, in KP's naming style ("techno, breaks, dub")."""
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
