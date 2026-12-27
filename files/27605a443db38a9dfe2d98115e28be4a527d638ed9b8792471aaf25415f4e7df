"""Download and cache ROM metadata and artwork independently of game files."""

import json
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import unicodedata
from contextlib import closing
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen
from xml.etree.ElementTree import ParseError, iterparse
from zipfile import BadZipFile, ZipFile

import steam
from storage import title_id

ROOT = Path.home() / '.local/share/omnix/cards'
EDITS = Path.home() / '.config/omnix/edits.json'
EDIT_FIELDS = [('name', 'Name'), ('year', 'Year'), ('genre', 'Genre'), ('developer', 'Developer'),
               ('publisher', 'Publisher'), ('players', 'Players'), ('description', 'Description')]
CATALOG_URL = 'https://gamesdb.launchbox-app.com/Metadata.zip'
IMAGE_URL = 'https://images.launchbox-app.com/'
CATALOG_VERSION = 3  # 2: with ESRB ratings, 3: with every kind of picture that shows the front, 4: with Windows games
PLATFORMS = {
    '3do': '3DO Interactive Multiplayer',
    'amiga': 'Commodore Amiga', 'amigacd32': 'Commodore Amiga CD32', 'c64': 'Commodore 64',
    'atari2600': 'Atari 2600', 'atari5200': 'Atari 5200', 'atari7800': 'Atari 7800',
    'atarijaguar': 'Atari Jaguar', 'atarilynx': 'Atari Lynx', 'atarist': 'Atari ST',
    'mame': 'Arcade', 'fbneo': 'Arcade', 'neogeo': 'SNK Neo Geo AES',
    'dreamcast': 'Sega Dreamcast', 'gamegear': 'Sega Game Gear', 'genesis': 'Sega Genesis',
    'mastersystem': 'Sega Master System', 'megadrive': 'Sega Genesis', 'saturn': 'Sega Saturn',
    'sega32x': 'Sega 32X', 'segacd': 'Sega CD', 'naomi': 'Sega Naomi',
    'nes': 'Nintendo Entertainment System', 'fds': 'Nintendo Famicom Disk System',
    'snes': 'Super Nintendo Entertainment System', 'gb': 'Nintendo Game Boy',
    'gba': 'Nintendo Game Boy Advance', 'gbc': 'Nintendo Game Boy Color',
    'n3ds': 'Nintendo 3DS', 'n64': 'Nintendo 64', 'n64dd': 'Nintendo 64DD',
    'nds': 'Nintendo DS', 'gc': 'Nintendo GameCube', 'switch': 'Nintendo Switch',
    'wii': 'Nintendo Wii', 'wiiu': 'Nintendo Wii U', 'virtualboy': 'Nintendo Virtual Boy',
    'psx': 'Sony Playstation', 'ps2': 'Sony Playstation 2', 'ps3': 'Sony Playstation 3',
    'ps4': 'Sony Playstation 4', 'ps5': 'Sony Playstation 5', 'psp': 'Sony PSP',
    'psvita': 'Sony Playstation Vita', 'xbox': 'Microsoft Xbox', 'xbox360': 'Microsoft Xbox 360',
    'pcengine': 'NEC TurboGrafx-16', 'pcenginecd': 'NEC TurboGrafx-CD',
    'scummvm': 'ScummVM', 'wswan': 'WonderSwan', 'wswanc': 'WonderSwan Color',
}
PLATFORM_COMPANIONS = {'psp': ('Sony PSP Minis',)}
# The catalog knows many newer games (Helldivers II) only as Windows games. They are never a console of their own here.
WINDOWS, WINDOWS_SINCE = 'Windows', 2006
RELATIVES = {'ps5': ('ps4', 'windows', 'ps3'), 'ps4': ('ps5', 'windows', 'ps3'), 'ps3': ('ps4', 'ps5', 'windows'), 'gbc': ('gb',), 'gb': ('gbc',),
             'fds': ('nes',), 'nes': ('fds',), 'n64dd': ('n64',), 'xbox360': ('xbox', 'windows'), 'switch': ('wiiu', 'windows'),
             'wiiu': ('switch', 'wii'), 'megadrive': ('mastersystem',), 'genesis': ('mastersystem',), 'psp': ('psx', 'psvita'),
             'pcenginecd': ('pcengine',), 'pcengine': ('pcenginecd',), 'wswan': ('wswanc',), 'wswanc': ('wswan',)}


def platforms_of(system):
    """The names the catalog has for a console."""
    return (WINDOWS,) if system == 'windows' else (PLATFORMS[system], *PLATFORM_COMPANIONS.get(system, ()))


# What can stand for the cover, best first: many games, above all downloads and arcade games, never had a box.
IMAGE_TYPES = {name: ('covers', i) for i, name in enumerate((
    'Box - Front', 'Box - Front - Reconstructed', 'Fanart - Box - Front', 'Steam Poster', 'Epic Games Poster', 'GOG Poster',
    'Origin Poster', 'Amazon Poster', 'Advertisement Flyer - Front', 'Box - 3D', 'Square', 'Cart - Front', 'Disc'))}
