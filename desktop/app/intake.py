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
import unicodedata
import urllib.parse
from pathlib import Path

import quality as Q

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
                      "organization", "label") + EXTRA_TAGS:
                v = f.tags.get(k)
                if v:
                    # several artists in one tag (FLAC/Vorbis lists) stay together, never cut to the first one
                    vals = [str(x) for x in v if str(x).strip()] if isinstance(v, list) else [str(v)]
                    if vals:
                        out[k] = ", ".join(dict.fromkeys(vals)) if k in ("artist", "albumartist", "composer", "lyricist", "arranger") else vals[0]
        cm = read_comment(p)
        if cm:
            out["comment"] = cm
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


def scan(drop, skip=lambda d: False, limit=40):
    """Album folders waiting in the drop folder. Tags are read once per folder and cached."""
    drop = Path(drop)
    albums = []
    if not drop.is_dir():
        return albums
    for d in album_dirs(drop):
        if skip(d):
            continue
        try:
            sig = (str(d), d.stat().st_mtime)
        except OSError:
            continue
        if sig in _SCAN_CACHE:
            albums.append(_SCAN_CACHE[sig])
            continue
        files = sorted(f for f in d.rglob("*") if f.is_file() and f.suffix.lower() in AUDIO
                       and all(DISC.match(p.name) for p in f.relative_to(d).parents if str(p) != "."))
        tags = [read_tags(f) for f in files[:limit]]
        try:                                   # when it came into NEW MUSIC (folder created) and how old the files are
            st = d.stat()
            created = min(st.st_ctime, st.st_mtime) if hasattr(st, "st_ctime") else st.st_mtime
            ft = sorted(f.stat().st_mtime for f in files)
            fdate = ft[len(ft) // 2] if ft else created
        except OSError:
            created = fdate = 0
        first = lambda k: collections.Counter(t[k] for t in tags if t.get(k)).most_common(1)[0][0] \
            if any(t.get(k) for t in tags) else ""
        a = {"folder": d.name, "rel": str(d.relative_to(drop)), "path": str(d), "files": len(files),
             "kinds": sorted({f.suffix.lower().lstrip(".") for f in files}),
             "artist": first("albumartist") or (
                 "Various Artists" if len({_norm(t.get("artist")) for t in tags if t.get("artist")}) > 2
                 or re.match(r"(?i)^\W*(va|v\.a\.?|various)\b", d.name) else
                 first("artist") or d.name.split(" - ")[0]),
             "album": first("album") or d.name, "file_genre": first("genre"),
             "size_mb": round(sum(f.stat().st_size for f in files) / 1e6),
             "tracks": [(t.get("artist") or t.get("albumartist") or "", t.get("title") or "") for t in tags if t.get("title")],
             "keys": [track_key(t.get("artist") or t.get("albumartist"), t.get("title") or _from_filename(f.stem, t.get("artist") or ""),
                                t.get("_length")) for f, t in zip(files, tags)],
             "added": time.strftime("%Y-%m-%d", time.localtime(created)) if created else "",
             "filedate": time.strftime("%Y-%m-%d", time.localtime(fdate)) if fdate else ""}
        _SCAN_CACHE[sig] = a
        albums.append(a)
    return albums


# ---------------------------------------------------------------- doubles: is this music already here?
SAME = re.compile(r"[(\[]\s*(original( mix| version)?|(\d{4} )?(digital )?remaster(ed)?( \d{4})?)\s*[)\]]|\s-\s*original( mix)?\s*$")
FEAT = re.compile(r"[(\[]?\s*\b(feat|ft|featuring)\b\.?\s[^()\[\]]*[)\]]?")


def track_key(artist, title, secs=0):
    """(title, artists, seconds) in a form that two sources of the same track share. Remix names stay: another
    remix is another track."""
    plain = lambda s: "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c)).lower()
    arts = {_norm(x) for x in re.split(r"\s*(?:[,&;/]| x | vs\.? | feat\.? | ft\.? | featuring | and )\s*", plain(artist))}
    return _norm(FEAT.sub(" ", SAME.sub(" ", plain(title)))), frozenset(arts - {"", "various", "various artists", "va"}), float(secs or 0)


def same_track(a, b):
    """Same title, an artist in common, and about the same length (a radio edit is not the long version).
    With an artist missing on one side the length has to fit exactly."""
    if not a[0] or a[0] != b[0]:
        return False
    if a[2] and b[2] and abs(a[2] - b[2]) > 15:
        return False
    return bool(a[1] & b[1]) or (not (a[1] and b[1]) and bool(a[2] and b[2]) and abs(a[2] - b[2]) <= 2)


TAIL = re.compile(r"\s+(instrumental|acapella|a cappella|extended( mix| version)?|original( mix| version)?|radio edit|club mix|remaster(ed)?)$")
NO_NAME = {"untitled", "intro", "outro", "interlude", "skit"}         # says nothing about which song it is


def song(artist, title):
    """(song name, artists, everything) without what makes it a version: "Night Bus (Other Remix)" -> "night bus".
    The phone page has the same rule (songOf in app.js)."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", title or "") if not unicodedata.combining(c)).lower()
    base = _norm(TAIL.sub("", _norm(re.sub(r"[(\[].*?[)\]]|\s-\s.*$", " ", plain)))) or _norm(plain)
    arts = track_key(artist, "")[1]
    return "" if base in NO_NAME else base, arts, _norm(plain) + " " + " ".join(sorted(arts))


def same_song(a, b):
    """Two versions of one song: same name, and an artist of one is named somewhere in the other (as artist or remixer)."""
    named = lambda x, y: any(len(n) > 2 and f" {n} " in f" {y[2]} " for n in x[1])
    return bool(a[0]) and a[0] == b[0] and (named(a, b) or named(b, a))


def index_tracks(rows):
    """rows: [(key, folder)] -> {title: [(key, folder)]}"""
    idx = collections.defaultdict(list)
    for k, where in rows:
        if k[0]:
            idx[k[0]].append((k, where))
    return idx


def find_doubles(keys, idx, me=""):
    """How many of these tracks are already in idx, and the folder that holds most of them. None if there are none."""
    hits, n = collections.Counter(), 0
    for k in keys:
        folders = {w for other, w in idx.get(k[0], ()) if w != me and same_track(k, other)}
        hits.update(folders)
        n += bool(folders)
    if not n:
        return None
    where = min(hits, key=lambda w: (-hits[w], w))
    return {"n": n, "of": len(keys), "where": where, "strong": n >= 0.6 * len(keys)}


# ---------------------------------------------------------------- what KP's genres look like (learned from his own library)
def learn(lib, mp3_root):
    """From the Rekordbox collection: genre word -> genre folder it usually lives in, artist -> genres and folder.
    Uses only the collection export already on this PC."""
    word_folder = collections.defaultdict(collections.Counter)
    any_folder = collections.defaultdict(collections.Counter)      # every genre word -> folders it shows up in
    folder_love = collections.Counter()                            # 4-5 star tracks per folder = how close to KP
    folder_n = collections.Counter()
    artist = collections.defaultdict(lambda: {"genre": collections.Counter(), "folder": collections.Counter()})
    words = collections.Counter()
    root = str(mp3_root or "").replace("\\", "/").rstrip("/").lower()
    if lib is None:
        return {"word_folder": {}, "artist": {}, "words": [], "all_words": [], "groups": []}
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
        if folder:
            folder_n[folder] += 1
            for g in gs:
                any_folder[g][folder] += 1
            try:
                if int(t.get("Rating") or 0) >= 204:
                    folder_love[folder] += 1
            except ValueError:
                pass
        a = _norm(t.get("Artist"))
        if a:
            if gs:
                artist[a]["genre"][", ".join(gs[:3])] += 1
            if folder:
                artist[a]["folder"][folder] += 1
    return {"word_folder": {w: c.most_common(1)[0][0] for w, c in word_folder.items()},
            "artist": {a: {"genre": v["genre"].most_common(1)[0][0] if v["genre"] else "",
                           "folder": v["folder"].most_common(1)[0][0] if v["folder"] else "",
                           "folders": len(v["folder"]),
                           "share": (v["folder"].most_common(1)[0][1] / sum(v["folder"].values())) if v["folder"] else 0,
                           "n": sum(v["folder"].values()) or sum(v["genre"].values()),
                           "genres": len(v["genre"]),
                           "gshare": (v["genre"].most_common(1)[0][1] / sum(v["genre"].values())) if v["genre"] else 0}
                       for a, v in artist.items()},
            "words": [w for w, n in words.most_common(60) if n >= 5],
            "all_words": [w for w, n in words.items() if n >= 2],
            "groups": _groups(words, any_folder, folder_love, folder_n, word_folder)}


def _groups(words, any_folder, love, n, main_folder=None):
    """Genre buttons grouped by the folder they'd be filed in; folders with the most 4-5 star tracks first."""
    home = collections.defaultdict(list)
    folders = list(n)
    learned = {"word_folder": {w: c.most_common(1)[0][0] for w, c in (main_folder or {}).items()}}
    for w, c in words.most_common():
        if c < 5 or w not in any_folder or not re.search(r"[A-Za-z]{2}", w):
            continue
        f = folder_for(w, learned, folders) or any_folder[w].most_common(1)[0][0]
        home[f].append(w)
    order = sorted(home, key=lambda f: (-love[f], -n[f]))
    return [{"folder": f, "love": love[f], "n": n[f], "words": home[f][:14]} for f in order]


def suggest(album, learned, folders):
    """A starting point only. KP confirms or changes it before anything is filed.
    His own history is used only when that artist clearly lives in one genre folder."""
    genre, folder, why = "", "", ""
    if _norm(album["artist"]) in ("va", "v a", "various", "various artists", "compilation"):
        return {"genre": "", "folder": "", "why": "compilation: no guess, look it up or listen"}
    for a in [album["artist"]] + re.split(r"\s*(?:,|&| x | and | feat\.? )\s*", album["artist"]):
        hit = learned["artist"].get(_norm(a))
        if not hit or not (hit["genre"] or hit["folder"]):
            continue
        if hit.get("folders", 1) > 1 and hit.get("share", 1) < 0.8:
            why = f"your {a} tracks are spread over {hit['folders']} folders, so no guess"
            break
        if not hit.get("folders") and hit.get("genres", 1) > 1 and hit.get("gshare", 1) < 0.6:
            why = f"your {a} tracks have {hit['genres']} different genre mixes, so no guess"
            break
        genre, folder, why = hit["genre"], hit["folder"], f"your other {a} tracks live there"
        break
    if not genre and not why and album.get("file_genre"):
        why = "the file's own tag says " + album["file_genre"]
    if genre and not folder:
        folder = folder_for(genre, learned, folders)
    return {"genre": genre, "folder": folder if folder in folders else "", "why": why}


# descriptor words that mean the same mood as words in folder names (generic, no folder names here)
SYN = {"acid": ["bouncy", "driving"], "playful": ["bouncy", "light"], "fun": ["bouncy", "light"], "groovy": ["bouncy"],
       "housey": ["bouncy", "warm"], "soft": ["light", "warm"], "meditative": ["ambient", "deep", "spacious"],
       "atmospheric": ["ambient", "spacious"], "dark": ["deep"], "harsh": ["hard", "rough"], "agressive": ["angry", "hard"],
       "aggressive": ["angry", "hard"], "distorted": ["rough"], "dub": ["deep"], "minimal": ["minimal"]}


def _tokens(s):
    return [t for t in re.split(r"[^a-z0-9&]+", (s or "").lower()) if t]


def folder_for(genre, learned, folders):
    """Main genre -> genre folder.
    1. A family word that several folders share ("Techno ..."): the folder whose own name matches the descriptors
       (acid/bouncy/driving -> the bouncy one, hypnotic/deep -> the deep one, industrial/hard -> the hard one).
    2. Otherwise where KP's tracks with this main genre live, then a plain name match."""
    first = (genre or "").split(",")[0].strip()
    toks = _tokens(first)
    if toks:
        fam = [f for f in folders if _tokens(f)[:1] == toks[:1]]   # folders that START with the family word
        if len(fam) > 1:
            want = collections.Counter()
            for i, t in enumerate(toks[1:]):
                w = 1.0 / (1 + 0.3 * i)                 # first descriptor counts most ("acid/meditative" -> acid)
                want[t] += w
                for x in SYN.get(t, []):
                    want[x] += w * 0.9
            score = {f: sum(want[t] for t in _tokens(f)) for f in fam}
            best = max(fam, key=lambda f: score[f])
            if score[best] > 0:
                return best
            plain = learned["word_folder"].get(toks[0].capitalize(), "") or learned["word_folder"].get(toks[0], "")
            if plain in fam:                    # no descriptor fits: where plain "Techno" lives (KP: bouncy techno)
                return plain
    f = learned["word_folder"].get(first, "")
    if f in folders:
        return f
    if toks and len(toks) > 1:                  # "House Acid": the one folder that carries the family word
        fam = [f for f in folders if toks[0] in _tokens(f)]
        if len(fam) == 1:
            return fam[0]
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



# ---------------------------------------------------------------- tidy names + tags (KP's own style)
# His sorted collection: "NN - Title - Artist - Album.mp3". KP's rule: core tags (artist, album, title...) are only
# tidied, never replaced; only obvious junk goes (links, mail addresses, rip/shop/encoder stamps in comments).
JUNK_TXT = re.compile(r"(?i)(https?://\S+|www\.\S+|\S+@\S+\.\w+)")
JUNK_COMMENT = re.compile(r"(?i)(https?://|www\.|\S+@\S+\.\w|\.(com|net|org|ru|to|cc|me)\b|download|ripped|\brip\b|"
                          r"\bencoded\b|encoder|exact audio copy|\beac\b|\blame\b|ffmpeg|itunes|amazon|bandcamp|beatport|"
                          r"juno|traxsource|bleep|qobuz|7digital|bought|purchased|uploaded|\bpromo\b|visit|for more|"
                          r"\bvbr\b|\bcbr\b|\bkbps\b|^\s*[0-9a-f]{8}(\s|$))")
# extra tags carried over as they are (the MP3 copy keeps them too)
EXTRA_TAGS = ("composer", "lyricist", "arranger", "isrc", "catalognumber", "barcode", "originaldate", "discsubtitle",
              "version", "copyright", "bpm")
MAXNAME = 150


def clean(s):
    """Tidy a tag: spaces and links only. Dots, dashes and case stay as the artist wrote them."""
    s = str(s or "").replace("\u00a0", " ")
    if JUNK_TXT.search(s):
        s = JUNK_TXT.sub("", s).strip(" -_|:/()[]")
    return re.sub(r"\s+", " ", s).strip()


def comment_junk(c):
    """Comments are KP's (his legend, "delete" notes...) unless they are obviously shop/rip/encoder junk."""
    c = str(c or "").strip()
    return not c or (bool(JUNK_COMMENT.search(c)) and not re.search(r"(?i)delet", c))


def read_comment(p):
    """The file's own comment (first one), or ""."""
    try:
        import mutagen
        f = mutagen.File(str(p))
        if f is None or not f.tags:
            return ""
        if hasattr(f.tags, "getall"):                       # ID3
            for fr in f.tags.getall("COMM"):
                t = " ".join(str(x) for x in fr.text).strip()
                if t:
                    return t
            return ""
        for k in ("comment", "COMMENT", "description", "DESCRIPTION"):
            v = f.tags.get(k)
            if v:
                return str(v[0] if isinstance(v, list) else v).strip()
    except Exception:
        pass
    return ""


def _from_filename(stem, artist):
    """'08-artist_name-track_title' / '03 Artist - Title' -> title (best effort)."""
    x = re.sub(r"^\s*\d{1,3}\s*[-._)]*\s*", "", stem)
    under = " " not in x and ("_" in x or "-" in x)          # scene style: 02-artist-title
    x = x.replace("_", " ")
    parts = [p.strip() for p in re.split(r"\s+-\s+|--|(?<=\w)-(?=\w)" if under else r"\s+-\s+", x) if p.strip()]
    na = _norm(artist)
    rest = [p for p in parts if _norm(p) != na and not (na and _norm(p) in na.split())] or parts
    t = " - ".join(rest[:2]) if len(rest) > 1 and not under else (rest[0] if rest else x)
    if under and t == t.lower():
        t = t.title()
    return clean(t)


def _tracknum(v, stem, i):
    m = re.match(r"\s*(\d+)", str(v or ""))
    if m and int(m.group(1)) > 0:
        return int(m.group(1))
    m = re.match(r"\s*(\d{1,3})(?!\d)", stem)
    return int(m.group(1)) if m else i + 1


def tidy_album(src, audio):
    """For every audio file: its new name (without extension) and the tags it will get.
    Returns {file: {"name", "tags", "changes": [..]}}. Pure: reads only."""
    src = Path(src)
    raw = {f: read_tags(f) for f in audio}
    artists = collections.Counter(clean(t.get("artist")) for t in raw.values() if t.get("artist"))
    alb_artist = clean(next((t.get("albumartist") for t in raw.values() if t.get("albumartist")), ""))
    if not alb_artist:
        alb_artist = artists.most_common(1)[0][0] if len(artists) == 1 else ("Various Artists" if len(artists) > 1 else "")
    albums = collections.Counter(clean(t.get("album")) for t in raw.values() if t.get("album"))
    album = albums.most_common(1)[0][0] if albums else clean(src.name)
    out, used = {}, collections.Counter()
    for i, f in enumerate(audio):
        t = raw[f]
        artist = clean(t.get("artist")) or alb_artist or "Unknown Artist"
        title = clean(t.get("title")) or _from_filename(f.stem, artist) or f.stem
        n = _tracknum(t.get("tracknumber"), f.stem, i)
        parts = [f"{n:02d}", title, artist, clean(t.get("album")) or album]
        name = safe_name(" - ".join(parts))
        if len(name) > MAXNAME:                      # Windows paths get too long: shorten album, then title
            name = safe_name(" - ".join(parts[:3]))[:MAXNAME].rstrip(" -.")
        key = (str(f.parent.relative_to(src)), name.lower())
        used[key] += 1
        if used[key] > 1:
            name += f" ({used[key]})"
        tags = {"title": title, "artist": artist, "album": clean(t.get("album")) or album,
                "albumartist": clean(t.get("albumartist")) or alb_artist, "tracknumber": str(n)}
        for k in ("discnumber", "date", "organization") + EXTRA_TAGS:
            if clean(t.get(k)):
                tags[k] = clean(t.get(k))
        if not t.get("organization") and clean(t.get("label")):
            tags["organization"] = clean(t.get("label"))
        if t.get("comment") and not comment_junk(t["comment"]):
            tags["comment"] = t["comment"].strip()
        ch = [f"{k}: {t.get(k) or '(empty)'} → {v}" for k, v in tags.items()
              if k in ("title", "artist", "album") and (t.get(k) or "") != v]
        out[f] = {"name": name, "tags": tags, "changes": ch}
    return out


def write_tags(p, tags, genre):
    """Tidy tags into a FLAC or MP3 copy, comments removed (his legend goes there later). Returns what reads back."""
    import mutagen
    ext = p.suffix.lower()
    if ext == ".mp3":
        from mutagen.easyid3 import EasyID3
        from mutagen.id3 import ID3, ID3NoHeaderError
        try:
            i = ID3(str(p))
        except ID3NoHeaderError:
            i = ID3()
        for fr in ("COMM", "TXXX:comment", "WXXX", "TENC", "TSSE"):
            i.delall(fr)
        if tags.get("comment"):                     # his own comment stays; junk ones are gone
            from mutagen.id3 import COMM
            i.add(COMM(encoding=3, lang="eng", desc="", text=[tags["comment"]]))
        i.save(str(p), v2_version=3)
        e = EasyID3(str(p))
        for k, v in tags.items():
            if k != "comment" and k in EasyID3.valid_keys:
                e[k] = v
        e["genre"] = genre
        e.save(v2_version=3)
        r = EasyID3(str(p))
    elif ext == ".flac":
        from mutagen.flac import FLAC
        e = FLAC(str(p))
        if e.tags is None:
            e.add_tags()
        for k in list(e.tags.keys()):
            if k.lower() in ("comment", "description", "encoder", "url", "www"):
                del e.tags[k]
        for k, v in tags.items():
            if k in ("artist", "albumartist") and len(e.tags.get(k) or []) > 1 and ", ".join(e.tags[k]) == v:
                continue                            # a list of artists stays a list
            e.tags[k] = v
        e.tags["genre"] = genre
        e.save()
        r = FLAC(str(p)).tags
    else:                                            # WAV / AIFF: genre only, best effort (as before)
        return {"genre": set_genre(p, genre)}
    g = lambda k: (r.get(k) or [""])[0]
    return {"genre": g("genre"), "title": g("title"), "artist": g("artist")}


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
    """Any audio -> MP3 320 kbps CBR, 44.1/48 kHz kept, stereo, LAME -q 0. Uses PyAV (ffmpeg + LAME)."""
    import av
    with av.open(str(src)) as inp:
        ins = inp.streams.audio[0]
        rate = ins.rate if ins.rate in (32000, 44100, 48000) else 44100
        with av.open(str(dst), "w", format="mp3") as out:
            st = out.add_stream("libmp3lame", rate=rate)
            st.bit_rate = 320000
            st.layout = "stereo"
            # LAME's slowest, most careful mode (-q 0), fed in float so nothing is rounded to 16 bit first
            st.codec_context.options = {"b": "320k", "abr": "0", "compression_level": "0"}
            rs = av.AudioResampler(format="fltp", layout="stereo", rate=rate)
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
    for k in ("artist", "albumartist", "album", "title", "tracknumber", "discnumber", "date", "organization") + EXTRA_TAGS:
        if src_tags.get(k) and k in EasyID3.valid_keys:
            t[k] = src_tags[k]
    t["genre"] = genre
    t.save(v2_version=3)                    # ID3v2.3: what Pioneer players read best
    i = ID3(str(dst))
    i.delall("TSSE")                        # encoder stamp, not needed
    cm = src_tags.get("comment")
    if cm and not comment_junk(cm):         # his own comment comes along; junk ones stay behind
        from mutagen.id3 import COMM
        i.delall("COMM")
        i.add(COMM(encoding=3, lang="eng", desc="", text=[cm.strip()]))
    i.save(v2_version=3)
    if cover[0]:
        i = ID3(str(dst))
        i.add(APIC(encoding=3, mime=cover[1], type=3, desc="Cover", data=cover[0]))
        i.save(v2_version=3)
    g = EasyID3(str(dst)).get("genre")
    return g[0] if g else None


def album_files(src):
    src = Path(src)
    subalbums = {d for d in album_dirs(src) if d != src}           # a folder inside that is an album of its own stays out
    files = sorted(f for f in src.rglob("*") if f.is_file() and not any(p in subalbums for p in f.parents))
    return files, [f for f in files if f.suffix.lower() in AUDIO]


def plan(album_path, folder, flac_root, mp3_root, tidy=True):
    src = Path(album_path)
    name = safe_name(src.name)
    out = {"src": str(src), "flac_dst": str(Path(flac_root) / folder / name),
           "mp3_dst": str(Path(mp3_root) / folder / name), "name": name, "tidy": tidy, "renames": [], "changes": []}
    if tidy and src.is_dir():
        _, audio = album_files(src)
        for f, t in tidy_album(src, audio).items():
            if t["name"] != f.stem:
                out["renames"].append([f.name, t["name"] + ".mp3"])
            out["changes"] += t["changes"]
    return out


def run_album(album_path, genre, folder, flac_root, mp3_root, drop, log_path, progress=lambda *a: None, tidy=True):
    """Do one album. Returns {"ok": bool, "error": str, "files": n, ...}. Never touches the original until all passed.
    tidy: copies get KP's naming (NN - Title - Artist - Album) and clean tags; the original keeps its own."""
    pl = {"src": str(Path(album_path)), "flac_dst": str(Path(flac_root) / folder / safe_name(Path(album_path).name)),
          "mp3_dst": str(Path(mp3_root) / folder / safe_name(Path(album_path).name))}
    src, fdst, mdst = Path(pl["src"]), Path(pl["flac_dst"]), Path(pl["mp3_dst"])
    if not src.is_dir():
        return {"ok": False, "error": f"Album folder is gone: {src}"}
    for d in (fdst, mdst):
        if d.exists():
            return {"ok": False, "error": f"Already exists, nothing done: {d}"}
    files, audio = album_files(src)
    cover = find_cover(src, audio)
    td = tidy_album(src, audio) if tidy else {}
    rel = lambda f: (f.relative_to(src).with_name(td[f]["name"] + f.suffix.lower()) if f in td else f.relative_to(src))
    made = []
    try:
        # 1. lossless master copy (every file, incl. artwork, booklets), checked byte for byte
        for i, f in enumerate(files):
            progress(f"copy {i + 1}/{len(files)}", f.name)
            to = fdst / rel(f)
            to.parent.mkdir(parents=True, exist_ok=True)
            if to.exists():
                raise RuntimeError(f"Two files would get the same name: {to.name}")
            shutil.copy2(f, to)
            made.append(to)
            if to.stat().st_size != f.stat().st_size or sha1(to) != sha1(f):
                raise RuntimeError(f"Copy check failed: {f.name}")
        # 2. genre (and tidy tags) into the master copies
        for f in audio:
            if f.suffix.lower() == ".mp3" and f in td:
                got = write_tags(fdst / rel(f), td[f]["tags"], genre)
                if got["genre"] != genre or got["title"] != td[f]["tags"]["title"]:
                    raise RuntimeError(f"Tags didn't stick: {f.name}")
            elif f.suffix.lower() in LOSSLESS:
                c = fdst / rel(f)
                if f in td and f.suffix.lower() == ".flac":
                    got = write_tags(c, td[f]["tags"], genre)
                    if got["genre"] != genre or got["title"] != td[f]["tags"]["title"]:
                        raise RuntimeError(f"Tags didn't stick: {f.name}")
                else:
                    got = set_genre(c, genre)
                    if f.suffix.lower() == ".flac" and got != genre:
                        raise RuntimeError(f"Genre tag didn't stick: {f.name}")
        # 3. MP3 mirror, 320 CBR, tags + cover, every file decoded completely and compared
        for i, f in enumerate(audio):
            progress(f"mp3 {i + 1}/{len(audio)}", f.name)
            to = (mdst / rel(f)).with_suffix(".mp3")
            to.parent.mkdir(parents=True, exist_ok=True)
            if to.exists():
                raise RuntimeError(f"Two files would get the same name: {to.name}")
            if f.suffix.lower() == ".mp3":
                shutil.copy2(f, to)
                made.append(to)
                if f in td:
                    got = write_tags(to, td[f]["tags"], genre)
                    if got["genre"] != genre or got["title"] != td[f]["tags"]["title"]:
                        raise RuntimeError(f"MP3 tags didn't stick: {to.name}")
                else:
                    set_genre(to, genre)
            else:
                made.append(to)
                for attempt in (1, 2):      # listen to the MP3 against the original; one fresh try if it fails
                    progress(f"mp3 {i + 1}/{len(audio)}" + (" (again)" if attempt > 1 else ""), f.name)
                    encode_mp3(f, to)
                    progress(f"check {i + 1}/{len(audio)}", f.name)
                    qc = Q.check_track(f, to)
                    if qc["ok"]:
                        break
                    to.unlink()
                else:
                    raise RuntimeError(f"{f.name}: the MP3 didn't come out clean ({'; '.join(qc['problems'][:3])})")
                if tag_mp3(to, td[f]["tags"] if f in td else read_tags(f), genre, cover) != genre:
                    raise RuntimeError(f"MP3 tags didn't stick: {to.name}")
                continue
            a, b = decoded_seconds(f), decoded_seconds(to)
            if abs(a - b) > 0.5:
                raise RuntimeError(f"Length differs after copying {f.name}: {a:.1f}s vs {b:.1f}s")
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
             "mp3": str(mdst), "genre": genre, "folder": folder, "files": len(audio), "tidy": bool(td)}
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return {"ok": True, "files": len(audio), **entry}


