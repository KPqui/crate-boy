"""Phone link and rating folder of the PC app, with invented data. Run: python -m unittest discover tests"""
import datetime as dt
import json
import os
import shutil
import struct
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
TMP = Path(tempfile.mkdtemp(prefix="crateboy-test-"))
shutil.copytree(HERE.parent / "desktop" / "app", TMP / "cb" / "app", ignore=shutil.ignore_patterns(".venv", "__pycache__"))
sys.path[:0] = [str(HERE), str(TMP / "cb" / "app")]
import fake_github  # noqa: E402
import fake_rekordbox  # noqa: E402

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
        S.library()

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
        self.assertEqual(S.unburned_count(S.library()), 1)


class TwoWay(unittest.TestCase):
    """Ratings from the phone to Rekordbox and back without anybody sorting them."""
    def setUp(self):
        for f in [*S.SESS.glob("*.json"), *S.IN.glob("*.xml"), S.INBOX, S.DATA / "pending.json", S.DATA / "history.csv", S.RB_FLOW, S.FIXES, S.RB_FIXED]:
            f.unlink(missing_ok=True)
        S.SORTED["sig"] = None
        self.n = 0

    def export(self, age=0, **stars):
        """A collection export from Rekordbox, `age` seconds old."""
        rows = {"One": "", "Two": "", "Twin": "", "Fix": "", **stars}
        xml = "".join(f'<TRACK TrackID="{k}{i}" Name="{k}" Artist="Nobody" Rating="{51 * int(v or 0)}" Comments="" Genre="Dub"/>'
                      for k, v in rows.items() for i in range(2 if k == "Twin" else 1))
        f = S.IN / "c.xml"
        f.write_text(f'<DJ_PLAYLISTS Version="1.0.0"><COLLECTION>{xml}</COLLECTION></DJ_PLAYLISTS>')
        t = time.time() - age
        os.utime(f, (t, t))
        S.library()
        S.auto_sort()

    def rate(self, title, stars=4, **kw):
        self.n += 1
        d = {"kind": "tap", "id": f"id{self.n}", "recordedAt": f"2030-01-01T12:00:{self.n:02}Z", "title": title, "artist": "Nobody", "rating": stars, "comment": "", **kw}
        S.phone_process(None, d)
        return d["id"]

    def cards(self):
        return {c["title"]: c["status"] for s in S.all_sessions() for c in s["cards"]}

    def infile(self):
        if not S.RB_FIXED.exists():
            return {}
        return {t.get("TrackID"): S.E.xml_to_stars(t.get("Rating")) for t in S.E.Library(S.RB_FIXED).tracks}

    def test_only_the_certain_ones_are_ready(self):
        self.rate("One")
        self.assertEqual(self.cards(), {})                     # no collection yet: waits, nothing is lost
        self.export()
        for t, kw in (("two", {}), ("Twin", {}), ("Unknown", {}), ("Fix", {"misc": "check the ending"})):
            self.rate(t, **kw)
        self.assertEqual(self.cards(), {"One": "keep", "two": "keep", "Twin": "new", "Unknown": "new", "Fix": "new"})
        self.assertTrue(all(i["used"] for i in S.inbox()))

    def test_missing_track_goes_along_once_it_is_in_the_collection(self):
        self.export(age=50)
        self.rate("Later")
        self.export(Later="")
        self.assertEqual(self.cards(), {"Later": "keep"})

    def test_new_ratings_join_a_file_that_is_not_imported_yet(self):
        self.export(age=10)
        self.rate("One", 3)
        S.rb_burn()
        self.rate("Two", 5)
        self.assertTrue(S.rb_state()["can_burn"])
        S.rb_burn()
        self.assertEqual(self.infile(), {"One0": 3, "Two0": 5})
        self.assertEqual(S.xp()["xp"], 2)                      # made twice, counted once
        self.assertFalse(S.rb_state()["can_burn"])

    def say(self, text, t="12:00:00"):
        S.add_inbox({"id": f"n{t}", "day": "2030-01-02", "t": t, "text": text, "wav": "", "src": "phone", "used": False})

    def test_notes_become_cards_and_an_add_on_lands_on_its_track(self):
        self.export(age=10)
        self.say("Next: One by Nobody. Four stars.")
        self.assertEqual(self.cards(), {"One": "keep"})
        S.rb_burn()
        self.assertEqual(self.infile(), {"One0": 4})
        self.say("Correction, two stars.", "12:01:00")
        self.say("Next: Unknown by Nobody. Three stars.", "12:02:00")
        self.assertEqual(self.cards(), {"One": "keep", "Unknown": "new"})
        one = next(c for s in S.all_sessions() for c in s["cards"] if c["title"] == "One")
        self.assertEqual((len(one["said"]), one["exported"]), (2, False))        # back out of the waiting file, with both notes
        self.assertTrue(all(i["used"] for i in S.inbox()))

    def test_a_note_without_a_name_goes_to_the_playing_track(self):
        self.export()
        n = [["1", "Four stars, warm."], ["2", "Also a vocal."], ["3", "Next: One by Nobody. Two stars."], ["4", "Correction, three stars."],
             ["5", "This track is lovely, five stars."], ["6", "The one before was better."]]
        play = {(t, x): (("Two" if t != "5" else "Fix"), "Nobody") for t, x in n}
        got = [(c["title"], c["rating"], c["status"], len(c["said"])) for c in S.cards_from_notes(n, play)]
        self.assertEqual(got, [("Two", 4, "keep", 2), ("One", 3, "keep", 2), ("Fix", 5, "keep", 2)])
        self.assertEqual(S.cards_from_notes([["1", "Four stars."]], {("1", "Four stars."): ("Twin", "Nobody")})[0]["status"], "new")   # two of them: you choose

    def test_the_phone_gets_the_playing_track_the_score_and_the_labels(self):
        f = S.IN / "c.xml"
        self.export(One=4)
        f.write_text(f.read_text().replace('Genre="Dub"', 'Genre="Dub" Label="Made Up"'))
        S.library()
        self.assertEqual(S.pocket_lib()["labels"], [["Made Up", 5, 1, 4]])
        sent = {}
        link = type("L", (), {"put_file": lambda self, name, text, msg: sent.update(json.loads(text))})()
        S.PC_STATUS.update(h="", t=0)
        S.send_status(link)
        self.assertEqual(sent["xp"], S.xp())
        os.environ["CRATEBOY_FAKE_DESK"] = "Four stars, warm."
        try:
            S.phone_process(Path("n.webm"), {"kind": "note", "recordedAt": "2030-01-02T12:00:00Z", "playingTitle": "Two", "playingArtist": "Nobody"})
        finally:
            del os.environ["CRATEBOY_FAKE_DESK"]
        self.assertEqual(self.cards(), {"Two": "keep"})

    def test_titles_never_go_down(self):
        for n, title in ((0, "CRATE ROOKIE"), (150, "CRATE WIZARD"), (249, "CRATE WIZARD"), (250, "VINYL PROPHET"), (5000, "WAX LEGEND")):
            (S.DATA / "history.csv").write_text("2030-01-01,x\n" * n, encoding="utf-8")
            self.assertEqual(S.xp()["title"], title)

    def test_later_notes_leave_your_own_card_alone(self):
        self.export()
        self.say("Next: Unknown by Nobody. Three stars.")
        p = S.pile()
        p["cards"][0]["rating"] = 5
        S.store_cards(p)
        self.say("Also a vocal.", "12:01:00")
        cs = [c for s in S.all_sessions() for c in s["cards"]]
        self.assertEqual([c["rating"] for c in cs][0], 5)
        self.assertIn("said more", cs[1]["note"])
        self.assertEqual(cs[1]["status"], "new")

    def test_pile_holds_only_what_needs_a_look_and_saves_into_the_right_place(self):
        self.export()
        for t in ("One", "Unknown", "Twin"):
            self.rate(t)
        self.say("Next: Elsewhere by Nobody. Three stars.")
        p = S.pile()
        self.assertEqual(sorted(c["title"] for c in p["cards"]), ["Elsewhere", "Twin", "Unknown"])
        for c in p["cards"]:
            c["status"] = "skip" if c["title"] == "Twin" else c["status"]
        S.store_cards(p)
        self.assertEqual(self.cards(), {"One": "keep", "Unknown": "new", "Twin": "skip", "Elsewhere": "new"})
        self.assertEqual(S.pile()["total"], 2)

    def test_notes_from_an_older_version_are_not_sorted_by_themselves(self):
        S.E.save_json(S.INBOX, [{"id": "old", "day": "2029-01-01", "t": "10:00:00", "text": "Next: One by Nobody. Four stars.", "wav": "", "used": False}])
        self.export()
        self.assertEqual(self.cards(), {})

    def test_change_takes_it_out_and_it_stays_out(self):
        self.export(age=10)
        self.rate("One", 3)
        self.rate("Two", 5)
        S.rb_burn()
        row = next(r for r in S.rb_ready()["ready"] if r["title"] == "One")
        self.assertTrue(S.rb_take_back(row["id"])["ok"])
        self.assertEqual(self.infile(), {})
        self.export(age=5)
        S.rb_burn()
        self.assertEqual(self.infile(), {"Two0": 5})
        self.assertEqual(self.cards()["One"], "new")

    def test_fix_last_reaches_into_the_waiting_file_even_with_another_title(self):
        self.export(age=10)
        first = self.rate("One", 1)
        S.rb_burn()
        self.rate("Two", 5, fixes=first)
        S.rb_burn()
        self.assertEqual(self.infile(), {"Two0": 5})

    def test_import_is_noticed_in_the_next_export(self):
        self.export(age=100)
        self.rate("One", 3)
        S.rb_burn()
        os.utime(S.RB_FIXED)
        f = S.E.load_json(S.RB_FLOW, {})
        S.E.save_json(S.RB_FLOW, dict(f, burned_at=time.time() - 50))
        self.export(age=20)                                    # exported, but not imported: the file is made again from it
        self.assertEqual((S.rb_state()["imported"], S.rb_state()["can_burn"]), (False, True))
        self.export(age=10, One=3)
        st = S.rb_state()
        self.assertEqual((st["imported"], st["done"], st["can_burn"]), (True, True, False))
        self.assertIn("in Rekordbox already", S.rb_take_back(S.E.load_json(S.RB_FLOW, {})["cards"][0])["error"])

    def test_done_click_on_an_older_file_is_refused(self):
        self.export(age=10)
        self.rate("One", 3)
        S.rb_burn()
        ts = S.rb_state()["ts"]
        self.rate("Two", 5)
        S.rb_burn()
        self.assertIn("once more", S.rb_mark({"imported": True, "ts": ts})["error"])
        self.assertTrue(S.rb_mark({"imported": True, "ts": S.rb_state()["ts"]})["imported"])

    def test_old_export_needs_your_word(self):
        self.export(age=20 * 3600)
        self.rate("One", 3)
        self.assertIn("fresh", S.rb_burn()["error"])
        self.assertTrue(S.rb_burn(anyway=True)["ok"])

    def test_tidied_comments_go_along_and_can_be_dropped(self):
        self.export(age=10)
        S.E.save_json(S.FIXES, [{"trackid": "Fix0", "comment": "A-L"}])
        S.rb_burn()
        self.assertEqual(S.E.Library(S.RB_FIXED).by_id["Fix0"].get("Comments"), "A-L")
        self.assertEqual((S.rb_ready()["fixes"], S.unburned_count(S.library())), (1, 0))
        S.rb_mark({"reset": True})
        self.assertEqual(len(S.E.load_json(S.FIXES, [])), 1)

    def test_file_from_an_older_version_is_left_alone(self):
        self.export(age=10)
        S.E.save_json(S.RB_FLOW, {"burned_at": time.time() - 5, "n": 1, "ratings": {"Fix0": 2}})
        self.rate("One", 3)
        self.assertFalse(S.rb_state()["can_burn"])


