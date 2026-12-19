"""Physical feedback: controller vibration and interface sounds for every move, select, edge and launch.

Vibration uses the active pad's force-feedback motors (any controller with FF_RUMBLE); sounds are small tones
synthesized once into ~/.cache/omnix/sounds and played through PipeWire."""
import math
import struct
import subprocess
import time
import wave
from pathlib import Path

from gi.repository import GLib

SOUNDS = Path.home()/'.cache/omnix/sounds'
RATE = 44100
# (strong motor, weak motor, milliseconds, start delay ms) per pulse
PATTERNS = {
    'move': [(0, 0x3400, 32, 0)],
    'edge': [(0x5200, 0x2000, 55, 0)],
    'select': [(0x4c00, 0x4c00, 48, 0)],
    'back': [(0, 0x4400, 38, 0)],
    'toggle': [(0x3000, 0x3000, 30, 0), (0x3000, 0x3000, 30, 80)],
    'launch': [(0x2800, 0x5000, 90, 0), (0x6000, 0x8000, 140, 110), (0xa000, 0xa000, 220, 280)],
    'hello': [(0, 0x6000, 60, 0), (0x5000, 0x5000, 60, 130), (0x9000, 0x7000, 110, 260)],
    'capture': [(0x7000, 0x5000, 50, 0), (0x7000, 0x5000, 50, 120)],
    'error': [(0x8000, 0, 70, 0), (0x8000, 0, 70, 140)],
}
LEVELS = {'Off': 0, 'Light': .55, 'Medium': 1.0, 'Strong': 1.6}
SOUND_LEVELS = {'Off': 0, 'Quiet': .35, 'Normal': .65, 'Loud': 1.0}


def tone(path, parts):
    """parts: [(freq start, freq end, ms, gain)] rendered back to back with soft attack and decay."""
    frames = bytearray()
    for f0, f1, ms, gain in parts:
        n = int(RATE * ms / 1000)
        phase = 0.0
        for i in range(n):
            t = i / n
            f = f0 + (f1 - f0) * t
            phase += 2 * math.pi * f / RATE
            env = min(1, i / (RATE * .004)) * (1 - t) ** 2.2
            v = (math.sin(phase) + .18 * math.sin(2 * phase)) * env * gain
            frames += struct.pack('<h', int(max(-1, min(1, v)) * 30000))
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(bytes(frames))


SOUND_DEFS = {
    'move': [(1900, 1750, 28, .35)],
    'edge': [(260, 180, 70, .55)],
    'select': [(880, 880, 45, .45), (1320, 1320, 70, .45)],
    'back': [(1100, 1100, 40, .4), (740, 740, 60, .4)],
    'toggle': [(1400, 1600, 40, .4)],
    'launch': [(523, 523, 90, .4), (659, 659, 90, .4), (784, 784, 90, .4), (1047, 1047, 260, .5)],
    'hello': [(660, 990, 120, .4), (1320, 1320, 160, .4)],
    'capture': [(2400, 1800, 30, .5), (1600, 1200, 60, .4)],
    'error': [(330, 300, 90, .5), (250, 230, 120, .5)],
}