def undo(entry):
    """Put an album back exactly: copies removed, original back in the drop folder."""
    if not any(Path(entry[k]).is_dir() and len(album_files(Path(entry[k]))[1]) >= entry.get("files", 1) for k in ("done", "src")):
        raise RuntimeError(f"The original is not complete any more ({entry['done']}), so nothing was removed.")
    for d in (entry["flac"], entry["mp3"]):
        if Path(d).exists():
            shutil.rmtree(d)
    if Path(entry["done"]).exists() and not Path(entry["src"]).exists():
        Path(entry["src"]).parent.mkdir(parents=True, exist_ok=True)
        shutil.move(entry["done"], entry["src"])
    return True


# ---------------------------------------------------------------- web genre hints (trial)
# Only the artist + album name leave the PC (a normal Bandcamp search). Nothing from the library is sent.
UA = {"User-Agent": "CrateBoy/2.8 ( local DJ library tool )"}


def _get(url, timeout=12):
    import urllib.request
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _strip(h):
    import html
    return html.unescape(re.sub(r"<[^>]+>", " ", h or "")).strip()


_LAST = {"t": 0.0}


def _polite():
    """MusicBrainz / Discogs allow about one request per second."""
    w = 1.1 - (time.time() - _LAST["t"])
    if w > 0:
        time.sleep(w)
    _LAST["t"] = time.time()


