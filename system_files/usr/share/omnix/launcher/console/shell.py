"""The dashboard shell: Home, Library, game pages, the Quick Menu, Settings, save data, themes, the Apps menu and the
on-screen keyboard.

Console owns the overlays; every page in PAGES is driven from here (Shell.action) and drawn by shell_paint."""
import json
import math
import re
import shutil
import threading
import time
from pathlib import Path

from gi.repository import GLib

import cable
import finder as find
from firmware_page import firmware_row
import fits
import guard
import memory
import timing
import profiles
import units
import saves as save_data
from cards import PLATFORMS
from console_preferences import assign_binding, console_preferences, effective_bindings, save_mapping, title_bindings
from controller_adapters import adapter_for
from controller_layouts import control_labels, host_label
from controller_slots import load_assignments
from console_editor import ConsoleEditor
from control_center import ControlCenter
from drive_pages import DrivePages
from parental import ParentalPages
from people_pages import PeoplePages
from keyboard import FIRST, NAMES, Folders, TextEntry, Words
from idle import span
from library import compatible_backend
from library_prefs import MODES
from page_menus import PINNED, PageMenus
from library_screens import DISK_SORTS
from shell_data import ALL, GONE, NEEDS, OFFLINE, SHELF_TITLES, SHOW, STARTER, Catalog, Query, duration, genres, library, own_game, recently, shelves
from storage import human_size, title_id
from system_settings import FPS_LIMITS, OVERLAY, SCALES, SystemSettings
from developer import DeveloperPages
from update_pages import UpdatePages
from pages import BASE_PAGES, CHANGE, MAJOR, NORMAL, ADJUSTABLE, POWER_ACTIONS, BUTTON_GROUPS, BUTTONS, QUICK_IDS, SHEET_NAMES, SHEET_CHANGES, LATER, CATEGORIES, SUBPAGES, LOADS, GROUPS, ICONS, group_of, row  # noqa: F401
from settings_sound import SoundPages
from settings_display import DisplayPages
from settings_network import NetworkPages
from settings_controllers import ControllerPages
from settings_consoles import ConsolePages
from settings_library import LibraryPages
from settings_performance import PerformancePages
from settings_look import LookPages
from settings_security import SecurityPages
from settings_system import SystemPages
import brand
import bluetooth
import dualsense
import nintendo
from bluetooth import PS5, signal
from feel import LEVELS
import sounds
from theme import (COLOR_FIELDS, COVER_SIZES, FONTS, HERO, PRESETS, STANDARD, STARTS, SWATCHES, Theme, from_hsv, load_theme, preset, to_hsv)

PAGES = {'home', 'library', 'details', 'quick', 'sysset', 'textentry', 'pick', 'display-confirm', 'center', 'padview',
         'saves', 'color', 'timeedit', 'finder', 'signin', 'lock', 'favorites', 'collections', 'consoles', 'guide'}
TABS = [('home', 'Home'), ('favorites', 'Favorites'), ('consoles', 'Consoles'), ('collections', 'Collections'), ('library', 'Library')]
# The collections that fill themselves
BUILT_IN = (('favorites', 'Favorites'), ('played', 'Recently Played'), ('most', 'Most Played'), ('added', 'Recently Added'),
            ('local', OFFLINE), ('unplayed', 'Never Played'))
TOP_ICONS = ['search', 'activity', 'sysset', 'people']
CONSOLE_COLS = 6
APPS = ('home', 'library', 'favorites', 'activity', 'steam', 'desktop', 'sysset')  # the Apps menu's icons, in their first order
QU, QG, QX = 90, 12, 858  # drawer tile unit and gap, and the left edge of the Quick Menu
MX = 26                   # left edge of the Apps menu's tiles
FOUND_ROWS = 8             # search results on screen
DRAWER_OPEN, DRAWER_CLOSE = 13, 17  # spring stiffness (1/s): higher is quicker
GUIDE_OPEN, GUIDE_CLOSE = 26, 32


def lib_cols(theme):
    return {'small': 9, 'medium': 8, 'large': 7}.get(theme['cover_size'], 8)


