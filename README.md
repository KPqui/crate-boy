# Crate Boy

The owner's library rating tool, in two parts.

- **Phone app ("Pocket")** – open https://kpqui.github.io/crate-boy/ on the phone and "Add to home screen".
  Hold-to-talk notes and whole-set recordings. Sends them to the private inbox; the PC picks them up.
  RATE plays a music folder or single files from the phone and rates them, also without internet. The music is never uploaded.
  SENT shows what is waiting, what arrived on the PC and what went wrong.
- **PC app** – put `desktop/CrateBoy.bat` in its own folder and double-click it. It looks for a newer
  version on every start and installs it only after you say Yes, sets itself up the first time, and takes over data from older CrateBoy_v1.x folders.

Your legend, word list and rules are not in this public repo: they live in the private data repo.

Tests (invented data only): `python -m unittest discover tests` and `node tests/pocket.cjs`, `node tests/old_browser.cjs`, `node tests/pc_player.cjs` (needs ffmpeg and `pip install mutagen numpy pyrekordbox`).
The phone page must also run on Safari 15.6 (old tablets).
Changed `app.js`? Raise `?v=` in `index.html` and `sw.js`. Then copy `app.js` and `index.html` to `desktop/app/phone`: RATE on the PC is the same page. Changed `desktop/app`? Raise `VERSION`, or PCs will not update, and rewrite `WHATSNEW`: its one line is shown with the update question.
Plans: [fewer screens](docs/overhaul-plan.md), [one name for every release folder](docs/library-names-plan.md).
