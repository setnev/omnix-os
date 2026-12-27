# Omnix

Omnix is the BC-250’s controller-operated home screen. It opens games by console and title, runs native Linux games and emulators, and opens Steam Big Picture.

## Home and games

Every button has one name, the same on each page (`gamepad.NAMES`). The bar at the bottom shows them, with the controller in use at its left.

| Name | 8BitDo | Xbox | PlayStation | Nintendo |
| --- | --- | --- | --- | --- |
| Select | A | A | Cross | A |
| Back | B | B | Circle | B |
| Options | − | View | Create or Share | − |
| Quick Menu | + or R4 | Menu | Options | + |
| Apps | Heart or L4 | Xbox | PS | Home |
| Next game on Home, console in the Library | LB / RB | LB / RB | L1 / R1 | L / R |

The other two face buttons only type: delete and space on the on-screen keyboard. L4 and R4 can be given something else under its page in Control Center › Controllers.

The tabs are Home, Favorites, Consoles, Collections and Library: press Up to get to them. The shoulder buttons do not change the page. They turn the carousel on Home, change the console in the Library, and change the tab in the in-game Guide and in Search. Right of the tabs are search, downloads, the Control Center and the picture of who is playing, which opens their profile. **Apps** opens the side menu with search, the programs, Switch user, Sleep, Restart and Shut down. Hold it to return home. The **Quick Menu** has sound, performance and the running game. Hold the two small menu buttons together to leave Steam or exit a supported emulator. Steam also has its own controller menus.

### The page menu

The Options button opens a small menu over the page (`page_menus.py`). It shows the same rows as the Control Center, and Back closes it.

| Page | Its menu |
|---|---|
| Home | Remove from Recently Played, add to or remove from Favorites, Home ribbons, Game info, Parental controls |
| Favorites | Remove, move in the list, sort, layout, and the options of the game |
| Consoles | The settings of the console, as in the Control Center |
| Collections | New collection, add to Home, choose games, rename, delete |
| Library | Search, show, genre, sort, and collections and favorites for the game |

### Home

Home starts with the carousel of **Recently Played** and the **Favorites** below it; both fit on the screen at every text and cover size. **Home ribbons** in the page menu shows and orders the others: collections, consoles, installed games and recently added games.

### Collections

People can make their own collections (`collections.json` in their profile) next to those that fill themselves. **Add to Home** puts a collection in the Collections ribbon.

### Console pictures

Each console's picture is its photo on a generated stage (`scenes.py`): a background that suits the console, in its colour, with light, reflection and shadow. Consoles › Options › Tile and details changes the photo, the background and the colour.

### PS5 controller firmware

Open **Control Center → Controllers → your DualSense or DualSense Edge → Controller firmware**.
Omnix checks the installed version against Sony’s catalog. You can check over Bluetooth. To install an update,
close games and Steam, charge the controller to at least 50%, connect it directly with a USB data cable and
choose **Check for updates** again. Choose **Update controller**, then hold Select on the confirmation screen.
Update one controller at a time.

This unofficial updater uses Sony’s original controller firmware. **Keep the cable connected and the console on**
until Omnix confirms the new version. Interrupting an update can leave the controller unusable.
If verification fails, wait for the controller to restart and check its version before trying again.
If the release is unsupported, use PlayStation Accessories on Windows or a PS5.
Omnix checks the model, firmware series, version, size and SHA-256 digest. New Sony releases need a reviewed
digest in Omnix before installation. No controller firmware is bundled with Omnix.

### Player order

Omnix maps connected controllers automatically when you launch a game. The controller you last used in Omnix becomes Player 1. The other connected controllers fill the original console’s available slots. The **Controller map** on each console’s home screen shows the default buttons and opens a full layout with labels for the current controller.

To set a fixed order, open Consoles, choose the console’s **Options** and select its controller entry. Pick a controller for each slot, or select **Assign in order** and press both shoulder buttons on each controller in sequence before saving. To leave a gap, assign the later player directly. Saved assignments apply the next time a game opens. Use **Use automatic order** to return to the default.

A disconnected controller keeps its slot and can reconnect during play. Omnix passes standard buttons, sticks and triggers in assigned slots. **Use emulator controls** restores the emulator’s own setup for accessories that need motion, touch or rumble support.

Some titles require their multiplayer option or a multitap. Assigning Player 3 or 4 enables the port-one multitap for PlayStation and PlayStation 2 and the port-two multitap for Super Nintendo. NES multiplayer support depends on the title’s controller configuration. Windows games and Steam use their own input settings.

### Vibration

