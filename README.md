<p align="center"><img src="assets/branding/Digital/omnix-boot-screen-1920.png" alt="OMNIX: Every generation. One system." width="640"></p>

# OMNIX OS

A console operating system for the **AMD/ASRock BC-250**, the mining board with PlayStation 5-class hardware. It is
[Bazzite](https://bazzite.gg) (Fedora Atomic with Steam) plus:

- **The Omnix launcher**, a full-screen home screen for a controller: your games by console, Steam, favorites, settings,
  an on-screen keyboard, themes, a profile for each person, and parental controls by ESRB rating. It works with Xbox,
  PlayStation, Nintendo and 8BitDo controllers.
- **Tested BC-250 settings**, applied only after a check of the hardware and undone with one command: a clock governor
  with heat limits, more memory for the graphics, waking the console with a controller, and optionally all 40 compute units.
- **An Omnix boot screen** and wallpaper.

Bazzite's kernel, graphics drivers, Steam, Gaming Mode and desktop are unchanged.

<p align="center"><img src="assets/screenshots/home.png" alt="The Omnix home screen" width="860"></p>

## Why Omnix

I wanted my own game system, without compromises. I like how Bazzite connects to my Steam library, but I was not happy
with the default launcher, and it gave me no way to manage my emulation library. So I built a game console from scratch:
Bazzite Linux as the base, and my own launcher on top of it that also manages the system underneath. That way I keep Steam,
and I did not have to write my own drivers for the BC-250's graphics processor.

## Screenshots

These pictures come from the launcher running on a BC-250, with a **made-up demo library**: the games, covers and console
pictures are invented and drawn by a script. Omnix comes without games.

| | |
|---|---|
| ![Library](assets/screenshots/library.png) **Library**: every game, filtered by console, genre and more | ![Game page](assets/screenshots/game-page.png) **Game page**: play time, availability and options |
| ![Consoles](assets/screenshots/consoles.png) **Consoles**: a tile for each system | ![Collections](assets/screenshots/collections.png) **Collections**: favorites, recently played, available offline |
| ![Quick Menu](assets/screenshots/quick-menu.png) **Quick Menu**: performance profile, volume, Wi-Fi, also during a game | ![Start menu](assets/screenshots/start-menu.png) **Apps**: Steam, the desktop, downloads, switch user, power |
| ![Control Center](assets/screenshots/control-center.png) **Control Center**: the whole console at a glance | ![Performance](assets/screenshots/performance.png) **Performance**: live readings and the Retro, Modern and Next-Gen profiles |
| ![Who's playing?](assets/screenshots/whos-playing.png) **Who's playing?**: a profile for each person | ![User profiles](assets/screenshots/user-profiles.png) **User profiles**: administrators, limits by ESRB rating |
| ![Keyboard](assets/screenshots/keyboard.png) **On-screen keyboard** for the controller | ![Personalize](assets/screenshots/personalize.png) **Personalize**: themes, colours, fonts, text size |
| ![Light theme](assets/screenshots/light-theme.png) **Omnix Light**, one of the built-in themes | |

> [!WARNING]
> **Early version.** The image builds and passes its checks, and the launcher and the hardware settings run every day on one
> BC-250. **The finished image itself has not been started on a real board yet.** See [STATUS.md](STATUS.md) for what was tested.
> Keep a backup and a Bazzite USB stick at hand. You use this at your own risk.

**Contents:** [Why](#why-omnix) · [Screenshots](#screenshots) · [What you need](#what-you-need) · [Install](#install) · [First start](#first-start) ·
[BC-250 settings](#turn-on-the-bc-250-settings) · [40 compute units](#optional-all-40-compute-units) · [Games](#add-games) ·
[Update](#update) · [Go back](#go-back-or-remove-omnix) · [Problems](#problems) · [Build your own](#change-it-or-build-it-elsewhere) ·
[Support](#support-and-contributions)

## What you need

| | |
|---|---|
| Board | AMD/ASRock BC-250. Other computers can run the image, but the BC-250 settings refuse to turn on there |
| Power | A 12 V supply with **at least 300 W** and a real PCIe 8-pin plug. Never use SATA or Molex adapters: they can catch fire |
| Cooling | A strong fan blowing through the heat sink (for example a 120 mm high-pressure fan), and some air over the back, where memory chips without a temperature sensor sit |
| Disk | NVMe or SATA SSD, 128 GB or more. Building needs about 50 GB free |
| Picture | DisplayPort. For a TV, a DisplayPort to HDMI adapter that carries sound |
| Network | The board has Ethernet. For Wi-Fi and Bluetooth, use USB adapters that Linux supports. [What we run](docs/HARDWARE.md) |
| Also | A USB stick (16 GB), a keyboard for the installation, a controller |

New to the board? Read the community's [BC-250 documentation](https://elektricm.github.io/amd-bc250-docs/) about power,
cooling and BIOS first. Omnix never changes your BIOS.

### Memory split

The board's 16 GB are shared by system and graphics. The original BIOS setting gives each 8 GB, which is too little
system memory for many games. A split of **512 MB** for the graphics works best here, because the driver then takes what it
needs. The community documents [how to change it](https://elektricm.github.io/amd-bc250-docs/bios/vram/) without flashing.

You can do that before or after installing. `omnixctl` reads the split and leaves out the large graphics memory setting
when the split does not suit it. If you change the split later, run `sudo omnixctl profile revert`, restart, and apply the profile again.

## Install

### 1. Install Bazzite

1. Download Bazzite from [bazzite.gg](https://bazzite.gg). Choose: **desktop PC**, **AMD** graphics, **KDE**, and **yes** to
   Steam Gaming Mode. That is the image `bazzite-deck`.
2. Write it to the USB stick with [Fedora Media Writer](https://fedoraproject.org/workstation/download) or Ventoy.
3. Start the board from the stick and install. **This erases the disk you choose.**
4. Start Bazzite, finish its setup and sign in to Steam. Check that picture, sound, network and controller work.
   If something does not work now, Omnix will not fix it.

Already have Bazzite? Check with `rpm-ostree status` that it says `bazzite-deck`, and back up your files and saves.

### 2. Build Omnix on the board

**Or skip building:** a ready image is published as `ghcr.io/setnev/omnix-os:testing`. It is built by this repository's
GitHub workflow and tested in a virtual machine, but not yet on a board (see [STATUS.md](STATUS.md)) and it has no signature.
To use it, run `sudo bootc switch ghcr.io/setnev/omnix-os:testing` in place of step 3's first line, or, with local changes,
`sudo rpm-ostree rebase ostree-unverified-registry:ghcr.io/setnev/omnix-os:testing`. Otherwise build it yourself:

In Gaming Mode choose **Power → Switch to Desktop**, then open the terminal (Konsole):

```bash
git clone https://github.com/setnev/omnix-os.git
cd omnix-os
sudo podman build -t localhost/omnix-os:latest .
```

This downloads about 10 GB and compiles the graphics module. Every line of the check near the end must say `PASS`; the
build stops if one says `FAIL`. Bazzite's own signature rule checks the base image while it downloads.

### 3. Switch to it

```bash
sudo bootc switch --transport containers-storage localhost/omnix-os:latest
sudo ostree admin pin booted       # keeps your present system in the start menu
systemctl reboot
```

If `bootc` says there are local changes (packages you added with `rpm-ostree install`), use this in place of the first line:

```bash
sudo rpm-ostree rebase ostree-unverified-image:containers-storage:localhost/omnix-os:latest
```

"Unverified" means that this image has no signature, because you have just built it yourself.

Your files, Steam games and settings stay. If the new system does not start, switch the board off and on and choose the
previous entry in the start menu. More in [docs/RECOVERY.md](docs/RECOVERY.md).

## First start

A fresh system opens the Omnix launcher by itself. A system that was set up for **Gaming Mode** keeps starting Gaming Mode
until you change it, in a terminal:

```bash
sudo rm /etc/sddm.conf.d/zz-holo-autologin.conf      # start Omnix; needs /etc/bazzite/desktop_autologin, which the image brings
systemctl reboot
```

For Gaming Mode again: `sudo rm /etc/bazzite/desktop_autologin /etc/sddm.conf.d/zz-holo-autologin.conf` and restart.

The launcher uses the first user (number 1000). Press the **Guide / PS / Home** button for the control center: games,
downloads, settings, Steam, desktop and power. All buttons are in the
[launcher's manual](system_files/usr/share/omnix/launcher/console/README.md).

Check the machine:

```bash
omnixctl status
omnixctl doctor
```

## Turn on the BC-250 settings

Without this step the system runs as Bazzite ships it. First look at what would change, then apply it:

```bash
omnixctl profile plan bc250
sudo omnixctl profile apply bc250                    # shows the board it found, changes nothing
sudo omnixctl profile apply bc250 --confirm-board
systemctl reboot
```

| Setting | Why |
|---|---|
| Clock governor, 1000 to 1700 MHz | Saves power when idle. It slows down at 76 °C. The voltages are those tested on one board |
| `ttm.pages_limit=3670016` | Lets the graphics use up to 14 GB of shared memory. Only with a [memory split](#memory-split) of 1 GB or less |
| `amdgpu.sched_policy=2`, `vm_update_mode=0`, `cwsr_enable=0` | Stable compute work on this chip |
| `amdgpu.gpu_recovery=0` | A failed graphics reset hangs this board |
| Wake by controller | Lets a USB controller, or the PS button of a paired PS5 controller, wake the board. Over Bluetooth only with the [tested adapter](docs/HARDWARE.md) |

The tool applies a profile only if the board calls itself `ASRock / AMD BC-250`, there is exactly one graphics device and it is
`1002:13fe`, and it is not a virtual machine. If your BC-250 is refused, please
[open an issue](https://github.com/setnev/omnix-os/issues) with the output of `omnixctl status`.

**Do not raise the clock limit.** On the tested board, with the fan at full speed, 1850 MHz reached 96 °C and 2000 MHz reached 101 °C.

Play a demanding game for half an hour and watch `omnixctl status`. If it goes above 85 °C or you see wrong colours, blocks or
crashes, improve the cooling or undo it: `sudo omnixctl profile revert`, then restart.

## Optional: all 40 compute units

The chip has 40 compute units and 24 are switched on at the factory. The others may have been switched off **because they are faulty**.
On some boards all 40 work, on others they cause wrong pictures or crashes. It also makes more heat and needs more power.

Use the `bc250` profile for a few days first. Then:

```bash
sudo omnixctl profile revert
sudo omnixctl profile apply ox-01 --confirm-board
systemctl reboot
```

Check it with `sudo dmesg | grep -E 'active_cu_number|bc250-40cu'`: it should say 40. If a start with 40 units crashes early, the next start
uses the normal driver by itself. To go back for good: `sudo omnixctl profile revert` and restart.

This uses the [patch by duggasco](https://github.com/duggasco/bc250-40cu-unlock), which the build downloads from there. That project
also has a test for faulty units. Nothing is written to the chip permanently.

## Add games

Steam works as usual. For emulators:

```bash
omnix-emulators install            # RetroDECK: one package for most consoles
omnix-emulators list               # separate emulators, installed by name
```

Start RetroDECK once from the desktop to finish its setup. Put your games in `~/Emulation/roms`, one folder per console, with
the usual short names: `snes`, `psx`, `ps2`, `n64`, `gc`, `switch`, `megadrive` and so on. In the launcher choose
**Control center → Settings → Refresh the library** if they do not show up.

**This project has no games, no console firmware and no keys, and will not help you find them.** Use copies of games you own.

Games on another computer or a NAS: open **Control Panel › Storage › Network drives** and choose **Add a network drive**. It finds
servers in your network, tests the connection before saving it, and connects folders that are named after a console. Windows, Samba and
NFS shares work. Drives are always read-only, and passwords are kept in a file that only root can read.

Game cards, covers and ESRB ratings come from the LaunchBox Games Database and pictures of consoles from Wikimedia, only when you ask for them.

## Update

**Control Panel › System › Updates** gets updates of Omnix and lets you choose which kinds you want:

| Track | Brings | At first |
|---|---|---|
| Security updates | Closes holes in Omnix | On |
| Patches | Repairs | On |
| Controller updates | Support, feel and connection of controllers | On |
| Drivers | Graphics, clock, wake and other hardware parts | On |
| New features | Finished new parts of Omnix | On |
| Emulators | Starting games, emulator settings, the library | On |
| System image | A new Bazzite under Omnix (only on the OMNIX OS image) | On |
| Experimental features | Unfinished things to try. They can break | Off |

Updates that need no restart install by themselves while nobody plays, and a message tells you; a switch on the same page turns that off. For the
others Omnix restarts behind a page that says "Updating".

An update that is built on one from another track brings that one along, and the page says so. Every update is signed by this repository's
workflow and checked before anything is written. **Undo the last installation** goes back one step, and a launcher that does not start after an
update goes back by itself. In a terminal: `/usr/libexec/omnix/omnix-update status`. More: [docs/UPDATES.md](docs/UPDATES.md).

On plain Bazzite with the launcher in the home folder, run `sudo scripts/install-updater.sh` once, then `scripts/install-updater.sh`.

### The whole image, by hand

The image is fixed to one tested Bazzite version, because the 40-unit driver fits exactly one kernel. **Bazzite's automatic updates do
not update Omnix.** To build a newer one yourself:

```bash
cd omnix-os
git pull
sudo podman build -t localhost/omnix-os:latest .
sudo bootc upgrade                 # if you used rpm-ostree to switch: sudo rpm-ostree upgrade
systemctl reboot
```

Watch the repository (**Watch → Custom → Releases**) to hear about them. `sudo podman image prune` frees the space of old builds.

## Go back or remove Omnix

| To | Do |
|---|---|
| Undo the BC-250 settings | `sudo omnixctl profile revert`, restart |
| Start the previous system once | Choose it in the start menu |
| Return to the previous system | `sudo bootc rollback`, restart |
| Return to plain Bazzite | Undo the settings first, then `sudo bootc switch ghcr.io/ublue-os/bazzite-deck:stable`, restart |

Files in your home folder stay in all cases. [docs/RECOVERY.md](docs/RECOVERY.md) covers a system that does not start.

## Problems

| | |
|---|---|
| Build: `no space left on device` | `sudo podman system prune`, or use a larger disk |
| Build: a checksum does not match | A download changed or broke. Try again; if it stays, open an issue. Do not remove the check |
| Build: `governor.rpm` gives error 404 | The package's author replaced it. Open an issue |
| Omnix does not open | See [First start](#first-start). From the desktop: run `omnix-console` and read the message |
| A file of Omnix in your home folder is gone | `omnixctl brand repair`. It never overwrites your files |
| Black screen after the BC-250 settings | Start the previous system, or [add a kernel option once](docs/RECOVERY.md#black-screen-after-applying-a-profile) |
| `not a known OX-01` | The text says which check failed |
| An emulator does not open | It is probably not installed: `omnix-emulators list` |

To report a problem: `omnixctl diagnostics export` writes a text file without names, addresses and serial numbers. It sends nothing. Read it, then attach it.

## Change it or build it elsewhere

Any Linux computer with Podman, 50 GB of free disk and an x86-64 processor can build the image. `scripts/verify-base.sh` checks the
base image's signature where Podman does not do so by itself. Then copy it to the board:

```bash
podman save localhost/omnix-os:latest | ssh USER@BOARD 'cat > /var/tmp/omnix.tar'   # on the computer
sudo podman load -i /var/tmp/omnix.tar && rm /var/tmp/omnix.tar                     # on the board, then "Switch to it"
```

| Folder | |
|---|---|
| `Containerfile`, `build_files/` | How the image is made, and the checks in the finished image |
| `system_files/` | Files that go into the image as they are |
| `system_files/usr/lib/omnix/profiles/` | The hardware profiles and their limits |
| `system_files/usr/share/omnix/launcher/` | The launcher (Python, GTK, cairo) |
| `locks/` | The exact version and checksum of everything downloaded |
| `tests/` | `python3 -m unittest discover tests` |

[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) explains the design and how to move to a newer Bazzite.
Help is welcome, most of all [reports from other boards](../../issues/new/choose).

## Support and contributions

- **Free for anyone to use**, as long as the original author is credited (see [Licence](#licence-and-thanks)).
- **You may fork it, but you support your own fork.** Only official updates from this repository are supported, and only
  their bugs get fixed.
- **Found a bug?** [Submit a bug report](../../issues/new/choose). I will look into it and fix it as needed.
- **Pull requests** are checked and tested before they are merged, and their authors are credited for the fixes.
  See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence and thanks

Omnix is open source. The code is under the [Apache License 2.0](LICENSE), except where a file says otherwise (the wake module is
GPL-2.0). If you use or share it, keep the credit to its original author as the [NOTICE](NOTICE) file asks. The OMNIX name and logos are
[not part of that licence](docs/THIRD-PARTY.md#omnix-name-and-artwork). Omnix stands on the work of
[Universal Blue and Bazzite](https://github.com/ublue-os/bazzite), [duggasco](https://github.com/duggasco/bc250-40cu-unlock),
[filippor](https://github.com/filippor/cyan-skillfish-governor), the [BC-250 documentation](https://github.com/elektricM/amd-bc250-docs) and
many others, listed in [docs/THIRD-PARTY.md](docs/THIRD-PARTY.md).

This is an independent project. It is not connected to or approved by AMD, ASRock, Sony, Valve, Universal Blue or any emulator.
