"""A small encrypted database in Rekordbox 6/7's format, with invented tracks, only for the tests.
Run: python fake_rekordbox.py master.db '[["1","Title","Artist","comment",stars,"C:/path.mp3"]]' (again to change it)"""
import json
import sys


def write(path, rows):
    """Returns the open connection: what was written still sits in the -wal file, as with a running Rekordbox."""
    from pyrekordbox.masterdb.database import BLOB, deobfuscate
    from sqlcipher3 import dbapi2
    c = dbapi2.connect(str(path))
    c.execute(f"pragma key='{deobfuscate(BLOB)}'")
    c.execute("pragma journal_mode=wal")
    c.executescript("""create table if not exists djmdArtist(ID primary key, Name); create table if not exists djmdAlbum(ID, Name);
        create table if not exists djmdGenre(ID, Name); create table if not exists djmdKey(ID, ScaleName);
        create table if not exists djmdContent(ID primary key, Title, ArtistID, AlbumID, GenreID, KeyID, Commnt, Rating, BPM, FolderPath, StockDate, Length, rb_local_deleted);""")
    for i, title, artist, comment, stars, file in rows:
        c.execute("insert or replace into djmdArtist values(?,?)", (artist, artist))
        c.execute("insert or replace into djmdContent values(?,?,?,null,null,null,?,?,12800,?,'2030-01-01',300,?)", (i, title, artist, comment, abs(stars), file, int(stars < 0)))
    c.commit()
    return c


if __name__ == "__main__":
    write(sys.argv[1], json.loads(sys.argv[2])).close()
