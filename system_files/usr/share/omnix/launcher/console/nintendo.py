"""Nintendo Switch controllers: the Joy-Con (L) and (R), alone or as one controller, and the Pro Controller.

The kernel's hid-nintendo driver gives buttons, sticks, vibration, player lights and the battery, and it makes every
Joy-Con a controller of its own. What the Switch itself does on top of that happens here:
- two Joy-Cons are one controller as soon as both are on: the two that were put together last, else one of each side in
  the order they came on;
- holding SL and SR on a Joy-Con makes it a controller of its own, held sideways; pressing L on one and R on another puts
  two of them together again;
- motion, battery and the controller's own colours come from its /dev/hidraw node next to the driver.

Button numbers are gamepad.py's 0-18, plus CAPTURE and the SL and SR buttons of each half. Sticks are -1..1, ZL and ZR
(which only know pressed or not) are 0 or 1.

Motion: the raw axes are turned the way SDL turns them, so that they match the PlayStation controllers (x to the right, y out
of the face, z toward the player, in g and degrees per second). Every report repeats the last three samples, newest first; a
sample is 5 ms, and the report's second byte counts them (measured on a Joy-Con (L), 2026-12-24)."""
import hashlib
import json
import math
import os
import re
import struct
import threading
import time
from dataclasses import replace
from pathlib import Path

from evdev import ecodes as E
import timing
from presses import held

VENDOR = 0x057e
PRODUCTS = {0x2006: 'Joy-Con (L)', 0x2007: 'Joy-Con (R)', 0x2009: 'Pro Controller', 0x200e: 'Charging Grip',
            0x2017: 'SNES Controller', 0x2019: 'N64 Controller', 0x201e: 'Sega Genesis Control Pad'}
GRIP = 0x200e
SEP = '+'  # a pair's path: the left half's event path, SEP, the right half's
CAPTURE, SL_L, SR_L, SL_R, SR_R = 23, 24, 25, 26, 27
TOP_Z = 28  # ZL or ZR of a Joy-Con that is used alone: nothing listens to it, the pictures show it
EXTRA = {CAPTURE: 'capture', SL_L: 'sl', SR_L: 'sr', SL_R: 'sl', SR_R: 'sr'}
NAMES = {'left': 'Joy-Con (L)', 'right': 'Joy-Con (R)', 'pair': 'Joy-Con (L/R)', 'pro': 'Pro Controller',
         'retro': 'Nintendo Online controller'}
PAIR_NAME = 'Nintendo Switch Joy-Con (L/R)'

# ----- colours, as the controllers report them; the same names as Nintendo's -----
# name: (body, buttons)
SHELLS = {
    'Its own colours': None,
    'Neon blue': ((10, 185, 230), (0, 30, 30)), 'Neon red': ((255, 60, 40), (30, 10, 10)),
    'Grey': ((130, 130, 130), (15, 15, 15)), 'Neon yellow': ((230, 255, 0), (20, 40, 0)),
    'Neon green': ((30, 220, 0), (0, 40, 0)), 'Neon pink': ((255, 50, 120), (40, 0, 30)),
    'Neon purple': ((180, 0, 230), (20, 0, 40)), 'Neon orange': ((250, 160, 5), (15, 10, 0)),
    'Pastel pink': ((245, 180, 180), (40, 30, 30)), 'Pastel purple': ((185, 160, 225), (30, 25, 45)),
    'White': ((230, 230, 230), (50, 50, 50)), 'Black': ((50, 50, 50), (15, 15, 15)),
}
DEFAULT_COLOURS = {'left': ((10, 185, 230), (0, 30, 30)), 'right': ((255, 60, 40), (30, 10, 10)),
                   'pro': ((45, 45, 48), (20, 20, 22)), 'retro': ((200, 200, 205), (60, 60, 70))}
PRO_GRIPS = ((45, 45, 48), (45, 45, 48))
# The kernel's own player light patterns, light 1 first
PLAYER_LIGHTS = {0: 0, 1: 0b0001, 2: 0b0011, 3: 0b0111, 4: 0b1111, 5: 0b1001, 6: 0b0101, 7: 0b1101, 8: 0b0110}
LIGHT_CHOICES = ('Player number', 'All on', 'Off')
DEFAULTS = {'shell': 'Its own colours', 'motion': 'On', 'lights': 'Player number', 'home': 'On'}
ASK_COLOURS = True  # only the launcher asks a controller for what it has stored; a game's bridge leaves it alone


# ----- what a device is, from /sys, without opening it -----
def _sys(path):
    return Path('/sys/class/input') / Path(path or 'none').name / 'device'


RETRO = (0x2017, 0x2019, 0x201e)


def side(name):
    """'left', 'right', 'pro' or 'retro' from a name: the driver's own ("Joy-Con (R)" over Bluetooth, as BlueZ names it),
    or an older kernel's ("Nintendo Switch Right Joy-Con"). None for the motion devices ("Joy-Con (R) (IMU)")."""
    n = name.casefold()
    if 'imu' in n:
        return None
    if 'left joy-con' in n or 'joy-con (l)' in n:
        return 'left'
    if 'right joy-con' in n or 'joy-con (r)' in n:
        return 'right'
    if 'pro controller' in n:
        return 'pro'
    if any(word in n for word in ('snes', 'n64', 'genesis', 'nes controller', 'famicom')):
        return 'retro'
    return None


def bits(text):
    """A /sys capability bitmap ("1b 0 3") as one number."""
    value = 0
    for word in text.split():
        value = value << 64 | int(word, 16)
    return value


_kinds = {}  # path -> (inode, kind, grip)


def facts(path):
    """(kind, grip) of a single event device that the hid-nintendo driver made, else (None, False)."""
    folder = _sys(path)
    try:
        which = os.stat(folder / 'name').st_ino
    except OSError:
        _kinds.pop(path, None)
        return None, False
    known = _kinds.get(path)
    if known and known[0] == which:
        return known[1], known[2]
    kind, grip = None, False
    try:
        driver = Path(os.path.realpath(folder / 'device/driver')).name
        if driver in ('nintendo', 'hid-nintendo', 'hid_nintendo') and not bits((folder / 'properties').read_text()) & 1 << 6:
            # not the motion device (INPUT_PROP_ACCELEROMETER); which one it is from its sticks, as a grip says nothing else
            product = int((folder / 'id/product').read_text(), 16)
            grip = product == GRIP
            axes = bits((folder / 'capabilities/abs').read_text())
            if product in RETRO:
                kind = 'retro'
            elif axes & 1 and axes & 1 << 3:
                kind = 'pro'
            elif axes & 1:
                kind = 'left'
            elif axes & 1 << 3:
                kind = 'right'
            else:
                kind = side((folder / 'name').read_text()) or 'retro'
    except (OSError, ValueError):
        pass
    _kinds[path] = which, kind, grip
    return kind, grip


