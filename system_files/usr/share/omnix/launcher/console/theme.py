"""Personalization: colours, font, sizes and behaviour of the launcher, saved as named themes.

The current theme lives in theme.json and saved themes in themes/*.json, in the folder of the person signed in (people.py).
Built-in presets cannot be overwritten (saving one asks for a new name)."""
import colorsys
import json
import re
import time
from pathlib import Path

import people


def current_file():
    return people.folder()/'theme.json'


def saved_folder():
    return people.folder()/'themes'


DEFAULT = {
    'name': 'Midnight',  # the values a preset does not give
    'accent': [.46, .86, 1.0],
    'bg_top': [.05, .085, .15],
    'bg_bottom': [.018, .026, .049],
    'panel': [.047, .062, .090],
    'card': [.095, .125, .180],
    'text': [.96, .98, 1.0],
    'focus': [.96, .98, 1.0],
    'font': 'Cantarell',
    'text_scale': 1.0,
    'radius': 1.0,
    'cover_size': 'medium',
    'clock24': True,
    'hints': True,
    'animations': True,
    'hero': 'full',
    'start': 'home',
    'shelves': {'Recently played': True, 'Favorites': True, 'Collections': True, 'Consoles': False, 'Cached games': False,
                'Recently added': False},  # Collections only shows once some have been added to it
    'shelf_order': [],  # as chosen; empty: SHELF_ORDER
    'home': 2,  # the Home these rows were chosen for
}
SHELF_ORDER = ['Recently played', 'Favorites', 'Collections', 'Consoles', 'Cached games', 'Recently added']  # the first one stays first

# The two OMNIX themes use the brand colours (brand.py). The first one is what a new console starts with.
STANDARD = 'Omnix Dark'
PRESETS = {
    'Omnix Dark': {'accent': [0, .8314, 1.0], 'bg_top': [.0667, .0824, .1059], 'bg_bottom': [.0353, .0510, .0706],
                   'panel': [.0510, .0667, .0882], 'card': [.1020, .1294, .1647], 'text': [.9608, .9725, .9804],
                   'focus': [0, .8314, 1.0], 'font': 'Inter', 'radius': .75},
    'Omnix Light': {'accent': [0, .4706, .5765], 'bg_top': [.9608, .9725, .9804], 'bg_bottom': [.8745, .9059, .9294],
                    'panel': [.9843, .9922, .9961], 'card': [.8941, .9216, .9412], 'text': [.0667, .0824, .1059],
                    'focus': [0, .4706, .5765], 'font': 'Inter', 'radius': .75},
    'Midnight': {},
    'Aurora': {'accent': [.55, 1.0, .72], 'bg_top': [.04, .14, .13], 'bg_bottom': [.01, .04, .05],
               'panel': [.03, .08, .08], 'card': [.06, .15, .15]},
    'Graphite': {'accent': [1.0, 1.0, 1.0], 'bg_top': [.13, .13, .14], 'bg_bottom': [.05, .05, .055],
                 'panel': [.09, .09, .10], 'card': [.16, .16, .17], 'font': 'Inter'},
    'Sunset': {'accent': [1.0, .62, .38], 'bg_top': [.24, .09, .16], 'bg_bottom': [.06, .02, .06],
               'panel': [.10, .04, .08], 'card': [.20, .08, .14]},
    'Ember': {'accent': [1.0, .32, .26], 'bg_top': [.14, .03, .03], 'bg_bottom': [.03, .01, .01],
              'panel': [.08, .02, .02], 'card': [.17, .06, .06]},
    'Daylight': {'accent': [.0, .45, .95], 'bg_top': [.93, .95, .98], 'bg_bottom': [.82, .86, .92],
                 'panel': [.96, .97, .99], 'card': [.88, .91, .95], 'text': [.08, .10, .14],
                 'focus': [.08, .10, .14]},
    'Blackout': {'accent': [.62, .66, .72], 'bg_top': [0, 0, 0], 'bg_bottom': [0, 0, 0], 'panel': [.03, .03, .035],
                 'card': [.085, .085, .095], 'text': [.90, .91, .93], 'focus': [.90, .91, .93]},
    'Cobalt': {'accent': [.45, .68, 1.0], 'bg_top': [.05, .12, .36], 'bg_bottom': [.015, .03, .13],
               'panel': [.03, .06, .20], 'card': [.07, .13, .34]},
    'Ocean': {'accent': [.20, .86, .86], 'bg_top': [.02, .20, .27], 'bg_bottom': [.005, .05, .09],
              'panel': [.01, .09, .13], 'card': [.03, .17, .22]},
    'Forest': {'accent': [.72, .88, .36], 'bg_top': [.09, .17, .09], 'bg_bottom': [.025, .05, .03],
               'panel': [.05, .09, .055], 'card': [.10, .17, .11], 'text': [.96, .97, .91], 'focus': [.96, .97, .91]},
    'Nebula': {'accent': [.76, .58, 1.0], 'bg_top': [.17, .07, .30], 'bg_bottom': [.035, .02, .09],
               'panel': [.08, .04, .15], 'card': [.16, .09, .27]},
    'Synthwave': {'accent': [1.0, .36, .78], 'bg_top': [.20, .03, .30], 'bg_bottom': [.02, .02, .12],
                  'panel': [.07, .03, .16], 'card': [.13, .07, .27], 'text': [.94, .96, 1.0], 'focus': [.30, .95, 1.0]},
    'Rose': {'accent': [1.0, .58, .68], 'bg_top': [.23, .10, .14], 'bg_bottom': [.07, .03, .045],
             'panel': [.12, .05, .075], 'card': [.22, .10, .14], 'text': [1.0, .95, .95], 'focus': [1.0, .90, .91]},
    'Mocha': {'accent': [.93, .74, .52], 'bg_top': [.19, .13, .10], 'bg_bottom': [.07, .045, .035],
              'panel': [.11, .075, .058], 'card': [.20, .14, .11], 'text': [.98, .94, .88], 'focus': [.98, .92, .82]},
    'Black Gold': {'accent': [1.0, .80, .34], 'bg_top': [.10, .085, .05], 'bg_bottom': [.02, .018, .012],
                   'panel': [.05, .044, .03], 'card': [.12, .105, .07], 'text': [1.0, .97, .90], 'focus': [1.0, .84, .45],
                   'radius': .5},
    'Terminal': {'accent': [.35, 1.0, .45], 'bg_top': [.01, .05, .02], 'bg_bottom': [0, .012, .004],
                 'panel': [.01, .03, .014], 'card': [.02, .085, .035], 'text': [.66, 1.0, .70], 'focus': [.45, 1.0, .52],
                 'font': 'Hack', 'radius': .25},
    'High Contrast': {'accent': [1.0, .90, .10], 'bg_top': [0, 0, 0], 'bg_bottom': [0, 0, 0], 'panel': [0, 0, 0],
                      'card': [.12, .12, .12], 'text': [1.0, 1.0, 1.0], 'focus': [1.0, .90, .10]},
    'Pocket': {'accent': [.10, .30, .14], 'bg_top': [.72, .78, .42], 'bg_bottom': [.62, .69, .34],
               'panel': [.70, .76, .41], 'card': [.56, .64, .31], 'text': [.04, .13, .06], 'focus': [.06, .22, .10],
               'radius': .5},
    'Arctic': {'accent': [.0, .42, .58], 'bg_top': [.92, .97, .99], 'bg_bottom': [.76, .88, .93],
               'panel': [.94, .98, 1.0], 'card': [.83, .92, .96], 'text': [.04, .13, .19], 'focus': [.04, .20, .30]},
    'Paper': {'accent': [.66, .27, .12], 'bg_top': [.97, .94, .87], 'bg_bottom': [.90, .85, .75],
              'panel': [.98, .95, .89], 'card': [.91, .87, .78], 'text': [.19, .14, .10], 'focus': [.25, .17, .12]},
    'Sakura': {'accent': [.78, .16, .40], 'bg_top': [1.0, .94, .96], 'bg_bottom': [.96, .83, .88],
               'panel': [1.0, .96, .97], 'card': [.97, .87, .91], 'text': [.24, .08, .14], 'focus': [.42, .10, .24]},
}

