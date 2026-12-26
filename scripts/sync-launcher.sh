#!/usr/bin/env bash
# Copy the Omnix launcher from its own repository into the image's files. Usage: scripts/sync-launcher.sh [~/omnix-dev]
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
from="${1:-$HOME/omnix-dev}"; to=system_files/usr/share/omnix/launcher
[[ -f "$from/console/console.py" ]] || { echo "$from is not the launcher's repository" >&2; exit 2; }
rm -rf "$to"; mkdir -p "$to"/{console,emulators/cores,library-bin}
cp "$from"/console/*.py "$from"/console/{README.md,start,steam-entry} "$to/console/"
install -m 755 "$from/system/omnix-drives" system_files/usr/libexec/omnix/omnix-drives
install -m 644 "$from/system/55-omnix-drives.rules" system_files/usr/share/polkit-1/rules.d/55-omnix-drives.rules
install -m 755 "$from/console/updates.py" system_files/usr/libexec/omnix/omnix-update  # root's own copy of the updater
install -m 644 "$from/system/57-omnix-update.rules" system_files/usr/share/polkit-1/rules.d/57-omnix-update.rules
install -m 755 "$from"/system/omnix-{controller-reconnect,bluetooth-wake} system_files/usr/libexec/omnix/
install -Dm 644 "$from/system/70-omnix-switch.rules" system_files/usr/lib/udev/rules.d/70-omnix-switch.rules
sed 's#%h/.local/libexec/omnix/#/usr/libexec/omnix/#' "$from/units/omnix-controller-reconnect.service" > system_files/usr/lib/systemd/user/omnix-controller-reconnect.service
cp "$from"/emulators/{launch,catalog.tsv} "$to/emulators/"
for f in "$from"/emulators/cores/*.cfg; do sed 's#/home/[^/"]*/#@HOME@/#g' "$f" > "$to/emulators/cores/${f##*/}"; done
cp "$from"/library-bin/{play,sync-titles,steam-handoff} "$to/library-bin/"
mkdir -p "$to/emulators/library/ES-DE/custom_systems"
sed 's#/home/[^/ <]*/#@HOME@/#g' "$from/emulators/es_systems.xml" > "$to/emulators/library/ES-DE/custom_systems/es_systems.xml"
chmod 755 "$to"/console/{start,steam-entry} "$to/emulators/launch" "$to"/library-bin/*
if grep -rIn '/home/[a-z]\|anthos' "$to" --include='*.cfg' --include='*.xml' --include='*.py'; then echo "a user's folder is left in the files" >&2; exit 1; fi
(cd "$to" && find . -type f ! -name FILES.sha256 -print0 | sort -z | xargs -0 sha256sum) > locks/launcher.sha256
echo "$(wc -l < locks/launcher.sha256) files; commit $(git -C "$from" rev-parse --short HEAD 2>/dev/null || echo unknown)$(git -C "$from" diff --quiet 2>/dev/null || echo ' with uncommitted changes')"