A game shakes its virtual player pad; `vibration.py` answers it and passes the strength on to the controller in the player's hands. While a game stores an effect, the kernel keeps that pad locked until the answer comes, for up to 30 seconds. Three rules follow, and `test/ffstall.py` checks them:

- **Nothing in the bridge's process opens a player's pad while a game runs.** python-evdev asks a device what it is without letting go of Python's lock, so the bridge and the game would wait for each other: until 21 December 2026 a game could freeze for 30 seconds this way. `controller_slots.is_player_pad` knows these pads from `/sys` without opening them, and every other device is opened once and remembered.
- **Every message is answered by itself.** One that the game has given up on must not take the next one with it.
- **A bridge that stands still for more than a second says so in the log:** `Controllers: the bridge stood still for … s`.

The 8BitDo Ultimate 2C cannot vibrate over Bluetooth: it describes its motors, but does not offer them on that connection. Its page says so. On its own receiver (switch on the back) Linux drives it like an Xbox 360 controller, with vibration.

## The Guide

A panel at the right over a running game, for what is wanted without leaving it. It is **off** until somebody switches it on in Control Center › In-Game › Guide (kept per profile) (hold). Off, the Apps and Quick Menu buttons do over a game what they always did.

| Button over a game | Guide on |
| --- | --- |
| Apps, short | opens the Guide on Session, closes it again |
| Apps, held, and Apps with another button | as before |
| Quick Menu | opens it on Quick; from another tab it changes to Quick |
| Tabs / Select / Back / Options | the five tabs / use a row / one step back, then the game / hold time of that row |

