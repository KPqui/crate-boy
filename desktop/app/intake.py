"""
Crate Boy INTAKE: new albums (FLAC / WAV / AIFF / MP3) from a drop folder into KP's two mirrored trees.

    drop folder/<album folder>/...   ->  FLAC root/<genre folder>/<album folder>/   (lossless master, genre tagged)
                                      ->  MP3 root/<genre folder>/<album folder>/    (320 kbps CBR, same tags + cover)

Safety rules (KP: "no errors, nothing mangled, nothing lost"):
- The original album in the drop folder is never changed. Everything happens on copies.
- Every copied file is checked (same size + same SHA-1). Every MP3 is decoded completely and its length
  compared with the source; tags are read back.
- Only when every file of the album passed is the original moved to <drop folder>/_done/ (never deleted).
- If anything fails, the half-made copies are removed again and the original stays where it was.
- Every finished album is written to intake_log.jsonl, so it can be undone (UNDO puts it back exactly).
Everything runs locally. Nothing is uploaded anywhere.
"""
import collections
import hashlib
import json
import re
import shutil
import time
import urllib.parse
from pathlib import Path

LOSSLESS = {".flac", ".wav", ".aif", ".aiff"}
AUDIO = LOSSLESS | {".mp3"}
COVER_NAMES = ("cover", "folder", "front", "artwork")
BAD = re.compile(r'[<>:"/\\|?*]')
DISC = re.compile(r"(?i)^(cd|disc|disk|side)\s*[\dA-D]+\b")


def _norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (s or "").lower())).strip()


def safe_name(s):
    s = BAD.sub("-", s or "").strip(" .")
    return s or "Untitled"


# ---------------------------------------------------------------- reading
def read_tags(p):
    """{artist, albumartist, album, title, genre, tracknumber, date} from any audio file (best effort)."""
    import mutagen
    out = {}
    try:
        f = mutagen.File(str(p), easy=True)
        if f is not None and f.tags:
            for k in ("artist", "albumartist", "album", "title", "genre", "tracknumber", "discnumber", "date",
                      "organization", "label"):
                v = f.tags.get(k)
                if v:
                    out[k] = str(v[0]) if isinstance(v, list) else str(v)
        if f is not None and getattr(f, "info", None):
            out["_length"] = float(getattr(f.info, "length", 0) or 0)
    except Exception:
        pass
    return out


_SCAN_CACHE = {}


def album_dirs(drop):
    """Every folder that directly holds audio files is one album, however deep it sits
    (e.g. Backlog/2019/Artist - Album). Folders starting with _ or . are skipped (_done)."""
    drop = Path(drop)
    out = []
    for d in [drop] + sorted(p for p in drop.rglob("*") if p.is_dir()):
        if DISC.match(d.name):                 # CD1 / Disc 2: part of the album folder above it
            if d.parent != drop and d.parent not in out:
                out.append(d.parent)
            continue
        rel = d.relative_to(drop).parts
        if any(x.startswith(("_", ".")) for x in rel) or d == drop:
            continue
        try:
            if d not in out and any(f.is_file() and f.suffix.lower() in AUDIO for f in d.iterdir()):
                out.append(d)
        except OSError:
            continue
    return out


def scan(drop):
    """Album folders waiting in the drop folder. Tags are read once per folder and cached."""
    drop = Path(drop)
    albums = []
    if not drop.is_dir():
        return albums
    for d in album_dirs(drop):
        try:
            sig = (str(d), d.stat().st_mtime)
        except OSError:
            continue
        if sig in _SCAN_CACHE:
            albums.append(_SCAN_CACHE[sig])
            continue
        files = sorted(f for f in d.rglob("*") if f.is_file() and f.suffix.lower() in AUDIO
                       and all(DISC.match(p.name) for p in f.relative_to(d).parents if str(p) != "."))
        tags = [read_tags(f) for f in files[:12]]
        first = lambda k: collections.Counter(t[k] for t in tags if t.get(k)).most_common(1)[0][0] \
            if any(t.get(k) for t in tags) else ""
        a = {"folder": d.name, "rel": str(d.relative_to(drop)), "path": str(d), "files": len(files),
             "kinds": sorted({f.suffix.lower().lstrip(".") for f in files}),
             "artist": first("albumartist") or first("artist") or d.name.split(" - ")[0],
             "album": first("album") or d.name, "file_genre": first("genre"),
             "size_mb": round(sum(f.stat().st_size for f in files) / 1e6)}
        _SCAN_CACHE[sig] = a
        albums.append(a)
    return albums


