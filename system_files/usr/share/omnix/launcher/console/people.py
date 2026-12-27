#!/usr/bin/python3
"""User profiles: who they are, who is signed in, and which settings are their own.

The first person uses ~/.config/omnix itself; everybody else has a folder in ~/.config/omnix/users. What belongs to the
console (security levels, network, folders, performance, the controllers' names) stays in the first folder and is the
same for all. Nothing here knows about the screen; the launcher's helpers read it as well, while a game runs.

A forgotten lock can be taken off over SSH or from the desktop: python3 people.py --remove-lock "Name"."""
import json
import os
import re
import secrets
import sys
import time
from pathlib import Path

from guard import Pin

ROOT = Path.home() / '.config/omnix'
FILE = ROOT / 'people.json'
LOCKS = ROOT / 'locks'
FIRST = 'main'
NAME, MOST = 20, 12  # the longest name, and the most people

# Settings in system.json that are a person's own, and what they keep about a controller
OWN = ('haptics', 'sounds', 'sound_set', 'sound_volume', 'sound_events',
       'game_haptics', 'menu_order', 'pad_shell', 'paddle_L4', 'paddle_R4', 'overlay', 'overlay_last', 'fps',
       'timing', 'guide')
OWN_PAD = ('dualsense',)
OWN_CONSOLE = ('bindings', 'game_bindings')  # in consoles.json

# A button sequence: buttons by place (gamepad.Router numbers), so that it is the same on every controller
KEYS = (0, 1, 2, 3, 9, 10, 11, 12, 13, 14, 17, 18)
SHORTEST, LONGEST = 6, 12
RATINGS = ('E', 'E10+', 'T', 'M')  # the limits somebody can have, see parental.py
SWITCH = {'ask': 'Ask to switch', 'auto': 'Switch right away', 'off': 'Do nothing'}


def read(path):
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    tmp.replace(path)


def blank():
    return {'id': '', 'name': '', 'admin': False, 'limit': None, 'hide': False, 'unrated': [], 'games': {}, 'avatar': {}, 'pads': []}


def valid_id(ident):
    return isinstance(ident, str) and re.fullmatch(r'[a-z0-9]{1,24}', ident) is not None


class Lock(Pin):
    """What somebody signs in with: a PIN or a button sequence. Kept like the PIN, as a salted hash only, and with the
    same growing wait after wrong tries."""

    @property
    def kind(self):
        return self.data.get('kind', 'pin') if self.is_set else None

    @staticmethod
    def text(buttons):
        return ' '.join(map(str, buttons))

    @staticmethod
    def good(buttons):
        return SHORTEST <= len(buttons) <= LONGEST and all(b in KEYS for b in buttons) and len(set(buttons)) > 1

    def put(self, kind, text):
        self.set(text, kind=kind)


class People:
    """The list, read once by the launcher and again by each helper."""

    def __init__(self):
        data = read(FILE)
        self.list = []
        for p in data.get('people') if isinstance(data.get('people'), list) else []:
            if isinstance(p, dict) and valid_id(p.get('id')) and not self.get(p['id']):
                pads = p.get('pads') if isinstance(p.get('pads'), list) else []
                self.list.append({'id': p['id'], 'name': str(p.get('name') or 'Player')[:NAME], 'admin': p.get('admin') is True,
                                  'avatar': p['avatar'] if isinstance(p.get('avatar'), dict) else {},
                                  'limit': p.get('limit') if p.get('limit') in RATINGS else None, 'hide': p.get('hide') is True,
                                  'unrated': p.get('unrated') is True or [s for s in (p['unrated'] if isinstance(p.get('unrated'), list) else []) if isinstance(s, str)],
                                  'games': {k: {'rule': r['rule'], 'name': str(r.get('name') or 'Game')} for k, r in (
                                      p['games'] if isinstance(p.get('games'), dict) else {}).items()
                                      if isinstance(r, dict) and r.get('rule') in ('allow', 'block')},
                                  'pads': [r for r in pads if isinstance(r, dict) and isinstance(r.get('key'), str)]})
        if not self.get(FIRST):
            self.list.insert(0, {**blank(), 'id': FIRST, 'name': 'Player 1', 'admin': True})
        if not any(p['admin'] for p in self.list):
            self.get(FIRST)['admin'] = True
        self.current = current() if self.get(current()) else FIRST
        self.ask = data.get('ask', True) is not False
        self.switch = data.get('switch') if data.get('switch') in SWITCH else 'ask'

    def save(self):
        write(FILE, {'people': self.list, 'current': self.current, 'ask': self.ask, 'switch': self.switch})

    def get(self, ident):
        return next((p for p in self.list if p['id'] == ident), None)

    @property
    def me(self):
        return self.get(self.current)

    def lock(self, ident):
        return Lock(LOCKS / (ident + '.json'))

    def owner(self, key):
        """Whose controller this is."""
        return next((p for p in self.list if any(r['key'] == key for r in p['pads'])), None) if key else None

    def admins(self):
        return [p for p in self.list if p['admin']]

    def needs_sign_in(self):
        """At start: there is somebody to choose, or whoever was here last has a lock."""
        return self.ask and len(self.list) > 1 or self.lock(self.current).is_set

    # ----- changes -----
    def free_name(self, name, ident=None):
        """The name, or None when it is empty or taken."""
        name = ' '.join(name.split())[:NAME].strip()
        taken = {p['name'].casefold() for p in self.list if p['id'] != ident}
        return name if name and name.casefold() not in taken else None

    def add(self, name, avatar=None):
        name = self.free_name(name)
        if not name or len(self.list) >= MOST:
            return None
        person = {**blank(), 'id': secrets.token_hex(4), 'name': name, 'avatar': avatar or {}}
        folder(person['id']).mkdir(parents=True, exist_ok=True)
        self.list.append(person)
        self.save()
        return person

    def last_admin(self, ident):
        return [p['id'] for p in self.admins()] == [ident]

    def can_delete(self, ident):
        return ident not in (FIRST, self.current) and not self.last_admin(ident)

    def delete(self, ident):
        """Takes the person off the list. Their folder is kept under another name, so a mistake can be put right."""
        if not self.can_delete(ident):
            return False
        self.list.remove(self.get(ident))
        self.save()
        self.lock(ident).clear()
        old = folder(ident)
        if old.is_dir():
            old.replace(old.with_name(f'deleted-{ident}-{int(time.time())}'))
        return True

    def set_admin(self, ident, on):
        if not on and self.last_admin(ident):
            return False
        self.get(ident)['admin'] = on
        self.save()
        return True

    def adopt_pin(self):
        """The Security page had a PIN of its own until December 2026. It becomes the first administrator's lock, if they have none."""
        old = ROOT / 'pin.json'
        data = read(old)
        if not data.get('hash'):
            return
        if not any(self.lock(p['id']).is_set for p in self.admins()):
            write(ROOT / 'locks' / (self.admins()[0]['id'] + '.json'), {**data, 'kind': 'pin'})
        old.replace(ROOT / 'pin.json.replaced')

    def link(self, ident, key, name):
        """A controller signs in one person."""
        for p in self.list:
            p['pads'] = [r for r in p['pads'] if r['key'] != key]
        self.get(ident)['pads'].append({'key': key, 'name': name})
        self.save()

    def unlink(self, ident, key):
        person = self.get(ident)
        person['pads'] = [r for r in person['pads'] if r['key'] != key]
        self.save()