OLD_FOCUS = {'Omnix Dark': [.9608, .9725, .9804], 'Omnix Light': [.0667, .0824, .1059]}  # before the Vault look: cyan now
FONTS = ['Cantarell', 'Inter', 'Noto Sans', 'Open Sans', 'Roboto', 'Ubuntu', 'Fira Sans', 'Source Sans 3',
         'DejaVu Sans', 'Liberation Sans', 'Hack', 'Noto Serif', 'DejaVu Serif']
COVER_SIZES = {'small': .85, 'medium': 1.0, 'large': 1.16}
HERO = {'full': 'Full', 'dim': 'Dimmed', 'off': 'Off'}
STARTS = {'home': 'Home', 'library': 'Library', 'favorites': 'Favorites'}
COLOR_FIELDS = [('accent', 'Accent colour'), ('bg_top', 'Background, top'), ('bg_bottom', 'Background, bottom'),
                ('panel', 'Panels and menus'), ('card', 'Cards and buttons'), ('text', 'Text'),
                ('focus', 'Highlight')]
SWATCHES = [[.46, .86, 1.0], [.36, .55, 1.0], [.62, .42, 1.0], [1.0, .40, .70], [1.0, .32, .26], [1.0, .62, .38],
            [1.0, .84, .30], [.55, 1.0, .72], [.30, .80, .55], [1.0, 1.0, 1.0], [.55, .58, .64], [.08, .10, .14]]


def preset(name):
    return {**json.loads(json.dumps(DEFAULT)), **json.loads(json.dumps(PRESETS.get(name, {}))), 'name': name}


def load_theme(path):
    try:
        data = json.loads(Path(path).read_text())
        return {**preset(STANDARD), **{k: v for k, v in data.items() if k in DEFAULT}}
    except (OSError, ValueError, AttributeError):
        return preset(STANDARD)


