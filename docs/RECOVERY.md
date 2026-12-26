# When something goes wrong

Omnix is a Bazzite system. The system you had before stays on the disk, and your files are not part of either. Nothing here erases anything.

## The new system does not start

1. Switch the board off (hold the power button), then on.
2. At the start menu choose the entry below the first one. If the menu does not show, press **Esc** or hold **Shift** while it starts.
3. In the old system make that permanent: `sudo bootc rollback`, then restart. If that fails: `sudo rpm-ostree rollback`.

## Black screen after applying a profile

Try the previous entry in the start menu first. Kernel options belong to each entry, so the old one starts without the new options.
Then, or if you can reach the board with SSH or with **Ctrl+Alt+F3**:

```bash
sudo omnixctl profile revert
systemctl reboot
```

If no entry gives a picture, change the options for one start only: select the entry in the start menu, press **e**, find the line that
begins with `linux`, remove `modprobe.blacklist=amdgpu` and every `amdgpu.` and `ttm.` option, and press **Ctrl+X**. Then run the two commands above.

With `ox-01`, the board notes when a start with 40 units does not finish and uses the normal driver at the next start. So a second
start is often enough. To keep 24 units without removing the rest: `echo off | sudo tee /etc/bc250-40cu/mode`.

## `omnixctl profile revert` says not everything could be put back

It lists what failed and keeps its notes, so fix the cause and run it again. Files from before are in `/var/lib/omnix/before`. By hand:

```bash
sudo systemctl disable bc250-amdgpu bc250-amdgpu-healthy bc250-usb-wake omnix-bluetooth-wake cyan-skillfish-governor-smu
rpm-ostree kargs                   # shows the options
sudo rpm-ostree kargs --delete-if-present=modprobe.blacklist=amdgpu --delete-if-present=ttm.pages_limit=3670016
```

## The launcher does not open, or the screen stays on it

- **Ctrl+Alt+F3** gives a text login. `systemctl --user stop app-net.omnix.Console@autostart.service` stops the launcher.
- `omnix-console` in a desktop terminal shows its messages.
- To start Gaming Mode instead, see "First start" in the README.

## Nothing starts at all

Start from the Bazzite USB stick. Your files are on the disk's Btrfs partition, in `home` (`/var/home` on the running system); copy them to another
disk before you install again. If the board does not even reach the start menu, the cause is the board, its power or its BIOS, not the
system: see the community's [recovery page](https://elektricm.github.io/amd-bc250-docs/bios/recovery/).