def current():
    ident = read(FILE).get('current')
    return ident if valid_id(ident) and (ident == FIRST or (ROOT / 'users' / ident).is_dir()) else FIRST


def folder(ident=None):
    """Where a person's own files are; without an id, those of whoever is signed in."""
    ident = ident or current()
    return ROOT if ident == FIRST else ROOT / 'users' / ident


# ----- files that hold both the console's settings and a person's own -----
def split(values, names):
    return {k: v for k, v in values.items() if k not in names}, {k: v for k, v in values.items() if k in names}


def load_prefs():
    """system.json as the person signed in sees it."""
    shared, mine = read(ROOT / 'system.json'), folder()
    if mine == ROOT:
        return shared
    own = read(mine / 'prefs.json')
    shared, _ = split(shared, OWN)
    extra = own.pop('pads', {})
    names = shared.get('pad_names')
    for key, record in names.items() if isinstance(names, dict) else ():
        for field in OWN_PAD:
            record.pop(field, None)
        record.update(split(extra.get(key) or {}, OWN_PAD)[1])
    return {**shared, **split(own, OWN)[1]}


def save_prefs(prefs):
    mine = folder()
    if mine == ROOT:
        write(ROOT / 'system.json', prefs)
        return
    prefs = json.loads(json.dumps(prefs))
    shared, own = split(prefs, OWN)
    first = read(ROOT / 'system.json')
    before = first.get('pad_names') if isinstance(first.get('pad_names'), dict) else {}
    own['pads'] = {}
    for key, record in (shared.get('pad_names') or {}).items():
        shared['pad_names'][key], personal = split(record, OWN_PAD)
        if personal:
            own['pads'][key] = personal
        shared['pad_names'][key].update(split(before.get(key) or {}, OWN_PAD)[1])
    write(mine / 'prefs.json', own)  # before system.json: a running game follows that file's time
    write(ROOT / 'system.json', {**shared, **split(first, OWN)[1]})


def merge_consoles(shared):
    """consoles.json with this person's own button mappings in place of the first person's."""
    mine = folder()
    if mine == ROOT:
        return shared
    own = read(mine / 'mappings.json')
    out = {system: split(values, OWN_CONSOLE)[0] for system, values in shared.items()}
    for system, values in own.items():
        if isinstance(values, dict):
            out.setdefault(system, {}).update(split(values, OWN_CONSOLE)[1])
    return {system: values for system, values in out.items() if values}


def split_consoles(system, values, shared):
    """Keeps the mappings of one console in this person's folder; returns what belongs in consoles.json."""
    mine = folder()
    if mine == ROOT:
        return values
    common, personal = split(values or {}, OWN_CONSOLE)
    own = read(mine / 'mappings.json')
    if personal:
        own[system] = personal
    else:
        own.pop(system, None)
    write(mine / 'mappings.json', own)
    return {**common, **split(shared.get(system) or {}, OWN_CONSOLE)[1]}


if __name__ == '__main__':
    everyone = People()
    if len(sys.argv) == 3 and sys.argv[1] == '--remove-lock':
        found = next((p for p in everyone.list if p['name'].casefold() == sys.argv[2].casefold()), None)
        if not found:
            sys.exit('There is no profile with that name. Run this without arguments for the list.')
        everyone.lock(found['id']).clear()
        print(f"{found['name']} can sign in without a PIN or button sequence now.")
    else:
        for p in everyone.list:
            print(p['name'], '· Administrator' if p['admin'] else '', '· ' + {'pin': 'PIN', 'sequence': 'Button sequence'}[
                everyone.lock(p['id']).kind] if everyone.lock(p['id']).is_set else '')