class ReadRekordbox(TwoWay):
    """The same two-way tests, and more, with the collection read directly instead of from exports."""
    ROWS = [["1", "One", "Nobody", None, "Dub", "", 0, 12800, "Fm", "/m/One.mp3", "2030-01-01", 300],
            ["2", "Two", "Nobody", None, "Dub", "", 0, 0, None, "/m/Two.mp3", "2030-01-01", 300]]

    def setUp(self):
        super().setUp()
        self.addCleanup(S.STATE.update, live=None)
        self.addCleanup(S.RB.update, state="off", sig=None, at=0.0)
        S.STATE["live"] = None

    def read(self, *more, **changes):
        rows = [[changes.get(f"{r[1]}_{k}", v) for k, v in zip(S.RR.FIELDS, r)] for r in [*self.ROWS, *more]]
        S.STATE["live"] = S.LiveLibrary(rows, S.xml_library())
        S.RB.update(state="ok", at=time.time())
        S.auto_sort()

    def located(self, *names, age=0):
        rows = "".join(f'<TRACK TrackID="{k}0" Name="{k}" Artist="Nobody" Rating="0" Comments="" Genre="Dub" Location="file://localhost/m/{k}.mp3"><POSITION_MARK Name="cue"/></TRACK>' for k in names)
        f = S.IN / "c.xml"
        f.write_text(f'<DJ_PLAYLISTS Version="1.0.0"><COLLECTION>{rows}</COLLECTION></DJ_PLAYLISTS>')
        os.utime(f, (time.time() - age,) * 2)
        S.library()
        S.auto_sort()

    def test_numbers_of_the_export_are_kept_and_the_import_file_keeps_its_cues(self):
        self.located("One", age=100)
        self.read()
        self.assertEqual([t.get("TrackID") for t in S.library().tracks], ["One0", "rb2"])
        self.assertEqual(S.library().info(S.library().tracks[0])["bpm"], "128.00")
        self.rate("One", 3)
        self.rate("Two", 5)
        st = S.rb_state()
        self.assertEqual((st["todo"], st["newer"], st["can_burn"]), (2, 1, True))
        S.rb_burn()
        self.assertEqual(self.infile(), {"One0": 3})
        self.assertIn("POSITION_MARK", S.RB_FIXED.read_text())
        self.assertFalse(S.rb_state()["can_burn"])             # and is not made again and again for the newer one
        f = S.E.load_json(S.RB_FLOW, {})
        S.E.save_json(S.RB_FLOW, dict(f, burned_at=time.time() - 50))
        self.located("One", "Two")                             # exported once more: now both
        S.rb_burn()
        self.assertEqual(self.infile(), {"One0": 3, "Two0": 5})

    def test_import_is_seen_without_another_export(self):
        self.located("One", "Two", age=10)
        self.read()
        self.rate("One", 3)
        S.rb_burn()
        self.assertFalse(S.rb_state()["imported"])
        self.read(One_Rating=3)
        st = S.rb_state()
        self.assertEqual((st["imported"], st["done"], st["verified"]), (True, True, {"ok": 1, "of": 1}))
        self.read(One_Rating=1)                                # changed in Rekordbox later: still done
        self.assertTrue(S.rb_state()["done"])

    def test_rules_of_smart_playlists(self):
        f, now = S.RR.fits, S.RR.datetime(2030, 6, 15)
        for want, *a in ((True, 0, "rating", 1, "", "0", ""), (True, None, "rating", 1, "", "0", ""), (False, 3, "rating", 1, "", "0", ""), (True, 4, "rating", 5, "", "3", "5"),
                         (True, None, "genre", 9, "", "House", ""), (True, "Deep House", "genre", 8, "", "house", ""), (False, "Dub", "genre", 2, "", "dub", ""),
                         (True, 12800, "bpm", 5, "", "120", "130"), (True, 12800, "bpm", 3, "", "12000", ""), (True, {"4294967295"}, "myTag", 8, "", "-1", ""), (True, set(), "myTag", 9, "", "5", "")):
            self.assertEqual(f(*a, now=now), want, a)
        for unit, n, want in (("day", "10", False), ("month", "2", True), ("year", "1", True)):
            self.assertEqual(f("2030-05-01", "stockDate", 6, unit, n, "", now=now), want)
        self.assertFalse(f(None, "stockDate", 6, "day", "10", "", now=now))

    def test_folder_follows_the_playlists_and_only_touches_its_own_copies(self):
        m = TMP / "poolmusic"
        shutil.rmtree(m, ignore_errors=True)
        shutil.rmtree(S.POOL_DIR, ignore_errors=True)
        S.POOL_FILE.unlink(missing_ok=True)
        rows = []
        for i in range(4):
            (m / str(i)).mkdir(parents=True)
            p = m / str(i) / ("same.mp3" if i < 2 else f"t{i}.mp3")
            p.write_bytes(b"x" * (100 + i))
            rows.append([str(i), f"T{i}", "Nobody", None, None, "", 0, 0, None, str(p), f"2030-01-0{i + 1}", 300, 4_000_000_000])
        lists = [{"id": "a", "name": "2 rate", "folder": "", "smart": True, "ids": ["0", "1", "2"], "error": ""}, {"id": "b", "name": "2rate new", "folder": "", "smart": True, "ids": ["2", "3"], "error": ""}]

        def live(ls=lists, **stars):
            S.STATE["live"] = S.LiveLibrary([[*r[:6], stars.get(f"T{r[0]}", 0), *r[7:]] for r in rows], S.xml_library(), ls)
            S.pool_sync()
            return sorted(p.read_bytes().count(b"x") - 100 for p in S.POOL_DIR.iterdir() if p.name != "mine.mp3")

        cfg = lambda **k: S.E.save_json(S.DATA / "settings.json", {"pool": {"lists": ["a", "b"], "gb": 0, "on": True, **k}})
        self.addCleanup(lambda: S.E.save_json(S.DATA / "settings.json", {}))
        cfg()
        self.assertEqual(live(), [0, 1, 2, 3])                     # both lists, each track once, same names kept apart
        (S.POOL_DIR / "mine.mp3").write_bytes(b"own")
        self.assertEqual(live(T1=4), [0, 2, 3])                    # rated in Rekordbox
        self.rate("T0", 5)                                         # rated on the phone
        self.assertEqual(live(T1=4), [2, 3])
        cfg(gb=4)
        self.assertEqual(live(T1=4), [3])                          # the newest fit
        cfg(max=2)
        self.assertEqual(live(T1=4), [2, 3])                       # at most so many tracks
        cfg(gb=4)
        self.assertEqual(live(T1=4), [3])
        tid = TMP / "pooltid"
        for kind, who in (("pocket", "T0"), ("web", "T2")):
            d = tid / next(k for k, v in S.T.KINDS.items() if v == kind) / f"{kind}_trackid"
            d.mkdir(parents=True, exist_ok=True)
            (d / "tracklist.csv").write_text(f"artist,title,status,hits\nNobody,{who},locked,5\n")
        with unittest.mock.patch.object(S, "trackid_out", lambda: tid):
            self.assertEqual(live(T1=4), [2])                      # found in a set online: before the newest
            S.E.save_json(S.INBOX, [])
            for f in S.SESS.glob("*.json"):
                f.unlink()
            self.assertEqual(live(T1=4), [0])                      # heard in a club: before everything
            cfg()
            live(T1=4)
            self.assertEqual((S.pool_info()["prio"], S.pocket_lib()["pool"]), ([1, 1, 0, 1], ["same.mp3", "t2.mp3", "t3.mp3"]))
        self.rate("T0", 5)
        cfg(gb=4)
        self.assertEqual(live(T1=4), [3])
        i = S.pool_info()
        self.assertEqual((i["total"], i["fits"], [p["n"] for p in i["playlists"]], [p["all"] for p in i["playlists"]]), ({"n": 2, "gb": 8.0}, {"n": 1, "gb": 4.0}, [1, 2], [3, 2]))
        cfg()
        self.assertEqual(live([dict(lists[0], error="?", ids=[]), lists[1]], T1=4), [3])      # a list that cannot be read never empties the folder
        self.assertIn("paused", S.POOL["msg"])
        S.STATE["live"] = None
        S.pool_sync()
        self.assertEqual(len(list(S.POOL_DIR.iterdir())), 2)
        self.assertTrue((S.POOL_DIR / "mine.mp3").exists())
        self.assertEqual(len(list(m.rglob("*.mp3"))), 4)           # the originals are all there

    def test_own_sets_with_the_most_unrated_tracks_come_along(self):
        mine, res = TMP / "ownin", TMP / "ownout"
        for p in (mine, res, S.POOL_DIR):
            shutil.rmtree(p, ignore_errors=True)
        S.POOL_FILE.unlink(missing_ok=True)
        mine.mkdir()
        rows = [[str(i), f"S{i}", "Nobody", None, None, "", 4 if i < 6 else 0, 0, None, f"/m/S{i}.mp3", "2020-01-01", 300, 1] for i in range(12)]
        S.STATE["live"] = S.LiveLibrary(rows, None, [])
        for name, tracks in (("Mostly rated", [0, 1, 2, 3, 4, 6]), ("Half", [0, 1, 2, 6, 7, 8]), ("All open", [6, 7, 8, 9, 10]), ("Done", [0, 1, 2, 3, 4]), ("Too short", [6, 7])):
            (mine / f"{name}.mp3").write_bytes(name.encode())
            d = res / "my sets" / f"{name}_trackid"
            d.mkdir(parents=True)
            (d / "tracklist.csv").write_text("start,artist,title\n" + "".join(f"0:{k:02}:00,Nobody,S{i}\n" for k, i in enumerate(tracks)) + "0:59:00,Someone,Not in the collection\n")
        S.E.save_json(S.DATA / "settings.json", {"pool": {"lists": [], "gb": 0, "on": True, "sets": 2}})
        self.addCleanup(lambda: S.E.save_json(S.DATA / "settings.json", {}))
        there = lambda: sorted(p.name for p in (S.POOL_DIR / "my sets").glob("*"))
        with unittest.mock.patch.object(S, "trackid_out", lambda: res), unittest.mock.patch.object(S, "myset_dir", lambda: mine):
            self.assertEqual([(x["name"], x["open"], x["of"]) for x in S.pool_sets(5)], [("All open", 5, 5), ("Half", 3, 6), ("Mostly rated", 1, 6)])
            S.pool_sync()
            self.assertEqual(there(), ["All open.mp3", "Half.mp3"])
            for i in (6, 7, 8):
                self.rate(f"S{i}", 5)
            self.assertEqual([x["name"] for x in S.pool_sets(5)], ["All open"])      # rated on the phone counts at once
            S.pool_sync()
            self.assertEqual(there(), ["All open.mp3"])
            self.assertIn("All open", [x["name"] for x in S.my_set_tracklists(1)])     # its list goes to the phone, however old
        S.pool_sync()                                              # Track-ID's folder is away: nothing vanishes
        self.assertEqual(there(), ["All open.mp3"])
        self.assertEqual(len(list(mine.iterdir())), 5)

    def test_order_of_finds_most_djs_then_old_but_still_played_then_newest(self):
        rows = [[str(i), n, "Nobody", None, None, "", 0, 0, None, f"/m/{n}.mp3", f"2020-01-{i + 1:02}", 300, 1, y]
                for i, (n, y) in enumerate([("Classic", 2001), ("Many", 2024), ("Fresh", 2024), ("Once", 2001), ("Newer", 2024), ("Plain old", 1999), ("Plain", 2024)])]
        S.STATE["live"] = S.LiveLibrary(rows, None, [{"id": "a", "name": "x", "folder": "", "smart": True, "ids": [r[0] for r in rows], "error": ""}])
        tid = TMP / "ordertid"
        for rec, who in (("DJ One", ["Many", "Classic", "Fresh", "Once", "Newer"]), ("DJ Two", ["Many", "Classic", "Fresh"]), ("DJ Three", ["Many"])):
            d = tid / "web sets" / f"{rec}_trackid"
            d.mkdir(parents=True, exist_ok=True)
            (d / "tracklist.csv").write_text("artist,title,status,hits\n" + "".join(f"Nobody,{w},locked,5\n" for w in who))
        djs = {"dj one": ["One"], "dj two": ["Two"], "dj three": ["Three"]}
        with unittest.mock.patch.object(S, "trackid_out", lambda: tid), unittest.mock.patch.object(S, "dj_table", lambda: djs):
            got = [(p, t.get("Name")) for p, t in S.pool_tracks(S.library(), ["a"])]
        self.assertEqual(got, [(1, "Many"), (1, "Classic"), (1, "Fresh"), (1, "Newer"), (1, "Once"), (3, "Plain"), (3, "Plain old")])

    def test_player_has_the_same_pool_as_the_phone(self):
        d = TMP / "playerpool"
        d.mkdir(exist_ok=True)
        rows = []
        for i, n in enumerate(["In", "Also in", "Not chosen", "Lost file"]):
            if n != "Lost file":
                (d / f"{n}.mp3").write_bytes(b"x" * (i + 1))
            rows.append([str(i), n, "Nobody", None, None, "", 0, 0, None, str(d / f"{n}.mp3"), f"2020-01-0{i + 1}", 300, 1, 2024])
        S.STATE["live"] = S.LiveLibrary(rows, None, [{"id": "a", "name": "x", "folder": "", "smart": True, "ids": ["0", "1", "3"], "error": ""}])
        cfg = {"lists": ["a"], "gb": 20, "max": 0, "sets": 0, "on": True}
        with unittest.mock.patch.object(S, "pool_cfg", lambda: cfg):
            self.assertEqual(S.player_tracks(), ([["rb1", "Also in.mp3", 2, "Also in", "Nobody"], ["rb0", "In.mp3", 1, "In", "Nobody"]], 1))
            self.assertEqual([t[3] for t in S.player_tracks()[0]], [t.get("Name") for _, t in S.pool_tracks(S.library(), ["a"]) if t.get("Name") != "Lost file"])
            cfg["lists"] = []                                     # nothing chosen: the whole collection
            self.assertEqual([t[3] for t in S.player_tracks()[0]], ["Not chosen", "Also in", "In"])

    def test_a_match_survives_when_rekordbox_cannot_be_read(self):
        self.located("One", age=10)
        self.read()
        self.rate("Two", 5)
        S.STATE["live"] = None
        S.SORTED["sig"] = None
        S.auto_sort()
        self.assertEqual(self.cards()["Two"], "keep")
        self.assertEqual(S.rb_ready()["ready_n"], 1)

    def test_tidied_comment_of_a_newer_track_waits(self):
        self.located("One", age=10)
        self.read()
        S.E.save_json(S.FIXES, [{"trackid": "One0", "comment": "A"}, {"trackid": "rb2", "comment": "B"}])
        S.rb_burn()
        self.assertEqual([x["trackid"] for x in S.E.load_json(S.FIXES, [])], ["rb2"])

    def test_real_encrypted_database_is_read_from_a_copy_while_it_is_in_use(self):
        try:
            import pyrekordbox  # noqa: F401
        except ImportError:
            self.skipTest("pyrekordbox is not installed")
        db = TMP / "rb" / "master.db"
        shutil.rmtree(db.parent, ignore_errors=True)
        db.parent.mkdir()
        c = fake_rekordbox.write(db, [["1", "One", "Nobody", "hé", 4, "C:/My Music/One.mp3"], ["2", "Deleted", "Nobody", "", -1, "C:/x.mp3"], ["3", "New", "Nobody", "", 0, "C:/n.mp3"]],
                                 [["7", "2 rate", [["rating", 1, "0"], ["comments", 9, "delete"]]], ["8", "odd", [["mixName", 8, "x"]]]])
        self.assertGreater((db.parent / "master.db-wal").stat().st_size, 0)
        before = {p.name: p.read_bytes() for p in db.parent.iterdir()}
        st = S.settings()
        S.E.save_json(S.DATA / "settings.json", {**st, "rb_direct": True})
        with unittest.mock.patch.dict(os.environ, {"CRATEBOY_RB_DB": str(db)}):
            S.rb_read()
        t = S.library().tracks
        self.assertEqual([(x.get("Name"), x.get("Artist"), S.E.xml_to_stars(x.get("Rating")), x.get("Comments")) for x in t], [("One", "Nobody", 4, "hé"), ("New", "Nobody", 0, "")])
        self.assertEqual([(p["name"], p["ids"], bool(p["error"])) for p in S.STATE["live"].lists], [("2 rate", ["3"], False), ("odd", [], True)])
        self.assertEqual(str(S.track_file(t[0])), "C:/My Music/One.mp3")
        self.assertEqual(before, {p.name: p.read_bytes() for p in db.parent.iterdir()})
        c.close()
        db.write_bytes(b"not a database" * 500)
        with unittest.mock.patch.dict(os.environ, {"CRATEBOY_RB_DB": str(db)}), self.assertRaises(RuntimeError):
            S.rb_read()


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