def halves(path):
    """The event paths behind a controller: both halves of a pair, else the path itself."""
    if not path:
        return ()
    return tuple(path.split(SEP)) if SEP in path else (path,)


def kind(path):
    """'pair', 'left', 'right', 'pro', 'retro', or None for any other controller."""
    if path and SEP in path:
        return 'pair'
    return facts(path)[0] if path else None


def is_switch(path):
    return kind(path) is not None


def layout(path):
    """Which of gamepad.PROFILES names the buttons of this controller: a Joy-Con used alone has its own."""
    found = kind(path)
    return NAMES[found] if found in ('left', 'right') else 'Nintendo'


def pair_key(left, right):
    return hashlib.sha256(f'joycon-pair:{left}:{right}'.encode()).hexdigest()[:24]


def short(model):
    """The name to start a controller's name with."""
    found = side(model) if 'Joy-Con (L/R)' not in model else 'pair'
    return NAMES.get(found) if found in ('left', 'right', 'pair', 'pro') else None


# ----- which Joy-Cons belong together -----
_prefs = {'stamp': None, 'names': {}}
PAIRS = {}  # pair key -> (left key, right key), of the pairs seen last


def records():
    """pad_names of system.json, read again only when the file has changed."""
    import people
    try:
        stamp = (people.ROOT / 'system.json').stat().st_mtime_ns
    except OSError:
        return {}
    if stamp != _prefs['stamp']:
        try:
            names = people.load_prefs().get('pad_names', {})
        except (OSError, ValueError):
            names = {}
        _prefs.update(stamp=stamp, names=names if isinstance(names, dict) else {})
    return _prefs['names']


def _order(pad):
    number = halves(pad.path)[0].removeprefix('/dev/input/event')
    return int(number) if number.isdecimal() else 1 << 30, pad.key


def combine(controllers, names=None):
    """The controller list with each pair of Joy-Cons as one controller. names: pad_names, else system.json's."""
    found = [(pad, *facts(pad.path)) for pad in controllers]
    halves_ = [(pad, k, grip) for pad, k, grip in found if k in ('left', 'right')]
    if not halves_:
        return list(controllers)
    names = records() if names is None else names

    def wish(pad):
        value = (names.get(pad.key) or {}).get('joycon')
        return value if isinstance(value, dict) else {}
    taken, pairs = set(), []
    lefts = sorted((p for p, k, _ in halves_ if k == 'left'), key=_order)
    rights = sorted((p for p, k, _ in halves_ if k == 'right'), key=_order)
    grips = {p.key for p, _, grip in halves_ if grip}
    by_key = {p.key: p for p in lefts + rights}

    def free(pad):
        return pad.key not in taken and (pad.key in grips or not wish(pad).get('split'))

    def take(left, right):
        pairs.append((left, right))
        taken.update((left.key, right.key))
    # in a charging grip they are held together whatever was chosen
    for left, right in zip([p for p in lefts if p.key in grips], [p for p in rights if p.key in grips]):
        take(left, right)
    # the two that were put together last
    for left in lefts:
        right = by_key.get(wish(left).get('partner'))
        if right in rights and free(left) and free(right) and wish(right).get('partner') in (None, left.key):
            take(left, right)
    # then any two, in the order they came on
    for left, right in zip([p for p in lefts if free(p)], [p for p in rights if free(p)]):
        take(left, right)
    out = [pad for pad in controllers if pad.key not in taken]
    PAIRS.clear()
    for left, right in pairs:
        key = pair_key(left.key, right.key)
        PAIRS[key] = (left.key, right.key)
        out.append(replace(left, key=key, name=PAIR_NAME, path=left.path + SEP + right.path,
                           transport=left.transport if left.transport == right.transport else 'Connected',
                           address='', port=False))
    return out


def split(names, keys):
    """Records that make these Joy-Cons controllers of their own."""
    for key in keys:
        names.setdefault(key, {})['joycon'] = {'split': True}
    return names


def join(names, left, right):
    """Records that put these two together; whoever was with them before is let go."""
    for key, record in names.items():
        wish = record.get('joycon') if isinstance(record, dict) else None
        if isinstance(wish, dict) and wish.get('partner') in (left, right) and key not in (left, right):
            record.pop('joycon', None)
    names.setdefault(left, {})['joycon'] = {'partner': right}
    names.setdefault(right, {})['joycon'] = {'partner': left}
    return names


def unsplit(names, keys):
    """A Joy-Con that was used alone goes back to being put together by itself, when it comes on again."""
    changed = False
    for key in keys:
        wish = (names.get(key) or {}).get('joycon')
        if isinstance(wish, dict) and wish.get('split'):
            names[key].pop('joycon')
            changed = True
    return changed


# ----- reading buttons and sticks -----
COMMON = {E.BTN_SOUTH: 0, E.BTN_EAST: 1, E.BTN_WEST: 2, E.BTN_NORTH: 3, E.BTN_SELECT: 4, E.BTN_MODE: 5,
          E.BTN_START: 6, E.BTN_THUMBL: 7, E.BTN_THUMBR: 8, E.BTN_DPAD_UP: 11, E.BTN_DPAD_DOWN: 12,
          E.BTN_DPAD_LEFT: 13, E.BTN_DPAD_RIGHT: 14, E.BTN_Z: CAPTURE}
# the kernel's names for the shoulder buttons of each half, outside a charging grip
SHOULDERS = {'left': {E.BTN_TL: 9, E.BTN_TR: SL_L, E.BTN_TR2: SR_L},
             'right': {E.BTN_TR: 10, E.BTN_TL: SL_R, E.BTN_TL2: SR_R},
             'pro': {E.BTN_TL: 9, E.BTN_TR: 10}, 'retro': {E.BTN_TL: 9, E.BTN_TR: 10}}
