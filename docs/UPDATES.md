# Updates

Consoles get small updates from this repository. Each update belongs to one **track**, and every console follows the tracks its user chose.

## Make an update

1. Change files: the launcher (`scripts/sync-launcher.sh FOLDER`) or one of the parts named in `scripts/updates.py`.
2. `scripts/updates.py changed` shows what is in no update yet.
3. Make one update for each kind of change:

   ```bash
   scripts/updates.py new controllers "Better sticks" -n "The dead zone can be set for each stick." -f console/sensitivity.py
   scripts/updates.py new patches "Clock after sleep"        # without -f: everything that is left
   ```

   `--hardware bc250` keeps it to that board, `--enable omnix-x.service` turns on a service, `--needs 7` adds something it is built on.
   The script says whether consoles can take it over without a restart: only launcher files, but not `start` and `inflight.py`. Add `--restart`
   when the files alone do not show that a restart is needed.
4. **Commit the update together with its files** and push to `main`. The workflow *Publish updates* tests, signs and publishes it.

Tracks: `security`, `patches`, `controllers`, `drivers`, `features`, `emulators`, `system`, `experimental`.

## Rules

- An update holds whole files. If two updates change the same file, the later one needs the earlier one, and brings it along even from a track that
  is off. **So one file with a finished and an unfinished change cannot be split**: put unfinished things in files of their own.
- Unfinished code in a file that others need stays asleep: `if updates.experiment('name'):` is true only where *Experimental features* is on.
- `scripts/updates.py check` tries every choice of tracks and refuses one where a launcher file wants something from another that is not there.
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
- Looking for updates happens every day, every week or never. Nothing is installed during a game.
- **No restart needed** (`"live": true`): installed by itself when nobody is in the middle of something. The new launcher loads behind the old one and
  takes over on the same page; a message says what was updated. Only when every waiting update is of this kind, and the person has not switched off
  *Install small updates by itself*. If the new version does not start, the old one goes on and the update is taken back.
- **Restart needed**: the person installs it. The page "Updating" (`console/cover.py`) covers the screen until the new launcher has drawn its first page.
- After an update, a launcher that has not come up in three starts is taken back.
- Once an image contains an update, the console's own copy of those files goes away.
