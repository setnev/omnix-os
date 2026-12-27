"""What the Home shelves and the Library page show: pure functions over the library, history and favorites."""
import os
import re
import threading
import time
from pathlib import Path

# Whether a game can start, in the same words on every page.
OFFLINE, NEEDS, GONE = 'Installed', 'Not Installed', 'Network share not connected'
SHOW = {'all': 'All games', 'local': OFFLINE, 'share': NEEDS,
        'favorites': 'Favorites', 'unplayed': 'Not played yet', 'played': 'Played', 'hidden': 'Hidden'}
SORT = {'name': 'Name', 'recent': 'Recently played', 'most': 'Most played', 'time': 'Play time',
        'year': 'Release year', 'console': 'Console', 'added': 'Recently added'}
ALL = '*'
SHELF_TITLES = {'Recently played': 'Recently Played', 'Consoles': 'Browse by Console', 'Recently added': 'Recently Added', 'Cached games': OFFLINE}
STARTER = 'Jump in: '  # in place of Recently Played until something has been played


def versions(paths):
    """What tells files of the same game apart: {path: 'Rev A'}, from the notes in brackets in their names."""
    notes = {p: [n for n in re.findall(r'[(\[]([^()\[\]]+)[)\]]', Path(p).name)
                 if not re.fullmatch(r'[A-Z][a-z](-[A-Z][A-Za-z]+)?([,+][A-Z][a-z](-[A-Z][A-Za-z]+)?)+', n)] for p in paths}
    same = set.intersection(*(set(n) for n in notes.values())) if notes else set()
    out = {p: ' · '.join([n for n in found if n not in same] or found) for p, found in notes.items()}
    if len(set(out.values())) < len(out) or not all(out.values()):
        out = {p: Path(p).stem for p in paths}
    return out


def own_game(game):
    """On this console without having been copied, so it needs no network share."""
    return game.get('external') is False and 'steam' not in game.get('spec', {})


