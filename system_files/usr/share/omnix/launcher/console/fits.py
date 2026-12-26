"""Does a controller have the buttons that a console needs? Asked before a game starts.

A console has buttons that almost every game uses and some that only a few do. When one of the first is missing the person
is asked; the others are only mentioned. What a controller has comes from the controller itself: a Joy-Con held sideways
from nintendo.py, everything else from SDL's description of it or from the kernel. What is not known is never a reason to
stop a game. Switch games say themselves which controllers they take; that is read from the emulator's log."""
import re
from pathlib import Path

import gamepad
import nintendo
import people
from console_preferences import INPUT_NAMES
from controller_adapters import RYUJINX, SWITCH_TYPES, play_as
from controller_layouts import DIRECTIONS, STICK_DIRECTIONS, layout_for
from controller_slots import automatic_limit, default_assignments, facts, player_limit

RULES = {'ask': 'Ask first', 'stop': 'Do not start it', 'off': 'Start it anyway'}
LEAVE_OUT = 'OMNIX_LEAVE_OUT'  # keys of controllers that a game has to do without

# ----- what a console needs: (what almost every game uses, what some use) -----
# faces by where they are: south, east, west, north. dpad, left and right (sticks) stand for four directions each.
FACES = 'south east west north '
NES = 'south east dpad start select', ''
SNES = FACES + 'dpad lb rb start select', ''
MODERN = FACES + 'dpad left right lb rb lt rt start select', 'l3 r3'
SEGA = 'south east west dpad start', 'north lb rb select'  # A, B, C as RetroArch has them; X, Y, Z came later
ENGINE = 'south east dpad start select', 'west north lb rb'
ARCADE = ENGINE
NEEDS = {
    'nestopia': NES, 'snes9x': SNES, 'sameboy': NES, 'mgba': (NES[0], 'lb rb'),
    'blastem': ('south east rb dpad start', 'west north lb'),
    'rmg': ('south west left right lt rb start', 'dpad lb'),
    'dolphin': (FACES + 'left right lt rt rb start', 'dpad'),
    'primehack': ('south east left right lt', 'west north dpad rb start select'),
    'cemu': MODERN, 'ryujinx': MODERN, 'pcsx2': MODERN, 'rpcs3': MODERN, 'shadps4': MODERN, 'kyty': MODERN,
    'duckstation': (FACES + 'dpad lb rb lt rt start select', 'left right l3 r3'),
    'xemu': (FACES + 'dpad left right lt rt start', 'lb rb select l3 r3'),
    'xenia': (FACES + 'dpad left right lb rb lt rt start', 'select l3 r3'),
    'flycast': (FACES + 'left lt rt start', 'dpad'),
    'melonds': (SNES[0], 'right r3'),
    'azahar': (FACES + 'left lb rb start', 'dpad select lt rt right r3'),
    'ppsspp': (FACES + 'dpad left lb rb start select', ''),
    'vita3k': (FACES + 'dpad left right lb rb start select', ''),
}
WII = 'south east dpad right start select', 'west north left rb lt'
SYSTEMS = {  # by console: arcade boards in flycast, and what RetroArch or ares runs
    **dict.fromkeys(('naomi', 'naomi2', 'atomiswave', 'naomigd'), ('south east left start', 'west north lt rt dpad')),
    **dict.fromkeys(('nes', 'famicom', 'fds', 'gb', 'gbc'), NES), **dict.fromkeys(('snes', 'sfc', 'snesna', 'satellaview', 'sufami'), SNES),
    'gba': (NES[0], 'lb rb'),
    **dict.fromkeys(('mastersystem', 'mark3', 'gamegear'), ('south east dpad start', '')),
    **dict.fromkeys(('megacd', 'megacdjp', 'megadrivejp', 'segacd', 'sega32x', 'sega32xjp', 'sega32xna'), SEGA),
    'genesis': NEEDS['blastem'], 'megadrive': NEEDS['blastem'],
    **dict.fromkeys(('pcengine', 'pcenginecd', 'tg16', 'tg-cd', 'supergrafx'), ENGINE),
    **dict.fromkeys(('arcade', 'cps', 'cps1', 'cps2', 'cps3', 'fba', 'fbneo', 'stv'), ARCADE),
    **dict.fromkeys(('neogeo', 'neogeocd', 'neogeocdjp'), (FACES + 'dpad start select', '')),
    **dict.fromkeys(('saturn', 'saturnjp'), (FACES + 'lb rb dpad start', 'lt rt')),
    '3do': ('south east west lb rb dpad start select', ''),
    'n64': NEEDS['rmg'], 'n64dd': NEEDS['rmg'],
}
ORDER = (*FACES.split(), 'dpad', 'left', 'right', 'lb', 'rb', 'lt', 'rt', 'l3', 'r3', 'select', 'start')
PLAIN = {'dpad': 'D-pad', 'left': 'left stick', 'right': 'right stick', 'l3': 'left stick press', 'r3': 'right stick press'}
SONY = {'l3': 'L3', 'r3': 'R3'}
PARTS = {'dpad': DIRECTIONS, 'left': STICK_DIRECTIONS[0], 'right': STICK_DIRECTIONS[1]}