def _is_va(artist):
    return _norm(artist) in ("various artists", "various", "va", "v a", "")


def discogs_tags(artist, album, token):
    """Discogs styles + genres (e.g. Dubstep, Bass Music, Electronic). Needs KP's free personal token."""
    import urllib.parse as up
    if not token:
        return [], ""
    q = {"release_title": album, "type": "release", "per_page": 5, "token": token}
    if not _is_va(artist):
        q["artist"] = artist
    _polite()
    d = json.loads(_get("https://api.discogs.com/database/search?" + up.urlencode(q)))
    nb = _alb_core(album)
    for r in d.get("results", []):
        title = _norm(r.get("title", "").split(" - ", 1)[-1])
        if nb and (nb in title or title in nb):
            tags = list(dict.fromkeys((r.get("style") or []) + (r.get("genre") or [])))
            if tags:
                return tags, "https://www.discogs.com" + (r.get("uri") or "")
    return [], ""


def _ttl(s):
    """Track title core for matching: no (Original Mix) / [cat no], keeps remix names out of the way only when generic."""
    s = re.sub(r"(?i)[(\[](original mix|original|extended mix|album version|remaster(ed)?( \d{4})?)[)\]]", " ", s or "")
    return _norm(re.sub(r"\s+", " ", s))


def _close(a, b):
    import difflib
    return difflib.SequenceMatcher(None, a, b).ratio()


