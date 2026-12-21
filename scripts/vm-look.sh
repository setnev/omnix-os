#!/usr/bin/env bash
# Look at an OMNIX virtual machine started by .github/workflows/vmtest.yml. Usage: scripts/vm-look.sh DIR
# DIR holds key and monitor. Writes DIR/report.txt and DIR/*.png; ends with 1 when a check fails.
set -uo pipefail
dir="$1"; report="$dir/report.txt"; bad=0; : > "$report"
say() { echo "$*" | tee -a "$report"; }
check() { if [[ "$2" == 0 ]]; then say "PASS $1"; else say "FAIL $1"; bad=1; fi; }
once() { ssh -q -i "$dir/key" -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=10 root@localhost "$@"; }
vm() {  # a dropped connection (code 255) is tried again; the command's own result is kept
  local code
  for _ in 1 2 3; do once "$@"; code=$?; [[ $code != 255 ]] && return $code; sleep 5; done
  return $code
}
picture() {
  python3 - "$dir/monitor" "$PWD/$dir/$1.ppm" <<'P'
import socket, sys, time
s = socket.socket(socket.AF_UNIX); s.connect(sys.argv[1]); time.sleep(.3); s.recv(4096)
s.sendall(f'screendump {sys.argv[2]}\n'.encode()); time.sleep(2); s.close()
P
  pnmtopng "$dir/$1.ppm" > "$dir/$1.png" 2>/dev/null && rm -f "$dir/$1.ppm"
}

started=$SECONDS; up=1
picture 0-start
# Answering once is not enough: the start-up system can answer before the installed one takes over.
ok=0
for i in $(seq 90); do
  if once 'test -e /usr/share/omnix/release.json'; then ok=$((ok + 1)); else ok=0; fi
  [[ $ok -ge 3 ]] && { up=0; break; }
  sleep 10; [[ $i == 6 ]] && picture 1-early
done
check "it starts and answers over the network ($((SECONDS - started)) s)" $up
picture 2-started
if [[ $up != 0 ]]; then tail -60 "$dir/serial.log" | tee -a "$report"; exit 1; fi

state="$(vm 'timeout 600 systemctl is-system-running --wait')"
say "system state: $state"
failed="$(vm 'systemctl --failed --no-legend --plain' | awk '{print $1}')"
say "failed system units: ${failed:-none}"
check "no failed OMNIX or BC-250 unit" "$(grep -qiE 'omnix|bc250' <<< "$failed" && echo 1 || echo 0)"
user_failed="$(vm 'for u in $(loginctl list-users --no-legend | awk "{print \$2}"); do systemctl --user -M "$u@" --failed --no-legend --plain; done' 2>/dev/null | awk '{print $1}')"
say "failed user units: ${user_failed:-none}"
check "no failed OMNIX user unit" "$(grep -qi omnix <<< "$user_failed" && echo 1 || echo 0)"

version="$(vm 'jq -r .version /usr/share/omnix/release.json')"
check "release.json says $version, VERSION says $(cat VERSION)" "$([[ $version == "$(cat VERSION)" ]] && echo 0 || echo 1)"
say "booted: $(vm 'bootc status --format json 2>/dev/null | jq -r .status.booted.image.image.image' 2>/dev/null)"
say "kernel: $(vm 'uname -r')"
vm 'omnixctl detect' > /dev/null; code=$?
check "omnixctl knows this is not a BC-250 (detect ended with $code)" "$([[ $code == 3 ]] && echo 0 || echo 1)"
out="$(vm "omnixctl profile apply bc250 --confirm-board" 2>&1)"; code=$?
check "the BC-250 profile refuses a virtual machine (ended with $code)" "$([[ $code != 0 ]] && echo 0 || echo 1)"
say "  $(head -2 <<< "$out")"
check "SELinux is enforcing" "$([[ "$(vm getenforce)" == Enforcing ]] && echo 0 || echo 1)"
theme="$(vm 'plymouth-set-default-theme 2>/dev/null')"; say "boot screen theme: $theme"
check "the launcher compiles" "$(vm 'python3 -c "import glob; [compile(open(f).read(), f, \"exec\") for f in glob.glob(\"/usr/share/omnix/launcher/console/*.py\")]"' > /dev/null 2>&1; echo $?)"
say "omnixctl status:"; vm 'omnixctl status' 2>&1 | sed 's/^/  /' | tee -a "$report" > /dev/null
say "who is logged in: $(vm 'loginctl list-sessions --no-legend' | tr '\n' ';')"
say "launcher running: $(vm 'pgrep -af "omnix|console.py" | grep -v pgrep | head -3' | tr '\n' ';')"
say "OMNIX in this boot's journal:"; vm "journalctl -b --no-pager -o cat | grep -iE 'omnix|bc250' | tail -25" 2>&1 | sed 's/^/  /' >> "$report"
sleep 60; picture 3-after-a-minute
say "result: $([[ $bad == 0 ]] && echo 'all checks passed' || echo 'a check failed')"
exit $bad