class Shell(SoundPages, DisplayPages, NetworkPages, ControllerPages, ConsolePages, LibraryPages, PerformancePages, LookPages, SecurityPages, SystemPages, PageMenus, ConsoleEditor, ControlCenter, PeoplePages, ParentalPages, DrivePages, UpdatePages, DeveloperPages):
    def __init__(self, ui):
        self.ui = ui
        self.theme = Theme()
        self.init_drives()
        self.page = self.theme['start']
        self.sys = SystemSettings(ui)
        self.guard = guard.Guard()
        self.firmware_busy = False
        self.button_cache = (0, [])
        self.profiles = profiles.Profiles(ui, self.sys)
        self.profile_col = profiles.IDS.index(self.profiles.current)
        self.catalog = Catalog(title_id, lambda: GLib.idle_add(self.data_changed))
        self.anim = {}
        self.anim_id = 0
        self.drawers = {}           # name: [how far out 0..1, speed]
        self.drawer_time = 0
        self.drawer_tick = 0
        self.drawers_moving = False
        self.menu_cursor = 0
        self.menu_moving = False  # the icon under the cursor is being moved
        self.menu_spots = {}      # where each icon is drawn while it glides to its place
        self.menu_search = False    # the menu panel shows the search instead of its tiles
        self.finder = None          # search from the menu: entry, focus, cursor, items, results, total
        self.seek = None            # a settings row to land on once its page has loaded
        self.programs = (0, [])
        self.nav = (None, 0, 0)     # drawer navigation: tile, and the column and row being followed
        self.top_on = None          # page whose top bar has the focus
        self.top = 0
        # home
        self.latest = None          # the game played last
        self.coll_cursor = 0
        self.con_key = None         # the console under the cursor of the Consoles tab
        self.shelf = 0
        self.cols = {}
        self.home_cache = self.coll_cache = None
        self.all_shelves = []
        # library
        self.lib_parent = 'home'
        self.query = Query()
        self.lib_cache = None
        self.lib_cursor = 0
        self.lib_keep = None
        self.settle_until = 0
        self.lib_focus = 'grid'     # grid | tabs
        # details
        self.subject = None
        self.detail_button = 0
        self.ways_at = None  # the menu under Install is open: which line has the focus
        self.seen_choices = {}  # same_choice(): what there was to choose
        self.details_parent = 'home'
        # quick access
        self.quick_item = None
        self.quick_parent = None
        self.quick_timer = 0
        self.quick_from_game = False
        self.quick_adjust = False
        self.quick_layout = []
        # settings
        self.last_in = {}
        self.cat = 0
        self.tip = None  # the Advanced Tooltip that is open: (page, row)
        self.big_at = 0             # the large button last used (Power)
        self.set_row = 0
        self.set_focus = 'cats'
        self.set_adjust = False
        self.stack = []             # settings sub-pages: [{'title', 'rows', 'back_row', 'live', 'leave'}]
        self.folder = None          # ROM folder browser state
        self.ipdraft = None         # IPv4 editor draft
        # overlays
        self.entry = None
        self.word_lists = {}        # keyboard suggestions: source -> (library, Words)
        self.entry_parent = None
        self.picker = None
        self.pick_parent = None
        self.confirm_parent = None
        self.perf_at = 0
        # save data
        self.saves = None
        self.saves_console = None
        self.saves_cursor = 0
        self.saves_loading = False
        self.save_names = None
        # theme colour editor / time editor
        self.color = None
        self.timeedit = None
        self.init_people()
        self.init_parental()

    # ----- data -----
    def data_changed(self, *_):
        rows = self.lib_cache or []
        if self.lib_cursor < len(rows):
            self.lib_keep = title_id(*rows[self.lib_cursor])
        self.home_cache = self.coll_cache = None
        self.lib_cache = None
        self.ui.area.queue_draw()
        return False

    def groups_changed(self):
        target = self.play_target()
        self.catalog.update(self.ui.groups)
        self.save_names = None
        self.data_changed()
        if self.page == 'details' and self.subject and self.detail_button == 0 and self.availability(*self.subject)[0] == 'missing':
            self.detail_button = self.after_missing()
        if target and self.play_target() != target:  # the press that was on its way was not meant for what is there now
            self.settle_until = time.monotonic() + .8
            self.ui.release_hold()

    def play_target(self):
        """What Select starts on the page that is open: it may change under the player's thumb when files go."""
        if self.ui.overlay == 'details' and self.subject:
            if self.ways_at is not None:
                return 'details', self.way()
            return 'details', self.detail_buttons()[min(self.detail_button, len(self.detail_buttons()) - 1)][0]
        return None

    def same_choice(self, page, subject, names, index):
        """Where the focus belongs in a row of choices that changed by itself, as when a drive goes: on the same choice.
        From a way to play that went away it moves to the first one."""
        was, seen = self.seen_choices.get(page, (None, ()))
        self.seen_choices[page] = subject, names
        if was != subject or seen == names or index >= len(seen):
            return index
        name = seen[index]
        return names.index(name) if name in names else 0 if name in ('ways', 'mode-stream', 'mode-share') else index

    def settling(self):
        return time.monotonic() < self.settle_until

    def after_missing(self):
        """The button that gets the focus when a game cannot be started: one that changes nothing."""
        names = [b[0] for b in self.detail_buttons()]
        return names.index('info' if 'info' in names else 'properties')

    def is_local(self, key):
        with self.ui.storage.mutex:
            return key in self.ui.storage.entries

    def shelves(self):
        if self.home_cache is None:
            ui = self.ui
            with ui.storage.mutex:
                local = sorted(ui.storage.entries, key=lambda k: -(ui.favorites.history.get(k) or {}).get('last', 0))
            rows = shelves(self.catalog, ui.groups, ui.favorites.history, ui.favorite_items(), local,
                           ui.console_keys(), ui.console_name, pinned=self.pinned(), hidden=ui.collections.hidden)
            self.all_shelves = rows
            latest = rows[0][1][0] if rows and rows[0][0] == 'Recently played' else None
            latest = latest and title_id(*latest[1:])
            if latest != self.latest:  # something else was played: that is what Home starts with
                self.latest = latest
                if self.page != 'home' or not self.shelf:
                    self.shelf, self.cols = 0, {}
            show = self.theme['shelves']
            order = self.theme.shelf_order()
            named = lambda title: 'Recently played' if title.startswith(STARTER) else title  # it stands in for it
            self.home_cache = sorted((r for r in rows if show.get(named(r[0]), True)), key=lambda r: order.index(named(r[0]))) or rows[-1:]
            self.shelf = min(self.shelf, max(0, len(self.home_cache) - 1))
        return self.home_cache

    def library_rows(self):
        if self.lib_cache is None:
            ui = self.ui
            members = ui.collections.keys(self.query.collection) if self.query.collection else None
            self.lib_cache = library(self.catalog, ui.groups, self.query, ui.favorites, ui.favorites.history,
                                     self.is_local, ui.console_name, members, ui.collections.hidden)
            if self.lib_keep:  # the list was read again, not chosen again: stay on the same game, wherever it is now
                self.lib_cursor = next((i for i, x in enumerate(self.lib_cache) if title_id(*x) == self.lib_keep), self.lib_cursor)
                self.lib_keep = None
            self.lib_cursor = min(self.lib_cursor, max(0, len(self.lib_cache) - 1))
        return self.lib_cache

    def lib_consoles(self):
        return [ALL] + [k for k in self.ui.console_keys() if self.ui.groups.get(k, {}).get('games')]

    def pinned(self):
        """The collections on Home that are still there."""
        mine = {c['id'] for c in self.ui.collections.items} | {name for name, _ in BUILT_IN}
        return [name for name in self.ui.collections.pinned if name in mine]

    def has_lead(self):
        """Home starts with the carousel: Recently Played, or something to start with."""
        rows = self.shelves()
        return bool(rows) and (rows[0][0] == 'Recently played' or rows[0][0].startswith(STARTER))

    def lead_item(self):
        """The game that the carousel shows, also while another row has the focus."""
        items = self.shelves()[0][1]
        return items[min(self.cols.get(0, 0), len(items) - 1)]

    def focused_home(self):
        rows = self.shelves()
        if not rows:
            return None
        self.shelf = min(self.shelf, len(rows) - 1)
        items = rows[self.shelf][1]
        return items[min(self.cols.get(self.shelf, 0), len(items) - 1)] if items else None

    def availability(self, system, game):
        """Can it start now? ('offline', 'share', 'gone', 'steam', 'missing' or 'checking', and that in words)."""
        game = self.ui.game_index.get((system, game.get('path')), game)  # a page may have opened before a drive went or came
        if self.ui.storage.local(title_id(system, game)):  # a copy plays without the share
            return 'offline', OFFLINE
        if 'steam' in game.get('spec', {}):
            return 'steam', 'Steam'
        known = self.ui.known_games
        if game.get('missing') or known and (system, game.get('path')) not in known:  # or it went while its page was open
            return 'missing', 'File Not Found'
        if game.get('offline'):
            return 'gone', GONE
        if game.get('external'):
            return 'share', NEEDS
        return ('offline', OFFLINE) if own_game(game) else ('checking', 'Checking…')

    def game_facts(self, system, game):
        ui = self.ui
        key = title_id(system, game)
        hist = ui.favorites.history.get(key) or {}
        state, where = self.availability(system, game)
        saved = state == 'offline' and ui.storage.get(key)
        size = saved[1].get('bytes', 0) if saved else 0
        return {'key': key, 'state': state, 'size': human_size(size) if size else '', 'last': recently(hist.get('last')), 'count': hist.get('count', 0),
                'seconds': hist.get('seconds', 0),
                'time': duration(hist.get('seconds', 0)), 'where': where}

    def play_label(self, system, game):
        ui = self.ui
        key = title_id(system, game)
        if ui.running and ui.running['key'] == key:
            return 'Closing…' if ui.running['closing'] else 'Resume'
        job = ui.transfers.active(key)
        if job and job.action != 'clear':
            return {'install': 'Installing…', 'cache': 'Installing…', 'remove': 'Uninstalling…'}.get(job.action, 'Preparing…')
        state = self.availability(system, game)[0]
        if state == 'gone':  # pressing it looks for the share at once
            return 'Checking…' if ui.drives_told else 'Retry Connection'
        if ui.is_remote(system, game) and not ui.just_back(system, game):
            return MODES['install'][0]
        if state == 'missing':
            return 'Not Available'
        if ui.just_back(system, game):  # until it takes a new press
            return 'Connected'
        last = ui.transfers.jobs.get(key)
        if last and last.error:
            return 'Try Again'
        return 'Play'

    def clock(self, fmt=None):
        now = GLib.DateTime.new_now_local()
        if self.theme['clock24']:
            return now.format(fmt or '%H:%M')
        return now.format(fmt.replace('%H:%M', '%-I:%M %p') if fmt else '%-I:%M %p')

    # ----- animation -----
    def ease(self, name, target, snap=False):
        cur = self.anim.get(name)
        if cur is None or snap or not self.theme['animations']:
            self.anim[name] = target
            return target
        diff = target - cur
        if abs(diff) < .6:
            self.anim[name] = target
            return target
        cur += diff * .3
        self.anim[name] = cur
        if not self.anim_id:
            def frame():
                self.anim_id = 0
                self.ui.area.queue_draw()
                return False
            self.anim_id = GLib.timeout_add(16, frame)
        return cur

    def drawer_out(self, name):
        """True when the drawer should be out: its own page is up, or a picker opened from it."""
        page = self.ui.overlay
        return page == name or name in ('quick', 'guide') and page == 'pick' and self.pick_parent == name \
            or name in ('center', 'keys') and (page == 'finder' or page == 'pick' and self.pick_parent == 'finder') \
            or name == 'center' and page == 'pick' and self.pick_parent == 'center'

    def reset_drawers(self):
        """All in, without a slide: the window they were drawn in has changed."""
        self.drawers.clear()
        self.drawers_moving = False
        self.drawer_tick = 0

    def step_drawers(self):
        """Advance the Apps menu and Quick Menu drawers; called once per paint.

        A critically damped spring: it starts with a pull, coasts to a soft stop without overshooting, and can be
        reversed mid-way without a jump."""
        now = time.monotonic()
        # a slow frame must not skip part of the slide
        dt = min(now - self.drawer_time, .034) if self.drawers_moving else .016
        self.drawer_time = now
        moving = False
        for name in ('center', 'quick', 'keys', 'guide'):
            out = self.drawer_out(name)
            state = self.drawers.setdefault(name, [0.0, 0.0])
            goal = 1.0 if out else 0.0
            if not self.theme['animations']:
                state[:] = goal, 0.0
                continue
            x, v = state
            if x == goal:
                continue
            w = ((GUIDE_OPEN, GUIDE_CLOSE) if name == 'guide' else (DRAWER_OPEN, DRAWER_CLOSE))[not out]
            d = x - goal
            k = v + w * d
            e = math.exp(-w * dt)
            d, v = (d + k * dt) * e, (v - w * k * dt) * e
            if abs(d) < .002 and abs(v) < .05:
                state[:] = goal, 0.0
            else:
                state[:] = goal + d, v
                moving = True
        self.drawers_moving = moving
        if moving and not self.drawer_tick:
            self.drawer_tick = self.ui.area.add_tick_callback(self.drawer_frame)

    def drawer_frame(self, area, clock):
        area.queue_draw()
        if not self.drawers_moving:
            self.drawer_tick = 0
        return self.drawers_moving

    # ----- navigation -----
    def go(self, page, **kw):
        ui = self.ui
        self.mini = self.ways_at = None
        if self.collecting and page not in ('library', 'details'):
            self.collecting = None
            self.query.clear()
            self.lib_cache = None
        if page in BASE_PAGES:
            self.page = page
        if page == 'favorites':
            ui.fav_moving = False
            ui.fav_cursor = min(ui.fav_cursor, max(0, len(ui.favorites.items) - 1))
        if page == 'sysset':
            self.open_overview()
        if page == 'saves':
            self.load_saves()
        if page == 'consoles':
            keys = [k for some in self.console_rows() for k in some]
            if self.con_key not in keys:
                self.con_key = ui.system if ui.system in keys else keys[0] if keys else None
        self.top_on = None
        ui.overlay = page
        ui.area.queue_draw()

    def open_library(self, console=None, text=None):
        self.lib_keep = None
        if console is not None:
            self.query.console = console
            self.lib_cursor = 0
        if text is not None:
            self.query.text = text
        self.lib_cache = None
        self.lib_focus = 'grid'
        self.lib_parent = 'home'
        self.lib_group = ''
        self.go('library')

    def open_details(self, system, game, parent=None):
        self.subject = (system, game)
        self.refresh_facts(system, game)
        self.details_parent = parent or (self.page if self.page in dict(TABS) else 'home')
        self.detail_button = self.after_missing() if self.availability(system, game)[0] == 'missing' else 0
        self.go('details')

    def open_quick(self, from_game=False):
        ui = self.ui
        if ui.overlay in ('center', 'finder'):  # swapped in for the Menu: closing goes back past it, not to it
            from_game = from_game or ui.center_from_game or ui.external == 'game'
            ui.center_from_game = False
            self.quick_parent = self.page
        elif ui.overlay != 'quick':
            self.quick_parent = ui.overlay
        self.quick_from_game = from_game
        self.quick_item = None
        self.quick_adjust = False
        self.sys.load_audio()
        self.sys.load_network()
        self.sys.load_bluetooth()
        ui.overlay = 'quick'
        ui.area.queue_draw()
        if not self.quick_timer:  # the readings are live while it is open
            self.quick_timer = GLib.timeout_add(1000, self.quick_tick)

    def quick_tick(self):
        if self.ui.overlay not in ('quick', 'pick'):
            self.quick_timer = 0
            return False
        self.ui.area.queue_draw()
        return True

    def close_quick(self):
        ui = self.ui
        parent = self.quick_parent if self.quick_parent not in (None, 'quick') else self.page
        self.quick_adjust = False
        if self.quick_from_game and ui.running:
            self.quick_from_game = False
            ui.overlay = parent
            ui.resume_game()
            return
        ui.overlay = parent
        ui.area.queue_draw()

    def search(self):
        if self.ui.overlay != 'library':
            self.open_library()
        self.lib_focus = 'grid'
        start = self.query.text

        def change(text):
            self.query.text = text
            self.lib_cache = self.lib_keep = None
            self.lib_cursor = 0
        self.keyboard('Search Library', start, on_change=change, hint='Name, genre or year',
                      words=self.words('games'))

    def words(self, source, names=None):
        """Suggestions for the keyboard from a list of names, kept until the library behind it changes."""
        games = self.catalog.by_key
        known = self.word_lists.get(source)
        if not known or known[0] is not games:
            if names is None:
                names = NAMES if source == 'names' else [game.get('name') or '' for _, game in games.values()]
            known = self.word_lists[source] = (games, Words(names, self.redraw_later))
        return known[1]

    def redraw_later(self):
        GLib.idle_add(lambda: self.ui.area.queue_draw() and False)

    def keyboard(self, title, text='', on_change=None, on_done=None, secret=False, hint='', hold=None, digits=False,
                 words='names'):
        """words: where suggestions come from; 'names' for naming things, None for none."""
        if hold is None:  # in Settings, Done changes one
            hold = CHANGE if on_done and self.ui.overlay == 'sysset' else NORMAL
        self.entry = TextEntry(title, text, on_change, on_done, secret, hint, hold or NORMAL, digits,
                               self.words('names') if words == 'names' else words)
        self.entry_parent = self.ui.overlay if self.ui.overlay != 'textentry' else self.page
        self.ui.overlay = 'textentry'
        self.ui.area.queue_draw()

    def pick(self, title, options, current, done, detail='', hold=(), secs=None, id=None, sound=None):
        """options: [(label, state, value, tooltip)], the last one may be left out; done(value) is called with the choice. secs: the security level of choosing
        (in Settings and the Quick Menu a choice changes a setting). Values in `hold` are MAJOR. id: for titles that vary. sound(value): what is heard when the focus gets there."""
        parent = self.ui.overlay if self.ui.overlay != 'pick' else self.pick_parent
        if secs is None:
            secs = CHANGE if parent in ('sysset', 'quick', 'guide') else NORMAL
        self.picker = {'title': title, 'options': options, 'cursor': next(
            (i for i, o in enumerate(options) if o[2] == current), 0), 'done': done, 'detail': detail,
            'current': current, 'hold': set(hold), 'secs': secs or NORMAL, 'sound': sound,
            'id': 'choose.' + (id or find.norm(title.split(' · ')[0]))}
        self.pick_parent = parent
        self.ui.overlay = 'pick'
        self.ui.area.queue_draw()

    # ----- which button is this? -----
    def hold_for(self, action):
        """Seconds that `action` has to be held where the focus is now; 0 when a press is enough."""
        b = self.button(action)
        return self.guard.seconds(b) if b else 0

    def is_normal(self, action):
        b = self.button(action)
        return not b or self.guard.level(b) == 'normal'

    def button(self, action='play'):
        """(id, name, default level) of what `action` presses where the focus is now; None for moving around."""
        ui, page = self.ui, self.ui.overlay
        if action not in ('play', 'back', 'steam', 'consoles') or page == 'padview':
            return None
        if page == 'sysset' and ui.console_settings.capture:
            return None
        if action in ('steam', 'consoles'):  # X and Y only type: delete and space
            return BUTTONS['press.type'] if page in ('textentry', 'finder') else None
        if page in ('signin', 'lock'):
            return BUTTONS['press.select']
        if action != 'play':
            return BUTTONS['press.back']
        if page == 'sysset' and (self.set_adjust or self.set_focus != 'rows') or page == 'quick' and self.quick_adjust \
                or page == 'center' and self.menu_moving or self.top_on and page in BASE_PAGES:
            return BUTTONS['press.select']
        if page == 'quick' and not self.quick_useful(self.quick_item):
            return BUTTONS['press.select']
        if page == 'textentry':
            return self.entry_button() if self.entry.on_key_done() else BUTTONS['press.type']
        if page == 'finder':
            f = self.finder
            if f['focus'] == 'list' and f['results']:
                return self.found_button(f['results'][f['cursor']])
            return BUTTONS['press.type' if f['focus'] == 'keys' and not f['entry'].on_key_done() else 'press.select']
        if page in ui.SHEETS:
            rows = ui.sheet_rows()
            return self.row_button(rows[min(ui.cursor, len(rows) - 1)]) if rows else BUTTONS['press.select']
        if page == 'details' and self.subject and self.ways_at is not None:
            return BUTTONS['game.' + self.way()]
        if page == 'details' and self.subject:
            buttons = self.detail_buttons()
            return BUTTONS['game.' + buttons[min(self.detail_button, len(buttons) - 1)][0]]
        if page == 'library' and self.lib_focus != 'grid':
            return BUTTONS['press.select']
        if page == 'collections':
            return BUTTONS['press.select']
        if page == 'consoles':
            return BUTTONS['game.open']
        if page in ('home', 'library', 'favorites'):
            return BUTTONS['game.play' if page == 'favorites' else 'game.open']
        if page in ('color', 'timeedit'):
            return ('choose.' + page, {'color': 'Keep Color', 'timeedit': 'Set Date & Time'}[page], CHANGE)
        return self.focused_button() or BUTTONS['press.select']

    def focused_button(self):
        """The control under the cursor, whether or not A does something there right now."""
        ui, page = self.ui, self.ui.overlay
        if page == 'sysset' and self.set_focus == 'rows' and not self.top_on:
            r = self.focused_row()
            return self.row_button(r) if r and r['kind'] not in ('header', 'info', 'meter') else None
        if page == 'quick':
            return self.quick_button(self.quick_item)
        if page == 'guide':
            return ui.guide.focused_button()
        if page == 'center':
            items = self.menu_items()
            return self.menu_button(items[min(ui.cursor, len(items) - 1)][0])
        if page == 'pick' and self.picker and self.picker['options']:
            return self.pick_button(self.picker['cursor'])
        return None

    def focused_row(self):
        rows = self.settings_rows()
        return rows[self.set_row] if 0 <= self.set_row < len(rows) else None

    def row_button(self, r, category=None, title=None):
        """category: a row of that Control Center page, or of its sub-page `title`; without it, of the page that is open."""
        if r['id']:
            return BUTTONS.get(r['id'], (r['id'], SHEET_NAMES.get(r['id'], r['label']), r['hold']))
        key = category or CATEGORIES[self.cat][0]
        title = self.stack[-1]['title'] if self.stack and not category else title
        if title == 'Button Mapping' and key == 'controls':
            key = 'consoles'  # the same page, reached from Controls
        page = find.norm(title) + '.' if title else ''
        return f"set.{key}.{page}{find.norm(r['label'])}", r['label'], r['hold']

    def quick_button(self, name):
        if name == 'bluetooth':
            name = 'bluetooth.off' if self.sys.bluetooth['powered'] else 'bluetooth.on'
        return BUTTONS[QUICK_IDS.get(name) or ('profile.' + name[2:] if name.startswith('p-') else name)]

    def quick_useful(self, name):
        """False where A changes nothing: the profile in use, or an adapter that is not there."""
        ui, s = self.ui, self.sys
        return {'wifi': s.network['wifi_device'], 'bluetooth': s.bluetooth['present'],
                'p-' + self.profiles.current: False}.get(
            name, bool(ui.running and not ui.running['closing']) if name in ('restart', 'close') else True)

    def menu_button(self, name):
        return BUTTONS['power.' + name if name in POWER_ACTIONS or name == 'desktop' else 'menu.' + name]

    def found_button(self, it):
        return it.get('button') or BUTTONS['press.select']

    def pick_button(self, i):
        p = self.picker
        label, _, value = p['options'][i][:3]
        if value in p['hold'] or isinstance(p['secs'], dict) and value in p['secs']:
            return f"{p['id']}.{value}", f"{p['title'].split(' · ')[0]}: {label}", MAJOR if value in p['hold'] else p['secs'][value]
        return p['id'], 'Choose: ' + p['title'].split(' · ')[0], NORMAL if isinstance(p['secs'], dict) else p['secs']

    def entry_button(self):
        e = self.entry
        if e.hold == NORMAL:
            return BUTTONS['press.select']
        title = re.split(r' (?:for|·) ', e.title)[0]
        return 'enter.' + find.norm(title), 'Done: ' + title, e.hold

    def entry_long(self):
        """True when Done takes a deliberate hold, so that its shortcut only goes there."""
        b = self.entry_button()
        return self.guard.level(b) != 'normal' and self.guard.seconds(b) > 0

    def open_confirm_display(self):
        if self.ui.overlay != 'display-confirm':
            self.confirm_parent = self.ui.overlay
        self.ui.overlay = 'display-confirm'

    def close_confirm_display(self):
        if self.ui.overlay == 'display-confirm':
            self.ui.overlay = self.confirm_parent or 'sysset'

    # ----- input -----
    def action(self, action):
        ui = self.ui
        page = ui.overlay
        if page == 'lock' or self.locked_out() and action in ('quick-access', 'center', 'activity') and not (action == 'activity' and page == 'textentry'):
            return
        if page == 'signin':
            return self.signin_action(action)
        if action == 'quick-access':
            if page == 'quick':
                self.close_quick()
            else:
                self.open_quick()
            return
        if action == 'properties' and page == 'guide':
            if b := self.focused_button():
                ui.guide.options(b)
            return
        if action == 'properties' and self.mini and page in ('sysset', 'pick'):
            if page == 'sysset' and self.live() == 'mapping' and (self.focused_row() or {}).get('target'):
                self.open_options(self.focused_button())
            elif page == 'sysset':  # the button that opened it closes it
                self.close_mini()
            return
        if action == 'properties' and page in ('sysset', 'quick', 'center', 'pick'):
            if (b := self.focused_button()) and not self.menu_moving:
                self.open_options(b)
            return
        if page == 'textentry':
            return self.entry_action(action)
        if page == 'pick':
            return self.pick_action(action)
        if page == 'color':
            return self.color_action(action)
        if page == 'timeedit':
            return self.time_action(action)
        if page == 'display-confirm':
            if action == 'play':
                self.sys.keep_display()
                self.close_confirm_display()
            elif action == 'back':
                self.sys.undo_display()
            return
        if page == 'quick':
            return self.quick_action(action)
        if page == 'guide':
            return ui.guide.action(action)
        if action == 'back' and ui.guide.back and ui.guide.step_back():
            return
        if page == 'center':
            return self.menu_action(action)
        if page == 'finder':
            return self.finder_action(action)
        if action == 'center':
            ui.center()
            return
        if action == 'activity':
            self.open_quick()
            return
        if self.top_on == page:
            return self.top_action(action)
        if page == 'sysset':
            return self.settings_action(action)
        if page == 'saves':
            return self.saves_action(action)
        if action == 'search':  # the slash of a keyboard
            if page in BASE_PAGES:
                self.search()
            return
        if action == 'favorites':
            self.top_choose(1)
            return
        if action == 'properties' and page in dict(TABS) and not ui.fav_moving:
            return self.open_page_menu()
        getattr(self, page + '_action')(action)

    def favorites_action(self, action):
        self.ui.favorites_action(action)

    # top bar (shared by every full page)
    def focus_top(self, page):
        self.top_on = page
        names = [t for t, _ in TABS] + TOP_ICONS
        page = 'sysset' if page == 'saves' else page
        self.top = names.index(page) if page in names else 0

    def top_action(self, action):
        count = len(TABS) + len(TOP_ICONS)
        if action in ('left', 'right'):
            self.top = (self.top + (1 if action == 'right' else -1)) % count
        elif action in ('down', 'back'):
            self.top_on = None
        elif action == 'play':
            self.top_on = None
            self.top_choose(self.top)
        elif action in ('previous', 'next') and self.top_on == 'library':  # these always turn to another console there
            self.step_console(1 if action == 'next' else -1)

    def top_choose(self, i):
        ui = self.ui
        names = [t for t, _ in TABS] + TOP_ICONS
        name = names[i]
        self.top = i
        self.top_on = None
        if name == 'home':
            self.shelf = 0
            self.go('home')
        elif name == 'library':
            self.top_library()
        elif name in ('collections', 'favorites'):
            self.go(name)
        elif name == 'consoles':
            self.open_consoles()
        elif name == 'search':
            self.search()
        elif name == 'activity':
            ui.menu('activity')
        elif name == 'sysset':
            self.go('sysset')
        elif name == 'people':  # the profile the picture belongs to
            self.go_setting(self.category('people'), None, lambda: self.open_person(self.people.current))

    # home
    def step_lead(self, step):
        """The carousel goes round."""
        n = len(self.shelves()[0][1])
        self.cols[0] = (min(self.cols.get(0, 0), n - 1) + step) % n

    def open_home_item(self, item):
        if item[0] == 'game':
            self.open_details(item[1], item[2], 'home')
        elif item[0] == 'console':
            self.query.clear()
            self.open_library(console=item[1], text='')
        else:
            self.open_collection(item[1], 'home')

    def home_action(self, action):
        rows = self.shelves()
        item = self.focused_home()
        if not item:
            if action == 'up':
                self.focus_top('home')
            elif action == 'play':
                self.go_setting(self.category('storage'))
                self.open_sub('drives')
            return
        lead = self.has_lead()
        items = rows[self.shelf][1]
        col = min(self.cols.get(self.shelf, 0), len(items) - 1)
        if action in ('previous', 'next'):
            if lead:
                self.step_lead(1 if action == 'next' else -1)
        elif action in ('left', 'right') and lead and not self.shelf:
            self.step_lead(1 if action == 'right' else -1)
        elif action in ('left', 'right', 'pageup', 'pagedown'):
            self.cols[self.shelf] = max(0, min(len(items) - 1, col + {'left': -1, 'right': 1, 'pageup': -6, 'pagedown': 6}[action]))
        elif action == 'up':
            if self.shelf == 0:
                self.focus_top('home')
            else:
                self.shelf -= 1
        elif action == 'down':
            self.shelf = min(len(rows) - 1, self.shelf + 1)
        elif action == 'play' and not self.settling():
            self.open_home_item(item)

    # collections
    def collections(self):
        """[(name, title, how many, [(system, game)] to show)]; the order is that of the page."""
        self.shelves()  # reads the library again after a change
        if self.coll_cache is None:
            ui = self.ui
            shelf = dict(self.all_shelves)
            games = lambda title: [item[1:] for item in shelf.get(title, ())]

            def many(query, members=None):
                q = Query()
                for k, v in query.items():
                    setattr(q, k, v)
                return library(self.catalog, ui.groups, q, ui.favorites, ui.favorites.history, self.is_local, ui.console_name, members)
            count = lambda n: f'{n:,} Game' + ('' if n == 1 else 's')
            favorites = [x for x in ui.favorite_items() if not x[1].get('missing')]
            played, local, new = many({'show': 'played', 'sort': 'recent'}), many({'show': 'local'}), many({'show': 'unplayed'})
            most = many({'show': 'played', 'sort': 'most'})
            found = {'favorites': (count(len(favorites)), favorites), 'played': (count(len(played)), played), 'most': (count(len(most)), most),
                     'added': ('', games('Recently added')), 'local': (count(len(local)), local),
                     'unplayed': (count(len(new)), new)}
            self.coll_cache = []
            for c in ui.collections.items:
                mine = many({'collection': c['id']}, ui.collections.keys(c['id']))
                self.coll_cache.append((c['id'], c['name'], count(len(mine)), mine))
            self.coll_cache += [(name, title, *found[name]) for name, title in BUILT_IN]
            self.coll_cache.append(('new', 'New Collection', '', []))
        return self.coll_cache

    def collections_action(self, action):
        items = self.collections()
        cur = self.coll_cursor = min(self.coll_cursor, len(items) - 1)
        if action == 'back':
            self.go('home')
        elif action == 'up' and cur < 3:
            self.focus_top('collections')
        elif action in ('left', 'right', 'up', 'down', 'pageup', 'pagedown'):
            to = cur + {'left': -1, 'right': 1, 'up': -3, 'down': 3, 'pageup': -6, 'pagedown': 6}[action]
            if action == 'down' and to >= len(items) and cur // 3 < (len(items) - 1) // 3 or action == 'pagedown':
                to = min(to, len(items) - 1)
            if action == 'pageup':
                to = max(to, cur % 3)
            if 0 <= to < len(items):
                self.coll_cursor = to
        elif action == 'play':
            self.open_collection(items[cur][0], 'collections')

    def open_collection(self, name, parent):
        """Its games, in the Library. parent: the page that Back returns to."""
        if name == 'new':
            return self.new_collection()
        if name == 'favorites':
            return self.go('favorites')
        q = self.query
        q.clear()
        q.sort = {'played': 'recent', 'most': 'most', 'added': 'added'}.get(name, 'name')
        if self.ui.collections.get(name):
            q.collection = name
        else:
            q.show = {'played': 'played', 'most': 'played', 'local': 'local', 'unplayed': 'unplayed'}.get(name, 'all')
        self.open_library(console=ALL)
        self.lib_parent = parent
        self.lib_group = self.collection_name(name)

    # consoles
    def console_sections(self):
        """[(title, [console])]: those with games first."""
        ui = self.ui
        mine = [k for k in ui.console_keys() if ui.groups.get(k, {}).get('games')]
        rest = [k for k in ui.console_keys() if k not in mine]
        return [(title, keys) for title, keys in (('Your Consoles', mine), ('No Games' if mine else 'Consoles', rest)) if keys]

    def console_rows(self):
        return [keys[i:i + CONSOLE_COLS] for _, keys in self.console_sections() for i in range(0, len(keys), CONSOLE_COLS)]

    def open_consoles(self):
        self.con_key = None  # starts at the console used last
        self.go('consoles')

    def open_console_games(self, key):
        ui = self.ui
        if not ui.groups.get(key, {}).get('games'):
            return self.console_page(key, 'consoles')
        ui.remember()
        ui.select(key)
        ui.save_later()
        self.query.clear()
        self.open_library(console=key)
        self.lib_parent = 'consoles'

    def consoles_action(self, action):
        rows = self.console_rows()
        at = next(((r, keys.index(self.con_key)) for r, keys in enumerate(rows) if self.con_key in keys), (0, 0))
        if action == 'back':
            self.go('home')
        elif not rows or action == 'up' and at[0] == 0:
            if action == 'up':
                self.focus_top('consoles')
        elif action in ('left', 'right'):
            self.con_key = rows[at[0]][max(0, min(len(rows[at[0]]) - 1, at[1] + (1 if action == 'right' else -1)))]
        elif action in ('up', 'down', 'pageup', 'pagedown'):
            keys = rows[max(0, min(len(rows) - 1, at[0] + {'up': -1, 'down': 1, 'pageup': -2, 'pagedown': 2}[action]))]
            self.con_key = keys[min(at[1], len(keys) - 1)]
        elif action == 'play':
            self.open_console_games(self.con_key)

    # library
    lib_group = ''  # the title of the collection that is open

    def step_console(self, step):
        q = self.query
        consoles = self.lib_consoles()
        i = consoles.index(q.console) if q.console in consoles else 0
        q.console = consoles[(i + step) % len(consoles)]
        if q.genre and q.genre not in genres(self.catalog, self.ui.groups, q.console):
            q.genre = None
        self.lib_cache = self.lib_keep = None
        self.lib_cursor = 0
        self.keep_console(q.console)

    def keep_console(self, key):
        """The console the Library opens with, also after a restart."""
        ui = self.ui
        if ui.library_console != key and not self.query.collection and not self.collecting:
            ui.library_console = key
            ui.save_later()

    def top_library(self):
        """From the menu: the games of the console used last, with the focus on the row of consoles."""
        q, ui = self.query, self.ui
        if self.lib_parent != 'home' or self.collecting:  # what a collection or console page had set up
            q.clear()
            q.sort, self.lib_group, self.collecting = 'name', '', None
        consoles = self.lib_consoles()
        wanted = ui.library_console or ui.system
        self.open_library(console=wanted if wanted in consoles else ALL)
        self.lib_focus = 'tabs'

    def library_action(self, action):
        q = self.query
        cols = lib_cols(self.theme)
        if action in ('previous', 'next'):
            self.step_console(1 if action == 'next' else -1)
            return
        if action == 'back':
            if self.collecting:
                self.stop_choosing()
            elif self.lib_parent != 'home' or q.collection or self.lib_group:
                q.clear()
                q.sort, self.lib_group = 'name', ''
                self.go(self.lib_parent)
            elif q.text or q.show != 'all' or q.genre:
                q.clear()
                self.lib_cache = None
            else:
                self.go('home')
            return
        if self.lib_focus == 'tabs':
            if action in ('left', 'right'):
                self.step_console(1 if action == 'right' else -1)
            elif action == 'up':
                self.focus_top('library')
            elif action in ('down', 'play'):
                self.lib_focus = 'grid'
            return
        rows = self.library_rows()
        if action in ('left', 'right', 'up', 'down', 'pageup', 'pagedown'):
            if action == 'up' and self.lib_cursor < cols:
                self.lib_focus = 'tabs'
                return
            step = {'left': -1, 'right': 1, 'up': -cols, 'down': cols, 'pageup': -cols * 3, 'pagedown': cols * 3}[action]
            self.lib_cursor = max(0, min(len(rows) - 1, self.lib_cursor + step))
        elif rows and action == 'play':
            system, game = rows[self.lib_cursor]
            if self.collecting:
                self.ui.collections.toggle(self.collecting, system, game)
                self.coll_cache = None
            else:
                self.open_details(system, game, 'library')

    def set_query(self, **kw):
        for k, v in kw.items():
            setattr(self.query, k, v)
        self.lib_cache = self.lib_keep = None
        self.lib_cursor = 0
        if 'console' in kw:
            self.keep_console(kw['console'])

    # details
    def other_ways(self):
        """What the gear at Install offers: the ways to start without waiting for the installation."""
        system, game = self.subject
        if not self.ui.is_remote(system, game):
            return []
        job = self.ui.transfers.active(title_id(system, game))
        ways = self.install_ways(system, game)
        return list(ways[1:]) if not job else [m for m in ways if m == 'stream' and job.action == 'install']

    def way(self):
        """The line of that menu with the focus; the menu closes when there is nothing to choose any more."""
        ways = self.other_ways()
        if self.ways_at is None or not ways:
            self.ways_at = None
            return 'play'
        self.ways_at = min(self.ways_at, len(ways) - 1)
        return ways[self.ways_at]

    def ways_action(self, action):
        ways, mode = self.other_ways(), self.way()
        if self.ways_at is None:
            return
        if action in ('up', 'down'):
            self.ways_at += 1 if action == 'down' else -1
            if self.ways_at < 0:
                self.ways_at = None
            else:
                self.ways_at = min(self.ways_at, len(ways) - 1)
        elif action in ('back', 'left', 'right', 'properties'):
            self.ways_at = None
        elif action == 'play' and not self.settling():
            self.ways_at = None
            self.ui.launch_with(*self.subject, mode)

    def detail_buttons(self):
        ui = self.ui
        system, game = self.subject
        fav = ui.favorites.has(system, game)
        buttons = [('play', self.play_label(system, game))]
        if ui.is_remote(system, game) and not (ui.running and ui.running['key'] == title_id(system, game)):
            if self.other_ways():
                buttons.append(('ways', ''))  # the gear at Install
        buttons += [('favorite', 'Unfavorite' if fav else 'Favorite'),
                   ('properties', 'Options')]
        if system in PLATFORMS and not game.get('spec'):
            buttons.append(('info', 'Game Info'))
        self.detail_button = self.same_choice('details', title_id(system, game), [b[0] for b in buttons], self.detail_button)
        return buttons

    def details_action(self, action):
        ui = self.ui
        if not self.subject:
            self.go('home')
            return
        if self.ways_at is not None:
            return self.ways_action(action)
        system, game = self.subject
        buttons = self.detail_buttons()
        self.detail_button = min(self.detail_button, len(buttons) - 1)
        if action == 'down' and buttons[self.detail_button][0] == 'ways':
            action = 'play'
        if action in ('left', 'right'):
            self.detail_button = (self.detail_button + (1 if action == 'right' else -1)) % len(buttons)
        elif action == 'up':
            self.focus_top(self.details_parent if self.details_parent in dict(TABS) else 'home')
            self.top_on = 'details'
        elif action == 'back':
            self.go(self.details_parent if self.details_parent in BASE_PAGES else 'home')
        elif action == 'properties':
            ui.open_properties(system, game, parent='details')
        elif action == 'play' and not self.settling():
            name = buttons[self.detail_button][0]
            if name == 'play' and self.play_label(system, game) == MODES['install'][0]:
                ui.launch_with(system, game, 'install')
            elif name == 'play':
                ui.request_play(system, game)
            elif name == 'ways':
                self.ways_at = 0
            elif name == 'favorite':
                added = ui.favorites.toggle(system, game)
                ui.message(game['name'] + (' added to Favorites.' if added else ' removed from Favorites.'), 3)
                self.home_cache = None
            elif name == 'properties':
                ui.open_properties(system, game, parent='details')
            elif name == 'info':
                ui.property_game = (system, game)
                ui.menu('card-details')

    # the Apps menu (guide)
    def menu_items(self):
        """[(id, kind, x, y, w, h)]: the search box, the app icons in the user's order, the power buttons at the bottom."""
        G, x0 = QG, MX
        full = 4 * QU + 3 * G
        third = (full - 2 * G) / 3
        items = [(name, 'app', x0 + i % 3 * (third + G), 92 + i // 3 * 136, third, 124)
                 for i, name in enumerate(self.menu_order())]
        for i, name in enumerate(('switch', *POWER_ACTIONS)):
            items.append((name, 'power', x0 + i * (QU + G), 566, QU, QU))
        # last, so that the menu opens on the first app
        items.append(('search', 'search', x0, 26, full, 52))
        return items

    def menu_order(self):
        saved = self.sys.prefs.get('menu_order')
        kept = [n for n in dict.fromkeys(saved) if n in APPS] if isinstance(saved, list) else []
        return kept + [n for n in APPS if n not in kept]

    def start_moving(self):
        self.menu_moving = True
        self.menu_spots = {}
        GLib.timeout_add(33, self.wiggle)

    def wiggle(self):
        if self.menu_moving and self.ui.overlay == 'center':
            self.ui.area.queue_draw()
            return True
        self.menu_moving = False
        return False

    def move_app(self, action):
        """Move the icon under the cursor one place; the others make room. Saved at once."""
        order, at = self.menu_order(), self.ui.cursor
        to = at + {'left': -1, 'right': 1, 'up': -3, 'down': 3}[action]
        if action == 'down' and at // 3 < (len(order) - 1) // 3:
            to = min(to, len(order) - 1)
        if not 0 <= to < len(order):
            return
        order.insert(to, order.pop(at))
        self.ui.cursor = to
        self.sys.prefs['menu_order'] = order
        self.sys.save_prefs()

    def nearest(self, items, cur, action):
        """The tile next to `cur` in a direction, or `cur` itself at an edge.

        Measured from edge to edge, so a wide or tall tile is never jumped over. The column (or row) being followed
        is remembered: crossing a full-width tile comes out on the side it went in."""
        if self.nav[0] != cur:
            self.nav = (cur, cur[2] + cur[4] / 2, cur[3] + cur[5] / 2)
        _, ax, ay = self.nav
        vertical = action in ('up', 'down')
        # along the move: position and size; across it: position, size and the remembered line
        p, size, q, span, line = (3, 5, 2, 4, ax) if vertical else (2, 4, 3, 5, ay)
        best = None
        for it in items:
            gap = it[p] - cur[p] - cur[size] if action in ('down', 'right') else cur[p] - it[p] - it[size]
            if it is cur or gap < 0:
                continue
            if not vertical and (it[q] >= cur[q] + cur[span] or cur[q] >= it[q] + it[span]):
                continue  # sideways stays in the same row
            score = gap + max(it[q] - line, line - it[q] - it[span], 0)
            if best is None or score < best[0]:
                best = (score, it)
        if not best:
            return cur
        it = best[1]
        self.nav = (it, ax, it[3] + it[5] / 2) if vertical else (it, it[2] + it[4] / 2, ay)
        return it

    def menu_action(self, action):
        ui = self.ui
        items = self.menu_items()
        ui.cursor = min(ui.cursor, len(items) - 1)
        if self.menu_moving:
            if action in ('up', 'down', 'left', 'right'):
                self.move_app(action)
            elif action in ('play', 'back'):
                self.menu_moving = False
            elif action == 'center':
                self.menu_moving = False
                ui.back()
            return
        if action in ('up', 'down', 'left', 'right'):
            ui.cursor = items.index(self.nearest(items, items[ui.cursor], action))
        elif action in ('back', 'center'):
            ui.back()
        elif action in ('quick-access', 'activity'):
            self.open_quick(from_game=ui.center_from_game)
        elif action == 'search':
            self.open_finder()
        elif action == 'play':
            name = items[ui.cursor][0]
            if name == 'search':
                return self.open_finder()
            if name == 'switch':
                return self.open_signin()
            ui.center_from_game = False
            if name == 'library':
                self.top_library()
            elif name in ('home', 'sysset'):
                self.go(name)
            elif name in ('favorites', 'activity'):
                ui.menu(name)
            elif name == 'steam':
                ui.steam()
            elif name == 'desktop':
                ui.desktop()
            elif name in POWER_ACTIONS:
                ui.back()
                self.power(POWER_ACTIONS[name])

    # ----- search for everything (from the menu) -----
    def open_finder(self):
        items = self.finder_items()
        entry = TextEntry('Search', '', on_change=self.finder_search,
                          words=self.words('everything', [it['name'] for it in items]))
        self.finder = {'entry': entry, 'focus': 'keys', 'cursor': 0, 'filters': find.Filters(), 'tile': 0, 'counts': {},
                       'items': items, 'results': [],
                       'total': 0}
        self.finder_search('')
        self.ui.overlay = 'finder'
        self.ui.area.queue_draw()

    def finder_items(self):
        ui = self.ui
        item = find.item
        ui.os_controls.discover()
        out = []
        menu = lambda name: lambda: ui.menu(name)
        for name, caption, icon, go, words in (
                ('Home', 'Page', 'home', lambda: self.go('home'), ''),
                ('Library', 'All Games', 'library', self.top_library, 'games'),
                ('Collections', 'Page', 'library', menu('collections'), 'groups lists recently played added installed'),
                ('Favorites', 'Page', 'favorites', menu('favorites'), 'starred'),
                ('Consoles', 'Page', 'consoles', menu('consoles'), 'systems'),
                ('Downloads', 'Page', 'activity', menu('activity'), 'transfers'),
                ('Installed Games', 'Page', 'local-disk', menu('local-disk'), 'storage local disk copies cached uninstall'),
                ('Save Data', 'Page', 'saves', lambda: self.go('saves'), 'saves backup restore'),
                ('Artwork & Metadata', 'Page', 'game-cards', menu('game-cards'), 'artwork covers info'),
                ('Control Center', 'Page', 'sysset', menu('sysset'), 'settings preferences options control panel'),
                ('Quick Menu', 'Panel', 'quick', self.open_quick, 'quick access volume overlay'),
                ('Switch User', 'Profile', 'people', self.open_signin, 'profile sign in out change person'),
                ('Steam', 'Big Picture', 'steam', ui.steam, 'store valve'),
                ('Desktop', 'KDE desktop mode', 'desktop', ui.desktop, 'plasma'),
                ('Power', 'Menu', 'power', menu('power'), 'off reboot')):
            out.append(item('place', name, caption, go, icon, words))
        out[next(i for i, it in enumerate(out) if it['name'] == 'Desktop')]['button'] = BUTTONS['power.desktop']
        for i, (key, label) in enumerate(CATEGORIES):
            if group_of(key) >= len(self.groups):
                continue
            words = find.KEYWORDS.get(key, '')
            out.append(item('setting', label, 'Control Center  ›  ' + GROUPS[group_of(key)][1], lambda i=i: self.go_setting(i), ICONS.get(key, key), words + ' settings'))
            for title, page in ((None, key), *SUBPAGES.get(key, ())):
                if page in ('consoles', 'downloads', 'mappings', 'me'):  # listed below, or not settings
                    continue
                try:
                    rows = getattr(self, 'rows_' + page)()
                except (KeyError, TypeError, ValueError, OSError, AttributeError) as error:
                    print('Search skipped some settings:', page, error)
                    rows = []
                if page == 'tools':  # the programs on it are listed below
                    rows = [r for r in rows if r['kind'] in ('toggle', 'info')]
                labels = [r['label'] for r in rows if r['label'] and r['kind'] not in ('header', 'meter')
                          and not (r['kind'] == 'info' and not r['value'])]
                opener = (lambda page=page: self.open_sub(page)) if title else None
                for name in dict.fromkeys([*labels, *find.EXPECTED.get(page, ())]):
                    out.append(item('setting', name, '  ›  '.join(filter(None, ('Control Center', GROUPS[group_of(key)][1], label, title))),
                                    lambda i=i, name=name, opener=opener: self.go_setting(i, name, opener), ICONS.get(key, key),
                                    ' '.join((words if not title else '', find.KEYWORDS.get(page, '')))))
        for key, (name, detail, _) in ui.os_controls.panels():
            it = item('setting', name, detail, lambda key=key: self.open_panel(key), 'desktop', 'kde desktop tools panel')
            it['button'] = ('desktop.tool', 'Open Desktop Tool', MAJOR)
            out.append(it)
        consoles = self.category('consoles')
        pads = next(i for i, c in enumerate(CATEGORIES) if c[0] == 'controllers')
        ps5 = ui.controllers.is_ps5(ui.active_pad)
        still = not ps5 and self.pad_stays_still(ui.active_pad)
        for name in (find.HUB_PS5 if ps5 else find.HUB) if ui.controllers.connected else ():
            if still and name == 'Test Vibration':
                continue
            out.append(item('setting', name + (' button' if len(name) == 2 else ''),
                            'Control Center  ›  Global Settings  ›  Controllers',
                            lambda name=name: self.go_setting(pads, name, self.open_hub), 'controllers',
                            find.KEYWORDS['controllers'] + ' rumble haptics' + (' led rgb adaptive speaker' if ps5 else '')
                            + (' check for updates usb' if name == 'Controller Firmware' else '')))
        for key in self.controller_systems():
            name = ui.console_name(key)
            out.append(item('setting', name + ' settings', 'Console Settings',
                            lambda key=key: self.go_setting(consoles, None, lambda: self.open_console(key)), 'consoles',
                            key + ' controller mapping rom folder'))
        for key in ui.keys or ui.groups:
            games = ui.groups.get(key, {}).get('games', [])
            if games:
                out.append(item('console', ui.console_name(key), f'Console  ·  {len(games):,} games',
                                lambda key=key: self.find_console(key), 'consoles', key, system=key, alias=key))
        if time.monotonic() - self.programs[0] > 60 or not self.programs[1]:
            self.programs = (time.monotonic(), find.programs())
        for name, detail, argv, wm, icon in self.programs[1]:
            out.append(item('program', name, detail if detail == 'Emulator' else
                            'Program' + ('  ·  ' + detail if detail else ''),
                            lambda name=name, argv=argv, wm=wm: ui.os_controls.open_app(name, argv, wm), icon,
                            'app application'))
        for system, game in self.catalog.by_key.values():
            if ui.collections.is_hidden(system, game):
                continue
            out.append(item('game', game.get('name', ''), ui.console_name(system),
                            lambda system=system, game=game: self.open_details(system, game), '',
                            f"{system} {find.genre(game)} {game.get('genre') or ''} {game.get('year') or ''}", system, game))
        return out

    def finder_search(self, text):
        f = self.finder
        history = self.ui.favorites.history if hasattr(self.ui.favorites, 'history') else {}

        def last(it):
            return (history.get(title_id(it['system'], it['game'])) or {}).get('last', 0)
        f['results'], f['total'], f['counts'] = find.search(
            f['items'], text, last, filters=f['filters'], shown=self.game_shown, stats=self.game_stats)
        if f['filters'].kind == 'all' and not text.strip():  # nothing typed yet: what was played last
            recent = [it for it in f['items'] if it['kind'] == 'game' and self.ui.favorites.recent(
                title_id(it['system'], it['game']))]
            f['results'] = sorted(recent, key=lambda it: -last(it))[:8]
            f['total'] = len(f['results'])
        f['cursor'] = 0
        if not f['results'] and f['focus'] == 'list':
            f['focus'] = 'keys'

    def game_shown(self, system, game, show):
        key = title_id(system, game)
        if show == 'favorites':
            return self.ui.favorites.has(system, game)
        if show in ('played', 'unplayed'):
            return bool((self.ui.favorites.history.get(key) or {}).get('count')) == (show == 'played')
        local = bool(self.ui.storage.local(key)) or own_game(game)
        return local if show == 'local' else not local and bool(game.get('external'))

    def game_stats(self, it):
        row = self.ui.favorites.history.get(title_id(it['system'], it['game'])) or {}
        return row.get('seconds', 0), self.catalog.added.get(it['game']['path'], 0)

    def finder_tiles(self):
        """[(filter, label, value shown)] of the tiles above the search keyboard."""
        q = self.finder['filters']
        tiles = [('console', 'Console', self.ui.console_name(q.console) if q.console else 'Any'),
                 ('genre', 'Genre', q.genre or 'Any'), ('decade', 'Years', f'{q.decade}s' if q.decade else 'Any'),
                 ('show', 'Show', SHOW[q.show]), ('sort', 'Order', find.SORTS[q.sort])]
        if 'players' not in self.finder:  # only game cards know the number of players
            self.finder['players'] = any(game.get('players') for _, game in self.catalog.by_key.values())
        if self.finder['players']:
            tiles.append(('players', 'Players', f'{q.players} or More' if q.players else 'Any'))
        return tiles + [('clear', 'Clear Filters', '')]

    def finder_kind(self, kind):
        f = self.finder
        f['filters'].kind = kind
        self.finder_search(f['entry'].text)

    def finder_set(self, key, value):
        f = self.finder
        setattr(f['filters'], key, value)
        f['filters'].kind = 'game'  # these are about games
        self.finder_search(f['entry'].text)

    def finder_choose(self, key):
        """A on a filter tile. Each choice shows how many games it leaves with the other filters as they are."""
        f = self.finder
        q = f['filters']
        if key == 'clear':
            q.clear()
            self.finder_search(f['entry'].text)
            return
        if key == 'sort':
            options = [(label, '', k) for k, label in find.SORTS.items()]
        else:
            other = find.Filters()
            other.__dict__.update(q.__dict__)
            other.kind = 'game'
            setattr(other, key, other.EMPTY[key])
            games, total, _ = find.search(f['items'], f['entry'].text, lambda it: 0, limit=None, filters=other,
                                          shown=self.game_shown)
            count = lambda test: sum(1 for it in games if test(it))
            if key == 'show':
                options = [(label, f'{total if k == "all" else count(lambda it: self.game_shown(it["system"], it["game"], k)):,}',
                            k) for k, label in SHOW.items() if k != 'hidden']
            elif key == 'players':
                options = [('Any', f'{total:,}', None)] + [
                    (f'{n} or More', f'{count(lambda it: find.players(it["game"]) >= n):,}', n) for n in (2, 3, 4)]
            else:
                value = {'console': lambda it: it['system'], 'genre': lambda it: find.genre(it['game']),
                         'decade': lambda it: find.year(it['game']) // 10 * 10}[key]
                tally = {}
                for it in games:
                    if value(it):
                        tally[value(it)] = tally.get(value(it), 0) + 1
                name = {'console': self.ui.console_name, 'genre': str, 'decade': lambda d: f'{d}s'}[key]
                order = {'console': lambda v: name(v).casefold(), 'genre': lambda v: (-tally[v], v), 'decade': int}[key]
                options = [('Any', f'{total:,}', None)] + [(name(v), f'{tally[v]:,}', v) for v in sorted(tally, key=order)]
        title = dict((k, label) for k, label, _ in self.finder_tiles())[key]
        self.pick(title, options, getattr(q, key), lambda v: self.finder_set(key, v), secs=0)

    def finder_action(self, action):
        ui, f = self.ui, self.finder
        e = f['entry']
        tabs, f['tabs'] = f.get('tabs'), False  # an empty tab puts the focus on the keys, but LB and RB go on
        if action == 'center':
            ui.center()
        elif action == 'activity':
            self.open_quick(from_game=ui.center_from_game)
        elif action == 'steam':
            e.backspace()
            f['focus'] = 'keys'
        elif f['focus'] == 'keys' and not (tabs and action in ('previous', 'next')) and self.edit_action(e, action):
            pass
        elif action in ('previous', 'next'):
            kinds = list(find.KINDS)
            f['tabs'] = True
            self.finder_kind(kinds[(kinds.index(f['filters'].kind) + (1 if action == 'next' else -1)) % len(kinds)])
        elif f['focus'] == 'filters':
            tiles = self.finder_tiles()
            at = f['tile'] = min(f['tile'], len(tiles) - 1)
            if action in ('left', 'right'):
                if action == 'left' and at % 4 == 0:
                    f['focus'] = 'list' if f['results'] else 'filters'
                elif at % 4 < 3 or action == 'left':
                    f['tile'] = max(0, min(len(tiles) - 1, at + (1 if action == 'right' else -1)))
            elif action == 'up':
                f['tile'] = at - 4 if at >= 4 else at
            elif action == 'down' and at < 4:
                f['tile'] = min(at + 4, len(tiles) - 1)
            elif action in ('down', 'back'):
                f['focus'] = 'keys'
            elif action == 'properties':
                f['focus'] = 'keys'
            elif action == 'play':
                self.finder_choose(tiles[at][0])
        elif f['focus'] == 'list':
            n = len(f['results'])
            if action in ('up', 'down', 'pageup', 'pagedown'):
                step = {'up': -1, 'down': 1, 'pageup': -FOUND_ROWS, 'pagedown': FOUND_ROWS}[action]
                f['cursor'] = max(0, min(n - 1, f['cursor'] + step))
            elif action in ('right', 'back'):
                f['focus'] = 'keys'
            elif action == 'play':
                self.open_found()
        elif action == 'back':
            ui.overlay = 'center'
            ui.cursor = len(self.menu_items()) - 1
        elif action == 'properties':
            f['focus'] = 'filters'
        elif action == 'left' and not e.on_offers() and e.where()[1] == 0:
            if f['results']:
                f['focus'] = 'list'
        elif action == 'up' and (e.on_offers() or e.where()[0] == 0):  # the suggestions, and above them the filters
            column = e.where()[1] if e.column is None else int(e.column)
            if e.move('up', True) if e.on_offers() else not e.to_offers():
                f['focus'] = 'filters'
                f['tile'] = min(4 + min(column, FIRST - 1) * 4 // FIRST, len(self.finder_tiles()) - 1)
        elif action in ('left', 'right', 'up', 'down'):
            e.move(action)
        elif action == 'consoles':
            e.type(' ')
        elif action == 'play' and e.press() == 'done' and f['results']:
            f['focus'] = 'list'

    def open_found(self):
        f = self.finder
        if f['results']:
            self.ui.center_from_game = False
            f['results'][f['cursor']]['go']()

    def find_console(self, key):
        self.query.clear()
        self.open_library(console=key)

    def open_panel(self, key):
        self.ui.os_controls.open(key)

    def go_setting(self, category, label=None, opener=None):
        """Open a settings category, or the sub-page `opener` pushes, with the cursor on the row `label`."""
        self.go('sysset')
        self.cat = category
        self.set_row = 0
        self.load_category()
        if opener:
            opener()
        if label or opener:
            self.set_focus = 'rows'
        self.seek = (label, time.monotonic() + 6) if label else None

    def find_row(self, rows):
        """Called while painting: put the cursor on the row being looked for, also once it has loaded."""
        if not self.seek:
            return
        i = next((i for i, r in enumerate(rows) if r['label'] == self.seek[0] and r['kind'] != 'header'), None)
        if i is not None:
            self.set_row, self.set_focus = i, 'rows'
        if time.monotonic() > self.seek[1]:
            self.seek = None

    # ----- the Quick Menu (control-centre style tiles) -----
    def quick_items(self):
        """[(id, kind, x, y, w, h)] in screen coordinates; the painter and navigation share this layout."""
        ui = self.ui
        U, G = QU, QG
        full = 4 * U + 3 * G
        game = bool(ui.running)  # with one, its own tiles need the room
        x0, y = QX, 98 if game else 108  # below the date and time
        stats, h, about = (54, 42, 36) if game else (76, 66, 42)
        low, gap = (50, 8) if game else (58, G)
        items = [('perf', 'info', x0, y, full, stats)]
        y += stats + 8
        w = (full - 3 * 8) / 4
        for i, name in enumerate(profiles.IDS):
            items.append(('p-' + name, 'profile', x0 + i * (w + 8), y, w, h))
        y += h + 8
        items.append(('about', 'about', x0, y, full, about))
        y += about + gap
        if game:
            items.append(('resume', 'round', x0 + full - 70, y + 17, 52, 52))
            y += 86 + gap
            for i, name in enumerate(('restart', 'close')):
                items.append((name, 'game', x0 + i * (2 * (U + G)), y, 2 * U + G, low))
            y += low + gap
        tile = (2 * U + G - 3 * G) / 2
        for i, name in enumerate(('wifi', 'bluetooth', 'mute', 'overlay')):
            items.append((name, 'toggle', x0 + G + (i % 2) * (tile + G), y + G + (i // 2) * (tile + G), tile, tile))
        items.append(('volume', 'vslider', x0 + 2 * (U + G), y, U, 2 * U + G))
        items.append(('fps', 'vslider', x0 + 3 * (U + G), y, U, 2 * U + G))
        y += 2 * U + G + gap
        items.append(('output', 'wide', x0, y, full, low))
        self.quick_layout = items
        return items

    def quick_focus(self):
        items = [i for i in self.quick_items() if i[1] not in ('info', 'about')]
        ids = [i[0] for i in items]
        if self.quick_item not in ids:
            self.quick_item = 'resume' if 'resume' in ids else 'p-' + self.profiles.current
        return items

    def quick_action(self, action):
        ui, s = self.ui, self.sys
        items = self.quick_focus()
        cur = next(i for i in items if i[0] == self.quick_item)
        if self.quick_adjust:
            if action in ('play', 'back'):
                self.quick_adjust = False
            elif action in ('up', 'down', 'left', 'right'):
                d = 1 if action in ('up', 'right') else -1
                self.quick_adjust_value(cur[0], d)
            return
        if action in ('back', 'activity'):
            self.close_quick()
            return
        if action == 'center':
            ui.center()
            return
        if action in ('up', 'down', 'left', 'right'):
            self.quick_item = self.nearest(items, cur, action)[0]
            return
        if action != 'play':
            return
        name = cur[0]
        if name in ('volume', 'fps'):
            self.quick_adjust = True
        elif name.startswith('p-'):
            self.profiles.select(name[2:])
        elif name == 'resume':
            self.quick_from_game = False
            ui.resume_game()
        elif name in ('restart', 'close'):
            self.ask_end(name)
        elif name == 'wifi':
            if s.network['wifi_device']:
                s.toggle_wifi()
            else:
                ui.message('No Wi-Fi adapter.', 3)
        elif name == 'bluetooth':
            if s.bluetooth['present']:
                s.toggle_bluetooth()
            else:
                ui.message('No Bluetooth adapter.', 3)
        elif name == 'mute':
            s.toggle_mute()
        elif name == 'overlay':
            s.set_perf('overlay', (s.prefs.get('overlay', 0) + 1) % len(OVERLAY))
        elif name == 'output':
            a = s.audio
            self.pick('Sound Output', [(x['label'], '', x['name']) for x in a['sinks']], a['default'], s.set_sink)

    def quick_adjust_value(self, name, d):
        s = self.sys
        if name == 'volume':
            if s.audio['volume'] is not None:
                s.set_volume(s.audio['volume'] + 5 * d)
        elif name == 'fps':
            fps = s.prefs.get('fps', 0)
            i = FPS_LIMITS.index(fps) if fps in FPS_LIMITS else 0
            s.set_perf('fps', FPS_LIMITS[(i + d) % len(FPS_LIMITS)])

    # ----- settings -----
    # settings sub-pages
    def push(self, title, rows, live=None, leave=None, paint=None, height=0):
        self.overview = False
        self.stack.append({'title': title, 'rows': rows, 'back_row': self.set_row, 'live': live, 'leave': leave,
                           'paint': paint, 'height': height})
        live_rows = [i for i, r in enumerate(rows()) if r['kind'] != 'header']
        self.set_row = live_rows[0] if live_rows else 0
        self.set_focus = 'rows'
        self.set_adjust = False
        self.anim.pop('set_y', None)

    def pop(self):
        if self.stack:
            page = self.stack.pop()
            if page['leave']:
                page['leave']()
            self.set_row = page['back_row']
            self.set_adjust = False
            self.anim.pop('set_y', None)

    def clear_stack(self):
        while self.stack:
            self.pop()

    def live(self):
        """'mapping', 'order', 'scope' (a controller's own page) or 'test' (its Sensitivity) while a live controller page is
        showing (Console.input_mode uses this)."""
        if self.stack and self.ui.overlay == 'sysset' and self.set_focus == 'rows':
            return self.stack[-1]['live']
        return None

    def load_category(self):
        self.clear_stack()
        name = CATEGORIES[self.cat][0]
        if name == 'controllers':
            self.ui.controllers.refresh()
        if name in LOADS:
            self.sys.refresh(LOADS[name])
        if name in ('system', 'performance'):
            self.sys.refresh('updates')
        if name == 'power':
            self.sys.refresh('display')
        if name == 'gamedata':
            self.read_games()
        if name == 'sessions':
            self.read_sessions()
        if name == 'storage' and self.saves is None:
            self.load_saves()
        if name in ('network', 'storage'):
            self.check_drives()
        if name == 'network' and not self.network_timer:
            self.network_timer = GLib.timeout_add_seconds(8, self.watch_network)


    def settings_rows(self):
        ui, s = self.ui, self.sys
        if self.stack:
            return self.stack[-1]['rows']()
        name = CATEGORIES[self.cat][0]
        return getattr(self, 'rows_' + name)() if hasattr(self, 'rows_' + name) else []


    # Screens of their own once, pages of Settings now: name -> (category, row to land on, page to open).
    PLACES = {'game-cards': ('library', None, 'artwork'),
              'activity': ('storage', None, 'downloads'), 'power': ('power', 'Sleep', None),
              'local-disk': ('storage', None, 'open_cached'), 'panels': ('system', None, 'tools'),
              'expert': ('system', None, 'tools')}

    def open_place(self, name):
        category, label, opener = self.PLACES[name]
        if any(page == opener for _, page in SUBPAGES.get(category, ())):
            return self.go_setting(self.category(category), label, lambda: self.open_sub(opener))
        self.go_setting(self.category(category), label, getattr(self, opener) if opener else None)

    def open_sub(self, page):
        """One of SUBPAGES, on top of its category."""
        title = next(title for pages in SUBPAGES.values() for title, name in pages if name == page)
        if page in LOADS:
            self.sys.refresh(LOADS[page])
        if page == 'tools':
            self.ui.os_controls.discover()
        if page == 'drives':
            self.check_drives()
        self.push(title, getattr(self, 'rows_' + page))


    pad_note = ''  # said once the game is opening

    def pads_for(self, system, game=None):
        """Who would play, and what their controllers lack: ({port: (controller, what most games use, what some use)},
        automatic), or None where Omnix does not hand out the controllers."""
        ui = self.ui
        c = ui.controllers
        backend = compatible_backend(system, game['path'], game.get('backend')) if game else None
        adapter = adapter_for(system, backend) if game else c.backend(system)
        values = console_preferences(system)
        key = title_id(system, game) if game else None
        saved = load_assignments().get(system, {})
        if not adapter or saved.get('_native') and title_bindings(values, key) is None:
            return None
        lost = lambda pad: fits.missing(system, adapter, fits.has(pad.path), effective_bindings(values, key),
                                        values.get('stick_dpad', False), game['name'] if game else '')
        seats, automatic = fits.seats(c.connected, system, adapter, saved, ui.active_pad or '')
        return {port: (pad, *self.not_on_switch(system, game, key, pad, lost(pad))) for port, pad in seats.items()}, automatic, lost

    def not_on_switch(self, system, game, key, pad, lost):
        """Nintendo's own controllers are themselves on the Switch and the Wii, not a pad with everything on it."""
        kind = nintendo.kind(pad.path)
        if system == 'switch' and kind in ('left', 'right', 'pair', 'pro'):
            return ((), ()) if not game or self.ui.styles.takes(key, game['name'], kind) else (('kind',), ())
        if system == 'wii' and kind in ('left', 'right'):  # a Wii Remote held sideways
            return (), ('Nunchuk', 'pointer')
        return lost

    def pad_gate(self, system, game, go):
        """Before a game starts: the keys of controllers that stay out of it, or None when it waits for an answer, because
        a controller has too few buttons for this console. go(keys) starts it; go(None) looks again."""
        ui, rule = self.ui, fits.rule(self.sys.prefs)
        c, spec = ui.controllers, game.get('spec') or {}
        saved = ui.storage.get(title_id(system, game))
        self.pad_note = ''
        if rule == 'off' or 'command' in spec or 'desktop' in spec or saved and saved[1].get('native'):
            return ()
        c.refresh()
        found = self.pads_for(system, game)
        if not found or not found[0]:
            return ()
        seats, automatic, lost = found
        bad = {port: entry for port, entry in seats.items() if entry[1]}
        console = ui.console_name(system)
        if not bad:
            some = next(((pad, less) for _, (pad, _, less) in sorted(seats.items()) if less), None)
            if some:
                self.pad_note = f'{some[0].name} has no {fits.words(some[1]).replace(" and ", " or ")}. Some games need that.'
            return ()

        def fit(pad):
            key = title_id(system, game)
            return not self.not_on_switch(system, game, key, pad, lost(pad))[0]
        fitting = [pad for pad in c.connected if fit(pad)]
        unfit = tuple(pad.key for pad in c.connected if pad not in fitting)
        first = min(bad)
        pad, less, _ = bad[first]
        kind = nintendo.kind(pad.path)
        if automatic and first != 1:  # whoever pressed Play can play; the others would only be in the way
            names = fits.words([entry[0].name for entry in bad.values()])
            self.pad_note = f'{names} {"stay" if len(bad) > 1 else "stays"} out of this game' + (
                '.' if any(entry[1] == ('kind',) for entry in bad.values()) else f': not made for {console}.')
            return unfit
        wrong = less == ('kind',)
        takes = ui.styles.of(title_id(system, game), game['name']) or set() if wrong else set()
        singles = bool(takes) and takes <= fits.SINGLE
        partner = next(iter(c.partners(pad.path)), None) if kind in ('left', 'right') and not singles else None
        options = []
        if partner:
            options.append(('Combine Joy-Cons', '', 'join'))
        if wrong and singles and kind == 'pair':
            options.append(('Separate Joy-Cons', '', 'split'))
        if automatic and fitting:
            options.append((f'Play with {fitting[0].name}', '', 'other'))
        elif not automatic:
            if first != 1:
                options.append((f'Play without {pad.name}', '', 'other'))
            options.append(('Set Players', '', 'players'))
        home = ('Go Back', '', 'back')
        options = (options or [home]) + [('Check Again', '', 'again')] + (
            [('Start Anyway', '', 'run', 'The game may not accept this controller.' if wrong else 'Missing buttons cannot be pressed.')] if rule == 'ask' else []) + ([home] if options else [])

        def answer(value):
            if value == 'join':
                c.join_with(pad.path, partner.path)
            elif value == 'split':
                c.split_pair(pad.path)
            elif value == 'players':
                ui.overlay = 'sysset'
                self.cat = [name for name, _ in CATEGORIES].index('consoles')
                self.load_category()
                self.open_console(system)
                return
            if value != 'back':
                go({'other': unfit, 'run': ()}.get(value))
        if ui.overlay not in BASE_PAGES:
            ui.overlay = self.page
        self.pick(f'{pad.name}: Not Supported' if wrong else f'{pad.name}: Missing Buttons', id='controller for a game', options=options,
                  current=None, done=answer, detail=('This game uses one Joy-Con per player.' if singles else
                  'This game needs another kind of controller.' if wrong else
                  f'{console} games also use {fits.words(less)}.') + (f' Assigned to Player {first}.' if not automatic else ''))
        return None

    def memory_gate(self, system, game, key, go):
        """Before a game starts: True when it must not, or waits for an answer, because it needs more memory than is free."""
        rule, ui = memory.rule(self.sys.prefs), self.ui
        found = ui.needs.missing(key, game.get('backend')) if rule != 'off' else None
        if not found:
            return False
        gb = lambda x: f'{x:.1f}'.removesuffix('.0') + ' GB'
        free, need = found
        graphics = memory.graphics() or 0
        if ui.overlay not in BASE_PAGES:
            ui.overlay = self.page
        self.pick('Low Memory', id='memory for a game', options=[
            ('Go Back', '', 'back'), ('Start Anyway', '', 'run', 'The game may close while it runs.') if rule == 'ask' else
            ('Check Again', '', 'again')], current=None,
            done=lambda v: go(v == 'run') if v != 'back' else None,
            detail=f'Needs {gb(need)} · {gb(free)} free.' + (
                f' {gb(graphics)} is reserved for graphics in the BIOS; 512 MB is recommended.' if graphics > 1 else '' if rule == 'stop' else ''))
        return True

    def profile_gate(self, system, game, go):
        """Before a game starts: True when it has to wait for an answer about the performance profile."""
        p, ui = self.profiles, self.ui
        need = p.mismatch(system) if p.match != 'off' else None
        if not need:
            return False
        name, now = profiles.NAMES[need], profiles.NAMES[p.current]
        if p.match == 'auto':
            p.select(need)
            ui.message(name + ' profile for this game', 3)
            return False

        def answer(value):
            if value == 'auto':
                self.sys.prefs['profile_match'] = 'auto'
            if value != 'run':
                p.select(need)
            go()
        if ui.overlay not in BASE_PAGES:
            ui.overlay = self.page
        console = ui.console_name(system)
        self.pick(f'{name} Profile Recommended', id='profile for a game', options=[
            (f'Switch to {name}', '', 'change'), ('Play Anyway', '', 'run'),
            ('Always Switch', '', 'auto', 'Switches without asking from now on.')], current=None, done=answer, secs={'change': CHANGE, 'auto': CHANGE},
            detail=f'{console} games need more power than {now} provides.' if p.too_slow(need) else
            f'{console} games need less power than {now} provides.')
        return True


    UNITS_LOST = '24 of 40 graphics units will be active until the driver is rebuilt.'

    def power(self, what, sure=False):
        """Sleep, restart or shut down; first a warning when the start after it costs graphics units."""
        ui = self.ui
        if what != 'suspend' and ui.running and not sure:
            word = 'Restart' if what == 'reboot' else 'Shut Down'
            return self.pick(f"{ui.running['game']['name']} Is Still Running", [('Cancel', '', None), (word + ' Anyway', '', what)], '',
                             lambda v: v and self.power(v, True), detail='Unsaved progress will be lost.', secs='normal',
                             id='power with a game')
        if what == 'suspend' or not units.wanted():
            return ui.power_now(what)

        asked = []

        def go():
            if asked:
                return
            asked.append(True)
            u = self.sys.update['units']
            if not (u and u['lost']):
                return ui.power_now(what)
            self.pick(f"Next Start: Linux {units.short(u['next'])}", [('Cancel', '', None), (
                'Restart Anyway' if what == 'reboot' else 'Shut Down Anyway', '', what)], '', lambda v: v and ui.power_now(v),
                detail=self.UNITS_LOST, secs='normal', id='units lost')
        self.sys.load_updates(go)
        GLib.timeout_add_seconds(4, lambda: go() and False)  # never wait longer than this for rpm-ostree


    def category(self, key):
        return next(i for i, c in enumerate(CATEGORIES) if c[0] == key)


    def sections(self):
        """Do LB and RB go to another section here? Not where a page listens to those buttons itself."""
        return not (self.mini or self.set_adjust or any(page['live'] for page in self.stack))

    SHEETS = ('properties', 'launch-mode', 'card-details', 'edit-meta', 'card-matches')

    def tooltip(self):
        """What the Advanced Tooltip says about what has the focus: (title, state, text, facts); None where there is nothing to add."""
        page, ui = self.ui.overlay, self.ui
        if page == 'pick':
            o = self.picker['options'][self.picker['cursor']] if self.picker['options'] else ()
            return (o[0], '', o[3], ()) if len(o) > 3 and o[3] else None
        if page in self.SHEETS:
            rows = ui.sheet_rows()
            r = rows[min(ui.cursor, len(rows) - 1)] if rows else None
        else:
            r = self.focused_row() if page == 'sysset' and self.set_focus == 'rows' and not self.overview else None
        if not r or r['kind'] == 'header' or not (r['detail'] or r['facts']):
            return None
        state = ('On' if r['on'] else 'Off') if r['kind'] == 'toggle' else r['value']
        return r['label'], state, r['detail'], [f for f in (r['facts']() if callable(r['facts']) else r['facts']) if f[1]]

    def tip_open(self):
        """The tooltip that is open. It belongs to one row and closes as soon as something else has the focus."""
        if self.tip and (t := self.tooltip()) and self.tip == (self.ui.overlay, t[0]):
            return t
        self.tip = None

    def tip_action(self, action):
        """Y opens and closes it, A and B close it. True when that was all the button did."""
        if self.tip_open():
            self.tip = None
            return action in ('consoles', 'back', 'play')
        if action == 'consoles' and not self.set_adjust and (t := self.tooltip()):
            self.tip = (self.ui.overlay, t[0])
            return True
        return False

    def settings_action(self, action):
        self.seek = None
        if self.tip_action(action):
            return
        if action in ('previous', 'next') and self.sections():
            return self.step_group(1 if action == 'next' else -1)
        if self.overview:
            return self.overview_action(action)
        if self.set_focus == 'cats':
            if action in ('up', 'down'):  # through the categories of this group only
                group = group_of(CATEGORIES[self.cat][0])
                to = self.cat + (1 if action == 'down' else -1)
                if 0 <= to < len(CATEGORIES) and group_of(CATEGORIES[to][0]) == group:
                    self.cat = to
                    self.set_row = 0
                    self.load_category()
                elif action == 'up' or group + 1 < len(self.groups):
                    self.collapse(group + (action == 'down'))
            elif action == 'left':
                self.collapse()
            elif action in ('right', 'play'):
                rows = self.settings_rows()
                live = [i for i, r in enumerate(rows) if r['kind'] != 'header']
                if live:
                    self.set_focus = 'rows'
                    self.set_row = live[0]
            elif action == 'back':
                self.open_overview(CATEGORIES[self.cat][0])
            return
        if self.live() == 'mapping':
            cs = self.ui.console_settings
            if cs.capture or cs.testing:
                if action in ('back', 'mapping-back'):
                    cs.stop_input()
                return
        if action == 'mapping-back':
            return
        rows = self.settings_rows()
        if not rows:
            if self.mini and len(self.stack) == 1:
                self.close_mini()
            elif self.stack:
                self.pop()
            else:
                self.set_focus = 'cats'
            return
        self.set_row = min(self.set_row, len(rows) - 1)
        r = rows[self.set_row]
        if self.set_adjust:
            if action in ('left', 'right') and r['adjust']:
                r['adjust'](1 if action == 'right' else -1)
            elif action in ('play', 'back', 'up', 'down'):
                self.set_adjust = False
                if action in ('up', 'down'):
                    self.settings_action(action)
            return
        if r['kind'] == 'tiles' and (action == 'right' or action == 'left' and self.tile_col):
            self.tile_col = max(0, min(len(r['tiles']) - 1, min(self.tile_col, len(r['tiles']) - 1) + (1 if action == 'right' else -1)))
            return
        if r['kind'] == 'profiles' and (action == 'right' or action == 'left' and self.profile_col):
            self.profile_col = max(0, min(3, self.profile_col + (1 if action == 'right' else -1)))
            return
        if r.get('big') and action in ('left', 'right', 'up', 'down'):
            group = [i for i, x in enumerate(rows) if x.get('big')]
            to = {'left': self.set_row - 1, 'right': self.set_row + 1, 'up': group[0] - 1, 'down': group[-1] + 1}[action]
            if action in ('left', 'right') and to in group or action in ('up', 'down') and 0 <= to < len(rows):
                self.big_at = self.set_row  # where Up from the rows below returns to
                self.set_row = to
            if action != 'left' or to in group:
                return
        if action in ('back', 'left'):
            if self.mini and len(self.stack) == 1:
                if action == 'back':
                    self.close_mini()
            elif self.stack:
                parent, back = self.stack[-1].get('parent'), self.stack[-1].get('return')
                self.pop()
                if back:
                    back()
                elif parent:
                    self.ui.menu(parent)
            elif action == 'back' and self.from_overview:
                self.open_overview(CATEGORIES[self.cat][0])
            else:
                self.set_focus = 'cats'
            return
        if action in ('up', 'down'):
            live = [i for i, x in enumerate(rows) if x['kind'] != 'header']
            i = live.index(self.set_row) if self.set_row in live else 0
            i += 1 if action == 'down' else -1
            self.set_row = live[i % len(live) if self.mini else max(0, min(len(live) - 1, i))]
            if rows[self.set_row].get('big') and rows[min(self.big_at, len(rows) - 1)].get('big'):
                self.set_row = self.big_at
        elif action == 'play':
            if r['kind'] in ADJUSTABLE and r['adjust']:
                self.set_adjust = True
            elif r['act']:
                r['act']()

    # ----- storage and save data -----
    def save_lookup(self):
        """Names for save folders that only carry a game code (GameCube, Wii, PS5)."""
        if self.save_names is not None:
            return self.save_names
        names = {}
        groups = self.ui.groups
        for game in groups.get('gc', {}).get('games', []):
            try:
                with open(game['path'], 'rb') as f:
                    code = f.read(4).decode('ascii')
                if code.isalnum():
                    names[('gc', code)] = game['name']
            except (OSError, UnicodeDecodeError):
                continue
        for game in groups.get('wii', {}).get('games', []):
            m = re.search(r'\b([A-Z0-9]{4})[A-Z0-9]{2}\b', Path(game['path']).name)
            if m:
                names[('wii', m.group(1))] = game['name']
        for game in groups.get('ps5', {}).get('games', []):
            m = re.search(r'(PPSA\d{5}|CUSA\d{5})', game['path'])
            ident = m.group(1) if m else None
            if not ident:
                try:
                    param = json.loads((Path(game['path'])/'sce_sys/param.json').read_text())
                    ident = param.get('titleId')
                except (OSError, ValueError):
                    pass
            if ident:
                names[('ps5', ident)] = game['name']
        self.save_names = names
        return names

    def load_saves(self):
        if self.saves_loading:
            return
        self.saves_loading = True

        def work():
            names = self.save_lookup()
            found = save_data.scan(lambda console, ident: names.get((console, ident)))
            GLib.idle_add(done, found)

        def done(found):
            self.saves = found
            self.saves_loading = False
            self.saves_cursor = min(self.saves_cursor, max(0, len(self.save_rows()) - 1))
            self.ui.area.queue_draw()
            return False
        threading.Thread(target=work, name='save-scan', daemon=True).start()

    def save_consoles(self):
        return [None] + sorted({s['console'] for s in self.saves or []})

    def save_rows(self):
        return [s for s in self.saves or [] if self.saves_console in (None, s['console'])]

    def saves_action(self, action):
        ui = self.ui
        rows = self.save_rows()
        if action == 'back':
            self.go_setting(self.category('storage'), 'Save Data')
            return
        if action == 'up' and self.saves_cursor == 0:
            self.focus_top('saves')
            return
        if action in ('left', 'right'):
            consoles = self.save_consoles()
            i = consoles.index(self.saves_console) if self.saves_console in consoles else 0
            self.saves_console = consoles[(i + (1 if action == 'right' else -1)) % len(consoles)]
            self.saves_cursor = 0
            return
        if not rows:
            return
        if action in ('up', 'down', 'pageup', 'pagedown'):
            step = {'up': -1, 'down': 1, 'pageup': -8, 'pagedown': 8}[action]
            self.saves_cursor = max(0, min(len(rows) - 1, self.saves_cursor + step))
        elif action in ('play', 'properties'):
            self.save_menu(rows[self.saves_cursor])

    def save_menu(self, save):
        count = len(save_data.backups(save))
        options = [('Back Up', '', 'backup')]
        if count:
            options.append(('Restore Backup', str(count), 'restore'))
        options.append(('Delete Save', '', 'delete', 'A backup is kept.'))
        shown = self.save_rows()
        if len(shown) > 1:
            options.append(('Back Up All', str(len(shown)), 'all'))
        self.pick(save['name'], options, None, lambda v: self.save_choice(save, v),
                  id='save', detail=f"{save['console']} · {save['emulator']} · {human_size(save['size'])}")

    def save_choice(self, save, choice):
        ui = self.ui
        if choice == 'all':
            self.back_up_all(self.save_rows())
        elif choice == 'backup':
            self.save_job(lambda: save_data.back_up(save), f'Backed up {save["name"]}.')
        elif choice == 'restore':
            files = save_data.backups(save)
            self.pick('Restore Backup', id='restore which backup', options=[(f.name.removesuffix('.tar.gz'), human_size(f.stat().st_size), str(f))
                                                for f in files], current=None,
                      done=lambda path: self.pick('Replace Current Save?', id='replace the current save', options=
                                             [('Cancel', '', 'no'),
                                              ('Replace', '', 'yes', 'The current save is backed up first.')],
                                             current=None, done=lambda v: v == 'yes' and self.save_job(
                                                 lambda: save_data.restore(save, path), f'Restored {save["name"]}.',
                                                 rescan=True), hold={'yes'}))
        elif choice == 'delete':
            self.pick(f'Delete {save["name"]}?', [('Cancel', '', 'no'),
                                                  ('Delete', '', 'yes')], None,
                      lambda v: v == 'yes' and self.save_job(lambda: save_data.delete(save),
                                                             f'Deleted {save["name"]}. Backup kept.',
                                                             rescan=True), hold={'yes'}, id='delete save')

    def save_job(self, job, done_text, rescan=False):
        def work():
            try:
                job()
                text = done_text
            except Exception as error:  # whatever went wrong: 'Working…' must not stay
                text = 'Could not finish: ' + (str(error) or type(error).__name__)
            GLib.idle_add(finish, text)

        def finish(text):
            self.ui.message(text, 5)
            if rescan:
                self.load_saves()
            return False
        self.ui.message('Working…', 0)
        threading.Thread(target=work, name='save-job', daemon=True).start()

    def back_up_all(self, rows=None):
        rows = list(rows if rows is not None else (self.saves or []))
        if not rows:
            self.ui.message('No saves found.', 3)
            return

        def job():
            for s in rows:
                save_data.back_up(s)
        self.save_job(job, f'Backed up {len(rows)} save' + ('' if len(rows) == 1 else 's') + '.')


    def open_color(self, key, label):
        hsv = to_hsv(self.theme[key])
        self.color = {'key': key, 'label': label, 'hsv': hsv, 'row': 0, 'swatch': 0, 'before': list(self.theme[key])}
        self.color_parent = self.ui.overlay
        self.ui.overlay = 'color'

    def color_action(self, action):
        c = self.color
        if action == 'back':
            self.theme.set(c['key'], c['before'])
            self.ui.overlay = self.color_parent
            return
        if action == 'play':
            self.ui.overlay = self.color_parent
            return
        if action in ('up', 'down'):
            c['row'] = max(0, min(3, c['row'] + (1 if action == 'down' else -1)))
            return
        if action in ('left', 'right'):
            d = 1 if action == 'right' else -1
            if c['row'] == 0:
                c['swatch'] = (c['swatch'] + d) % len(SWATCHES)
                c['hsv'] = to_hsv(SWATCHES[c['swatch']])
            else:
                i = c['row'] - 1
                step = 1 / 72 if i == 0 else .04
                v = c['hsv'][i] + d * step
                c['hsv'][i] = v % 1.0 if i == 0 else max(0.0, min(1.0, v))
            self.theme.set(c['key'], from_hsv(c['hsv']))

    # ----- date and time -----
    def pick_region(self):
        zones = self.sys.zones()
        regions = sorted({z.split('/')[0] for z in zones if '/' in z}) + ['UTC']
        current = self.sys.time.get('zone', '')
        self.pick('Region', id='time zone', options=[(r, '', r) for r in regions], current=current.split('/')[0],
                  done=lambda region: self.pick_zone(region, zones), secs=0)

    def pick_zone(self, region, zones):
        if region == 'UTC':
            self.sys.set_timezone('UTC')
            return
        cities = [z for z in zones if z.startswith(region + '/')]
        self.pick('Time Zone · ' + region, [(z.split('/', 1)[1].replace('_', ' '), '', z) for z in cities],
                  self.sys.time.get('zone'), self.sys.set_timezone)

    def open_timeedit(self):
        now = time.localtime()
        self.timeedit = {'values': [now.tm_year, now.tm_mon, now.tm_mday, now.tm_hour, now.tm_min], 'field': 3,
                         'parent': self.ui.overlay}
        self.ui.overlay = 'timeedit'

    def time_action(self, action):
        t = self.timeedit
        limits = [(2020, 2099), (1, 12), (1, 31), (0, 23), (0, 59)]
        if action == 'back':
            self.ui.overlay = t['parent']
        elif action in ('left', 'right'):
            t['field'] = (t['field'] + (1 if action == 'right' else -1)) % 5
        elif action in ('up', 'down'):
            lo, hi = limits[t['field']]
            v = t['values'][t['field']] + (1 if action == 'up' else -1)
            t['values'][t['field']] = lo if v > hi else hi if v < lo else v
        elif action == 'play':
            y, mo, d, h, mi = t['values']
            self.sys.set_time(f'{y:04d}-{mo:02d}-{d:02d} {h:02d}:{mi:02d}:00')
            self.ui.overlay = t['parent']

    # ----- pickers and keyboard -----
    def ask_end(self, name):
        """After the hold, a question too: both end what is being played. The focus starts on Cancel."""
        ui = self.ui
        run = ui.running
        if not run or run['closing']:
            return
        label = {'restart': 'Restart Game', 'close': 'Close Game'}[name]

        def done(choice):
            if choice and ui.running is run:  # not a game that came up meanwhile
                (ui.restart_game if name == 'restart' else ui.close_game)()
        self.pick(f"{label[:-5]} {run['game'].get('name', 'the game')}?", [('Cancel', '', False), (label, '', True)], False, done,
                  'Unsaved progress will be lost.', secs=NORMAL, id='end.' + name)
        self.picker['current'] = None  # no check mark: nothing is set here

    def pick_action(self, action):
        if self.tip_action(action):
            return
        p = self.picker
        n = len(p['options'])
        if action in ('up', 'down', 'pageup', 'pagedown'):
            step = {'up': -1, 'down': 1, 'pageup': -8, 'pagedown': 8}[action]
            p['cursor'] = (p['cursor'] + step) % n if abs(step) == 1 and n else max(0, min(n - 1, p['cursor'] + step))
        elif action == 'back':
            self.ui.overlay = self.pick_parent
        elif action == 'play' and n:
            value = p['options'][p['cursor']][2]
            parent = self.pick_parent
            self.ui.overlay = parent
            p['done'](value)

    def edit_action(self, e, action):
        """The shoulder buttons, triggers and left stick click on a keyboard. False when there is nothing for them to do."""
        if action in ('pageup', 'pagedown'):
            e.go(1 if action == 'pagedown' else -1)
        elif action in ('previous', 'next') and e.text and e.words:
            e.cycle(1 if action == 'next' else -1)
        elif action == 'stick' and not e.digits:
            e.press('Shift')
        else:
            return False
        return True

    def entry_action(self, action):
        e = self.entry
        if self.edit_action(e, action):
            return
        if action in ('left', 'right', 'up', 'down'):
            e.move(action)
        elif action == 'play':
            if e.press() == 'done' and self.ui.overlay == 'textentry':
                self.finish_entry()
        elif action == 'steam':
            e.backspace()
        elif action == 'consoles':
            e.type(' ')
        elif action == 'activity':  # the shortcut that the Done key shows
            if not self.entry_long():
                self.finish_entry()
            elif not e.on_key_done():
                e.to_done()
        elif action in ('previous', 'next'):
            if e.secret:
                e.reveal = not e.reveal
            else:
                e.cycle(1 if action == 'next' else -1)
        elif action == 'back':
            self.ui.overlay = self.entry_parent
            if e.on_done is None:  # live search keeps what was typed
                self.lib_focus = 'grid'

    def finish_entry(self):
        e = self.entry
        self.ui.overlay = self.entry_parent
        if e.on_done:
            e.on_done(e.text)

    def typing_entry(self):
        """The text that the on-screen keys type into, when they have the focus."""
        if self.ui.overlay == 'textentry':
            return self.entry
        f = self.finder
        return f['entry'] if self.ui.overlay == 'finder' and f and f['focus'] == 'keys' else None

    def key_repeats(self, action):
        """Whether what this button types goes on while it is held: the key with the focus, delete and space."""
        e = self.typing_entry()
        return bool(e) and (action in ('steam', 'consoles') and not (action == 'consoles' and e.digits) or action == 'play' and e.repeats())

    def type_key(self, text):
        entry = self.finder['entry'] if self.ui.overlay == 'finder' else self.entry
        if entry:
            if text == '\b':
                entry.backspace()
            elif text in ('start', 'end'):
                entry.go(text)
            elif text == 'delete':
                entry.delete()
            elif text in ('previous', 'next'):
                entry.cycle(1 if text == 'next' else -1)
            else:
                entry.type(text)

    def click(self, payload):
        """Mouse/touch on a shell hit area: payload is (kind, value)."""
        kind, value = payload
        ui = self.ui
        if kind == 'person':
            self.signin.update(cursor=value, moved=True)
            ui.press()
        elif kind == 'shelf':
            self.shelf, col = value
            self.cols[self.shelf] = col
            self.top_on = None
            ui.press()
        elif kind == 'hero':
            self.shelf, self.top_on = 0, None
            ui.press()
        elif kind == 'collection':
            self.coll_cursor, self.top_on = value, None
            ui.press()
        elif kind == 'top':
            self.top_choose(value)
        elif kind == 'lib':
            self.lib_cursor = value
            self.lib_focus = 'grid'
            ui.press()
        elif kind == 'libtab':
            self.set_query(console=value)
        elif kind == 'way':
            self.ways_at = value
            ui.press()
        elif kind == 'detail':
            self.ways_at = None
            self.detail_button = value
            ui.press()
        elif kind == 'menu':
            ui.cursor = value
            ui.press()
        elif kind == 'choice':
            ui.cursor = value
            ui.press()
        elif kind == 'console':
            self.con_key, self.top_on = value, None
            ui.press()
        elif kind == 'found':
            self.finder['focus'] = 'list'
            self.finder['cursor'] = value
            ui.press()
        elif kind == 'findkind':
            self.finder_kind(value)
        elif kind == 'findtile':
            self.finder['focus'] = 'filters'
            self.finder['tile'] = value
            ui.press()
        elif kind == 'findkey':
            self.finder['focus'] = 'keys'
            self.finder['entry'].cursor = value
            ui.press()
        elif kind == 'guide':
            ui.guide.click(value)
        elif kind == 'quick':
            self.quick_item = value
            self.quick_adjust = False
            ui.press()
        elif kind == 'overview':
            self.open_overview()
        elif kind == 'fold':
            self.fold()
        elif kind == 'group':
            self.expand(value) if self.overview or group_of(CATEGORIES[self.cat][0]) != value else self.collapse()
        elif kind == 'overitem':
            self.over_at, self.set_focus = value, 'over'
            ui.press()
        elif kind == 'cat':
            self.cat = value
            self.set_focus = 'cats'
            self.set_row = 0
            self.set_adjust = False
            self.load_category()
        elif kind == 'setrow':
            self.set_focus = 'rows'
            self.set_row = value
            self.set_adjust = False
            ui.press()
        elif kind == 'settile':
            self.set_focus, self.set_adjust = 'rows', False
            self.set_row, self.tile_col = value
            ui.press()
        elif kind == 'prof':
            self.profile_col = value
            self.set_focus = 'rows'
            self.set_row = next((i for i, r in enumerate(self.settings_rows()) if r['kind'] == 'profiles'), 0)
            self.set_adjust = False
            ui.press()
        elif kind == 'save':
            self.saves_cursor = value
            ui.press()
        elif kind == 'pick':
            self.picker['cursor'] = value
            ui.press()
        elif kind == 'key':
            self.entry.cursor, self.entry.offer = value, None
            ui.press()
        elif kind == 'suggest':
            (self.finder['entry'] if ui.overlay == 'finder' else self.entry).choose(value)
        elif kind == 'outside':
            self.action('back')
        ui.area.queue_draw()
