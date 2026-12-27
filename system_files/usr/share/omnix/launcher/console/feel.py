"""Physical feedback: controller vibration and interface sounds for every move, select, edge and launch.

Vibration uses the active pad's force-feedback motors (any controller with FF_RUMBLE); sounds are small tones
from sounds.py, played through PipeWire."""
import subprocess
import threading
import time
from pathlib import Path

from gi.repository import GLib
import bitdo
import sounds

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


class Feel:
    def __init__(self, prefs):
        self.prefs = prefs          # SystemSettings.prefs: 'haptics' and 'sounds'
        self.dev = None
        self.path = None
        self.last = {}
        self.made, self.playing, self.turn = set(), {}, 0
        self.strength = lambda path: 1  # how strong this one controller shakes, next to the setting for all
        self.speaker = None  # 'DualSense': play on that controller's own speaker
        self.sinks = (0, None)
        GLib.idle_add(lambda: [self.prepare(n) for n in {self.chosen(e) for e in sounds.EVENTS}] and False)

    # ----- sounds -----
    @property
    def volume(self):
        """0 to 100. Until December 2026 there were only three steps."""
        return self.prefs.get('sound_volume', {'Quiet': 35, 'Normal': 65, 'Loud': 100}.get(self.prefs.get('sounds'), 35))

    @property
    def sounds_on(self):
        return self.prefs.get('sounds') != 'Off'

    def chosen(self, event):
        """The set that an event sounds from; '' for none."""
        one = (self.prefs.get('sound_events') or {}).get(event)
        return '' if one == 'Off' else one or self.prefs.get('sound_set', sounds.STANDARD)

    def prepare(self, name):
        """Make the files of a set in the background: some take a second."""
        if name not in sounds.SETS or name in self.made:
            return
        self.made.add(name)

        def make():
            try:
                for event in sounds.EVENTS:
                    sounds.file(name, event)
            except OSError:
                self.made.discard(name)
        threading.Thread(target=make, name='sounds', daemon=True).start()

    def sound(self, event, name=None):
        """name: from this set, to try it out, also when the sounds are off."""
        if name is None and not self.sounds_on:
            return
        name = self.chosen(event) if name is None else name
        if not name or not self.volume:
            return
        self.prepare(name)
        path = sounds.CACHE / name / (event + '.wav') if name in sounds.SETS else sounds.own_file(name, event)
        if not path or not path.exists():
            return
        before = self.playing.pop(event, None)
        if before and before.poll() is None:  # somebody's own file may be long
            before.terminate()
        try:
            target = ['--target', self.sink()] if self.speaker and self.sink() else []
            # Heard loudness is far from linear: half the slider should sound half as loud
            self.playing[event] = subprocess.Popen(['pw-play', *target, '--volume', f'{(self.volume / 100) ** 1.6:.3f}', str(path)],
                                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass

    def demo(self, name, events=('move', 'select', 'back')):
        """Let a set be heard: one sound after the other. The last call counts."""
        self.prepare(name)
        self.turn += 1

        def play(event, turn):
            if turn == self.turn:
                self.sound(event, name)
            return False
        for i, event in enumerate(events):
            GLib.timeout_add(120 + 330 * i, play, event, self.turn)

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
        if bitdo.is_bluetooth(path):
            try:
                self.dev = bitdo.Motors(path)
            except OSError:
                pass
            return
        if '+' in path:  # both Joy-Cons of a pair
            try:
                from vibration import Halves
                self.dev = Halves(path)
            except OSError:
                pass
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
        level = LEVELS.get(self.prefs.get('haptics', 'Medium'), 0) * self.strength(self.path) if scale is None else scale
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
        if isinstance(dev, bitdo.Motors) or hasattr(dev, 'parts'):
            try:
                dev.set(strong, weak)
                self.beat = getattr(self, 'beat', 0) + 1
                GLib.timeout_add(ms, self.still, dev, self.beat)
            except OSError:
                self.close()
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

    def still(self, dev, beat):
        """The end of a pulse, unless another one has started since."""
        if beat == self.beat and dev.fd is not None:
            try:
                dev.set(0, 0)
            except OSError:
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
    """How the controller at /dev/input/eventN is connected, and its battery level when the driver reports one.
    A Switch controller says it through nintendo.py, both halves of a pair together."""
    import nintendo
    if path and nintendo.kind(path):
        parts = nintendo.halves(path)
        found = [one_link(p) for p in parts]
        info = dict(found[0])
        if len({f['link'] for f in found}) > 1:
            info['link'] = 'Connected'
        if len(parts) > 1:
            info['name'] = nintendo.PAIR_NAME
        info['battery'], info['charging'] = nintendo.battery(path)
        return info
    return one_link(path)


def one_link(path):
    info = {'link': 'Not Connected', 'battery': None, 'driver': '', 'name': ''}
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
