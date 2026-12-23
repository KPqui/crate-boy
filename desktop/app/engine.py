"""
Crate Boy engine: the owner's tag legend, tag parsing/formatting, the offline draft translator,
library matching, library health check and Rekordbox XML export.
Everything here is local. No network.
"""
import csv
import datetime as dt
import difflib
import io
import json
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path

# ---------------------------------------------------------------- legend
ENERGY = "ALMHP"                 # written in arc order, not sorted
VIBE = "WDIFUSCGQ@TY"            # always in this order
ELEM = "$XV§"                    # $ (sample) is grouped with the elements
ROLE = "OBRE"
ALL = set(ENERGY + VIBE + ELEM + ROLE)
GROUP_OF = {**{c: "energy" for c in ENERGY}, **{c: "vibe" for c in VIBE},
            **{c: "elem" for c in ELEM}, **{c: "role" for c in ROLE}}

LEGEND = {}          # filled from the private legend.json (crate-boy-data), never stored in this public code
SHORT = {}
RULES = []
VOCAB = ""
GENRES = []
GENRE_ALIASES = {}
PRIVATE = {"loaded": False, "source": ""}

RATING_TO_XML = {0: 0, 1: 51, 2: 102, 3: 153, 4: 204, 5: 255}


def xml_to_stars(v):
    try:
        v = int(v or 0)
    except ValueError:
        return 0
    return min(5, round(v / 51))


def empty_tags():
    # ejoin: "-" = energy arc (from ... to ...), "&" = has both / jumps (not in between), e.g. L&P
    return {"energy": [], "ejoin": "-", "vibe": {}, "elem": {}, "role": {}}


# ---------------------------------------------------------------- tag string <-> structure
TOKEN = re.compile(r"([A-Z$@§])((?:!|\?|\+(?![A-Z$@§]))*)")


def is_tag_like(s):
    s = (s or "").strip()
    if not (s and re.fullmatch(r"[A-Z$@!+?&\-/ ]+", s) and re.search(r"[A-Z$@]", s)):
        return False
    # words in capitals (ripper or site names) are junk, not legend letters.
    # Only run-together role letters (OBE, OBRE) are allowed as a block.
    for run in re.findall(r"[A-Z]{3,}", s):
        if len(run) >= 4 and not set(run) <= set("OBRE") or (len(run) == 3 and not set(run) <= set("OBRE")):
            return False
    return True


OWN_NOTE = re.compile(r"(?i)\b(delete\w*|deletable|remove|keep|fix|grid|cue|check|redo|replace|buy)\b")


def is_own_note(s):
    s = (s or "").strip()
    return bool(OWN_NOTE.search(s)) and not re.search(r"(?i)https?://|www\.|@\S+\.\w", s) and len(s) < 60


def parse_tags(s):
    """Comment string -> (tags, problems). Accepts sloppy input (typos, wrong order)."""
    tags, problems = empty_tags(), []
    s = (s or "").strip()
    for m in TOKEN.finditer(s):
        ch, mods = m.group(1), m.group(2)
        g = GROUP_OF.get(ch)
        if g is None:
            problems.append(f"unknown letter {ch}")
            continue
        if g == "energy":
            if [ch, mods] not in tags["energy"]:
                tags["energy"].append([ch, mods])
        else:
            tags[g][ch] = mods
    first = s.split("/")[0]
    if (re.search(r"\+(?=[ALMHP])", first) or "&" in first) and len(tags["energy"]) > 1:
        tags["ejoin"] = "&"                       # L&P = both at once (old "L+P" is read the same way)
        tags["energy"].sort(key=lambda x: ENERGY.index(x[0]))
    rest = TOKEN.sub("", s)
    if re.search(r"[^\-/ +!?&]", rest):
        problems.append("stray characters")
    return tags, problems


def format_tags(tags):
    parts = []
    if tags["energy"]:
        j = "&" if tags.get("ejoin") in ("+", "&") else "-"
        en = sorted(tags["energy"], key=lambda x: ENERGY.index(x[0])) if j == "&" else tags["energy"]
        parts.append(j.join(c + m for c, m in en))
    for g, order in (("vibe", VIBE), ("elem", ELEM), ("role", ROLE)):
        d = tags[g]
        if d:
            parts.append("-".join(c + d[c] for c in order if c in d))
    return " / ".join(parts)



# ---------------------------------------------------------------- offline draft translator
NUM = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
       "0": 0, "1": 1, "2": 2, "3": 3, "4": 4, "5": 5,
       "for": 4, "too": 2, "tree": 3,          # common mishearings, only ever read right before "stars"
       "null": 0, "eins": 1, "ein": 1, "einen": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "fuenf": 5}