STICKS = (E.ABS_X, E.ABS_Y, E.ABS_RX, E.ABS_RY)
# held sideways: where each button of a half goes
# (each half has only one of − and +, which is the start button; its L or R opens Options, as the other one does)
SIDEWAYS = {'left': {13: 0, 12: 1, 11: 2, 14: 3, SL_L: 9, SR_L: 10, 4: 6, CAPTURE: 5, 7: 7, 9: 4, 17: TOP_Z},
            'right': {1: 0, 3: 1, 0: 2, 2: 3, SL_R: 9, SR_R: 10, 6: 6, 5: 5, 8: 7, 10: 4, 18: TOP_Z}}
# upright on its own, for an emulator that wants the Joy-Con as it is (Ryujinx): SL and SR on the other side's buttons
UPRIGHT = {'left': {SL_L: 10, SR_L: 'rt'}, 'right': {SL_R: 9, SR_R: 'lt'}}


class Half:
    """One event device of the driver, read by asking for its state (as gamepad.raw_sample does)."""
    def __init__(self, path, device=None):
        from evdev import InputDevice
        self.path = path
        self.kind, self.grip = facts(path)
        self.dev = device or InputDevice(path)
        caps = self.dev.capabilities(absinfo=False)
        self.abs = [code for code in (*STICKS, E.ABS_HAT0X, E.ABS_HAT0Y) if code in caps.get(E.EV_ABS, [])]

    def read(self):
        """(set of key codes held, {axis code: value}), sticks -1..1, hats -1/0/1."""
        values, hats = {}, {}
        for code in self.abs:
            info = self.dev.absinfo(code)
            if code in STICKS:
                values[code] = max(-1., min(1., ((info.value - info.min) / max(1, info.max - info.min)) * 2 - 1))
            else:
                hats[code] = info.value
        keys, hats = held(self.dev, hats)
        return keys, {**values, **hats}

    def close(self):
        try:
            self.dev.close()
        except OSError:
            pass


def upright(kind_, keys, values):
    """A half or a Pro Controller as the driver has it: (pressed, [lx, ly, rx, ry, zl, zr])."""
    pressed = {i for code, i in COMMON.items() if code in keys}
    pressed |= {i for code, i in SHOULDERS.get(kind_, {}).items() if code in keys}
    for code, low, high in ((E.ABS_HAT0X, 13, 14), (E.ABS_HAT0Y, 11, 12)):
        if values.get(code):
            pressed.add(low if values[code] < 0 else high)
    zl = float(E.BTN_TL2 in keys and kind_ != 'right')
    zr = float(E.BTN_TR2 in keys and kind_ != 'left')
    axes = [values.get(code, 0.) for code in STICKS] + [zl, zr]
    return pressed, axes


def sideways(kind_, keys, values):
    """One Joy-Con held sideways, as a small controller of its own: one stick, four buttons, SL and SR on top."""
    pressed, axes = upright(kind_, keys, values)
    pressed |= {i for i, v in ((17, axes[4]), (18, axes[5])) if v > .5}
    turn = SIDEWAYS[kind_]
    out = {turn[i] for i in pressed if i in turn}
    if kind_ == 'left':
        x, y = axes[0], axes[1]
        stick = (y, -x)
    else:
        x, y = axes[2], axes[3]
        stick = (-y, x)
    return out, [*stick, 0., 0., 0., 0.]


def alone_upright(kind_, keys, values):
    """One Joy-Con on its own, upright, for an emulator that turns it itself."""
    pressed, axes = upright(kind_, keys, values)
    out = set()
    for i in pressed:
        target = UPRIGHT[kind_].get(i, i)
        if target == 'rt':
            axes[5] = 1.
        elif target == 'lt':
            axes[4] = 1.
        elif target != CAPTURE:
            out.add(target)
    return out, axes


def together(left, right):
    """Two halves as one controller: (pressed, axes)."""
    lp, la = upright('left', *left)
    rp, ra = upright('right', *right)
    return lp | rp, [la[0], la[1], ra[2], ra[3], la[4], ra[5]]


class Source:
    """A Switch controller for players: one half, both halves, or a Pro Controller. sample() -> (pressed, axes), like
    gamepad.raw_sample. upright: a Joy-Con alone is given as it is, for an emulator that turns it itself."""
    def __init__(self, path, upright_=False):
        self.path = path
        self.kind = kind(path)
        self.upright = upright_
        self.parts = [Half(p) for p in halves(path)]
        self.raw = ()

    def sample(self):
        self.raw = tuple(part.read() for part in self.parts)
        if self.kind == 'pair':
            return together(*self.raw)
        if self.kind in ('left', 'right'):
            return (alone_upright if self.upright else sideways)(self.kind, *self.raw[0])
        return upright(self.kind or 'pro', *self.raw[0])

    def close(self):
        for part in self.parts:
            part.close()


class Gestures:
    """SL + SR held on a Joy-Con: use it alone. L on one Joy-Con and R on another, both held: put them together."""
    def __init__(self):
        self.since = {}

    def feed(self, sources, now):
        """sources: {path: Source} after sample(). Returns [('split', path)] or [('join', left path, right path)]."""
        events = []
        held = {}
        for path, source in sources.items():
            if source.kind == 'pair':
                left, right = source.raw
                if {E.BTN_TR, E.BTN_TR2} <= left[0] or {E.BTN_TL, E.BTN_TL2} <= right[0]:
                    held[('split', path)] = True
            elif source.kind in ('left', 'right') and source.raw:
                keys = source.raw[0][0]
                sl_sr = {E.BTN_TR, E.BTN_TR2} if source.kind == 'left' else {E.BTN_TL, E.BTN_TL2}
                top = E.BTN_TL if source.kind == 'left' else E.BTN_TR
                if sl_sr <= keys:
                    held[('split', path)] = True
                elif top in keys and not facts(path)[1]:
                    held[(source.kind, path)] = True
        lefts = [p for k, p in held if k == 'left']
        rights = [p for k, p in held if k == 'right']
        if lefts and rights:
            held[('join', lefts[0], rights[0])] = True
        for gesture in held:
            if gesture[0] in ('split', 'join'):
                start = self.since.setdefault(gesture, now)
                if start is not None and now - start >= timing.now['joycons']:
                    events.append(gesture)
                    self.since[gesture] = None  # once per hold
        for gesture in set(self.since) - set(held):
            del self.since[gesture]
        return events


