"""How long each button is held: security levels, what every button is set to, and the PIN that protects Critical.

A button is (id, name, default level). Its level gives the time and the colour of its halo; either can be overridden
for one button. Nothing here knows about the screen."""
import copy
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

import renames

FOLDER = Path.home() / '.config/omnix'
SAFE = 2  # seconds: a Critical button quicker than this needs an administrator's lock
# 0 (off) to 2 seconds: steps of 0.05 up to half a second, then 0.1 up to one, then quarters
FINE = tuple(sorted({i / 20 for i in range(11)} | {i / 10 for i in range(5, 11)} | {i / 4 for i in range(9)}))
SECONDS = tuple(range(11))                          # 0 (off) to 10 seconds
MIXED = FINE + tuple(range(3, 11))
COLORS = {'Red': (.97, .27, .25), 'Orange': (1, .52, .16), 'Amber': (1, .74, .18), 'Yellow': (.98, .92, .30),
          'Green': (.30, .82, .46), 'Teal': (.20, .80, .78), 'Blue': (.30, .60, 1), 'Purple': (.68, .46, 1),
          'Pink': (1, .46, .74), 'White': (.95, .97, 1)}
BUILT_IN = {
    'critical': {'name': 'Critical', 'secs': 5, 'color': 'Red',
                 'about': 'Could break the console, the interface, the system or its software'},
    'risky': {'name': 'Risky', 'secs': 2, 'color': 'Amber', 'about': 'Best left to the owner of this console'},
    'normal': {'name': 'Normal', 'secs': .25, 'color': 'Green', 'about': 'Stops accidental and repeated presses'}}
QUICK = {'press.type': 0}  # typing on the on-screen keyboard: no delay until one is chosen
for _level in BUILT_IN.values():
    _level['chaser'] = None  # the line that runs around a held button: None is the colour of the halo
NAME, ABOUT = 24, 80  # longest name and description
HALOS = {'all': 'Every button', 'focus': 'Only the selected button', 'off': 'Off'}


def steps(level):
    return {'critical': SECONDS, 'normal': FINE}.get(level, MIXED)


def span(secs):
    """0.25 -> '0.25 seconds', 0 -> 'Off'."""
    return 'Off' if not secs else f'{secs:g} second' + ('' if secs == 1 else 's')


def _save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(data, f)
    tmp.replace(path)


def _load(path):
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


