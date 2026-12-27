"""ESRB ratings for parental controls: from the LaunchBox catalog that game cards use, or set by an administrator.

Only a rating of the game on its own console counts. Other versions of a title are often rated differently, so theirs
never lets a game through; it can only keep an unrated one back. What has no rating says so: None."""
import json
import sqlite3
import sys
import threading
from contextlib import closing
from pathlib import Path

import cards
import people
from storage import title_id

FILE = cards.ROOT / 'ratings.json'         # found in the catalog
OWN = people.ROOT / 'ratings.json'         # set by an administrator
ORDER = ('EC', 'E', 'E10+', 'T', 'M', 'AO')
NAMES = {'EC': 'Early Childhood', 'E': 'Everyone', 'E10+': 'Everyone 10+', 'T': 'Teen', 'M': 'Mature 17+', 'AO': 'Adults Only 18+'}
LIMITS = ('E', 'E10+', 'T', 'M')


def clean(value):
    """'T - Teen' -> 'T'; None for what is not a rating, like 'Not Rated' and 'RP - Rating Pending'."""
    code = (value or '').split(' - ')[0].strip().upper()
    code = {'K-A': 'E', 'KA': 'E'}.get(code, code)  # Kids to Adults is what Everyone was called until 1998
    return code if code in ORDER else None


def strictest(codes):
    codes = [c for c in codes if c]
    return max(codes, key=ORDER.index) if codes else None


def above(rating, limit):
    return ORDER.index(rating) > ORDER.index(limit)


def has_ratings(db):
    return any(r['name'] == 'esrb' for r in db.execute('PRAGMA table_info(games)'))


def look_up(db, system, game, card_id=None):
    """{'r': rating, 'o': strictest rating of other versions} of one game, with only what was found."""
    found = {}
    names = cards.rom_names(game)
    if system in cards.PLATFORMS:
        row = db.execute('SELECT esrb FROM games WHERE id=?', (card_id,)).fetchone() if card_id else None
        rating = clean(row['esrb']) if row else None
        # several games of that name, and no card that says which: the strictest, to be on the safe side
        found['r'] = rating or strictest(clean(m['esrb']) for m in cards.Catalog.match(db, system, game))
    if not found.get('r'):
        found['o'] = strictest(clean(r['esrb']) for name in names
                               for r in db.execute('SELECT esrb FROM games WHERE normalized=?', (name,)))
    return {k: v for k, v in found.items() if v}


class Ratings:
    def __init__(self, dispatch=lambda f: f(), changed=lambda: None):
        self.dispatch, self.changed = dispatch, changed
        data = people.read(FILE)
        self.found = data.get('games') if isinstance(data.get('games'), dict) else {}
        self.stamp = data.get('catalog')
        own = people.read(OWN)
        self.own = {k: v for k, v in own.items() if isinstance(v, dict) and v.get('rating') in ORDER}
        self.status = ''
        self.busy = False
        self.again = set()  # games whose card changed meanwhile

    # ----- what a game is rated -----
    def catalog(self, key):
        rating = (self.found.get(key) or {}).get('r')
        return rating if rating in ORDER else None

    def of(self, key):
        return self.own[key]['rating'] if key in self.own else self.catalog(key)

    def other(self, key):
        """What another console's version is rated."""
        hint = (self.found.get(key) or {}).get('o')
        return hint if hint in ORDER else None

    def set(self, key, rating, name=''):
        if rating in ORDER:
            self.own[key] = {'rating': rating, 'name': name}
        else:
            self.own.pop(key, None)
        people.write(OWN, self.own)

    def label(self, key):
        rating = self.of(key)
        return NAMES[rating] if rating else 'Not rated'

    # ----- reading the catalog -----
    def update(self, groups, records, download=False, only=None):
        """Find the ratings in the background. groups: the library as scanned; records: the game cards; only: some keys."""
        if self.busy:
            self.again |= set(only or ())
            return False
        only, self.again = set(only or ()) | self.again, set()
        if not download and not cards.ROOT.joinpath('catalog.sqlite3').is_file():
            return False
        targets = [(title_id(system, g), system, {'path': g['path'], 'name': g['name']})
                   for system, group in groups.items() for g in group.get('games', [])]
        ids = {k: r.get('id') for k, r in records.items() if not r.get('loose')}  # a guess says nothing about the age
        self.busy = True

        def work():
            error = ''
            try:
                catalog = cards.Catalog(cards.ROOT)
                if download:
                    error = catalog.ready(threading.Event(), self.say)
                stamp = people.read(cards.ROOT / 'catalog.json').get('etag')
                with closing(cards.connect(catalog.path, read_only=True)) as db:
                    if not has_ratings(db):
                        raise ValueError(error or 'The ratings have not been downloaded yet.')
                    fresh = stamp != self.stamp
                    todo = [t for t in targets if fresh or t[0] not in self.found or t[0] in only]
                    result = {} if fresh else dict(self.found)
                    for i, (key, system, game) in enumerate(todo):
                        if i % 200 == 0:
                            self.say(f'Reading the ratings · {i * 100 // len(todo)}%')
                        result[key] = look_up(db, system, game, ids.get(key))
                if todo or fresh:
                    people.write(FILE, {'catalog': stamp, 'games': result})
                self.found, self.stamp = result, stamp
                changed = bool(todo)
            except (OSError, ValueError, sqlite3.DatabaseError) as problem:
                error, changed = str(problem), False
            self.busy, self.status = False, error

            def tell():
                if changed or download:
                    self.changed()
                if self.again:
                    self.update(groups, records)
                return False
            self.dispatch(tell)
        threading.Thread(target=work, name='ratings', daemon=True).start()
        return True

    def say(self, text):
        self.status = text


if __name__ == '__main__':  # fetch the catalog and the ratings once, without the launcher
    from library import INDEX
    store, done = Ratings(), threading.Event()
    store.dispatch = lambda f: done.set()
    store.update(json.loads(INDEX.read_text()), cards.CardStore().records, download='--download' in sys.argv)
    done.wait()
    print(store.status or f"{sum('r' in v for v in store.found.values())} of {len(store.found)} games have an ESRB rating")