# ---------------------------------------------------------------- what KP's genres look like (learned from his own library)
def learn(lib, mp3_root):
    """From the Rekordbox collection: genre word -> genre folder it usually lives in, artist -> genres and folder.
    Uses only the collection export already on this PC."""
    word_folder = collections.defaultdict(collections.Counter)
    artist = collections.defaultdict(lambda: {"genre": collections.Counter(), "folder": collections.Counter()})
    words = collections.Counter()
    root = str(mp3_root or "").replace("\\", "/").rstrip("/").lower()
    if lib is None:
        return {"word_folder": {}, "artist": {}, "words": []}
    for t in lib.tracks:
        loc = urllib.parse.unquote(t.get("Location") or "").replace("file://localhost/", "").replace("\\", "/")
        folder = ""
        if root and loc.lower().startswith(root + "/"):
            folder = loc[len(root) + 1:].split("/")[0]
        gs = [g.strip() for g in (t.get("Genre") or "").split(",") if g.strip()]
        for g in gs:
            words[g] += 1
        if gs and folder:
            word_folder[gs[0]][folder] += 1
        a = _norm(t.get("Artist"))
        if a:
            if gs:
                artist[a]["genre"][", ".join(gs[:3])] += 1
            if folder:
                artist[a]["folder"][folder] += 1
    return {"word_folder": {w: c.most_common(1)[0][0] for w, c in word_folder.items()},
            "artist": {a: {"genre": v["genre"].most_common(1)[0][0] if v["genre"] else "",
                           "folder": v["folder"].most_common(1)[0][0] if v["folder"] else ""}
                       for a, v in artist.items()},
            "words": [w for w, n in words.most_common(60) if n >= 5]}


def suggest(album, learned, folders):
    """A starting point only. KP confirms or changes it before anything is filed."""
    genre, folder, why = "", "", ""
    for a in [album["artist"]] + re.split(r"\s*(?:,|&| x | and | feat\.? )\s*", album["artist"]):
        hit = learned["artist"].get(_norm(a))
        if hit and (hit["genre"] or hit["folder"]):
            genre, folder, why = hit["genre"], hit["folder"], f"like your other {a} tracks"
            break
    if not genre and album.get("file_genre"):
        genre, why = album["file_genre"], "from the file's own tag"
    if genre and not folder:
        folder = folder_for(genre, learned, folders)
    return {"genre": genre, "folder": folder if folder in folders else "", "why": why}


def folder_for(genre, learned, folders):
    first = (genre or "").split(",")[0].strip()
    f = learned["word_folder"].get(first, "")
    if f in folders:
        return f
    nf = _norm(first)
    for f in folders:                      # "Soft Breaks" -> "Soft Breaks"; "Dub" -> "Dub, Soft Bass, Reggae"
        if nf and nf in [_norm(x) for x in f.split(",")]:
            return f
    for f in folders:
        if nf and nf in _norm(f):
            return f
    return ""


def genre_folders(*roots):
    seen = []
    for r in roots:
        r = Path(r) if r else None
        if r and r.is_dir():
            for d in sorted(r.iterdir()):
                if d.is_dir() and not d.name.startswith((".", "_", "$")) and d.name not in seen:
                    seen.append(d.name)
    return seen


