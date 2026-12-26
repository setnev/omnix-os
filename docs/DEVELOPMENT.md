# How Omnix is built

## Design

- **A thin layer on Bazzite.** The base is `bazzite-deck` by digest. Kernel, Mesa and firmware are not replaced; the build fails if any package other
  than the governor differs (`build_files/validate-image.sh`).
- **Nothing hardware-specific by default.** The image sets no kernel option and all hardware units are off. `omnixctl profile apply` turns them on after
  checking the machine. It saves every file and notes every change before the first one, so an interrupted run can be undone.
- **The 40-unit driver is not in the module index.** It lies in `/usr/lib/modules/KERNEL/omnix/` with the ending `.ox01`, so `modprobe` cannot find it.
  Only `bc250-amdgpu.service` loads it, and it falls back to the normal driver.
- **The launcher opens in the desktop session** (`/etc/bazzite/desktop_autologin`), because emulators and Steam need a window manager there.
  Gaming Mode stays installed.
- **Users' files are theirs.** `/usr/libexec/omnix/seed-user` adds missing files at login and replaces only files it wrote that nobody changed.
  A launcher in `~/.local/share/omnix-console` goes before the one in the image.
- **`/etc/os-release` is Bazzite's**, because its update tools read it. Omnix's version is in `/usr/share/omnix/release.json`.
- **The boot screen** uses Plymouth's own `two-step` plugin, so disk password, update and error screens work as before.

## Checks

```bash
python3 -m unittest discover tests     # made-up machines, power loss, limits, user setup
scripts/verify-base.sh                 # upstream's signature on the base image
podman build -t omnix-os:dev .         # ends with the checks inside the image and "bootc container lint"
```

Rootless Podman without `pasta` needs `--network=host`.

## A newer Bazzite

Base image, kernel and graphics source belong together. Change them in one commit:

1. `skopeo inspect docker://ghcr.io/ublue-os/bazzite-deck:stable` gives digest, version and the kernel (label `ostree.linux`).
2. `locks/upstream.json`: digest, version, kernel. `Containerfile`: the digest, **twice**. Run `scripts/verify-base.sh`.
3. `locks/inputs.json`, `gpu_module`: the kernel `7.3.5-ogc3.1.fc45` belongs to the tag `v7.3.5-ogc3`. Set `kernel`, `tag` and `commit`
   (`git ls-remote --tags https://github.com/OpenGamingCollective/linux`).
4. Build. `patched_file_sha256` will not match; look at the patched place in `gfx_v10_0.c` yourself, then write down the new checksum.
5. If the governor's package for the new Fedora differs, update `governor` too.
6. Test on a board with `bc250`, then `ox-01`, before you recommend it. Update STATUS.md.

## Hardware limits

The limits in the profiles come from measurements on one board: 1850 MHz reached 96 °C and 2000 MHz 101 °C with the fan at full speed. `omnixctl` refuses a
governor file above 1700 MHz, with untested voltages or with a later heat limit. Changes that raise limits need measurements from several boards.

## Launcher

It lives in `system_files/usr/share/omnix/launcher`; `locks/launcher.sha256` lists its files. After a change there:

```bash
scripts/sync-launcher.sh FOLDER    # copies it from a development folder and does the next line
(cd system_files/usr/share/omnix/launcher && find . -type f ! -name FILES.sha256 -print0 | sort -z | xargs -0 sha256sum) > locks/launcher.sha256
```

A changed file reaches consoles only through an update: see [UPDATES.md](UPDATES.md). The tests fail while a changed file is in none.
