# What is tested

Version 0.2.0, December 2026. "Tested" means that somebody saw it work, at the place named.

## Tested

| | Where |
|---|---|
| The image builds from this repository, and all checks in `build_files/validate-image.sh` and `bootc container lint` pass | An x86-64 computer with Podman |
| The image installs with `bootc install to-disk` and starts: boot screen theme, version, SELinux enforcing, no failed OMNIX unit, the launcher compiles, and `omnixctl` refuses the BC-250 profile | A virtual machine (QEMU/KVM) on GitHub, workflow "Test in a virtual machine" |
| `omnixctl` refuses a computer that is not a BC-250 | In the image, on that computer |
| The files a new user gets are created, and a second run changes nothing | In a container of the image |
| `omnixctl`, the module loader and the user files | Unit tests with made-up hardware (`tests/`) |
| Launcher: menus, controllers, profiles, parental controls, starting and closing games | Automatic tests on a virtual screen. All but the newest features are also in daily use on one BC-250 |
| The limits of the clock governor, the graphics memory, waking by USB | One BC-250 with Bazzite, set by hand, before this image existed |
| **The PS button of a PS5 controller wakes the board from sleep** and the controller connects, over Bluetooth | The same BC-250 with Bazzite, 26 December 2026, the files of this repository installed by hand. Seen once in a recorded test; [hardware and details](docs/HARDWARE.md) |
| 40 compute units with the same patch | The same BC-250, with a module built for another kernel |

## Not tested

- **The updater on a console.** Tested so far: unit tests with a made-up console, and its page on a virtual screen. Not yet: a real installation, the
  part that runs as root, a new system image, and the way back after a launcher that does not start.
- **Starting the image on a board.** That includes the boot screen on real graphics, the first login, the launcher's first start and the switch from Bazzite. (In the virtual machine, the login screen's user service `user@959` failed; that is Bazzite's, and was not looked into.)
- `omnixctl profile apply` and `revert` on a real board.
- The 40-unit module of this image. It is built for the right kernel, but has never been loaded.
- The wake module of this image, for the same reason.
- Waking over Bluetooth from this image, with another Bluetooth adapter or USB port, or with another controller than the PS5 one.
- Updating from one version of the image to the next, and going back.
- Any second BC-250. Boards differ, most of all in the 40 units.
- Linking a controller to a profile over Bluetooth.

If you try one of these, please [report it](https://github.com/setnev/omnix-os/issues/new/choose), also when it works.