class Guard:
    def __init__(self, folder=FOLDER):
        self.path = folder / 'buttons.json'
        data = _load(self.path)
        saved = data.get('levels') if isinstance(data.get('levels'), dict) else {}
        self.levels = copy.deepcopy(BUILT_IN)
        for key, level in saved.items():
            if not isinstance(level, dict):
                continue
            kept = self.levels.setdefault(key, {'name': 'Custom', 'secs': 1, 'color': 'Blue', 'chaser': None, 'about': ''})
            if level.get('secs') in steps(key) and not isinstance(level.get('secs'), bool):
                kept['secs'] = level['secs']
            if level.get('color') in COLORS:
                kept['color'] = level['color']
            if level.get('chaser') in COLORS:
                kept['chaser'] = level['chaser']
            if isinstance(level.get('name'), str) and level['name'].strip():
                kept['name'] = level['name'].strip()[:NAME]
            if isinstance(level.get('about'), str) and level['about'] != 'Your own level':  # what new ones used to say
                kept['about'] = level['about'].strip()[:ABOUT]
        buttons = data.get('buttons') if isinstance(data.get('buttons'), dict) else {}
        self.buttons = {}
        for ident, b in buttons.items():
            if isinstance(b, dict) and b.get('default') in BUILT_IN:
                level = b.get('level') if b.get('level') in self.levels else None
                secs = b.get('secs') if b.get('secs') in steps(level or b['default']) else None
                if level or secs is not None:
                    if renames.now(ident) != ident and renames.now(ident) in buttons:
                        continue  # chosen again under its new name
                    self.buttons[renames.now(ident)] = {'name': str(b.get('name') or ident), 'default': b['default'], 'level': level,
                                           'secs': secs}
        self.halos = data.get('halos') if data.get('halos') in HALOS else 'all'

    def save(self):
        _save(self.path, {'levels': self.levels, 'buttons': self.buttons, 'halos': self.halos})

    def level(self, button):
        own = self.buttons.get(button[0]) or {}
        return own.get('level') or button[2]

    def seconds(self, button):
        own = self.buttons.get(button[0]) or {}
        if own.get('secs') is not None:
            return own['secs']
        return QUICK.get(button[0], self.levels[self.level(button)]['secs']) if not own.get('level') else \
            self.levels[own['level']]['secs']

    def color(self, level):
        return COLORS[self.levels[level]['color']]

    def chaser(self, level):
        return COLORS[self.levels[level]['chaser'] or self.levels[level]['color']]

    # ----- changing things -----
    def preview(self, change):
        """What `change(guard)` would give, as a copy, and whether it weakens a Critical button."""
        new = copy.copy(self)
        new.levels, new.buttons = copy.deepcopy(self.levels), copy.deepcopy(self.buttons)
        change(new)
        old_s, new_s = self.levels['critical']['secs'], new.levels['critical']['secs']
        weaker = new_s < SAFE and new_s < old_s
        for ident in {*self.buttons, *new.buttons}:
            entry = self.buttons.get(ident) or new.buttons[ident]
            button = (ident, entry['name'], entry['default'])
            if self.level(button) == 'critical':
                secs = new.seconds(button)
                weaker = weaker or new.level(button) != 'critical' or secs < SAFE and secs < self.seconds(button)
        return new, weaker

    def apply(self, change):
        change(self)
        self.save()

    def set_button(self, button, level=None, secs=None):
        """level and secs: None follows the default level and the level's own time."""
        if level == button[2]:
            level = None
        if secs is not None and secs not in steps(level or button[2]):
            secs = None
        if level is None and secs is None:
            self.buttons.pop(button[0], None)
        else:
            self.buttons[button[0]] = {'name': button[1], 'default': button[2], 'level': level, 'secs': secs}

    def add_level(self, name):
        n = 1
        while f'custom{n}' in self.levels:
            n += 1
        used = {v['color'] for v in self.levels.values()}
        self.levels[f'custom{n}'] = {'name': name, 'secs': 1, 'about': '', 'chaser': None,
                                     'color': next((c for c in ('Blue', 'Purple', 'Pink', 'Teal', *COLORS) if c not in used), 'Blue')}
        return f'custom{n}'

    def reset_level(self, key):
        self.levels[key] = dict(BUILT_IN[key])

    def delete_level(self, key):
        if key not in BUILT_IN and self.levels.pop(key, None):
            self.buttons = {i: b for i, b in self.buttons.items() if b['level'] != key}


class Pin:
    """4 to 8 digits, kept only as a salted scrypt hash. After 5 wrong tries each new one has to wait, longer every time."""
    FREE_TRIES = 5

    def __init__(self, path):
        self.path = path
        self.data = _load(path)

    @staticmethod
    def valid(text):
        return text.isascii() and text.isdigit() and 4 <= len(text) <= 8

    @staticmethod
    def _hash(text, salt):
        return hashlib.scrypt(text.encode(), salt=salt, n=2 ** 14, r=8, p=1).hex()

    @property
    def is_set(self):
        return isinstance(self.data.get('hash'), str) and isinstance(self.data.get('salt'), str)

    def wait(self):
        """Seconds before another try is allowed."""
        left = self.data.get('until', 0) - time.time()
        return max(0, min(3600, int(left + .999)))

    def set(self, text, **more):
        salt = secrets.token_bytes(16)
        self.data = {'salt': salt.hex(), 'hash': self._hash(text, salt), **more}
        _save(self.path, self.data)

    def clear(self):
        self.data = {}
        self.path.unlink(missing_ok=True)

    def check(self, text):
        if not self.is_set or self.wait():
            return False
        if text.isascii() and hmac.compare_digest(self._hash(text, bytes.fromhex(self.data['salt'])), self.data['hash']):
            if self.data.pop('wrong', 0):
                self.data.pop('until', None)
                _save(self.path, self.data)
            return True
        self.data['wrong'] = wrong = self.data.get('wrong', 0) + 1
        if wrong >= self.FREE_TRIES:
            self.data['until'] = time.time() + min(3600, 30 * 2 ** (wrong - self.FREE_TRIES))
        _save(self.path, self.data)
        return False
