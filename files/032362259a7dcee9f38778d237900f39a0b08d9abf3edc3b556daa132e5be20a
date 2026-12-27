"""Search for everything: pages, settings, consoles, installed programs and games, ranked together."""
import re
import shlex
import unicodedata

KEYWORDS = {
    'display': 'screen monitor tv picture video hdmi 4k hz vrr refresh rate brightness',
    'idle': 'screen dim dimming turn off sleep sleeping timeout blank standby awake nobody',
    'me': 'user account name avatar pin lock sign in',
    'homescreen': 'home start startup rows ribbons covers background carousel',
    'feel': 'rumble haptics vibration beep click',
    'controls': 'buttons remap mapping hold time timing repeat layout',
    'mappings': 'remap buttons layout', 'timing': 'hold time leave exit repeat speed', 'timeouts': 'wait seconds time',
    'ingame': 'guide overlay fps frame rate limit panel loading',
    'signins': 'login account start controller ids', 'artwork': 'game cards covers pictures tiles launchbox steam wikipedia',
    'theme': 'colour color font preset look reset', 'colours': 'colour color accent', 'themes': 'save own',
    'levels': 'hold time halo critical risky normal', 'buttons': 'hold time permissions', 'profiles': 'gpu cpu mhz clock',
    'sound': 'audio volume speaker speakers headphones output',
    'menu_sounds': 'interface sounds beep click theme navigation mute own custom',
    'drives': 'network share nas smb samba cifs nfs server folder roms connect mount password',
    'network': 'cable wired internet wifi ethernet lan ip address static dhcp dns router connection online',
    'bluetooth': 'wireless pair pairing headset playstation ps5 dualsense',
    'controllers': 'gamepad joystick pad buttons remap mapping players 8bitdo playstation ps5 dualsense sony leave exit quit hold time',
    'consoles': 'players buttons mapping emulator rom folder tile tiles pictures artwork wikipedia system profile',
    'library': 'library games roms scan refresh artwork covers cards network share install',
    'storage': 'disk space drive free saves save data backup memory',
    'performance': 'fps frame rate overlay speed profile power saving retro modern next gen custom clock mhz boost governor memory ram safeguard',
    'time': 'clock zone date hour',
    'personalize': 'theme themes colour color font wallpaper look style appearance text size animations hints',
    'power': 'sleep shutdown shut down reboot restart off',
    'security': 'pin code lock delay hold time button buttons level levels severity critical risky normal halo chaser colour protection',
    'updates': 'upgrade system version software security patches undo linux bazzite packages', 'update_prefs': 'automatic installation notify frequency restart preview',
    'update_types': 'track channel security patches drivers experimental', 'installed': 'rollback roll back undo uninstall history version', 'catalog': 'store marketplace feature patch install',
    'system': 'about omnix ox-01 info specs hardware kernel hostname computer rename',
    'tools': 'linux notifications popups pop-ups messages do not disturb kde desktop',
    'downloads': 'transfers copying installing progress queue'}
# Rows that only appear once their page has read the hardware; findable before that too.
EXPECTED = {
    'display': ('Resolution', 'Interface Scale', 'Adaptive Sync', 'Brightness'),
    'idle': ('Dim', 'Screen Off', 'Sleep', 'Prevent Sleep in Games'),
    'drives': ('Add Network Drive',),
    'network': ('Wi-Fi Mode', 'IP Address', 'DNS Servers'),
    'bluetooth': ('Add Device',),
    'time': ('Time Zone', 'Set Automatically')}
HUB = ('Shell Color', 'Full-Screen View', 'L4', 'R4', 'L4 in Games', 'R4 in Games', 'Vibration Strength', 'Test Vibration', 'Linked Profile', 'Button Reference')
HUB_PS5 = ('Full-Screen View', 'Controller Firmware', 'Shell Color', 'Light Bar', 'Light Brightness', 'Player Lights', 'L2 Trigger', 'R2 Trigger',
           'Touchpad Navigation', 'Touchpad Button', 'Mute Button', 'Triggers in Games', 'Motion in Games', 'Linked Profile', 'Button Reference')
ORDER = {'place': 0, 'setting': 1, 'console': 2, 'program': 3, 'game': 4}


def norm(text):
    """Lower case without accents; hyphens and apostrophes vanish, so 'wifi' finds Wi-Fi."""
    text = unicodedata.normalize('NFKD', text or '').casefold()
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return ' '.join(re.sub(r'[^\w]+', ' ', re.sub(r"[-'’.]", '', text)).split())