IMAGE_TYPES.update({
    'Fanart - Background': ('fanart', 0),
    'Screenshot - Gameplay': ('screenshots', 0),
    'Screenshot - Game Title': ('screenshots', 1),
})
REGIONS = {
    'usa': 'North America', 'us': 'North America', 'north america': 'North America',
    'europe': 'Europe', 'eur': 'Europe', 'japan': 'Japan', 'jpn': 'Japan',
    'korea': 'Korea', 'asia': 'Asia', 'china': 'China', 'australia': 'Australia',
    'brazil': 'Brazil', 'france': 'France', 'germany': 'Germany',
    'spain': 'Spain', 'italy': 'Italy', 'united kingdom': 'United Kingdom',
}
ROM_TAG = re.compile(
    r'\s*[\[(](?:USA\b|US\b|Europe\b|Japan\b|World\b|Korea\b|Asia\b|China\b|'
    r'Australia\b|Brazil\b|France\b|Germany\b|Spain\b|Italy\b|United Kingdom\b|'
    r'En\b|Ja\b|Fr\b|De\b|Es\b|Rev\b|v\d|Disc\b|Disk\b|Unl\b|'
    r'Demo\b|Beta\b|Proto\b|Redump\b|N?DSi Enhanced\b|[UJEWK](?=[)\]]))[^)\]]*[)\]]', re.I,
)
PSP_TAG = re.compile(r'\s+(?:v[\d.]+\s+)?(?:USA|EUR|JPN|ASIA)\s+(?:PSN\s+)?PSP-[a-z0-9]+$', re.I)
ROM_EXTENSION = re.compile(
    r'\.(?:7z|zip|iso|xiso|dec|bin|cue|m3u|chd|nsp|nsz|xci|xcz|3ds|cci|'
    r'nes|sfc|smc|gba|gbc|gb|nds|n64|z64|v64|gcm|rvz|wbfs|rom|md|gen|'
    r'cso|pbp|ps3|ps3dir|ps4|ps5|wua|wud|pkg|dol|a26|a52|a78|lnx|'
    r'gg|sms|32x|ngp|ngc|pce|sg|col|d64|prg|adf|ipf|lha|scummvm)$', re.I,
)


ARTICLE = re.compile(r'^(.*?),\s*(the|an|a)(?=\s*(?:[-:~]|$))', re.I)


def cleaned(value):
    value = re.sub(r'^3DS\d+\s*-\s*', '', value.strip().replace('_',' '), flags=re.I)
    while match := ROM_EXTENSION.search(value):
        value = value[:match.start()]
    value = ROM_TAG.sub('', PSP_TAG.sub('',value)).strip()
    return re.sub(r'\s+Base$', '', value, flags=re.I)


def normalized(value):
    value = ARTICLE.sub(r'\2 \1', cleaned(value))  # also "Simpsons, The - Road Rage"
    value = unicodedata.normalize('NFKD', value.casefold()).replace('&', ' and ')
    return ''.join(c for c in value if c.isalnum())


FOLDERS = ('ps3', 'ps4', 'ps5')  # their games can be folders
NOT_A_GAME = re.compile(r'^zzz\(notgame\):\s*', re.I)
GROUPS = re.compile(r'\s*(?:\([^()]*\)|\[[^\[\]]*\])')
RELEASE = re.compile(r'\s+(?:v\d\S*\s+)?(?:(?:USA|EUR|JPN|ASIA|MULTI\d*|PSN|Minis|PROPER|READNFO)\s+)*PSP(?:[- ]\w+)?$', re.I)
SYSTEM_NAME = re.compile(r'\s*(?:-\s*|\s)(?:PS[1-5]|PSP|NSP|XCI|NKIT)$', re.I)
ROMAN = {'ii': '2', 'iii': '3', 'iv': '4', 'vi': '6', 'vii': '7', 'viii': '8', 'ix': '9'}


def plain(value):
    """A title without anything that a file name adds: every bracket, the release group, dots in place of spaces."""
    value = NOT_A_GAME.sub('', cleaned(value))
    if ' ' not in value and (value.count('.') > 1 or value.count('_') > 1):
        value = value.replace('.', ' ')
    before = None
    while before != value:
        before, value = value, GROUPS.sub('', value).strip()
    value = re.sub(r'[.\s-]nkit$', '', value, flags=re.I)
    return SYSTEM_NAME.sub('', RELEASE.sub('', value)).strip(' -_.') or cleaned(value)


def title_words(value):
    """The words that tell titles apart; 'II' is '2', and an article does not count."""
    value = unicodedata.normalize('NFKD', value.casefold()).replace('&', ' and ').replace("'", '').replace('’', '')
    words = re.findall(r'[a-z0-9]+', ''.join(c for c in value if not unicodedata.combining(c)))
    return tuple(ROMAN.get(w, w) for w in words if w not in ('the', 'a', 'an'))


class Inside:
    """The titles in the files, for one run. A share that does not answer must not hold it up: a file gets a few seconds,
    and after two that took longer no more are read."""
    WAIT = 6

    def __init__(self):
        self.known, self.slow = {}, 0

    def title(self, game):
        path = game['path']
        if path not in self.known and self.slow < 2:
            found = []
            reader = threading.Thread(target=lambda: found.append(disc_title(game)), daemon=True, name='title in the file')
            reader.start()
            reader.join(self.WAIT)
            self.slow += not found
            self.known[path] = found[0] if found else ''
        return self.known.get(path, '')


