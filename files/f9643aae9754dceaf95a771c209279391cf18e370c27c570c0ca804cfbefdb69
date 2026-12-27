"""The Control Center's first page, Overview, and its two groups of settings. Pages of Shell; control_paint.py draws them."""
from idle import span
from pages import CATEGORIES, GROUPS, group_of

CARDS = ('storage', 'controllers', 'display')  # the three at the right of the large panel
X, TOP, WIDE, GAP = 352, 134, 890, 12
HERO = (X, TOP, 566, 188)
HERO_BUTTON = (X + 26, TOP + 130, 200, 42)
COLUMNS, ROW, HEAD = 332, 42, 38
CELL = (WIDE - 2 * GAP) / 3  # User Settings are one cell wide, Global Settings two


def group_box(i):
    return (X, COLUMNS, CELL, HEAD + 7 * ROW + 6) if not i else (X + CELL + GAP, COLUMNS, 2 * CELL + GAP, HEAD + 7 * ROW + 6)


def spots():
    """Everything on Overview that can have the focus: name -> (x, y, w, h). A card is called 'card.' and its category."""
    out = {'hero': HERO_BUTTON}
    for i, key in enumerate(CARDS):
        out['card.' + key] = (X + 578, TOP + i * 64, WIDE - 578, 60)
    for i, (_, _, _, some) in enumerate(GROUPS):
        x = group_box(i)[0]
        for j, (key, _) in enumerate(some):
            out[key] = (x + j // 7 * (CELL + GAP) + 6, COLUMNS + HEAD + j % 7 * ROW, CELL - 12, ROW - 2)
    return out


def step(at, action):
    """The spot next to `at` in that direction, or None at the edge."""
    places = spots()
    upper = lambda key: key == 'hero' or key.startswith('card.')
    middle = lambda key: (places[key][0] + places[key][2] / 2, places[key][1] + places[key][3] / 2)
    wide = lambda key: HERO if key == 'hero' else places[key]  # the whole panel is above the columns, not only its button
    x, y = middle(at)
    found = []
    for key in places:
        dx, dy = middle(key)[0] - x, middle(key)[1] - y
        if action in ('up', 'down'):
            a, b = wide(at), wide(key)
            if dy * (1 if action == 'down' else -1) > 8 and a[0] < b[0] + b[2] and b[0] < a[0] + a[2]:
                found.append((abs(dy) + 2 * abs(dx) * (upper(at) != upper(key)), key))
        elif dx * (1 if action == 'right' else -1) > 8 and upper(at) == upper(key):
            found.append((abs(dx) + 2 * abs(dy), key))
    return min(found)[1] if found else None


class ControlCenter:
    overview = False      # Overview is showing, not a category
    from_overview = False  # Back in this category leads to Overview
    over_at = 'hero'
    rail_at = None        # in the list at the left: None for Overview, or the group whose title has the focus
    perf_timer = 0
    network_timer = 0
    counted = (-9, None)  # when the games were counted, and what came out
    _cat = 0
    last_in = {}  # {group: the category that was open last}

    @property
    def cat(self):
        return self._cat

    @cat.setter
    def cat(self, i):
        self._cat = i
        self.last_in[group_of(CATEGORIES[i][0])] = CATEGORIES[i][0]
        self.rail_at = None
        self.overview = self.from_overview = False
        if getattr(self, 'set_focus', '') == 'over':
            self.set_focus = 'cats'

    def open_overview(self, at='hero'):
        self.clear_stack()
        self.set_adjust = False
        self.set_row = 0
        self.over_at = at
        self.set_focus = 'over'
        self.overview = True
        self.rail_at = None
        self.ui.controllers.refresh()
        for section in ('storage', 'display', 'audio', 'network', 'bluetooth') + (() if self.sys.update['version'] else ('updates',)):
            self.sys.refresh(section)

    def open_category(self, key):
        """From Overview: straight to the settings of that category."""
        self.cat = self.category(key)
        self.set_row = 0
        self.load_category()
        live = [i for i, r in enumerate(self.settings_rows()) if r['kind'] != 'header']
        self.set_focus = 'rows' if live else 'cats'
        self.set_row = live[0] if live else 0
        self.from_overview = True

    def overview_action(self, action):
        if action == 'back':
            self.go('home')
        elif self.set_focus == 'cats':  # in the list at the left: Overview and the titles of the two groups
            at = self.rail_at
            if action == 'up':
                if at is None:
                    self.focus_top('sysset')
                else:
                    self.rail_at = at - 1 if at else None
            elif action == 'down':
                self.rail_at = 0 if at is None else min(len(GROUPS) - 1, at + 1)
            elif action in ('right', 'play'):
                if at is None:
                    self.set_focus = 'over'
                else:
                    self.expand(at)
        elif action == 'play':
            self.open_category('performance' if self.over_at == 'hero' else self.over_at.removeprefix('card.'))
        elif action in ('up', 'down', 'left', 'right'):
            to = step(self.over_at, action)
            if to:
                self.over_at = to
            elif action == 'left':
                self.set_focus = 'cats'
            elif action == 'up':
                self.focus_top('sysset')

    def expand(self, group):
        """Show the categories of a group in the list at the left, on the one that was open there last."""
        keys = [key for key, _ in GROUPS[group][3]]
        last = self.last_in.get(group)
        self.cat = self.category(last if last in keys else keys[0])
        self.set_focus, self.set_row = 'cats', 0
        self.load_category()

    def collapse(self, group=None):
        """Only Overview and the titles of the groups, with the focus on one of them."""
        if group is None:
            group = group_of(CATEGORIES[self.cat][0])
        self.open_overview()
        self.set_focus, self.rail_at = 'cats', group

    def step_group(self, by):
        """LB and RB: Overview, User Settings, Global Settings, from anywhere in the Control Center."""
        now = 0 if self.overview and self.rail_at is None else 1 + (self.rail_at if self.overview else group_of(CATEGORIES[self.cat][0]))
        to = max(0, min(len(GROUPS), now + by))
        if to == now:
            return
        if to:
            self.collapse(to - 1)
        else:
            self.open_overview()
            self.set_focus = 'cats'

    # ----- what is true right now, in a few words -----
    def overview_state(self, key):
        ui, s = self.ui, self.sys
        many = lambda n, one: f'{n:,} {one}' + ('' if n == 1 else 's')
        if key == 'me':
            return self.people.me['name']
        if key == 'homescreen':
            return f"{sum(map(bool, self.theme['shelves'].values()))} rows"
        if key == 'feel':
            return ('Sounds on' if ui.feel.sounds_on else 'Sounds off') + ' · ' + (s.prefs.get('haptics') or 'Medium')
        if key == 'controls':
            return ui.profile + ' layout'
        if key == 'ingame':
            return 'Guide on' if ui.guide.on else 'Guide off'
        if key == 'people':
            return many(len(self.people.list), 'profile')
        if key == 'controllers':
            n = len(ui.controllers.connected)
            return f'{n} connected' if n else 'None connected'
        if key == 'consoles':
            return f"{sum(bool(g.get('games')) for g in ui.groups.values())} with games"
        if key == 'library':
            return many(sum(len(g.get('games', [])) for g in ui.groups.values()), 'game')
        if key == 'storage':
            from storage import human_size
            return human_size(s.storage['free']) + ' free' if s.storage else 'Reading…'
        if key == 'display':
            return self.screen_words()
        if key == 'sound':
            a = s.audio
            return 'Muted' if a.get('muted') else f"Volume {a['volume']} %" if a.get('volume') is not None else 'Reading…'
        if key == 'personalize':
            return self.theme['name']
        if key == 'network':
            n = s.network
            if any(w['state'].startswith('connected') for w in n['wired']):
                return 'Wired, connected'
            if (n.get('wifi') or {}).get('connection'):
                return 'Wi-Fi, connected'
            return 'Reading…' if 'network' in s.busy else 'Not connected'
        if key == 'bluetooth':
            b = s.bluetooth
            if not b['present']:
                return 'Reading…' if b['present'] is None else 'No adapter'
            n = sum(bool(d['connected']) for d in b['devices'])
            return 'Off' if not b['powered'] else f'{n} connected' if n else 'On'
        if key == 'performance':
            import profiles
            return profiles.NAMES[self.profiles.current] + ' profile'
        if key == 'security':
            return 'Administrator lock on' if all(self.people.lock(p['id']).is_set for p in self.people.admins()) else 'No administrator lock'
        if key == 'power':
            return 'Sleep after ' + span(t) if (t := s.idle.times.get('sleep')) else 'No sleep timer'
        return 'Update ready' if s.update['staged'] else f"Omnix {self.news['version']}" if self.news else 'Reading…'

    def screen_words(self):
        out = self.sys.output()
        if not out:
            return 'Reading…' if 'display' in self.sys.busy else 'Not available'
        now = out['current']
        size = {3840: '4K', 2560: '1440p', 1920: '1080p', 1280: '720p'}.get(now['w'], f"{now['w']} × {now['h']}")
        return f"{size} · {now['hz']} Hz"

    def readiness(self):
        """(icon, words, is it fine) for the large panel."""
        ui = self.ui
        if ui.running:
            return 'resume', 'A game is open', True
        if ui.drive_notice:
            return 'warning', 'Some games are offline', False
        if (self.sys.update.get('units') or {}).get('lost'):
            return 'warning', 'The graphics driver needs attention', False
        return 'check', 'Ready to play', True

    def network_path(self):
        """[(icon, label, words, 'ok', 'bad', 'wait' or 'none')] from this console to the internet, and the share with games."""
        n = self.sys.network
        reading = 'network' in self.sys.busy and not n['wired'] and not n.get('wifi')
        wire = next((w for w in n['wired'] if w['state'].startswith('connected')), None)
        wifi = n.get('wifi') or {}
        link = wire or (wifi if wifi.get('connection') else None)
        if reading:
            first = 'consoles', 'This console', 'Reading…', 'wait'
        elif wire:
            first = 'consoles', 'This console', ' · '.join(x for x in ('Wired', wire.get('speed')) if x), 'ok'
        elif link:
            first = 'wifi', 'This console', 'Wi-Fi', 'ok'
        else:
            first = 'consoles', 'This console', 'Not connected', 'bad'
        router = (link or {}).get('live_gateway')
        second = 'router', 'Router', router or ('Reading…' if reading else 'Not found'), 'ok' if router else 'wait' if reading else 'bad'
        known = {'full': ('Connected', 'ok'), 'limited': ('Not reachable', 'bad'), 'portal': ('Needs a sign-in', 'bad'),
                 'none': ('Not connected', 'bad')}
        third = 'globe', 'Internet', *known.get(n.get('internet'), ('Reading…' if reading else 'Not checked', 'wait'))
        on = [d for d in self.drive_list if d['on']]
        states = [self.drive_state.get(d['where'], {}).get('state') for d in on]
        if not on:
            last = 'Switched off' if self.drive_list else 'None set up', 'none'
        elif any(v not in ('ok', None) for v in states):
            last = 'Connected, but empty' if set(states) <= {'ok', 'empty'} else 'Not connected', 'bad'
        elif None in states:
            last = 'Checking…', 'wait'
        else:
            last = 'Connected', 'ok'
        return [first, second, third, ('storage', 'Game share', *last)]

    def watch_network(self):
        """While the Network page is open: look again every few seconds, so that a pulled cable shows."""
        if self.ui.overlay != 'sysset' or self.overview or CATEGORIES[self.cat][0] != 'network':
            self.network_timer = 0
            return False
        if not self.stack and not self.ui.behind():
            self.sys.refresh('network')
        return True

    def power_facts(self):
        """What matters before switching off: an open game, downloads, and an update that waits for a restart."""
        ui, u = self.ui, self.sys.update
        try:
            with open('/proc/uptime') as f:
                minutes = int(float(f.read().split()[0]) // 60)
            days, hours = minutes // 1440, minutes % 1440 // 60
            on = f'{days} d {hours} h' if days else f'{hours} h {minutes % 60} min' if hours else f'{minutes} min'
        except (OSError, ValueError):
            on = 'Not available'
        game = ui.running and ui.running['game']['name']
        busy = self.transfers_label()
        copying = busy != 'Nothing running'
        return [('controllers', 'Game', game or 'None open', 'Save before powering off' if game else '', not game),
                ('activity', 'Downloads', busy, 'Finish before powering off' if copying else '', not copying),
                ('time', 'Uptime', on, 'Update pending restart' if u['staged'] else '', True)]

    def given_name(self, d):
        """A Bluetooth device by the name that it has under Controllers, so that two of the same model can be told apart."""
        names = self.ui.controllers.names().values()
        return next((r['name'] for r in names if r.get('name') and r.get('address') == d['mac'].upper()), d['name'])

    def count_games(self):
        """{'games', 'consoles': [(id, how many)], 'covers', 'here'}, counted again after a few seconds at most."""
        import time
        when, found = self.counted
        if found and time.monotonic() - when < 3:
            return found
        from shell_data import own_game
        from storage import title_id
        ui = self.ui
        with ui.storage.mutex:
            copied = set(ui.storage.entries)
        found = {'games': 0, 'consoles': [], 'covers': 0, 'here': 0}
        for system, group in ui.groups.items():
            games = group.get('games', [])
            if games:
                found['consoles'].append((system, len(games)))
            found['games'] += len(games)
            found['covers'] += sum(bool((g.get('art') or {}).get('covers')) for g in games)
            found['here'] += sum(own_game(g) or title_id(system, g) in copied for g in games)
        found['consoles'].sort(key=lambda x: (-x[1], x[0]))
        self.counted = time.monotonic(), found
        return found

    def library_facts(self):
        n = self.count_games()
        total, covers = n['games'], n['covers']
        share = min(99, round(100 * covers / total)) if total and covers < total else 100 if total else 0
        lost = self.ui.drive_notice
        return [('library', 'Library', f'{total:,} games' if total != 1 else '1 game',
                 'Scanning…' if self.ui.working else f"{len(n['consoles'])} consoles", True),
                ('local-disk', 'Installed', f"{n['here']:,}", 'Network drive disconnected' if lost else '', not lost),
                ('game-cards', 'Cover Art', f'{share} %', f'{total - covers:,} missing' if covers < total else '', True)]

    def system_facts(self):
        u = self.sys.update
        if self.news and self.news['waiting']:
            news = 'Available', self.update_words()[0], True
        elif self.news and self.news['looked'] and not (u['staged'] or u['running'] or u['check']):
            news = 'Up to date', '', True
        elif u['staged']:
            news = 'Ready', f"{u['staged']} · Pending restart", True
        elif u['running']:
            news = 'Installing…', 'Keep the console on', True
        elif u['check'].startswith('Update available'):
            news = 'Available', u['check'].partition(': ')[2] or '', True
        elif u['check'] == 'The system is up to date':
            news = 'Up to date', '', True
        elif u['check'].startswith('Could not'):
            news = 'Could not check', '', False
        else:
            news = 'Not checked yet' if u['check'] != 'Checking…' else 'Checking…', '', True
        return [('refresh', 'Updates', *news), self.power_facts()[2]]
