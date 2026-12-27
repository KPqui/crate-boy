# Crate Boy as a small Android app

Status: plan, nothing built.

**Goal:** open Crate Boy and the music is there, like in any music player: no folder to pick each time, no waiting, no
copies. Everything else stays as it is.

**Why a web page cannot do it:** a browser hands files to a page only for one visit. Brave blocks the way around it;
whether Chrome keeps the access after a restart is unclear. An installed app may ask Android once and keeps the access.

## How it works

A thin shell around the page that exists already, not a second Crate Boy.

- The app shows the live page. Rating, MUSIC, CRATE, SENT and SETUP are the same code, and page updates arrive as today.
  A new app file is only needed when the shell itself changes. The page also opens without internet, as now.
- **Folder:** picked once in Android's own window. Android remembers the permission for this one folder, only for reading.
  The app asks Android for the list of names in one go and opens a file only when its turn comes. It never writes, and
  leaves out Syncthing's own files (.stfolder, .stversions, .syncthing.*, *.tmp); "my sets" is read as today.
- **Playing:** a small player service with the usual notification and lock screen buttons, so Android does not stop the
  music when another app is open.
- **Page:** asks "am I inside the app?". If yes, it takes the list from the shell; in a browser all stays as it is.
  Tracks keep the same key (name and size), so ratings, half-made ones and the done list still fit.

## Screens

One new one: "Choose your music folder", only at the first start. UPDATE looks for new files without a window.

## Moving over

The app has its own storage. A button in SETUP in the browser, "MOVE TO THE APP", writes half-made ratings, the
done list, filters and the score into a file on the phone, which the app opens; it does not go over the internet. The
connection key is not in it: the app gets a key of its own, pasted once, which can be withdrawn alone. Before that, SENT must be empty (voice notes and set recordings are not moved). Nothing is deleted in the browser.

## Privacy and safety

- Permissions: internet, microphone (at the first press of the red button), notification, playing in the background.
  No access to all files, contacts or location. No trackers, no new service.
- Only the Crate Boy page may talk to the shell; any other link opens in the normal browser.
- What changes: whoever can change the live page could then also read the chosen folder. That is the owner's GitHub account:
  two-step login there is a condition for step 2.
- The app is signed with a key that carries no name. The key is kept in the private data repo, never in this one. If it is
  lost, the app has to be installed afresh and set up again.
- Before an app file leaves the build machine it is searched for names, email addresses and computer paths. The trial file
  does not go into this public repo.

## Installing, without the Play Store

The app file is downloaded and opened on the phone; Android asks to allow this source. From 2027 Google wants makers of
apps to register, in some countries since September 2026. Without registering, and so without giving a name, there is
Google's "advanced flow": one switch in the developer options and one wait of 24 hours, then a warning at each install.
The dates have to be checked again before building.

## Steps, each one tried on the phone before the next

0. **Chrome:** does it keep the folder after closing it completely, and how many seconds until sound? If that is good
   enough, no app is needed.
1. **Trial app:** pick the folder, list, play, close completely, open again. It has a name of its own and touches nothing.
   Measured: seconds from tapping the icon to sound; an hour of music with a locked screen; seeking; red button.
2. **Real app:** lock screen buttons, sets, moving over. The page change goes live only after a yes, as always.
3. **Settling in:** the browser version stays and keeps working.

## What can fail

| Risk | Answer |
|---|---|
| Music inside a page falls asleep with a locked screen | step 1 shows it; then the shell plays the files itself |
| Listing 500 files is slow here as well | the last list is kept: play at once, look for changes meanwhile |
| Syncthing removes a file that is about to play | skipped, as today |
| Rating in both, app and browser | the PC sorts it out (newest wins), but the counts differ: use one |
| Google's rules change again | the browser version remains |

Not testable without the phone: battery, headphones, lock screen, the maker's own battery limits.

## Needed to build

Google's Android tools (host dl.google.com) must be allowed for the build machine. Nothing on the PC.

## Done when

After a complete restart of the phone: tap the icon, tap play, music within 3 seconds, no folder window; one hour locked
without a stop; a rating reaches the PC.