- **Session:** resume, screenshot, Control Center (Back returns to the same tab and row), Apps, Home, restart and close. Closing asks first, then asks the game's window to close, and waits 6 seconds. A game that stays is never ended by itself: the Guide asks, and *Force close* is a question of its own.
- **Quick:** volume, mute, output, overlay, network, Bluetooth. **Performance:** what the board measures, the four profiles, overlay, frame limit. **Controllers:** link, charge, player. **Media:** the last pictures, when the game last saved, when that was backed up.
- **Never made up:** what cannot be measured says N/A. The launcher cannot read a game's frame rate; the overlay inside the game shows it. A BC-250 gives no graphics load or power either. The overlay and the frame limit say "next start" when the running game was started without them.
- **Where it opens:** over games that Omnix started, whose window it knows, on a desktop that can show see-through windows. In every other case (Steam, a game that reads a controller past the kernel's input devices, something that stays pressed for two seconds) the usual menus open. One line per case is in the journal: `journalctl --user -u app-net.omnix.Console@autostart.service | grep Guide:`. It holds no names.
- **Who has the controllers** (`guide_input.py`): the launcher takes the pads only when nothing is pressed, sticks and triggers included, tells the game's `ControllerBridge` to hold still and waits for its answer. Only then is the Guide shown. The way back is the same in reverse, so the button that closes the Guide never reaches the game. The two processes tell each other with file locks, which the kernel drops when either of them dies.
- **Files:** `guide.py` (what it does), `guide_paint.py` (how it looks), `guide_input.py` (the controllers), `guide_session.py` (readings, pictures, saves). The preference is `guide` in `~/.config/omnix/system.json`: `{"version": 1, "on": false}`. To take it back, switch it off; anything that is not exactly this counts as off.
- **Tests:** `test/guidelease.py` (hand-over, on its own), `test/guide.py` (all actions), `test/guidepads.py sdl|raw` (software pads, the real reader and the real bridge), `test/hud.sh 1920 1080 guidehud` (real windows), `test/hud.sh 1920 1080 guidecost` (what it costs in frames).

Measured on a BC-250 with software controllers over an OpenGL test program, in a private desktop session (22 December 2026):

| | Result | Target |
| --- | --- | --- |
| Button to first picture, 95 % of 40 | 40 ms | 220 ms |
| Taking the controllers, 95 % of 100 | 25 ms | |
| Closing to the first press in the game, 95 % of 100 | 102 ms | 200 ms |
| Frame time while open, median / slowest 1 % | up to +0.3 % / up to +3.7 % | 2 % / 5 % |
| Memory | +14 MB | 30 MB |
| Timers while closed | none | none |

**First evening in a real game** (21 December 2026, an 8BitDo pad, Dolphin): it opened and closed over the game. Three times it did not, because the game's controller bridge stood still; that was the fault described under Vibration, not the Guide's. **Not tested yet:** other emulators and more than one player. That is why it stays off.

## Game cards

Open a game’s **Options → Game info → Download card** for one ROM. Use **Choose match** to pick a different result or resolve an ambiguous match. Omnix first looks for the same title, then leaves out what the file name adds (regions, tags, release groups), reads the title inside Wii, GameCube and PSP files, and last accepts a title that holds it whole. When nothing is certain it offers what fewer words find. Without a front cover in the catalog it uses a poster, a flyer, a 3D box or the cover from another console. Newer games that the catalog only knows as Windows games (Helldivers II) are found too, also by their other names. PlayStation games that are folders are looked up by the title inside them.

**Also look on Steam** (Control Center → Games → Game cards) uses Steam as a second source for PS3, PS4, PS5, Xbox 360 and Switch games: when LaunchBox has no such game or no cover for it. Only the same title is taken by itself; others are offered under **Choose match**, marked Steam. It needs no account. The titles that are looked up are sent to Steam; switch it off to stop that. Game info displays the release year, genre, developer, publisher, player count, and community rating when available.

For a batch, open **Control Center → Games → Game cards**. Choose the current console or every console, then update missing cards or all cards. Follow progress under **Downloads** and select the game card task to cancel it. Completed cards stay available offline. Omnix refreshes the [LaunchBox Games Database](https://gamesdb.launchbox-app.com/) catalog when needed. Card files live in `~/.local/share/omnix/cards` and stay available when a game's storage cache is cleared.

## Favorites

Open **Favorites** from the top navigation. To add or remove a game, select it, press Options and choose **Add to favorites** or **Remove from favorites**. Favorite games show a star on their cover.

**Layout** and **Sort by** are in the page menu. The layouts are cover strip, grid, list and grouped by console. The orders are name, console, recently played, most played, date added and manual order. **Move in the list** in the same menu moves a game and starts your own order.

Omnix keeps a play history for recently and most played from this version on. Favorites, the layout, the sort and the history are stored in `~/.config/omnix` (`favorites.json`, `history.json`).

## Network drives
Control Center › Storage › Network Drives (`drive_pages.py`, `drives.py`). `system/omnix-drives` runs as root through pkexec, makes systemd
mount and automount units, and only ever mounts read-only. Its settings are in `/etc/omnix/drives.json`, its passwords in
`/etc/omnix/drive-keys`. While a drive is gone its games stay listed (`offline` in the index), and Omnix looks every 30 seconds whether it
is back. Tests: `python3 test/drivehelper.py` and `test/run.sh drivepages`.

## Installing games

A game on the console is **Installed** and has **Play**. A game that is only on a network drive is **Not Installed** and has three buttons:

- **Install**: copies it to the console. You can keep browsing.
- **Play While Installing**: starts it from the drive and installs it at the same time.
- **Play Without Installing**: starts it from the drive; nothing is copied.

The last two first say that installing is recommended, because running a game this way can make some games unstable, and offer **Install** or **Play Anyway**. Compressed games that have to be unpacked can only be installed. Uninstalling never touches the original on the drive. Steam manages its own installations through **Manage in Steam**.

Installed games are in `~/Emulation/Omnix/Installed`; `~/Emulation/Omnix/Cache` holds temporary copies made by earlier versions. **Control Center → Storage** lists them with their size, when they were last played and the free space.

## System settings

If the display goes dark while idle, press the controller's Guide button once. The KDE login session starts `omnix-display-wake.service` so the button also wakes the screen while Steam or an emulator has focus.

Open the gear on the home screen or the **Control Center** in Apps. **All OS settings** opens KDE System Settings. **Browse all panels** lists the panels installed on this console. Bluetooth pairing, display, sound, networking, system updates, firewall and a terminal are also available from Settings. Administrative operations use the operating system’s normal authentication dialogs.

In native settings and on the desktop, the left stick moves the pointer, the right stick scrolls, the confirm button clicks, and pressing the left stick toggles dragging. The left trigger right-clicks. The D-pad moves native keyboard focus where supported, the shoulders send Shift+Tab / Tab, and the top face button sends Enter. The left face button opens a controller-operated keyboard. Choose letters, symbols, modifiers, navigation keys, or function keys with the D-pad and confirm. Press Back to dismiss the keyboard, or Guide to return to the launcher. The launcher uses SDL’s device mappings and updates its prompts when a different pad is used.

## Installation

The launcher starts automatically in the KDE session. Its installed files are in `~/.local/share/omnix-console`, with the emulator wrapper under `~/.local/share/omnix-emulators/launch` and the installed-game indexer under `~/.local/share/omnix-library/bin/sync-titles`. From the graphical session, run `./start` in the launcher directory. The launcher reads ES-DE system definitions, artwork and metadata, installed Steam manifests and native game menu entries. The console artwork includes existing local theme assets and [Libretro thumbnails](https://github.com/libretro-thumbnails/libretro-thumbnails).

## User profiles

Up to 12 people, each with their own favorites, play history, theme, avatar, collections, player order, button mappings
and controller feel. Control Center › Profiles manages them; the avatar in the top bar opens the profile in use, and Switch user in Apps switches.

- **Files.** The first person uses `~/.config/omnix` itself, the others `~/.config/omnix/users/<id>`. `people.json` is the list
  and `locks/` holds PINs and button sequences as salted hashes. `people.py` decides which settings are personal (`OWN`,
  `OWN_PAD`, `OWN_CONSOLE`); all others are the console's and the same for everybody. Emulator saves, memory cards, trophies
  and the Steam account are shared.
- **Locks.** A PIN (4 to 8 digits) or a button sequence (6 to 12 buttons). After five wrong tries each new one has to wait,
  longer every time. A lock is asked for at start, when switching and after sleep.
- **Controllers.** A controller linked to a person chooses them; their lock is still asked for. A controller is known by its own
  address, or, when it gives none, by its USB port: such a receiver has to stay in the same port. The same controller has
  another ID over Bluetooth than over its receiver, so link both. Control Center › Profiles › Sign-In shows them.
- **Control Center.** The gear opens Overview (`control_center.py`, drawn by `control_paint.py`): what is true right now, and the
  14 categories (`shell.CATEGORIES`) in four `GROUPS`. Some have sub-pages (`SUBPAGES`). `Shell.overview` is on while Overview shows;
  setting `Shell.cat` leaves it. Every category has a panel
  above its rows (`control_paint.TOPS`) with what is true right now; a row with `big` is a large button beside the others (Power). All about one console is on its page under
  Consoles. `units.py` warns before an update or restart that leaves a BC-250 without a 40-unit graphics driver. Each performance profile says how many of the 40 a game gets (24, 32 or 40):
  Mesa's `AMD_CU_MASK` in the game's environment, so it counts from the next start and needs no restart. Measured at 1500 MHz: 24 units reach 52 % and 32 units 62 % of the full
  calculation speed, at most 5 °C cooler. So no profile starts with fewer, and all 40 means no mask at all: a mask with every
  unit in it costs a quarter of the speed.
- `hwtest.py`, `hwload.py` and the root helper `system/omnix-hwtest`: the base of the hardware test. The helper holds one speed
  and voltage, within limits that cannot be asked away, writes each step to the disk first, and goes back to normal by heat, a
  missing sensor, frozen graphics, or the end of the launcher. `hwsearch.py` is the test itself: units, the
  fastest speed of the chip, a fixed part to compare builds with, and the fastest speed that the cooling holds. Tests:
  `test/hwhelper.py`, and `test/hwsearch.py` with simulated boards. There are no pages for it yet.
- **One lock.** Making a Critical button easier to press needs an administrator's lock (`PeoplePages.prove_admin`). The former
  `pin.json` becomes the first administrator's lock when that has none, and is renamed to `pin.json.replaced`.
- **Bluetooth.** `bluetooth.py` talks to BlueZ over D-Bus, asynchronously; pairing is one job with steps (find, pair, connect).
- **Menu sounds.** `sounds.py` makes the sets note by note; own sets are folders in `~/Music/Omnix Sounds` with files named after
  its `EVENTS`. `feel.py` plays them.
- **Administrators.** Somebody else needs an administrator's PIN or sequence for Network, Security, System
  (with everything under it), other people's profiles, the desktop, and every button on the Critical level elsewhere (`PeoplePages.needs_admin`).
  Sleep, Restart, Shut down and everything in Appearance are free. An administrator changes this per button: Critical asks,
  any other level chosen for it does not. Without any administrator lock the approval is only a reminder.
- This protects the menus, not the computer: whoever reaches the desktop, a terminal or SSH can read and change everything.
- **Forgotten lock:** `python3 ~/.local/share/omnix-console/people.py --remove-lock "Name"`, without arguments for the list.

## Parental controls

Control Center › Profiles › (person) › Parental Controls, for everybody who is not an administrator. Changing them needs an
administrator.

- **Highest rating**: Everyone, Everyone 10+, Teen or Mature. A game rated above it asks for an administrator's PIN or
  sequence, who then allows it once or always.
- **Games without a rating** need approval too, unless allowed for their console or for all. Most games from before 1994
  have none. If a version for another console is rated above the limit, the game still needs approval; such a rating never lets a
  game through.
- **Single games**: a game's Options › Parental controls sets Always allow or Always block for each person, which wins over the
  rating, and can correct the rating for everybody.
- **Hide games that are not allowed** takes them out of every list and the search; otherwise they show a lock.
- Steam and installed programs have no rating here. Somebody with any limit needs approval for each start of them, and for a
  Steam game. What is then played inside Steam is up to Steam's own family settings.
- **Where it is checked.** `Console.start_game`, `request_play`, `launch_with`, `steam` and `OSControls.open_app` ask
  `ParentalPages.may_play` or `may_open`. The rules are in `people.json`, corrected ratings in `~/.config/omnix/ratings.json`.
- **Ratings** come from the LaunchBox Games Database, the same catalog as the game cards (`ratings.py`; found ones are kept in
  `~/.local/share/omnix/cards/ratings.json`). They are matched by the game card or the name, so a wrong match gives a wrong
  rating. `python3 ratings.py --download` fetches them without the launcher.

`consoles.json` holds each console's settings and `tiles.json` the console tiles (one file until December 2026).

## The on-screen keyboard

Hold a key, delete or space to repeat it; **Control Center → Controllers → Timing** sets how soon. The suggestions are above the keys: press Up from the top row, or step through them with the shoulder buttons.

## Updates while Omnix is open

- **No restart needed:** when an update has only files that the launcher reads itself, the new version loads behind the old one and takes over on the same page (`inflight.py`, `handover.py`). It waits until no game runs and nobody is in the middle of something. Afterwards a message says what was updated. **System › Updates › Update Preferences** has the choices.
- **Restart needed:** the start script, the keeper, services and the system image. `cover.py` shows "Updating" over the whole screen until the new launcher has drawn its first page; **Timing** sets how long at most.
- If a new version does not start, it is taken back and Omnix goes on.
- `scripts/updates.py new` decides by the files; `--restart` asks for a restart anyway.

## Install options and hidden titles

- The gear at **Install** opens Play While Installing and Play Without Installing (`Shell.other_ways`, `ways_action`).
- **Hide Title** in the options of a game takes it out of the Library, Home and the search, per profile (`library_prefs.Collections.hidden`). Favorites and collections keep it. **Library > Options > Show > Hidden** lists them.

## Control Center: where its pages live

`pages.py` holds the structure: two groups (User Settings are kept per profile, Global Settings belong to the console), their
categories, sub-pages and icons. Each category's rows are in a `settings_*.py` file, a mixin of `Shell`. A new setting goes into the
file of its category; explanations go into `detail=`, which shows as ⓘ and opens with Y, never as a second line.
A button keeps its Security Level by its id, which is made from the page and the label: **renaming a label needs a line in
`renames.py`**. `test/ids.py` compares all ids with the recorded ones and fails when one got lost; `test/names.py` finds names that exist nowhere.

## Wording

A row shows a name and a state, nothing else: Title Case, one word per thing, no reason, nothing cut off. What needs explaining is an
Advanced Tooltip (Y, the ⓘ behind the name): `pages.row(detail='One sentence.', facts=[(name, value)])`. Messages are one sentence.
Stored values keep their old words, since the bridge and other programs read them; `wording.SHOWN` has what is displayed instead. A renamed
button needs a line in `renames.py`, so that its Security Level moves along. `test/pages.sh` draws every page, opens every tooltip and
question, and checks all of this.

## Developer Mode

On System › About Omnix with Model selected: hold the upper button and press Menu twelve times within the *Activation Window*
(`developer.py`, `Console.handle_pad` asks `dev_press` first). It adds the third group of `pages.GROUPS`; always read the groups through
`shell.groups`, which has it only for an administrator while the mode is on. Turning it off hides pages and colors and reverts nothing.

`gamedata.py` keeps every session of every game in `~/.local/share/omnix/gamedata.sqlite3`, also while Developer Mode is off: game, version,
emulator, controller, performance profile, Omnix version, length and result. The log is what the journal has from that time, at most 2,000
lines, for as long as *Keep Logs* says. It stays on this console.

`gamefacts.py` reads serial, version and patches from a game's file (cartridge headers, PARAM.SFO, param.json, SYSTEM.CNF, disc headers) and
from what the emulators have installed or switched on. That can take seconds on a network drive, so it runs in a thread of its own: when a
game starts, when its page in Game Data opens, and when a game is opened that has a config for one version or patch.

`gameconfig.py` decides which configs are in force. '' is any; the version counts more than the patch, the patch more than the controller.
Settings reach the emulator through `OMNIX_GAME_CONFIG`; variables only if they begin with KYTY_, RADV_ or MESA_. Configs stay in force when
Developer Mode is off.