class Doubles(unittest.TestCase):
    def test_what_counts_as_the_same_track(self):
        k, same = S.I.track_key, S.I.same_track
        a = k("Sample Artist", "Night Bus (Original Mix)", 360)
        for b in (k("sample artist", "Night Bus", 361), k("Sample Artist & Friend", "Night Bus (feat. Somebody)", 355), k("Sämple Artist", "NIGHT BUS - Original Mix", 0),
                  k("", "Night Bus", 361), k("Sample Artist", "Night Bus (2015 Remaster)", 362)):
            self.assertTrue(same(a, b), b)
        for b in (k("Sample Artist", "Night Bus (Other Remix)", 360), k("Someone Else", "Night Bus", 360), k("Sample Artist", "Night Bus", 200),
                  k("", "Night Bus", 0), k("Sample Artist", "", 360)):
            self.assertFalse(same(a, b), b)

    def test_versions_of_one_song(self):
        a = S.I.song("Sample Artist", "Harbour (Original Mix)")
        for t in (("Sample Artist", "Harbour (Someone Remix)"), ("Sample Artist, Friend", "Harbour - Other Remix"), ("Sample Artist", "Harbour Instrumental"),
                  ("Someone", "Harbour (Sample Artist Remix)"), ("Sample Artist", "Hárbour [2015 Remaster]")):
            self.assertTrue(S.I.same_song(a, S.I.song(*t)), t)
        for t in (("Someone Else", "Harbour"), ("Sample Artist", "Harbour Lights"), ("Sample Artist", "Other (Harbour Remix)")):
            self.assertFalse(S.I.same_song(a, S.I.song(*t)), t)
        self.assertFalse(S.I.same_song(S.I.song("Sample Artist", "Untitled"), S.I.song("Sample Artist", "Untitled (Remix)")))
        el = lambda n, who="Sample Artist": S.ET.Element("TRACK", Name=n, Artist=who, Size="1")
        many = [(0, el(f"Harbour (Remix {i})")) for i in range(10)] + [(1, el("Harbour", "Someone Else")), (1, el("Night Bus"))]
        self.assertEqual([t.get("Name") for _, t in S.pool_fit(many, 0, 5)], ["Harbour (Remix 0)", "Harbour (Remix 1)", "Harbour (Remix 2)", "Harbour", "Night Bus"])

    def test_library_filed_but_not_exported_and_second_download(self):
        root = TMP / "dup"
        shutil.rmtree(root, ignore_errors=True)
        song = lambda p, text="x": (p.parent.mkdir(parents=True, exist_ok=True), p.write_text(text))
        tag = lambda f: {"artist": "Nobody", "title": f.stem[5:], "_length": 300.0}           # "01 - Title"
        for n in ("One", "Two"):
            song(root / "mp3" / "Dub" / "Exported" / f"01 - {n}.mp3")
            song(root / "drop" / "Exported from a shop" / f"01 - {n}.flac")
        song(root / "mp3" / "Dub" / "Just filed" / "01 - Three.mp3")
        song(root / "flac" / "Dub" / "Just filed" / "01 - Three.flac")
        song(root / "drop" / "Three again" / "01 - Three.flac")
        song(root / "flac" / "Dub" / "Only lossless" / "CD1" / "01 - Four.flac")
        song(root / "drop" / "Four and more" / "01 - Four.mp3")
        song(root / "drop" / "Four and more" / "01 - Five.mp3")
        song(root / "drop" / "Same from elsewhere" / "01 - Five.mp3")
        song(root / "drop" / "All new" / "01 - Six.mp3")
        before = sorted(str(p) for p in root.rglob("*"))
        for f in S.IN.glob("*.xml"):
            f.unlink()
        (S.IN / "c.xml").write_text('<DJ_PLAYLISTS Version="1.0.0"><COLLECTION>' + "".join(
            f'<TRACK TrackID="{n}" Name="{n}" Artist="Nobody" TotalTime="301" Location="file://localhost{quote(str(root / "mp3" / "Dub" / "Exported" / f"01 - {n}.mp3"))}"/>'
            for n in ("One", "Two")) + "</COLLECTION></DJ_PLAYLISTS>")
        S.library()
        S.E.save_json(S.DATA / "settings.json", {"intake": {k: str(root / k) for k in ("drop", "flac", "mp3")}})
        with unittest.mock.patch.object(S.I, "read_tags", tag):
            self.assertTrue(S.intake_state()["dupcheck"]["busy"] or S.DUP["idx"])
            for _ in range(100):
                if not S.DUP["busy"]:
                    break
                time.sleep(0.02)
            st = S.intake_state()
        self.assertEqual(st["dupcheck"], {"busy": False, "error": ""})
        got = {a["folder"]: a["dup"] for a in st["albums"]}
        short = lambda d: d and (d["n"], d["of"], Path(d["where"]).name, d["strong"])
        self.assertEqual({k: v and (short(v["lib"]), short(v["new"])) for k, v in got.items()}, {
            "Exported from a shop": ((2, 2, "Exported", True), None),
            "Three again": ((1, 1, "Just filed", True), None),
            "Four and more": ((1, 2, "Only lossless", False), (1, 2, "Same from elsewhere", False)),
            "Same from elsewhere": (None, (1, 1, "Four and more", True)),
            "All new": None})
        self.assertTrue(got["Exported from a shop"]["lib"]["better"])        # the library has only the MP3
        self.assertFalse(got["Three again"]["lib"]["better"])
        self.assertEqual(before, sorted(str(p) for p in root.rglob("*")))