class Feel:
    def __init__(self, prefs):
        self.prefs = prefs          # SystemSettings.prefs: 'haptics' and 'sounds'
        self.dev = None
        self.path = None
        self.last = {}
        self.ready = False
        self.speaker = None  # 'DualSense': play on that controller's own speaker
        self.sinks = (0, None)
        GLib.idle_add(self.build_sounds)

    # ----- sounds -----
    def build_sounds(self):
        try:
            SOUNDS.mkdir(parents=True, exist_ok=True)
            for name, parts in SOUND_DEFS.items():
                f = SOUNDS/(name + '.wav')
                if not f.exists():
                    tone(f, parts)
            self.ready = True
        except OSError:
            pass
        return False

    def sound(self, name):
        level = SOUND_LEVELS.get(self.prefs.get('sounds', 'Quiet'), 0)
        if not level or not self.ready:
            return
        try:
            target = ['--target', self.sink()] if self.speaker and self.sink() else []
            subprocess.Popen(['pw-play', *target, '--volume', f'{level:.2f}', str(SOUNDS/(name + '.wav'))],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass

    def sink(self):
        """The controller's speaker in PipeWire (there is one on a USB cable only), looked up now and then."""
        at, name = self.sinks
        if time.monotonic() - at > 5:
            try:
                out = subprocess.run(['pactl', 'list', 'short', 'sinks'], capture_output=True, text=True, timeout=1).stdout
            except (OSError, subprocess.TimeoutExpired):
                out = ''
            name = next((line.split('\t')[1] for line in out.splitlines() if 'DualSense' in line and '\t' in line), None)
            self.sinks = time.monotonic(), name
        return name

    # ----- vibration -----
    def bind(self, path):
        """Use this controller's motors (called when the active controller changes)."""
        if path == self.path:
            return
        self.close()
        self.path = path
        if not path:
            return
        try:
            from evdev import InputDevice, ecodes as E
            dev = InputDevice(path)
            if E.FF_RUMBLE in dev.capabilities().get(E.EV_FF, []):
                self.dev = dev
            else:
                dev.close()
        except (OSError, SystemError):
            self.dev = None

    def identify(self, path):
        """Buzz one particular controller (to tell identical pads apart), then go back to the active one."""
        original = self.path
        self.bind(path)
        if not self.dev:
            self.bind(original)
            return False
        self.rumble('hello', scale=LEVELS['Strong'])
        GLib.timeout_add(1500, lambda: self.bind(original) and False)
        return True

    def close(self):
        if self.dev:
            try:
                self.dev.close()
            except OSError:
                pass
        self.dev = None
        self.path = None

    def rumble(self, name, scale=None):
        level = LEVELS.get(self.prefs.get('haptics', 'Medium'), 0) if scale is None else scale
        if not level or not self.dev:
            return
        for strong, weak, ms, delay in PATTERNS[name]:
            pulse = (min(0xffff, int(strong * level)), min(0xffff, int(weak * level)), ms)
            if delay:
                GLib.timeout_add(delay, lambda p=pulse: self.pulse(*p) and False)
            else:
                self.pulse(*pulse)

    def pulse(self, strong, weak, ms):
        from evdev import ecodes as E, ff
        dev = self.dev
        if not dev:
            return False
        try:
            effect = ff.Effect(E.FF_RUMBLE, -1, 0, ff.Trigger(0, 0), ff.Replay(ms, 0),
                               ff.EffectType(ff_rumble_effect=ff.Rumble(strong_magnitude=strong, weak_magnitude=weak)))
            eid = dev.upload_effect(effect)
            dev.write(E.EV_FF, eid, 1)
            GLib.timeout_add(ms + 60, lambda: self.erase(dev, eid))
        except (OSError, SystemError):
            self.close()
        return False

    @staticmethod
    def erase(dev, eid):
        try:
            dev.erase_effect(eid)
        except (OSError, SystemError):
            pass
        return False

    # ----- both -----
    def __call__(self, name, sound=True, rumble=True, gap=.045):
        now = time.monotonic()
        if now - self.last.get(name, 0) < (gap if name != 'edge' else .35):
            return
        self.last[name] = now
        if rumble:
            self.rumble(name)
        if sound:
            self.sound(name)


def link(path):
    """How the controller at /dev/input/eventN is connected, and its battery level when the driver reports one."""
    info = {'link': 'Not connected', 'battery': None, 'driver': '', 'name': ''}
    if not path:
        return info
    node = Path('/sys/class/input')/Path(path).name/'device'
    try:
        bus = (node/'id/bustype').read_text().strip()
        info['name'] = (node/'name').read_text().strip()
    except OSError:
        return info
    try:
        info['driver'] = Path(os_path_real(node/'device'/'driver')).name
    except OSError:
        pass
    if bus == '0005':
        info['link'] = 'Bluetooth'
    elif bus == '0003':
        info['link'] = '2.4 GHz wireless' if 'wireless' in info['name'].casefold() or 'receiver' in \
            info['name'].casefold() else 'USB cable'
    else:
        info['link'] = 'Connected'
    root = os_path_real(node/'device')
    for ps in Path('/sys/class/power_supply').glob('*'):
        try:
            target = os_path_real(ps/'device')
            if target and (target.startswith(root) or root.startswith(target)) and (ps/'capacity').exists():
                info['battery'] = int((ps/'capacity').read_text().strip())
                status = (ps/'status').read_text().strip()
                info['charging'] = status == 'Charging'
        except (OSError, ValueError):
            continue
    return info


def os_path_real(p):
    import os
    return os.path.realpath(str(p))