# ----- motion, battery and colours, from hidraw -----
ACCEL = 1 / 4096  # g for one step (+-8 g) of a controller that says nothing about itself
GYRO = 936 / 13371  # degrees per second for one step (+-2000 dps): .070, as the sensor's maker says, whatever is stored
SAMPLE = .005  # seconds
OUTPUT = bytes.fromhex('0001404000014040')  # the "no vibration" part of an output report
COLOUR_AT, COLOUR_SIZE = 0x6050, 12
# what a controller has stored about its own sensors: from the factory, from a calibration on a Switch (after two bytes that
# say there is one), and what gravity reads when it lies flat on its back, where the triggers tilt it
FACTORY_AT, SWITCH_AT, FLAT_AT = 0x6020, 0x8026, 0x6080
STORED = {FACTORY_AT: 24, SWITCH_AT: 26, FLAT_AT: 6}
FLAT = {'left': (350, 0, 4081), 'right': (350, 0, -4081), 'pro': (-688, 0, 4038)}


def hid_folder(path):
    return Path(os.path.realpath(_sys(path) / 'device'))


def hidraw(path):
    try:
        return '/dev/' + next((hid_folder(path) / 'hidraw').glob('hidraw*')).name
    except (StopIteration, OSError):
        return None


def to_sdl(raw, right):
    """Raw sensor axes -> x right, y out of the face, z toward the player (as SDL does it)."""
    x, y, z = raw
    out = [-y, z, -x]
    if right:  # the right Joy-Con's sensor sits the other way round
        out[0], out[1] = -out[0], -out[1]
    return out


def parse(data):
    """One input report -> {'samples': [(accel, gyro) as raw numbers, oldest first], 'tick', 'battery': %, 'charging': bool}
    or None. 0x30 has the last three motion samples; 0x21 (an answer) has the buttons and battery only."""
    if len(data) < 13 or data[0] not in (0x30, 0x21, 0x31):
        return None
    level, charging = data[2] >> 5, bool(data[2] >> 4 & 1)
    out = {'battery': min(100, level * 25), 'charging': charging, 'full': level >= 4 and charging, 'samples': [], 'tick': data[1]}
    if data[0] in (0x30, 0x31) and len(data) >= 49:
        for i in (2, 1, 0):
            values = struct.unpack_from('<6h', data, 13 + 12 * i)
            out['samples'].append((values[:3], values[3:]))
    if data[0] == 0x21 and len(data) >= 20 and data[13] & 0x80 and data[14] == 0x10:
        address, size = struct.unpack_from('<IB', data, 15)
        if len(data) >= 20 + size:
            out['spi'] = (address, bytes(data[20:20 + size]))
    return out


def colours(spi):
    """(body, buttons, left grip, right grip) as (r, g, b), from the 12 bytes at 0x6050. None where it says nothing."""
    if not spi or len(spi) < 6:
        return None
    parts = [tuple(spi[i:i + 3]) for i in range(0, min(12, len(spi)), 3)]
    parts = [None if p in ((255, 255, 255), (0, 0, 0)) and i >= 2 else p for i, p in enumerate(parts)]
    if parts[0] == (255, 255, 255) and parts[1] == (255, 255, 255):
        return None  # never set: a copy, or a controller without colours
    return tuple(parts + [None] * (4 - len(parts)))


def spi_request(counter, address=COLOUR_AT, size=COLOUR_SIZE, bluetooth=True):
    """Ask the controller for a piece of what it has stored."""
    report = bytes([0x01, counter & 15]) + OUTPUT + bytes([0x10]) + struct.pack('<IB', address, size)
    return report.ljust(49 if bluetooth else 64, b'\0')


# ----- calibration -----
CALIBRATION = '.config/omnix/motion.json'  # {ident of the half: {'stored': what it says about itself, 'own': measured here}}


def _calibrations():
    try:
        found = json.loads((Path.home() / CALIBRATION).read_text())
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def ident(address_):
    return hashlib.sha256(address_.encode()).hexdigest()[:24] if address_ else ''


def calibration(path):
    """{'stored', 'own'} of one half or Pro Controller, each may be missing."""
    found = _calibrations().get(ident(address(path)))
    return found if isinstance(found, dict) else {}


def keep_calibration(address_, **changes):
    """Write one controller's values; None takes one away. No changes: forget the controller."""
    name = ident(address_)
    if not name:
        return False
    with _lock:
        everything = _calibrations()
        entry = everything.get(name)
        entry = {**(entry if isinstance(entry, dict) else {}), **changes} if changes else {}
        entry = {k: v for k, v in entry.items() if v is not None}
        if entry:
            everything[name] = entry
        elif everything.pop(name, None) is None:
            return True
        target = Path.home() / CALIBRATION
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix('.tmp')
            tmp.write_text(json.dumps(everything, indent=1))
            tmp.replace(target)
        except OSError:
            return False
    return True


def read_stored(blocks, kind_):
    """What a controller has stored about its sensors -> {'accel': [...], 'accel_full', 'gyro', 'gyro_full', 'flat'}, only
    numbers that can be right."""
    switch = blocks.get(SWITCH_AT) or b''
    data = switch[2:26] if switch[:2] == b'\xb2\xa1' else blocks.get(FACTORY_AT) or b''
    out = {}
    if len(data) == 24:
        v = struct.unpack('<12h', data)
        if all(abs(x) < 3000 for x in v[:3]) and all(12000 < x < 20000 for x in v[3:6]):
            out.update(accel=list(v[:3]), accel_full=list(v[3:6]))
        if all(abs(x) < 3000 for x in v[6:9]) and all(9000 < x < 20000 for x in v[9:12]):
            out.update(gyro=list(v[6:9]), gyro_full=list(v[9:12]))
    flat = struct.unpack('<3h', blocks[FLAT_AT]) if len(blocks.get(FLAT_AT) or b'') == 6 else ()
    normal = FLAT.get(kind_, FLAT['pro'])
    if flat and math.dist(flat, normal) < 1200:
        out['flat'] = list(flat)
    return out


def _three(value):
    return value if isinstance(value, list) and len(value) == 3 and all(isinstance(v, (int, float)) for v in value) else None


