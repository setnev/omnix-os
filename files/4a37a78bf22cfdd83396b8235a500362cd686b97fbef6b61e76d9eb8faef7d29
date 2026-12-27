"""Parental controls: which games somebody may play, by ESRB rating and by their own rule for a title.

Pages of Shell. Console asks may_play() at the one place where games start, and once more before anything is copied."""
from collections import Counter

import people
import ratings
from ratings import LIMITS, NAMES, ORDER
from storage import title_id

RULES = {'allow': 'Always allowed', 'block': 'Always blocked'}


class ParentalPages:
    def init_parental(self):
        from gi.repository import GLib
        self.ratings = ratings.Ratings(lambda f: GLib.idle_add(f), self.ratings_changed)
        self.play_ok = None  # the game an administrator approved, until it ends

    def ratings_changed(self):
        self.rules_changed()
        self.ui.area.queue_draw()

    def rules_changed(self):
        if self.people.me.get('hide') and not self.people.me['admin']:
            self.ui.update_groups()
        self.home_cache = self.lib_cache = None

    # ----- the rules -----
    @staticmethod
    def limited(person):
        """Somebody with any limit: then Steam and other programs, which cannot be rated here, need approval too."""
        return not person['admin'] and (bool(person['limit']) or any(r['rule'] == 'block' for r in person['games'].values()))

    def verdict(self, person, system, key):
        """None when they may play it, else why not: 'blocked', 'rating', 'unrated' or 'other'."""
        if person['admin']:
            return None
        own = person['games'].get(key)
        if own:
            return 'blocked' if own['rule'] == 'block' else None
        if not person['limit']:
            return None
        rating = self.ratings.of(key)
        if rating:
            return 'rating' if ratings.above(rating, person['limit']) else None
        if person['unrated'] is not True and system not in person['unrated']:
            return 'unrated'
        other = self.ratings.other(key)  # may keep a game back, never let one through
        return 'other' if other and ratings.above(other, person['limit']) else None

    def blocked(self, system, game):
        me = self.people.me
        return None if me['admin'] or not game else self.verdict(me, system, title_id(system, game))

    def may_play(self, system, game, go):
        """True when the game may start now. Otherwise an administrator is asked, who then continues with `go`."""
        ui, me, key = self.ui, self.people.me, title_id(system, game)
        why = self.blocked(system, game)
        if not why or self.play_ok == key:
            return True
        if ui.overlay is None:
            ui.overlay = self.page
        name = game.get('name', 'this game')
        text = {'blocked': f"{name} is blocked for {me['name']}.", 'unrated': f'{name} has no ESRB rating.',
                'rating': f'{name} is rated {self.ratings.label(key)}.',
                'other': f'Another version of {name} is rated {NAMES.get(self.ratings.other(key))}.'}[why]

        def approved():
            def chosen(value):
                if value == 'always':
                    self.set_rule(me, key, 'allow', name)
                if value:
                    self.play_ok = key
                    go()
            self.pick(f'Let {me["name"]} play?', [('Just this time', '', 'once'), ('Always', '', 'always'), ('Cancel', '', None)], '', chosen,
                      detail=f'{name} · {self.ratings.label(key)}', secs='normal', id='let play')
        self.ask_admin(name, approved, why=text)
        return False

    def may_open(self, name, go):
        """The same for Steam and installed programs."""
        if not self.limited(self.people.me):
            return True
        self.ask_admin(name, go, why=f'{name} has no parental controls here.')
        return False

    def set_rule(self, person, key, rule, name):
        if rule in RULES:
            person['games'][key] = {'rule': rule, 'name': name}
        else:
            person['games'].pop(key, None)
        self.people.save()
        self.rules_changed()

    # ----- Control Center › User profiles › <name> › Parental controls -----
    @staticmethod
    def parental_label(p):
        return f"Up to {NAMES[p['limit']]}" if p['limit'] else 'Only blocked games' if any(
            r['rule'] == 'block' for r in p['games'].values()) else 'Off'

    def open_parental(self, ident):
        from shell import row
        person = self.people.get(ident)

        def limit(value):
            person['limit'] = value
            self.people.save()
            self.rules_changed()
            if value and not self.ratings.found:
                self.get_ratings()

        def hide():
            person['hide'] = not person['hide']
            self.people.save()
            if ident == self.people.current:
                self.ui.update_groups()

        def rows():
            out = [row('Highest rating', NAMES[person['limit']] if person['limit'] else 'No limit', act=lambda: self.pick(
                'Highest rating', [('No limit', '', None)] + [(NAMES[r], r, r) for r in LIMITS], person['limit'], limit,
                detail=person['name'], id='highest rating'), id='people.admin.limit')]
            if person['limit']:
                n = len(person['unrated']) if person['unrated'] is not True else 0
                out.append(row('Games without a rating', 'Allowed' if person['unrated'] is True else 'Need approval' if not n else
                               f'Allowed on {n} console' + ('' if n == 1 else 's'), act=lambda: self.open_unrated(ident), id='people.admin.unrated'))
            if self.limited(person):
                out += [row('Hide games that are not allowed', 'On' if person['hide'] else 'Off', 'toggle', act=hide, on=person['hide'],
                            id='people.admin.hide'),
                        row('Steam and installed programs', 'Need approval', 'info')]
            out.append(row('Rules for single games', '', 'header'))
            for key, r in sorted(person['games'].items(), key=lambda kv: kv[1]['name'].casefold()):
                out.append(row(r['name'], RULES[r['rule']], id='people.admin.rule', act=lambda key=key, r=r: self.pick_rule(person, key, r['name'])))
            if not person['games']:
                out.append(row('None', 'In a game’s Options: Parental controls', 'info'))
            return out + [row('', '', 'header'), self.ratings_row()]
        self.push('Parental controls', rows)

    def ratings_row(self):
        from shell import row
        r = self.ratings
        with_one = sum('r' in v for v in r.found.values())
        return row('ESRB ratings', r.status or (f'{with_one:,} of {len(r.found):,} games' if r.found else 'Not downloaded'), act=self.get_ratings,
                   do='Update', id='people.admin.ratings', hold='risky')

    def get_ratings(self):
        if not self.ratings.update(self.ui.raw_groups, self.ui.cards.records, download=True):
            self.ui.message('The ratings are already being read.', 3)

    def open_unrated(self, ident):
        """Most games from before 1994 have no rating: they can be allowed one console at a time."""
        from shell import row
        person, ui = self.people.get(ident), self.ui
        count = Counter(system for system, group in ui.raw_groups.items() for g in group.get('games', [])
                        if not self.ratings.of(title_id(system, g)))

        def flip(system=None):
            now = person['unrated']
            if system is None:
                person['unrated'] = [] if now is True else True
            else:
                now = sorted(count) if now is True else now
                person['unrated'] = [s for s in now if s != system] if system in now else [*now, system]
            self.people.save()
            self.rules_changed()

        def rows():
            every = person['unrated'] is True
            out = [row('Every console', 'On' if every else 'Off', 'toggle', act=flip, on=every, id='people.admin.unrated all',
                       detail='Not a game whose other versions are rated too high'), row('', '', 'header')]
            for system in sorted(count, key=lambda s: ui.console_name(s).casefold()):
                on = every or system in person['unrated']
                out.append(row(ui.console_name(system), f'{count[system]:,} games' if count[system] != 1 else '1 game', 'toggle',
                               act=lambda s=system: flip(s), on=on, id='people.admin.unrated console'))
            return out
        self.push('Allow games without a rating', rows)

    # ----- one game -----
    def pick_rule(self, person, key, name):
        current = (person['games'].get(key) or {}).get('rule')
        self.pick(person['name'], [('Follow the rating', self.ratings.label(key), None), ('Always allow', '', 'allow'), ('Always block', '', 'block')],
                  current, lambda v: self.set_rule(person, key, v, name), detail=name, id='rule for a game')

    def title_rules(self, system, game):
        """The rows about one game: its rating, and a rule for each person."""
        from shell import row
        key, name = title_id(system, game), game.get('name', '')

        def rate(value):
            self.ratings.set(key, value, name)
            self.rules_changed()

        def rows():
            r = self.ratings
            found = r.catalog(key)
            out = [row('ESRB rating', r.label(key) + (' · Set here' if key in r.own else ''), id='people.admin.rating', act=lambda: self.pick(
                'ESRB rating', [('From the catalog', NAMES[found] if found else 'Not rated', None)] + [(NAMES[c], c, c) for c in ORDER],
                r.own[key]['rating'] if key in r.own else None, rate, detail=name, id='esrb rating'))]
            if not r.of(key) and r.other(key):
                out.append(row('Another version is rated', NAMES[r.other(key)], 'info'))
            if any(not p['admin'] for p in self.people.list):
                out.append(row('Who may play it', '', 'header'))
            for p in self.people.list:
                if p['admin']:
                    continue
                why, own = self.verdict(p, system, key), key in p['games']
                line = row(p['name'], ('Needs approval' if why else 'Allowed') + (' · Own rule' if own else ''), id='people.admin.rule',
                           act=lambda p=p: self.pick_rule(p, key, name))
                line['person'] = p
                out.append(line)
            return out
        return rows

    def open_title_rules(self, system, game, parent='details'):
        """A game's own page: its rating, and a rule for each person. Opened from its Options."""
        name = game.get('name', '')
        if parent == 'details':
            self.subject = (system, game)
        self.go('sysset')
        self.cat = self.category('people')
        self.load_category()

        self.push(name, self.title_rules(system, game))
        self.stack[-1]['parent'] = parent
        self.set_focus = 'rows'
