# Plan: one name and one depth for every release folder (proposal, nothing renamed yet)

**Goal.** Every release looks the same in every genre folder, and nothing that points to a file breaks.

## The name

    [Label 2019] Artist - Album [FLAC]

| Case | Example |
|---|---|
| Normal release | `[Sample Records 2019] Some Artist - Some Album [FLAC]` |
| Several artists | `[Sample Records 2019] Various Artists - Some Compilation [WAV]` |
| Single track | `[Sample Records 2019] Some Artist - Some Track [MP3]`, in its own folder like all others |
| Label or year unknown | `[2019] …`, `[Sample Records] …`, or no first bracket |
| Mixed formats | `[FLAC+MP3]` |

- **Square brackets**, because Windows does not allow `<` and `>` in names.
- The format is what the files in that folder really are. So the MP3 tree always says `[MP3]`.
- Year, not the full date: shorter, and shops often disagree about the day.
- Label first means folders sort by label. To sort by artist it would be `Artist - Album [Label 2019] [FLAC]`.
- At most 120 characters; a long album name is cut, never the brackets.

## The depth

Always `genre folder / release / files`.

- A folder that only holds another folder is dissolved.
- CD1 and CD2 go into one folder. If two files would then have the same name, the disc number goes in front.
- Loose tracks in a genre folder get their own release folder.
- Covers and booklets move along. File names stay as they are, apart from that disc case.

## What points to the old paths

| What | How it is kept right |
|---|---|
| **Rekordbox**: cues, grids, playlists, stars hang on the file path | The path of each existing track is changed, so everything else stays. The import file cannot do this safely: a new path may come in as a new track. |
| Crate Boy: log of filed albums (SHOW, UNDO) | Changed in the same step |
| Collection export in IN | Export once more afterwards |
| USB sticks | Carry their own copies; sync them again afterwards |
| Your recorded sets and Track-ID | Not in these trees, not touched |

For Rekordbox there are two ways. Its own function for missing files works by hand and in bulk. The free library
pyrekordbox changes the path directly, together with the analysis files. It is unofficial, needs Python 3.11 or newer, and
refuses to save while Rekordbox is open. **Advice:** test the direct way on a copy; Rekordbox's own function is the fallback.

## Steps

1. **New albums first.** INTAKE files everything new with this name and depth. No risk for what is there.
2. **List only.** Crate Boy shows every release with its old and new name, missing labels and years, and releases that
   are in the library twice. Missing details come from the tags, then from Discogs or MusicBrainz, which only see artist
   and album. You can correct each line.
3. **Doubles.** You choose which copy stays. The other one moves to a `_doubles` folder and is never deleted by Crate Boy.
   The copy with your cues and stars is suggested.
4. **Trial.** Five releases, then check them in Rekordbox: they play, with cues, stars and playlists.
5. **One genre folder, then the rest.**

## Safety

- Before each run: Rekordbox closed, and a backup of its database and analysis files.
- Folders are renamed on the same drive, not copied. A list of every old and new path is written first, so each run can be
  undone, also after a power cut.
- After each run: as many files and the same total size as before, and no track that Rekordbox cannot find. If anything is
  off, that run is undone.

## What can go wrong

- *Wrong label or year from the web.* Web finds are marked and wait for your yes.
- *Rekordbox changes its database in an update.* The version is checked first; an unknown one stops the run.
- *A path gets too long for Windows.* Checked in the list, before anything moves.

## Questions

1. Is `[Label 2019] Artist - Album [FLAC]` right, with folders sorting by label?
2. Start with step 1 (new albums) and step 2 (the list)? Neither changes anything in the existing library.
