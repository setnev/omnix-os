"""PlayStation 5 DualSense and DualSense Edge, over Bluetooth or a USB cable.

The kernel's hid-playstation driver gives buttons, sticks, vibration and the battery, and SDL reads those like any other
pad. This module adds the rest by talking to the same controller through /dev/hidraw next to the driver: touchpad,
motion, the mute button, the Edge's back buttons, light bar, player lights, adaptive triggers and the speaker's volume.

The report layout was learned from open source: Linux hid-playstation, SDL, and dualsensectl (github.com/nowrep)."""
import atexit
import fcntl
import math
import os
import re
import struct
import subprocess
import threading
import time
import zlib
from pathlib import Path

SONY = 0x054c
MODELS = {0x0ce6: 'DualSense', 0x0df2: 'DualSense Edge'}

# Buttons beyond the standard ones, numbered after gamepad.py's 0-18
TOUCH, MUTE, FN1, FN2 = 19, 20, 21, 22
TOUCH_W, TOUCH_H = 1920, 1080

# ----- what can be set, and what it is called -----
LIGHTS = ('Controller colour', 'Battery level', 'Blue', 'Red', 'Green', 'Yellow', 'Purple', 'Orange', 'Pink', 'Teal',
          'White', 'Off')
# As light, not as a swatch on the TV: an LED needs purer colours than a screen
LED = {'Blue': (0, 40, 255), 'Red': (255, 0, 0), 'Green': (0, 255, 20), 'Yellow': (255, 150, 0), 'Purple': (120, 0, 255),
       'Orange': (255, 60, 0), 'Pink': (255, 20, 110), 'Teal': (0, 220, 160), 'White': (255, 220, 190), 'Black': (12, 12, 14)}
BRIGHTNESS = {'Low': .15, 'Medium': .45, 'High': 1.0}
LED_DIM = {'Low': 2, 'Medium': 1, 'High': 0}
PLAYER_LIGHTS = ('Player number', '1', '2', '3', '4', '5', 'Off')
PLAYERS = {0: 0, 1: 0b00100, 2: 0b01010, 3: 0b10101, 4: 0b11011, 5: 0b11111}
IDLE = {'Never': 0, '10 minutes': 10, '20 minutes': 20, '30 minutes': 30, '1 hour': 60}
VOLUMES = {f'{v} %': v / 100 for v in range(0, 101, 10)}
DEFAULTS = {'light': 'Controller colour', 'brightness': 'Medium', 'players': 'Player number', 'l2': 'Off', 'r2': 'Off',
            'touch': 'On', 'press': 'Select', 'mute': 'Microphone', 'fn1': 'Nothing', 'fn2': 'Nothing', 'idle': 'Never', 'motion': 'On', 'shake': 'As chosen',
            'volume': '70 %', 'speaker': 'TV', 'shell': 'White'}


def zones(start, stop):
    return struct.pack('<H', 1 << start | 1 << stop)


def spread(strengths):
    """Ten travel zones with a strength of 0-8 each, packed the way the trigger motors want them."""
    active = force = 0
    for i, s in enumerate(strengths):
        if s:
            active |= 1 << i
            force |= (s - 1 & 7) << 3 * i
    return struct.pack('<HI', active, force)


def effect(mode, params=b''):
    return bytes([mode]) + params.ljust(10, b'\0')


# name -> the 11 bytes for one trigger: mode, then parameters
TRIGGERS = {
    'Off': effect(0x05),
    'Light': effect(0x21, spread([2] * 10)),
    'Firm': effect(0x21, spread([5] * 10)),
    'Heavy': effect(0x21, spread([8] * 10)),
    'Half pull': effect(0x21, spread([0] * 4 + [8] * 6)),
    'Click': effect(0x25, zones(2, 5) + bytes([7])),
    'Bow': effect(0x22, zones(1, 6) + bytes([5 | 7 << 3])),
    'Automatic': effect(0x26, spread([0] * 2 + [6] * 8) + bytes([0, 0, 12])),
    'Engine': effect(0x26, spread([2, 2, 3, 3, 4, 4, 5, 5, 6, 6]) + bytes([0, 0, 35])),
}

