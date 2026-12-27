"""Steam as the second source for game cards: newer games that the LaunchBox catalog lacks, or has without a cover.

Needs no account. Only the title that is looked up is sent. Nothing is asked while the setting is off."""
import json
import re
import zlib
from http.client import HTTPException
from urllib.parse import urlencode
from urllib.request import Request, urlopen

SEARCH = 'https://store.steampowered.com/api/storesearch/?'
ITEMS = 'https://api.steampowered.com/IStoreBrowseService/GetItems/v1/?'
DETAILS = 'https://store.steampowered.com/api/appdetails?'
PICTURES = 'https://shared.steamstatic.com/store_item_assets/steam/apps/'
SYSTEMS = ('ps3', 'ps4', 'ps5', 'xbox360', 'switch')  # consoles whose games are also sold for the PC
PREFIX = 'steam-'
ASSET = re.compile(r'(?:[0-9a-f]{40}/)?[A-Za-z0-9_]+\.(?:jpg|png)')


def is_steam(card_id):
    return isinstance(card_id, str) and card_id.startswith(PREFIX) and card_id[len(PREFIX):].isdecimal()


def fetch(url):
    with urlopen(Request(url, headers={'User-Agent': 'Omnix/1.0'}), timeout=10) as response:
        data = response.read(4 * 2**20 + 1)
    if len(data) > 4 * 2**20:
        raise ValueError('The answer from Steam is too large.')
    return json.loads(data)


def text(value, most=300):
    return ' '.join(re.sub('[™®©]', '', value).split())[:most] if isinstance(value, str) else ''


class Steam:
    """One run of the card updater. After a failure it is not asked again, so that it cannot hold up the rest."""
    def __init__(self, on, words, get=fetch):
        self.on, self.words, self.get = on, words, get
        self.failed = False
        self.asked = {}

    def ask(self, url, **query):
        if not self.on or self.failed:
            return {}
        try:
            data = self.get(url + urlencode(query))
            return data if isinstance(data, dict) else {}
        except (OSError, HTTPException, ValueError):  # also "too many requests"
            self.failed = True
            return {}

    def rows(self, ids):
        """Games only: no add-ons, demos, soundtracks or videos."""
        if not ids:
            return []
        ask = {'ids': [{'appid': i} for i in ids], 'context': {'language': 'english', 'country_code': 'US'},
               'data_request': {'include_assets': True, 'include_release': True, 'include_basic_info': True}}
        out = []
        try:
            for item in self.ask(ITEMS, input_json=json.dumps(ask))['response']['store_items']:
                name = text(item.get('name'))
                if item.get('type', 0) != 0 or not name or not isinstance(item.get('appid'), int):
                    continue
                info = item.get('basic_info') or {}
                people = {k: ', '.join(text(p.get('name')) for p in info.get(k) or []) for k in ('developers', 'publishers')}
                stamp = (item.get('release') or {}).get('steam_release_date')
                out.append({'id': PREFIX + str(item['appid']), 'name': name, 'platform': 'Steam', 'genre': '', 'players': '',
                            'year': str(1970 + int(stamp / 31556952)) if isinstance(stamp, int) and stamp > 0 else '',
                            'description': text(info.get('short_description'), 5000), 'developer': people['developers'],
                            'publisher': people['publishers'], 'rating': '', 'votes': '', 'esrb': '',
                            'pictures': self.pictures(item['appid'], item.get('assets') or {})})
        except (KeyError, TypeError, AttributeError):
            pass
        return out

    @staticmethod
    def pictures(app, assets):
        """{role: (file name here, checksum, address)}; only addresses of the form Steam uses."""
        out = {}
        for role, names in (('covers', ('library_capsule_2x', 'library_capsule')), ('fanart', ('library_hero',))):
            for name in names:
                file = assets.get(name)
                if isinstance(file, str) and ASSET.fullmatch(file):
                    end = file.rsplit('.', 1)[1]
                    out[role] = (f'{PREFIX}{app}-{role}-{zlib.crc32(file.encode()):08x}.{end}', '', f'{PICTURES}{app}/{file}')
                    break
        return out

    def search(self, title, most=6):
        title = text(title, 100)
        if not title:
            return []
        if title not in self.asked:
            items = self.ask(SEARCH, term=title, l='english', cc='US').get('items')
            ids = [i['id'] for i in items if isinstance(i, dict) and isinstance(i.get('id'), int)] if isinstance(items, list) else []
            self.asked[title] = self.rows(ids[:10])
        return self.asked[title][:most]

    def same(self, titles):
        """The game with the same title, number and all; None when there is none, or more than one."""
        for title in titles:
            mine = self.words(text(title))
            found = [r for r in self.search(title, 10) if self.words(r['name']) == mine] if mine else []
            if len(found) == 1:
                return found[0]
        return None

    def suggest(self, titles, most=6):
        for title in titles:
            words = text(title).split()
            for n in range(len(words), max(0, len(words) - 3), -1):
                found = self.search(' '.join(words[:n]), most)
                if found:
                    return found
        return []

    def game(self, card_id):
        found = self.rows([int(card_id[len(PREFIX):])])
        return found[0] if found else None

    def genre(self, row):
        """The genres, which only the store page knows."""
        app = row['id'][len(PREFIX):]
        try:
            genres = self.ask(DETAILS, appids=app, l='english', cc='US')[app]['data']['genres']
            return '; '.join(text(g['description'], 40) for g in genres[:4])
        except (KeyError, TypeError):
            return ''
