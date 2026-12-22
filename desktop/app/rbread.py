"""
Reads the track list out of Rekordbox 6/7's own database, so nobody has to export it first.

It only ever opens a COPY, made in a temporary folder and deleted afterwards. Rekordbox's file is never opened by a
database program, never locked and never written. Cues and beat grids are not read: the import file still has to be
made from a real export, or the import would wipe them.

Runs as its own process (python rbread.py <master.db> <result.json>): whatever goes wrong here cannot take the app down.
Needs pyrekordbox, a free and unofficial library that knows the format.
"""
import json
import shutil
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

PACKAGE = "pyrekordbox==0.5.0"
FIELDS = ("id", "Name", "Artist", "Album", "Genre", "Comments", "Rating", "AverageBpm", "Tonality", "path", "DateAdded", "TotalTime", "Size", "Year")
SQL = """select c.ID, c.Title, a.Name, b.Name, g.Name, c.Commnt, c.Rating, c.BPM, k.ScaleName, c.FolderPath, c.StockDate, c.Length, c.FileSize, c.ReleaseYear
from djmdContent c left join djmdArtist a on a.ID = c.ArtistID left join djmdAlbum b on b.ID = c.AlbumID
left join djmdGenre g on g.ID = c.GenreID left join djmdKey k on k.ID = c.KeyID
where ifnull(c.rb_local_deleted, 0) = 0 and ifnull(c.FolderPath, '') <> ''"""


# what a smart playlist can ask for, by Rekordbox's own names (values as text or number, empty fields as "")
SMART_SQL = """select c.ID, a.Name artist, b.Name album, ba.Name albumArtist, oa.Name originalArtist, c.BPM bpm, c.ColorID grouping, c.Commnt comments,
co.Name producer, c.StockDate stockDate, c.created_at dateCreated, c.DJPlayCount counter, c.FileNameL fileName, g.Name genre, k.ScaleName key,
l.Name label, c.Rating rating, c.ReleaseDate dateReleased, r.Name remixedBy, c.Length duration, c.Title name, c.ReleaseYear year
from djmdContent c left join djmdArtist a on a.ID = c.ArtistID left join djmdAlbum b on b.ID = c.AlbumID left join djmdArtist ba on ba.ID = b.AlbumArtistID
left join djmdArtist oa on oa.ID = c.OrgArtistID left join djmdArtist co on co.ID = c.ComposerID left join djmdArtist r on r.ID = c.RemixerID
left join djmdGenre g on g.ID = c.GenreID left join djmdKey k on k.ID = c.KeyID left join djmdLabel l on l.ID = c.LabelID
where ifnull(c.rb_local_deleted, 0) = 0"""
NUMBERS = ("bpm", "counter", "rating", "duration", "year")
DATES = ("stockDate", "dateCreated", "dateReleased")


def fits(have, prop, op, unit, left, right, now=None):
    """One rule of a smart playlist against one value. op: 1 is, 2 is not, 3 >, 4 <, 5 between, 6 in the last, 7 not in
    the last, 8 contains, 9 contains not, 10 starts with, 11 ends with."""
    if prop == "myTag":
        return (str(int(left) % 2**32) in have) == (op == 8)
    if op in (6, 7):
        days = int(left) * {"day": 1, "week": 7, "month": 30.44, "year": 365.25}[unit]
        since = ((now or datetime.now()) - timedelta(days=days)).strftime("%Y-%m-%d")
        return bool(have) and (str(have)[:10] >= since) == (op == 6)
    if prop in NUMBERS:
        num = lambda v: float(v or 0) * (100 if prop == "bpm" and float(v or 0) < 1000 else 1)      # stored as 12800
        a, b, c = num(have), num(left), num(right)
    else:
        a, b, c = (str(v or "")[:10 if prop in DATES else None].lower() for v in (have, left, right))
    return {1: lambda: a == b, 2: lambda: a != b, 3: lambda: a > b, 4: lambda: a < b, 5: lambda: b <= a <= c, 8: lambda: b in a,
            9: lambda: b not in a, 10: lambda: a.startswith(b), 11: lambda: a.endswith(b)}[op]()


