"""Built-in system settings: display, sound, network, Bluetooth, performance overlay, updates and system info.

Everything runs the system's own command-line tools in worker threads (never blocking the interface) and reports
back through the main loop. No desktop applications are opened."""
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time

import people
import units
from idle import LOWEST, Idle
from pathlib import Path

from gi.repository import GLib

ENV = {**os.environ, 'LC_ALL': 'C'}
MANGO = Path.home()/'.config/MangoHud/MangoHud.conf'
OVERLAY = ['Off', 'Frame rate', 'Basic', 'Detailed', 'Full']
FPS_LIMITS = [0, 30, 40, 45, 60, 90, 120]
SCALES = [1.0, 1.25, 1.5, 1.75, 2.0]


def run(argv, timeout=20):
    """(returncode, stdout+stderr) of a command; a missing tool reports as code 127."""
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=ENV)
        return p.returncode, (p.stdout + p.stderr).strip()
    except FileNotFoundError:
        return 127, argv[0] + ' is not installed'
    except subprocess.TimeoutExpired:
        return 124, 'Timed out'
    except OSError as error:
        return 1, str(error)


def read(path, default=''):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return default


def nm_split(line):
    """nmcli -t splits fields on ':' and escapes literal colons as '\\:'."""
    return [part.replace('\\:', ':') for part in re.split(r'(?<!\\):', line)]


def ip_details(device, connection):
    """Live and configured IPv4 details of one NetworkManager device/connection."""
    info = {'mac': '', 'speed': '', 'live_address': '', 'live_gateway': '', 'live_dns': [], 'method': 'auto',
            'address': '', 'gateway': '', 'dns': []}
    _, out = run(['nmcli', '-t', '-f', 'IP4.ADDRESS,IP4.GATEWAY,IP4.DNS,GENERAL.HWADDR', 'device', 'show', device])
    for line in out.splitlines():
        key, _, value = line.partition(':')
        value = value.replace('\\:', ':')
        if key.startswith('IP4.ADDRESS') and not info['live_address']:
            info['live_address'] = value
        elif key == 'IP4.GATEWAY':
            info['live_gateway'] = value
        elif key.startswith('IP4.DNS'):
            info['live_dns'].append(value)
        elif key == 'GENERAL.HWADDR':
            info['mac'] = value
    speed = read(f'/sys/class/net/{device}/speed')
    if speed.isdigit() and int(speed) > 0:
        info['speed'] = f'{int(speed) // 1000} Gb/s' if int(speed) >= 1000 else f'{speed} Mb/s'
    if connection and connection != '--':
        _, out = run(['nmcli', '-t', '-f', 'ipv4.method,ipv4.addresses,ipv4.gateway,ipv4.dns', 'connection', 'show',
                      connection])
        for line in out.splitlines():
            key, _, value = line.partition(':')
            if key == 'ipv4.method':
                info['method'] = value or 'auto'
            elif key == 'ipv4.addresses':
                info['address'] = value.split(',')[0].strip()
            elif key == 'ipv4.gateway':
                info['gateway'] = value.strip()
            elif key == 'ipv4.dns':
                info['dns'] = [d for d in value.replace(';', ',').split(',') if d.strip()]
    return info