class Scale:
    """Raw numbers of one sensor -> g and degrees per second, by the best that is known about it."""
    def __init__(self, entry=None):
        entry = entry if isinstance(entry, dict) else {}
        stored = entry.get('stored') if isinstance(entry.get('stored'), dict) else {}
        own = entry.get('own') if isinstance(entry.get('own'), dict) else {}
        self.gyro_zero = _three(own.get('gyro')) or _three(stored.get('gyro')) or [0, 0, 0]
        self.accel_zero = _three(own.get('accel')) or [0, 0, 0]
        zero, full = _three(stored.get('gyro')), _three(stored.get('gyro_full'))
        # not 936 / full, as SDL has it: with the 15335 of a real Joy-Con that gives 13 % too little, measured against gravity
        self.gyro_step = [GYRO * f / (f - z) for z, f in zip(zero, full)] if zero and full else [GYRO] * 3
        zero, full = _three(stored.get('accel')), _three(stored.get('accel_full'))
        self.accel_step = [4 / (f - z) for z, f in zip(zero, full)] if zero and full else [ACCEL] * 3
        self.flat = _three(stored.get('flat'))
        self.own = bool(own)

    def accel(self, raw):
        return [(v - z) * k for v, z, k in zip(raw, self.accel_zero, self.accel_step)]

    def gyro(self, raw):
        return [(v - z) * k for v, z, k in zip(raw, self.gyro_zero, self.gyro_step)]


class Rest:
    """Measures a controller that lies flat and still. feed() every sample; `state` is 'place' (not flat, or being moved),
    'measure' (progress 0..1), 'odd' (numbers that no working sensor gives) or 'done' (result: for keep_calibration)."""
    SECONDS, SAMPLES = 3., 240
    TURN, SHAKE = 2.5, .05  # degrees per second and g, the most that it may differ from how it began
    LEAN = 20  # degrees off flat; the sensor itself may be wrong by some of them

    def __init__(self, kind_, scale):
        self.scale = scale
        self.flat = scale.flat or FLAT.get(kind_, FLAT['pro'])
        self.state, self.progress, self.result, self.off = 'place', 0., None, 0.
        self.lean = None
        self.restart()

    def restart(self):
        self.samples, self.time, self.first = [], 0., None
        self.progress = 0.

    def feed(self, accel, gyro, dt):
        if self.state in ('done', 'odd'):
            return
        size = math.sqrt(sum(v * v for v in accel)) or 1.
        long = math.sqrt(sum(v * v for v in self.flat))
        self.lean = math.degrees(math.acos(max(-1., min(1., sum(a * b for a, b in zip(accel, self.flat)) / size / long))))
        if self.lean > self.LEAN:
            self.state = 'place'
            self.restart()
            return
        now = (*(v * k for v, k in zip(gyro, self.scale.gyro_step)), *(v * k * self.TURN / self.SHAKE for v, k in zip(accel, self.scale.accel_step)))
        if self.first is None:
            self.first = now
        elif max(abs(a - b) for a, b in zip(now, self.first)) > self.TURN:
            self.restart()
            self.state = 'place'
            return
        self.samples.append((*accel, *gyro))
        self.time += dt
        if self.time > .4:  # it has settled
            self.state = 'measure'
        self.progress = min(1., self.time / self.SECONDS, len(self.samples) / self.SAMPLES)
        if self.progress < 1:
            return
        mean = [sum(column) / len(self.samples) for column in zip(*self.samples)]
        accel_zero = [m - f for m, f in zip(mean[:3], self.flat)]
        self.off = math.sqrt(sum(((m - z) * k) ** 2 for m, z, k in zip(mean[3:], self.scale.gyro_zero, self.scale.gyro_step)))
        turning = max(abs(m * k) for m, k in zip(mean[3:], self.scale.gyro_step))
        if turning > 60 or max(abs(v) for v in accel_zero) > .4 * 4096:
            self.state = 'odd'
            return
        self.result = {'gyro': [round(v, 2) for v in mean[3:]], 'accel': [round(v, 1) for v in accel_zero], 'at': int(time.time())}
        self.state = 'done'


class Follow:
    """The sensors' zero points, followed while the controller is used: they move as it gets warm, in an hour of play by three
    degrees per second. Turned along by the gyroscope, gravity must arrive where the accelerometer finds it; what is always
    left over the same way round is the gyroscope's error. And in a steady hand gravity is 1 g, whichever way up: what is left
    over there is the accelerometer's. Strengths from an hour of a real game, replayed."""
    TURN, PUSH, PULL = .05, .1, .7  # per second
    FIRST = 1.  # so much more of TURN at the beginning, until it was held steadily for some seconds
    MOST_TURN, MOST_PUSH = 15., .15  # degrees per second and g: more than this is no drift

    def __init__(self):
        self.push = [0., 0., 0.]  # the accelerometer's error
        self.known = 0.  # seconds it was held steadily so far
        self.start()

    def start(self):
        """What it was turned since is not known."""
        self.up = self.before = None
        self.held = self.waited = 0.

    def feed(self, accel, gyro, dt, bias, real=True):
        """accel in g and gyro in degrees per second -> both without their errors. `bias`, the gyroscope's, is changed in place.
        real=False: a sample that never arrived, only for the turning."""
        accel = [v - o for v, o in zip(accel, self.push)]
        gyro = [v - b for v, b in zip(gyro, bias)]
        size = math.sqrt(sum(v * v for v in accel))
        if self.up is None:
            if real and size > .3:
                self.up = [v / size for v in accel]
            return accel, gyro
        x, y, z = self.up
        a, b, c = (math.radians(v) * dt for v in gyro)
        up = (x - (b * z - c * y), y - (c * x - a * z), z - (a * y - b * x))
        whole = math.sqrt(sum(v * v for v in up)) or 1.
        self.up = [v / whole for v in up]
        self.waited += dt
        if not real:
            return accel, gyro
        dt, self.waited = self.waited, 0.
        steady = self.before and sum(abs(v - w) for v, w in zip(accel, self.before)) < .03
        self.before = accel
        steady = steady and abs(size - 1) < .06 and sum(map(abs, gyro)) < 90
        self.held = self.held + dt if steady else 0.
        if abs(size - 1) < .15:
            down, up = [v / size for v in accel], self.up
            if self.held > .05 and sum(v * w for v, w in zip(down, up)) > .94:  # 20 degrees: more is no drift, but a gap
                self.known += dt
                strength = self.TURN + self.FIRST / (1 + self.known)
                for i, (j, k) in enumerate(((1, 2), (2, 0), (0, 1))):
                    off = math.degrees(down[j] * up[k] - down[k] * up[j]) * strength * dt
                    bias[i] = max(-self.MOST_TURN, min(self.MOST_TURN, bias[i] - max(-.02, min(.02, off))))
                    more = self.push[i] + self.PUSH * dt * (size - 1) * down[i]
                    self.push[i] = max(-self.MOST_PUSH, min(self.MOST_PUSH, more))
            self.up = [u + self.PULL * dt * (v - u) for u, v in zip(up, down)]
        return accel, gyro