def disc_title(game):
    """The title that is written in the file itself, for files that are named after their number (SXFE52.wbfs)."""
    path = Path(game['path'])
    try:
        if path.is_dir():
            return folder_title(path)
        with path.open('rb') as file:
            start = file.read(0x300)
            if start[:4] == b'\0PBP':
                begin, end = (int.from_bytes(start[i:i + 4], 'little') for i in (8, 12))
                file.seek(begin)
                return sfo_title(file.read(min(65536, max(0, end - begin))))
        at = {b'WBFS': 0x220, b'RVZ\x01': 0x78, b'WIA\x01': 0x78}.get(start[:4], 0x20)
        disc = start[at - 0x20:at + 0x40]
        if disc[0x18:0x1c] != b'\x5d\x1c\x9e\xa3' and disc[0x1c:0x20] != b'\xc2\x33\x9f\x3d':  # Wii, GameCube
            return ''
        return disc[0x20:].split(b'\0')[0].decode('ascii', 'ignore').strip()
    except OSError:
        return ''


def folder_title(path):
    """A PlayStation game that is a folder says its title in sce_sys; the folder may be called anything."""
    for base in (path, *sorted(p for p in path.iterdir() if p.is_dir())[:20]):
        for file in (base / 'sce_sys/param.json', base / 'sce_sys/param.sfo', base / 'PS3_GAME/PARAM.SFO', base / 'PARAM.SFO'):
            if not file.is_file() or file.stat().st_size > 2**20:
                continue
            data = file.read_bytes()
            if file.suffix == '.json':
                try:
                    names = json.loads(data)['localizedParameters']
                    name = (names.get('en-US') or names[names['defaultLanguage']])['titleName']
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
            else:
                name = sfo_title(data)
            if isinstance(name, str) and name.strip():
                return re.sub('[™®©]', '', ' '.join(name.split()))[:200]
    return ''


def sfo_title(data):
    if data[:4] != b'\0PSF':
        return ''
    number = lambda at, size=4: int.from_bytes(data[at:at + size], 'little')
    keys, values = number(8), number(12)
    for i in range(min(64, number(16))):
        at = 20 + i * 16
        if data[keys + number(at, 2):].split(b'\0')[0] == b'TITLE':
            begin = values + number(at + 12)
            return data[begin:begin + number(at + 4)].split(b'\0')[0].decode('utf-8', 'ignore').strip()
    return ''


def rom_names(game):
    path = Path(game['path'])
    filename = path.name
    if filename.casefold() == 'eboot.bin':
        filename = path.parents[2].name if path.parent.name.casefold() == 'usrdir' else path.parent.name
    elif filename.casefold() in ('default.xex','eboot.pbp'):
        filename = path.parent.name
    return list(dict.fromkeys(filter(None, (normalized(filename), normalized(game['name'])))))


REGION_TAG = re.compile(r'\((?:[^)]*\b)?(?:usa|us|europe|japan|world|korea|asia|china|brazil|australia|france|germany|spain|italy)\b', re.I)


def preferred_regions(path):
    selected = []
    for tags in re.findall(r'\(([^)]+)\)', Path(path).name.casefold()):
        selected.extend(REGIONS[tag.strip()] for tag in tags.split(',') if tag.strip() in REGIONS)
    return list(dict.fromkeys([*selected, 'North America', 'World', '', 'Europe', 'Japan']))


def records(xml, stop):
    events = iterparse(xml, events=('start', 'end'))
    _, root = next(events)
    depth = 1
    for event, item in events:
        if event == 'start':
            depth += 1
        else:
            if depth == 2:
                if stop.is_set():
                    raise InterruptedError
                yield item
                root.clear()
            depth -= 1


def image_name(value):
    path = Path(value)
    if (not value or path.name != value or '\\' in value or
            path.suffix.lower() not in ('.png', '.jpg', '.jpeg', '.webp')):
        return ''
    return value


def connect(path, read_only=False):
    target = path.resolve().as_uri() + '?mode=ro' if read_only else path
    db = sqlite3.connect(target, uri=read_only)
    db.row_factory = sqlite3.Row
    return db


