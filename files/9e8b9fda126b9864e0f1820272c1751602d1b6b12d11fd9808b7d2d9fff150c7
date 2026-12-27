"""Ways to start a game that is not installed; favorites, collections and play history of the person signed in."""
import json
import time
from pathlib import Path

import people
from storage import title_id

# How a game that is not installed starts.
MODES = {
    'install': ('Install', 'Copies it to this console. Then it plays from here.'),
    'stream': ('Play While Installing', 'Starts now from the network share and installs meanwhile.'),
    'share': ('Play Without Installing', 'Runs from the network share. Nothing is copied.'),
}
MODE_ORDER = ('install', 'stream', 'share')
RISK = ('It is recommended to install this game to the system. '
        'Running this game may cause instability and crashes for some games.')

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


class Collections:
    """The groups of games somebody made, and which collections (also the ones that fill themselves) are on Home."""

    def __init__(self):
        data = _load('collections.json', {})
        self.items = [{**c, 'games': [g for g in c.get('games') or [] if isinstance(g, dict) and g.get('system') and g.get('path')]}
                      for c in data.get('items') or [] if isinstance(c, dict) and c.get('id') and c.get('name')]
        self.pinned = [p for p in data.get('pinned') or [] if isinstance(p, str)]
        self.hidden = {(g['system'], g['path']) for g in data.get('hidden') or [] if isinstance(g, dict) and g.get('system') and g.get('path')}

    def save(self):
        _save('collections.json', {'items': self.items, 'pinned': self.pinned,
                                   'hidden': [{'system': s, 'path': p} for s, p in sorted(self.hidden)]})

    def is_hidden(self, system, game):
        """Hidden titles show only in the Library's filter Hidden, in Favorites and in the collections they were put in."""
        return (system, game.get('path')) in self.hidden

    def hide(self, system, game):
        """Hide a title or bring it back; True when it is hidden now."""
        self.hidden ^= {(system, game['path'])}
        self.save()
        return self.is_hidden(system, game)

    def get(self, ident):
        return next((c for c in self.items if c['id'] == ident), None)

    def add(self, name):
        """A new, empty one; returns its id."""
        n = 1
        while self.get(f'c{n}') or f'c{n}' in self.pinned:
            n += 1
        self.items.append({'id': f'c{n}', 'name': name[:60], 'games': []})
        self.save()
        return f'c{n}'

    def rename(self, ident, name):
        self.get(ident)['name'] = name[:60]
        self.save()

    def delete(self, ident):
        self.items = [c for c in self.items if c['id'] != ident]
        self.pinned = [p for p in self.pinned if p != ident]
        self.save()

    def pin(self, ident, on=True):
        self.pinned = [p for p in self.pinned if p != ident] + [ident] * on
        self.save()

    def keys(self, ident):
        """{(system, path)} of its games."""
        found = self.get(ident)
        return {(g['system'], g['path']) for g in found['games']} if found else set()

    def has(self, ident, system, game):
        return (system, game.get('path')) in self.keys(ident)

    def toggle(self, ident, system, game):
        """Put a game in or take it out; True when it is in it now."""
        games = self.get(ident)['games']
        i = next((i for i, g in enumerate(games) if (g['system'], g['path']) == (system, game['path'])), None)
        if i is None:
            games.append({'system': system, 'path': game['path'], 'name': game.get('name', ''), 'added': time.time()})
        else:
            del games[i]
        self.save()
        return i is None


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

    def arrange(self, items):
        """Manual order from here on, starting with the order of `items`: [(system, game)]."""
        place = {(system, game['path']): n for n, (system, game) in enumerate(items)}
        self.items.sort(key=lambda i: place.get((i['system'], i['path']), len(place)))
        self.sort = 'manual'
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