NUMW = r"(zero|one|two|three|four|five|null|eins|einen|ein|zwei|drei|vier|fünf|fuenf|[0-5])"
STAR_PATTERNS = [
    re.compile(rf"\b{NUMW}[\s\-]*(?:stars?|sterne?n?|\*)", re.I),
    re.compile(r"\b(for|too|tree)[\s\-]*stars?\b", re.I),                           # "for stars" = four stars                     # three stars, 3-star, drei Sterne
    re.compile(rf"\b{NUMW}\s*(?:out of|of|von|aus)\s*(?:five|fünf|5)\b", re.I),       # three out of five
    re.compile(rf"\b(?:stars?|sterne?|rating|rated|rate it|rate|bewertung|give it|gebe? ihm|it's a|its a|that's a|thats a)"
               rf"\s*[:,.]?\s*(?:(?:a|an|it|eine?|ihm)\s+){{0,2}}{NUMW}\b", re.I),       # rating three, rated a four
]

# phrase -> letter, from the private legend.json. Longer phrases are matched first; "" = consume, give nothing.
SYN = {}
SYN_RE = None


def _build_syn_re():
    global SYN_RE
    keys = sorted(SYN, key=len, reverse=True)
    SYN_RE = re.compile(r"\b(" + "|".join(re.escape(k) for k in keys) + r")\b", re.I) if keys else None


def load_private(path):
    """Load the owner's legend, word list, translation rules and vocabulary from the private data file."""
    import json as _json
    try:
        d = _json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    LEGEND.clear(); LEGEND.update(d.get("legend", {}))
    SHORT.clear(); SHORT.update(d.get("short", {}))
    SYN.clear(); SYN.update(d.get("syn", {}))
    RULES[:] = d.get("prompt_rules", [])
    GENRES[:] = d.get("genre_clusters", [])
    GENRE_ALIASES.clear(); GENRE_ALIASES.update({k.lower(): v for k, v in d.get("genre_aliases", {}).items()})
    globals()["VOCAB"] = d.get("vocab", "")
    _build_syn_re()
    PRIVATE.update(loaded=True, source=str(path))
    return True
INTENS = {"extremely", "insanely", "massively"}   # the owner: 'very' is NOT '!' (said too often); 'extremely' / 'exclamation mark' is
NEGS = {"not", "no", "isn't", "isnt", "without", "never", "zero", "non"}
RISING = re.compile(r"\b(rising|rises|builds?|building|goes up|going up|climbing|climbs|increasing|ramps? up)\b", re.I)
FALLING = re.compile(r"\b(falling|falls|goes down|going down|dropping|decreasing|winds? down|cools? down|cooling)\b", re.I)


def split_notes(text):
    """Free text -> list of note strings, split at the word 'next'."""
    text = (text or "").replace("\r", "")
    # only a "next" that opens a sentence and isn't a stub ("is next.", "IDM next,", "next one. It's ...")
    chunks = re.split(r"(?i)(?:^|(?<=[.!?])\s+)(?=next\b(?!\s*(?:one|track|song|tune|up)?\s*[.,!?]))", text)
    return [c.strip() for c in chunks if c and c.strip(" .,\n")]


# ---------------------------------------------------------------- turning a stream of notes into tracks
TRACK_START = re.compile(
    r"(?i)^\W*(?:"
    r"next\b|now (?:i'?m )?(?:listening to|playing|on)\b|"
    r"(?:the )?(?:first|this|current|new|other) (?:track|one|tune|song) (?:is|was|here)\b|"
    r"track(?: number| no\.?)?\s*\d*\s*(?:is\b|:)|title\b|"
    r"(?:it'?s|this is|that'?s|here'?s)\s+.{2,70}?\s+by\s+\S"
    r")")
BY_TITLE = re.compile(r"^\W*([^.;!?]{2,70}?),?\s+by\s+[^.,;!?]{2,50}")
AFTERTHOUGHT = re.compile(
    r"(?i)^\W*(?:oh,? and|and also|also\b|forgot|i forgot|actually|correction|wait\b|"
    r"(?:the|that) (?:last|previous|one before|track before)|one more thing|plus\b|add\b|and\b)")
LOOK_BACK = re.compile(r"(?i)\b(?:correction|(?:last|previous|earlier) (?:one|track|song|tune)|(?:one|track|song|tune) before)\b")
THIS_ONE = re.compile(r"(?i)^\W*(?:this|(?:the )?current) (?:track|one|tune|song)\b(?!.*\sby\s)")
TEST_NOTE = re.compile(r"(?i)^\W*(?:test(?:ing)?|one,? two|check(?:ing)?|hello|hallo|mic check)\b")
MID_START = re.compile(r"(?i)(?<=[.!?,])\s+(?=(?:next\b|now (?:i'?m )?(?:listening to|playing)\b))")


# remarks meant for Claude / the app itself, not for a track
WISH_RE = re.compile(r"(?i)\b(?:(?:note|message|wish|idea|request) (?:to|for) claud(?:e|ia)|hey,? claud(?:e|ia)|claud(?:e|ia),|"
                     r"crate ?boy (?:wish|idea|feature|should|could|needs?)|wish for (?:the|crate) ?(?:app|boy)|"
                     r"feature (?:request|idea|wish)|for the app\b|app (?:wish|idea|should|could))")


def is_wish(t):
    return bool(WISH_RE.search(t or ""))


def is_junk_note(t):
    t = (t or "").strip()
    if not t or is_hallucination(t) or t.startswith("("):
        return True
    words = len(t.split())
    return bool(TEST_NOTE.match(t)) and words <= 8