def playlists(session, text):
    """Every playlist with the tracks in it. Smart ones hold only rules, which are worked out here."""
    from pyrekordbox.masterdb.smartlist import SmartList
    plain, tags, out = {}, {}, []
    for pid, cid in session.execute(text("select PlaylistID, ContentID from djmdSongPlaylist where ifnull(rb_local_deleted, 0) = 0")):
        plain.setdefault(str(pid), []).append(str(cid))
    for cid, tid in session.execute(text("select ContentID, MyTagID from djmdSongMyTag where ifnull(rb_local_deleted, 0) = 0")):
        tags.setdefault(str(cid), set()).add(str(tid))
    tracks = [dict(r._mapping) for r in session.execute(text(SMART_SQL))]
    for t in tracks:
        t["myTag"] = tags.get(str(t["ID"]), set())
    rows = session.execute(text("select ID, Name, Attribute, ParentID, SmartList from djmdPlaylist where ifnull(rb_local_deleted, 0) = 0 order by Seq")).fetchall()
    names = {str(r[0]): (r[1], str(r[3])) for r in rows}
    for pid, name, kind, parent, rules in rows:
        if kind not in (0, 4):
            continue
        p = {"id": str(pid), "name": name or "", "folder": names.get(str(parent), ("", ""))[0] or "", "smart": kind == 4, "ids": plain.get(str(pid), []), "error": ""}
        if kind == 4:
            try:
                s = SmartList()
                s.parse(rules)
                if not s.conditions or any(c.property not in tracks[0] for c in s.conditions if tracks):
                    raise ValueError("it uses a rule I do not know")
                every = all if s.logical_operator == 1 else any
                p["ids"] = [str(t["ID"]) for t in tracks if every(fits(t[c.property], c.property, c.operator, c.unit, c.value_left, c.value_right) for c in s.conditions)]
            except Exception as ex:
                p.update(ids=[], error=str(ex).splitlines()[0][:120] if str(ex) else type(ex).__name__)
        out.append(p)
    return out


def signature(db):
    """Changes whenever Rekordbox wrote something (new things sit in the -wal file first)."""
    out = []
    for p in (Path(db), Path(str(db) + "-wal")):
        try:
            st = p.stat()
            out.append((st.st_mtime, st.st_size))
        except OSError:
            out.append(None)
    return out


def copy_db(db, to):
    """A copy in one piece: if Rekordbox wrote meanwhile, copy again."""
    for _ in range(5):
        before = signature(db)
        shutil.copyfile(db, to)
        wal = Path(str(to) + "-wal")
        wal.unlink(missing_ok=True)
        if before[1] is not None:
            shutil.copyfile(str(db) + "-wal", wal)
        if signature(db) == before:
            return
        time.sleep(1)
    raise RuntimeError("Rekordbox is busy writing, trying again later")


def read(db):
    from pyrekordbox import MasterDatabase
    from sqlalchemy import text
    with tempfile.TemporaryDirectory(prefix="crateboy-rb-", ignore_cleanup_errors=True) as tmp:
        c = Path(tmp) / "master.db"
        copy_db(db, c)
        d = MasterDatabase(path=c)
        try:
            res = {"rows": [list(r) for r in d.session.execute(text(SQL))], "lists": []}
            try:
                res["lists"] = playlists(d.session, text)
            except Exception as ex:                     # the collection is worth more than the playlists
                res["lists_error"] = str(ex).splitlines()[0][:200]
            return res
        finally:
            d.close()
            d.engine.dispose()


if __name__ == "__main__":
    try:
        res = read(sys.argv[1])
    except ImportError as ex:
        res = {"error": f"the reader is not installed ({ex})", "install": True}
    except Exception as ex:
        res = {"error": str(ex).splitlines()[0][:200] if str(ex) else type(ex).__name__}
    Path(sys.argv[2]).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
