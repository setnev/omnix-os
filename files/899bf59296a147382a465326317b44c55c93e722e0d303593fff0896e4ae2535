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

from storage import title_id

ROOT = Path.home() / '.local/share/omnix/cards'
EDITS = Path.home() / '.config/omnix/edits.json'
EDIT_FIELDS = [('name', 'Name'), ('year', 'Year'), ('genre', 'Genre'), ('developer', 'Developer'),
               ('publisher', 'Publisher'), ('players', 'Players'), ('description', 'Description')]
CATALOG_URL = 'https://gamesdb.launchbox-app.com/Metadata.zip'
IMAGE_URL = 'https://images.launchbox-app.com/'
CATALOG_VERSION = 2  # 2: with ESRB ratings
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
IMAGE_TYPES = {
    'Box - Front': ('covers', 0),
    'Box - Front - Reconstructed': ('covers', 1),
    'Fanart - Background': ('fanart', 0),
    'Screenshot - Gameplay': ('screenshots', 0),
    'Screenshot - Game Title': ('screenshots', 1),
}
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


def cleaned(value):
    value = re.sub(r'^3DS\d+\s*-\s*', '', value.strip().replace('_',' '), flags=re.I)
    while match := ROM_EXTENSION.search(value):
        value = value[:match.start()]
    value = ROM_TAG.sub('', PSP_TAG.sub('',value)).strip()
    return re.sub(r'\s+Base$', '', value, flags=re.I)


def normalized(value):
    value = re.sub(r'^(.*),\s*(the|an|a)$', r'\2 \1', cleaned(value), flags=re.I)
    value = unicodedata.normalize('NFKD', value.casefold()).replace('&', ' and ')
    return ''.join(c for c in value if c.isalnum())


def rom_names(game):
    path = Path(game['path'])
    filename = path.name
    if filename.casefold() == 'eboot.bin':
        filename = path.parents[2].name if path.parent.name.casefold() == 'usrdir' else path.parent.name
    elif filename.casefold() in ('default.xex','eboot.pbp'):
        filename = path.parent.name
    return list(dict.fromkeys(filter(None, (normalized(filename), normalized(game['name'])))))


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
    def match(db, system, game, saved=None, suggested=False):
        platforms = (PLATFORMS[system], *PLATFORM_COMPANIONS.get(system, ()))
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
        if not suggested or not names:
            return list(exact.values())[:10]
        rows = db.execute(f'SELECT * FROM games WHERE {available}', platforms)
        scores = []
        for row in rows:
            if row['id'] in exact:
                continue
            title = row['normalized']
            if not any(abs(len(title) - len(name)) <= max(4, len(name)//2) for name in names):
                continue
            score = max(1.0 if min(len(title),len(name)) >= 10 and (title.startswith(name) or name.startswith(title))
                        else SequenceMatcher(None, title, name).ratio() for name in names)
            if score >= .69:
                scores.append((score, row['id'], row))
        return (list(exact.values()) + [row for _, _, row in sorted(scores, reverse=True)[:8]])[:10]

    @staticmethod
    def search(db, system, text, limit=12):
        """Catalog rows whose title contains every word of text: this console first, then other platforms."""
        words = [w for w in (normalized(part) for part in text.replace('&', ' and ').split()) if w]
        if not words:
            return []
        platforms = (PLATFORMS[system], *PLATFORM_COMPANIONS.get(system, ()))
        where = ' AND '.join('normalized LIKE ?' for _ in words)
        args = [f'%{w}%' for w in words]
        marks = ','.join('?' for _ in platforms)
        target = normalized(text)

        def ranked(rows):
            return sorted(rows, key=lambda r: (-SequenceMatcher(None, r['normalized'], target).ratio(), r['year'] or ''))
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

    def artwork(self, name, checksum, stop):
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
                req = Request(IMAGE_URL + quote(name, safe=''), headers={'User-Agent': 'Omnix/1.0'})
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
    def __init__(self, store, dispatch, on_cards, on_finished):
        self.store = store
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
                for index, (system, game, previous) in enumerate(targets, 1):
                    if job.stop.is_set():
                        raise InterruptedError
                    job.at = index
                    job.status = f'{index:,} / {job.total:,} · {game["name"]}'
                    if query is not None:
                        suggestions = [dict(row) for row in self.catalog.search(db, system, query)]
                        skipped += 1
                        continue
                    saved_id = (previous or {}).get('id') if not choose else None
                    matches = self.catalog.match(db, system, game, match_id or saved_id)
                    if choose or len(matches) != 1 or (match_id and matches[0]['id'] != match_id):
                        skipped += 1
                        if job.key and not match_id:
                            candidates = self.catalog.match(db, system, game, suggested=True) if choose or not matches else matches
                            suggestions = [dict(row) for row in candidates]
                        continue
                    row = matches[0]
                    key = title_id(system, game)
                    same = previous and previous['id'] == row['id']
                    art = dict(previous['art']) if same else {}
                    roles = self.catalog.images(db, row['id'], game['path'])
                    if 'fanart' in roles:
                        roles.pop('screenshots', None)
                    failures = not ('covers' in roles or 'covers' in game.get('art', {}))
                    for role, (file, checksum) in roles.items():
                        if not update and (role in game.get('art', {}) or
                                           role in art and (self.store.root/'art'/art[role]).is_file()):
                            continue
                        try:
                            art[role] = self.store.artwork(file, checksum, job.stop)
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
            if warning:
                text += ' · ' + warning
        except InterruptedError:
            text = f'Cancelled · {changed:,} cards saved'
        except (OSError, ValueError, sqlite3.DatabaseError) as error:
            text = str(error) or 'Game card download failed'
        if pending:
            self.dispatch(self.on_cards, pending)
        self.dispatch(self.finish, job, text, suggestions)

    def finish(self, job, status, suggestions):
        job.status = status
        job.done = True
        self.on_finished(job, suggestions)
        return False
