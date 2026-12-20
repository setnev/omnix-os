# Omnix

Omnix is the BC-250’s controller-operated home screen. It opens games by console and title, runs native Linux games and emulators, and opens Steam Big Picture.

## Home and games

| Action | Xbox | PlayStation | Nintendo |
| --- | --- | --- | --- |
| Navigate or choose a title | D-pad or left stick | D-pad or left stick | D-pad or left stick |
| Select / back | A / B | Cross / Circle | A / B |
| Title properties | Menu | Options | + |
| Control center / return home | Tap / hold Xbox | Tap / hold PS | Tap / hold Home |
| Transfers | View | Create or Share | − |
| Change console | LB / RB | L1 / R1 | L / R |
| Choose a console | Y | Triangle | X |
| Steam | X | Square | Y |

From the title strip, press Up for the main navigation or Down for **Play game** and **…**. The control center includes the running game, downloads, settings, Steam, desktop and power. Use **Switcher → Resume game** to return to a running emulator. Hold the two small menu buttons together to leave Steam or exit a supported emulator. Steam also has its own controller menus.

### Player order

Omnix maps connected controllers automatically when you launch a game. The controller you last used in Omnix becomes Player 1. The other connected controllers fill the original console’s available slots. The **Controller map** on each console’s home screen shows the default buttons and opens a full layout with labels for the current controller.

To set a fixed order, open **Settings** from the console’s home screen and select its controller entry. **Settings → Player controllers** lets you change another console’s assignments. Pick a controller for each slot, or select **Assign in order** and press both shoulder buttons on each controller in sequence before saving. To leave a gap, assign the later player directly. Saved assignments apply the next time a game opens. Use **Use automatic order** to return to the default.

A disconnected controller keeps its slot and can reconnect during play. Omnix passes standard buttons, sticks and triggers in assigned slots. **Use emulator controls** restores the emulator’s own setup for accessories that need motion, touch or rumble support.

Some titles require their multiplayer option or a multitap. Assigning Player 3 or 4 enables the port-one multitap for PlayStation and PlayStation 2 and the port-two multitap for Super Nintendo. NES multiplayer support depends on the title’s controller configuration. Windows games and Steam use their own input settings.

## Game cards

Open **Title options → Game info → Download card** for one ROM. Use **Choose match** to pick a different result or resolve an ambiguous match. Game info displays the release year, genre, developer, publisher, player count, and community rating when available.

