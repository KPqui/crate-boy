"""Phone link and rating folder of the PC app, with invented data. Run: python -m unittest discover tests"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
import zipfile
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
TMP = Path(tempfile.mkdtemp(prefix="crateboy-test-"))
shutil.copytree(HERE.parent / "desktop" / "app", TMP / "cb" / "app", ignore=shutil.ignore_patterns(".venv", "__pycache__"))
sys.path[:0] = [str(HERE), str(TMP / "cb" / "app")]
import fake_github  # noqa: E402

REPO = fake_github.Repo()
GH = fake_github.serve(REPO)
threading.Thread(target=GH.serve_forever, daemon=True).start()
os.environ["CRATEBOY_GH_API"] = f"http://127.0.0.1:{GH.server_port}"
_out = sys.stdout, sys.stderr
import server as S  # noqa: E402
sys.stdout, sys.stderr = _out


def tap(i, **kw):
    d = {"kind": "tap", "id": f"2030010112000{i}aaaa", "recordedAt": "2030-01-01T12:00:00Z", "title": f"Track {i}", "artist": "Nobody", "rating": 4, "comment": ""}
    d.update(kw)
    REPO.inbox[f"inbox/tap_{d['id']}.json"] = json.dumps(d).encode()
    return "tap_" + d["id"]


def tearDownModule():
    GH.shutdown()
    shutil.rmtree(TMP, ignore_errors=True)


class PhoneLink(unittest.TestCase):
    def setUp(self):
        REPO.__init__()
        REPO.main["legend.json"] = b"{}"
        for f in (S.SEEN_FILE, S.PHONE_LOG, S.INBOX):
            f.unlink(missing_ok=True)
        S.PHONE_Q.clear()
        S.PC_STATUS.update(h="", t=0)
        S.LINK["problems"] = []
        S.E.save_json(S.DATA / "settings.json", {"github": {"owner": "o", "repo": "r", "token": "t"}})
        self._load = S.E.load_private
        S.E.load_private = lambda p: None

    def tearDown(self):
        S.E.load_private = self._load

    def titles(self):
        return [i["tap"]["title"] for i in S.inbox()]

    def test_ratings_arrive_and_are_reported_back(self):
        names = [tap(i) for i in range(3)]
        S.link_round()
        self.assertEqual(self.titles(), ["Track 0", "Track 1", "Track 2"])
        self.assertEqual(list(REPO.inbox), [".keep"])
        st = json.loads(REPO.main["pc_status.json"])
        self.assertEqual(st["got"], names)
        self.assertEqual(S.LINK["state"], "ok")
        S.link_round()
        self.assertEqual(len(self.titles()), 3)

    def test_broken_legend_does_not_stop_the_ratings(self):
        REPO.main["legend.json"] = b"{ not json"
        tap(1)
        S.link_round()
        self.assertEqual(self.titles(), ["Track 1"])
        self.assertEqual(S.LINK["state"], "error")
        self.assertIn("Legend", S.LINK["msg"])

    def test_one_bad_item_stays_in_the_inbox_and_the_rest_arrives(self):
        REPO.inbox["inbox/tap_20300101110000bad0.json"] = b"{ broken"
        notitle = tap(1, title="")
        tap(2)
        S.link_round()
        self.assertEqual(self.titles(), ["Track 2"])
        self.assertEqual(sorted(REPO.inbox), [".keep", "inbox/tap_20300101110000bad0.json", f"inbox/{notitle}.json"])
        self.assertEqual(len(json.loads(REPO.main["pc_status.json"])["failed"]), 2)
        self.assertEqual(S.link_info()["failed"], 2)

    def test_connection_error_is_shown_and_nothing_is_lost(self):
        tap(1)
        REPO.fail["/git/trees/inbox"] = 401
        S.link_round()
        self.assertIn("token is wrong or expired", S.LINK["msg"])
        self.assertEqual(len(REPO.inbox), 2)
        REPO.fail.clear()
        S.link_round()
        self.assertEqual((self.titles(), S.LINK["state"]), (["Track 1"], "ok"))

    def test_recording_survives_closing_the_app_before_it_was_written_down(self):
        REPO.inbox["inbox/note_20300101120000abcd.webm"] = b"sound"
        REPO.inbox["inbox/note_20300101120000abcd.json"] = json.dumps({"kind": "note"}).encode()
        S.link_round()
        S.PHONE_Q.clear()                       # the app closes here
        S.phone_resume()
        self.assertEqual([p.name for p, _ in S.PHONE_Q], ["note_20300101120000abcd.webm"])

    def test_cut_off_download_is_fetched_again(self):
        REPO.inbox["inbox/note_20300101120001abcd.webm"] = b"whole sound"
        REPO.inbox["inbox/note_20300101120001abcd.json"] = json.dumps({"kind": "note"}).encode()
        (S.PHONE / "note_20300101120001abcd.webm").write_bytes(b"who")
        S.link_round()
        self.assertEqual((S.PHONE / "note_20300101120001abcd.webm").read_bytes(), b"whole sound")


    def test_fix_last_takes_the_place_of_the_first_try(self):
        first = tap(1, rating=2)
        S.link_round()
        tap(2, title="Track 1", rating=5, fixes=first[4:])
        S.link_round()
        self.assertEqual([(i["tap"]["title"], i["tap"]["rating"]) for i in S.inbox()], [("Track 1", 5)])

    def test_damaged_notes_stop_the_pickup_and_keep_everything(self):
        S.INBOX.write_text('[{"id": "a"')
        tap(1)
        S.link_round()
        self.assertEqual(S.INBOX.read_text(), '[{"id": "a"')
        self.assertEqual(len(REPO.inbox), 2)
        self.assertEqual(S.damaged(), ["inbox.json"])
        with self.assertRaises(S.E.DamagedFile):
            S.E.save_json(S.INBOX, [])
        S.INBOX.write_text("[]")                # put back: goes on by itself
        self.assertEqual(S.damaged(), [])
        S.link_round()
        self.assertEqual(self.titles(), ["Track 1"])


class NewestRating(unittest.TestCase):
    def setUp(self):
        for f in [*S.SESS.glob("*.json"), S.DATA / "pending.json", S.DATA / "history.csv", *S.IN.glob("*.xml")]:
            f.unlink(missing_ok=True)
        (S.IN / "c.xml").write_text('<DJ_PLAYLISTS Version="1.0.0"><COLLECTION><TRACK TrackID="1" Name="A" Artist="B" Rating="0" Comments="old" Genre="Dub"/></COLLECTION></DJ_PLAYLISTS>')
        S.library(reload=True)

    def session(self, sid, created, *cards):
        S.E.save_json(S.SESS / f"{sid}.json", {"id": sid, "name": sid, "created": created, "source": "x", "cards": [
            {"id": f"{sid}{n}", "t": "", "text": "", "status": "keep", "exported": False, "tags": S.E.empty_tags(), "genre_spec": "",
             "match": {"trackid": "1"}, "rating": None, **c} for n, c in enumerate(cards)]})

    def burn(self):
        r = S.export([])
        t = S.E.Library(r["path"]).by_id["1"] if r["path"] else None
        return r["ratings"].get("1"), t is not None and t.get("Genre")

    def test_newest_wins_whatever_the_order_of_files(self):
        self.session("a", "2030-01-05T10:00", {"t": "01.01 10:00:00", "rating": 2, "genre_spec": "House"}, {"t": "03.01 10:00:00", "rating": 5})
        self.session("b", "2030-01-04T10:00", {"t": "02.01 10:00:00", "rating": 3})
        self.assertEqual(self.burn(), (5, "House"))        # stars from the newest, genre from the only one that has it

    def test_an_old_card_burned_late_does_not_undo_a_newer_one(self):
        self.session("a", "2030-01-02T10:00", {"rating": 5, "exported": True})
        self.session("b", "2030-01-01T10:00", {"rating": 2})
        self.assertEqual(self.burn()[0], None)

    def test_new_rating_after_a_burn_goes_through(self):
        self.session("a", "2030-01-01T10:00", {"rating": 2, "exported": True})
        self.session("b", "2030-01-02T10:00", {"rating": 5})
        self.assertEqual(self.burn()[0], 5)

    def test_a_fix_also_takes_things_out(self):
        self.session("a", "2030-01-01T10:00", {"rating": 2, "genre_spec": "House"})
        self.session("b", "2030-01-02T10:00", {"rating": 4, "fix": True})
        self.assertEqual(self.burn(), (4, "Dub"))

    def test_pending_card_from_an_older_version_is_not_blocked_by_its_own_original(self):
        self.session("a", "2030-01-01T10:00", {"id": "same", "rating": 4, "exported": True})
        S.E.save_json(S.DATA / "pending.json", [{"id": "same", "t": "", "text": "", "status": "keep", "exported": False, "rating": 4,
                                                 "tags": S.E.empty_tags(), "genre_spec": "", "match": {"trackid": "1"}}])
        self.assertEqual(self.burn()[0], 4)

    def test_time_of_notes_around_new_year(self):
        self.assertEqual(S.card_when({"t": "31.12 23:59:00"}, {"created": "2030-01-02T10:00"}), "2029-12-31T23:59:00")
        self.assertEqual(S.card_when({"t": "1:00:05"}, {"created": "2030-01-02T10:00"}), "2030-01-02T11:00:05")

    def test_damaged_session_stops_the_burn_only(self):
        self.session("a", "2030-01-01T10:00", {"rating": 4})
        (S.SESS / "z.json").write_text("")
        self.assertEqual(len(S.list_sessions()), 1)
        with self.assertRaises(S.E.DamagedFile):
            S.export([])
        self.assertEqual(S.unburned_count(), 1)


class TrackIdAgain(unittest.TestCase):
    def setUp(self):
        self.root = TMP / "tid"
        shutil.rmtree(self.root, ignore_errors=True)
        self.mine = self.root / "IN" / "my sets"
        self.res = self.root / "OUT" / "my sets" / "Night_trackid"
        self.mine.mkdir(parents=True)
        self.res.mkdir(parents=True)
        (self.mine / "Night.mp3").write_bytes(b"x")
        (self.res / "tracklist.csv").write_text("start,artist,title\n0:00:00,A,One\n0:09:00,B,Two\n")
        S.TID_REDONE.unlink(missing_ok=True)
        for k, v in (("trackid_out", lambda: self.root / "OUT"), ("myset_dir", lambda: self.mine), ("so808_version", lambda: self.v)):
            p = unittest.mock.patch.object(S, k, v)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(S.SETS_IN.unlink, missing_ok=True)
        self.v = "2.3.4"

    def pending(self, second):
        S.E.save_json(S.SETS_IN, {"k": {"name": "Night", "mp3": str(self.mine / "Night.mp3"),
                                        "tracks": [{"title": "One", "heard_at": 0}, {"title": "Two", "heard_at": second}]}})
        return [(p["name"], p.get("force", False)) for p in S._go_pending_trackid()]

    def test_only_a_result_that_is_out_of_date_runs_again(self):
        self.assertEqual(self.pending(545), [])
        self.assertEqual(self.pending(300), [("Night", True)])
        self.v = "2.3.3"                         # an old Track-ID would make the same mistake again
        self.assertEqual(self.pending(300), [])

    def test_a_newer_list_runs_again_and_a_missing_result_runs_normally(self):
        lst = self.mine / "Night.csv"
        lst.write_text("x")
        os.utime(lst, (2e9 * 2, 2e9 * 2))
        self.assertEqual(self.pending(545), [("Night", True)])
        (self.res / "tracklist.csv").unlink()
        self.assertEqual(self.pending(545), [("Night", False)])

    def test_once_per_version_and_only_when_it_worked(self):
        self.pending(300)
        plan = {"new": [], "trackid": S._go_pending_trackid(), "chips": {}}
        for err, left in (("no luck", 1), ("", 0)):
            with unittest.mock.patch.object(S, "go_plan", lambda *a: plan), unittest.mock.patch.object(S, "run_trackid", lambda *a, **k: self.assertTrue(k["force"]) or err):
                S.go_start({"takes": []})
                for _ in range(100):
                    if not S.GO["running"]:
                        break
                    time.sleep(0.05)
            self.assertFalse(S.GO["running"])
            self.assertEqual(len(S._go_pending_trackid()), left)
        self.assertNotIn("runs Track-ID on it again", json.dumps(S.set_health()))


class Lights(unittest.TestCase):
    def test_strobocop_is_found_in_its_folder_or_one_further_down(self):
        top = TMP / "StroboCop"
        with unittest.mock.patch.object(S, "BASE", TMP / "a" / "b"), unittest.mock.patch.object(S.sys, "platform", "win32"), \
                unittest.mock.patch.object(S.subprocess, "Popen") as run:
            def start():
                S.LIGHTS.update(at=0, launched=0)
                S.lights_launch()
                return run.call_args and Path(run.call_args[1]["cwd"]).name
            self.assertIsNone(start())
            (top / "strobocop-main").mkdir(parents=True)
            (top / "strobocop-main" / "StroboCop.bat").write_text("")
            self.assertEqual(start(), "strobocop-main")
            (top / "StroboCop.bat").write_text("")
            self.assertEqual(start(), "StroboCop")


class Backup(unittest.TestCase):
    def test_daily_zip_keeps_14_and_pauses_while_a_file_is_damaged(self):
        shutil.rmtree(S.BACKUPS, ignore_errors=True)
        S.BACKUPS.mkdir()
        for d in range(1, 21):
            (S.BACKUPS / f"crateboy-2020-01-{d:02}.zip").write_bytes(b"")
        (S.BACKUPS / "my own.zip").write_bytes(b"")
        S.INBOX.write_text("")
        S.backup()
        self.assertEqual((S.backup_info()["n"], bool(S.BACKUP["error"])), (20, True))
        S.E.save_json(S.DATA / "x.json", {})
        S.INBOX.write_text("[]")
        S.backup()
        self.assertEqual((S.backup_info()["n"], S.BACKUP["error"], S.backup_info()["last"]), (14, "", S.E.today()))
        self.assertTrue((S.BACKUPS / "my own.zip").exists())
        with zipfile.ZipFile(S.BACKUPS / f"crateboy-{S.E.today()}.zip") as z:
            self.assertEqual(z.read(".crateboy/inbox.json"), b"[]")


class RateFolder(unittest.TestCase):
    def test_copies_the_newest_unrated_mp3s_only(self):
        music = TMP / "music"
        rows = []
        for i, (name, stars, ext) in enumerate([("Old", 0, "mp3"), ("Rated", 204, "mp3"), ("New é & Co", 0, "mp3"), ("Lossless", 0, "flac"),
                                                ("Tapped", 0, "mp3"), ("Gone", 0, "mp3")]):
            d = music / str(i)
            d.mkdir(parents=True)
            f = d / "same name.mp3" if name in ("Old", "New é & Co") else d / f"{name}.{ext}"
            if name != "Gone":
                f.write_bytes(name.encode())
            rows.append(f'<TRACK TrackID="{i}" Name="{name.replace("&", "&amp;")}" Artist="Nobody" Rating="{stars}" DateAdded="2030-01-0{i + 1}" Location="file://localhost{quote(str(f))}"/>')
        (S.IN / "c.xml").write_text('<DJ_PLAYLISTS Version="1.0.0"><COLLECTION>' + "".join(rows) + "</COLLECTION></DJ_PLAYLISTS>", encoding="utf-8")
        for f in S.SESS.glob("*.json"):
            f.unlink()
        S.INBOX.unlink(missing_ok=True)
        S.E.save_json(S.INBOX, [{"id": "x", "text": "", "tap": {"title": "Tapped", "artist": "Nobody", "rating": 3}}])
        S.rate_folder(50)
        got = sorted(f.read_bytes().decode() for f in Path(S.RATE["path"]).iterdir())
        self.assertEqual(got, ["New é & Co", "Old"])
        self.assertIn("1 files were not found", S.RATE["msg"])
        self.assertTrue((music / "0" / "same name.mp3").exists())

    def test_windows_path(self):
        self.assertEqual(str(S.track_file({"Location": "file://localhost/C:/My%20Music/a%26b.mp3"})), "C:/My Music/a&b.mp3")


if __name__ == "__main__":
    unittest.main()