class SamePool(unittest.TestCase):
    def test_rated_on_one_device_is_done_on_the_other(self):
        rows = [{"title": "One", "artist": "Nobody", "rating": 4}, {"title": "Two", "artist": "Nobody", "rating": None},
                {"title": "Three", "artist": "Nobody", "rating": 2, "status": "skip"}, {"title": "Said wrong", "artist": "", "rating": 5, "match": {"trackid": "9", "name": "Four", "artist": "Somebody"}}]
        with unittest.mock.patch.object(S, "all_sessions", lambda: [{"cards": rows}]), unittest.mock.patch.object(S, "inbox", lambda: []):
            self.assertEqual(S.done_rows(), [["Four", "Somebody", 5], ["One", "Nobody", 4], ["Said wrong", "", 5]])
            self.assertEqual(S.pocket_lib()["done"], S.done_rows())          # the phone gets the same


class LongNights(unittest.TestCase):
    """Recordings of many hours: unfinished headers, numbered parts, names that come again on an empty card."""
    H, RATE = 3600, 288000

    def wav(self, card, folder, name, hours, began, claim=None):
        f = card / "MULTI" / "FOLDER01" / folder / name
        f.parent.mkdir(parents=True, exist_ok=True)
        n = int(hours * self.H * self.RATE)
        c = (n if claim is None else claim) & 0xFFFFFFFF
        with open(f, "wb") as o:                                  # sparse: takes no space
            o.write(b"RIFF" + struct.pack("<I", 0) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 2, 48000, self.RATE, 6, 24) + b"data" + struct.pack("<I", c))
            o.truncate(44 + n)
        end = began + hours * self.H
        os.utime(f, (end, end))
        return f

    def plan(self, card, done=None, off=None):
        S.E.save_json(S.SETS_IN, done or {})
        S.E.save_json(S.H6_CLOCK, {"off": off} if off is not None else {})
        with unittest.mock.patch.object(S.DV, "roots", lambda: [card]), unittest.mock.patch.object(S.DV, "stick", lambda r: None):
            g = S.gear_state()
            return g, S.go_plan(g)

    def setUp(self):
        self.card = Path(tempfile.mkdtemp(dir=TMP))
        self.t0 = time.mktime((2027, 1, 1, 0, 0, 0, 0, 0, -1))

    def tearDown(self):
        shutil.rmtree(self.card, ignore_errors=True)
        for f in (S.SETS_IN, S.H6_CLOCK, S.GEAR_SEEN):
            f.unlink(missing_ok=True)

    def test_length_when_the_header_is_wrong(self):
        for k, claim in enumerate((None, 0, 0xFFFFFFFF)):
            self.assertEqual(S.DV.wav_secs(self.wav(self.card, "ZOOM0001", f"ZOOM0001_{k}.WAV", 6, self.t0, claim)), 6 * self.H)
        self.assertEqual(S.DV.wav_secs(self.wav(self.card, "ZOOM0001", "short.WAV", 1, self.t0)), self.H)

    def test_parts_of_one_night_come_in_together(self):
        for i in range(3):
            self.wav(self.card, "ZOOM0002", f"ZOOM0002_LR_000{i + 1}.WAV", 2, self.t0 + 2 * i * self.H)
            self.wav(self.card, "ZOOM0002", f"ZOOM0002_Tr1_000{i + 1}.WAV", 2, self.t0 + 2 * i * self.H)
        for i in range(3):                                        # the next evening, as recordings of their own
            self.wav(self.card, f"ZOOM000{i + 3}", f"ZOOM000{i + 3}_LR.WAV", 2, self.t0 + (20 + 2 * i) * self.H)
        self.wav(self.card, "ZOOM0006", "ZOOM0006_LR.WAV", 2, self.t0 + 40 * self.H)
        self.wav(self.card, "ZOOM0007", "ZOOM0007_LR.WAV", 0.1, self.t0 + 50 * self.H)
        g, p = self.plan(self.card)
        self.assertEqual([(i["rec"], i["length"], len(i["more"])) for i in p["new"]],
                         [("ZOOM0002 + ZOOM0002 part 2 + ZOOM0002 part 3", "6h", 2), ("ZOOM0003 + ZOOM0004 + ZOOM0005", "6h", 2), ("ZOOM0006", "2h", 0)])
        self.assertEqual([x["rec"] for x in p["left"]], ["ZOOM0007"])           # said, not silently dropped
        part = next(t for t in g["recorders"][0]["takes"] if t["name"] == "ZOOM0002 part 2")
        self.assertEqual(S._take_files(part).name, "ZOOM0002_LR_0002.WAV")       # clearing one part leaves the others

    def test_same_name_and_size_on_an_empty_card_is_a_new_recording(self):
        self.wav(self.card, "ZOOM0001", "ZOOM0001_LR.WAV", 2, self.t0)
        key, mp3 = f"ZOOM0001|{44 + 2 * self.H * self.RATE}", self.card / "old.mp3"
        mp3.write_bytes(b"x" * 1_100_000)
        old = {"name": "01.11.2026 - old", "mp3": str(mp3), "on": "2026-11-02 12:00", "check": {"ok": True}}
        month = 30 * 24 * self.H
        for rec, off, new in (({**old, "clocks": {key: self.t0 - month}}, None, True), ({**old, "clocks": {key: self.t0 + self.H}}, None, False),
                              (old, 0, True), ({**old, "name": "31.12.2026 - old", "on": "2027-01-02 12:00"}, 0, False)):
            g, p = self.plan(self.card, {key: rec}, off)
            self.assertEqual([i["rec"] for i in p["new"]], ["ZOOM0001"] if new else [])
            row = S.card_plan(g)["rows"][0]
            self.assertEqual((row["brought"], row["on"]), (not new, not new and "clocks" in rec))    # ticked for clearing only if it is surely the same

    def test_every_way_a_second_part_can_be_named(self):
        self.wav(self.card / "real", "ZOOM0002", "ZOOM0002_TrLR-0002.WAV", 2.6, self.t0 + 3.4 * self.H)
        self.wav(self.card / "real", "ZOOM0002", "ZOOM0002_TrLR-0001.WAV", 3.4, self.t0)
        p = self.plan(self.card / "real")[1]["new"]                   # the names an H6 really gives
        self.assertEqual([(i["length"], Path(i["take"]).name, [Path(m).name for m in i["more"]]) for i in p], [("6h", "ZOOM0002_TrLR-0001.WAV", ["ZOOM0002_TrLR-0002.WAV"])])
        for k, second in enumerate(("ZOOM0002_LR-0002.WAV", "ZOOM0002_LR(1).WAV", "ZOOM0002_LR_0001.WAV", "ZOOM0002_LR 2.WAV", "New Year 2.wav")):
            card = self.card / str(k)
            self.wav(card, "ZOOM0002", "ZOOM0002_LR.WAV" if "LR" in second else "New Year 1.wav", 2, self.t0)
            self.wav(card, "ZOOM0002", second, 2, self.t0 + 2 * self.H)
            self.wav(card, "ZOOM0002", "ZOOM0002_Tr1.WAV", 2, self.t0)
            _, p = self.plan(card)
            self.assertEqual([(i["length"], len(i["more"])) for i in p["new"]], [("4h", 1)], second)
            self.assertEqual(Path(p["new"][0]["more"][0]).name, second)       # first part first
            self.assertEqual(p["other"], [])

    def test_what_is_not_known_is_named(self):
        self.wav(self.card, "New Year", "b2b.WAV", 2, self.t0)
        self.wav(self.card, "ZOOM0003", "ZOOM0003_Tr12.WAV", 2, self.t0)
        _, p = self.plan(self.card)
        self.assertEqual(sorted(Path(x["file"]).name for x in p["other"]), ["ZOOM0003_Tr12.WAV", "b2b.WAV"])

    def test_recorder_lost_its_clock(self):
        reset, key = time.mktime((2016, 1, 1, 0, 0, 0, 0, 0, -1)), f"ZOOM000%d|{44 + 2 * self.H * self.RATE}"
        for i in range(3):
            self.wav(self.card, f"ZOOM000{i + 1}", f"ZOOM000{i + 1}_LR.WAV", 2, reset + 2 * i * self.H)
        done = {key % (i + 1): {"name": "19.12.2026 - old", "mp3": "x", "on": "2026-12-20 12:00"} for i in range(3)}
        today = {(dt.datetime.now() - dt.timedelta(days=d)).strftime("%d.%m.%Y") for d in (0, 1)}
        for have in ({}, done):
            _, p = self.plan(self.card, have, 3000)
            self.assertEqual([(i["rec"], i["day_guess"], i["day"] in today) for i in p["new"]], [("ZOOM0001 + ZOOM0002 + ZOOM0003", True, True)])
        # the wrong match moved the clock along with it: hidden, but shown as "already in" and one click away
        off = (dt.date(2026, 12, 19) - dt.date(2016, 1, 1)).days
        g, p = self.plan(self.card, done, off)
        self.assertEqual((p["new"], len(p["have"])), ([], 3))
        (self.card / "old.mp3").write_bytes(b"x" * 1_100_000)
        with unittest.mock.patch.object(S, "_set_safe", lambda r: True), unittest.mock.patch.object(S, "_check_bad", lambda r: ""):
            self.assertEqual({r["on"] for r in S.card_plan(g)["rows"]}, {False})      # never ticked for clearing on name and size alone
        keep = S.settings()
        try:
            S.E.save_json(S.DATA / "settings.json", {**keep, "gear_new": [f"{t['name']}|{t['bytes']}|{int(t['clock'])}" for t in g["recorders"][0]["takes"]]})
            _, p = self.plan(self.card, done, off)
            self.assertEqual(([i["length"] for i in p["new"]], p["have"]), (["6h"], []))
        finally:
            S.E.save_json(S.DATA / "settings.json", keep)

    def test_b2b_needs_only_your_own_stick(self):
        self.wav(self.card, "ZOOM0002", "ZOOM0002_LR.WAV", 6, self.t0)
        _, p = self.plan(self.card)
        n, got = p["new"][0], {}
        mine = [{"n": 1, "title": "One", "artist": "Me", "bpm": 130, "genre": "Dub", "stars": 0, "length": 300}]
        for shazam in (False, True):
            runs, done = [], threading.Event()
            with unittest.mock.patch.object(S, "go_plan", lambda: {"new": [dict(n)], "trackid": [], "dest_ok": True}), unittest.mock.patch.object(S, "_pick_tracks", lambda d: (mine, [], "")), \
                    unittest.mock.patch.object(S, "gear_bring", lambda d, wait: got.update(d) or {"ok": True, "mp3": str(self.card / "x.mp3"), "tracks": 1}), \
                    unittest.mock.patch.object(S, "run_trackid", lambda mp3, it, no_shazam, force=False: runs.append(no_shazam) or ""), \
                    unittest.mock.patch.object(S, "set_health", lambda: done.set() or {"ok": 0, "warn": 0, "bad": 0, "sets": []}), unittest.mock.patch.object(S, "settings", lambda: {"dj_name": "Me"}):
                self.assertTrue(S.go_start({"takes": [n["take"]], "opts": {n["take"]: {"list": "E:\\|7", "b2b": True, "with": "Friend", "shazam": shazam}}})["running"])
                self.assertTrue(done.wait(5))
            self.assertEqual((got["root"], got["hid"], got["b2b"], got["shazam"], got["sure"]), ("E:\\", 7, "Friend", shazam, True))
            self.assertIn("Me b2b Friend", got["name"])
            self.assertEqual(runs, [not shazam])