For a batch, open **Control center → Game cards**. Choose the current console or every console, then update missing cards or all cards. Follow progress under **Downloads** and select the game card task to cancel it. Completed cards stay available offline. Omnix refreshes the [LaunchBox Games Database](https://gamesdb.launchbox-app.com/) catalog when needed. Card files live in `~/.local/share/omnix/cards` and stay available when a game's storage cache is cleared.

## Favorites

Open **Favorites** from the top navigation. To add or remove a game, select it, press the title options button and choose **Add to favorites** or **Remove from favorites**. Favorite games show a star on their cover.

| Action | Button |
| --- | --- |
| Play | Select button (A / Cross) |
| Game options | Title options button |
| Change layout: cover strip, grid, list, grouped by console | X / Square |
| Change sort: name, console, recently played, most played, date added, manual order | Y / Triangle |
| Move the selected game (manual order only) | LB / RB |

Omnix keeps a play history for recently and most played from this version on. Favorites, the layout, the sort and the history are stored in `~/.config/omnix` (`favorites.json`, `history.json`).

## Network drives
Control Panel › Storage › Network drives (`drive_pages.py`, `drives.py`). `system/omnix-drives` runs as root through pkexec, makes systemd
mount and automount units, and only ever mounts read-only. Its settings are in `/etc/omnix/drives.json`, its passwords in
`/etc/omnix/drive-keys`. While a drive is gone its games stay listed (`offline` in the index), and Omnix looks every 30 seconds whether it
is back. Tests: `python3 test/drivehelper.py` and `test/run.sh drivepages`.

## Network share games and the Local Disk

The **Local Disk** is the console's own drive. Games stored there start without the network share.

A game that is only on the network share can start three ways:

- **Play from share**: runs from the share; nothing is copied.
- **Copy then play**: copies the game to the Local Disk, then starts it.
- **Play while copying**: starts it from the share and copies it to the Local Disk at the same time, so the next start is local.

**Settings → Share games** sets what **Play** does for every share game. It starts as **Ask each time**. When Play asks, it then offers to keep that choice for this game or for all share games. A game's options list the three ways for a single launch, and **Default launch** sets the game's own default: the console default, ask each time, or one of the three ways. Choices are stored in `~/.config/omnix/launch.json`. Compressed games that have to be unpacked first always copy to the Local Disk.

Copies live in `~/Emulation/Omnix/Cache` (temporary) and `~/Emulation/Omnix/Installed` (permanent). A game's options show where it is and offer **Copy to Local Disk** or **Keep permanently**, **Make temporary**, **Remove from Local Disk**, cancelling a copy, and whether a copy started by Play should play when it finishes. Removing a game from the Local Disk never touches the original on the share. Steam manages its own installations through **Manage in Steam**.

**Control center → Local Disk** (also in Settings) lists every game stored on the console with its size, how it is kept and when it was last played, plus the drive's free space. A / Cross opens a game's actions (play, keep permanently or make temporary, remove, game options). X / Square selects games, LB / RB select none or all, Y / Triangle changes the sort (size, name, console, recently played), and the title options button removes the selected games after a confirmation.

## System settings

If the display goes dark while idle, press the controller's Guide button once. The KDE login session starts `omnix-display-wake.service` so the button also wakes the screen while Steam or an emulator has focus.

Open the gear on the home screen or **Control center → Settings**. **All OS settings** opens KDE System Settings. **Browse all panels** lists the panels installed on this console. Bluetooth pairing, display, sound, networking, system updates, firewall and a terminal are also available from Settings. Administrative operations use the operating system’s normal authentication dialogs.

In native settings and on the desktop, the left stick moves the pointer, the right stick scrolls, the confirm button clicks, and pressing the left stick toggles dragging. The left trigger right-clicks. The D-pad moves native keyboard focus where supported, the shoulders send Shift+Tab / Tab, and the top face button sends Enter. The left face button opens a controller-operated keyboard. Choose letters, symbols, modifiers, navigation keys, or function keys with the D-pad and confirm. Press Back to dismiss the keyboard, or Guide to return to the launcher. The launcher uses SDL’s device mappings and updates its prompts when a different pad is used.

## Installation

The launcher starts automatically in the KDE session. Its installed files are in `~/.local/share/omnix-console`, with the emulator wrapper under `~/.local/share/omnix-emulators/launch` and the installed-game indexer under `~/.local/share/omnix-library/bin/sync-titles`. From the graphical session, run `./start` in the launcher directory. The launcher reads ES-DE system definitions, artwork and metadata, installed Steam manifests and native game menu entries. The console artwork includes existing local theme assets and [Libretro thumbnails](https://github.com/libretro-thumbnails/libretro-thumbnails).

## User profiles

Up to 12 people, each with their own favorites, play history, theme, avatar, launch choices, player order, button mappings
and controller feel. Control Panel › User profiles manages them; the avatar in the top bar switches.

- **Files.** The first person uses `~/.config/omnix` itself, the others `~/.config/omnix/users/<id>`. `people.json` is the list
  and `locks/` holds PINs and button sequences as salted hashes. `people.py` decides which settings are personal (`OWN`,
  `OWN_PAD`, `OWN_CONSOLE`); all others are the console's and the same for everybody. Emulator saves, memory cards, trophies
  and the Steam account are shared.
- **Locks.** A PIN (4 to 8 digits) or a button sequence (6 to 12 buttons). After five wrong tries each new one has to wait,
  longer every time. A lock is asked for at start, when switching and after sleep.
- **Controllers.** A controller linked to a person chooses them; their lock is still asked for. A controller is known by its own
  address, or, when it gives none, by its USB port: such a receiver has to stay in the same port. The same controller has
  another ID over Bluetooth than over its receiver, so link both. Control Panel › User profiles › Controller IDs shows them.
- **Control Panel.** 14 categories (`shell.CATEGORIES`), some with sub-pages (`SUBPAGES`). All about one console is on its page under
  Consoles. `units.py` warns before an update or restart that leaves a BC-250 without a 40-unit graphics driver.
- **One lock.** Making a Critical button easier to press needs an administrator's lock (`PeoplePages.prove_admin`). The former
  `pin.json` becomes the first administrator's lock when that has none, and is renamed to `pin.json.replaced`.
- **Bluetooth.** `bluetooth.py` talks to BlueZ over D-Bus, asynchronously; pairing is one job with steps (find, pair, connect).
- **Menu sounds.** `sounds.py` makes the sets note by note; own sets are folders in `~/Music/Omnix Sounds` with files named after
  its `EVENTS`. `feel.py` plays them.
- **Administrators.** Somebody else needs an administrator's PIN or sequence for Network, Security, System
  (with Updates, Date & time and Desktop tools), other people's profiles, the desktop, and every button on the Critical level elsewhere (`PeoplePages.needs_admin`).
  Sleep, Restart, Shut down and everything in Personalize are free. An administrator changes this per button: Critical asks,
  any other level chosen for it does not. Without any administrator lock the approval is only a reminder.
- This protects the menus, not the computer: whoever reaches the desktop, a terminal or SSH can read and change everything.
- **Forgotten lock:** `python3 ~/.local/share/omnix-console/people.py --remove-lock "Name"`, without arguments for the list.

## Parental controls

Control Panel › User profiles › (person) › Parental controls, for everybody who is not an administrator. Changing them needs an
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