class Catalog:
    def __init__(self, directory):
        self.directory = directory
        self.path = directory / 'catalog.sqlite3'

    def ready(self, stop, progress):
        self.directory.mkdir(parents=True, exist_ok=True)
        existing = self.path.is_file()
        stamp = self.directory / 'catalog.json'
        state = {}
        if existing:
            try:
                state = json.loads(stamp.read_text())
                if state.get('version') != CATALOG_VERSION:
                    state = {}
                elif time.time() - state['checked'] < 86400:
                    return ''
            except (OSError, ValueError, KeyError, TypeError):
                state = {}
        headers = {'User-Agent': 'Omnix/1.0'}
        if state.get('etag') and existing:
            headers['If-None-Match'] = state['etag']
        progress('Checking the LaunchBox catalog')
        try:
            with tempfile.TemporaryDirectory(dir=self.directory) as stage:
                archive = Path(stage) / 'catalog.zip'
                try:
                    with urlopen(Request(CATALOG_URL, headers=headers), timeout=20) as response:
                        total = int(response.headers.get('Content-Length') or 0)
                        etag = response.headers.get('ETag', '')
                        with archive.open('wb') as output:
                            self.copy(response, output, stop, 210 * 2**20, progress, total)
                except HTTPError as error:
                    if error.code != 304 or not existing:
                        raise
                    etag = state.get('etag', '')
                else:
                    progress('Indexing the catalog')
                    database = Path(stage) / 'catalog.sqlite3'
                    self.build(archive, database, stop)
                    if stop.is_set():
                        raise InterruptedError
                    database.replace(self.path)
                tmp = Path(stage) / 'catalog.json'
                tmp.write_text(json.dumps({'checked': time.time(), 'etag': etag, 'version': CATALOG_VERSION}))
                tmp.replace(stamp)
        except InterruptedError:
            raise
        except (OSError, HTTPException, ValueError, KeyError, sqlite3.DatabaseError, BadZipFile, ParseError) as error:
            if existing:
                return 'Using the saved catalog · update unavailable'
            raise ValueError(f'Could not download the game catalog ({error}).') from error
        return ''

    @staticmethod
    def copy(response, output, stop, limit, progress=None, total=0):
        received = 0
        while block := response.read(256 * 1024):
            if stop.is_set():
                raise InterruptedError
            received += len(block)
            if received > limit:
                raise ValueError('Download exceeded its size limit.')
            output.write(block)
            if progress and total:
                progress(f'Downloading the catalog · {min(100, received * 100 // total)}%')
        if total and received != total:
            raise ValueError('The download ended before it was complete.')

    @staticmethod
    def build(archive, target, stop):
        platforms = set(PLATFORMS.values()).union(*PLATFORM_COMPANIONS.values())
        with ZipFile(archive) as bundle, closing(connect(target)) as db:
            db.executescript("""
                CREATE TABLE games (id INTEGER PRIMARY KEY, platform TEXT NOT NULL,
                    name TEXT NOT NULL, normalized TEXT NOT NULL, year TEXT,
                    description TEXT, genre TEXT, developer TEXT, publisher TEXT,
                    players TEXT, rating TEXT, votes TEXT, esrb TEXT);
                CREATE TABLE aliases (id INTEGER, normalized TEXT);
                CREATE TABLE images (id INTEGER, role TEXT, region TEXT,
                    priority INTEGER, file TEXT, checksum TEXT, PRIMARY KEY (id, role, region, priority));
            """)
            ids = set()
            member = bundle.getinfo('Metadata.xml')
            if member.file_size > 1024 * 2**20:
                raise ValueError('The catalog XML is too large.')
            with bundle.open(member) as xml:
                for item in records(xml, stop):
                    get = item.findtext
                    game_id = get('DatabaseID', '')
                    if not game_id.isdecimal():
                        continue
                    game_id = int(game_id)
                    if item.tag == 'Game':
                        platform = get('Platform', '')
                        if platform not in platforms:
                            year = (get('ReleaseYear') or get('ReleaseDate', ''))[:4]
                            if platform != WINDOWS or not year.isdecimal() or int(year) < WINDOWS_SINCE:
                                continue
                        name = get('Name', '').strip()
                        if not name:
                            continue
                        ids.add(game_id)
                        db.execute('INSERT OR IGNORE INTO games VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)', (
                            game_id, platform, name, normalized(name),
                            get('ReleaseYear') or get('ReleaseDate', '')[:4],
                            get('Overview', '')[:5000], get('Genres', ''),
                            get('Developer', ''), get('Publisher', ''), get('MaxPlayers', ''),
                            get('CommunityRating', ''), get('CommunityRatingCount', ''),
                            get('ESRB', ''),
                        ))
                    elif item.tag == 'GameAlternateName' and game_id in ids:
                        alias = normalized(get('AlternateName', ''))
                        if alias:
                            db.execute('INSERT INTO aliases VALUES (?,?)', (game_id, alias))
                    elif item.tag == 'GameImage' and game_id in ids:
                        kind = IMAGE_TYPES.get(get('Type', ''))
                        name = image_name(get('FileName', ''))
                        if kind and name:
                            role, priority = kind
                            db.execute('INSERT OR IGNORE INTO images VALUES (?,?,?,?,?,?)',
                                       (game_id, role, get('Region', ''), priority, name, get('CRC32', '')))
            if not ids:
                raise ValueError('The catalog did not include any supported games.')
            db.executescript("""
                CREATE INDEX games_title ON games (platform, normalized);
                CREATE INDEX games_name ON games (normalized);
                CREATE INDEX alias_title ON aliases (normalized, id);
            """)
            db.commit()

    @staticmethod
    def match(db, system, game, saved=None):
        """Only the same title, letter for letter (also for the age ratings, where a guess could let a child in)."""
        platforms = platforms_of(system)
        available = 'platform IN ('+','.join('?' for _ in platforms)+')'
        if saved:
            found = (db.execute(f'SELECT * FROM games WHERE {available} AND id=?', (*platforms, saved)).fetchone()
                     or db.execute('SELECT * FROM games WHERE id=?', (saved,)).fetchone())
            if found:
                return [found]
        names = rom_names(game)
        exact = {}
        for name in names:
            query = f"""
                SELECT * FROM games WHERE {available} AND normalized=?
                UNION SELECT g.* FROM aliases a JOIN games g ON g.id=a.id
                    WHERE g.{available} AND a.normalized=?
                ORDER BY year, name, id
            """
            for row in db.execute(query, (*platforms, name, *platforms, name)):
                exact[row['id']] = row
        return list(exact.values())[:10]

    @staticmethod
    def search(db, system, text, limit=12):
        """Catalog rows whose title contains every word of text: this console first, then other platforms."""
        words = [w for w in (normalized(part) for part in text.replace('&', ' and ').split()) if w]
        if not words:
            return []
        platforms = platforms_of(system)
        has = ' AND '.join('normalized LIKE ?' for _ in words)
        where = f'({has} OR id IN (SELECT id FROM aliases WHERE {has}))'
        args = [f'%{w}%' for w in words] * 2
        marks = ','.join('?' for _ in platforms)
        target = normalized(text)
        called = {row['id'] for row in db.execute('SELECT id FROM aliases WHERE normalized=?', (target,))}

        def ranked(rows):
            return sorted(rows, key=lambda r: (r['id'] not in called, -SequenceMatcher(None, r['normalized'], target).ratio(), r['year'] or ''))
        here = ranked(db.execute(f'SELECT * FROM games WHERE platform IN ({marks}) AND {where} LIMIT 200',
                                 (*platforms, *args)).fetchall())
        rows = here[:limit]
        if len(rows) < limit:
            other = ranked(db.execute(f'SELECT * FROM games WHERE platform NOT IN ({marks}) AND {where} LIMIT 200',
                                      (*platforms, *args)).fetchall())
            rows += other[:limit - len(rows)]
        return rows

    @staticmethod
    def images(db, game_id, path):
        regions = preferred_regions(path)
        images = {}
        for row in db.execute('SELECT * FROM images WHERE id=? ORDER BY file', (game_id,)):
            region = row['region']
            order = (row['priority'], regions.index(region) if region in regions else len(regions))
            role = row['role']
            if role not in images or order < images[role][0]:
                images[role] = (order, row['file'], row['checksum'])
        return {role: (file, checksum) for role, (_, file, checksum) in images.items()}