def _discogs_artists(lst):
    return re.sub(r"\s*\(\d+\)", "", ", ".join(x.get("name", "") for x in lst or [])).strip(", ")


def discogs_release(artist, title, label, year, token):
    """The release a track came out on, from Discogs. Only accepted when the track is really on the
    release's tracklist (title close, artist close). Returns {} when nothing sure was found."""
    import urllib.parse as up
    if not token:
        return {}
    first_artist = re.split(r",|&| feat\.?| ft\.?| x | vs\.? ", artist or "", flags=re.I)[0].strip()
    want_t = _ttl(title)
    want_a = _norm(first_artist)
    seen, cands = set(), []
    tclean = re.sub(r"[(\[].*?[)\]]", " ", title or "").strip()
    for q in ({"track": tclean, "artist": first_artist}, {"q": first_artist + " " + tclean}):
        q.update(type="release", per_page=10, token=token)
        _polite()
        try:
            d = json.loads(_get("https://api.discogs.com/database/search?" + up.urlencode(q)))
        except Exception:
            continue
        for r in d.get("results", []):
            if r.get("id") in seen:
                continue
            seen.add(r.get("id"))
            ra = _norm(r.get("title", "").split(" - ", 1)[0])
            lab = [_norm(x) for x in r.get("label") or []]
            score = (2 if label and _norm(label) in lab else 0) + (1 if year and str(r.get("year", "")) == str(year)[:4] else 0) \
                + (1 if want_a and (want_a in ra or _close(want_a, ra) > 0.8 or ra in ("various", "various artists")) else 0)
            cands.append((score, -(int(r.get("year") or 9999)), r))
        if any(c[0] >= 2 for c in cands):
            break
    cands.sort(key=lambda c: (c[0], c[1]), reverse=True)
    for score, _, r in cands[:4]:
        _polite()
        try:
            rel = json.loads(_get(f"https://api.discogs.com/releases/{r['id']}?token={up.quote(token)}"))
        except Exception:
            continue
        tracks = [t for t in rel.get("tracklist") or [] if t.get("type_", "track") == "track"]
        rel_art = _discogs_artists(rel.get("artists"))
        ok = False
        for t in tracks:
            if _close(_ttl(t.get("title")), want_t) < 0.85:
                continue
            ta = _norm(_discogs_artists(t.get("artists")) or rel_art)
            if not want_a or want_a in ta or _close(want_a, ta) > 0.75 or any(_close(want_a, _norm(x)) > 0.8 for x in re.split(r",|&", ta)):
                ok = True
                break
        if not ok:
            continue
        fm = rel.get("formats") or [{}]
        desc = [x for x in (fm[0].get("descriptions") or [])]
        kind = next((x for x in desc if x in ("LP", "EP", "Single", "Compilation", "Album", "Mini-Album", "Maxi-Single")), "")
        return {"id": rel.get("id"), "title": rel.get("title", ""), "artist": rel_art or artist, "year": str(rel.get("year") or ""),
                "label": ((rel.get("labels") or [{}])[0].get("name") or "").strip(),
                "catno": ((rel.get("labels") or [{}])[0].get("catno") or "").strip(),
                "ntracks": len(tracks), "format": ", ".join([fm[0].get("name", "")] + desc).strip(", "), "kind": kind,
                "url": rel.get("uri") or f"https://www.discogs.com/release/{rel.get('id')}",
                "tracks": [t.get("title", "") for t in tracks]}
    return {}