def starts_track(t):
    if AFTERTHOUGHT.match(t or ""):
        return False
    return bool(TRACK_START.match(t or "")) or bool(BY_TITLE.match(t or ""))


def segment_notes(notes, playing=None):
    """[[t, text], ...] -> [{"t", "said": [[t, piece], ...], "orphan": bool}, ...]
    A note only opens a new track when it sounds like one ("next ...", "now listening to ...",
    "it's X by Y", "X by Y"). Everything else (afterthoughts, corrections, rambling) is added to the
    track before it. Tests and made-up phrases are dropped.
    `playing` {(t, text): (title, artist)}: what the phone played meanwhile. It counts only for a note that names no
    track itself and does not talk about an earlier one."""
    tracks = []
    seen = set()
    for t, txt in notes:
        if is_junk_note(txt) or (t, txt) in seen:
            continue
        seen.add((t, txt))
        pieces = [p.strip() for p in MID_START.split(txt) if p.strip()]
        play = None if LOOK_BACK.search(txt) else (playing or {}).get((t, txt))
        for piece in pieces:
            if is_wish(piece):              # meant for Claude, collected separately (server.record_wishes)
                continue
            for sub in split_notes(piece) or [piece]:
                if play and (THIS_ONE.match(sub) or not starts_track(sub)):
                    if not tracks or tracks[-1].get("play") != play:
                        tracks.append({"t": t, "said": [], "orphan": False, "play": play})
                    tracks[-1]["said"].append([t, sub])
                    continue
                play = None                     # names its own track: the rest of the note belongs to that one
                if starts_track(sub) or not tracks:
                    tracks.append({"t": t, "said": [[t, sub]], "orphan": not starts_track(sub)})
                else:
                    tracks[-1]["said"].append([t, sub])
    return tracks


def draft_from_note(text):
    """Speech -> draft card fields (title, artist, rating, tags, genre_spec)."""
    t = " " + (text or "").strip() + " "
    title = artist = ""
    rating = None
    genre_spec = ""

    # title: "it's X by Y" / "X by Y" first, else after "next / now listening to / track" up to the rating or sentence end
    mb = re.search(r"(?i)^\W*(?:(?:next(?: one| track| up)?(?: is)?|now (?:i'?m )?(?:listening to|playing)|"
                   r"(?:the )?(?:first|this|current|new) (?:track|one|tune) is|it'?s|this is|that'?s|here'?s)[\s:,]+)?"
                   r"([^.,;!?]{2,70}?)\s+by\s+([^.,;!?]{2,50})", t)
    if mb:
        title, artist = mb.group(1).strip(" ,.:-"), mb.group(2).strip(" ,.:-")
        t = t.replace(mb.group(0), " ", 1)
        head = ""
    m = None if mb else re.search(r"(?i)\b(?:next(?: one| track| up)?(?: is)?|now (?:i'?m )?(?:listening to|playing)|"
                                  r"(?:first|this|current|new) (?:track|one|tune) is|track|title)\b[\s:,.\-]*(.*)", t)
    if not mb:
        head = m.group(1) if m else ""
    cut = len(head)
    for p in STAR_PATTERNS + [re.compile(r"[.;!?](\s|$)")]:
        mm = p.search(head)
        if mm:
            cut = min(cut, mm.start())
    if not mb:
        title = head[:cut].strip(" ,.:-")
    if m:
        t = t.replace(m.group(0)[:len(m.group(0)) - len(head) + cut], " ", 1)
    if not mb and " by " in title.lower():
        i = title.lower().rfind(" by ")
        title, artist = title[:i].strip(), title[i + 4:].strip()

    # rating; "correction, two stars" takes the place of the stars said before it
    first, fix, last = t.rpartition("orrection")
    if fix and any(p.search(last) for p in STAR_PATTERNS):
        for p in STAR_PATTERNS:
            first = p.sub(" ", first)
        t = first + fix + last
    for p in STAR_PATTERNS:
        mm = p.search(t)
        if mm:
            rating = NUM.get(mm.group(1).lower())
            t = t[:mm.start()] + " " + t[mm.end():]
            break
    if rating is None and re.search(r"(?i)\b(trash|delete it|deletable)\b", t):
        rating = 1

    # genre: "genre ..." until sentence end
    mm = re.search(r"(?i)\bgenres?\b[\s:,]*([^.;!?]*)", t)
    if mm:
        genre_spec = genre_spec_from_speech(mm.group(1))
        t = t[:mm.start()] + " " + t[mm.end():]

    # letters
    tags = empty_tags()
    for mm in (SYN_RE.finditer(t) if SYN_RE else []):
        letter = SYN[mm.group(1).lower()]
        if not letter:
            continue
        clause = re.split(r"[,.;!?]", t[:mm.start()].lower())[-1]   # only words in the same clause count
        before = clause.split()[-2:]
        if any(w in NEGS for w in before):
            continue
        strong = any(w in INTENS for w in before)
        g = GROUP_OF[letter]
        if g == "energy":
            mod = ""
            if letter == "P" and (strong or re.match(r"\s*(plus|\+)", t[mm.end():], re.I)):
                mod = "+"
            if not any(c == letter for c, _ in tags["energy"]):
                tags["energy"].append([letter, mod])
        else:
            cur = tags[g].get(letter)
            tags[g][letter] = "!" if (strong or cur == "!") else ""
    if SYN_RE:                                          # "... cerebral, exclamation mark" -> C!
        for em in re.finditer(r"(?i)exclamation mark", t):
            prev = [m for m in SYN_RE.finditer(t[:em.start()]) if SYN.get(m.group(1).lower())]
            if prev:
                L = SYN[prev[-1].group(1).lower()]
                g = GROUP_OF[L]
                if g != "energy" and L in tags[g]:
                    tags[g][L] = "!"
    if re.search(r"(?i)\b(at the same time|not in between|both|mix between|combination)\b", t) and len(tags["energy"]) > 1:
        tags["ejoin"] = "&"
        tags["energy"].sort(key=lambda x: ENERGY.index(x[0]))
    elif RISING.search(t):
        tags["energy"].sort(key=lambda x: ENERGY.index(x[0]))
    elif FALLING.search(t):
        tags["energy"].sort(key=lambda x: -ENERGY.index(x[0]))
    return {"title": title, "artist": artist, "rating": rating, "tags": tags, "genre_spec": genre_spec}