class Matcher:
    """Finds the catalog entry of a file, step by step: the same title, the title without what the file name adds, and
    then one that holds it whole. What stays unclear is a list for a person to choose from."""
    def __init__(self, db):
        self.db, self.lists, self.inside = db, {}, Inside()

    def platform(self, system):
        if system not in self.lists:
            names = platforms_of(system)
            rows = self.db.execute('SELECT id, name, normalized, votes FROM games WHERE platform IN (%s)' % ','.join('?' * len(names)), names)
            titles, by_name = [], {}
            for row in rows:
                title = NOT_A_GAME.sub('', GROUPS.sub('', row['name'])).strip()
                titles.append((row['id'], title_words(title)))
                by_name.setdefault(normalized(title), []).append(row['id'])
            self.lists[system] = titles, by_name
        return self.lists[system]

    def rows(self, ids):
        found = (self.db.execute('SELECT * FROM games WHERE id=?', (i,)).fetchone() for i in dict.fromkeys(ids))
        return [row for row in found if row]

    @staticmethod
    def titles(game):
        """The titles a file may have, as they are read: without additions, and both sides of "A ~ B"."""
        path = Path(game['path'])
        name = path.parent.name if path.name.casefold() in ('eboot.bin', 'eboot.pbp', 'default.xex') else path.name
        out = []
        for value in (name, game['name']):
            serial = re.match(r'^[A-Z]{4}\d{5}\s*-?\s*\[([^\]]+)\]', value)  # BLUS31584-[The title].ps3
            whole = plain(serial[1] if serial else value)
            out += [part.strip() for part in (whole, *whole.split(' ~ ')) if part.strip()]
        return list(dict.fromkeys(out))

    @staticmethod
    def best(rows, game):
        """One of several with the same title, when it is clear which: the region and state of the file, then how known it is."""
        if len(rows) < 2:
            return rows
        file, names = Path(game['path']).name.casefold(), {normalized(t) for t in Matcher.titles(game)}
        unfinished = re.compile(r'\((?:[^)]*\b)?(?:proto|beta|demo|hack|homebrew|unlicensed|unl)\b', re.I)
        home = preferred_regions(file)[0] if REGION_TAG.search(file) else 'North America'

        def rank(row):
            name = row['name']
            tags = {REGIONS[t] for t in re.findall(r'[a-z ]+', ' '.join(re.findall(r'\(([^)]*)\)', name.casefold()))) if t in REGIONS}
            said = [w for w in re.findall(r'\(([^)]*)\)', name.casefold()) if w not in REGIONS and f'({w})' in file]  # the publisher
            return (bool(said), bool(unfinished.search(name)) == bool(unfinished.search(file)), not tags or home in tags,
                    normalized(GROUPS.sub('', name)) in names, normalized(name) in names or home in tags)

        def votes(row):
            return int(row['votes'] or 0) if str(row['votes'] or 0).isdecimal() else 0
        top = max(map(rank, rows))
        left = sorted((row for row in rows if rank(row) == top), key=lambda row: (-votes(row), row['id']))
        if len(left) > 1 and len({(normalized(row['name']), row['year']) for row in left}) > 1 and votes(left[0]) < max(3, 3 * votes(left[1])):
            return left
        return left[:1]

    def same_title(self, system, titles, game):
        by_name = self.platform(system)[1]
        for title in titles:
            key = normalized(title)
            ids = by_name.get(key, [])
            if not ids and key:
                ids = [row['id'] for row in Catalog.match(self.db, system, {'path': title, 'name': title})]
            if ids:
                return self.best(self.rows(ids), game), len(set(ids)) == 1
        return [], False

    def holding(self, system, titles, game):
        """Entries that have the whole title in theirs, or the other way round; never with another number."""
        for title in titles:
            mine = title_words(title)
            if len(mine) < 2 or len(''.join(mine)) < 8:
                continue
            numbers = sorted(w for w in mine if w.isdecimal())
            near = [(i, words) for i, words in self.platform(system)[0] if sorted(w for w in words if w.isdecimal()) == numbers]
            found = [i for i, words in near if inside(mine, words) or
                     len(words) > 1 and len(''.join(words)) >= 8 and 2 * len(words) >= len(mine) and inside(words, mine)]
            if not found:  # a letter that differs
                text = ' '.join(mine)
                match = SequenceMatcher(None, '', text)
                scores = []
                for i, words in near:
                    match.set_seq1(' '.join(words))
                    if match.real_quick_ratio() >= .93 and match.quick_ratio() >= .93 and match.ratio() >= .93:
                        scores.append(i)
                found = scores
            if found:
                return self.best(self.rows(found), game)
        return []

    def find(self, system, game, saved=None):
        """(entries, sure): one entry is the answer, several are a question. sure: the title is really the same, and no other game has it."""
        if steam.is_steam(saved):  # Steam is off or did not answer
            saved = None
        exact = Catalog.match(self.db, system, game, saved) if saved or system not in FOLDERS or not self.inside.title(game) else []
        if exact and not saved and any('(' in row['name'] for row in exact):  # "Name (Japan)": there may be others of that name
            by_name = self.platform(system)[1]
            exact = self.rows([row['id'] for row in exact] + [i for name in rom_names(game) for i in by_name.get(name, ())])
        if exact:
            return self.best(exact, game), len(exact) == 1
        titles = self.titles(game)
        inner = self.inside.title(game) if system in FOLDERS else ''
        if inner:  # what the game says it is, before what its folder is called
            titles = [plain(inner)]
        found, sure = self.same_title(system, titles, game)
        if found:
            return found, sure
        if system in ('wii', 'gc', 'psp', 'psx'):
            inner = self.inside.title(game)
            if inner:
                titles.insert(0, plain(inner))
                found, sure = self.same_title(system, titles[:1], game)
                if found:
                    return found, sure
        near = RELATIVES.get(system, ())
        found = [] if 'windows' in near else self.holding(system, titles, game)
        for other in near:
            found = found or self.same_title(other, titles, game)[0]
        if not found and 'windows' in near:  # newer games: the same title elsewhere says more than a longer one here
            found = self.holding(system, titles, game)
        return found, False

    def called(self, system, game):
        """What the game says it is; else what its file or folder is called."""
        inner = self.inside.title(game) if system in FOLDERS else ''
        return [plain(inner)] if inner else self.titles(game)

    def suggest(self, system, game, query=None, limit=12):
        """Something to choose from: the words of the title, with fewer and fewer of them until the catalog knows some."""
        out = {}
        titles = [query] if query else self.titles(game)
        if not query:
            inner = self.inside.title(game) if system in ('wii', 'gc', 'psp', 'psx', *FOLDERS) else ''
            titles = [*([plain(inner)] if inner else []), *titles]
            for row in self.find(system, game)[0]:
                out[row['id']] = row
        for title in titles:
            words = title.replace(' - ', ' ').replace(':', ' ').split()
            tries = [words[:n] for n in range(len(words), 0, -1)] + [words[n:] for n in range(1, len(words))]
            tries += [[w] for w in sorted(words, key=len, reverse=True)]
            for some in tries:
                text = ' '.join(some)
                if some != words and len(normalized(text)) < 3 or len(some) == 1 and some[0].casefold() in ('the', 'and', 'for', 'of'):
                    continue
                rows = Catalog.search(self.db, system, text, limit)
                rows = rows or (Catalog.search(self.db, system, ' '.join(title_words(text)), limit) if title_words(text) else [])
                for row in rows:
                    out.setdefault(row['id'], row)
                if rows:
                    break
            if len(out) >= limit:
                break
        return list(out.values())[:limit]

    def cover_elsewhere(self, system, row, path):
        """The cover of the same game on another console, for one that has none of its own."""
        key = normalized(GROUPS.sub('', row['name']))
        others = [o for o in self.db.execute(
            'SELECT id, platform FROM games WHERE id<>? AND (normalized=? OR id IN (SELECT id FROM aliases WHERE normalized=?))', (row['id'], key, key))]
        near = [platforms_of(s)[0] for s in RELATIVES.get(system, ())]
        others.sort(key=lambda o: (near.index(o['platform']) if o['platform'] in near else len(near), o['id']))
        for other in others:
            image = Catalog.images(self.db, other['id'], path).get('covers')
            if image:
                return image
        return None