# ----- how it is held -----
class Orientation:
    """How the controller is turned, all the way round: the gyroscope says how it turns, gravity keeps it level. Which way it
    points is only known from where it started: `face()` says that it points at the screen now.
    A quaternion from the controller's frame (x right, y out of the face, z toward the player) to the room's (x right, y up,
    z away from the screen)."""
    def __init__(self):
        self.q = (1., 0., 0., 0.)
        self.settling = 0.  # seconds since it began; None before the first sample
        self.fresh = True

    def matrix(self):
        w, x, y, z = self.q
        return ((1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)),
                (2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)),
                (2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)))

    def _by(self, a, b):
        w, x, y, z = a
        p, q, r, s = b
        out = (w * p - x * q - y * r - z * s, w * q + x * p + y * s - z * r, w * r - x * s + y * p + z * q, w * s + x * r - y * q + z * p)
        size = math.sqrt(sum(v * v for v in out)) or 1.
        self.q = tuple(v / size for v in out)

    def feed(self, accel, gyro, dt):
        size = math.sqrt(sum(v * v for v in accel))
        turn_ = [math.radians(v) for v in gyro]
        if size > .3 and self.fresh:  # at once level
            self.fresh = False
            self.settling = 0.
            self.level([v / size for v in accel])
            return
        if abs(size - 1) < .15:  # gravity and not a shake
            up = self.matrix()[1]
            a = [v / size for v in accel]
            pull = 4. if self.settling < 1 else .7
            for i, (j, k) in enumerate(((1, 2), (2, 0), (0, 1))):
                turn_[i] += pull * (a[j] * up[k] - a[k] * up[j])
        self.settling += dt
        angle = math.sqrt(sum(v * v for v in turn_)) * dt
        if angle > 1e-9:
            half = math.sin(angle / 2) / angle * dt
            self._by(self.q, (math.cos(angle / 2), *(v * half for v in turn_)))

    def level(self, up):
        """The shortest turn that puts `up` (in the controller's frame) upwards."""
        x, y, z = up
        w = 1 + y
        if w < 1e-6:
            self.q = (0., 1., 0., 0.)  # face down: over its long side
            return
        size = math.sqrt(w * w + z * z + x * x)
        self.q = (w / size, -z / size, 0., x / size)

    def heading(self):
        """Which way it points, in radians, counter-clockwise from above; from its right side, or from its far edge while
        that side points up or down."""
        m = self.matrix()
        if math.hypot(m[0][0], m[2][0]) > .35:
            return math.atan2(-m[2][0], m[0][0])
        return math.atan2(m[0][2], m[2][2])

    def face(self):
        """It points at the screen now."""
        a = -self.heading() / 2
        self._by((math.cos(a), 0., math.sin(a), 0.), self.q)

    def angles(self):
        """(steer, pitch, turn) in radians: right side down, far edge up, turned to the left, all the way round."""
        m = self.matrix()
        return (math.atan2(-m[1][0], math.hypot(m[1][1], m[1][2]) * (1 if m[1][1] >= 0 else -1)),
                math.asin(max(-1., min(1., -m[1][2]))), self.heading())


def held_frame(kind_, vector):
    """A half's sensor axes -> the frame of the picture, which shows it sideways when it is used alone."""
    x, y, z = vector
    if kind_ == 'left':
        return z, y, -x
    if kind_ == 'right':
        return -z, y, x
    return x, y, z


