"""The consoles' own tiles and details: pictures and facts from Wikipedia, Wikidata and Wikimedia Commons, and the
player's changes to them. No account is needed. A tile is drawn once into a file and then used like the built-in icon."""

import hashlib
import io
import json
import re
import tempfile
import threading
import time
from dataclasses import dataclass, field
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

ROOT = Path.home() / '.local/share/omnix/consoles'
RECORDS = Path.home() / '.config/omnix/tiles.json'
PREFERENCES = Path.home() / '.config/omnix/consoles.json'  # where tiles were kept before, next to each console's settings
TILE_KEYS = ('info', 'files', 'article', 'edits', 'picture', 'tile')
THEME = Path.home() / '.local/share/omnix-emulators/library/ES-DE/themes/ps5-menu-es-de/_inc/system'
AGENT = {'User-Agent': 'Omnix/1.0'}
WIKI, DATA, COMMONS = 'en.wikipedia.org', 'www.wikidata.org', 'commons.wikimedia.org'
HOSTS = ('upload.wikimedia.org', 'thumb.wikimedia.org')
FIELDS = [('name', 'Name'), ('maker', 'Maker'), ('year', 'Release year'), ('description', 'Description')]
SIZES = {'small': ('Small', .56), 'medium': ('Medium', .72), 'large': ('Large', .86), 'full': ('Edge to edge', 1.0),
         'fill': ('Fill the tile', None)}
COLORS = {'console': ('Console colour', None), 'graphite': ('Graphite', '3a4252'), 'black': ('Black', '101216'),
          'white': ('White', 'f2f4f7'), 'red': ('Red', 'c23b3b'), 'orange': ('Orange', 'd9772b'),
          'yellow': ('Yellow', 'e0b32e'), 'green': ('Green', '3a9a58'), 'teal': ('Teal', '20969a'),
          'blue': ('Blue', '2f6fd0'), 'purple': ('Purple', '7a4cc2'), 'pink': ('Pink', 'd65a94'),
          'none': ('No background', None)}
TILE = 520
# The article about each console, where its name alone would find something else (or nothing).
ARTICLES = {
    'gb': 'Game Boy', 'gba': 'Game Boy Advance', 'gbc': 'Game Boy Color', 'n3ds': 'Nintendo 3DS', 'n64': 'Nintendo 64',
    'n64dd': '64DD', 'nds': 'Nintendo DS', 'nes': 'Nintendo Entertainment System', 'famicom': 'Nintendo Entertainment System',
    'fds': 'Famicom Disk System', 'gc': 'GameCube', 'switch': 'Nintendo Switch', 'wii': 'Wii', 'wiiu': 'Wii U',
    'virtualboy': 'Virtual Boy', 'snes': 'Super Nintendo Entertainment System', 'sfc': 'Super Nintendo Entertainment System',
    'psx': 'PlayStation (console)', 'ps2': 'PlayStation 2', 'ps3': 'PlayStation 3', 'ps4': 'PlayStation 4',
    'ps5': 'PlayStation 5', 'psp': 'PlayStation Portable', 'psvita': 'PlayStation Vita', 'xbox': 'Xbox (console)',
    'xbox360': 'Xbox 360', 'genesis': 'Sega Genesis', 'megadrive': 'Sega Genesis', 'mastersystem': 'Master System',
    'gamegear': 'Game Gear', 'segacd': 'Sega CD', 'megacd': 'Sega CD', 'sega32x': '32X', 'saturn': 'Sega Saturn',
    'dreamcast': 'Dreamcast', 'naomi': 'Sega NAOMI', 'atari2600': 'Atari 2600', 'atari5200': 'Atari 5200',
    'atari7800': 'Atari 7800', 'atarijaguar': 'Atari Jaguar', 'atarilynx': 'Atari Lynx', 'atarist': 'Atari ST',
    'amiga': 'Amiga', 'amigacd32': 'Amiga CD32', 'c64': 'Commodore 64', 'zxspectrum': 'ZX Spectrum', 'msx': 'MSX',
    'pcengine': 'TurboGrafx-16', 'pcenginecd': 'TurboGrafx-16', 'neogeo': 'Neo Geo (system)', 'ngp': 'Neo Geo Pocket',
    'ngpc': 'Neo Geo Pocket Color', 'wswan': 'WonderSwan', 'wswanc': 'WonderSwan Color', '3do': '3DO',
    'intellivision': 'Intellivision', 'colecovision': 'ColecoVision', 'vectrex': 'Vectrex', 'dos': 'MS-DOS',
    'msx1': 'MSX', 'msx2': 'MSX', 'msxturbor': 'MSX', 'mame': 'MAME', 'arcade': 'Arcade video game', 'scummvm': 'ScummVM'}