# ---------------------------------------------------------------- doing it
def sha1(p):
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def find_cover(src_dir, audio_files):
    for f in sorted(Path(src_dir).rglob("*")):
        if f.suffix.lower() in (".jpg", ".jpeg", ".png") and any(n in f.stem.lower() for n in COVER_NAMES):
            return f.read_bytes(), ("image/png" if f.suffix.lower() == ".png" else "image/jpeg")
    for a in audio_files:                   # embedded FLAC picture
        if a.suffix.lower() == ".flac":
            try:
                from mutagen.flac import FLAC
                pics = FLAC(str(a)).pictures
                if pics:
                    return pics[0].data, pics[0].mime or "image/jpeg"
            except Exception:
                pass
    for f in sorted(Path(src_dir).rglob("*")):
        if f.suffix.lower() in (".jpg", ".jpeg", ".png"):
            return f.read_bytes(), ("image/png" if f.suffix.lower() == ".png" else "image/jpeg")
    return None, None


def set_genre(p, genre):
    """Genre into a lossless/MP3 copy; returns the value read back."""
    import mutagen
    f = mutagen.File(str(p), easy=True)
    if f is None:
        return None
    if f.tags is None:
        f.add_tags()
    f.tags["genre"] = genre
    f.save()
    g = mutagen.File(str(p), easy=True).tags.get("genre")
    return g[0] if g else None


def encode_mp3(src, dst):
    """Any audio -> MP3 320 kbps CBR, 44.1/48 kHz kept, stereo. Uses PyAV (ffmpeg + LAME)."""
    import av
    with av.open(str(src)) as inp:
        ins = inp.streams.audio[0]
        rate = ins.rate if ins.rate in (32000, 44100, 48000) else 44100
        with av.open(str(dst), "w", format="mp3") as out:
            st = out.add_stream("libmp3lame", rate=rate)
            st.bit_rate = 320000
            st.layout = "stereo"
            st.codec_context.options = {"b": "320k", "abr": "0"}
            rs = av.AudioResampler(format="s16p", layout="stereo", rate=rate)
            for frame in inp.decode(ins):
                frame.pts = None
                for f in rs.resample(frame):
                    for pkt in st.encode(f):
                        out.mux(pkt)
            for f in rs.resample(None):
                for pkt in st.encode(f):
                    out.mux(pkt)
            for pkt in st.encode(None):
                out.mux(pkt)


def decoded_seconds(p):
    """Decode the whole file (catches broken files) and return its true length."""
    import av
    n = 0
    rate = 1
    with av.open(str(p)) as c:
        s = c.streams.audio[0]
        for fr in c.decode(s):
            n += fr.samples
            rate = fr.sample_rate or rate
    return n / rate


def tag_mp3(dst, src_tags, genre, cover):
    from mutagen.easyid3 import EasyID3
    from mutagen.id3 import ID3, APIC, ID3NoHeaderError
    try:
        t = EasyID3(str(dst))
    except ID3NoHeaderError:
        ID3().save(str(dst))
        t = EasyID3(str(dst))
    for k in ("artist", "albumartist", "album", "title", "tracknumber", "discnumber", "date", "organization"):
        if src_tags.get(k):
            t[k] = src_tags[k]
    t["genre"] = genre
    t.save(v2_version=3)                    # ID3v2.3: what Pioneer players read best
    if cover[0]:
        i = ID3(str(dst))
        i.add(APIC(encoding=3, mime=cover[1], type=3, desc="Cover", data=cover[0]))
        i.save(v2_version=3)
    g = EasyID3(str(dst)).get("genre")
    return g[0] if g else None


def plan(album_path, folder, flac_root, mp3_root):
    src = Path(album_path)
    name = safe_name(src.name)
    return {"src": str(src), "flac_dst": str(Path(flac_root) / folder / name),
            "mp3_dst": str(Path(mp3_root) / folder / name), "name": name}