# ----- reports -----
USB, BT = 0x03, 0x05
# Serialize the feedback worker with a firmware transfer. Never wait on the GTK or input thread.
firmware_lock = threading.Lock()
COMMON = 47
F0 = {'r2': 0x04, 'l2': 0x08, 'headphones': 0x10, 'speaker': 0x20, 'route': 0x80}
F1 = {'mic': 0x01, 'light': 0x04, 'players': 0x10}
F2 = {'dim': 0x01, 'setup': 0x02}


def crc(seed, data):
    return zlib.crc32(data, zlib.crc32(bytes([seed])))


def common(fields):
    """The shared 47 bytes of an output report. Only what `fields` names is marked valid, so that the rest (the driver's
    vibration above all) stays as it is."""
    b = bytearray(COMMON)
    for key, value in fields.items():
        if key == 'r2':
            b[0] |= F0[key]
            b[10:21] = value
        elif key == 'l2':
            b[0] |= F0[key]
            b[21:32] = value
        elif key == 'volume':
            b[0] |= F0['headphones'] | F0['speaker']
            b[4], b[5] = round(value * 0x7f), round(0x3d + value * (0x64 - 0x3d)) if value else 0
        elif key == 'route':  # 0: headphones, 3: the built-in speaker
            b[0] |= F0[key]
            b[7] = value << 4
        elif key == 'mic':
            b[1] |= F1[key]
            b[8] = value
        elif key == 'dim':
            b[38] |= F2[key]
            b[42] = value
        elif key == 'setup':
            b[38] |= F2[key]
            b[41] = value
        elif key == 'players':
            b[1] |= F1[key]
            b[43] = value
        elif key == 'light':
            b[1] |= F1[key]
            b[44:47] = bytes(value)
        else:
            raise KeyError(key)
    return bytes(b)


def output_report(bus, fields, seq=0):
    if bus != BT:
        return (b'\x02' + common(fields)).ljust(63, b'\0')
    body = (bytes([0x31, (seq & 15) << 4, 0x10]) + common(fields)).ljust(74, b'\0')
    return body + struct.pack('<I', crc(0xa2, body))


HAT = {0: (11,), 1: (11, 14), 2: (14,), 3: (12, 14), 4: (12,), 5: (12, 13), 6: (13,), 7: (11, 13)}


def parse(data):
    """One input report -> a state dict, or None when it is not a full report."""
    if len(data) >= 64 and data[0] == 0x01:
        d = data[1:]
    elif len(data) >= 78 and data[0] == 0x31:
        if crc(0xa1, data[:74]) != struct.unpack_from('<I', data, 74)[0]:
            return None
        d = data[2:]
    else:
        return None
    b0, b1, b2 = d[7:10]
    pressed = set(HAT.get(b0 & 15, ()))
    for bit, i in ((4, 2), (5, 0), (6, 1), (7, 3)):
        if b0 >> bit & 1:
            pressed.add(i)
    for bit, i in ((0, 9), (1, 10), (4, 4), (5, 6), (6, 7), (7, 8)):
        if b1 >> bit & 1:
            pressed.add(i)
    for bit, i in ((0, 5), (1, TOUCH), (2, MUTE), (4, FN1), (5, FN2), (6, 15), (7, 16)):
        if b2 >> bit & 1:
            pressed.add(i)
    gyro = struct.unpack_from('<3h', d, 15)
    accel = struct.unpack_from('<3h', d, 21)
    touches = []
    for at in (32, 36):
        contact, x, mid, y = d[at:at + 4]
        if not contact & 0x80:
            touches.append((contact & 0x7f, (x | (mid & 15) << 8) / TOUCH_W, (mid >> 4 | y << 4) / TOUCH_H))
    s0, s1 = d[52], d[53]
    charge = s0 >> 4
    return {'pressed': frozenset(pressed), 'sticks': tuple((v - 127.5) / 127.5 for v in d[:4]),
            'triggers': (d[4] / 255, d[5] / 255), 'gyro': tuple(v / 16 for v in gyro),
            'accel': tuple(v / 8192 for v in accel), 'touches': touches,
            'battery': 100 if charge == 2 else min(100, (s0 & 15) * 10 + 5), 'charging': charge == 1, 'full': charge == 2,
            'headphones': bool(s1 & 1), 'mic': bool(s1 & 2), 'mic_muted': bool(s1 & 4)}


