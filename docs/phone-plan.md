# Phone page: three tabs, one job each

Status: proposal, not built. Takes the place of the phone line in [overhaul-plan.md](overhaul-plan.md) (step 6), which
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
2. **MUSIC**: what to play or rate. Three buttons on top: TRACKS (filters, shuffle), SETS (play yours, record a new
   one), NAMES (spoken lists and tracklists, without sound). The folder button is here too.
3. **SENT**: what is waiting and what arrived; tap a rating to correct it. SETUP is folded in below.

## Every function keeps a place

| Today | Then |
|---|---|
| TALK: hold to talk, level, time | red button on every tab, records at the first press; level and time appear above it |
| TALK: letters with their meaning | on the buttons in RATE; the long version folded in under SENT |
| RATE: player, form, stars, SEND, half-made ratings | RATE, the same |
| RATE: LIST button (tracks, filters, sets) | MUSIC: TRACKS and SETS |
| RATE: UPDATE + PLAY | MUSIC, and in RATE as long as nothing is open |
| RATE: MORE (other folder, single files) | MUSIC: TRACKS |
| RATE: SET PLAYER with a file picked by hand | MUSIC: SETS, "open one file" |
| RATE: FIX LAST | SENT: tap any tapped rating, not only the last |
| RATE: COUCH link (home only) | MUSIC: SETS |
| LISTS: spoken lists, tracklists | MUSIC: NAMES |
| LISTS: record a set, recorded sets | MUSIC: SETS |
| SENT, SETUP | SENT |

## Taps for the usual things

| Wish | Today | Then |
|---|---|---|
| Say something about the playing track | 2 presses, and the form is out of sight | 1 press, the form stays |
| Play only 4 stars and up | RATE, LIST, filter, play | MUSIC, filter, play |
| Record a set | LISTS, scroll, start | MUSIC, SETS, start |
| Correct an older rating | not possible, only the last one | SENT, tap it |

## The PC side

Today the PC writes a spoken note down without knowing its track. The phone sends title and artist along from the first
version on; the PC ignores them until it gets a small change (put them in front of the text, as it does for tapped
ratings). Until then a note works as it does now.

## What can fail

- The first start without internet after the update: the page must open from the phone's own copy. Tested offline.

- The microphone picks up the music, or a Bluetooth headset switches to call sound: only a real phone shows this.
- A press by accident records a note: too short is thrown away, as now, and a clear sign shows that it records.
- Something ends up unreachable: a test opens every function of the table above in its new place.
- Work in progress is lost by the update: half-made ratings, filters and waiting items are read from the same storage.

## Done when

Every line of both tables is tried in the test browser, no name appears twice for different things, RATE still fits one
screen, and one person has used it on a real phone.
