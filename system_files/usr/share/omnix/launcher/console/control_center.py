"""The Control Center's first page, Overview, and its two groups of settings. Pages of Shell; control_paint.py draws them."""
from idle import span
from pages import CATEGORIES, GROUPS, group_of

CARDS = ('storage', 'controllers', 'display')  # the three at the right of the large panel
TOP, GAP = 134, 12
COLUMNS, ROW, HEAD = 332, 42, 38
OPEN, FOLDED = 352, 104  # where the pages begin, beside the list at the left or its icons


def place(folded=False):
    """Everything on Overview depends on how wide the list at the left is. CELL: User Settings are one wide, Global Settings two."""
    global X, WIDE, CELL, HERO, HERO_BUTTON, SIDE
    X = FOLDED if folded else OPEN
    WIDE = 1242 - X
    CELL = (WIDE - 2 * GAP) / 3
    HERO = (X, TOP, round(WIDE * .636), 188)
    HERO_BUTTON = (X + 26, TOP + 130, 200, 42)
    SIDE = HERO[2] + GAP


place()


def group_box(i):
    return (X, COLUMNS, CELL, HEAD + 7 * ROW + 6) if not i else (X + CELL + GAP, COLUMNS, 2 * CELL + GAP, HEAD + 7 * ROW + 6)


