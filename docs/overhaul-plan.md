# Plan: Crate Boy with fewer screens

**Goal.** You rate music. Crate Boy does the rest and only stops at what it cannot decide.
Ten tabs on the PC become four.

**Where it leads: a two-way update.** You open Crate Boy, and phone, Crate Boy and Rekordbox bring each other up to date.

| Way | 2.32.0 | Still by hand | Next step |
|---|---|---|---|
| Phone → Crate Boy | by itself, certain ratings are ready at once | unclear ones, spoken notes | notes become cards by themselves |
| Crate Boy → phone | by itself: lists, track lookup, what arrived, and since 2.33.0 a "2 rate" folder that follows the chosen playlists | a sync tool (Syncthing, over Wi-Fi) set up once | none planned |
| Rekordbox → Crate Boy | read directly from a copy of its database (switch on HOME), else from the export | nothing, once it is switched on | none planned |
| Crate Boy → Rekordbox | import file made by itself, a finished import is noticed | export before an import (only an export has the cues), import it, sync the sticks | write directly, first tested on a copy (choice A in [decisions.md](decisions.md)) |

**Rule for every removal:** whatever could be seen, changed or undone before stays reachable, and the change says where.

## What is slow today

A rating from the phone passes through five screens: DESK (tick it) → SORT SELECTED → SORT (KEEP) →
SAVE or GO (import file) → Rekordbox. Spoken notes where track and stars are certain already skip the check
in SORT. Tapped ratings, which are the most certain of all, do not.

## Every tab and function

| Today | Decision | In one sentence |
|---|---|---|
| **CRATE** collection numbers | keep | Moves to HOME, smaller. |
| CRATE next quests | merge | Becomes the to-do list that HOME is built around. |
| CRATE music for the phone | keep | One button, stays on HOME. |
| CRATE level, XP, streak | keep, small | One line at the top; it costs nothing and is part of the character. |
| CRATE wishes for Claude | merge | Moves to SETTINGS as a short list. |
| **DIG** drop zone and IN folder | automate | A dropped file is recognised and handled at once, without a LISTEN or MAKE CARDS click. |
| DIG phone link and arrivals | merge | The state shows on HOME, the key goes to SETTINGS. |
| DIG ears (model, language) | merge | Set once, so it belongs in SETTINGS. |
| DIG type or paste notes | remove | The phone form and the desk mic do this better. |
| DIG sessions list | automate | All open cards form one pile, so there are no sessions to open or name. |
| **DESK** mic | keep | Works from any screen with its key; the level meter sits at the top of RATE. |
| DESK notes list, tick, SORT SELECTED | automate | Every note and rating becomes a card by itself. |
| DESK legend | merge | Sits next to the card in RATE. |
| **SORT** card with stars, letters, genre | keep | This is the heart, but it only shows the unclear cards. |
| SORT copy for / paste from Claude | keep, hidden | A fallback under "more", because everyday use must work without Claude. |
| SORT re-draft | remove | Cards are rebuilt automatically when the rules change; edited ones stay. |
| SORT pending pile | automate | Tracks you do not own yet wait silently and return when they are in the collection. |
| **SAVE** burn button and two tick boxes | remove | GO already makes the import file by itself and checks that the export is fresh. |
| SAVE backup reminder | merge | One line in the Rekordbox steps on HOME. |
| **CHECK** tag typos | automate | Clean spelling goes along with the next import, after one yes for the whole list. |
| CHECK junk comments | keep | Emptying comments needs your yes, so it stays a list, reached from HOME. |
| CHECK incomplete, your notes | merge | Become a filter in RATE. |
| **INTAKE** filing new albums | keep | Works, saves a lot of time, and moves files, so it keeps its own screen and preview. |
| INTAKE web genres | automate | Looked up for the albums on screen without a click. |
| INTAKE copy / paste genres | remove | Web genres and your own words cover it. |
| INTAKE filters (7) and orders (2) | merge | Three are enough: to do, later, all. |
| **WANTS** dig list | merge | Second half of the same screen: want it → got it → file it. |
| WANTS filters (6) and orders (4) | merge | To dig, got, maybe; always sorted by most played. |
| **GO** bring sets in, Track-ID | keep, automate | Starts when card and stick are plugged in, after one yes. |
| GO check-up | merge | Only problems show, on HOME. |
| GO clear the card | keep | Deletes recordings, so it always asks twice, as now. |
| GO back to Rekordbox + sticks | merge | Moves to HOME, because it concerns every rating and not only sets. |
| GO by hand | keep, hidden | A fallback for a wrong stick list. |
| **PLAY** set player, couch page (lights: only in StroboCop) | keep | Same screen as GO: bring in, then listen. |
| Live rating on DESK / SORT | merge | Gone: sets play in RATE, with the form below. |
| Pad, A/B buttons, sizes, sound | keep | The look stays. |
| Phone TALK, TAP, SET, LIST, SENT, SETUP | merge | Done in 3.0: RATE (with MUSIC), CRATE, SENT, SETUP. |