class Motion:
    """What one half or Pro Controller says over hidraw: motion, battery and, asked once, its colours. Read only, apart from
    that one question, which the driver lets through."""
    def __init__(self, path):
        self.path = path
        self.kind, self.grip = facts(path)
        node = hidraw(path)
        if not node:
            raise OSError('no hidraw node')
        try:
            self.fd = os.open(node, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
            self.writable = True
        except PermissionError:
            self.fd = os.open(node, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
            self.writable = False
        try:
            self.bluetooth = int((_sys(path) / 'id/bustype').read_text(), 16) == 0x05
        except (OSError, ValueError):
            self.bluetooth = True
        self.opened = time.monotonic()
        self.address = address(path)
        self.stamp = self.checked = 0
        self.scale = Scale()
        self.look_up()
        self.accel, self.gyro = (0., 1., 0.), (0., 0., 0.)
        self.bias = [0., 0., 0.]  # what is left of the gyroscope's error, found whenever the controller lies still
        self.calm = []  # samples since the last look at whether it does
        self.follow = Follow()  # and while it is used
        self.rest = None  # a Rest while it is calibrated
        self.tick = None  # the number of the last sample
        self.last = None  # that sample
        self.sum = [0., 0., 0., 0.]  # turning since the last read(), and for how long
        self.battery = None
        self.charging = self.full = False
        self.colours = None
        self.asked = 0
        self.tries = {}  # address -> how often it was asked for
        self.blocks = {}  # address -> what the controller has stored there
        self.pose = Orientation()
        self.seen = 0
        self.lock = threading.Lock()

    def read(self):
        """Take in what has come; returns a state like dualsense.Pad.read() gives, or None before anything came."""
        with self.lock:
            now = time.monotonic()
            if self.seen and now - self.seen > .6:  # nobody looked for a while: what it was turned since is not known
                self.tick = None
                self.pose.settling = 0.
                self.calm = []
                self.follow.start()
            self.sum = [0., 0., 0., 0.]
            for _ in range(64):
                try:
                    data = os.read(self.fd, 64)
                except BlockingIOError:
                    break
                except OSError:
                    return None
                if not data:
                    break
                got = parse(data)
                if not got:
                    continue
                self.seen = now
                self.battery, self.charging, self.full = got['battery'], got['charging'], got['full']
                if 'spi' in got:
                    self.told(*got['spi'])
                if got['samples']:
                    self.report(got['tick'], got['samples'])
            if self.sum[3]:  # a game asks less often than samples come: all of the turning since then, not only the last bit
                self.gyro = tuple(v / self.sum[3] for v in self.sum[:3])
            self.ask()
            self.look_up()
            if not self.seen:
                return None
            return {'accel': self.accel, 'gyro': self.gyro, 'battery': self.battery or 0, 'charging': self.charging,
                    'full': self.full, 'pressed': frozenset(), 'sticks': (0., 0., 0., 0.), 'triggers': (0., 0.),
                    'touches': ()}

    def report(self, tick, samples):
        """Three samples, oldest first, of which only those that were not in the last report are new."""
        new = 3 if self.tick is None else (tick - self.tick) & 0xff
        self.tick = tick
        fresh = samples[-min(new, 3):] if new else ()
        lost = new - 3
        if lost > 50:  # a quarter of a second: gravity says soonest how it is held now
            self.follow.start()
            self.pose.settling = min(self.pose.settling, .5)
        if lost > 0 and self.last:  # never arrived: from how it turned before to how it turns now, in a straight line
            pairs = [list(zip(a, b)) for a, b in zip(self.last, fresh[0])]
            for n in range(1, lost + 1):
                k = n / (lost + 1)
                self.take(*([a + (b - a) * k for a, b in pair] for pair in pairs), real=False)
        for accel, gyro in fresh:
            self.take(accel, gyro)
        if fresh:
            self.last = fresh[-1]

    def take(self, accel, gyro, dt=SAMPLE, real=True):
        if self.rest and real:
            self.rest.feed(accel, gyro, dt)
        right = self.kind == 'right'
        accel = to_sdl(self.scale.accel(accel), right)
        gyro = to_sdl(self.scale.gyro(gyro), right)
        if real:
            self.settle(accel, gyro)
        accel, gyro = self.follow.feed(accel, gyro, dt, self.bias, real)
        self.accel = tuple(accel)
        for i, v in enumerate(gyro):
            self.sum[i] += v * dt
        self.sum[3] += dt
        if self.kind in ('left', 'right') and self.alone:
            self.pose.feed(held_frame(self.kind, self.accel), held_frame(self.kind, gyro), dt)
        else:
            self.pose.feed(self.accel, gyro, dt)

    alone = True  # held sideways: its picture lies that way. False: one of a pair

    def settle(self, accel, gyro):
        """Lying still, a gyroscope should say nothing: what it says then is its own error. In a hand it is never this quiet."""
        self.calm.append((*gyro, *(v * 50 for v in accel)))
        if len(self.calm) < self.CALM:
            return
        columns = list(zip(*self.calm))
        del self.calm[:self.CALM // 3]  # it is looked at again soon: with a poor connection few samples come
        self.still = self.still + 1 if max(max(c) - min(c) for c in columns) < 1.8 else 0
        now = [sum(c) / self.CALM for c in columns[:3]]
        far = max(abs(n - b) for n, b in zip(now, self.bias))
        if not self.still or max(map(abs, now)) >= 40:
            return
        if far < 3:
            self.bias = [b + (n - b) * .5 for b, n in zip(self.bias, now)]
        elif self.still > 3:  # so far off it may be an even turn of a hand, which does not last
            self.bias = now
        else:
            return
        self.follow.known = max(self.follow.known, 20.)  # better known than it can find out itself: only small steps from here
        if far > .5:
            self.follow.start()  # it was turned along wrongly

    CALM = 60  # samples: .3 seconds when all of them arrive
    still = 0  # so many looks in a row found it still

    def look_up(self):
        """What is known about its sensors: at first, and when a calibration changed it (a running game notices too)."""
        now = time.monotonic()
        if self.checked and now - self.checked < 2:
            return
        self.checked = now
        try:
            stamp = (Path.home() / CALIBRATION).stat().st_mtime_ns
        except OSError:
            stamp = 0
        if stamp != self.stamp:
            self.stamp = stamp
            self.entry = calibration(self.path)
            before, self.scale = self.scale, Scale(self.entry)
            if before.gyro_zero != self.scale.gyro_zero or before.accel_zero != self.scale.accel_zero:
                self.bias, self.calm, self.follow = [0., 0., 0.], [], Follow()

    entry = {}

    def told(self, address_, data):
        """An answer about what is stored in the controller."""
        if address_ == COLOUR_AT:
            self.colours = colours(data) or False
        elif address_ in STORED and address_ not in self.blocks:
            self.blocks[address_] = data
            if len(self.blocks) == len(STORED):
                found = read_stored(self.blocks, self.kind)
                if found and found != self.entry.get('stored') and keep_calibration(self.address, stored=found):
                    self.checked = 0

    def unknown(self):
        """What it can still be asked for: [(times asked, place in the row, address, size)], the next one first."""
        if not self.writable or not ASK_COLOURS:
            return []
        wanted = [(COLOUR_AT, COLOUR_SIZE)] if self.colours is None else []
        if self.address:
            wanted += [item for item in STORED.items() if item[0] not in self.blocks]
        wanted = [(self.tries.get(address_, 0), i, address_, size) for i, (address_, size) in enumerate(wanted)]
        return sorted(w for w in wanted if w[0] < 3)

    def ask(self):
        """Once the driver has finished with the controller, ask for its colours and for what it knows about its sensors
        (each three times at most)."""
        now = time.monotonic()
        if not self.writable or not ASK_COLOURS or now - self.opened < 1.5 or now - self.asked < .5:
            return
        wanted = self.unknown()
        if not wanted:
            return
        tries, _, address_, size = wanted[0]
        self.asked, self.tries[address_] = now, tries + 1
        try:
            os.write(self.fd, spi_request(sum(self.tries.values()), address_, size, self.bluetooth))
        except OSError:
            self.tries = dict.fromkeys((COLOUR_AT, *STORED), 3)

    def close(self):
        try:
            os.close(self.fd)
        except OSError:
            pass


_motions = {}
_retry = {}
_lock = threading.RLock()


def motion(path):
    """The Motion of one half or Pro Controller, opened the first time; None when it cannot be read (no permission, or a
    charging grip, which has no rule for that)."""
    if not path or SEP in path:
        return None
    with _lock:
        if path in _motions:
            return _motions[path]
        if time.monotonic() < _retry.get(path, 0) or not facts(path)[0]:
            return None
        _retry[path] = time.monotonic() + 5
        try:
            found = _motions[path] = Motion(path)
        except OSError:
            return None
        _retry.pop(path, None)
        return found


def keep(paths):
    """Close what has gone."""
    wanted = {h for p in paths for h in halves(p)}
    with _lock:
        for path in set(_motions) - wanted:
            _motions.pop(path).close()
        for path in set(_retry) - wanted:
            del _retry[path]


def calibrated(path):
    """When a controller's motion was calibrated here (of a pair the half that has it longest ago), or 0."""
    times = []
    for half in halves(path):
        own = calibration(half).get('own')
        times.append(own.get('at') or 0 if isinstance(own, dict) else 0)
    return min(times, default=0)


def learn(path):
    """Read a controller now and then until it has said what it has stored, whether or not a page shows it: a game that is
    started next needs to know."""
    for half in halves(path):
        part = motion(half)
        if part and part.unknown():
            part.read()


def face(path):
    """The controller points at the screen now, both halves of a pair."""
    for half in halves(path):
        part = motion(half)
        if part:
            part.pose.face()


def state(path):
    """Motion, battery and colours of a controller, both halves of a pair together: {'pose': (steer, pitch, turn), 'turned':
    [per half quaternion], 'battery', 'colours': [per half], 'sensors': [per half state]} with what is known."""
    parts = [motion(p) for p in halves(path)]
    states = []
    for part in parts:
        if part and part.alone != (len(parts) == 1):  # put together or taken apart: it is held in another way now
            part.alone = len(parts) == 1
            part.pose = Orientation()
        states.append(part.read() if part else None)
    known = [s for s in states if s]
    poses = [part.pose if part and s else None for part, s in zip(parts, states)]
    pose = next((p.angles() for p in reversed(poses) if p), None)
    battery = min((s['battery'] for s in known), default=None)
    return {'pose': pose, 'turned': [p and p.q for p in poses], 'battery': battery, 'charging': any(s['charging'] for s in known),
            'colours': [part.colours if part else None for part in parts], 'sensors': states}


# ----- player lights and the Home light, through the driver's LEDs in /sys -----
def leds(path, word):
    """The driver's LEDs of one half: 'player-' gives the four green player lights in order, 'home' the Home light (which
    this kernel calls blue:player-5)."""
    try:
        found = list((hid_folder(path) / 'leds').iterdir())
    except OSError:
        return []
    if word == 'home':
        return [p for p in found if p.name.endswith(':home') or ':blue:' in p.name]
    return sorted((p for p in found if re.search(r':player-[1-4]$', p.name) and ':blue:' not in p.name), key=lambda p: p.name[-1])


def set_lights(path, pattern, home=None):
    """pattern: four bits, light 1 lowest. Returns False when /sys does not let us (that needs the udev rule)."""
    ok = True
    for half in halves(path):
        for i, led in enumerate(leds(half, 'player-')[:4]):
            try:
                (led / 'brightness').write_text('1' if pattern >> i & 1 else '0')
            except OSError:
                ok = False
        if home is not None:
            for led in leds(half, 'home'):
                try:
                    top = int((led / 'max_brightness').read_text() or 1)
                    (led / 'brightness').write_text(str(top if home else 0))
                except (OSError, ValueError):
                    ok = False
    return ok


def lights_writable(path):
    found = [led for half in halves(path) for led in leds(half, 'player-')]
    return bool(found) and all(os.access(led / 'brightness', os.W_OK) for led in found)


def pattern(choice, player):
    if choice == 'All on':
        return 0b1111
    if choice == 'Off':
        return 0
    return PLAYER_LIGHTS.get(player, 0b0001 if player else 0)


# ----- battery from /sys, for when hidraw cannot be read -----
LEVELS = {'Full': 100, 'High': 75, 'Normal': 50, 'Low': 25, 'Critical': 5, 'Unknown': None}


def battery(path):
    """The lowest battery of a controller's halves, in %, and whether one is charging."""
    levels, charging = [], False
    for half in halves(path):
        found = state_battery(half)
        if found:
            levels.append(found[0])
            charging = charging or found[1]
    return (min(levels), charging) if levels else (None, False)


def state_battery(half):
    m = motion(half)
    if m and m.battery is not None and m.seen and time.monotonic() - m.seen < 3:
        return m.battery, m.charging
    root = str(hid_folder(half))
    for supply in Path('/sys/class/power_supply').glob('nintendo*'):
        try:
            if not os.path.realpath(supply / 'device').startswith(root):
                continue
            level = LEVELS.get((supply / 'capacity_level').read_text().strip())
            status = (supply / 'status').read_text().strip()
            if level is not None:
                return level, status == 'Charging'
        except OSError:
            continue
    return None


def model_kind(model):
    """'left', 'right', 'pair', 'pro' or 'retro' from a stored model name; None for anything not made for the Switch."""
    if model == PAIR_NAME or 'joy-con (l/r)' in (model or '').casefold():
        return 'pair'
    return side(model or '')


def settings(record):
    """A Switch controller's stored settings, with the defaults for what it has none for."""
    own = (record or {}).get('switch')
    own = own if isinstance(own, dict) else {}
    return {**DEFAULTS, **{k: v for k, v in own.items() if k in DEFAULTS}}


def address(path):
    """The Bluetooth address of a half (the driver gives it on a cable too)."""
    try:
        found = (_sys(path) / 'uniq').read_text().strip().upper()
    except OSError:
        return ''
    return found if re.fullmatch(r'(?:[0-9A-F]{2}:){5}[0-9A-F]{2}', found) else ''


def body_colours(kind_, own=None, shell='Its own colours'):
    """What to paint a half or Pro Controller with: (body, buttons, left grip, right grip), each (r, g, b) 0..1."""
    chosen = SHELLS.get(shell)
    default = DEFAULT_COLOURS.get(kind_, DEFAULT_COLOURS['pro'])
    base = chosen or ((own[0], own[1] or default[1]) if own and own[0] else None) or default
    grips = (own[2], own[3]) if own and not chosen and own[2] and own[3] else (base[0], base[0]) if kind_ != 'pro' else PRO_GRIPS
    if kind_ == 'pro' and chosen:
        grips = (chosen[0], chosen[0])
    return tuple(tuple(v / 255 for v in c) for c in (*base, *grips))
