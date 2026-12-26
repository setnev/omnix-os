#!/usr/bin/bash
# Checks inside the finished image. Every line of output is "PASS ..." or "FAIL ..."; any FAIL ends the build.
set -uo pipefail
bad=0; k="$(rpm -q --qf '%{VERSION}-%{RELEASE}.%{ARCH}' kernel-core)"
t() { local what="$1"; shift; if "$@" >/dev/null 2>&1; then echo "PASS $what"; else echo "FAIL $what"; bad=1; fi; }
no() { ! "$@"; }
img="/usr/lib/modules/$k/initramfs.img"; list="$(mktemp)"; lsinitrd "$img" > "$list" 2>/dev/null
only_governor() { [[ "$(grep -c '^[<>]' /usr/share/omnix/build/package-diff.txt)" == 1 ]] && grep -q '^> cyan-skillfish-governor-smu ' /usr/share/omnix/build/package-diff.txt; }
off() { [[ "$(systemctl is-enabled "$1" 2>/dev/null)" == disabled ]]; }
t "packages: only the governor was added, kernel, Mesa and firmware are upstream's" only_governor
t "the boot screen is the default" test "$(plymouth-set-default-theme)" = omnix
for f in omnix.plymouth watermark.png throbber-0001.png entry.png lock.png bullet.png; do t "initramfs has $f" grep -q "themes/omnix/$f" "$list"; done
t "initramfs has the plugin with password prompts" grep -q plymouth/two-step.so "$list"
t "initramfs has the text fallback" grep -qE 'plymouth/(details|text).so' "$list"
t "initramfs can start the deployment" grep -q ostree-prepare-root "$list"
t "initramfs asks for disk passwords" grep -q systemd-ask-password-plymouth "$list"
for u in cyan-skillfish-governor-smu bc250-amdgpu bc250-amdgpu-healthy bc250-usb-wake omnix-bluetooth-wake; do t "$u is off" off "$u.service"; done
t "no kernel option is set by the image" test -z "$(ls -A /usr/lib/bootc/kargs.d 2>/dev/null)"
t "nothing of ours is in the module index" no grep -q 'omnix/' "/usr/lib/modules/$k/modules.dep"
t "both OX-01 kernel parts are there" test "$(ls /usr/lib/modules/$k/omnix/*.ox01 | wc -l)" = 2
t "stock graphics driver is there" test -e "$(modinfo -k "$k" -n amdgpu)"
t "upstream's identity is kept" grep -qx 'ID=bazzite' /usr/lib/os-release
t "Steam session is kept" test -e /usr/share/wayland-sessions/gamescope-session-ogui-steam.desktop
t "desktop session is kept" test -e /usr/share/wayland-sessions/plasma.desktop
t "upstream's signature rule is kept" jq -e '.transports.docker["ghcr.io/ublue-os"][0].type == "sigstoreSigned"' /etc/containers/policy.json
t "SELinux stays enforcing" grep -qx 'SELINUX=enforcing' /etc/selinux/config
t "no setuid file of ours" test -z "$(find /usr/libexec/omnix /usr/bin/omnix* /usr/share/omnix -perm /6000)"
t "units are correct" systemd-analyze verify /usr/lib/systemd/system/bc250-{amdgpu,amdgpu-healthy,usb-wake}.service /usr/lib/systemd/system/omnix-bluetooth-wake.service
t "Bluetooth listens often" grep -qx FastConnectable=true /etc/bluetooth/main.conf
t "user units are correct" env XDG_RUNTIME_DIR="$(mktemp -d)" HOME=/tmp systemd-analyze --user verify /usr/lib/systemd/user/omnix-{seed,display-wake}.service
t "menu entry is correct" desktop-file-validate /usr/share/applications/net.omnix.Console.desktop
t "the launcher compiles" python3 -c 'import ast,glob; [ast.parse(open(f).read()) for f in glob.glob("/usr/share/omnix/launcher/console/*.py")]'
t "the updater runs and knows what the image has" bash -c 'python3 -I /usr/libexec/omnix/omnix-update --help && jq -e ".updates > 0" /usr/share/omnix/release.json'
t "the updater can check signatures" test -x /usr/bin/cosign
t "omnixctl runs" omnixctl status --json
t "this build machine gets no hardware profile" bash -c 'omnixctl profile apply ox-01 --confirm-board; [[ $? == 3 ]]'
t "no private keys" no grep -rIlE -- '-----BEGIN (RSA |EC |OPENSSH |ENCRYPTED )?(SIGSTORE )?PRIVATE KEY' /usr/share/omnix /usr/lib/omnix /etc/pki/containers
rm -f "$list"; exit $bad