def tilt(accel):
    """(roll, pitch) in radians from gravity; 0, 0 when the pad lies flat."""
    x, y, z = accel
    if abs(x) + abs(y) + abs(z) < .2:
        return 0.0, 0.0
    return math.atan2(-x, math.hypot(y, z)), math.atan2(z, math.hypot(x, y)) if y >= 0 else math.atan2(z, -y)


# ----- finding the device -----
def hid_folder(path):
    """The HID device in /sys behind /dev/input/eventN."""
    return Path(os.path.realpath(Path('/sys/class/input')/Path(path or 'none').name/'device/device'))


def ids(path):
    node = Path('/sys/class/input')/Path(path or 'none').name/'device/id'
    try:
        return tuple(int((node/n).read_text(), 16) for n in ('bustype', 'vendor', 'product'))
    except (OSError, ValueError):
        return 0, 0, 0


def model(path):
    bus, vendor, product = ids(path)
    return MODELS.get(product) if vendor == SONY else None


def siblings(path, word):
    """Event nodes of the same controller whose name has `word` ('Touchpad', 'Motion')."""
    for node in hid_folder(path).glob('input/input*/event*'):
        try:
            if word in (node.parent/'name').read_text():
                yield '/dev/input/' + node.name
        except OSError:
            continue


def get_feature(fd, number, size):
    buffer = bytearray([number]) + bytes(size - 1)
    fcntl.ioctl(fd, 3 << 30 | size << 16 | ord('H') << 8 | 0x07, buffer)  # HIDIOCGFEATURE
    return bytes(buffer)


def calibration(report):
    """Corrections from the controller's calibration report, for parse()'s nominal units: (gyro factors, accelerometer
    (bias, factor) per axis). None when the values make no sense, as on some copies."""
    v = struct.unpack_from('<17h', report, 1)
    speed = v[9] + v[10]
    gyro = []
    for axis in range(3):
        span = abs(v[3 + axis * 2] - v[axis]) + abs(v[4 + axis * 2] - v[axis])
        gyro.append(speed / span * 16 if span else 0)
    accel = []
    for axis in range(3):
        plus, minus = v[11 + axis * 2], v[12 + axis * 2]
        span = plus - minus
        accel.append(((plus - span / 2) / 8192, 2 * 8192 / span if span else 0))
    if not all(.5 < k < 2 for k in (*gyro, *(k for _, k in accel))):
        return None
    return tuple(gyro), tuple(accel)