def inside(short, long):
    """Whether these words stand in the others, one after the other."""
    return any(long[i:i + len(short)] == short for i in range(len(long) - len(short) + 1))


class CardStore:
    def __init__(self, root=ROOT):
        self.root = root
        self.records = {}
        try:
            self.edits = {k: v for k, v in json.loads(EDITS.read_text()).items() if isinstance(v, dict)}
        except (OSError, ValueError, AttributeError):
            self.edits = {}
        for file in (root/'titles').glob('*.json'):
            try:
                card = json.loads(file.read_text())
                if isinstance(card.get('info'), dict) and isinstance(card.get('art'), dict):
                    self.records[file.stem] = card
            except (OSError, ValueError, AttributeError):
                continue

    def edit(self, key, field, value):
        """Set (or with an empty value, clear) one of the player's own corrections for a title."""
        row = self.edits.setdefault(key, {})
        if value:
            row[field] = value
        else:
            row.pop(field, None)
        if not row:
            self.edits.pop(key, None)
        self.save_edits()

    def reset_edits(self, key):
        self.edits.pop(key, None)
        self.save_edits()

    def save_edits(self):
        EDITS.parent.mkdir(parents=True, exist_ok=True)
        tmp = EDITS.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.edits, indent=1))
        tmp.replace(EDITS)

    def game(self, system, original):
        key = title_id(system, original)
        edits = self.edits.get(key, {})
        card = self.records.get(key)
        if not card:
            return {**original, **edits} if edits else original
        available = {}
        for role, name in card['art'].items():
            if image_name(name) and (self.root/'art'/name).is_file():
                available[role] = str(self.root/'art'/name)
        return {
            **original, **{k: v for k, v in card['info'].items() if v}, **edits,
            'art': {**original.get('art', {}), **available},
        }

    def merge(self, groups):
        merged = {}
        for system, group in groups.items():
            games = [self.game(system, game) for game in group['games']]
            games.sort(key=lambda game: (game['name'].casefold(), game['path']))
            merged[system] = {**group, 'games': games}
        return merged

    def save(self, key, card):
        directory = self.root/'titles'
        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile('w', dir=directory, delete=False) as output:
            stage = Path(output.name)
            try:
                json.dump(card, output, ensure_ascii=False)
                output.close()
                os.replace(stage, directory/(key+'.json'))
            finally:
                stage.unlink(missing_ok=True)

    def artwork(self, name, checksum, stop, url=None):
        directory = self.root/'art'
        directory.mkdir(parents=True, exist_ok=True)
        source = Path(name)
        suffix = '-'+checksum if checksum.isdecimal() else ''
        file = directory/(source.stem+suffix+source.suffix)
        if file.is_file():
            return file.name
        if shutil.disk_usage(directory).free < 512 * 2**20:
            raise OSError('Less than 512 MiB free for artwork.')
        with tempfile.NamedTemporaryFile('w+b', dir=directory, delete=False) as output:
            stage = Path(output.name)
            try:
                req = Request(url or IMAGE_URL + quote(name, safe=''), headers={'User-Agent': 'Omnix/1.0'})
                with urlopen(req, timeout=12) as response:
                    Catalog.copy(response, output, stop, 18 * 2**20,
                                 total=int(response.headers.get('Content-Length') or 0))
                output.seek(0)
                header = output.read(16)
                if not (header.startswith((b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff'))
                        or header[:4] == b'RIFF' and header[8:12] == b'WEBP'):
                    raise ValueError('The artwork server returned an unreadable image.')
                output.close()
                stage.replace(file)
            finally:
                stage.unlink(missing_ok=True)
        return file.name


def game_info(row):
    info = {key: row[key] or '' for key in
            ('name', 'description', 'genre', 'year', 'developer', 'publisher', 'players')}
    info['genre'] = ', '.join(part.strip() for part in info['genre'].split(';') if part.strip())
    try:
        if int(row['votes'] or 0) > 0:
            info['rating'] = f"{float(row['rating']):.1f}/5"
    except (TypeError, ValueError):
        pass
    return info


@dataclass
class CardJob:
    name: str
    total: int
    key: str | None = None
    status: str = 'Queued'
    at: int = 0
    done: bool = False
    stop: threading.Event = field(default_factory=threading.Event)


class CardDownloads:
    def __init__(self, store, dispatch, on_cards, on_finished, use_steam=lambda: False):
        self.store, self.use_steam = store, use_steam
        self.catalog = Catalog(store.root)
        self.dispatch = dispatch
        self.on_cards = on_cards
        self.on_finished = on_finished
        self.job = None

    def start(self, targets, name, *, update=False, choose=False, match_id=None, bulk=False, query=None):
        if self.job and not self.job.done:
            return False
        if not targets:
            return False
        targets = [(system, game, self.store.records.get(title_id(system, game)))
                   for system, game in targets]
        key = None if bulk else title_id(targets[0][0], targets[0][1])
        job = self.job = CardJob(name, len(targets), key)
        threading.Thread(
            target=self.run, args=(job, targets, update, choose, match_id, query),
            name='game-card-downloader', daemon=True,
        ).start()
        return True

    def run(self, job, targets, update, choose, match_id, query=None):
        changed = skipped = missing_art = 0
        pending = {}
        suggestions = []
        warning = ''
        try:
            warning = self.catalog.ready(job.stop, lambda phase: setattr(job, 'status', phase))
            with closing(connect(self.catalog.path, read_only=True)) as db:
                matcher = Matcher(db)
                store = steam.Steam(self.use_steam(), title_words)
                for index, (system, game, previous) in enumerate(targets, 1):
                    if job.stop.is_set():
                        raise InterruptedError
                    job.at = index
                    job.status = f'{index:,} / {job.total:,} · {game["name"]}'
                    if query is not None:
                        suggestions = self.offers(matcher, store, system, game, query)
                        skipped += 1
                        continue
                    saved_id = (previous or {}).get('id') if not choose else None
                    wanted = match_id or saved_id
                    if steam.is_steam(wanted):
                        found = store.game(wanted) if store.on else None
                        if not found:  # keep the card as it is
                            skipped += 1
                            continue
                        matches, sure = [found], False
                    else:
                        matches, sure = matcher.find(system, game, wanted)
                        if not matches and not choose and system in steam.SYSTEMS:
                            found = store.same(matcher.called(system, game))
                            matches = [found] if found else []
                    if choose or len(matches) != 1 or (match_id and matches[0]['id'] != match_id):
                        skipped += 1
                        if job.key and not match_id:
                            suggestions = self.offers(matcher, store, system, game)
                        continue
                    row = matches[0]
                    key = title_id(system, game)
                    same = previous and previous['id'] == row['id']
                    art = dict(previous['art']) if same else {}
                    if steam.is_steam(row['id']):
                        roles = dict(row['pictures'])
                        row['genre'] = store.genre(row)
                    else:
                        roles = self.catalog.images(db, row['id'], game['path'])
                        if 'covers' not in roles:
                            cover = matcher.cover_elsewhere(system, row, game['path'])
                            if cover:
                                roles['covers'] = cover
                        if 'covers' not in roles and system in steam.SYSTEMS:
                            found = store.same([GROUPS.sub('', row['name'])])
                            roles = {**(found['pictures'] if found else {}), **roles}
                    if 'fanart' in roles:
                        roles.pop('screenshots', None)
                    failures = not ('covers' in roles or 'covers' in game.get('art', {}))
                    for role, source in roles.items():
                        if not update and (role in game.get('art', {}) or
                                           role in art and (self.store.root/'art'/art[role]).is_file()):
                            continue
                        try:
                            art[role] = self.picture(source, job.stop)
                        except HTTPError as error:
                            if error.code == 429:
                                raise ValueError('Artwork server asked Omnix to retry later.') from error
                            failures = True
                        except (OSError, HTTPException, ValueError):
                            failures = True
                    if failures:
                        missing_art += 1
                    if job.stop.is_set():
                        raise InterruptedError
                    info = game_info(row)
                    if not update:
                        for field in info.keys() - {'name'}:
                            info[field] = game.get(field) or info[field]
                    card = {'id': row['id'], 'info': info, 'art': art}
                    if not match_id and (not sure or same and previous.get('loose')):
                        card['loose'] = True  # a likely one: not good enough for the age rating
                    self.store.save(key, card)
                    pending[key] = card
                    changed += 1
                    if len(pending) >= 20 or job.total == 1:
                        self.dispatch(self.on_cards, pending)
                        pending = {}
            if job.key:
                text = ('Game card updated' if update else 'Game card downloaded') if changed else (
                    'Choose a matching game' if suggestions else
                    f'Nothing in the catalog matches “{query}”' if query is not None else 'No match in the catalog')
            else:
                text = f'{changed:,} updated · {skipped:,} unmatched'
            if missing_art:
                text += f' · {missing_art:,} with unavailable artwork'
            if store.failed:
                text += ' · Steam did not answer'
            if warning:
                text += ' · ' + warning
        except InterruptedError:
            text = f'Cancelled · {changed:,} cards saved'
        except (OSError, ValueError, sqlite3.DatabaseError) as error:
            text = str(error) or 'Game card download failed'
        if pending:
            self.dispatch(self.on_cards, pending)
        self.dispatch(self.finish, job, text, suggestions)

    def offers(self, matcher, store, system, game, query=None):
        """What to choose from, the catalog's first; Steam's are marked as such."""
        rows = [dict(row) for row in matcher.suggest(system, game, query)]
        if system in steam.SYSTEMS:
            rows += store.suggest([query] if query else matcher.called(system, game))
        return rows

    def picture(self, source, stop):
        """One picture; a connection that broke off gets a second try. source: name, checksum and, for Steam, the address."""
        file, checksum, *url = source
        try:
            return self.store.artwork(file, checksum, stop, *url)
        except HTTPError:
            raise
        except (OSError, HTTPException, ValueError):
            if stop.wait(1.5):
                raise InterruptedError from None
            return self.store.artwork(file, checksum, stop, *url)

    def finish(self, job, status, suggestions):
        job.status = status
        job.done = True
        self.on_finished(job, suggestions)
        return False
