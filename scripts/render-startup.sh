#!/usr/bin/env bash
# Generate only an OMNIX WebM file locally. No Steam/OS edits, no network access.
set -euo pipefail
here="$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
input="$here/../assets/branding/Digital/omnix-boot-screen-1920.png"
out="${1:-omnix_startup.webm}"
[[ -f "$input" ]] || { echo "Missing supplied brand image" >&2; exit 1; }
[[ "$out" == *.webm ]] || { echo "Output must end in .webm" >&2; exit 2; }
[[ ! -e "$out" && ! -L "$out" ]] || { echo "Refusing to overwrite $out" >&2; exit 2; }
command -v ffmpeg >/dev/null || { echo "ffmpeg with libvpx-vp9 required" >&2; exit 1; }
# Normalize relative output so an option-like filename cannot be parsed as an argument.
if [[ "$out" != /* ]]; then out="$PWD/$out"; fi
ffmpeg -nostdin -n -loop 1 -i "$input" -t 5 -r 30 -vf 'fade=t=in:st=0:d=0.8,fade=t=out:st=4.2:d=0.8' -c:v libvpx-vp9 -pix_fmt yuv420p -b:v 0 -crf 20 -an "$out"
printf 'Created %s. Install/select manually in native Steam Gaming Mode after verification.\n' "$out"