def _alb_core(s):
    s = _norm(re.sub(r"[(\[].*?[)\]]", " ", s or ""))
    return re.sub(r"\s+(ep|lp|single)$", "", s).strip()


def musicbrainz_tags(artist, album):
    import urllib.parse as up
    q = f'releasegroup:"{album}"' + (f' AND artist:"{artist}"' if not _is_va(artist) else "")
    _polite()
    d = json.loads(_get("https://musicbrainz.org/ws/2/release-group/?" + up.urlencode({"query": q, "fmt": "json", "limit": 3})))
    for rg in d.get("release-groups", []):
        if int(rg.get("score", 0)) >= 90:
            tags = [t["name"] for t in sorted(rg.get("tags", []), key=lambda t: -t.get("count", 0))]
            if tags:
                return tags, "https://musicbrainz.org/release-group/" + rg["id"]
    return [], ""


def web_genres(artist, album, his_words, discogs_token=""):
    """Web tags + the ones that are already one of KP's own genre words (his spelling).
    Bandcamp blocks scripts (JavaScript check page), so: Discogs styles (with token), then MusicBrainz."""
    tags, url, src, err = [], "", "", ""
    for name, fn in (("Discogs", lambda a, b: discogs_tags(a, b, discogs_token)), ("MusicBrainz", musicbrainz_tags)):
        try:
            tags, url = fn(artist, album)
        except Exception as ex:
            err = f"{name}: {ex}"
            continue
        if tags:
            src = name
            break
    skip = {"electronic", "electronica", "experimental electronic"} if len(tags) > 3 else set()
    own = {_norm(w): w for w in his_words}
    mine = []
    for t in tags:
        w = own.get(_norm(t))
        if w and w not in mine:
            mine.append(w)
    tags = [t for t in tags if _norm(t) not in skip][:12]
    note = "" if tags else (err or "nothing found" + ("" if discogs_token else " (add a Discogs token for better results)"))
    return {"tags": tags, "mine": mine, "url": url, "source": src, "note": note}
