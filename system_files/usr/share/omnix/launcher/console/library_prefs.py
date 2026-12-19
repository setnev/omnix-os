"""Launch modes for games on a network share, favorites and play history, of the person signed in."""
import json
import time
from pathlib import Path

import people
from storage import title_id

# How a game that is only on the network share starts.
MODES = {
    'share': ('Play from share', 'Runs from the network share. Nothing is copied.'),
    'copy': ('Copy then play', 'Copies it to Cached Games first, then starts it.'),
    'stream': ('Play while copying', 'Starts from the share and copies it to Cached Games meanwhile.'),
}
MODE_ORDER = ('share', 'copy', 'stream')

LAYOUTS = {'strip': 'Cover strip', 'grid': 'Grid', 'list': 'List', 'grouped': 'Grouped by console'}
SORTS = {'name': 'Name', 'console': 'Console', 'recent': 'Recently played', 'most': 'Most played',
         'added': 'Date added', 'manual': 'Manual order'}


def _load(name, default):
    try:
        value = json.loads((people.folder() / name).read_text())
        return value if isinstance(value, type(default)) else default
    except (OSError, ValueError):
        return default


def _save(name, data):
    path = people.folder() / name
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False))
    tmp.replace(path)


def mode_label(mode):
    return MODES[mode][0] if mode in MODES else 'Ask each time'


class LaunchPrefs:
    """The console-wide launch mode for share games and each game's own choice.

    Console default: None (ask each time) or a mode. A game's value: missing (follow the console default),
    'ask' (always ask) or a mode."""

    def __init__(self):
        data = _load('launch.json', {})
        self.default = data.get('default') if data.get('default') in MODES else None
        self.titles = {k: v for k, v in data.get('titles', {}).items() if v in MODES or v == 'ask'}

    def save(self):
        _save('launch.json', {'default': self.default, 'titles': self.titles})

    def mode_for(self, key):
        """The mode Play uses, or None when the player is asked."""
        value = self.titles.get(key)
        if value == 'ask':
            return None
        return value or self.default

    def title_setting(self, key):
        return self.titles.get(key)

    def set_title(self, key, value):
        if value is None:
            self.titles.pop(key, None)
        else:
            self.titles[key] = value
        self.save()

    def set_default(self, mode):
        self.default = mode if mode in MODES else None
        self.save()

    def title_label(self, key):
        value = self.titles.get(key)
        if value == 'ask':
            return 'Ask each time'
        if value in MODES:
            return MODES[value][0]
        return 'Console default · ' + mode_label(self.default)


class Favorites:
    """Favorite games (their order is the manual order), the screen's layout and sorting, and play history."""

    def __init__(self):
        data = _load('favorites.json', {})
        self.items = [i for i in data.get('items', []) if isinstance(i, dict) and i.get('system') and i.get('path')]
        self.layout = data.get('layout') if data.get('layout') in LAYOUTS else 'grid'
        self.sort = data.get('sort') if data.get('sort') in SORTS else 'name'
        self.history = _load('history.json', {})

    def save(self):
        _save('favorites.json', {'items': self.items, 'layout': self.layout, 'sort': self.sort})

    def index(self, system, path):
        return next((i for i, item in enumerate(self.items) if item['system'] == system and item['path'] == path), None)

    def has(self, system, game):
        return bool(game) and self.index(system, game.get('path')) is not None

    def toggle(self, system, game):
        """Add or remove a favorite; returns True when it is now a favorite."""
        i = self.index(system, game['path'])
        if i is None:
            self.items.append({'system': system, 'path': game['path'], 'name': game.get('name', ''), 'added': time.time()})
        else:
            del self.items[i]
        self.save()
        return i is None

    def move(self, system, path, delta):
        i = self.index(system, path)
        if i is None:
            return
        j = max(0, min(len(self.items) - 1, i + delta))
        if i != j:
            self.items.insert(j, self.items.pop(i))
            self.save()

    def cycle_layout(self):
        keys = list(LAYOUTS)
        self.layout = keys[(keys.index(self.layout) + 1) % len(keys)]
        self.save()

    def cycle_sort(self):
        keys = list(SORTS)
        self.sort = keys[(keys.index(self.sort) + 1) % len(keys)]
        self.save()

    def played(self, key):
        row = self.history.get(key) or {}
        self.history[key] = dict(row, last=time.time(), count=int(row.get('count', 0)) + 1)
        self.history[key].pop('hidden', None)
        _save('history.json', self.history)

    def recent(self, key):
        """Whether a game belongs on the Recently played lists."""
        row = self.history.get(key) or {}
        return bool(row.get('last')) and not row.get('hidden')

    def forget_recent(self, key):
        """Take a game off those lists until it is played again. Its play time and count stay."""
        if self.recent(key):
            self.history[key]['hidden'] = True
            _save('history.json', self.history)

    def add_time(self, key, seconds):
        """Add a finished session's length to the title's play time."""
        if seconds < 5:
            return
        row = self.history.setdefault(key, {'last': time.time(), 'count': 1})
        row['seconds'] = int(row.get('seconds', 0) + seconds)
        _save('history.json', self.history)

    def seconds(self, key):
        return int((self.history.get(key) or {}).get('seconds', 0))

    def stats(self, system, game):
        row = self.history.get(title_id(system, game)) or {}
        return row.get('last', 0), row.get('count', 0)

    def ordered(self, resolve, console_name):
        """[(system, game)] in display order. resolve(system, path) gives the library's game or None (the share may
        be offline: the saved name stands in). The grouped layout keeps each console's games together."""
        rows = []
        for n, item in enumerate(self.items):
            game = resolve(item['system'], item['path']) or {'name': item.get('name') or Path(item['path']).stem,
                                                             'path': item['path'], 'art': {}, 'missing': True}
            rows.append((n, item, item['system'], game))
        sort = self.sort

        def key(row):
            n, item, system, game = row
            name = game.get('name', '').casefold()
            last, count = self.stats(system, game)
            return {'name': (name,), 'console': (console_name(system).casefold(), name), 'recent': (-last, name),
                    'most': (-count, -last, name), 'added': (-item.get('added', 0), name), 'manual': (n,)}[sort]
        rows.sort(key=key)
        if self.layout == 'grouped':
            order = {}
            for row in rows:
                order.setdefault(row[2], len(order))
            rows.sort(key=lambda row: (console_name(row[2]).casefold(), order[row[2]]) if sort == 'console' else order[row[2]])
        return [(system, game) for _, _, system, game in rows]


def ago(ts):
    if not ts:
        return 'Never played'
    days = int((time.time() - ts) // 86400)
    if days <= 0:
        return 'Played today'
    if days == 1:
        return 'Played yesterday'
    if days < 30:
        return f'Played {days} days ago'
    return 'Played ' + time.strftime('%b %-d, %Y', time.localtime(ts))