HALLUCINATIONS = ("subtitles by the amara", "thank you for watching", "thanks for watching", "for watching",
                  "end of transcript",
                  "please subscribe", "transcription by", "subtitles by", "untertitel")


def is_hallucination(t):
    """Phrases Whisper invents on silence or music."""
    low = (t or "").strip().lower()
    return not low or any(h in low for h in HALLUCINATIONS)


def genre_spec_from_speech(s):
    for k, v in GENRE_ALIASES.items():
        s = re.sub(rf"(?i)\b{re.escape(k)}\b", v, s)
    items = [i.strip(" ,.") for i in re.split(r",|\band\b|\bplus\b(?!\s*$)", s, flags=re.I) if i.strip(" ,.")]
    out, changes = [], False
    for it in items:
        low = it.lower()
        mm = re.match(r"(not|no|minus|remove|without|drop)\s+(.*)", low)
        if mm:
            out.append("-" + mm.group(2).strip().title()); changes = True
            continue
        mm = re.match(r"(add|also|plus|more)\s+(.*)", low)
        if mm:
            out.append("+" + mm.group(2).strip().title()); changes = True
            continue
        out.append(it.strip().title())
    if changes:
        return "; ".join(x if x[0] in "+-" else "+" + x for x in out)
    return ", ".join(out)


def apply_genre(current, spec):
    spec = (spec or "").strip()
    if not spec:
        return current or ""
    if spec[0] not in "+-":
        return spec
    genres = [g.strip() for g in (current or "").split(",") if g.strip()]
    for op in [o.strip() for o in spec.split(";") if o.strip()]:
        name = op[1:].strip()
        if op[0] == "-":
            genres = [g for g in genres if norm(g) != norm(name) and norm(name) not in norm(g).split()]
        elif all(norm(g) != norm(name) for g in genres):
            genres.append(name)
    return ", ".join(genres)


# ---------------------------------------------------------------- library
NOISE = re.compile(r"\b(original mix|original|extended mix|remaster(ed)?|feat\.?|ft\.?)\b")


def norm(s):
    s = (s or "").lower()
    s = NOISE.sub(" ", s)
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


SPEECH_STOP = set("""next is the a an by this that it its it's track one up now playing listening to i would say
so and of in on with from is was be very really definitely kind sort bit slightly energy low medium mid high peak
ambient techno house stars star three two four five genre first second then also which feels like""".split())


def speech_parts(text):
    """(words before "by", words after "by") of the track naming, or (opening words, None) without "by"."""
    t = " ".join((text or "").split())
    m = re.search(r"(?i)\bby\b", t)
    if not m:
        return norm(" ".join(t.split()[:12])), None
    before = re.split(r"[.!?]\s", t[:m.start()])[-1].split()[-9:]
    after = re.split(r"[.!?,;]|\s(?:is|was|which|who|that|and it|feels|with|it's)\s", t[m.end():], maxsplit=1)[0].split()[:5]
    return norm(" ".join(before)), norm(" ".join(after))



def squash(s):
    return (s or "").replace(" ", "")


def sound_key(w):
    """Rough sound-alike key: misheard names usually keep their consonant skeleton."""
    w = re.sub(r"[^a-z0-9]", "", (w or "").lower())
    if not w:
        return ""
    for a, b in (("ph", "f"), ("ck", "k"), ("c", "k"), ("q", "k"), ("z", "s"), ("w", "v"), ("y", "i"), ("th", "t"), ("dt", "t")):
        w = w.replace(a, b)
    k = w[0] + re.sub(r"[aeiouh]", "", w[1:])
    return re.sub(r"(.)\1+", r"\1", k)


