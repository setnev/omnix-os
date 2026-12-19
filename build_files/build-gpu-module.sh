#!/usr/bin/bash
# Build the OX-01 kernel parts from public source, in a throw-away build stage. Result: /out/*.ox01
# Also fetches the governor package, so that everything from outside is downloaded and checked here
# Usage: build-gpu-module.sh LOCKS_FOLDER WAKE_SOURCE_FOLDER
set -euo pipefail
lock() { jq -r ".gpu_module.$1" "$locks/inputs.json"; }
locks="$1"; wake="$2"
kernel="$(rpm -q --qf '%{VERSION}-%{RELEASE}.%{ARCH}' kernel-core)"
[[ "$kernel" == "$(lock kernel)" ]] || { echo "The base image has kernel $kernel, the lock is for $(lock kernel)." >&2; exit 1; }
tree="/usr/src/kernels/$kernel"; work="$(mktemp -d)"; mkdir -p /out

command -v patch >/dev/null || dnf5 -y -q install patch
gov() { jq -r ".governor.$1" "$locks/inputs.json"; }
curl -fsSL --retry 3 -o /out/governor.rpm "$(gov repo)Packages/c/$(gov file)"
echo "$(gov sha256)  /out/governor.rpm" | sha256sum -c
curl -fsSL --retry 3 -o "$work/40cu.patch" "$(lock patch)"
echo "$(lock patch_sha256)  $work/40cu.patch" | sha256sum -c
echo "Downloading the kernel's source (about 250 MB)"
curl -fsSL --retry 3 "$(lock source)/archive/$(lock commit).tar.gz" |
    tar -xz -C "$tree" --strip-components=1 --wildcards '*/drivers/gpu/drm/amd/*'
patch -d "$tree" -p1 < "$work/40cu.patch"
# The patch was made for another kernel and fits with a small offset; this is the source that was tested.
echo "$(lock patched_file_sha256)  $tree/drivers/gpu/drm/amd/amdgpu/gfx_v10_0.c" | sha256sum -c

amd="$tree/drivers/gpu/drm/amd/amdgpu"
make -j"$(nproc)" -C "$tree" M="$amd" modules > "$work/log" 2>&1 || { grep -m5 -B2 -A6 -E 'error|Error' "$work/log"; exit 1; }
strip --strip-debug "$amd/amdgpu.ko"
install -m644 "$amd/amdgpu.ko" /out/amdgpu-40cu.ko.ox01

mkdir "$work/wake"; cp "$wake"/* "$work/wake/"
make -s -C "$tree" M="$work/wake" modules
strip --strip-debug "$work/wake/bc250_usb_wake.ko"
install -m644 "$work/wake/bc250_usb_wake.ko" /out/bc250_usb_wake.ko.ox01
for m in "$amd/amdgpu.ko" "$work/wake/bc250_usb_wake.ko"; do  # modinfo only reads files that end in .ko
    [[ "$(modinfo -F vermagic "$m" | cut -d' ' -f1)" == "$kernel" ]]
done
ls -l /out
