# Phone page: four tabs, one job each

Status: built as phone 3.0. Clear beats few: the owner prefers room over fewer pages, and rating and music in one place. Takes the place of the phone line in [overhaul-plan.md](overhaul-plan.md) (step 6), which
kept TALK as a tab of its own.

**Goal:** hear a track, rate it by tapping or talking, without leaving the screen. Everything to choose from is in one
place. Data: one thing is new, a spoken note also carries title and artist of the track that was playing.

## What is wrong today (2.14)

- RATE has a LIST button, and LISTS is also a tab. They hold different things under one name.
- TALK only shows the letters, and RATE has the same letters on its buttons.
- The red button is on every tab, but outside TALK the first press only switches the tab and records nothing.
- Recording a set is under LISTS; playing a set is under RATE, once as YOUR SETS and once as SET PLAYER under MORE.

## The screens

1. **RATE**: player, form, SEND. Holding the red button records right here; the music gets quiet meanwhile.
   **MUSIC** is its second face, one tap away: TRACKS (folder, filters, shuffle), SETS (play yours, record a new one),
   NAMES (spoken lists and tracklists, without sound).
2. **CRATE**: your score and your library, see below.
3. **SENT**: what is waiting and what arrived; FIX corrects any rating. "2 waiting" at the top of every tab leads here.
4. **SETUP**: connection, what the letters mean, version.

## CRATE: score and facts

**Score.** The same as on the PC, not a second one: digger title, level, bar to the next one, streak, today. The PC
counts a track once it is on its way into Rekordbox; the phone shows its own newer ratings as "+12 on the way". The PC
has to send its score along for that (small PC change). Until then the phone shows what was rated on this phone and says so.
The seven titles are used up after 150 tracks: titles already reached stay, new ones come on top with
wider steps. The PC sends title and bar, so the phone needs no table of its own. "On the way" leaves out what the PC
has counted already.
One XP a track, however many tags: more for speed or number of tags would reward careless ratings.

**Up to three quests**, picked from what helps most: finish the half-rated ones, rate ten today, rate five from the blind spot.

**Facts, only those that say something about the collection:**

| Fact | Why it matters for a DJ |
|---|---|
| CRATE RATED, in percent | how much of the collection can be found by quality at all |
| READY TO PLAY: 4 stars and up, with genre and energy | what can go straight into a set |
| GAPS: these ready tracks per role and per energy | many peak tracks but hardly any for the end of the night |
| STARS: how many of each | if nearly all are 4, the stars no longer sort anything |
| BLIND SPOT: large genre with the smallest share rated | where unheard good ones are likely |
| BEST DIG: genre with the largest share of 4 and up, from 20 rated on | where digging pays off |
| GENRES, ARTISTS: tracks, share rated, average; artists by average (from 3 ratings on) and by number | who and what to trust when digging |
| LABELS: the same | needs the PC: `labels` in pocket_lib.json.gz, rows of name, tracks, rated, sum of stars |
| FACT OF THE DAY (share of 5 stars, song with most versions, pace) | fun |

All from the track list the phone already has, so it works offline and nothing new is sent. Later, with data from the PC:
FORGOTTEN GEMS (4 stars and up, not played for long). Left out: total hours, collection value, comparisons with others.

## Every function keeps a place

| Today | Then |
|---|---|
| TALK: hold to talk, level, time | red button on every tab, records at the first press; level and time appear above it |
| TALK: letters with their meaning | on the buttons in RATE; the long version in SETUP |
| RATE: player, form, stars, SEND, half-made ratings | RATE, the same |
| RATE: LIST button (tracks, filters, sets) | MUSIC: TRACKS and SETS |
| RATE: UPDATE + PLAY | MUSIC, and in RATE as long as nothing is open |
| RATE: MORE (other folder, single files) | MUSIC: TRACKS |
| RATE: SET PLAYER with a file picked by hand | MUSIC: SETS, "open one file" |
| RATE: FIX LAST | SENT: FIX at any tapped rating, not only the last |
| RATE: COUCH link (home only) | MUSIC: SETS |
| LISTS: spoken lists, tracklists | MUSIC: NAMES |
| LISTS: record a set, recorded sets | MUSIC: SETS |
| SENT, SETUP | the same |
| PC only: title, level, streak | CRATE |

## Taps for the usual things

| Wish | Today | Then |
|---|---|---|
| Say something about the playing track | 2 presses, and the form is out of sight | 1 press, the form stays |
| Play only 4 stars and up | RATE, LIST, filter, play | MUSIC, filter, play (the same) |
| Record a set | LISTS, scroll, start | MUSIC, SETS, start |
| Correct an older rating | not possible, only the last one | SENT, FIX |

## The PC side

Today the PC writes a spoken note down without knowing its track. The phone sends title and artist along from the first
version on, as fields of their own (`playingTitle`, `playingArtist`, taken when the press starts). The PC ignores them
until it gets a small change, and then uses them only as a hint when the note itself names no track: "the one before was
better" must not end up on the wrong song. Until then a note works as it does now.

## What can fail

- The first start without internet after the update: the page must open from the phone's own copy. Tested offline.

- The microphone picks up the music, or a Bluetooth headset switches to call sound: only a real phone shows this.
- A press by accident records a note: too short is thrown away, as now, and a clear sign shows that it records.
- Something ends up unreachable: a test opens every function of the table above in its new place.
- Work in progress is lost by the update: half-made ratings, filters and waiting items are read from the same storage.

## Done when

Every line of both tables is tried in the test browser, no name appears twice for different things, RATE still fits one
screen, and one person has used it on a real phone.