def rule(prefs):
    return prefs.get('pad_rule') if prefs.get('pad_rule') in RULES else 'ask'


def needs(system, adapter):
    """(every, some) as tuples of controls, or None where it is not known."""
    if system == 'wii' and adapter == 'dolphin':
        found = WII
    elif adapter in ('retroarch', 'ares', 'flycast'):
        found = SYSTEMS.get(system, NEEDS.get(adapter))
    else:
        found = NEEDS.get(adapter)
    return found and tuple(tuple(part.split()) for part in found)


def digital(system, adapter):
    """The console has a D-pad and no stick: a controller without a D-pad can steer with its stick."""
    found = needs(system, adapter)
    return bool(found) and 'dpad' in found[0] and 'left' not in found[0] + found[1]


def label(control, system, adapter, title=''):
    """The console's own name for it."""
    _, layout = layout_for(system, adapter, title)
    name = '' if control in ('dpad', 'left', 'right') and layout.get(control) in ('D-pad', 'Left stick', 'Right stick') else layout.get(control)
    if not name and adapter in ('duckstation', 'pcsx2', 'rpcs3', 'shadps4', 'kyty'):
        name = SONY.get(control)
    return name or PLAIN.get(control) or control.upper()


# ----- what a controller has -----
ALL = frozenset(INPUT_NAMES) - {'l4', 'r4'}
LEFT_STICK, RIGHT_STICK = (frozenset(part) for part in STICK_DIRECTIONS)
SDL_NAMES = {'a': 'south', 'b': 'east', 'x': 'west', 'y': 'north', 'back': 'select', 'guide': 'guide', 'start': 'start',
             'leftstick': 'l3', 'rightstick': 'r3', 'leftshoulder': 'lb', 'rightshoulder': 'rb', 'lefttrigger': 'lt',
             'righttrigger': 'rt', 'dpup': 'up', 'dpdown': 'down', 'dpleft': 'left', 'dpright': 'right', 'paddle1': 'r4', 'paddle2': 'l4'}
STICK_AXES = {'leftx': ('lx-', 'lx+'), 'lefty': ('ly-', 'ly+'), 'rightx': ('rx-', 'rx+'), 'righty': ('ry-', 'ry+')}


def alone(kind):
    """One Joy-Con held sideways."""
    return frozenset(INPUT_NAMES[i] for i in nintendo.SIDEWAYS[kind].values() if i < 15) | LEFT_STICK


def by_sdl(mapping):
    """SDL's description of a controller, like 'guid,name,a:b0,leftx:a0,…' -> what it has."""
    out = set()
    for part in mapping.split(',')[2:]:
        name, _, source = part.partition(':')
        if not source or name in ('platform', 'crc', 'type', 'hint', 'sdk', 'face'):
            continue
        half, name = (name[0], name[1:]) if name[:1] in '+-' else ('', name)
        if name in STICK_AXES:
            out.update(d for d in STICK_AXES[name] if not half or d[-1] == half)
        elif name in SDL_NAMES:
            out.add(SDL_NAMES[name])
    return frozenset(out)


def by_kernel(path):
    """What the bridge can read from an event device by itself; None when its buttons have no names."""
    from evdev import ecodes as E
    about = facts(path)
    keys, axes = set(about.keys), set(about.axes)
    if E.BTN_SOUTH not in keys:
        return None
    out = {INPUT_NAMES[i] for i, code in enumerate(gamepad.RAW[:15]) if code in keys}
    if E.ABS_HAT0X in axes:
        out |= set(DIRECTIONS)
    x, y, rx, ry, lt, rt = gamepad.axes_of(axes)
    for both, names in (((x, y), LEFT_STICK), ((rx, ry), RIGHT_STICK)):
        if set(both) <= axes:
            out |= names
    switch = nintendo.kind(path)
    out |= {name for name, axis, key in (('lt', lt, E.BTN_TL2), ('rt', rt, E.BTN_TR2)) if axis in axes or switch and key in keys}
    return frozenset(out)


