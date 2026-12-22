"""A small encrypted database in Rekordbox 6/7's format, with invented tracks, only for the tests.
Run: python fake_rekordbox.py master.db '[["1","Title","Artist","comment",stars,"C:/path.mp3"]]' (again to change it)"""
import json
import sys


def write(path, rows, lists=()):
    """Returns the open connection: what was written still sits in the -wal file, as with a running Rekordbox."""
    from pyrekordbox.masterdb.database import BLOB, deobfuscate
    from sqlcipher3 import dbapi2
    c = dbapi2.connect(str(path))
    c.execute(f"pragma key='{deobfuscate(BLOB)}'")
    c.execute("pragma journal_mode=wal")
    c.executescript("""create table if not exists djmdArtist(ID primary key, Name); create table if not exists djmdAlbum(ID, Name, AlbumArtistID);
        create table if not exists djmdGenre(ID, Name); create table if not exists djmdKey(ID, ScaleName); create table if not exists djmdLabel(ID, Name);
        create table if not exists djmdContent(ID primary key, Title, ArtistID, AlbumID, GenreID, KeyID, LabelID, OrgArtistID, ComposerID, RemixerID, Commnt, Rating, BPM,
          FolderPath, FileNameL, StockDate, created_at, ReleaseDate, ReleaseYear, ColorID, DJPlayCount, Length, FileSize, rb_local_deleted);
        create table if not exists djmdPlaylist(ID primary key, Seq, Name, Attribute, ParentID, SmartList, rb_local_deleted);
        create table if not exists djmdSongPlaylist(PlaylistID, ContentID, rb_local_deleted); create table if not exists djmdSongMyTag(MyTagID, ContentID, rb_local_deleted);""")
    for i, title, artist, comment, stars, file in rows:
        c.execute("insert or replace into djmdArtist values(?,?)", (artist, artist))
        c.execute("""insert or replace into djmdContent(ID, Title, ArtistID, Commnt, Rating, BPM, FolderPath, FileNameL, StockDate, created_at, Length, FileSize, rb_local_deleted)
            values(?,?,?,?,?,12800,?,?,?,?,300,?,?)""", (i, title, artist, comment, abs(stars), file, file.split("/")[-1], f"2030-01-{int(i) % 28 + 1:02}", "2030-01-01 10:00:00", 9_000_000, int(stars < 0)))
    for k, (pid, name, rules) in enumerate(lists):          # rules: [(property, operator, left)], all have to fit
        smart = '<NODE Id="1" LogicalOperator="1" AutomaticUpdate="1">' + "".join(
            f'<CONDITION PropertyName="{p}" Operator="{o}" ValueUnit="" ValueLeft="{v}" ValueRight=""/>' for p, o, v in rules) + "</NODE>"
        c.execute("insert or replace into djmdPlaylist values(?,?,?,4,'root',?,0)", (pid, k, name, smart))
    c.commit()
    return c


if __name__ == "__main__":
    write(sys.argv[1], json.loads(sys.argv[2]), json.loads(sys.argv[3]) if len(sys.argv) > 3 else ()).close()