def item(kind, name, caption, go, icon='', words='', system=None, game=None, alias=''):
    name_n = norm(name)
    return {'kind': kind, 'name': name, 'caption': caption, 'go': go, 'icon': icon, 'system': system, 'game': game,
            'alias': alias, 'hold': 0, 'norm': name_n, 'starts': ' ' + name_n, 'hay': name_n + ' ' + norm(caption + ' ' + words)}


def score(it, whole, words):
    name = it['norm']
    if whole == name or whole == it['alias']:
        return 0
    if name.startswith(whole):
        return 1
    if all(' ' + w in it['starts'] for w in words):
        return 2
    if all(w in name for w in words):
        return 3
    return 4 if all(w in it['hay'] for w in words) else None


# ----- filters and the typed shortcuts for them -----
KINDS = {'all': 'All', 'game': 'Games', 'console': 'Consoles', 'setting': 'Settings', 'program': 'Programs'}
SORTS = {'best': 'Best Match', 'name': 'Name', 'recent': 'Recently Played', 'time': 'Play Time', 'newest': 'Newest First',
         'oldest': 'Oldest First', 'added': 'Recently Added'}
GENRES = {'race, driving': 'Racing', 'role playing games': 'Role playing', 'fight': 'Fighting', "beat'em up": "Beat 'em up",
          "shoot'em up": "Shoot 'em up", 'puzzle-game': 'Puzzle', 'sport': 'Sports', 'platformer': 'Platform',
          'role-playing': 'Role playing', 'role playing': 'Role playing'}
FIELDS = {'console': 'console', 'system': 'console', 'on': 'console', 'genre': 'genre', 'year': 'year', 'players': 'players',
          'by': 'maker', 'maker': 'maker', 'developer': 'maker', 'publisher': 'maker'}


def genre(game):
    """The main genre under one name: 'Sports / Golf' and 'Sports' are both Sports."""
    main = re.split(r'\s+/\s+|;', game.get('genre') or '')[0].strip()
    return GENRES.get(main.casefold(), main[:1].upper() + main[1:])


def year(game):
    text = str(game.get('year') or '')[:4]
    return int(text) if text.isdigit() else 0


def players(game):
    """The most players a game takes, 0 when unknown."""
    return max(map(int, re.findall(r'\d+', str(game.get('players') or ''))), default=0)


class Filters:
    """What the tiles above the search keyboard are set to. Everything but the kind is about games."""
    EMPTY = {'console': None, 'genre': None, 'decade': None, 'show': 'all', 'players': None, 'sort': 'best'}

    def __init__(self):
        self.kind = 'all'
        self.clear()

    def clear(self):
        for key, value in self.EMPTY.items():
            setattr(self, key, value)

    def active(self):
        return [k for k, v in self.EMPTY.items() if getattr(self, k) != v]

    def allow(self, game, system, shown, skip=None):
        """shown(system, game, show) tells whether a game is cached, played, a favorite…  skip: leave one filter out."""
        on = lambda key: skip != key and getattr(self, key) != self.EMPTY[key]
        return not (on('console') and system != self.console or on('genre') and genre(game) != self.genre
                    or on('decade') and year(game) // 10 * 10 != self.decade
                    or on('players') and players(game) < self.players
                    or on('show') and not shown(system, game, self.show))


def span(text):
    """'1994', '1990-1995', '>1995', '<1990' or '1990s' as (first, last) year."""
    m = re.fullmatch(r'(19|20)?(\d)0s', text)
    if m:
        first = int(m[1] or ('19' if int(m[2]) >= 5 else '20')) * 100 + int(m[2]) * 10
        return first, first + 9
    m = re.fullmatch(r'(\d{4})-(\d{4})', text)
    if m:
        return int(m[1]), int(m[2])
    m = re.fullmatch(r'([<>]?)(\d{4})', text)
    if m:
        value = int(m[2])
        return {'': (value, value), '>': (value + 1, 9999), '<': (1, value - 1)}[m[1]]
    return None