## The four screens

1. **HOME**: "3 things need you", the phone state, the Rekordbox steps, music for the phone.
2. **RATE**: the phone page itself, playing from this disk: player, form, MUSIC, CRATE. Tracks to rate are the same pool as on the
   phone, and what is rated on one is done on both.
   **CARDS**: one pile of unclear cards, desk mic.
3. **SETS**: bring in, listen.
4. **NEW MUSIC**: dig list and filing.

A small gear opens SETTINGS (phone key, folders, mic, model, language, wishes).

## What still needs a hand

- Rekordbox: export the collection, import the file, sync the stick. A direct way into its database exists and could
  remove most of these steps, but it is unofficial. It gets tested on a copy first: see choice A in
  [decisions.md](decisions.md).
- Clearing the card, filing albums, emptying comments: always a yes first.

## Data

All files in OUT stay as they are. Before the first start of the new version Crate Boy copies
`OUT/.crateboy` to a dated backup. Old sessions are read as one pile, never rewritten in bulk.

## What can go wrong

- *A rating lands on the wrong track.* Only exact title + artist goes through without a look; HOME lists what was
  decided automatically, with undo.
- *Something removed is missed.* It is hidden first and only deleted from the code after two quiet weeks.
- *An update breaks the app.* Each step is its own release, tested with invented data.

## Order

0. Done in 2.28.0, from the [field check](decisions.md): newest rating wins, daily backup, damaged files are never
   treated as empty, "fix last" on the phone.
1. Done: tapped ratings go straight to "ready" (2.31.0), spoken notes become cards by themselves (2.35.0). A later note
   lands on its track, unless you changed that card: then it asks. Notes from before stay in the list.
2. Done in 2.31.0: HOME shows the three ways, everything on its way to Rekordbox (with CHANGE) and the next step there;
   SAVE is gone. Its parts: import file, waiting ratings, tidied comments, older export, backup reminder and import
   folder are all on HOME.
3. Done in 2.32.0: read Rekordbox directly, only reading. If it fails, the last export is used.
4. Built for the version after 2.35.0, not released yet: RATE from DESK + SORT + CHECK. All open cards are one pile; single days and
   recordings, copy and paste for Claude and deleting are in its picker and under MORE.
5. Built for the version after 2.35.0, not released yet: SETS from GO + PLAY, NEW MUSIC from INTAKE + WANTS, SETTINGS. The page code is
   one file per screen in `desktop/app/ui/`. Kept although the table says merge: the order "most played" in NEW MUSIC.
   Not built yet: SETS starting by itself when card and stick are plugged in.
6. Phone page: live as 3.0, see [phone-plan.md](phone-plan.md). Its PC side is on this branch.
7. Remove what stayed hidden, and replace names and initials left in the public code with neutral words.