# Better than the picture on the page, which shows several models at once.
PREFERRED = {'ps2': ('PS2-Fat-Console-Set.png', 'Sony-PlayStation-2-30001-wController-L.png', 'PS2-Slim-Console-Set.png'),
             'ps3': ('Sony-PlayStation-3-CECHA01-wController-L.png', 'PS3-Fat-Console-Vert.png')}
# Where the library's artwork has no colour for a console.
OWN_COLORS = {'ps5': '3f6fe0', 'ps4': '2f5fb8', 'atarijaguar': 'c23b2c', 'steam': '2f6fb0'}
WRONG = {'Protein MSX1 PDB 1ig7.png': 'msx'}  # found under a console's name once, but not it: the tile to take instead
NOT_A_PHOTO = re.compile(r'logo|wordmark|montage|icon|screenshot|versions|diagram|motherboard|pcb|\bmap\b', re.I)
BRANDS = re.compile(r'\b(?:Nintendo|Sega|Sony|Microsoft|SNK|NEC|Bandai|Commodore|Sinclair|Mattel|Coleco|Atari|Panasonic)\b(?! [A-Z0-9])'
                    r'|\bSony(?= (?:Interactive|Computer))|\bAtari(?=,? (?:Inc|Corp))|\bCommodore(?= (?:Int|Bus))|\bMattel(?= El)|\bNEC(?= Home)')
FORMATS = ('image/png', 'image/jpeg', 'image/svg+xml', 'image/webp')


def stopped(stop):
    if stop.is_set():
        raise InterruptedError


# ----- the internet -----
class Pace:
    """Wikimedia limits how fast anybody may ask: keep a distance between requests, and wait when told to."""
    questions, downloads = 1.0, .25

    def __init__(self):
        self.next = 0
        self.stop = threading.Event()     # the running job's
        self.waiting = lambda seconds: None

    def sleep(self, seconds):
        if self.stop.wait(max(0, seconds)):
            raise InterruptedError

    def turn(self, gap):
        self.sleep(self.next - time.monotonic())
        self.next = time.monotonic() + gap


PACE = Pace()


def fetch(url, limit, gap=Pace.questions):
    for attempt in range(4):
        PACE.turn(gap)
        try:
            with urlopen(Request(url, headers=AGENT), timeout=15) as response:
                data = response.read(limit + 1)
            break
        except HTTPError as error:
            if error.code not in (429, 503) or attempt == 3:
                raise
            after = error.headers.get('Retry-After', '')
            wait = int(after) if after.isdigit() else 10 * 2 ** attempt
            if wait > 120:
                raise
            PACE.waiting(wait)
            PACE.sleep(wait + 1)
    if len(data) > limit:
        raise ValueError('The download was larger than expected.')
    return data


def api(host, **query):
    query = {'action': 'query', 'format': 'json', 'formatversion': 2, **query}
    reply = json.loads(fetch(f'https://{host}/w/api.php?{urlencode(query)}', 8 * 2**20))
    return reply.get('query', reply)