def duration(seconds):
    seconds = int(seconds)
    if seconds < 60:
        return 'Less than a minute' if seconds else 'None yet'
    hours, minutes = divmod(seconds // 60, 60)
    if not hours:
        return f'{minutes} min'
    return f'{hours} h {minutes} min' if hours < 10 and minutes else f'{hours} h'


class Query:
    """The Library page's console tab, search text, filters and sort."""

    def __init__(self):
        self.console = ALL
        self.text = ''
        self.show = 'all'
        self.genre = None
        self.sort = 'name'
        self.collection = None  # the id of a collection somebody made

    def active(self):
        return [label for label in (
            f'“{self.text}”' if self.text else '',
            SHOW[self.show] if self.show != 'all' else '',
            self.genre or '') if label]

    def clear(self):
        self.text = ''
        self.show = 'all'
        self.genre = None
        self.collection = None


def _words(text):
    return [w for w in text.casefold().split() if w]


def matches(game, words):
    if not words:
        return True
    hay = ' '.join((game.get('name', ''), game.get('genre', ''), game.get('year', ''))).casefold()
    return all(w in hay for w in words)


class Catalog:
    """Index of every game by title key, plus dates added (read from the files in the background)."""

    def __init__(self, title_id, on_ready):
        self.title_id = title_id
        self.on_ready = on_ready
        self.by_key = {}
        self.added = {}
        self.twins = None
        self._reading = False

    def update(self, groups):
        self.by_key = {}
        self.twins = None
        for system, group in groups.items():
            for game in group.get('games', []):
                self.by_key[self.title_id(system, game)] = (system, game)
        if not self.added and not self._reading:
            self._reading = True
            paths = [game['path'] for _, game in self.by_key.values()]
            threading.Thread(target=self._read_dates, args=(paths,), name='library-dates', daemon=True).start()

    def _read_dates(self, paths):
        added = {}
        for path in paths:
            try:
                added[path] = os.stat(path).st_mtime
            except OSError:
                pass
        self.added = added
        self._reading = False
        self.on_ready()

    def version(self, system, game):
        """Which one it is, for a game that its console has more than once under the same name; '' for all others."""
        if self.twins is None:
            alike = {}
            for k, g in self.by_key.values():
                alike.setdefault((k, g.get('name', '').casefold()), []).append(g['path'])
            self.twins = {(k, p): text for (k, _), paths in alike.items() if len(paths) > 1
                          for p, text in versions(paths).items()}
        return self.twins.get((system, game.get('path')), '')

    def games(self, console=ALL, groups=None):
        if console == ALL:
            return list(self.by_key.values())
        group = (groups or {}).get(console, {})
        return [(console, game) for game in group.get('games', [])]


def library(catalog, groups, query, favorites, history, local, console_name, members=None, hidden=()):
    """[(system, game)] for the Library page. members: {(system, path)} of the collection that is open, hidden: those that
    only the filter Hidden shows."""
    words = _words(query.text)
    rows = []
    for system, game in catalog.games(query.console, groups):
        if not matches(game, words) or members is not None and (system, game['path']) not in members:
            continue
        if members is None and ((system, game['path']) in hidden) != (query.show == 'hidden'):
            continue
        if query.genre and game.get('genre') != query.genre:
            continue
        key = catalog.title_id(system, game)
        row = history.get(key) or {}
        show = query.show
        if show == 'local' and not (local(key) or own_game(game)):
            continue
        if show == 'share' and (local(key) or not game.get('external')):
            continue
        if show == 'favorites' and not favorites.has(system, game):
            continue
        if show == 'unplayed' and row.get('count'):
            continue
        if show == 'played' and not row.get('count'):
            continue
        rows.append((system, game, row))

    def name(r):
        return r[1].get('name', '').casefold()
    order = {
        'name': lambda r: (name(r),),
        'recent': lambda r: (-r[2].get('last', 0), name(r)),
        'most': lambda r: (-r[2].get('count', 0), -r[2].get('last', 0), name(r)),
        'time': lambda r: (-r[2].get('seconds', 0), name(r)),
        'year': lambda r: (-int(r[1].get('year') or 0) if (r[1].get('year') or '').isdigit() else 1, name(r)),
        'console': lambda r: (console_name(r[0]).casefold(), name(r)),
        'added': lambda r: (-catalog.added.get(r[1]['path'], 0), name(r)),
    }[query.sort]
    rows.sort(key=order)
    return [(system, game) for system, game, _ in rows]


def genres(catalog, groups, console):
    counts = {}
    for _, game in catalog.games(console, groups):
        genre = game.get('genre')
        if genre:
            counts[genre] = counts.get(genre, 0) + 1
    return sorted(counts, key=lambda g: (-counts[g], g.casefold()))


def shelves(catalog, groups, history, favorites_items, local_keys, console_keys, console_name, limit=18, pinned=(), hidden=()):
    """Home's shelves: [(title, [item])] where an item is ('game', system, game), ('console', key) or ('collection', id)."""
    out = []
    seen = {key: sg for key, sg in catalog.by_key.items() if (sg[0], sg[1]['path']) not in hidden} if hidden else catalog.by_key
    recent = sorted(((row.get('last', 0), key) for key, row in history.items()
                     if key in seen and row.get('last') and not row.get('hidden')), reverse=True)
    if recent:
        out.append(('Recently played', [('game', *catalog.by_key[key]) for _, key in recent[:limit]]))
    favorites = [('game', system, game) for system, game in favorites_items
                 if not game.get('missing') and (system, game['path']) not in hidden]
    if favorites:
        out.append(('Favorites', favorites[:limit]))
    local = [('game', *catalog.by_key[key]) for key in local_keys if key in seen]
    if local:
        out.append(('Cached games', local[:limit]))
    if catalog.added and catalog.by_key:
        newest = sorted(seen.values(), key=lambda sg: -catalog.added.get(sg[1]['path'], 0))
        out.append(('Recently added', [('game', system, game) for system, game in newest[:limit]]))
    consoles = [('console', key) for key in console_keys if groups.get(key, {}).get('games')]
    if consoles:
        out.insert(1 if recent else 0, ('Consoles', consoles))
    if pinned:
        out.append(('Collections', [('collection', name) for name in pinned]))
    if not recent:
        # Nothing played yet: offer something to start with.
        first = next((key for key in console_keys if groups.get(key, {}).get('games')), None)
        if first and any((first, g['path']) not in hidden for g in groups[first]['games']):
            out.insert(0, (STARTER + console_name(first),
                           [('game', first, game) for game in groups[first]['games'] if (first, game['path']) not in hidden][:limit]))
    return out


def recently(ts):
    if not ts:
        return 'Never'
    delta = time.time() - ts
    if delta < 3600:
        return 'Just now' if delta < 120 else f'{int(delta // 60)} minutes ago'
    if delta < 86400:
        return f'{int(delta // 3600)} hours ago'
    days = int(delta // 86400)
    return 'Yesterday' if days == 1 else (f'{days} days ago' if days < 30 else time.strftime('%b %-d, %Y', time.localtime(ts)))