def spots():
    """Everything on Overview that can have the focus: name -> (x, y, w, h). A card is called 'card.' and its category."""
    out = {'hero': HERO_BUTTON}
    for i, key in enumerate(CARDS):
        out['card.' + key] = (X + SIDE, TOP + i * 64, WIDE - SIDE, 60)
    for i, (_, _, _, some) in enumerate(GROUPS[:2]):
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
                self.rail_at = 0 if at is None else min(len(self.groups) - 1, at + 1)
            elif action == 'left':
                self.fold()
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
        to = max(0, min(len(self.groups), now + by))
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
            return f"{sum(map(bool, self.theme['shelves'].values()))} Rows"
        if key == 'feel':
            return f"Sounds {'On' if ui.feel.sounds_on else 'Off'} · Vibration {s.prefs.get('haptics') or 'Medium'}"
        if key == 'controls':
            return ui.profile + ' Layout'
        if key == 'ingame':
            return 'Guide On' if ui.guide.on else 'Guide Off'
        if key == 'people':
            return many(len(self.people.list), 'Profile')
        if key == 'controllers':
            n = len(ui.controllers.connected)
            return f'{n} Connected' if n else 'None Connected'
        if key == 'consoles':
            return many(sum(bool(g.get('games')) for g in ui.groups.values()), 'Console')
        if key == 'library':
            return many(sum(len(g.get('games', [])) for g in ui.groups.values()), 'Game')
        if key == 'storage':
            from storage import human_size
            return human_size(s.storage['free']) + ' Free' if s.storage else 'Reading…'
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
                return 'Wired'
            if (n.get('wifi') or {}).get('connection'):
                return 'Wi-Fi'
            return 'Reading…' if 'network' in s.busy else 'Not Connected'
        if key == 'bluetooth':
            b = s.bluetooth
            if not b['present']:
                return 'Reading…' if b['present'] is None else 'No Adapter'
            n = sum(bool(d['connected']) for d in b['devices'])
            return 'Off' if not b['powered'] else f'{n} Connected' if n else 'On'
        if key == 'performance':
            import profiles
            return profiles.NAMES[self.profiles.current] + ' Profile'
        if key == 'security':
            return 'Administrator Lock On' if all(self.people.lock(p['id']).is_set for p in self.people.admins()) else 'Administrator Lock Off'
        if key == 'power':
            return 'Sleep After ' + span(t) if (t := s.idle.times.get('sleep')) else 'Sleep Timer Off'
        return 'Update Ready' if s.update['staged'] else f"Omnix {self.news['version']}" if self.news else 'Reading…'

    def screen_words(self):
        out = self.sys.output()
        if not out:
            return 'Reading…' if 'display' in self.sys.busy else 'Not Available'
        now = out['current']
        size = {3840: '4K', 2560: '1440p', 1920: '1080p', 1280: '720p'}.get(now['w'], f"{now['w']} × {now['h']}")
        return f"{size} · {now['hz']} Hz"

    def readiness(self):
        """(icon, words, is it fine) for the large panel."""
        ui = self.ui
        if ui.running:
            return 'resume', 'Game Running', True
        if ui.drive_notice:
            return 'warning', 'Network Drive Offline', False
        if (self.sys.update.get('units') or {}).get('lost'):
            return 'warning', 'Graphics Driver Update Required', False
        return 'check', 'Ready to Play', True

    def network_path(self):
        """[(icon, label, words, 'ok', 'bad', 'wait' or 'none')] from this console to the internet, and the share with games."""
        n = self.sys.network
        reading = 'network' in self.sys.busy and not n['wired'] and not n.get('wifi')
        wire = next((w for w in n['wired'] if w['state'].startswith('connected')), None)
        wifi = n.get('wifi') or {}
        link = wire or (wifi if wifi.get('connection') else None)
        if reading:
            first = 'consoles', 'This Console', 'Reading…', 'wait'
        elif wire:
            first = 'consoles', 'This Console', ' · '.join(x for x in ('Wired', wire.get('speed')) if x), 'ok'
        elif link:
            first = 'wifi', 'This Console', 'Wi-Fi', 'ok'
        else:
            first = 'consoles', 'This Console', 'Not Connected', 'bad'
        router = (link or {}).get('live_gateway')
        second = 'router', 'Router', router or ('Reading…' if reading else 'Not Found'), 'ok' if router else 'wait' if reading else 'bad'
        known = {'full': ('Connected', 'ok'), 'limited': ('Not Reachable', 'bad'), 'portal': ('Sign-In Required', 'bad'),
                 'none': ('Not Connected', 'bad')}
        third = 'globe', 'Internet', *known.get(n.get('internet'), ('Reading…' if reading else 'Not Checked', 'wait'))
        on = [d for d in self.drive_list if d['on']]
        states = [self.drive_state.get(d['where'], {}).get('state') for d in on]
        if not on:
            last = 'Off' if self.drive_list else 'None', 'none'
        elif any(v not in ('ok', None) for v in states):
            last = 'Empty' if set(states) <= {'ok', 'empty'} else 'Not Connected', 'bad'
        elif None in states:
            last = 'Checking…', 'wait'
        else:
            last = 'Connected', 'ok'
        return [first, second, third, ('storage', 'Network Drive', *last)]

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
            on = 'Not Available'
        game = ui.running and ui.running['game']['name']
        busy = self.transfers_label()
        copying = busy != 'None'
        return [('controllers', 'Game', game or 'None', 'Unsaved Progress Possible' if game else '', not game),
                ('activity', 'Downloads', busy, 'In Progress' if copying else '', not copying),
                ('time', 'Uptime', on, 'Update Pending Restart' if u['staged'] else '', True)]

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
        return [('library', 'Library', f'{total:,} Games' if total != 1 else '1 Game',
                 'Scanning…' if self.ui.working else f"{len(n['consoles'])} Consoles", True),
                ('local-disk', 'Installed', f"{n['here']:,}", 'Network Drive Offline' if lost else '', not lost),
                ('game-cards', 'Cover Art', f'{share} %', f'{total - covers:,} Missing' if covers < total else '', True)]

    def system_facts(self):
        u = self.sys.update
        if self.news and self.news['waiting']:
            news = self.update_words()[0], '', True
        elif self.news and self.news['looked'] and not (u['staged'] or u['running'] or u['check']):
            news = 'Up to Date', '', True
        elif u['staged']:
            news = 'Restart to Finish', u['staged'], True
        elif u['running']:
            news = 'Installing…', 'In Progress', True
        elif u['check'].startswith('Update available'):
            news = 'Available', u['check'].partition(': ')[2] or '', True
        elif u['check'] == 'The system is up to date':
            news = 'Up to Date', '', True
        elif u['check'].startswith('Could not'):
            news = 'Check Failed', '', False
        else:
            news = 'Not Checked' if u['check'] != 'Checking…' else 'Checking…', '', True
        return [('refresh', 'Updates', *news), self.power_facts()[2]]
