# Updates

Consoles get small updates from this repository. Each update belongs to one **track**, and every console follows the tracks its user chose.

## Make an update

1. Change files: the launcher (`scripts/sync-launcher.sh FOLDER`) or one of the parts named in `scripts/updates.py`.
2. `scripts/updates.py changed` shows what is in no update yet.
3. Make one update for each kind of change:

   ```bash
   scripts/updates.py new controllers "Better sticks" --upgrade "The dead zone can be set for each stick." -f console/sensitivity.py
   scripts/updates.py new patches "Clock after sleep" --patch "The clock is right after sleep."     # without -f: everything that is left
   ```

   `--patch` repairs something, `--upgrade` improves it, `--feature` adds something. Each can be given several times and becomes a line on the card
   of the update. The parts of Omnix it changes and its size are worked out from its files.

   `--hardware bc250` keeps it to that board, `--enable omnix-x.service` turns on a service, `--needs 7` adds something it is built on.
   The script says whether consoles can take it over without a restart: only launcher files, but not `start` and `inflight.py`. Add `--restart`
   when the files alone do not show that a restart is needed.
4. **Commit the update together with its files** and push to `main`. The workflow *Publish updates* tests, signs and publishes it.

Tracks: `security`, `patches`, `controllers`, `drivers`, `features`, `emulators`, `system`, `experimental`.

## Try it first: the preview channel

`--preview` publishes an update only for consoles where *Update Preferences › Preview Channel* is on. They read `preview.json`, a signed list of its own;
everybody else reads `index.json`, which does not contain it. When it is good: `scripts/updates.py release ID`, commit, push. An update for everybody cannot
need one that is still a preview.

## Rules

- An update holds whole files. If two updates change the same file, the later one needs the earlier one, and brings it along even from a track that
  is off. **So one file with a finished and an unfinished change cannot be split**: put unfinished things in files of their own.
- Unfinished code in a file that others need stays asleep: `if updates.experiment('name'):` is true only where *Experimental features* is on.
- `scripts/updates.py check` tries every choice of tracks and refuses one where a launcher file wants something from another that is not there.
- `check` also tries every set of updates that rolling back can leave behind.
- `"engine": 3` in an update keeps it from updaters that cannot handle it (`ENGINE` in `updates.py`).
- Never change or remove a published update; make a new one. To stop a bad one, add `"withdrawn": true` to it: consoles without it no longer get
  it, unless a later update needs it.
- A new system image: publish it, then `scripts/updates.py new system "Bazzite 45.x" --image sha256:...`. Only consoles that run the image get it.

## What happens on a console

`console/updates.py` does the work as the user. For files outside the home folder it starts a copy that belongs to root
(`/usr/libexec/omnix/omnix-update`), which takes only update numbers and gets and checks everything itself.

- The list is on the branch `updates`, signed with sigstore by `.github/workflows/publish-updates.yml` on `main`. Another signer, a changed list, a file
  with a wrong checksum or a list older than the last one is refused. There is no signing key. **Whoever can push to `main` can publish.**
- Only the places in `PLACES` can be written, and as root only files whose names start with `omnix` or `bc250`.
- Files are saved before they are replaced. An error or a power cut in the middle puts all of them back.
- A file that somebody changed by hand is not replaced without asking.
- Looking for updates happens daily, weekly, monthly or never. Nothing is installed during a game.
- *Automatic Installation*: **Always** installs everything once nobody has used the console for a while (*Automatic Update Delay*), **Notify Only** says what
  waits, **Never** says nothing.
- **No restart needed** (`"live": true`): installed by itself when nobody is in the middle of something. The new launcher loads behind the old one and
  takes over on the same page; a message says what was updated. Can be switched off with *No-Restart Updates*. If the new version does not start, the old one
  goes on and the update is held back until somebody installs it from the catalog, or a newer one needs it.
- **Restart needed**: the person installs it. The page "Updating" (`console/cover.py`) covers the screen until the new launcher has drawn its first page.
- **Rolling back** takes out one update together with everything built on it, and puts its files together from what remains. Update 1, system images and
  updates that are part of the image stay. What was rolled back, and whatever needs it, is held back until it is installed from the catalog.
- **The catalog** installs single updates, also of types that are off, together with what they need.
- After an update, a launcher that has not come up in three starts is taken back.
- Once an image contains an update, the console's own copy of those files goes away.