def picture(url):
    """The bytes of a Commons image, from its own servers only."""
    parts = urlparse(url)
    if parts.scheme != 'https' or parts.hostname not in HOSTS:
        raise ValueError('That picture is not on Wikimedia Commons.')
    data = fetch(url, 18 * 2**20, Pace.downloads)
    if not (data.startswith((b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff')) or data[:4] == b'RIFF' and data[8:12] == b'WEBP'):
        raise ValueError('The picture could not be read.')
    return data


def plain(html):
    text = re.sub(r'<[^>]+>', '', html or '')
    for code, char in (('&amp;', '&'), ('&quot;', '"'), ('&#039;', "'"), ('&lt;', '<'), ('&gt;', '>'), ('&nbsp;', ' ')):
        text = text.replace(code, char)
    return ' '.join(text.split())


def files(**query):
    """Commons files as {title: {...}}, with links to a copy for the tile and a small one for the list."""
    pages = api(COMMONS, prop='imageinfo', iiprop='url|mime|extmetadata', iiurlwidth=960,
                iiextmetadatafilter='LicenseShortName|Artist', **query).get('pages', [])
    out = {}
    for page in sorted(pages, key=lambda p: p.get('index', 0)):
        info = (page.get('imageinfo') or [{}])[0]
        if info.get('mime') not in FORMATS or not info.get('thumburl'):
            continue
        meta = info.get('extmetadata', {})
        about = ' · '.join(filter(None, (plain(meta.get(k, {}).get('value')) for k in ('Artist', 'LicenseShortName'))))
        name = page['title'].removeprefix('File:')
        out[name] = {'file': name, 'url': info['thumburl'],
                     'thumb': info['thumburl'].replace('/960px-', '/330px-'), 'svg': info['mime'] == 'image/svg+xml',
                     'credit': about[:120], 'label': re.sub(r'[-_]+', ' ', name.rsplit('.', 1)[0])}
    return out


def named(names):
    """Those of the files that exist: {name: {...}} in the order asked for."""
    names, found = list(dict.fromkeys(n.replace('_', ' ') for n in names if n)), {}
    for at in range(0, len(names), 50):
        found |= files(titles='|'.join('File:' + n for n in names[at:at + 50]))
    return {n: found[n] for n in names if n in found}


def lookup(titles):
    """What Wikipedia and Wikidata know, many pages at a time:
    {title: ({maker, year, description, article}, [photo names], [logo names])}. Pages that do not exist are left out."""
    out, asked = {}, list(dict.fromkeys(titles))
    for at in range(0, len(asked), 20):
        part = asked[at:at + 20]
        reply = api(WIKI, prop='extracts|pageimages|pageprops', exintro=1, explaintext=1, exlimit=20, piprop='name',
                    pilimit=50, redirects=1, ppprop='wikibase_item|disambiguation', titles='|'.join(part))
        moved = {m['from']: m['to'] for step in ('normalized', 'redirects') for m in reply.get(step, [])}
        pages = {p['title']: p for p in reply.get('pages', [])}
        found = {}
        for title in part:
            end = title
            for _ in range(3):
                end = moved.get(end, end)
            page = pages.get(end, {'missing': True})
            if not page.get('missing') and not end.startswith('List of ') and 'disambiguation' not in page.get('pageprops', {}):
                found[title] = page
        items = list({p['pageprops']['wikibase_item'] for p in found.values() if p.get('pageprops', {}).get('wikibase_item')})
        facts = api(DATA, action='wbgetentities', ids='|'.join(items), props='claims')['entities'] if items else {}
        rows = {title: describe(page, facts) for title, page in found.items()}
        makers = list({m for _, _, _, ids in rows.values() for m in ids})
        labels = {}
        for k in range(0, len(makers), 50):
            labels |= api(DATA, action='wbgetentities', ids='|'.join(makers[k:k + 50]), props='labels', languages='en|mul')['entities']
        for title, (info, photos, logos, ids) in rows.items():
            names = [labels.get(m, {}).get('labels', {}) for m in ids]
            brand = BRANDS.search(info['description'])
            info['maker'] = brand[0] if brand else ', '.join(filter(None, ((n.get('en') or n.get('mul') or {}).get('value', '') for n in names)))
            out[title] = info, photos, logos
    return out


def describe(page, facts):
    text = ' '.join(re.sub(r'\s*\([^()]*(?:listen|/)[^()]*\)', '', page.get('extract', '')).split())
    if len(text) > 700:
        text = text[:700].rsplit('. ', 1)[0].rstrip('.') + '.'
    text = re.sub(r' ?\(\s*[A-Z][A-Z -]+\)', '', text)  # how to say it
    info = {'description': text, 'article': page['title']}
    claims = facts.get(page.get('pageprops', {}).get('wikibase_item'), {}).get('claims', {})

    def values(prop):
        rows = [c for c in claims.get(prop, []) if c.get('rank') != 'deprecated']
        return [v for c in rows if (v := c['mainsnak'].get('datavalue', {}).get('value'))]
    years = [v['time'][1:5] for v in values('P577') or values('P571')]
    if years:
        info['year'] = min(years)
    makers = min(filter(None, ([v['id'] for v in values(p)] for p in ('P176', 'P178'))), key=len, default=[])[:2]
    lead = [page['pageimage']] if page.get('pageimage') else []
    photos = [n.replace('_', ' ') for n in lead + values('P18')]
    logos = [*values('P154'), *values('P8972'), *(n for n in photos if NOT_A_PHOTO.search(n))]
    photos = [n for n in photos if not NOT_A_PHOTO.search(n)]
    # The same photo often exists a second time without its background.
    cut = [n for n in photos if n.lower().endswith('.png')] + [n[:-4] + '.png' for n in photos if n.lower().endswith('.jpg')]
    return info, list(dict.fromkeys(cut + photos)), list(dict.fromkeys(logos)), makers


def articles(text):
    """Wikipedia pages for a search: [(title, what it is)]."""
    pages = api(WIKI, generator='search', gsrsearch=text, gsrlimit=12, prop='description').get('pages', [])
    return [(p['title'], p.get('description', '')) for p in sorted(pages, key=lambda p: p.get('index', 0))]


def pictures(title, text='', known=()):
    """Pictures to choose from: the photos and logos on the console's own page, then what else Commons finds."""
    found = [] if text or not known else list(named(known).values())
    words = text or re.sub(r'\s*\(.*\)', '', title) + ' (console OR logo)'
    found += files(generator='search', gsrnamespace=6, gsrlimit=24, gsrsearch=words).values()
    return list({f['file']: f for f in found}.values())[:40]


# ----- drawing a tile -----
def rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def cut_out(im):
    """Take the white backdrop away: near-white pixels that are joined to the edge. White inside the picture stays."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    r, g, b = im.convert('RGB').split()
    light = ImageChops.darker(ImageChops.darker(r, g), b).point(lambda v: 255 if v >= 236 else 0)
    small = light.resize((max(1, im.width // 2), max(1, im.height // 2)), Image.NEAREST)
    framed = Image.new('L', (small.width + 2, small.height + 2), 255)
    framed.paste(small, (1, 1))
    ImageDraw.floodfill(framed, (0, 0), 128)
    outside = framed.crop((1, 1, small.width + 1, small.height + 1)).point(lambda v: 255 if v == 128 else 0)
    outside = outside.resize(im.size, Image.NEAREST).filter(ImageFilter.MaxFilter(5))
    outside = ImageChops.multiply(outside, light)
    keep = ImageChops.invert(outside).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(.8))
    out = im.convert('RGBA')
    out.putalpha(ImageChops.multiply(out.getchannel('A'), keep))
    return out


def solid(im):
    """How much of the picture is not see-through, 0 to 1."""
    seen = im.getchannel('A').histogram()
    return sum(seen[128:]) / max(1, im.width * im.height)


def readable(im, plate):
    """A logo too close to the colour of its plate turns white, or dark on a light plate."""
    from PIL import Image, ImageStat
    alpha = im.getchannel('A')
    mask = alpha.point(lambda v: 255 if v > 128 else 0)
    if not mask.getbbox():
        return im
    mean = ImageStat.Stat(im.convert('RGB'), mask).mean
    if sum((m - p) ** 2 for m, p in zip(mean, plate)) ** .5 > 125:
        return im
    ground = .299 * plate[0] + .587 * plate[1] + .114 * plate[2]
    flat = Image.new('RGBA', im.size, (255, 255, 255, 0) if ground < 150 else (24, 26, 32, 0))
    flat.putalpha(alpha)
    return flat


def draw(source, color, size, cut, logo, scene='plain', seed=''):
    """The finished tile. source: a file; color: 'rrggbb' or None for no plate; size: a key of SIZES; scene: a key of
    scenes.KINDS, the generated picture around it. seed: the console, so that its scene is always the same."""
    import scenes
    from PIL import Image, ImageChops, ImageDraw
    Image.MAX_IMAGE_PIXELS = 40_000_000
    im = Image.open(source)
    im.thumbnail((960, 960))
    im = im.convert('RGBA')
    if cut and solid(im) > .98:
        im = cut_out(im)
    if box := im.getchannel('A').point(lambda v: 255 if v > 12 else 0).getbbox():
        im = im.crop(box)
    corners = Image.new('L', (TILE * 2, TILE * 2))
    ImageDraw.Draw(corners).rounded_rectangle((0, 0, TILE * 2 - 1, TILE * 2 - 1), 120, 255)
    corners = corners.resize((TILE, TILE), Image.LANCZOS)
    share = SIZES[size][1]
    if color and share and scene != 'plain':
        if solid(im) > .98:  # a photo or screenshot with its own background
            edge = Image.new('L', im.size)
            ImageDraw.Draw(edge).rounded_rectangle((0, 0, im.width - 1, im.height - 1), max(im.size) * .03, 255)
            im.putalpha(edge)
        elif logo:
            im = readable(im, tuple(round(v * 255) for v in scenes.lights(color)[1]))
        kind = scenes.kind_for(seed) if scene not in scenes.PATTERNS else scene
        tile = scenes.compose(im, TILE, color, kind, seed, share, floats=logo).convert('RGBA')
        tile.putalpha(corners)
        return tile
    tile = Image.new('RGBA', (TILE, TILE), (0, 0, 0, 0))
    if color:
        top = rgb(color)
        shade = Image.linear_gradient('L').resize((TILE, TILE))
        plate = Image.composite(Image.new('RGB', tile.size, tuple(int(c * .52) for c in top)),
                                Image.new('RGB', tile.size, top), shade)
        tile.paste(plate)
        if logo:
            im = readable(im, tuple(int(c * .76) for c in top))
    if share:
        ratio = TILE * share / max(im.size)
    else:
        ratio = TILE / min(im.size)
    im = im.resize((max(1, round(im.width * ratio)), max(1, round(im.height * ratio))), Image.LANCZOS)
    layer = Image.new('RGBA', tile.size)
    layer.paste(im, ((TILE - im.width) // 2, (TILE - im.height) // 2))
    tile = Image.alpha_composite(tile, layer)
    if color or not share:
        tile.putalpha(ImageChops.multiply(tile.getchannel('A'), corners))
    return tile


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
        stage = Path(output.name)
        try:
            output.write(data)
            output.close()
            stage.replace(path)
        finally:
            stage.unlink(missing_ok=True)


# ----- what is kept -----
def move_tiles(old=PREFERENCES, new=RECORDS):
    """Once: take the tiles out of consoles.json. Both files are complete before the old one loses anything."""
    if new.exists() or not old.exists():
        return
    try:
        data = json.loads(old.read_text())
        tiles = {k: {f: v for f, v in r.items() if f in TILE_KEYS} for k, r in data.items() if isinstance(r, dict)}
        rest = {k: {f: v for f, v in r.items() if f not in TILE_KEYS} if isinstance(r, dict) else r for k, r in data.items()}
        write(new, json.dumps({k: v for k, v in tiles.items() if v}, indent=1, ensure_ascii=False).encode())
        write(old, json.dumps({k: v for k, v in rest.items() if v}, indent=2, ensure_ascii=False).encode())
    except (OSError, ValueError, AttributeError) as error:
        print('Console tiles stay where they are:', error)


class ConsoleStore:
    """{key: {'info': from the internet, 'edits': the player's own, 'picture': {...}, 'tile': file name}}"""

    def __init__(self, root=ROOT, records=RECORDS, theme=THEME):
        self.root, self.path, self.theme = root, records, theme
        if records == RECORDS:
            move_tiles()
        self.lock = threading.RLock()
        try:
            data = json.loads(records.read_text())
            self.records = {k: v for k, v in data.items() if isinstance(v, dict)}
        except (OSError, ValueError, AttributeError):
            self.records = {}

    def save(self):
        with self.lock:
            self.records = {k: v for k, v in self.records.items() if v}
            write(self.path, json.dumps(self.records, indent=1, ensure_ascii=False).encode())

    def get(self, key):
        return self.records.get(key) or {}

    def value(self, key, field):
        rec = self.get(key)
        return (rec.get('edits') or {}).get(field) or (rec.get('info') or {}).get(field) or ''

    def name(self, key):
        """The player's own name for a console; the one from the internet never replaces the usual one."""
        return (self.get(key).get('edits') or {}).get('name')

    def facts(self, key):
        return ' · '.join(filter(None, (self.value(key, 'maker'), self.value(key, 'year'))))

    def built_in(self, key):
        return self.theme/'icons'/(key + '.webp')

    def icon(self, key):
        """The picture file for a console's tile."""
        tile = self.get(key).get('tile')
        if tile and (self.root/tile).is_file():
            return str(self.root/tile)
        return str(self.built_in(key))

    def article(self, key, name):
        return self.get(key).get('article') or ARTICLES.get(key) or name

    def color(self, key):
        """The colour that goes with a console, from the artwork that came with the library."""
        try:
            found = re.search(r'<systemColor>([0-9a-fA-F]{6})<', (self.theme/'metadata'/(key + '.xml')).read_text())
            return found[1]
        except (OSError, TypeError):
            return OWN_COLORS.get(key, COLORS['graphite'][1])

    def edit(self, key, field, value):
        with self.lock:
            rec = self.records.setdefault(key, {})
            edits = rec.setdefault('edits', {})
            if value and value != (rec.get('info') or {}).get(field):
                edits[field] = value
            else:
                edits.pop(field, None)
            if not edits:
                rec.pop('edits')
            self.save()

    def set_info(self, key, info, photos=(), logos=()):
        with self.lock:
            rec = self.records.setdefault(key, {})
            rec['info'] = {k: v for k, v in info.items() if v}
            rec['files'] = [*photos, *logos][:20]
            self.save()

    def set_article(self, key, title):
        with self.lock:
            rec = self.records.setdefault(key, {})
            rec['article'] = title
            rec.pop('files', None)
            self.save()

    def render(self, key, **changes):
        """Draw the tile again, with other settings if any are given."""
        with self.lock:
            shot = dict(self.get(key).get('picture') or {}, **changes)
        if not shot.get('source'):
            return
        source = self.theme/shot['source'][6:] if shot['source'].startswith('theme:') else self.root/shot['source']
        choice = shot.get('color', 'console')
        color = self.color(key) if choice == 'console' else COLORS.get(choice, COLORS['graphite'])[1]
        stamp = hashlib.sha256(json.dumps([shot, color], sort_keys=True).encode()).hexdigest()[:12]
        name = f'{key}-{stamp}.png'
        if not (self.root/name).is_file():
            out = io.BytesIO()
            draw(source, color, shot.get('size', 'large'), shot.get('cut', True), shot.get('logo', False),
                 shot.get('scene', 'plain'), key).save(out, 'PNG')
            write(self.root/name, out.getvalue())
        with self.lock:
            rec = self.records.setdefault(key, {})
            old = rec.get('tile')
            rec['picture'], rec['tile'] = shot, name
            self.save()
        if old and old != name:
            (self.root/Path(old).name).unlink(missing_ok=True)

    def use(self, key, found, data, mine):
        """Make a downloaded picture the tile. mine: chosen by the player, so a download for all leaves it alone."""
        old = self.get(key).get('picture') or {}
        name = 'source-' + hashlib.sha256(data).hexdigest()[:16]
        write(self.root/name, data)
        logo = found.get('svg') or bool(NOT_A_PHOTO.search(found['file']))
        self.render(key, source=name, file=found['file'], credit=found['credit'], mine=mine, cut=True, logo=logo,
                    color=old.get('color', 'console'), size=old.get('size', 'medium' if logo else 'large'),
                    scene=old.get('scene', 'auto'))
        self.tidy()

    def restage(self, first=(), changed=lambda: None):
        """Once, on a thread: put the photos that came by themselves on a generated stage. Those on plain plates are from
        before there were any. What the player chose stays. first: the consoles to begin with."""
        waiting = [k for k, r in list(self.records.items()) if (shot := r.get('picture')) and 'scene' not in shot and not shot.get('mine')]
        for key in sorted(waiting, key=lambda k: k not in first):
            try:
                other = self.get(WRONG.get((self.get(key).get('picture') or {}).get('file'))).get('picture') or {}
                self.render(key, **{k: other[k] for k in ('source', 'file', 'credit', 'logo') if k in other}, scene='auto')
            except Exception as error:  # a damaged file: leave this one as it is
                print('Console tile:', key, repr(error), flush=True)
                continue
            changed()
            time.sleep(.05)
        return len(waiting)

    def use_built_in(self, key, source):
        self.render(key, source='theme:' + source, file='', credit='Came with the library', mine=True, cut=False, logo=True,
                    size='medium', color='console', scene='auto')
        self.tidy()

    def reset_picture(self, key):
        with self.lock:
            rec = self.get(key)
            rec.pop('picture', None)
            tile = rec.pop('tile', None)
            self.save()
        if tile:
            (self.root/Path(tile).name).unlink(missing_ok=True)
        self.tidy()

    def reset_info(self, key):
        with self.lock:
            rec = self.get(key)
            for part in ('info', 'edits', 'article', 'files'):
                rec.pop(part, None)
            self.save()

    def tidy(self):
        """Forget downloaded pictures that no console uses any more."""
        with self.lock:
            used = {(r.get('picture') or {}).get('source') for r in self.records.values()}
            for file in self.root.glob('source-*'):
                if file.name not in used:
                    file.unlink(missing_ok=True)


@dataclass
class ConsoleJob:
    kind: str
    name: str
    total: int = 1
    key: str | None = None
    status: str = 'Connecting'
    at: int = 0
    done: bool = False
    failed: bool = False
    stop: threading.Event = field(default_factory=threading.Event)


class ConsoleDownloads:
    """One thing at a time on a thread of its own. changed() is called after every console, finished(job, result) at the end."""

    def __init__(self, store, dispatch, changed, finished):
        self.store, self.dispatch, self.changed, self.finished = store, dispatch, changed, finished
        self.job = None

    def busy(self):
        return bool(self.job and not self.job.done)

    def start(self, kind, name, work, key=None, total=1):
        if self.busy():
            return False
        job = self.job = ConsoleJob(kind, name, total, key)
        threading.Thread(target=self.run, args=(job, work), name='console-downloader', daemon=True).start()
        return True

    def run(self, job, work):
        result = None
        PACE.stop = job.stop
        PACE.waiting = lambda seconds: setattr(job, 'status', f'Wikipedia asked for a pause of {seconds} seconds')
        try:
            job.status, result = work(job)
        except InterruptedError:
            job.status, job.failed = 'Cancelled', True
        except HTTPError as error:
            job.failed = True
            job.status = 'Wikipedia asked to try again later.' if error.code == 429 else f'The server answered with error {error.code}.'
        except (OSError, HTTPException):
            job.status, job.failed = 'Could not connect. Check the internet connection.', True
        except ValueError as error:
            job.status, job.failed = str(error) or 'The answer could not be read.', True
        except (KeyError, IndexError, TypeError, ImportError, SyntaxError) as error:
            print('Console download:', repr(error), flush=True)
            job.status, job.failed = 'The answer could not be read.', True
        self.dispatch(self.end, job, result)

    def end(self, job, result):
        job.done = True
        self.finished(job, result)
        return False

    def fill(self, job, consoles):
        """Details for all of them in a few requests, then one picture each. Returns the names without a page."""
        pages = {key: self.store.article(key, name) for key, name in consoles}
        known = lookup(pages.values())
        stopped(job.stop)
        mine = {key for key, _ in consoles if (self.store.get(key).get('picture') or {}).get('mine')}
        wanted = {key: [*PREFERRED.get(key, ()), *known[page][1][:4], *known[page][2][:2]] for key, page in pages.items()
                  if page in known and key not in mine}
        for key, page in pages.items():
            if page in known:
                self.store.set_info(key, *known[page])
        self.dispatch(self.changed)
        if job.kind == 'details':
            return [name for key, name in consoles if pages[key] not in known]
        exist = named([n for names in wanted.values() for n in names])
        for job.at, (key, name) in enumerate(consoles):
            stopped(job.stop)
            job.status = f'{job.at + 1} / {job.total} · {name}'
            found = next((exist[n.replace('_', ' ')] for n in wanted.get(key, ()) if n.replace('_', ' ') in exist), None)
            if not found or found['file'] == (self.store.get(key).get('picture') or {}).get('file'):
                continue
            try:
                self.store.use(key, found, picture(found['url']), mine=False)
            except ValueError:
                continue
            self.dispatch(self.changed)
        return [name for key, name in consoles if pages[key] not in known]

    def details(self, key, name):
        def work(job):
            if self.fill(job, [(key, name)]):
                raise ValueError('Wikipedia has no page for this name. Choose one under “Wikipedia page”.')
            return 'Details updated from Wikipedia.', None
        return self.start('details', name, work, key)

    def everything(self, consoles):
        """consoles: [(key, name)]. Pictures the player chose stay."""
        def work(job):
            job.status = 'Reading about the consoles'
            missed = self.fill(job, consoles)
            return f'{len(consoles) - len(missed)} consoles updated' + (
                ' · not found: ' + ', '.join(missed[:3]) if missed else '') + '.', None
        return self.start('all', 'All consoles', work, total=len(consoles))

    def search_articles(self, key, text):
        def work(job):
            found = articles(text)
            return ('Choose a page' if found else f'Wikipedia has nothing for “{text}”.'), found
        return self.start('articles', text, work, key)

    def search_pictures(self, key, name, text, folder):
        """Fills job-by-job: the list comes back first as file names in `folder`, each a small copy."""
        def work(job):
            job.status = 'Looking for pictures'
            page = self.store.article(key, name)
            if not text and not self.store.get(key).get('files'):
                if page in (known := lookup([page])):
                    self.store.set_info(key, *known[page])
            found = pictures(page, text, self.store.get(key).get('files') or ())
            folder.mkdir(parents=True, exist_ok=True)
            job.total = max(1, len(found))
            ready = []
            for job.at, item in enumerate(found):
                stopped(job.stop)
                path = folder/hashlib.sha256(item['file'].encode()).hexdigest()[:20]
                try:
                    if not path.is_file():
                        write(path, picture(item['thumb']))
                except HTTPError as error:
                    if error.code == 429:
                        raise
                    continue
                except (ValueError, OSError):
                    continue
                ready.append(dict(item, path=str(path)))
                job.status = f'{len(ready)} of {len(found)} pictures'
                self.dispatch(self.changed, key, list(ready))
            return (f'{len(ready)} pictures' if ready else 'No pictures found. Try other words.'), ready
        return self.start('pictures', name, work, key)

    def choose(self, key, found):
        def work(job):
            job.status = 'Getting the picture'
            data = picture(found['url'])
            stopped(job.stop)
            self.store.use(key, found, data, mine=True)
            return 'Tile updated.', None
        return self.start('choose', found['label'], work, key)