def run_album(album_path, genre, folder, flac_root, mp3_root, drop, log_path, progress=lambda *a: None):
    """Do one album. Returns {"ok": bool, "error": str, "files": n, ...}. Never touches the original until all passed."""
    pl = plan(album_path, folder, flac_root, mp3_root)
    src, fdst, mdst = Path(pl["src"]), Path(pl["flac_dst"]), Path(pl["mp3_dst"])
    if not src.is_dir():
        return {"ok": False, "error": f"Album folder is gone: {src}"}
    for d in (fdst, mdst):
        if d.exists():
            return {"ok": False, "error": f"Already exists, nothing done: {d}"}
    subalbums = {d for d in album_dirs(src) if d != src}           # a folder inside that is an album of its own stays out
    files = sorted(f for f in src.rglob("*") if f.is_file() and not any(p in subalbums for p in f.parents))
    audio = [f for f in files if f.suffix.lower() in AUDIO]
    cover = find_cover(src, audio)
    made = []
    try:
        # 1. lossless master copy (every file, incl. artwork, booklets), checked byte for byte
        for i, f in enumerate(files):
            progress(f"copy {i + 1}/{len(files)}", f.name)
            to = fdst / f.relative_to(src)
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, to)
            made.append(to)
            if to.stat().st_size != f.stat().st_size or sha1(to) != sha1(f):
                raise RuntimeError(f"Copy check failed: {f.name}")
        # 2. genre into the master copies (MP3 sources are copied to the MP3 tree untouched below)
        for f in audio:
            if f.suffix.lower() in LOSSLESS:
                got = set_genre(fdst / f.relative_to(src), genre)
                if f.suffix.lower() == ".flac" and got != genre:
                    raise RuntimeError(f"Genre tag didn't stick: {f.name}")
        # 3. MP3 mirror, 320 CBR, tags + cover, every file decoded completely and compared
        for i, f in enumerate(audio):
            progress(f"mp3 {i + 1}/{len(audio)}", f.name)
            to = (mdst / f.relative_to(src)).with_suffix(".mp3")
            to.parent.mkdir(parents=True, exist_ok=True)
            if f.suffix.lower() == ".mp3":
                shutil.copy2(f, to)
                made.append(to)
                set_genre(to, genre)
            else:
                encode_mp3(f, to)
                made.append(to)
                if tag_mp3(to, read_tags(f), genre, cover) != genre:
                    raise RuntimeError(f"MP3 tags didn't stick: {to.name}")
            a, b = decoded_seconds(f), decoded_seconds(to)
            if abs(a - b) > 0.5:
                raise RuntimeError(f"Length differs after converting {f.name}: {a:.1f}s vs {b:.1f}s")
        if cover[0]:
            cf = mdst / ("cover.png" if cover[1] == "image/png" else "cover.jpg")
            if not cf.exists():
                cf.write_bytes(cover[0])
                made.append(cf)
    except Exception as ex:
        for d in (fdst, mdst):              # remove only what this run made; the original is untouched
            if d.exists():
                shutil.rmtree(d, ignore_errors=True)
        return {"ok": False, "error": str(ex)}
    # 4. all passed: park the original in _done (never deleted), log it for undo
    done = Path(drop) / "_done" / src.name
    done.parent.mkdir(parents=True, exist_ok=True)
    if done.exists():
        done = done.with_name(done.name + time.strftime(" %Y%m%d-%H%M%S"))
    shutil.move(str(src), str(done))
    entry = {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "src": str(src), "done": str(done), "flac": str(fdst),
             "mp3": str(mdst), "genre": genre, "folder": folder, "files": len(audio)}
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return {"ok": True, "files": len(audio), **entry}


def undo(entry):
    """Put an album back exactly: copies removed, original back in the drop folder."""
    for d in (entry["flac"], entry["mp3"]):
        if Path(d).exists():
            shutil.rmtree(d)
    if Path(entry["done"]).exists() and not Path(entry["src"]).exists():
        Path(entry["src"]).parent.mkdir(parents=True, exist_ok=True)
        shutil.move(entry["done"], entry["src"])
    return True
