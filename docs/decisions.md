# Field check and decisions (2026-12-22)

Nothing here is built. It checks Crate Boy against tools that already do parts of the same job.

## 1. What this is

A personal tool for one DJ with a large Rekordbox collection: rate and tag tracks quickly, anywhere, and get it all
into Rekordbox. It has one user, so it needs no accounts or store polish. It does need to be **very reliable with data**,
because months of ratings are in it.

## 2. Could something finished do it?

| Part | Finished tool | Verdict |
|---|---|---|
| Listen, tag on the phone | **Rekordbox's own Android app**: edits track and My Tag information, plays your library, syncs over the same Wi-Fi without a paid plan [1] | Closest replacement. **Try it once before building more phone features.** Not confirmed: stars on Android, and edits flowing back to the PC. Users report connection trouble [2]. It does not know your letters, spoken notes or genre picker. |
| Library care, tags, writing to Rekordbox | **Lexicon**: ratings, comments, own tags, duplicate and broken files, phone app in the paid plans (from $10.49 a month) [3] | Strong. Worth it only if CHECK and NEW MUSIC should grow. No sign that it does your spoken notes or set recordings. |
| Playing files on the phone | **Musicolet**: offline, lock screen, headphone clicks, remembers the queue [4] | A better player than ours, but the rating would live elsewhere. Ours stays because rating is the point. |
| Tidying tags in files | **Mp3tag** [5] | Use it for one-off jobs. Do not build a tag editor. |
| Filing new albums | **beets** [6] | Same idea as INTAKE. INTAKE works, so no change, but its rules are worth copying (below). |
| Set recordings, lists, listening check, lights | nothing found, not searched in depth | Keep ours. |

**So:** the special parts are the letters, the voice notes and the sets. The player, tag editor and library manager
should stay as small as they are.

## 3 + 4. What good tools have, and where Crate Boy stands

| Area | Standard | Crate Boy (2.27.0) |
|---|---|---|
| Core job | Rate or tag while listening | there |
| Main controls | Play, seek, skip, lock screen, headphones | there; not yet tried on a real phone |
| | Queue comes back after a restart [4] | partly: files must be opened again, then it goes on |
| Feedback | Shows what is waiting, done, failed | there |
| Unsure cases | Strong matches go through, weak ones ask [6] | partly: spoken notes yes, tapped ratings no (plan step 1) |
| Mistakes | Undo the last action [5] | **missing**: a sent rating cannot be corrected safely |
| Double entries | Noticed and settled by a clear rule [6] | **wrong**: rated twice, the older stars win in the import file (tested) |
| Preview | See changes before they are written [6] | there for filing and tag fixes |
| Backup | Copy before writing, with a way back [7] | **missing** for our own data; Rekordbox is a reminder only |
| Failure | A damaged file never means empty data | **missing**: a damaged notes file counts as empty, and the next save overwrites it (reading tested) |
| Interrupted work | Goes on where it stopped [6] | there for phone recordings |
| First use | Guided connection and folders | partly: spread over tabs; enough for one user, better with SETTINGS |
| Speed | Large collections stay quick | not measured with a full collection |
| Access | Zoom, labels, not colour alone | partly: the phone page blocks zoom, some buttons have no label |
| Privacy | Works offline, no trackers | there on the phone; the PC window still loads fonts from Google |
| Accounts, sharing, streaming, statistics | common | not needed |

## 5. Suggested basics

| What | Why it is standard | Effort | When |
|---|---|---|---|
| Newest rating wins | Correcting yourself must work | small | **before the trip** |
| Damaged file: stop, keep it, say so | Never lose data silently | small | **before the trip** |
| Daily copy of Crate Boy's data, last 14 kept | Lexicon backs up before the first sync each day [7] | small | **before the trip** |
| "Fix last" on the phone: opens the last rating again | Undo is basic | small | **before the trip** |
| Allow zoom, label the buttons | Basic access | small | later |
| PC fonts from the app itself | No outside service needed | small | later |
| Remember the opened folder on the phone | Players keep their queue | medium | later, only if reopening annoys |
| Automatic Rekordbox backup before import | See choice A | medium | with choice A |

## 6. Choices that are costly to change later

**A. How ratings get into Rekordbox.** The overhaul plan first said there is no way but the import file. That was
wrong.
- *Import file (today):* official, but by hand. Since version 5.6.1 Rekordbox skips known tracks when a whole playlist is
  imported; selecting the tracks first works [8]. Our steps already say so. It overwrites whole tracks, cues included,
  so the export must be fresh.
- *Straight into the database:* Lexicon does this and recommends it over the import file [3]. A free library,
  pyrekordbox, can do it too; it is unofficial, says to back up first, and refuses to save while Rekordbox is open [9].
  It would remove three of the five hand steps. The risk is the whole collection after a Rekordbox update.
- **Advice:** keep the import file for the trip. Afterwards test the direct way on a copy, stars, comment and genre only.
  Switch only if that works and an automatic backup exists.

**B. Own phone page or Rekordbox's app.** **Advice:** keep ours for the trip and try Rekordbox's app with ten tracks. If
stars and comments come back to the PC, stop extending our player.

**C. Exact matches without a check.** **Advice:** yes, when title and artist are exactly the same and only one track fits.
Everything decided this way is listed and can be undone.

## Sources

The sites of Rekordbox, Lexicon, Mp3tag and Musicolet could not be opened from the work machine, so 1 to 5, 7 and 8 come
from search extracts of these pages. 6 and 9 were read in the packages themselves.

1. rekordbox.com: Android app (2021), how to use Mobile Library Sync (2021)
2. community.pioneerdj.com and forums.pioneerdj.com: Mobile Sync threads, 2020 to 2024
3. lexicondj.com: pricing, manual "Sync to Rekordbox: XML or Direct Sync"
4. Musicolet listings and release notes (apkmirror.com, bluestacks.com), not the maker's own site
5. docs.mp3tag.de: Edit menu
6. beets 2.15.0 documentation: tagger guide, command line, configuration
7. lexicondj.com: "How to restore a Lexicon or DJ app backup"
8. lexicondj.com manual (names versions 5, 6 and 7); mixo.dj: Rekordbox XML import bug
9. pyrekordbox 0.5.0: project page and source code; tested by its makers with Rekordbox 5.8.6, 6.7.7 and 7.0.9