class Pad:
    """One connected DualSense. read() belongs to the controller thread; set() may be called from anywhere, and the
    writing happens on a thread of its own because a weak Bluetooth link can make a write wait."""
    def __init__(self, path, node=None, bus=None):
        self.path = path
        self.bus = ids(path)[0] if bus is None else bus
        self.model = model(path) or 'DualSense'
        self.scale = None  # the factory's measure of this controller's motion sensors
        self.state = None
        self.since = self.active_at = time.monotonic()
        self.firmware = ''
        self.sent = {}
        self.todo = {}
        self.seq = 0
        self.error = ''
        self.closed = False
        self.swipe = Swipe()
        self.swipes = True
        self.asked = 0
        self.held = None  # whether the menus have the touchpad to themselves
        self.wake = threading.Condition()
        if node is None:
            node = '/dev/' + next((hid_folder(path)/'hidraw').glob('hidraw*')).name
        self.fd = node if isinstance(node, int) else os.open(node, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
        self.writer = threading.Thread(target=self.write_loop, name='dualsense', daemon=True)
        self.writer.start()

    @property
    def wireless(self):
        return self.bus == BT

    def read(self):
        """Take in every waiting report. Returns the newest state, with any button seen in between."""
        seen = set()
        fresh = None
        for _ in range(96):
            try:
                data = os.read(self.fd, 128)
            except BlockingIOError:
                break
            except OSError:  # switched off or unplugged; keep() clears it away
                self.state = None
                return None
            if not data:
                break
            got = parse(data)
            if got:
                fresh = got
                seen |= got['pressed'] & {TOUCH, MUTE, FN1, FN2, 15, 16}
        if fresh:
            fresh['pressed'] |= seen
            if self.scale:
                fresh['gyro'] = tuple(v * k for v, k in zip(fresh['gyro'], self.scale[0]))
                fresh['accel'] = tuple((v - b) * k for v, (b, k) in zip(fresh['accel'], self.scale[1]))
            old = self.state
            if not old or fresh['pressed'] or fresh['touches'] or max(map(abs, fresh['sticks'])) > .2 or max(fresh['triggers']) > .1:
                self.active_at = time.monotonic()
            self.state = fresh
        return self.state

    def set(self, again=False, **fields):
        """Send these settings if they differ from what the controller has."""
        with self.wake:
            if again:
                self.sent.clear()
            for key, value in fields.items():
                if self.sent.get(key) != value:
                    self.todo[key] = self.sent[key] = value
            self.wake.notify()

    def write_loop(self):
        with firmware_lock:
            self.read_features()
        self.write_settings()

    def read_features(self):
        try:
            self.scale = calibration(get_feature(self.fd, 0x05, 41))
        except (OSError, struct.error):
            pass
        try:
            info = get_feature(self.fd, 0x20, 64)
            self.firmware = re.sub(r'\s+', ' ', info[1:12].decode('ascii', 'ignore')).strip(' \0')
        except (OSError, ValueError):
            pass

    def write_settings(self):
        while True:
            with self.wake:
                while not self.todo and not self.closed:
                    self.wake.wait()
                if not self.todo:
                    break  # closed, and the last word is out
                fields, self.todo = self.todo, {}
            for attempt in range(4):
                try:
                    with firmware_lock:
                        os.write(self.fd, output_report(self.bus, fields, self.seq))
                    self.seq = self.seq + 1 & 15
                    self.error = ''
                    break
                except OSError as error:
                    self.error = os.strerror(error.errno or 0)
                    time.sleep(.05 * (attempt + 1))
            time.sleep(.012)  # a held slider should not flood the radio
        os.close(self.fd)

    def hold_touchpad(self, wanted):
        """While a menu is in front, the desktop must not also move its mouse pointer with the touchpad.

        KWin is asked to leave the touchpad alone: only root may open that device here, so it cannot be grabbed."""
        now = time.monotonic()
        # KWin only knows the touchpad a moment after the controller connects: ask again for the first seconds
        if self.held == wanted and not (now - self.since < 8 and now - self.asked > 1):
            return
        self.held, self.asked = wanted, now
        for path in siblings(self.path, 'Touchpad'):
            try:
                subprocess.Popen(['busctl', '--user', 'set-property', 'org.kde.KWin',
                                  '/org/kde/KWin/InputDevice/' + Path(path).name, 'org.kde.KWin.InputDevice', 'enabled', 'b',
                                  'false' if wanted else 'true'],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                pass

    def close(self):
        with self.wake:
            if self.closed:
                return
            self.closed = True
            self.wake.notify()
        if self.held:
            self.hold_touchpad(False)


class Swipe:
    """One finger on the touchpad -> steps: a step for each bit of travel, along the direction the finger set off in."""
    STEP_X, STEP_Y = .16, .24

    def __init__(self):
        self.finger = None

    def feed(self, touches):
        if len(touches) != 1:
            self.finger = None
            return []
        contact, x, y = touches[0]
        if not self.finger or self.finger[0] != contact:
            self.finger = [contact, x, y, None]
            return []
        _, x0, y0, axis = self.finger
        dx, dy = (x - x0) / self.STEP_X, (y - y0) / self.STEP_Y
        if axis is None and max(abs(dx), abs(dy)) >= 1:
            axis = self.finger[3] = 'x' if abs(dx) >= abs(dy) else 'y'
        steps = []
        if axis == 'x' and abs(dx) >= 1:
            n = int(abs(dx))
            steps = ['right' if dx > 0 else 'left'] * n
            self.finger[1] += math.copysign(n * self.STEP_X, dx)
        elif axis == 'y' and abs(dy) >= 1:
            n = int(abs(dy))
            steps = ['down' if dy > 0 else 'up'] * n
            self.finger[2] += math.copysign(n * self.STEP_Y, dy)
        return steps


# ----- every connected DualSense -----
_pads = {}
_retry = {}
_lock = threading.RLock()


def get(path):
    """The Pad at an event path, opened the first time it is asked for. None: another controller, or no permission."""
    if not path:
        return None
    with _lock:
        if path in _pads:
            return _pads[path]
        if time.monotonic() < _retry.get(path, 0):
            return None
        _retry[path] = time.monotonic() + 4
        if not model(path):
            return None
        try:
            pad = _pads[path] = Pad(path)
        except (OSError, StopIteration):
            return None
        _retry.pop(path, None)
        return pad


def known():
    with _lock:
        return dict(_pads)


def keep(paths):
    """Forget the pads that are gone."""
    with _lock:
        for path in set(_pads) - set(paths):
            _pads.pop(path).close()
        for path in set(_retry) - set(paths):
            del _retry[path]


atexit.register(lambda: keep(()))  # give the touchpad back to the desktop


def colour(settings, tag, state=None):
    """The light bar's colour (0-255 each) for a controller whose own colour is `tag`."""
    name = settings['light']
    if name == 'Off':
        return 0, 0, 0
    if name == 'Battery level':
        level = (state or {}).get('battery', 100)
        rgb = LED['Green'] if level > 50 else LED['Yellow'] if level > 20 else LED['Red']
    else:
        rgb = LED.get(tag if name == 'Controller colour' else name, LED['Blue'])
    return tuple(round(v * BRIGHTNESS[settings['brightness']]) for v in rgb)


def settings(record):
    """A controller's stored settings, with the default for anything missing or unknown."""
    stored = record.get('dualsense') if isinstance(record, dict) else None
    return {**DEFAULTS, **(stored if isinstance(stored, dict) else {})}


def apply(pad, options, tag, player, again=False):
    level = options['players']
    lights = 0 if level == 'Off' else PLAYERS.get(player if level == 'Player number' else int(level), 0)
    fields = {'light': colour(options, tag, pad.state), 'players': lights | 0x20, 'dim': LED_DIM[options['brightness']],
              'l2': TRIGGERS.get(options['l2'], TRIGGERS['Off']), 'r2': TRIGGERS.get(options['r2'], TRIGGERS['Off'])}
    if not pad.wireless:
        fields['volume'] = VOLUMES.get(options['volume'], .7)
        fields['route'] = 0 if (pad.state or {}).get('headphones') else 3
    pad.swipes = options['touch'] == 'On'
    pad.set(again=again, **fields)


def address(path):
    """The controller's Bluetooth address, which the driver reports on a cable too."""
    try:
        found = (Path('/sys/class/input')/Path(path or 'none').name/'device/uniq').read_text().strip().upper()
    except OSError:
        return ''
    return found if re.fullmatch(r'(?:[0-9A-F]{2}:){5}[0-9A-F]{2}', found) else ''
