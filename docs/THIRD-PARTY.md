# What Omnix is made of

| Part | From | Licence | In this repository |
|---|---|---|---|
| Base system | [Bazzite](https://github.com/ublue-os/bazzite), Universal Blue, Fedora | Apache-2.0 and the licence of each package | no, downloaded by digest |
| Repository layout | [ublue-os/image-template](https://github.com/ublue-os/image-template) | Apache-2.0 | partly |
| Graphics driver source | [OpenGamingCollective/linux](https://github.com/OpenGamingCollective/linux), tag `v7.3.5-ogc3` | GPL-2.0, most amdgpu files MIT | no, downloaded by commit |
| 40-unit patch | [duggasco/bc250-40cu-unlock](https://github.com/duggasco/bc250-40cu-unlock) | none stated | no, downloaded by commit. If its author objects, it will be removed |
| Clock governor | [filippor/cyan-skillfish-governor](https://github.com/filippor/cyan-skillfish-governor) | MIT | no, downloaded, signature and checksum checked |
| Wake module | this project | GPL-2.0 | `system_files/usr/lib/omnix/ox-01/usb-wake` |
| Launcher, `omnixctl`, build files | this project | Apache-2.0 | yes |
| DualSense report layout | learned from Linux `hid-playstation`, SDL and [dualsensectl](https://github.com/nowrep/dualsensectl) | facts, no copied code | |
| Inter typeface | [rsms/inter](https://github.com/rsms/inter) | SIL OFL 1.1 | `assets/fonts`, with its licence |
| Hardware knowledge | [BC-250 documentation](https://github.com/elektricM/amd-bc250-docs) and its community | | links only |

If you give a finished image to others, you also give them the compiled graphics module. The GPL then requires that you offer its source: the
kernel commit and the patch in `locks/inputs.json`, with `build_files/build-gpu-module.sh`.

The 3D shapes of the Switch controllers come from *3D Controller Overlay* by Larf (MIT). The license is in
`system_files/usr/share/omnix/launcher/console/padnx_models.py`.

Games, console firmware, keys and emulators are not part of Omnix. `omnix-emulators` installs emulators from Flathub at your request.
The names of consoles, companies and controllers belong to their owners and are used only to say what works with what.

## OMNIX name and artwork

The OMNIX name, the logos, the boot screen, the wallpaper and the startup film (`assets/branding`, `assets/derived`) are © the OMNIX project, all rights
reserved. You may use and share them **unchanged as part of this project** and images built from it. If you publish a changed system under your own
responsibility, please use your own name and artwork.
