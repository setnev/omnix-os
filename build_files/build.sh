#!/usr/bin/bash
# Runs inside the image build: installs files and sets defaults. It never touches a running system.
set -euxo pipefail
kernel="$(rpm -q --qf '%{VERSION}-%{RELEASE}.%{ARCH}' kernel-core)"
rpm -qa --qf '%{NAME} %{EPOCHNUM}:%{VERSION}-%{RELEASE}.%{ARCH}\n' | sort > /tmp/packages-before
[[ "$kernel" == "$(jq -r .kernel /ctx/locks/upstream.json)" ]]

# --- files
(cd /ctx/assets/branding && sha256sum --quiet -c SHA256SUMS)
(cd /ctx/system_files/usr/share/omnix/launcher && sha256sum --quiet -c /ctx/locks/launcher.sha256)
cp -a --no-preserve=ownership /ctx/system_files/. /

# --- brand: only the supplied artwork
brand=/usr/share/omnix/brand; mkdir -p "$brand"
cp /ctx/assets/branding/Logos/SVG/*.svg /ctx/assets/branding/Guidelines/brand-tokens.json /ctx/assets/derived/omnix_startup.webm "$brand/"
for size in 256 512 1024; do install -Dm644 "/ctx/assets/branding/Digital/omnix-app-icon-$size.png" "/usr/share/icons/hicolor/${size}x$size/apps/omnix.png"; done
install -Dm644 /ctx/assets/branding/Digital/omnix-app-icon.svg /usr/share/icons/hicolor/scalable/apps/omnix.svg
install -Dm644 /ctx/assets/branding/Digital/omnix-boot-screen-3840.png /usr/share/wallpapers/Omnix/contents/images/3840x2160.png
install -Dm644 /ctx/assets/branding/Digital/omnix-boot-screen-1920.png /usr/share/wallpapers/Omnix/contents/images/1920x1080.png
mkdir -p /usr/share/fonts/omnix-inter; cp /ctx/assets/fonts/* /usr/share/fonts/omnix-inter/; fc-cache -s

# --- boot screen. Dialog pictures (lock, entry field, keyboard) come from the stock theme.
theme=/usr/share/plymouth/themes/omnix
cp /usr/share/plymouth/themes/spinner/{bullet,capslock,entry,keyboard,keymap-render,lock}.png "$theme/"
magick /ctx/assets/branding/Logos/PNG/omnix-nexus-wordmark-cyan-on-dark.png -resize 720x -strip -define png:exclude-chunks=date,time "$theme/watermark.png"
python3 /ctx/build_files/render-splash.py "$theme"
sed -i 's/^Theme=.*/Theme=omnix/' /usr/share/plymouth/plymouthd.defaults
grep -qx 'Theme=omnix' /usr/share/plymouth/plymouthd.defaults

# --- the governor: the exact reviewed package, switched off (see 00-omnix.preset)
cp /ctx/locks/filippor-copr.gpg /tmp/governor.gpg; rpmkeys --import /tmp/governor.gpg
rpm=/ctx/inputs/governor.rpm; [[ "$(rpm -K "$rpm")" == *'digests signatures OK' ]]
dnf5 -y --setopt=localpkg_gpgcheck=1 install "$rpm"
rpmkeys --delete 5e5598192ced994e7e1fea84b0a1412978ed4e14  # the key was only needed for this one file

# --- OX-01 kernel parts, built from source by build-gpu-module.sh. The file ending keeps depmod and modprobe away
# from them: only the units of the profiles load them.
install -Dm644 -t "/usr/lib/modules/$kernel/omnix" /ctx/inputs/*.ox01

# --- services
systemctl preset cyan-skillfish-governor-smu.service bc250-amdgpu.service bc250-amdgpu-healthy.service bc250-usb-wake.service omnix-bluetooth-wake.service

# Listen for the calls of paired controllers every 160 ms instead of every 1280 ms: with the slow setting a DualSense's PS
# button often went unheard.
sed -i -E '/^\s*FastConnectable\s*=/d; s/^\[General\]$/&\nFastConnectable=true/' /etc/bluetooth/main.conf
grep -qx 'FastConnectable=true' /etc/bluetooth/main.conf
systemctl --global preset omnix-seed.service omnix-display-wake.service omnix-controller-reconnect.service

# --- what this is. /etc/os-release stays as upstream ships it: updaters and support tools read it.
jq -n --arg v "$OMNIX_VERSION" --arg r "$OMNIX_REVISION" --slurpfile u /ctx/locks/upstream.json \
  --argjson n "$(ls /ctx/updates/ | sed -n 's/^0*\([0-9]\+\)-.*\.json$/\1/p' | sort -n | tail -1)" \
  '{name: "OMNIX OS", version: $v, revision: $r, updates: $n, base: $u[0].image, base_digest: $u[0].digest, base_version: $u[0].version, kernel: $u[0].kernel}' > /usr/share/omnix/release.json
mkdir -p /usr/share/doc/omnix; cp /ctx/docs/*.md /ctx/LICENSE /usr/share/doc/omnix/

# --- initramfs with the boot screen, made the way upstream makes it (bazzite build_files/build-initramfs.sh)
release="$(mktemp)"; cp /usr/lib/os-release "$release"
sed -Ei '/^((OSTREE_)?(IMAGE_)?VERSION|PRETTY_NAME|BUILD_ID|BOOTLOADER_NAME|IMAGE_ID)=/d' /usr/lib/os-release
mkdir -p /var/roothome  # where /root points
DRACUT_NO_XATTR=1 dracut --no-hostonly --kver "$kernel" --reproducible --add fido2 -f "/usr/lib/modules/$kernel/initramfs.img" 2>&1 | tail -5
rmdir /var/roothome; cp "$release" /usr/lib/os-release; rm "$release"; chmod 0600 "/usr/lib/modules/$kernel/initramfs.img"

rpm -qa --qf '%{NAME} %{EPOCHNUM}:%{VERSION}-%{RELEASE}.%{ARCH}\n' | sort > /tmp/packages-after
mkdir -p /usr/share/omnix/build; cp /tmp/packages-after /usr/share/omnix/build/packages.txt
diff /tmp/packages-before /tmp/packages-after > /usr/share/omnix/build/package-diff.txt || true
bash /ctx/build_files/validate-image.sh
rm -rf /var/lib/dnf /var/lib/rpm-state /run/dnf
