#!/usr/bin/bash
# Bring the updater to a console with plain Bazzite and the Omnix launcher in the home folder. The OMNIX OS image has it already.
#   sudo scripts/install-updater.sh    the part that belongs to root: one program and the rule that lets the launcher start it
#   scripts/install-updater.sh         as the user who plays: gets the updates of the tracks that are on
set -euo pipefail
top=$(cd -- "$(dirname -- "$0")/.." && pwd)
updater=$top/system_files/usr/share/omnix/launcher/console/updates.py
if (( EUID == 0 )); then
    install -Dm 755 "$updater" /usr/local/libexec/omnix/omnix-update
    install -Dm 644 "$top/system_files/usr/share/polkit-1/rules.d/57-omnix-update.rules" /etc/polkit-1/rules.d/57-omnix-update.rules
    restorecon -F /usr/local/libexec/omnix/omnix-update /etc/polkit-1/rules.d/57-omnix-update.rules
    echo 'The system part is installed. Now run this again without sudo.'
else
    # In the user's own session, not in the one of ssh: only there does the system allow it without a password.
    systemd-run --user --quiet --wait --pipe /usr/bin/python3 -I "$updater" install "$@"
fi
