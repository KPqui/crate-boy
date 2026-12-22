"""
What the owner found with the Track-ID tool (SO808\\OUT): every identified track, which recording it came from,
what kind of recording that is (pocket = heard in a club, web = someone's set online, mine = an own set)
and which DJs played that night. Read-only; the Track-ID tool's files are never changed.
"""
import csv
import re
from pathlib import Path

KINDS = {"pocket": "pocket", "web sets": "web", "my sets": "mine"}

# Recording -> DJs lives only on the owner's PC (OUT/.crateboy/djs.json, never in this public repo):
# {"<recording folder name, lower case, without _trackid>": ["DJ", "DJ"]}. Unknown recordings: guessed from the name.
DJS = {}
VENUES = r"\b(bar|club|live|set|dj set|night|first|then|ra|essential mix|in session|podcast|mix)\b"
NOT_DJ = re.compile(r"(?i)festival|radio|stage|tapes|podcast|session|birthday|vol\b|year|presents|records|^\W*$")


def guess_djs(name):
    """For a recording not in the table: the name without dates, ids, platforms and venues."""
    s = re.sub(r"_\d{5,}.*$", "", name)                       # web set: drop "_<id> - <uploader>"
    s = re.sub(r"_\d{6}_\d{6}$", "", s).replace("_", " ")      # recorder stamp 260322_220450
    s = re.sub(r"@[^,;&+-]*|\bat\b.*$|\(.*?\)|[;⁄/]", " ", s)    # "@ venue", "at Festival", "(NYC)"
    s = re.sub(r"\b\d{1,4}[./-]\d{1,2}(?:[./-]\d{2,4})?\.?|\b\d{6}_\d{6}\b|\b\d+(st|nd|rd|th)?\b", " ", s)
    s = re.sub(VENUES, " ", s, flags=re.I)
    parts = [re.sub(r"\s+", " ", p).strip(" -_.,;&+") for p in re.split(r",|&|\+|\s-\s|\band\b|\bb2b\b|\bw⁄|\bbb\b", s, flags=re.I)]
    parts = [p for p in parts if p.lower() not in ("new", "new night", "night", "party", "friends", "") and not NOT_DJ.search(p)]
    out = [p.title() if p == p.lower() else p for p in parts if len(p) > 1]
    return out[:3] or [name]


def _dkey(n):
    """'Yushh' / 'yush' / 'YUSHH' -> 'yush' (lower case, letters only, doubled letters once)."""
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[^a-z0-9]+", "", (n or "").lower()))


def canonical(names, known):
    """Map spelling variants and 'Name + venue' guesses onto the names the owner's list already uses."""
    by_key = {_dkey(k): k for k in known}
    out = []
    for n in names:
        k = _dkey(n)
        hit = by_key.get(k)
        if not hit:                                   # 'Yushh Ohm' -> 'Yushh', 'Skee Mask Essential' -> 'Skee Mask'
            words = re.sub(r"[^a-z0-9 ]+", " ", n.lower().replace("_", " ")).split()
            for j in range(len(words) - 1, 0, -1):
                hit = by_key.get(_dkey("".join(words[:j])))
                if hit:
                    break
        n = hit or n
        if n not in out:
            out.append(n)
    return out


def djs_for(rec, kind, table=None):
    if kind == "mine":
        return ["my sets"]
    t = table or DJS
    if rec.lower() in t:
        return t[rec.lower()]
    known = {d for v in t.values() for d in v}
    return canonical(guess_djs(rec), known)


def _norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (s or "").lower())).strip()


def _base(t):
    return _norm(re.sub(r"[(\[].*?[)\]]|\s-\s.*$", " ", t or ""))


def key(artist, title):
    a = _norm(re.split(r",|&| feat| ft\.| x | vs", artist or "", flags=re.I)[0])
    return a + "|" + _base(title)


_CACHE = {"sig": None, "idx": {}, "names": {}}