def parse(text):
    """Split what was typed into (plain text, [tests a game has to pass], phrases, words to leave out).

    Understands "exact words", -without, 1990s, and year: genre: console: players: by: with a value."""
    phrases, out, tests, plain = [], [], [], []

    def quoted(m):
        phrases.append(norm(m[1]))
        return ' '
    text = re.sub(r'(?<!\S)"([^"]+)"?', quoted, text)
    for word in text.split():
        key, _, value = word.partition(':')
        field = FIELDS.get(key.casefold()) if value else None
        years = span(word) if word.endswith('s') else span(value) if field == 'year' else None
        if years:
            tests.append(lambda it, y=years: y[0] <= year(it['game']) <= y[1])
        elif field == 'players' and value.rstrip('+').isdigit():
            tests.append(lambda it, n=int(value.rstrip('+')): players(it['game']) >= n)
        elif field == 'genre':
            tests.append(lambda it, v=norm(value): v in norm(genre(it['game']) + ' ' + (it['game'].get('genre') or '')))
        elif field == 'console':
            tests.append(lambda it, v=norm(value): v == it['system'] or v in norm(it['caption']))
        elif field == 'maker':
            tests.append(lambda it, v=norm(value): v in norm(f"{it['game'].get('developer')} {it['game'].get('publisher')}"))
        elif field or word.endswith(':') and word[:-1].casefold() in FIELDS:
            continue  # still being typed
        elif word[0] == '-' and len(word) > 1:
            out.append(norm(word))
        elif word != '-':
            plain.append(word)
    return ' '.join(plain), tests, [p for p in phrases if p], [w for w in out if w]


def search(items, text, last=None, limit=400, filters=None, shown=None, stats=None):
    """(best matches, how many matched, how many of each kind). last(item): when a game was last played.

    stats(item) gives (played seconds, date added) for the orders that need them."""
    f = filters or Filters()
    plain, tests, phrases, out = parse(text)
    whole = norm(plain)
    words = whole.split()
    counts = dict.fromkeys(KINDS, 0)
    if not (words or tests or phrases or out or f.kind != 'all'):
        return [], 0, counts
    only_games = bool(tests)
    found = []
    for it in items:
        game = it['game']
        if only_games and game is None:
            continue
        n = score(it, whole, words) if words else 0
        if n is None or any(p not in it['hay'] for p in phrases) or any(' ' + w in ' ' + it['hay'] for w in out):
            continue
        if game is not None and (not all(t(it) for t in tests) or f.kind == 'game' and not f.allow(
                game, it['system'], shown)):
            continue
        kind = 'setting' if it['kind'] == 'place' else it['kind']
        counts[kind] += 1
        counts['all'] += 1
        if f.kind in ('all', kind):
            found.append((n, it))
    name = lambda it: it['norm']
    if f.kind == 'game' and f.sort != 'best':
        key = {'name': lambda r: (name(r[1]),), 'recent': lambda r: (-last(r[1]), name(r[1])),
               'time': lambda r: (-stats(r[1])[0], name(r[1])), 'added': lambda r: (-stats(r[1])[1], name(r[1])),
               'newest': lambda r: (-year(r[1]['game']), name(r[1])),
               'oldest': lambda r: (year(r[1]['game']) or 9999, name(r[1]))}[f.sort]
    elif not words:
        key = lambda r: (ORDER[r[1]['kind']], name(r[1]))
    else:
        key = lambda r: (r[0], ORDER[r[1]['kind']], -(last(r[1]) if last and r[1]['game'] else 0), len(name(r[1])),
                         name(r[1]))
    found.sort(key=key)
    return [it for _, it in found[:limit]], len(found), counts


def command(line, name):
    """A desktop entry's Exec line as arguments, without its file placeholders."""
    out = []
    for word in shlex.split(line):
        if word in ('@@', '@@u') or re.fullmatch(r'%[a-bd-zA-Z]', word):
            continue
        out.append(word.replace('%c', name).replace('%%', '%'))
    return out


def programs():
    """Installed desktop programs: [(name, description, argv, window class, icon)]."""
    import gi
    gi.require_version('Gio', '2.0')
    from gi.repository import Gio
    found = {}
    for app in Gio.AppInfo.get_all():
        ident, line = app.get_id() or '', app.get_commandline()
        if not app.should_show() or not line or ident in ('net.omnix.Console.desktop', 'steam.desktop'):
            continue
        name = app.get_display_name()
        try:
            argv = command(line, name)
        except ValueError:
            continue
        if not argv:
            continue
        if app.get_boolean('Terminal'):
            argv = ['konsole', '--separate', '-e', *argv]
        emulator = ident.startswith('omnix-')
        wm = (app.get_startup_wm_class() or '').rstrip(';')
        rank = 0 if emulator else 2 if 'flatpak' in argv[0] else 1
        found.setdefault(norm(name), []).append(
            (rank, name, 'Emulator' if emulator else app.get_description() or '', argv, wm, app.get_icon()))
    out = []
    for same in found.values():
        same.sort(key=lambda a: a[0])
        # the console's own launcher for an emulator replaces the plain Flatpak entry of the same name
        out += [a[1:] for a in same if not (a[0] == 2 and same[0][0] == 0)]
    return out