class Library:
    def __init__(self, path):
        self.path = Path(path)
        self.mtime = self.path.stat().st_mtime
        self.tree = ET.parse(self.path)
        self.tracks = self.tree.getroot().find("COLLECTION").findall("TRACK")
        self.by_id = {t.get("TrackID"): t for t in self.tracks}
        self._norm = [(norm(t.get("Name")), norm(t.get("Artist")), t) for t in self.tracks]

    def info(self, t):
        return {"trackid": t.get("TrackID"), "name": t.get("Name", ""), "artist": t.get("Artist", ""),
                "album": t.get("Album", ""), "genre": t.get("Genre", ""), "comment": t.get("Comments", ""),
                "rating": xml_to_stars(t.get("Rating")), "bpm": t.get("AverageBpm", ""),
                "key": t.get("Tonality", "")}

    def search(self, title, artist="", n=5):
        q, qa = norm(title), norm(artist)
        if not q and not qa:
            return []
        qw = set(q.split())
        scored = []
        for nt, na, t in self._norm:
            if qw and not (qw & set(nt.split())) and q not in nt and difflib.SequenceMatcher(None, q, nt).quick_ratio() < 0.6:
                continue
            s = 1.0 if q == nt else difflib.SequenceMatcher(None, q, nt).ratio()
            if q and nt and (q in nt or nt in q) and min(len(q), len(nt)) >= 3:
                s = max(s, 0.9)
            if qa:
                a = 1.0 if qa == na else 0.8 * difflib.SequenceMatcher(None, qa, na).ratio()
                s = 0.7 * s + 0.3 * a
            if s >= 0.5:
                scored.append((round(s, 3), t))
        scored.sort(key=lambda x: -x[0])
        return [dict(self.info(t), score=s) for s, t in scored[:n]]

    # ------------------------------------------------ finding the track you named in what you said
    def _index(self):
        if getattr(self, "_idx", None) is not None:
            return self._idx
        self._idx, self._fz = {}, []
        for i, (nt, na, t) in enumerate(self._norm):
            base = norm(re.sub(r"[(\[].*?[)\]]", " ", t.get("Name") or ""))
            arts = [a for a in (norm(x) for x in re.split(r"\s*(?:,|&| x | vs\.? | feat\.? | ft\.? | and | - )\s*", t.get("Artist") or "", flags=re.I)) if a]
            self._fz.append((squash(nt), squash(base), [squash(a) for a in arts] or [squash(na)],
                             len(nt.split()) or 1, len(base.split()) or 1))
            for w in set((nt + " " + na).split()):
                for k in (sound_key(w), w[:3]):
                    if len(k) >= 2:
                        self._idx.setdefault(k, set()).add(i)
        return self._idx

    def find_in_speech(self, text, title="", artist="", n=5):
        """Which library track did the owner name? Fuzzy and sound-alike on both title and artist,
        anywhere in the first part of the note, so misheard names ("Norbuck" = Norbak, "Agatha" = Agartha,
        "Paps" = Papps) still land. Unrated tracks get a small edge: those are the ones being rated."""
        idx = self._index()
        before, after = speech_parts(text)
        tshort = norm(title) if len((title or "").split()) <= 7 else ""
        keep = set(norm(title + " " + artist).split())

        def clean(ws, strict=False):
            return [w for w in ws.split() if w not in SPEECH_STOP or (w in keep and not strict)]
        if after is None:                       # no "X by Y": title and artist can be anywhere in the opening
            words = twords = awords = clean(before + " " + tshort)
        else:                                   # "X by Y": title before "by", artist after it
            twords, awords = clean(before + " " + tshort), clean(after, True)
            words = twords + awords
        if not words:
            return []
        cand = set()
        for w in words:
            for k in (sound_key(w), w[:3]):
                if len(k) >= 2 and len(w) >= 3:
                    cand |= idx.get(k, set())
        # the app's own guess at title/artist only helps when it's short (else it grabbed half a sentence)
        artist = re.split(r"(?i)[.,;!?]|\s(?:is|was|which|who|that|and it|feels|with|it's|gets)\s", artist or "")[0]
        hint = (squash(norm(title)) if len((title or "").split()) <= 7 else "",
                squash(norm(artist)) if len(artist.split()) <= 5 else "")

        def best(target, nwords, ws, sound=False):
            if not target:
                return 0.0
            top = 0.0
            tk = sound_key(target)
            for L in {max(1, nwords - 1), nwords, nwords + 1}:
                for i in range(0, max(1, len(ws) - L + 1)):
                    w = "".join(ws[i:i + L])
                    if abs(len(w) - len(target)) > max(3, len(target) // 2):
                        continue
                    r = max(difflib.SequenceMatcher(None, w, target).ratio(),
                            0.9 * difflib.SequenceMatcher(None, sound_key(w), tk).ratio() if sound and len(tk) >= 4 else 0)
                    if r > top:
                        top = r
            return top

        scored = []
        for i in cand:
            full, base, arts, nfull, nbase = self._fz[i]
            ts = max(best(full, nfull, twords), 0.93 * best(base, nbase, twords) if base != full else 0.0)
            if hint[0]:
                ts = max(ts, difflib.SequenceMatcher(None, hint[0], full).ratio(),
                         0.93 * difflib.SequenceMatcher(None, hint[0], base).ratio())
            if ts < 0.7 or (len(full) <= 3 and ts < 1):
                continue
            asc = max(best(a, max(1, len(a) // 6), awords, True) for a in arts)
            if hint[1]:
                asc = max([asc] + [difflib.SequenceMatcher(None, hint[1], a).ratio() for a in arts])
            sc = 0.5 * ts + 0.5 * asc
            if asc < 0.6:                  # a title alone is not enough: plain words ("Inside", "Time") are everywhere
                sc -= 0.1
            t = self._norm[i][2]
            if xml_to_stars(t.get("Rating")) == 0:
                sc += 0.03
            scored.append((round(sc, 3), t, round(ts, 3), round(asc, 3)))
        scored.sort(key=lambda x: -x[0])
        out, seen = [], set()
        for sc, t, ts, asc in scored:
            key = (norm(t.get("Name")), norm(t.get("Artist")))
            if key in seen:            # same track twice in the collection (two files): keep the best one
                continue
            seen.add(key)
            out.append(dict(self.info(t), score=sc, ts=ts, asc=asc))
            if len(out) >= n:
                break
        return out

    @staticmethod
    def sure_speech(cands):
        """Clear winner from find_in_speech, or None (then the owner picks in SORT)."""
        if not cands:
            return None
        top = cands[0]
        if min(top.get("ts", 1), top.get("asc", 1)) < 0.7:     # title AND artist must both sound right
            return None
        if len(cands) == 1:
            return top if top["score"] >= 0.72 else None
        gap = top["score"] - cands[1]["score"]
        same_artist = norm(top["artist"]) == norm(cands[1]["artist"])
        if top["score"] >= 0.8 and gap >= (0.03 if same_artist else 0.08):
            return top
        if top["score"] >= 0.72 and gap >= 0.12:
            return top
        return None

    @staticmethod
    def sure(cands):
        """The single clear winner, or None."""
        if not cands or cands[0]["score"] < 0.8:
            return None
        if len(cands) > 1 and cands[1]["score"] >= 0.8 and cands[0]["score"] - cands[1]["score"] < 0.08:
            return None
        return cands[0]

    def health(self):
        st = {"total": len(self.tracks), "rated": 0, "tagged": 0, "complete": 0, "fix": 0,
              "junk": 0, "empty": 0, "stars": [0] * 6}
        issues = []
        for t in self.tracks:
            r = xml_to_stars(t.get("Rating"))
            st["stars"][r] += 1
            if r:
                st["rated"] += 1
            c = (t.get("Comments") or "").strip()
            if not c:
                st["empty"] += 1
                continue
            if not is_tag_like(c):
                if is_own_note(c):              # "delete", "deletable", "delete?": the owner's own notes, never cleared
                    st["notes"] = st.get("notes", 0) + 1
                    issues.append({"kind": "note", **self.info(t), "fixed": c})
                    continue
                st["junk"] += 1
                issues.append({"kind": "junk", **self.info(t), "fixed": ""})
                continue
            tags, probs = parse_tags(c)
            st["tagged"] += 1
            if tags["energy"] and tags["vibe"]:
                st["complete"] += 1
            canon = format_tags(tags)
            if probs or canon != c:
                st["fix"] += 1
                issues.append({"kind": "format", **self.info(t), "fixed": canon, "problems": probs})
            elif not (tags["energy"] and tags["vibe"]):
                issues.append({"kind": "incomplete", **self.info(t), "fixed": canon})
        return st, issues


# ---------------------------------------------------------------- want list (digging list)
def _base_title(t):
    return norm(re.sub(r"[(\[].*?[)\]]|\s-\s.*$", " ", t or ""))


def _artists(a):
    return [norm(x) for x in re.split(r"\s*(?:,|&| x | vs\.? | feat\.? | ft\.? | and | b2b )\s*", a or "", flags=re.I) if norm(x)]


def _sim(a, b):
    return difflib.SequenceMatcher(None, a.replace(" ", ""), b.replace(" ", "")).ratio()


def find_exact(lib, artist, title):
    """A track named by its real metadata (TIDAL, Shazam) in the collection: (track, same_version) or (None, False)."""
    if getattr(lib, "_tidx", None) is None:
        lib._tidx, lib._aidx = {}, {}
        for t in lib.tracks:
            for w in set(_base_title(t.get("Name")).split()):
                lib._tidx.setdefault(w, []).append(t)
            lib._aidx.setdefault(norm(t.get("Album")), []).append(t)
    qb, qf, qa = _base_title(title), norm(title), _artists(artist)
    best = None
    for t in {id(t): t for w in qb.split() for t in lib._tidx.get(w, [])}.values():
        tb = _base_title(t.get("Name"))
        bs = _sim(qb, tb)
        if bs < 0.85:
            continue
        ta = _artists(t.get("Artist")) or [norm(t.get("Artist"))]
        a_s = max([_sim(x, y) for x in qa for y in ta] + [_sim(" ".join(qa), " ".join(ta))])
        if a_s < 0.8:
            continue
        same = _sim(qf, norm(t.get("Name"))) >= 0.9
        sc = bs + a_s + (0.5 if same else 0)
        if best is None or sc > best[0]:
            best = (sc, t, same)
    return (best[1], best[2]) if best else (None, False)


def build_wants(lib, csv_path, ticks):
    """TIDAL playlist export (one row per track, with album fields) -> albums to dig for.
    status: have (in the collection) / part (some of it) / got (ticked by the owner: bought, not imported yet) / dig."""
    rows = list(csv.DictReader(open(csv_path, encoding="utf-8-sig")))
    albums = {}
    for r in rows:
        alb = (r.get("album") or "").strip() or r.get("title", "")
        aart = (r.get("album_artist") or "").strip() or r.get("artist", "")
        key = r.get("album_id") or (norm(aart) + "|" + norm(alb))
        a = albums.get(key)
        if a is None:
            va = norm(aart) in ("various artists", "various", "va") or (r.get("album_type") or "").upper() == "COMPILATION"
            a = albums[key] = {"key": key, "album": alb, "artist": "Various Artists" if va else aart, "va": va,
                               "type": (r.get("album_type") or "").upper(), "year": r.get("album_year", ""),
                               "ntracks": r.get("album_tracks", ""), "url": r.get("album_url", ""),
                               "tracks": [], "first": int(r.get("position") or 0)}
        t, same = (find_exact(lib, r.get("artist", ""), r.get("title", "")) if lib else (None, False))
        a["tracks"].append({"artist": r.get("artist", ""), "title": r.get("title", ""),
                            "own": ("yes" if same else "version") if t is not None else "",
                            "coll": f'{t.get("Artist")} - {t.get("Name")}' if t is not None else "",
                            "stars": xml_to_stars(t.get("Rating")) if t is not None else None})
    out = []
    for a in albums.values():
        in_coll = []
        if lib is not None:
            na = norm(a["album"])
            if na:
                in_coll = [t for t in getattr(lib, "_aidx", {}).get(na, [])
                           if a["va"] or any(_sim(x, y) >= 0.8 for x in _artists(a["artist"]) for y in _artists(t.get("Artist")) or [""])]
        owned = sum(1 for t in a["tracks"] if t["own"] == "yes")
        a["in_coll"] = len(in_coll)
        a["owned"] = owned
        try:
            full = int(a["ntracks"] or 0)
        except ValueError:
            full = 0
        if owned == len(a["tracks"]) or (full and len(in_coll) >= max(1, int(full * 0.8))):
            a["status"] = "have"
        elif owned or in_coll:
            a["status"] = "part"
        else:
            a["status"] = "dig"
        if ticks.get(a["key"]) and a["status"] != "have":
            a["status"] = "got"
        a["got_on"] = ticks.get(a["key"], "")
        q = a["album"] if a["va"] else f'{a["artist"]} {a["album"]}'
        a["q"] = re.sub(r"\s+", " ", re.sub(r"[(\[].*?[)\]]", " ", q)).strip()
        out.append(a)
    out.sort(key=lambda a: a["first"])
    return out


def find_library(in_dir):
    """Newest Rekordbox collection XML in IN."""
    best = None
    for p in Path(in_dir).glob("*.xml"):
        try:
            with open(p, "rb") as f:
                head = f.read(2000)
        except OSError:
            continue
        if b"DJ_PLAYLISTS" in head and (best is None or p.stat().st_mtime > best.stat().st_mtime):
            best = p
    return best


def build_import_xml(lib, updates, out_path, playlist_name, extra_playlists=None):
    """updates: list of {trackid, rating|None, comment|None, genre|None}
    extra_playlists: {name: [trackid, ...]} - e.g. tracks whose beat grid the owner wants to fix in Rekordbox"""
    root = ET.Element("DJ_PLAYLISTS", Version="1.0.0")
    ET.SubElement(root, "PRODUCT", Name="rekordbox", Version="6.0.0", Company="AlphaTheta")
    coll = ET.SubElement(root, "COLLECTION", Entries="0")
    pls = ET.SubElement(root, "PLAYLISTS")
    rootnode = ET.SubElement(pls, "NODE", Type="0", Name="ROOT", Count="1")
    pl = ET.SubElement(rootnode, "NODE", Name=playlist_name, Type="1", KeyType="0", Entries="0")
    seen, n = set(), 0
    for u in updates:
        t = lib.by_id.get(u["trackid"])
        if t is None or u["trackid"] in seen:
            continue
        seen.add(u["trackid"])
        new = ET.fromstring(ET.tostring(t))        # full copy keeps cues, grid, key, everything
        if u.get("rating") is not None:
            new.set("Rating", str(RATING_TO_XML[max(0, min(5, int(u["rating"])))]))
        if u.get("comment") is not None:
            new.set("Comments", u["comment"])
        if u.get("genre") is not None:
            new.set("Genre", u["genre"])
        coll.append(new)
        ET.SubElement(pl, "TRACK", Key=u["trackid"])
        n += 1
    for name, ids in (extra_playlists or {}).items():
        ids = [i for i in dict.fromkeys(ids) if i in seen]
        if ids:
            xp = ET.SubElement(rootnode, "NODE", Name=name, Type="1", KeyType="0", Entries=str(len(ids)))
            for i in ids:
                ET.SubElement(xp, "TRACK", Key=i)
            rootnode.set("Count", str(len(list(rootnode))))
    coll.set("Entries", str(n))
    pl.set("Entries", str(n))
    ET.indent(root)
    ET.ElementTree(root).write(out_path, encoding="UTF-8", xml_declaration=True)
    return n


# ---------------------------------------------------------------- Claude round trip
def _legend_line():
    return "  ".join(f"{k}={v}" for k, v in LEGEND.items()) or "(legend not loaded - connect the phone link / GitHub in Crate Boy)"


def claude_prompt(cards):
    lines = [
        "Crate Boy notes - translate into my Rekordbox tags.",
        f"Legend: {_legend_line()}",
        "Format: ENERGY / VIBES / ELEMENTS / ROLE, letters joined by '-'. Vibes in order W-D-I-F-U-S-C-G-Q-@-T-Y. "
        "Elements $-X-V. Roles O-B-R-E. Leave out empty segments.",
        *RULES,
        "Return ONLY a CSV code block with header: id,title,artist,rating,comment,genre",
        "",
    ]
    for c in cards:
        lines.append(f"{c['id']} | {c.get('t', '')} | {c['text']}")
    return "\n".join(lines)


def claude_prompt_full(notes):
    """Whole transcript -> one prompt. Claude finds the tracks, merges add-ons and corrections."""
    lines = [
        "CRATE BOY - full transcript of a listening/DJ session. Turn it into one row per track for my Rekordbox tags.",
        f"Legend: {_legend_line()}",
        "Tag format: ENERGY / VIBES / ELEMENTS / ROLE, letters joined by '-'. Vibes in order W-D-I-F-U-S-C-G-Q-@-T-Y. "
        "Elements $-X-V. Roles O-B-R-E. Leave out empty segments.",
        *RULES,
        "Lines starting with [TAPPED] were entered by tapping on the phone: copy their title, artist, rating, tags and "
        "genre exactly. Their 'Misc' text is my free description: add a letter from it only if it clearly says so, and "
        "mention that in note.",
        "Return ONLY a CSV code block with header: title,artist,rating,comment,genre,times,note",
        "times = the timestamps of every line you used for that track, space-separated. note = short, only if something is unclear.",
        "",
        "TRANSCRIPT:",
    ]
    for t, txt in notes:
        lines.append(f"[{t}] {txt}")
    return "\n".join(lines)


def parse_claude_tracks(text):
    """Claude's per-track CSV (rebuild mode) -> list of card fields, or None if it isn't that format."""
    text = re.sub(r"```[a-zA-Z]*", "", text or "")
    m = re.search(r"(?im)^\s*title\s*,\s*artist\s*,", text)
    if not m:
        return None
    rows = list(csv.DictReader(io.StringIO(text[m.start():].strip())))
    out = []
    for r in rows:
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items() if k}
        if not (r.get("title") or r.get("comment")):
            continue
        rating = r.get("rating", "")
        out.append({
            "title": r.get("title", ""), "artist": r.get("artist", ""),
            "rating": int(float(rating)) if re.fullmatch(r"\d+(\.\d+)?", rating) else None,
            "tags": parse_tags(r.get("comment", ""))[0], "genre_spec": r.get("genre", ""),
            "times": r.get("times", "").split(), "note": r.get("note", ""),
        })
    return out


def parse_claude_csv(text):
    text = re.sub(r"```[a-zA-Z]*", "", text or "")
    start = text.lower().find("id,")
    if start < 0:
        raise ValueError("No CSV header 'id,title,...' found in the pasted text.")
    rows = list(csv.DictReader(io.StringIO(text[start:].strip())))
    out = {}
    for r in rows:
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
        if not r.get("id"):
            continue
        rating = r.get("rating", "")
        out[r["id"]] = {
            "title": r.get("title", ""), "artist": r.get("artist", ""),
            "rating": int(float(rating)) if re.fullmatch(r"\d+(\.\d+)?", rating) else None,
            "tags": parse_tags(r.get("comment", ""))[0], "genre_spec": r.get("genre", ""),
        }
    return out


# ---------------------------------------------------------------- small persistence helpers
class DamagedFile(Exception):
    pass


DAMAGED = set()            # data files that exist but cannot be read: never taken for empty, never written over


def load_json(p, default):
    """The default is only for a file that does not exist yet."""
    p = Path(p)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        DAMAGED.discard(p)
        return default
    except ValueError:
        DAMAGED.add(p)
        raise DamagedFile(f"{p.name} is damaged. It is kept as it is and nothing was written over it.")
    except OSError as ex:
        raise DamagedFile(f"{p.name} could not be read ({ex.strerror}). Nothing was changed.")
    DAMAGED.discard(p)
    return data


def save_json(p, data):
    p = Path(p)
    if p in DAMAGED:
        raise DamagedFile(f"{p.name} is damaged and was not written over.")
    tmp = p.with_suffix(p.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=1))
        f.flush()
        os.fsync(f.fileno())           # really on the disk before it replaces the old file (power cut)
    tmp.replace(p)


def today():
    return dt.date.today().isoformat()