def load(out_dir, table=None):
    """{track key: [{"rec", "kind", "djs", "date"}]} from every tracklist.csv under SO808\\OUT.
    table: the owner's own recording -> DJs list (local file)."""
    out_dir = Path(out_dir)
    files = []
    for sub, kind in KINDS.items():
        d = out_dir / sub
        if d.is_dir():
            for rd in d.iterdir():
                f = rd / "tracklist.csv"
                if f.is_file():
                    files.append((f, kind, rd.name[:-8] if rd.name.endswith("_trackid") else rd.name))
    sig = (tuple((str(f), f.stat().st_mtime) for f, _, _ in files), repr(sorted((table or {}).items())))
    if _CACHE["sig"] == sig:
        return _CACHE["idx"]
    idx, names = {}, {}
    for f, kind, rec in files:
        djs = djs_for(rec, kind, table)
        try:
            with open(f, encoding="utf-8-sig", newline="") as fh:
                for r in csv.DictReader(fh):
                    a, t = (r.get("artist") or "").strip(), (r.get("title") or "").strip()
                    st = (r.get("status") or "").strip()
                    try:
                        hits = int(float(r.get("hits") or 0))
                    except ValueError:
                        hits = 0
                    if not a or not t or a.upper() == "ID" or st in ("unknown", "noset"):
                        continue
                    # single Shazam hits ("check" with 1 hit, "odd") are often phantoms that show up in many
                    # nights (an old trance hit in every set): only sure IDs count as "played by".
                    strong = st in ("locked", "list") or (st == "check" and hits >= 2)
                    k = key(a, t)
                    if k not in names or (strong and names[k].get("weak")) or (r.get("label") and not names[k].get("label")):
                        old = names.get(k) or {}
                        names[k] = {"artist": a, "title": t, "label": (r.get("label") or "").strip(),
                                    "released": (r.get("released") or "").strip(), "url": (r.get("url") or "").strip(),
                                    "weak": not strong and old.get("weak", True), "recs": old.get("recs", [])}
                    if rec not in names[k]["recs"]:
                        names[k]["recs"].append(rec)
                    if not strong:
                        # single Shazam hits are kept apart (MAYBE in WANTS), never thrown away: some are real finds
                        continue
                    hits = idx.setdefault(k, [])
                    if not any(h["rec"] == rec for h in hits):
                        hits.append({"rec": rec, "kind": kind, "djs": djs, "date": f.stat().st_mtime, "sure": st == "locked"})
        except OSError:
            continue
    _CACHE.update(sig=sig, idx=idx, names=names)
    return idx


def names():
    """{track key: {artist, title, label, released, url}} of every sure ID from the last load()."""
    return _CACHE["names"]


def found_for(tracks, idx):
    """tracks: [(artist, title)] -> {"kinds": [...], "djs": [...], "recs": [...], "n": tracks found} or None."""
    kinds, djs, recs, n = [], [], [], 0
    for a, t in tracks:
        hits = idx.get(key(a, t))
        if not hits:
            continue
        n += 1
        for h in hits:
            for x, lst in ((h["kind"], kinds), (h["rec"], recs)):
                if x not in lst:
                    lst.append(x)
            for d in h["djs"]:
                if d not in djs:
                    djs.append(d)
    if not n:
        return None
    # who REALLY played it: a b2b night counts once (one of the two played it), so recordings whose DJs
    # overlap are one "camp"; camps = independent DJs. repeat = most recordings by one DJ.
    seen, sets = set(), []
    for a, t in tracks:
        for h in idx.get(key(a, t)) or []:
            if h["kind"] == "mine" or h["rec"] in seen:
                continue
            seen.add(h["rec"])
            sets.append((h["rec"], frozenset(h["djs"]) or frozenset(["?" + h["rec"]]), h["kind"], h.get("date", 0)))
    camps = []
    for _, ds, _, _ in sets:
        hit = [c for c in camps if c & ds]
        merged = set(ds).union(*hit) if hit else set(ds)
        camps = [c for c in camps if c not in hit] + [merged]
    per = {}
    for _, ds, _, _ in sets:
        for d in ds:
            if not d.startswith("?"):
                per[d] = per.get(d, 0) + 1
    top = max(per.items(), key=lambda x: x[1]) if per else ("", 0)
    return {"kinds": kinds, "djs": djs, "recs": recs, "n": n, "indep": len(camps),
            "repeat": top[1], "repeat_dj": top[0] if top[1] > 1 else "",
            "sure": sum(1 for a, t in tracks for h in idx.get(key(a, t)) or [] if h.get("sure")),
            "club": sum(1 for x in sets if x[2] == "pocket"), "last": max((x[3] for x in sets), default=0)}
