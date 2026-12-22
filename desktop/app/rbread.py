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
from pathlib import Path

PACKAGE = "pyrekordbox==0.5.0"
FIELDS = ("id", "Name", "Artist", "Album", "Genre", "Comments", "Rating", "AverageBpm", "Tonality", "path", "DateAdded", "TotalTime")
SQL = """select c.ID, c.Title, a.Name, b.Name, g.Name, c.Commnt, c.Rating, c.BPM, k.ScaleName, c.FolderPath, c.StockDate, c.Length
from djmdContent c left join djmdArtist a on a.ID = c.ArtistID left join djmdAlbum b on b.ID = c.AlbumID
left join djmdGenre g on g.ID = c.GenreID left join djmdKey k on k.ID = c.KeyID
where ifnull(c.rb_local_deleted, 0) = 0 and ifnull(c.FolderPath, '') <> ''"""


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
            return [list(r) for r in d.session.execute(text(SQL))]
        finally:
            d.close()
            d.engine.dispose()


if __name__ == "__main__":
    try:
        res = {"rows": read(sys.argv[1])}
    except ImportError as ex:
        res = {"error": f"the reader is not installed ({ex})", "install": True}
    except Exception as ex:
        res = {"error": str(ex).splitlines()[0][:200] if str(ex) else type(ex).__name__}
    Path(sys.argv[2]).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