def luminance(rgb):
    return .2126 * rgb[0] + .7152 * rgb[1] + .0722 * rgb[2]


def mix(a, b, t):
    return [a[i] + (b[i] - a[i]) * t for i in range(3)]


def to_hsv(rgb):
    return list(colorsys.rgb_to_hsv(*rgb))


def from_hsv(hsv):
    return [round(v, 4) for v in colorsys.hsv_to_rgb(*hsv)]


def safe_name(name):
    return re.sub(r'[^\w\- ]+', '', name).strip()[:40] or 'Theme'


def fresh_home(data):
    """Rows chosen for an earlier Home are left behind: it starts with Recently Played and Favorites."""
    return data if data.get('home') == DEFAULT['home'] else {k: v for k, v in data.items() if k not in ('shelves', 'shelf_order', 'home')}


class Theme:
    def __init__(self):
        self.version = 0
        self.load()

    def load(self):
        """The theme of the person signed in."""
        self.data = preset(STANDARD)
        try:
            saved = json.loads(current_file().read_text())
            if isinstance(saved, dict):
                saved = fresh_home(saved)
                self.data.update({k: v for k, v in saved.items() if k in DEFAULT})
                self.data['shelves'] = {**DEFAULT['shelves'], **(saved.get('shelves') or {})}
                if self.data['focus'] == OLD_FOCUS.get(self.data['name']):
                    self.data['focus'] = preset(self.data['name'])['focus']
        except (OSError, ValueError):
            pass
        self.version += 1

    def __getitem__(self, key):
        return self.data.get(key, DEFAULT.get(key))

    def shelf_order(self):
        chosen = [s for s in dict.fromkeys(self['shelf_order'] or ()) if s in SHELF_ORDER[1:]]
        return SHELF_ORDER[:1] + chosen + [s for s in SHELF_ORDER[1:] if s not in chosen]

    def move_shelf(self, shelf, step):
        """One place up or down; True when it moved."""
        order = self.shelf_order()
        i = order.index(shelf)
        if not i or not 1 <= i + step < len(order):
            return False
        order.insert(i + step, order.pop(i))
        self.set('shelf_order', order)
        return True

    def set(self, key, value):
        self.data[key] = value
        self.save()

    def save(self):
        self.version += 1
        path = current_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.data, indent=1))
        tmp.replace(path)

    # ----- palette for painters -----
    def palette(self):
        d = self.data
        text = d['text']
        dark = luminance(d['bg_bottom']) < .45
        muted = mix(text, d['bg_bottom'], .28)
        dim = mix(text, d['bg_bottom'], .48)
        focus = d['focus']
        on_focus = [.03, .05, .08] if luminance(focus) > .5 else [1.0, 1.0, 1.0]
        on_accent = [.03, .05, .08] if luminance(d['accent']) > .5 else [1.0, 1.0, 1.0]
        sel = mix(d['card'], d['accent'], .28) if dark else mix(d['card'], d['accent'], .22)
        raised = mix(d['card'], text, .06)
        return {
            'BG': (*d['bg_bottom'], 1), 'BG_TOP': (*d['bg_top'], 1), 'PANEL': (*d['panel'], .985),
            'CARD': (*d['card'], 1), 'RAISED': (*raised, 1), 'SEL': (*sel, 1), 'ACCENT': (*d['accent'], 1),
            'WHITE': (*text, 1), 'MUTED': (*muted, 1), 'DIM': (*dim, 1), 'FOCUS': (*focus, 1),
            'INK': (*on_focus, 1), 'ON_ACCENT': (*on_accent, 1), 'DARK': dark,
            'WARN': (1, .74, .36, 1) if dark else (.42, .16, 0, 1),  # something is in the way
        }

    # ----- saved themes -----
    def saved(self):
        out = []
        for f in sorted(saved_folder().glob('*.json')):
            try:
                data = json.loads(f.read_text())
                out.append((data.get('name') or f.stem, f))
            except (OSError, ValueError):
                continue
        return out

    def custom(self):
        return self.data['name'] not in PRESETS

    def apply_preset(self, name):
        keep = {k: self[k] for k in ('clock24', 'start', 'shelves', 'shelf_order')}
        self.data = {**preset(name), **keep}
        self.save()

    def apply_file(self, path):
        data = fresh_home(json.loads(Path(path).read_text()))
        base = preset(STANDARD)
        base.update({k: v for k, v in data.items() if k in DEFAULT})
        base['shelves'] = {**DEFAULT['shelves'], **(data.get('shelves') or {})}
        self.data = base
        self.save()

    def save_as(self, name):
        name = safe_name(name)
        if name in PRESETS:
            name += ' (mine)'
        self.data['name'] = name
        saved_folder().mkdir(parents=True, exist_ok=True)
        (saved_folder()/(name + '.json')).write_text(json.dumps({**self.data, 'saved': time.time()}, indent=1))
        self.save()
        return name

    def update_saved(self):
        if self.custom():
            return self.save_as(self.data['name'])
        return None

    def delete_saved(self, name):
        (saved_folder()/(safe_name(name) + '.json')).unlink(missing_ok=True)