def has(path):
    """The names of INPUT_NAMES that can be pressed on it, or None when that is not known."""
    kind = nintendo.kind(path)
    if kind in ('left', 'right'):
        return alone(kind)
    if kind in ('pair', 'pro'):
        return ALL
    if not kind and path in gamepad.MAPPINGS:
        return by_sdl(gamepad.MAPPINGS[path]) or None
    try:
        return by_kernel(path)
    except (OSError, SystemError):
        return None


# ----- both together -----
def missing(system, adapter, there, bindings=None, stick_dpad=False, title=''):
    """(what almost every game uses, what some use) that cannot be pressed, in the console's words.
    bindings: what this person or game has moved to another button. Something taken off on purpose is not missing."""
    wanted = needs(system, adapter)
    if not wanted or there is None:
        return (), ()
    bindings = bindings or {}
    steer = stick_dpad or digital(system, adapter)
    twin = dict(zip(DIRECTIONS, STICK_DIRECTIONS[0]))

    def works(control):
        source = bindings.get(control, control)
        return (source is None or source in there or any(p in there and bindings.get(p) == control for p in ('l4', 'r4'))
                or steer and twin.get(control) in there)
    lost = [[c for c in ORDER if c in part and not all(works(x) for x in PARTS.get(c, (c,)))] for part in wanted]
    return tuple(tuple(dict.fromkeys(label(c, system, adapter, title) for c in part)) for part in lost)


def words(names, most=6):
    """'L2, R2 and right stick'"""
    names = list(names)
    if len(names) > most:
        names = names[:most - 1] + [f'{len(names) - most + 1} more']
    return ' and '.join(filter(None, (', '.join(names[:-1]), names[-1]))) if names else ''


def seats(pads, system, adapter, saved, active=''):
    """({port: controller}, automatic) as controller_runtime will have it."""
    by_key = {pad.key: pad for pad in pads}
    limit = player_limit(system, adapter) or 2
    chosen = {int(port): record['key'] for port, record in saved.items() if port.isdecimal() and int(port) <= limit}
    if chosen:
        return {port: by_key[key] for port, key in sorted(chosen.items()) if key in by_key}, False
    first = default_assignments(pads, automatic_limit(system, adapter) or limit, active)
    return {int(port): by_key[record['key']] for port, record in first.items()}, True


# ----- Switch games -----
STYLE = re.compile(rb'SetSupportedNpadStyleSet[^\n]*?type: ([A-Za-z, ]+)')
SINGLE = {'JoyconLeft', 'JoyconRight'}
KNOWN = {'super mario party': SINGLE}


class Styles:
    """Which controllers every Switch game takes, as the game itself told the emulator: {game: [Ryujinx's names]}."""
    def __init__(self):
        self.path = people.ROOT / 'switch_pads.json'
        self.data = people.read(self.path)

    def of(self, key, name=''):
        """A set of names, or None while it is not known."""
        found = self.data.get(key)
        if isinstance(found, list) and found and all(isinstance(x, str) for x in found):
            return set(found)
        return KNOWN.get(name.casefold().strip())

    def takes(self, key, name, kind):
        """Whether the game can be played with this kind of controller (one of nintendo.py; None is any other)."""
        return bool(play_as(kind, self.of(key, name) or ()))

    def learn(self, key, since, folder=None):
        """After a game: what it said in the log that was written since then. A game may ask for less for a while (a page
        for one player), so everything it ever took counts."""
        said = set()
        for log in (folder or RYUJINX / 'Logs').glob('*.log'):
            try:
                if log.stat().st_mtime < since:
                    continue
                for names in STYLE.findall(log.read_bytes()):
                    said.update(x.strip() for x in names.decode().split(','))
            except OSError:
                continue
        said &= set(SWITCH_TYPES.values()) | {'Handheld'}
        old = self.data.get(key)
        together = sorted(said | set(old if isinstance(old, list) else ()))
        if said and together != old:
            self.data[key] = together
            people.write(self.path, self.data)
        return said