class AutoLists(unittest.TestCase):
    """No list to choose: every track on the sticks is looked for in the recording by its sound."""
    def test_search_in_blocks_finds_the_same_as_one_long_search(self):
        import numpy as np
        L, rng = S.LS, np.random.default_rng(1)
        m = L.Recording.M
        for n in (m - 1, m, 4096, 4097, 9000):
            F = rng.standard_normal((n, L.NB)).astype(np.float32)
            T = F[max(0, n - m - 7):][:m]
            got = L.Recording(F).ncc(T if len(T) == m else np.zeros((m, L.NB), np.float32))
            self.assertEqual(len(got), max(0, n - m + 1))
            for p in {0, len(got) // 2, len(got) - 1} if n >= m else ():
                x, y = F[p:p + m], T - T.mean(0)
                self.assertAlmostEqual(float(got[p]), float((x * y).sum() / np.sqrt((x ** 2).sum() * (y ** 2).sum())), places=4)
            if n > m + 7:
                self.assertEqual(int(np.argmax(got)), n - m - 7)

    def test_what_is_heard_is_in_whatever_list_it_was_on(self):
        def stick(root, *hist):
            ids = {t: i for i, t in enumerate(dict.fromkeys(t for h in hist for t in h), 1)}
            return {"root": root, "db": {"tracks": {i: {"title": t, "artist": "Somebody", "length": 200, "path": f"/{t}.mp3"} for t, i in ids.items()},
                                         "history": {n: {"name": f"HISTORY {n}", "items": [ids[t] for t in h]} for n, h in enumerate(hist, 1)}}}
        two = [stick("E:", ["Old"], ["One"], ["Two", "Loaded only", "Two (Dub)"]), stick("I:", ["Three", "One"])]
        with unittest.mock.patch.object(S, "gear_scan", lambda: (two, [])):
            tracks, lists = S.auto_lists()
        self.assertEqual([t["title"] for t in tracks], ["Two", "Loaded only", "Two (Dub)", "One", "Old", "Three"])         # each once
        at = {"One": (900, 1100, 3), "Two": (300, 500, 4), "Two (Dub)": (310, 480, 3), "Three": (600, 900, 5)}
        with unittest.mock.patch.object(S.LS, "find", lambda f, ts, p: [dict(zip(("start", "end", "score"), at[t["title"]])) if t["title"] in at else None for t in ts]):
            keep, heard, hists = S.listen_auto("x.mp3", tracks, lists)
        self.assertEqual([(t["n"], t["title"], t["heard_at"]) for t in keep], [(1, "Two", 300), (2, "Three", 600), (3, "One", 900)])
        self.assertEqual((heard["found"], sorted(hists)), (3, [["E:", 2], ["E:", 3], ["I:", 1]]))


class HeardEnds(unittest.TestCase):
    def test_list_says_how_long_a_track_was_heard(self):
        text = S.DV.csv_text([{"n": 1, "title": "One", "artist": "Me", "heard_at": 60, "heard_to": 3725.4}, {"n": 2, "title": "Two", "artist": "Me", "heard_at": None}])
        self.assertIn("Start In Set,Heard To In Set", text)
        self.assertIn("0:01:00,1:02:05", text)

    def test_old_track_id_is_not_asked_to_search_everything(self):
        with unittest.mock.patch.object(S, "so808_version", lambda: "2.3.4"), unittest.mock.patch.object(S.E, "load_json", lambda p, d: {"k": {"mp3": "x.mp3", "tracks": [{"heard_at": 5}]}}), \
                unittest.mock.patch.object(S, "_so808_call", side_effect=AssertionError("must not run")):
            self.assertIn("not up to date", S.run_trackid("x.mp3", {}, no_shazam=False))


class SetGaps(unittest.TestCase):
    def test_a_track_ends_and_the_partners_track_is_not_called_yours(self):
        d = TMP / "gaps" / "my sets" / "Night_trackid"
        d.mkdir(parents=True)
        (d / "tracklist.csv").write_text("start,artist,title,status,hits,providers\n0:01:00,Me,One,list,0,crate boy\n0:02:00,Me,One,ok,3,shazam\n"
                                         "0:20:00,Them,Theirs,ok,3,shazam\n0:25:00,ID,ID,unknown,0,\n", encoding="utf-8")
        rec = {"k": {"name": "Night", "listened": True, "tracks": [{"title": "One", "artist": "Me", "heard_at": 60, "heard_to": 300},
                                                                  {"title": "Two", "artist": "Me", "heard_at": 2000, "length": 200}]}}
        real = S.E.load_json
        with unittest.mock.patch.object(S, "trackid_out", lambda: TMP / "gaps"), \
                unittest.mock.patch.object(S.E, "load_json", lambda p, x: rec if p == S.SETS_IN else real(p, x)):
            got = S.my_set_tracklists()[0]["tracks"]
        self.assertEqual([(t["title"], t["t"], t.get("to"), t.get("other")) for t in got],
                         [("One", 60, 330, None), ("Theirs", 1200, 1500, 1), ("Two", 2000, 2250, None)])


class PartnerList(unittest.TestCase):
    def test_their_list_fills_the_stretches_that_are_not_yours(self):
        theirs = S.partner_rows("1. Aa - First\n02) Bb - Found (Some mix)\n\n808 State - Last – live")
        self.assertEqual([t["artist"] for t in theirs], ["Aa", "Bb", "808 State"])
        rows = [{"t": 0, "to": 300, "artist": "Me", "title": "One"}, {"t": 900, "to": 1000, "artist": "?", "title": "Found", "other": 1},
                {"t": 1500, "to": 1800, "artist": "Me", "title": "Two"}]
        got = S.merge_partner(rows, theirs, 2400)
        self.assertEqual([(t["title"], t["t"], t.get("est", 0)) for t in got],
                         [("One", 0, 0), ("First", 300, 1), ("Found (Some mix)", 900, 0), ("Last – live", 1000, 1), ("Two", 1500, 0)])

    def test_saved_with_the_set_and_counted(self):
        d = TMP / "partner" / "my sets" / "Duo_trackid"
        d.mkdir(parents=True)
        (d / "tracklist.csv").write_text("start,artist,title,status,hits,providers\n0:00:00,Me,One,list,0,crate boy\n0:05:00,ID,ID,unknown,0,\n", encoding="utf-8")
        with unittest.mock.patch.object(S, "trackid_out", lambda: TMP / "partner"), unittest.mock.patch.object(S, "set_secs", lambda n: 900):
            r = S.save_partner("Duo", "Aa - x\nAa - y")
            self.assertEqual([(t["who"], t["t"]) for t in r["rows"]], [("you", 0), ("partner", 300), ("partner", 600)])
            self.assertIn(["Artists more than once", "Aa ×2"], r["stats"])
            self.assertEqual(len(S.save_partner("Duo", "")["rows"]), 2)               # emptied: as before


class NothingForAnOutsideService(unittest.TestCase):
    def test_no_button_or_call_hands_data_to_claude(self):
        import re
        APP = HERE.parent / "desktop" / "app"
        text = "".join(f.read_text(encoding="utf-8") for f in [*APP.glob("*.py"), *APP.glob("*.html"), *APP.glob("ui/*.js"), APP.parent / "CrateBoy.bat"])
        self.assertEqual(re.findall(r"(?i)(?:for|from|to|ask) claude|claude\.ai|anthropic|/api/prompt|send_wishes|wishes\.md", text), [])


class PlayWithoutLights(unittest.TestCase):
    def test_nothing_tells_a_light_program_what_plays(self):
        self.assertNotIn("strobo", "".join((TMP / "cb" / "app" / f).read_text(encoding="utf-8").lower() for f in ("server.py", "ui.html", "couch.html", "ui/base.js", "ui/sets.js")))
        c = S.play_report({"set": "Night", "state": "playing", "pos_s": 12})
        self.assertEqual((c["set"], c["state"], c["pos_s"]), ("Night", "playing", 12))
        self.assertFalse({"lights", "lead_ms", "strobocop", "map"} & set(c))
        self.assertEqual(S.couch_clock()["state"], "playing")                # the phone's follow page still works
        self.assertEqual(S.play_report({"set": "", "state": "stopped"})["state"], "stopped")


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


class Repairs(unittest.TestCase):
    def test_a_public_repo_is_neither_saved_nor_used(self):
        S.E.save_json(S.DATA / "settings.json", {})
        S.PRIVATE_OK.clear()
        srv = S.ThreadingHTTPServer(("127.0.0.1", 0), S.H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_port}/api/link/save"
        body = json.dumps({"owner": "o", "repo": "pub", "token": "t"}).encode()
        try:
            with unittest.mock.patch.object(S.G.Link, "test", lambda self: {"private": False}):
                with self.assertRaises(urllib.error.HTTPError):
                    urllib.request.urlopen(urllib.request.Request(url, data=body))
                self.assertNotIn("github", S.settings())
                S.E.save_json(S.DATA / "settings.json", {"github": {"owner": "o", "repo": "pub", "token": "t"}})      # saved by an older version
                with unittest.mock.patch.object(S.G.Link, "put_bytes", side_effect=AssertionError("sent to a public repo")):
                    S.link_round()
                self.assertIn("PUBLIC", S.LINK["msg"])
            S.LINK["now"] = False
            urllib.request.urlopen(urllib.request.Request(url, data=body)).close()
            self.assertEqual(S.settings()["github"]["repo"], "pub")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_a_website_in_the_browser_gets_nothing(self):
        srv = S.ThreadingHTTPServer(("127.0.0.1", 0), S.H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        me = f"http://127.0.0.1:{srv.server_port}"

        def ask(path="/api/version", data=None, **h):
            try:
                with urllib.request.urlopen(urllib.request.Request(me + path, data=data, headers={k.replace("_", "-"): v for k, v in h.items()})) as r:
                    return r.status
            except urllib.error.HTTPError as ex:
                return ex.code
        try:
            up = "/api/upload?name=evil.txt"
            self.assertEqual([ask(), ask(Origin=me), ask("/", Sec_Fetch_Site="cross-site", Sec_Fetch_Dest="document")], [200] * 3)
            self.assertEqual([ask(up, b"x", Origin="https://evil.example"), ask(Host="evil.example"), ask(Sec_Fetch_Site="cross-site"), ask(Origin="null")], [403] * 4)
            self.assertFalse((S.IN / "evil.txt").exists())
        finally:
            srv.shutdown()
            srv.server_close()

    def test_undo_needs_the_original(self):
        d = Path(tempfile.mkdtemp(dir=TMP))
        for n in ("flac", "mp3", "_done"):
            (d / n).mkdir()
            (d / n / "a.mp3").write_bytes(b"music")
        e = {"flac": str(d / "flac"), "mp3": str(d / "mp3"), "done": str(d / "_done"), "src": str(d / "in" / "album"), "files": 1}
        (d / "_done" / "a.mp3").unlink()
        with self.assertRaises(RuntimeError):
            S.I.undo(e)
        self.assertTrue((d / "flac" / "a.mp3").exists() and (d / "mp3" / "a.mp3").exists())
        (d / "_done" / "a.mp3").write_bytes(b"music")
        S.I.undo(e)
        self.assertEqual([(d / "flac").exists(), (d / "mp3").exists(), (d / "in" / "album" / "a.mp3").exists()], [False, False, True])

    def test_card_ticks_only_what_passed_its_check(self):
        d = Path(tempfile.mkdtemp(dir=TMP))
        (d / "set.mp3").write_bytes(b"x" * 1_000_001)
        hole = "hole of 80 ms at 1:00"
        checks = {"good": {"ok": True, "problems": []}, "in the recording": {"ok": False, "problems": [hole], "holes": [{}], "made_here": 0},
                  "made here": {"ok": False, "problems": [hole], "holes": [{}], "made_here": 1}, "short": {"ok": False, "problems": ["length is 1:00, planned 60:00"], "holes": [], "made_here": 0},
                  "never": None}
        takes = []
        for n, k in enumerate(checks):
            w = d / "STEREO" / "FOLDER01" / f"ZOOM000{n}.WAV"
            w.parent.mkdir(parents=True, exist_ok=True)
            w.write_bytes(b"raw")
            takes.append({"id": k, "name": w.stem, "wav": str(w), "mode": "stereo", "secs": 3600, "bytes": 3, "brought": {"name": k, "mp3": str(d / "set.mp3"), "check": checks[k]}})
        with unittest.mock.patch.object(S, "go_plan", lambda g=None: {"new": []}):
            rows = S.card_plan({"recorders": [{"root": str(d), "takes": takes}]})["rows"]
        self.assertEqual({r["take"]: (r["on"], r["keep"]) for r in rows},
                         {"good": (True, False), "in the recording": (True, False), "made here": (False, True), "short": (False, True), "never": (False, True)})

    def test_clearing_deletes_only_the_ticked_recording(self):
        d = Path(tempfile.mkdtemp(dir=TMP))
        (d / "set.mp3").write_bytes(b"x" * 1_000_001)
        takes = []
        for n in (1, 2, 3):
            w = d / "STEREO" / "FOLDER01" / f"ZOOM000{n}.WAV"
            w.parent.mkdir(parents=True, exist_ok=True)
            w.write_bytes(b"raw%d" % n)
            takes.append({"id": str(n), "name": w.stem, "wav": str(w), "mode": "stereo", "secs": 3600, "bytes": 4})
        for t in takes:
            t["brought"] = {"name": "set " + t["id"], "mp3": str(d / "set.mp3"), "check": {"ok": True}}
        S.E.save_json(S.SETS_IN, {S._take_key(t): t["brought"] for t in takes})
        rec = [{"root": str(d), "takes": takes}]
        with unittest.mock.patch.object(S, "gear_state", lambda: {"recorders": rec}), unittest.mock.patch.object(S, "go_plan", lambda g=None: {"new": []}), \
                unittest.mock.patch.object(S.DV, "scan", lambda: ([], rec)), unittest.mock.patch.object(S, "raw_dir", lambda: d / "raw"):
            self.assertTrue(S.card_clear({"clear": ["1", "2"], "keep": ["2"]}).get("ok"))
            for _ in range(100):
                if not S.CARD["busy"]:
                    break
                time.sleep(0.05)
        self.assertEqual(S.CARD["result"]["problems"], [])
        self.assertEqual([Path(t["wav"]).exists() for t in takes], [False, False, True])
        self.assertEqual([p.read_bytes() for p in (d / "raw").iterdir()], [b"raw2"])


if __name__ == "__main__":
    unittest.main()