class SystemSettings:
    def __init__(self, ui):
        self.ui = ui
        self.lock = threading.Lock()
        self.pairing = self.pair_result = ''  # 'search' or 'connect' while a PS5 controller is being paired
        self.busy = set()
        self.status = {}
        self.prefs = {'overlay': 0, 'fps': 0}
        self.prefs.update(people.load_prefs())
        self.audio = {'sinks': [], 'default': None, 'volume': None, 'muted': False}
        self.display = {'outputs': []}
        self.network = {'wifi_device': None, 'wifi_on': False, 'networks': [], 'wired': [], 'address': '',
                        'saved': set(), 'scanning': False}
        self.bluetooth = {'present': None, 'powered': False, 'devices': [], 'scanning': False}
        self.update = {'version': '', 'staged': '', 'check': '', 'running': False, 'log': '', 'units': None}
        self.info = []
        self.after_updates = []
        self.perf = {}
        self.time = {}
        self.storage = {}
        self.zone_list = []
        self.idle = Idle(run)
        self.revert = None  # (seconds left, previous mode command) after a display change

    # ----- plumbing -----
    def work(self, name, job, done=None):
        """Run job() on a worker thread (one per name at a time); done(result) runs on the main loop."""
        with self.lock:
            if name in self.busy:
                return False
            self.busy.add(name)

        def worker():
            try:
                result = job()
            except Exception as error:  # report every failure instead of losing the thread
                result = error
            GLib.idle_add(finish, result)

        def finish(result):
            with self.lock:
                self.busy.discard(name)
            if isinstance(result, Exception):
                self.say(f'{name.capitalize()}: {result}')
            elif done:
                done(result)
            self.ui.area.queue_draw()
            return False
        threading.Thread(target=worker, name='settings-' + name, daemon=True).start()
        return True

    def say(self, text, seconds=5):
        self.ui.message(text, seconds)

    def save_prefs(self):
        people.save_prefs(self.prefs)

    def reload_prefs(self):
        """Somebody else signed in. The dictionary stays the same one: Feel and the pages hold on to it."""
        fresh = {'overlay': 0, 'fps': 0, **people.load_prefs()}
        self.prefs.clear()
        self.prefs.update(fresh)
        self.write_mango()

    def refresh(self, section):
        getattr(self, 'load_' + section, lambda: None)()

    # ----- sound -----
    def load_audio(self):
        def job():
            code, out = run(['pactl', '-f', 'json', 'list', 'sinks'])
            sinks = []
            if code == 0:
                for sink in json.loads(out or '[]'):
                    sinks.append({'name': sink.get('name'), 'label': sink.get('description') or sink.get('name')})
            _, default = run(['pactl', 'get-default-sink'])
            code, vol = run(['wpctl', 'get-volume', '@DEFAULT_AUDIO_SINK@'])
            m = re.search(r'Volume:\s*([\d.]+)', vol)
            return sinks, default.strip(), round(float(m.group(1)) * 100) if m else None, '[MUTED]' in vol
        def done(result):
            self.audio['sinks'], self.audio['default'], self.audio['volume'], self.audio['muted'] = result
        self.work('sound', job, done)

    def set_volume(self, percent):
        percent = max(0, min(150, int(percent)))
        self.audio['volume'] = percent

        def job():  # keep applying until the latest value has been set (holding the stick sends many steps)
            done = None
            while done != self.audio['volume']:
                done = self.audio['volume']
                run(['wpctl', 'set-volume', '-l', '1.5', '@DEFAULT_AUDIO_SINK@', f'{done}%'])
        self.work('volume', job)

    def toggle_mute(self):
        self.audio['muted'] = not self.audio['muted']
        self.work('mute', lambda: run(['wpctl', 'set-mute', '@DEFAULT_AUDIO_SINK@', '1' if self.audio['muted'] else '0']))

    def set_sink(self, name):
        def job():
            code, out = run(['pactl', 'set-default-sink', name])
            if code:
                raise RuntimeError(out)
        self.audio['default'] = name
        self.work('output', job, lambda _: (self.test_sound(), self.load_audio()))

    def cycle_sink(self, step):
        sinks = [s['name'] for s in self.audio['sinks']]
        if len(sinks) > 1:
            i = sinks.index(self.audio['default']) if self.audio['default'] in sinks else 0
            self.set_sink(sinks[(i + step) % len(sinks)])

    def sink_label(self):
        return next((s['label'] for s in self.audio['sinks'] if s['name'] == self.audio['default']),
                    'No sound output' if not self.audio['sinks'] else '…')

    def test_sound(self):
        sound = '/usr/share/sounds/freedesktop/stereo/audio-volume-change.oga'
        if Path(sound).is_file():
            subprocess.Popen(['paplay', sound], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # ----- display -----
    def load_display(self):
        def job():
            code, out = run(['kscreen-doctor', '-j'])
            if code:
                raise RuntimeError('Display settings are unavailable')
            data = json.loads(out[out.index('{'):])
            outputs = []
            for o in data.get('outputs', []):
                if not o.get('connected') or not o.get('enabled'):
                    continue
                modes = {m['id']: m for m in o.get('modes', [])}
                current = modes.get(o.get('currentModeId'), {})
                rows = []
                seen = set()
                for m in o.get('modes', []):
                    size, rate = m.get('size', {}), round(m.get('refreshRate', 0))
                    key = (size.get('width'), size.get('height'), rate)
                    if key in seen or not rate:
                        continue
                    seen.add(key)
                    rows.append({'id': m['id'], 'w': key[0], 'h': key[1], 'hz': rate})
                rows.sort(key=lambda r: (-r['w'] * r['h'], -r['hz']))
                size = current.get('size', {})
                outputs.append({'name': o['name'], 'modes': rows, 'scale': o.get('scale', 1),
                                'current': {'id': current.get('id'), 'w': size.get('width'), 'h': size.get('height'),
                                            'hz': round(current.get('refreshRate', 0))},
                                'vrr': o.get('vrrPolicy'), 'hdr': o.get('hdr')})
            return outputs
        def done(outputs):
            self.display['outputs'] = outputs
        self.work('display', job, done)
        self.load_idle()

    def load_idle(self):
        def done(result):
            self.idle.times, self.idle.level, self.idle.display = result
        self.work('screen settings', self.idle.read, done)

    def set_idle(self, what, seconds):
        changes = self.idle.changes(what, seconds)
        self.idle.times.update(changes)
        self.work('screen settings', lambda: self.idle.apply(changes), lambda _: self.load_idle())

    def set_brightness(self, percent):
        idle = self.idle
        idle.level = max(LOWEST, min(100, percent))

        def job():  # keep applying until the latest value has been set
            done = None
            while done != idle.level:
                done = idle.level
                idle.write_level(done)
        self.work('brightness', job)

    def keep_awake(self, copying, playing):
        """Called every two seconds: no sleep during a download, and none in a game when that is switched on."""
        awake = bool(playing and self.prefs.get('awake_in_games'))
        self.idle.hold('sleep', copying or awake, 'Copying a game' if copying else 'Playing a game')
        self.idle.hold('screen', awake, 'Playing a game')

    def toggle_awake(self):
        self.prefs['awake_in_games'] = not self.prefs.get('awake_in_games')
        self.save_prefs()

    def output(self):
        return self.display['outputs'][0] if self.display['outputs'] else None

    def set_mode(self, mode_id):
        out = self.output()
        if not out:
            return
        previous = out['current']['id']
        name = out['name']
        def job():
            code, text = run(['kscreen-doctor', f'output.{name}.mode.{mode_id}'])
            if code:
                raise RuntimeError(text[-120:])
        def done(_):
            self.load_display()
            if previous and previous != mode_id:
                command = f'output.{name}.mode.{previous}'
                self.revert = [15, lambda: self.work('display-revert', lambda: run(['kscreen-doctor', command]),
                                                     lambda _: self.load_display()), 'display']
                GLib.timeout_add_seconds(1, self.revert_tick)
                self.ui.shell.open_confirm_display()
        self.work('display-mode', job, done)

    def revert_tick(self):
        if not self.revert:
            return False
        self.revert[0] -= 1
        self.ui.area.queue_draw()
        if self.revert[0] <= 0:
            self.undo_display()
            return False
        return True

    def keep_display(self):
        self.revert = None

    def undo_display(self):
        if not self.revert:
            return
        undo, kind = self.revert[1], self.revert[2]
        self.revert = None
        undo()
        self.say('Restored the previous resolution.' if kind == 'display' else 'Restored the previous network settings.')
        self.ui.shell.close_confirm_display()

    def set_scale(self, scale):
        out = self.output()
        if out:
            name = out['name']
            self.work('scale', lambda: run(['kscreen-doctor', f'output.{name}.scale.{scale:g}']),
                      lambda _: self.load_display())

    # ----- network -----
    def load_network(self):
        def job():
            result = {'wifi_device': None, 'wired': [], 'networks': [], 'saved': set(), 'address': ''}
            code, out = run(['nmcli', '-t', '-f', 'DEVICE,TYPE,STATE,CONNECTION', 'device'])
            for line in out.splitlines():
                dev, kind, state, conn = (nm_split(line) + ['', '', '', ''])[:4]
                if kind == 'wifi' and not result['wifi_device']:
                    result['wifi_device'] = dev
                elif kind == 'ethernet':
                    result['wired'].append({'device': dev, 'state': state, 'connection': conn,
                                            **ip_details(dev, conn)})
            _, radio = run(['nmcli', 'radio', 'wifi'])
            result['wifi_on'] = radio.strip() == 'enabled'
            result['wifi'] = {}
            if result['wifi_device']:
                _, out = run(['nmcli', '-t', '-f', 'GENERAL.CONNECTION', 'device', 'show', result['wifi_device']])
                conn = out.split(':', 1)[-1].strip() if ':' in out else ''
                if conn and conn != '--':
                    result['wifi'] = {'connection': conn, 'device': result['wifi_device'],
                                      **ip_details(result['wifi_device'], conn)}
            _, saved = run(['nmcli', '-t', '-f', 'NAME,TYPE', 'connection', 'show'])
            result['saved'] = {nm_split(l)[0] for l in saved.splitlines() if l.endswith('wireless')}
            if result['wifi_device'] and result['wifi_on']:
                _, out = run(['nmcli', '-t', '-f', 'IN-USE,SSID,SIGNAL,SECURITY', 'device', 'wifi', 'list',
                              '--rescan', 'auto'], timeout=30)
                best = {}
                for line in out.splitlines():
                    use, ssid, signal, security = (nm_split(line) + ['', '', '', ''])[:4]
                    if not ssid:
                        continue
                    row = {'ssid': ssid, 'signal': int(signal or 0), 'secure': bool(security.strip('- ')),
                           'active': use == '*'}
                    if ssid not in best or row['active'] or row['signal'] > best[ssid]['signal']:
                        best[ssid] = row
                result['networks'] = sorted(best.values(), key=lambda r: (not r['active'], -r['signal']))
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.connect(('10.255.255.255', 1))
                result['address'] = s.getsockname()[0]
                s.close()
            except OSError:
                pass
            return result
        def done(result):
            self.network.update(result)
        self.work('network', job, done)

    def toggle_wifi(self):
        on = not self.network['wifi_on']
        self.network['wifi_on'] = on
        self.work('wifi', lambda: run(['nmcli', 'radio', 'wifi', 'on' if on else 'off']),
                  lambda _: GLib.timeout_add_seconds(3, lambda: self.load_network() and False))

    def connect_wifi(self, ssid, password=None):
        def job():
            if ssid in self.network['saved'] and password is None:
                return run(['nmcli', 'connection', 'up', 'id', ssid], timeout=60)
            argv = ['nmcli', 'device', 'wifi', 'connect', ssid]
            if password:
                argv += ['password', password]
            return run(argv, timeout=60)
        def done(result):
            code, text = result
            self.say(f'Connected to {ssid}.' if code == 0 else f'Could not connect to {ssid}: ' + text.splitlines()[-1][:120])
            self.load_network()
        self.say(f'Connecting to {ssid}…', 0)
        self.work('wifi-connect', job, done)

    def disconnect_wifi(self):
        dev = self.network['wifi_device']
        if dev:
            self.work('wifi-connect', lambda: run(['nmcli', 'device', 'disconnect', dev]), lambda _: self.load_network())

    def forget_wifi(self, ssid):
        self.work('wifi-connect', lambda: run(['nmcli', 'connection', 'delete', 'id', ssid]),
                  lambda _: (self.say('Forgot ' + ssid + '.'), self.load_network()))

    # ----- bluetooth -----
    def bt(self, *args, timeout=15):
        return run(['bluetoothctl', *args], timeout=timeout)

    def load_bluetooth(self):
        def job():
            if not any(Path('/sys/class/bluetooth').glob('hci*')):
                return {'present': False, 'powered': False, 'devices': []}
            code, show = self.bt('--timeout', '4', 'show', timeout=8)
            if code or 'No default controller' in show or 'Controller' not in show:
                return {'present': False, 'powered': False, 'devices': []}
            powered = 'Powered: yes' in show
            devices = {}
            for flag in ('Paired', 'Connected', None):
                _, out = self.bt('devices', *( [flag] if flag else []))
                for line in out.splitlines():
                    m = re.match(r'Device ([0-9A-F:]{17}) (.*)', line.strip())
                    if m:
                        row = devices.setdefault(m.group(1), {'mac': m.group(1), 'name': m.group(2),
                                                              'paired': False, 'connected': False})
                        if flag:
                            row[flag.lower()] = True
            rows = sorted(devices.values(), key=lambda d: (not d['connected'], not d['paired'], d['name'].casefold()))
            return {'present': True, 'powered': powered, 'devices': rows}
        def done(result):
            self.bluetooth.update(result)
        self.work('bluetooth', job, done)

    def toggle_bluetooth(self):
        on = not self.bluetooth['powered']
        self.bluetooth['powered'] = on
        self.work('bt-power', lambda: self.bt('power', 'on' if on else 'off'), lambda _: self.load_bluetooth())

    def scan_bluetooth(self):
        if self.bluetooth['scanning']:
            return
        self.bluetooth['scanning'] = True
        self.say('Searching for Bluetooth devices for 20 seconds… Put your device in pairing mode.', 20)
        def done(_):
            self.bluetooth['scanning'] = False
            self.load_bluetooth()
        self.work('bt-scan', lambda: self.bt('--timeout', '20', 'scan', 'on', timeout=30), done)

    def pair_bluetooth(self, device):
        mac, name = device['mac'], device['name']
        def job():
            if not device['paired']:
                code, out = self.bt('--timeout', '25', 'pair', mac, timeout=35)
                if code and 'AlreadyExists' not in out:
                    return code, out
                self.bt('trust', mac)
            return self.bt('--timeout', '20', 'connect', mac, timeout=30)
        def done(result):
            code, out = result
            self.say(f'Connected {name}.' if code == 0 else f'Could not connect {name}: ' + (out.splitlines() or [''])[-1][:120])
            self.load_bluetooth()
        self.say(f'Connecting {name}…', 0)
        self.work('bt-pair', job, done)

    def pair_ps5(self):
        """Find a PS5 controller in pairing mode and connect it: one step instead of search, pick and pair.

        Only a device heard from now counts (it has a signal strength), so that one paired earlier and switched off is
        left alone."""
        if self.pairing:
            return
        self.pairing = 'search'
        self.pair_result = ''

        def job():
            self.bt('power', 'on')
            scan = subprocess.Popen(['bluetoothctl', '--timeout', '60', 'scan', 'on'], stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
            refused = set()
            try:
                until = time.monotonic() + 58
                while time.monotonic() < until and self.pairing:
                    time.sleep(1)
                    for line in self.bt('devices')[1].splitlines():
                        m = re.match(r'Device ([0-9A-F:]{17}) (.*)', line.strip())
                        if not m or not re.search(r'DualSense|PS5|^Wireless Controller$', m.group(2)):
                            continue
                        mac = m.group(1)
                        info = self.bt('info', mac)[1]
                        if 'RSSI:' not in info or 'Connected: yes' in info or mac in refused:
                            continue
                        self.pairing = 'connect'
                        if 'Paired: yes' in info:  # the controller has forgotten us: it was paired elsewhere since
                            self.bt('remove', mac)
                            self.pairing = 'search'
                            continue
                        code, out = self.bt('--agent', 'NoInputNoOutput', '--timeout', '25', 'pair', mac, timeout=35)
                        self.bt('trust', mac)
                        code, out = self.bt('--timeout', '20', 'connect', mac, timeout=30)
                        if 'Connected: yes' in self.bt('info', mac)[1]:
                            return True, m.group(2)
                        refused.add(mac)
                        self.pairing = 'search'
                        last = (out.strip().splitlines() or [''])[-1][:100]
                        self.pair_result = 'Found it, but it would not connect. ' + last
                        refused.clear() if len(refused) > 3 else None
                return False, self.pair_result or 'No controller in pairing mode was found.'
            finally:
                scan.terminate()
                scan.wait(5)

        def done(result):
            stopped = not self.pairing
            self.pairing = ''
            ok, text = result
            self.pair_result = f'Connected {text}.' if ok else '' if stopped else text
            if self.pair_result:
                self.say(self.pair_result)
            self.load_bluetooth()
        if not self.work('bt-pair-ps5', job, done):
            self.pairing = ''

    def stop_pairing(self):
        self.pairing = ''

    def disconnect_bluetooth(self, device):
        self.work('bt-pair', lambda: self.bt('disconnect', device['mac']), lambda _: self.load_bluetooth())

    def forget_bluetooth(self, device):
        self.work('bt-pair', lambda: self.bt('remove', device['mac']),
                  lambda _: (self.say('Forgot ' + device['name'] + '.'), self.load_bluetooth()))

    # ----- performance overlay (MangoHud) -----
    def mango_config(self):
        level, fps = self.prefs.get('overlay', 0), self.prefs.get('fps', 0)
        lines = ['# Written by Omnix. Changes apply live in games started with the overlay.',
                 'position=top-left', 'background_alpha=0.45', 'round_corners=8', 'font_size=22',
                 'toggle_hud=Shift_R+F12']
        if fps:
            lines.append(f'fps_limit={fps}')
        if level == 0:
            lines.append('no_display')
        elif level == 1:
            lines += ['fps_only', 'fps']
        elif level == 2:
            lines += ['horizontal', 'hud_compact', 'fps', 'frametime=0', 'gpu_stats', 'cpu_stats', 'ram']
        elif level == 3:
            lines += ['fps', 'frame_timing', 'gpu_stats', 'gpu_temp', 'gpu_core_clock', 'cpu_stats', 'cpu_temp',
                      'ram', 'vram']
        else:
            lines += ['full', 'no_small_font']
        return '\n'.join(lines) + '\n'

    def set_perf(self, key, value):
        self.prefs[key] = value
        self.save_prefs()
        self.write_mango()

    def write_mango(self):
        try:
            MANGO.parent.mkdir(parents=True, exist_ok=True)
            tmp = MANGO.with_suffix('.tmp')
            tmp.write_text(self.mango_config())
            tmp.replace(MANGO)
        except OSError as error:
            self.say('Could not save the overlay settings: ' + str(error))

    def game_wrapper(self):
        """(prefix argv, env) to start a game with the overlay/frame limiter, or ([], {}) when both are off."""
        if not (self.prefs.get('overlay') or self.prefs.get('fps')) or not shutil.which('mangohud'):
            return [], {}
        if not MANGO.is_file():
            self.set_perf('overlay', self.prefs.get('overlay', 0))
        return ['mangohud'], {'MANGOHUD_CONFIGFILE': str(MANGO)}

    def overlay_label(self):
        return OVERLAY[self.prefs.get('overlay', 0)]

    def fps_label(self):
        fps = self.prefs.get('fps', 0)
        return f'{fps} FPS' if fps else 'No limit'

    def sample_perf(self):
        """Live readings for Quick Access (cheap sysfs reads)."""
        perf = {}
        drm = next(Path('/sys/class/drm').glob('card*/device/gpu_busy_percent'), None)
        if drm:
            dev = drm.parent
            busy = read(drm)
            if busy.isdigit():
                perf['gpu'] = busy + ' %'
            hw = next(dev.glob('hwmon/hwmon*'), None)
            if hw:
                t = read(hw/'temp1_input')
                if t.isdigit():
                    perf['gpu_temp'] = f'{int(t) // 1000} °C'
                p = read(hw/'power1_average') or read(hw/'power1_input')
                if p.isdigit() and int(p):
                    perf['power'] = f'{int(p) / 1e6:.0f} W'
                f = read(hw/'freq1_input')
                if f.isdigit():
                    perf['gpu_clock'] = f'{int(f) // 1000000} MHz'
        try:
            mem = dict(line.split(':', 1) for line in Path('/proc/meminfo').read_text().splitlines())
            total = int(mem['MemTotal'].split()[0])
            # graphics memory the driver keeps for reuse: given back on demand, yet MemAvailable leaves it out
            avail = min(total, int(mem['MemAvailable'].split()[0]) + int(mem.get('GPUReclaim', '0').split()[0]))
            perf['ram'] = f'{(total - avail) / 1048576:.1f} / {total / 1048576:.1f} GiB'
        except (OSError, KeyError, ValueError):
            pass
        for hw in Path('/sys/class/hwmon').glob('hwmon*'):
            if read(hw/'name') in ('k10temp', 'zenpower'):
                t = read(hw/'temp1_input')
                if t:
                    perf['cpu_temp'] = f'{int(t) // 1000} °C'
        # every core has its own speed and the fastest one is nearly always at its top: the average is what moves
        cores = [int(v) for v in (read(p) for p in Path('/sys/devices/system/cpu').glob('cpu[0-9]*/cpufreq/scaling_cur_freq'))
                 if v.isdigit()]
        if cores:
            perf['cpu_clock'] = f'{sum(cores) / len(cores) / 1000:.0f} MHz'
        try:
            load = os.getloadavg()[0]
            perf['load'] = f'{load:.1f}'
        except OSError:
            pass
        self.perf = perf
        return perf

    # ----- updates -----
    def load_updates(self, then=None):
        """then: called when it is known, also when a reading was under way already."""
        if then:
            self.after_updates.append(then)

        def job():
            code, out = run(['rpm-ostree', 'status', '--json'], timeout=30)
            version = staged = ''
            data = {}
            if code == 0:
                data = json.loads(out)
                for d in data.get('deployments', []):
                    if d.get('booted'):
                        version = d.get('version', '')
                    elif d.get('staged'):
                        staged = d.get('version', '')
            _, active = run(['systemctl', 'is-active', 'uupd.service'])
            return version, staged, active.strip() in ('active', 'activating'), units.check(data.get('deployments', []))
        def done(result):
            self.update['version'], self.update['staged'], self.update['running'], self.update['units'] = result
            waiting, self.after_updates = self.after_updates, []
            for go in waiting:
                go()
            if self.update['running']:
                GLib.timeout_add_seconds(5, lambda: self.load_updates() and False)
        self.work('updates', job, done)

    def check_updates(self):
        def job():
            return run(['rpm-ostree', 'upgrade', '--check'], timeout=180)
        def done(result):
            code, out = result
            if code == 0 and 'AvailableUpdate' in out:
                m = re.search(r'Version:\s*(\S+)', out)
                self.update['check'] = 'Update available' + (': ' + m.group(1) if m else '')
            elif code in (0, 77):
                self.update['check'] = 'The system is up to date'
            else:
                self.update['check'] = 'Could not check: ' + (out.splitlines() or [''])[-1][:100]
        self.update['check'] = 'Checking…'
        self.work('update-check', job, done)

    def install_updates(self):
        def job():
            return run(['systemctl', 'start', '--no-block', 'uupd.service'])
        def done(result):
            code, out = result
            if code:
                self.say('Could not start the update: ' + out[-120:])
            else:
                self.update['running'] = True
                self.say('Updating the system, apps and drivers in the background. Restart when it finishes.', 8)
                GLib.timeout_add_seconds(5, lambda: self.load_updates() and False)
        self.work('update-run', job, done)

    # ----- system info -----
    def hostname(self):
        return socket.gethostname()

    def set_hostname(self, text):
        """Bazzite's own helper (made for Steam's Settings) changes the name without a password."""
        name = re.sub(r'-{2,}', '-', re.sub(r'[^A-Za-z0-9]+', '-', text)).strip('-')[:63].strip('-')
        if not name:
            self.say('A name needs at least one letter or number.')
            return
        if name == self.hostname():
            return
        helper = '/usr/bin/steamos-polkit-helpers/steamos-set-hostname'

        def done(result):
            code, out = result
            self.say(f'This console is now called {name}.' if code == 0 else
                     'Could not change the name: ' + (out.splitlines()[-1] if out else 'no answer'))
        self.work('name', lambda: run(['pkexec', '--disable-internal-agent', helper, name]), done)

    def load_info(self):
        def job():
            rows = []
            os_release = dict(re.findall(r'^(\w+)="?([^"\n]*)"?$', read('/etc/os-release'), re.M))
            rows.append(('System', os_release.get('PRETTY_NAME', 'Linux')))
            rows.append(('Kernel', os.uname().release))
            cpu = re.search(r'model name\s*:\s*(.*)', read('/proc/cpuinfo'))
            rows.append(('Processor', f'{cpu.group(1) if cpu else "Unknown"} · {os.cpu_count()} threads'))
            code, out = run(['vulkaninfo', '--summary'], timeout=20)
            gpu = re.search(r'deviceName\s*=\s*(.*AMD.*)', out) or re.search(r'deviceName\s*=\s*(.*)', out)
            driver = re.search(r'driverInfo\s*=\s*(.*)', out)
            if gpu:
                rows.append(('Graphics', gpu.group(1).strip() + (f' · {driver.group(1).strip()}' if driver else '')))
            try:
                mem = int(read('/proc/meminfo').split()[1]) * 1024
                rows.append(('Memory', f'{mem / 2**30:.1f} GiB shared with graphics'))
            except (IndexError, ValueError):
                pass
            st = os.statvfs(str(Path.home()))
            rows.append(('Storage', f'{st.f_bavail * st.f_frsize / 2**30:.0f} GiB free of {st.f_blocks * st.f_frsize / 2**30:.0f} GiB'))
            up = float(read('/proc/uptime', '0').split()[0])
            rows.append(('Running for', f'{int(up // 3600)} h {int(up % 3600 // 60)} min'))
            _, tz = run(['timedatectl', 'show', '-p', 'Timezone', '--value'])
            rows.append(('Time zone', tz or 'Unknown'))
            return rows
        def done(rows):
            self.info = rows
        self.work('info', job, done)

    # ----- date and time (timedatectl; a polkit rule lets the console user change these without a password) -----
    def load_time(self):
        def job():
            _, out = run(['timedatectl', 'show'])
            values = dict(line.split('=', 1) for line in out.splitlines() if '=' in line)
            return {'zone': values.get('Timezone', 'UTC'), 'ntp': values.get('NTP') == 'yes',
                    'synced': values.get('NTPSynchronized') == 'yes'}

        def done(result):
            self.time = result
        self.work('time', job, done)

    def zones(self):
        if not self.zone_list:
            _, out = run(['timedatectl', 'list-timezones'])
            self.zone_list = [z for z in out.split() if z]
        return self.zone_list

    def timedate(self, argv, ok):
        def job():
            return run(['timedatectl', *argv])

        def done(result):
            code, out = result
            self.say(ok if code == 0 else 'Could not change the time: ' + (out.splitlines() or ['error'])[-1])
            self.load_time()
        self.work('time-set', job, done)

    def set_timezone(self, zone):
        self.time['zone'] = zone
        self.timedate(['set-timezone', zone], 'Time zone: ' + zone.replace('_', ' '))

    def set_ntp(self, on):
        self.time['ntp'] = on
        self.timedate(['set-ntp', 'true' if on else 'false'],
                      'The time is set automatically.' if on else 'Automatic time is off. You can set the time yourself.')

    def sync_time(self):
        def job():
            run(['timedatectl', 'set-ntp', 'false'])
            return run(['timedatectl', 'set-ntp', 'true'])

        def done(result):
            self.say('Syncing with internet time…' if result[0] == 0 else 'Could not sync: ' + result[1])
            GLib.timeout_add_seconds(3, lambda: self.load_time() and False)
        self.work('time-set', job, done)

    def set_time(self, stamp):
        self.timedate(['set-time', stamp], 'The time is set.')

    # ----- storage -----
    def load_storage(self):
        def job():
            st = os.statvfs(str(Path.home()))
            total, free = st.f_blocks * st.f_frsize, st.f_bavail * st.f_frsize
            return {'total': total, 'free': free, 'used': total - free}

        def done(result):
            self.storage = result
        self.work('storage', job, done)

    # ----- IPv4 settings (DHCP or static) for a NetworkManager connection -----
    def set_ipv4(self, connection, method, address='', gateway='', dns=()):
        """Apply DHCP ('auto') or a static address ('manual'); the old settings come back unless kept in 20 s."""
        def snapshot():
            _, out = run(['nmcli', '-t', '-f', 'ipv4.method,ipv4.addresses,ipv4.gateway,ipv4.dns', 'connection',
                          'show', connection])
            values = dict(line.partition(':')[::2] for line in out.splitlines())
            return [values.get('ipv4.method') or 'auto', values.get('ipv4.addresses', ''),
                    values.get('ipv4.gateway', ''), values.get('ipv4.dns', '').replace(';', ',')]

        def apply(method, address, gateway, dns):
            argv = ['nmcli', 'connection', 'modify', connection, 'ipv4.method', method]
            if method == 'manual':
                argv += ['ipv4.addresses', address, 'ipv4.gateway', gateway, 'ipv4.dns', dns,
                         'ipv4.ignore-auto-dns', 'yes']
            else:
                argv += ['ipv4.addresses', '', 'ipv4.gateway', '', 'ipv4.dns', dns, 'ipv4.ignore-auto-dns',
                         'yes' if dns else 'no']
            code, text = run(argv)
            if code:
                raise RuntimeError(text.splitlines()[-1] if text else 'nmcli failed')
            code, text = run(['nmcli', 'connection', 'up', connection], timeout=45)
            if code:
                raise RuntimeError(text.splitlines()[-1] if text else 'Could not reconnect')

        def job():
            before = snapshot()
            apply(method, address, gateway, ','.join(dns))
            return before

        def done(before):
            self.load_network()

            def undo():
                self.work('ipv4', lambda: apply(*before), lambda _: self.load_network())
            self.revert = [20, undo, 'network']
            GLib.timeout_add_seconds(1, self.revert_tick)
            self.ui.shell.open_confirm_display()
        self.say('Applying network settings…', 0)
        self.work('ipv4', job, done)

    def rescan_wifi(self):
        dev = self.network['wifi_device']
        if dev:
            self.work('wifi-scan', lambda: run(['nmcli', 'device', 'wifi', 'rescan'], timeout=20),
                      lambda _: self.load_network())
