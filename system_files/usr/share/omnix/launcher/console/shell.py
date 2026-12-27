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
from update_pages import UpdatePages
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
BASE_PAGES = ('home', 'favorites', 'consoles', 'collections', 'library', 'details', 'sysset', 'saves')
TABS = [('home', 'Home'), ('favorites', 'Favorites'), ('consoles', 'Consoles'), ('collections', 'Collections'), ('library', 'Library')]
# The collections that fill themselves
BUILT_IN = (('favorites', 'Favorites'), ('played', 'Recently Played'), ('most', 'Most played'), ('added', 'Recently added'),
            ('local', OFFLINE), ('unplayed', 'Never played'))
TOP_ICONS = ['search', 'activity', 'sysset', 'people']
CONSOLE_COLS = 6
CATEGORIES = [('people', 'User profiles'), ('controllers', 'Controllers'), ('consoles', 'Consoles'), ('library', 'Games'),
              ('storage', 'Storage'), ('display', 'Display'), ('sound', 'Sound'), ('personalize', 'Personalize'),
              ('network', 'Network'), ('bluetooth', 'Bluetooth'), ('performance', 'Performance'), ('security', 'Security'),
              ('power', 'Power'), ('system', 'System')]  # in the order of control_center.GROUPS
# The pages inside a category that hold settings of their own: search and the list of buttons know them too.
SUBPAGES = {'controllers': (('Timing', 'timing'),), 'sound': (('Menu sounds', 'menu_sounds'),), 'storage': (('Downloads', 'downloads'), ('Network drives', 'drives')), 'personalize': (('Colours', 'colours'), ('Home ribbons', 'shelves'), ('Saved themes', 'themes')),
            'system': (('Updates', 'updates'), ('Date & time', 'time'), ('Desktop tools', 'tools'))}
LOADS = {'display': 'display', 'sound': 'audio', 'network': 'network', 'bluetooth': 'bluetooth', 'updates': 'updates',
         'system': 'info', 'time': 'time', 'storage': 'storage'}
APPS = ('home', 'library', 'favorites', 'activity', 'steam', 'desktop', 'sysset')  # the Apps menu's icons, in their first order
CHANGE, MAJOR, NORMAL = 'risky', 'critical', 'normal'  # security levels: see guard.py
ADJUSTABLE = ('slider', 'cycle')
POWER_ACTIONS = {'sleep': 'suspend', 'restart': 'reboot', 'shutdown': 'poweroff'}
QU, QG, QX = 90, 12, 858  # drawer tile unit and gap, and the left edge of the Quick Menu
MX = 26                   # left edge of the Apps menu's tiles
FOUND_ROWS = 8             # search results on screen
DRAWER_OPEN, DRAWER_CLOSE = 13, 17  # spring stiffness (1/s): higher is quicker
GUIDE_OPEN, GUIDE_CLOSE = 26, 32

# Buttons with a name of their own, the same wherever they show up: id -> (id, name, default level).
BUTTON_GROUPS = {
    'Apps and power': [
        ('power.sleep', 'Sleep', MAJOR), ('power.restart', 'Restart', MAJOR), ('power.shutdown', 'Shut down', MAJOR),
        ('power.desktop', 'Desktop', MAJOR), ('menu.home', 'Home', NORMAL), ('menu.library', 'Library', NORMAL),
        ('menu.favorites', 'Favorites', NORMAL), ('menu.activity', 'Downloads', NORMAL), ('menu.steam', 'Steam', NORMAL),
        ('menu.sysset', 'Control Center', NORMAL), ('menu.search', 'Search', NORMAL), ('menu.switch', 'Switch user', NORMAL),
        ('choose.icon.move', 'Move an icon', CHANGE)],
    'Quick Menu': [
        *(('profile.' + i, profiles.NAMES[i] + ' profile', CHANGE) for i in profiles.IDS),
        ('wifi', 'Wi-Fi', CHANGE), ('bluetooth.off', 'Turn Bluetooth off', MAJOR), ('bluetooth.on', 'Turn Bluetooth on', CHANGE),
        ('overlay', 'Performance overlay', CHANGE), ('fps', 'Frame rate limit', CHANGE), ('sound.volume', 'Volume', NORMAL),
        ('sound.mute', 'Mute', NORMAL), ('sound.output', 'Sound output', NORMAL), ('game.resume', 'Resume the game', NORMAL),
        ('game.restart', 'Restart game', CHANGE), ('game.close', 'Close game', CHANGE)],
    'Games': [
        ('game.play', 'Play', NORMAL), ('game.stream', 'Play While Installing', NORMAL), ('game.share', 'Play Without Installing', NORMAL),
        ('game.ways', 'Install options', NORMAL), ('game.open', 'Open a game or console', NORMAL), ('game.favorite', 'Favorite', NORMAL),
        ('game.properties', 'Options', NORMAL), ('game.info', 'Game info', NORMAL)],
    'Every page': [
        ('press.select', 'Select on everything else', NORMAL), ('press.back', 'Back', NORMAL), ('press.type', 'Typing on the keyboard', NORMAL),
        ('choose.mapping.clear', 'Clear a mapped button', CHANGE), ('saves.backup', 'Back up every save', NORMAL)]}
BUTTONS = {b[0]: b for group in BUTTON_GROUPS.values() for b in group}
QUICK_IDS = {'mute': 'sound.mute', 'volume': 'sound.volume', 'output': 'sound.output', 'resume': 'game.resume',
             'restart': 'game.restart', 'close': 'game.close'}
SHEET_NAMES = {'sheet.launch': 'Play from the options', 'sheet.mode': 'Install or play in a chosen way',
               'sheet.install': 'Install a game', 'sheet.remove-cached': 'Uninstall a game', 'sheet.autoplay': 'Start when it is ready',
               'sheet.favorite': 'Change a favorite', 'sheet.collect': 'Change the collections of a game',
               'sheet.forget-recent': 'Remove from Recently Played', 'sheet.download-card': 'Download a game card',
               'sheet.reset-edits': 'Undo card edits', 'sheet.card-match': 'Use a game card', 'sheet.parental': 'Parental controls', 'sheet.edit': 'Edit a detail'}
SHEET_CHANGES = ('sheet.remove-cached', 'sheet.autoplay', 'sheet.reset-edits')
# Choices and keyboards that open from a page, so that they can be listed before they have been opened.
LATER = {'display': [('choose.resolution and refresh rate', 'Choose: Resolution and refresh rate', MAJOR),
                     ('choose.interface scale', 'Choose: Interface scale', MAJOR),
                     ('choose.dim the screen', 'Choose: Dim the screen', CHANGE),
                     ('choose.turn off the screen', 'Choose: Turn off the screen', CHANGE),
                     ('choose.put the console to sleep', 'Choose: Put the console to sleep', CHANGE)],
         'network': [('choose.wi fi network', 'Connect, disconnect or forget a network', CHANGE),
                     ('enter.password', 'Done: Wi-Fi password', CHANGE)],
         'bluetooth': [('choose.bluetooth device', 'Connect, disconnect or remove a device', CHANGE),
                       ('bluetooth.pair', 'Pair a device', CHANGE), ('bluetooth.search', 'Search for devices', NORMAL)],
         'controllers': [('choose.player', 'Choose: player', CHANGE),
                         ('choose.controller firmware.yes', 'Update controller firmware', MAJOR)],
         'storage': [('choose.delete save.yes', 'Delete a save', MAJOR),
                     ('choose.replace the current save.yes', 'Restore a save', MAJOR)],
         'performance': [('choose.profile for a game.change', 'Change the profile and play', CHANGE)],
         'personalize': [('choose.theme', 'Choose: Theme', CHANGE), ('choose.font', 'Choose: Font', CHANGE),
                         ('choose.color', 'Keep a colour', CHANGE)],
         'security': [('guard.level', 'Choose: Security Level', NORMAL), ('guard.time', 'Choose: Hold time', NORMAL)],
         'system': [('enter.system name', 'Done: System name', CHANGE), ('choose.timeedit', 'Set the date and time', CHANGE),
                    ('choose.time zone', 'Choose: Time zone', CHANGE)]}


def row(label, value='', kind='action', act=None, adjust=None, on=None, detail='', hold=None, do='', id=None):
    """One line of a settings page.

    do='Verb': A acts right here, shown as a button with that word. Without it an 'action' row opens something else
    and shows an arrow.
    hold: the default security level, which says how long A is held. The rule: CHANGE for anything that changes a setting
    (the default for toggles, choices, sliders and cycles, where it unlocks the adjusting), MAJOR for what can leave or
    break the interface or the console, NORMAL for what changes nothing. id: names the button for its own controls;
    without one it is known by its page and label."""
    if not hold:
        hold = CHANGE if hold is None and kind in ('toggle', 'choice', 'slider', 'cycle') else NORMAL
    return {'label': label, 'value': value, 'kind': kind, 'act': act, 'adjust': adjust, 'on': on, 'detail': detail,
            'hold': hold, 'do': do, 'id': id}


def lib_cols(theme):
    return {'small': 9, 'medium': 8, 'large': 7}.get(theme['cover_size'], 8)


class Shell(PageMenus, ConsoleEditor, ControlCenter, PeoplePages, ParentalPages, DrivePages, UpdatePages):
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
        self.cat = 0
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
            return 'steam', 'Steam library'
        known = self.ui.known_games
        if game.get('missing') or known and (system, game.get('path')) not in known:  # or it went while its page was open
            return 'missing', 'Game file not found'
        if game.get('offline'):
            return 'gone', GONE
        if game.get('external'):
            return 'share', NEEDS
        return ('offline', OFFLINE) if own_game(game) else ('checking', 'Looking for its files')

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
            return 'Checking…' if ui.drives_told else 'Retry connection'
        if ui.is_remote(system, game) and not ui.just_back(system, game):
            return MODES['install'][0]
        if state == 'missing':
            return 'Not available'
        if ui.just_back(system, game):  # until it takes a new press
            return 'Connected'
        last = ui.transfers.jobs.get(key)
        if last and last.error:
            return 'Try again'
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
        self.keyboard('Search the library', start, on_change=change, hint='Type a name, genre or year',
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
        """options: [(label, detail, value)]; done(value) is called with the choice. secs: the security level of choosing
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
            return ('choose.' + page, {'color': 'Keep a colour', 'timeedit': 'Set the date and time'}[page], CHANGE)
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
        label, _, value = p['options'][i]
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
            count = lambda n: f'{n:,} game' + ('' if n == 1 else 's')
            favorites = [x for x in ui.favorite_items() if not x[1].get('missing')]
            played, local, new = many({'show': 'played', 'sort': 'recent'}), many({'show': 'local'}), many({'show': 'unplayed'})
            most = many({'show': 'played', 'sort': 'most'})
            found = {'favorites': (count(len(favorites)), favorites), 'played': (count(len(played)), played), 'most': ('By how often', most),
                     'added': ('Newest first', games('Recently added')), 'local': (count(len(local)), local),
                     'unplayed': (count(len(new)), new)}
            self.coll_cache = []
            for c in ui.collections.items:
                mine = many({'collection': c['id']}, ui.collections.keys(c['id']))
                self.coll_cache.append((c['id'], c['name'], count(len(mine)), mine))
            self.coll_cache += [(name, title, *found[name]) for name, title in BUILT_IN]
            self.coll_cache.append(('new', 'New collection', 'Choose its games yourself', []))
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
        return [(title, keys) for title, keys in (('Your consoles', mine), ('No games yet' if mine else 'Consoles', rest)) if keys]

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
            buttons.append(('info', 'Game info'))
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
                ui.message(game['name'] + (' added to favorites.' if added else ' removed from favorites.'), 3)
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
                ('Library', 'All games', 'library', self.top_library, 'games'),
                ('Collections', 'Page', 'library', menu('collections'), 'groups lists recently played added installed'),
                ('Favorites', 'Page', 'favorites', menu('favorites'), 'starred'),
                ('Consoles', 'Page', 'consoles', menu('consoles'), 'systems'),
                ('Downloads', 'Page', 'activity', menu('activity'), 'transfers'),
                ('Installed games', 'Page', 'local-disk', menu('local-disk'), 'storage local disk copies cached uninstall'),
                ('Save data', 'Page', 'saves', lambda: self.go('saves'), 'saves backup restore'),
                ('Game cards', 'Page', 'game-cards', menu('game-cards'), 'artwork covers info'),
                ('Control Center', 'All settings', 'sysset', menu('sysset'), 'settings preferences options control panel'),
                ('Quick Menu', 'Panel', 'quick', self.open_quick, 'quick access volume overlay'),
                ('Switch user', 'Who is playing', 'people', self.open_signin, 'profile sign in out change person'),
                ('Steam', 'Big Picture', 'steam', ui.steam, 'store valve'),
                ('Desktop', 'KDE desktop mode', 'desktop', ui.desktop, 'plasma'),
                ('Power', 'Sleep, restart or shut down', 'power', menu('power'), 'off reboot')):
            out.append(item('place', name, caption, go, icon, words))
        out[next(i for i, it in enumerate(out) if it['name'] == 'Desktop')]['button'] = BUTTONS['power.desktop']
        for i, (key, label) in enumerate(CATEGORIES):
            words = find.KEYWORDS.get(key, '')
            out.append(item('setting', label, 'Control Center', lambda i=i: self.go_setting(i), key, words + ' settings'))
            for title, page in ((None, key), *SUBPAGES.get(key, ())):
                if page in ('consoles', 'downloads', 'tools'):  # listed below, or not settings
                    continue
                try:
                    rows = getattr(self, 'rows_' + page)()
                except (KeyError, TypeError, ValueError, OSError, AttributeError) as error:
                    print('Search skipped some settings:', page, error)
                    rows = []
                labels = [r['label'] for r in rows if r['label'] and r['kind'] not in ('header', 'meter')
                          and not (r['kind'] == 'info' and not r['value'])]
                opener = (lambda page=page: self.open_sub(page)) if title else None
                for name in dict.fromkeys([*labels, *find.EXPECTED.get(page, ())]):
                    out.append(item('setting', name, '  ›  '.join(filter(None, ('Control Center', label, title))),
                                    lambda i=i, name=name, opener=opener: self.go_setting(i, name, opener), key,
                                    ' '.join((words if not title else '', find.KEYWORDS.get(page, '')))))
        for key, (name, detail, _) in ui.os_controls.panels():
            it = item('setting', name, detail, lambda key=key: self.open_panel(key), 'desktop', 'kde desktop tools panel')
            it['button'] = ('desktop.tool', 'Open a desktop tool', MAJOR)
            out.append(it)
        consoles = self.category('consoles')
        pads = next(i for i, c in enumerate(CATEGORIES) if c[0] == 'controllers')
        ps5 = ui.controllers.is_ps5(ui.active_pad)
        still = not ps5 and self.pad_stays_still(ui.active_pad)
        for name in find.HUB_PS5 if ps5 else find.HUB:
            if still and name == 'Test vibration':
                continue
            out.append(item('setting', name + (' button' if len(name) == 2 else ''),
                            'Control Center  ›  Controllers  ›  Your controller',
                            lambda name=name: self.go_setting(pads, name, self.open_hub), 'controllers',
                            find.KEYWORDS['controllers'] + ' rumble haptics' + (' led rgb adaptive speaker' if ps5 else '')
                            + (' check for updates usb' if name == 'Controller firmware' else '')))
        for key in self.controller_systems():
            name = ui.console_name(key)
            out.append(item('setting', name + ' settings', 'Players, buttons and emulator',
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
            tiles.append(('players', 'Players', f'{q.players} or more' if q.players else 'Any'))
        return tiles + [('clear', 'Clear filters', '')]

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
                    (f'{n} or more', f'{count(lambda it: find.players(it["game"]) >= n):,}', n) for n in (2, 3, 4)]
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
                ui.message('This console has no Wi-Fi adapter.', 3)
        elif name == 'bluetooth':
            if s.bluetooth['present']:
                s.toggle_bluetooth()
            else:
                ui.message('This console has no Bluetooth adapter.', 3)
        elif name == 'mute':
            s.toggle_mute()
        elif name == 'overlay':
            s.set_perf('overlay', (s.prefs.get('overlay', 0) + 1) % len(OVERLAY))
        elif name == 'output':
            a = s.audio
            self.pick('Sound output', [(x['label'], '', x['name']) for x in a['sinks']], a['default'], s.set_sink)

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
        if name == 'system':
            self.sys.refresh('updates')
        if name == 'storage' and self.saves is None:
            self.load_saves()
        if name in ('network', 'storage'):
            self.check_drives()
        if name == 'network' and not self.network_timer:
            self.network_timer = GLib.timeout_add_seconds(8, self.watch_network)

    def sound_rows(self):
        s = self.sys
        a = s.audio
        vol = a['volume']
        return [row('Output', s.sink_label(), 'action', act=lambda: self.pick(
                    'Sound output', [(x['label'], '', x['name']) for x in a['sinks']], a['default'], s.set_sink)),
                row('Volume', f'{vol} %' if vol is not None else '…', 'slider',
                    adjust=lambda d: a['volume'] is not None and s.set_volume(a['volume'] + 5 * d), on=vol, hold=NORMAL,
                    id='sound.volume'),
                row('Mute', 'On' if a['muted'] else 'Off', 'toggle', s.toggle_mute, on=a['muted'], hold=NORMAL, id='sound.mute'),
                row('Play a test sound', act=s.test_sound, do='Play'),
                row('Menu sounds', self.ui.feel.chosen('move') or 'Custom' if self.ui.feel.sounds_on else 'Off',
                    act=lambda: self.open_sub('menu_sounds'))]

    # ----- menu sounds -----
    def rows_menu_sounds(self):
        feel, prefs = self.ui.feel, self.sys.prefs
        name = prefs.get('sound_set', sounds.STANDARD)

        def put(key, value):
            prefs[key] = value
            self.sys.save_prefs()

        def volume(d):
            put('sound_volume', max(0, min(100, feel.volume + 5 * d)))

        def event_row(event):
            one = (prefs.get('sound_events') or {}).get(event)

            def done(value):
                events = {k: v for k, v in (prefs.get('sound_events') or {}).items() if k != event}
                put('sound_events', {**events, event: value} if value else events)
            return row(sounds.EVENTS[event][0], one or 'As in the set', id='sound.event', act=lambda: self.pick(
                sounds.EVENTS[event][0], [(f'As in the set ({name})', '', ''), ('Off', '', 'Off')] + [
                    (n, '', n) for n in (*sounds.SETS, *sounds.own_sets())], one or '', done, secs=NORMAL, id='sound',
                sound=lambda value: None if value == 'Off' else (value or name, (event,))))
        rows = [row('Play sounds in the menus', '', 'toggle', lambda: put('sounds', 'Off' if feel.sounds_on else 'On'), on=feel.sounds_on,
                    hold=NORMAL, id='sound.menu')]
        if not feel.sounds_on:
            return rows
        rows += [row('Sound set', name, act=lambda: self.pick(
                     'Sound set', [(n, sounds.about(n), n) for n in (*sounds.SETS, *sounds.own_sets())], name,
                     lambda v: (put('sound_set', v), feel.prepare(v)), secs=NORMAL, id='sound',
                     sound=lambda value: (value,))),
                 row('Volume', f'{feel.volume} %', 'slider', adjust=volume, on=feel.volume, hold=NORMAL, id='sound.menu volume'),
                 row('Each sound', '', 'header')]
        rows += [event_row(event) for event in sounds.EVENTS]
        rows += [row('Your own sounds', '', 'header'),
                 row('Make a set to change', 'Music/Omnix Sounds', act=self.make_sounds, do='Create',
                     detail=f'Copies {name}. Replace its files with yours: WAV, OGG, FLAC or MP3')]
        return rows

    def make_sounds(self):
        """A folder with copies, so that the names of the files explain themselves."""
        name = self.sys.prefs.get('sound_set', sounds.STANDARD)
        new, number = 'My sounds', 2
        while (sounds.OWN / new).exists():
            new, number = f'My sounds {number}', number + 1

        def make():
            files = [f for e in sounds.EVENTS if (f := sounds.file(name, e))]
            (sounds.OWN / new).mkdir(parents=True)
            for f in files:
                shutil.copyfile(f, sounds.OWN / new / f.name)
        self.sys.work('own-sounds', make, lambda _: self.ui.message(f'Made “{new}” in Music/Omnix Sounds. It is now one of the sound sets.', 8))

    def sound_here(self):
        """What to play for the choice under the focus, where sounds are chosen: (set, events)."""
        if self.ui.overlay == 'pick' and self.picker and self.picker.get('sound'):
            return self.picker['sound'](self.picker['options'][self.picker['cursor']][2])
        return None

    def level_row(self, label, key, names, default):
        """A step of a preference that counts for every controller."""
        names, prefs = list(names), self.sys.prefs
        at = names.index(prefs.get(key)) if prefs.get(key) in names else names.index(default)

        def step(d):
            prefs[key] = names[(at + d) % len(names)]
            self.sys.save_prefs()
            self.ui.feel('select' if key == 'haptics' else 'move')
        return row(label, names[at], 'cycle', adjust=step)

    def perf_rows(self):
        s = self.sys
        level = s.prefs.get('overlay', 0)
        fps = s.prefs.get('fps', 0)
        i = FPS_LIMITS.index(fps) if fps in FPS_LIMITS else 0
        return [row('Performance overlay', OVERLAY[level], 'cycle',
                    adjust=lambda d: s.set_perf('overlay', (level + d) % len(OVERLAY))),
                row('Frame rate limit', s.fps_label(), 'cycle',
                    adjust=lambda d: s.set_perf('fps', FPS_LIMITS[(i + d) % len(FPS_LIMITS)]))]

    def settings_rows(self):
        ui, s = self.ui, self.sys
        if self.stack:
            return self.stack[-1]['rows']()
        name = CATEGORIES[self.cat][0]
        return getattr(self, 'rows_' + name)() if hasattr(self, 'rows_' + name) else []

    def rows_display(self):
        s = self.sys
        out = s.output()
        if not out:
            return [row('Reading the display…' if 'display' in s.busy else 'No display information', '', 'info')]
        cur = out['current']
        modes = [(f"{m['w']} × {m['h']}", f"{m['hz']} Hz", m['id']) for m in out['modes']]
        return [row('Resolution and refresh rate', f"{cur['w']} × {cur['h']} · {cur['hz']} Hz",
                    act=lambda: self.pick('Resolution and refresh rate', modes, cur['id'], s.set_mode, secs=MAJOR,
                                          detail=f'You can keep or undo the change for {timing.words("display")}')),
                row('Interface scale', f"{round(out['scale'] * 100)} %",
                    act=lambda: self.pick('Interface scale', [(f'{round(x * 100)} %', '', x) for x in SCALES],
                                          out['scale'], s.set_scale, secs=MAJOR)),
                row('Adaptive sync', {0: 'Never', 1: 'Always', 2: 'Automatic'}.get(out.get('vrr'), 'Not supported'),
                    'info')] + self.idle_rows()

    def idle_rows(self):
        s = self.sys
        idle = s.idle
        if not idle.times:
            return []
        rows = []
        if idle.level is not None:
            rows = [row('Brightness', f'{idle.level} %', 'slider', adjust=lambda d: s.set_brightness(idle.level + 5 * d),
                        on=idle.level, hold=NORMAL, id='display.brightness')]

        def choose(what, label):
            now = idle.times.get(what)
            return lambda: self.pick(label, [(after(t), '', t or 0) for t in idle.options(what)], now or 0,
                                     lambda v: s.set_idle(what, v or None))
        after = lambda t: 'After ' + span(t) if t else 'Never'
        line = lambda what, label, detail='': row(label, after(idle.times.get(what)), act=choose(what, label), detail=detail)
        off, sleep = idle.times.get('off'), idle.times.get('sleep')
        return rows + [
            row('When nobody is playing', '', 'header'),
            line('dim', 'Dim the screen'),
            line('off', 'Turn off the screen', 'A controller button turns it back on'),
            line('sleep', 'Put the console to sleep', 'The power button wakes it, controllers cannot. It waits for downloads.'),
            row('Keep the screen on in games', 'On' if s.prefs.get('awake_in_games') else 'Off', 'toggle', s.toggle_awake,
                on=bool(s.prefs.get('awake_in_games')), detail='Also keeps the console from sleeping')]

    def rows_sound(self):
        return self.sound_rows()

    def rows_network(self):
        s = self.sys
        n = s.network
        rows = [row('Wi-Fi', '', 'header')]
        if n['wifi_device']:
            rules, now = list(cable.RULES), cable.rule(s.prefs)
            rows.append(row('Wi-Fi', cable.RULES[now], 'cycle',
                            adjust=lambda d: s.choose_wifi(rules[(rules.index(now) + d) % len(rules)]),
                            detail='Off now, so controllers get a better signal' if now == 'auto' and not n['wifi_on'] else
                            'It shares its radio with Bluetooth controllers'))
            if n['wifi_on']:
                active = next((x for x in n['networks'] if x['active']), None)
                rows.append(row('Network', active['ssid'] if active else
                                ('Searching…' if 'network' in s.busy else 'Choose a network'),
                                act=self.wifi_picker))
                wifi = n.get('wifi') or {}
                if wifi.get('connection'):
                    rows.append(row('IP address', wifi.get('live_address') or '…', 'info'))
        else:
            rows.append(row('Wi-Fi', 'No Wi-Fi adapter found', 'info'))
        for w in n['wired']:
            rows.append(row('Wired · ' + w['device'], '', 'header'))
            state = w['state'].replace('(externally)', '').strip().capitalize()
            rows.append(row('Status', state + (f" · {w['speed']}" if w.get('speed') else ''), 'info'))
            if w.get('live_address'):
                rows.append(row('IP address', w['live_address'], 'info'))
            if w.get('live_gateway'):
                rows.append(row('Router', w['live_gateway'], 'info'))
            if w.get('live_dns'):
                rows.append(row('DNS servers', ', '.join(w['live_dns']), 'info'))
            if w.get('mac'):
                rows.append(row('Hardware address', w['mac'], 'info'))
        lines = ([('Wi-Fi', n['wifi'])] if (n.get('wifi') or {}).get('connection') else []) + [
            ('Wired · ' + w['device'], w) for w in n['wired'] if w.get('connection') not in (None, '', '--')]
        rows.append(row('Advanced', '', 'header'))
        for title, line in lines:
            rows.append(row('IP settings · ' + title, 'Manual (static)' if line.get('method') == 'manual' else
                            'Automatic (DHCP)', act=lambda title=title, line=line: self.open_ip(line, title)))
        rows.append(row('Refresh', 'Working…' if 'network' in s.busy else '', act=s.load_network, do='Refresh'))
        return rows

    def wifi_picker(self):
        s = self.sys
        n = s.network
        options = []
        for net in n['networks']:
            detail = ('Connected' if net['active'] else 'Saved' if net['ssid'] in n['saved'] else
                      'Secured' if net['secure'] else 'Open') + f" · {net['signal']} %"
            options.append((net['ssid'], detail, net['ssid']))
        options.append(('Search again', 'Scan for networks nearby', '__rescan'))
        active = next((x['ssid'] for x in n['networks'] if x['active']), None)

        def done(value):
            if value == '__rescan':
                s.rescan_wifi()
                self.ui.message('Searching for Wi-Fi networks…', 3)
                return
            net = next((x for x in n['networks'] if x['ssid'] == value), None)
            if net:
                self.network_choose(net)
        self.pick('Wi-Fi networks', options, active, done,
                  secs=0, detail=f"{len(n['networks'])} networks found" if n['networks'] else 'No networks found yet')

    # IPv4 editor
    def open_ip(self, info, title):
        live = info.get('live_address') or ''
        address, _, prefix = (info.get('address') or live).partition('/')
        self.ipdraft = {'connection': info['connection'], 'method': info.get('method') or 'auto',
                        'address': address, 'prefix': int(prefix or 24),
                        'gateway': info.get('gateway') or info.get('live_gateway') or '',
                        'dns': ', '.join(info.get('dns') or []),
                        'live_dns': ', '.join(info.get('live_dns') or [])}
        self.push('IP settings · ' + title, self.rows_ip)

    def rows_ip(self):
        d = self.ipdraft
        manual = d['method'] == 'manual'
        rows = [row('Configure IPv4', 'Manual (static)' if manual else 'Automatic (DHCP)', 'cycle', hold=0,
                    adjust=lambda _: d.update(method='auto' if manual else 'manual',
                                              dns=d['dns'] or ('' if manual else d['live_dns'])))]

        def edit(key, title, hint):
            return lambda: self.keyboard(title, d[key], on_done=lambda text: d.__setitem__(key, text.strip()),
                                         hint=hint, hold=0, words=None)
        if manual:
            masks = [8, 16, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30]
            i = masks.index(d['prefix']) if d['prefix'] in masks else masks.index(24)
            import ipaddress
            mask = str(ipaddress.IPv4Network(f"0.0.0.0/{d['prefix']}").netmask)
            rows += [row('IP address', d['address'] or 'Not set', act=edit('address', 'IP address', 'For example 192.168.1.50')),
                     row('Subnet mask', f"{mask}  (/{d['prefix']})", 'cycle', hold=0,
                         adjust=lambda step: d.__setitem__('prefix', masks[(i + step) % len(masks)])),
                     row('Router (gateway)', d['gateway'] or 'Not set',
                         act=edit('gateway', 'Router address', 'For example 192.168.1.1')),
                     row('DNS servers', d['dns'] or 'Not set',
                         act=edit('dns', 'DNS servers', 'Separate with commas, for example 1.1.1.1, 9.9.9.9'))]
        else:
            rows.append(row('DNS servers', d['dns'] or 'Automatic' + (f" ({d['live_dns']})" if d['live_dns'] else ''),
                            act=edit('dns', 'DNS servers (leave empty for automatic)',
                                     'Separate with commas, for example 1.1.1.1, 9.9.9.9')))
        rows += [row('', '', 'header'),
                 row('Apply', 'You will be asked to keep the new settings', act=self.apply_ip, do='Apply', hold=MAJOR),
                 row('These settings are saved to the connection and used every time it connects. If the console '
                     f'loses its connection, the previous settings come back after {timing.words("network")}.', '', 'info')]
        return rows

    def apply_ip(self):
        import ipaddress
        d = self.ipdraft
        dns = [x.strip() for x in d['dns'].replace(' ', ',').split(',') if x.strip()]
        try:
            for x in dns:
                ipaddress.IPv4Address(x)
        except ValueError:
            self.ui.message('A DNS server address is not valid.', 4)
            return
        if d['method'] == 'manual':
            try:
                iface = ipaddress.IPv4Interface(f"{d['address']}/{d['prefix']}")
                gateway = ipaddress.IPv4Address(d['gateway'])
            except ValueError:
                self.ui.message('Check the IP address and router address.', 4)
                return
            if iface.ip in (iface.network.network_address, iface.network.broadcast_address):
                self.ui.message('That address cannot be used on this network.', 4)
                return
            if gateway not in iface.network:
                self.ui.message('The router must be on the same network as the IP address.', 4)
                return
            self.sys.set_ipv4(d['connection'], 'manual', str(iface), str(gateway), dns)
        else:
            self.sys.set_ipv4(d['connection'], 'auto', dns=dns)

    def rows_bluetooth(self):
        s = self.sys
        b = s.bluetooth
        if b['present'] is None:
            return [row('Looking for Bluetooth…', '', 'info')]
        if not b['present']:
            return [row('Bluetooth', 'No Bluetooth adapter found', 'info'),
                    row('Plug in a USB Bluetooth adapter to pair wireless controllers and headsets.', '', 'info')]
        rows = [row('Bluetooth', 'On' if b['powered'] else 'Off', 'toggle', s.toggle_bluetooth, on=b['powered'],
                    hold=MAJOR if b['powered'] else CHANGE, id='bluetooth.off' if b['powered'] else 'bluetooth.on')]
        if b['powered']:
            rows.append(row('Add a device', act=lambda: self.open_pair(False)))
            saved = [d for d in b['devices'] if d['saved']]
            if saved:
                rows.append(row('Your devices', '', 'header'))
            for d in saved:
                state = 'Connected' if d['connected'] else 'Not connected' if d['paired'] else 'Pairing was not finished'
                name = self.given_name(d)
                facts = [state, f"{d['battery']} %" if d['battery'] else ''] + ([d['name']] if name != d['name'] else [])
                r = row(name, ' · '.join(x for x in ([d['kind']] if name == d['name'] else []) + facts if x),
                        act=lambda mac=d['mac']: self.bluetooth_choose(mac))
                rows.append({**r, 'mac': d['mac']})
        return rows

    def keep_focus(self, change):
        """Devices come and go by themselves: the focus stays on the row that it was on."""
        page = self.stack[-1] if self.stack else None
        here = self.ui.overlay == 'sysset' and self.set_focus == 'rows' and (
            page.get('blue') if page else CATEGORIES[self.cat][0] == 'bluetooth')
        if not here:
            return change()
        name = lambda r: r.get('mac') or r['label']
        rows = self.settings_rows()
        was = name(rows[self.set_row]) if self.set_row < len(rows) else None
        change()
        rows = self.settings_rows()
        live = [i for i, r in enumerate(rows) if r['kind'] not in ('header', 'info')]
        same = [i for i in live if name(rows[i]) == was]
        self.set_row = same[0] if same else min(live, key=lambda i: abs(i - self.set_row), default=0)

    def device_joined(self, d):
        self.ui.feel('hello')
        if d['kind'] == 'Controller':  # its event device takes a moment
            GLib.timeout_add(1500, lambda: self.ui.controllers.refresh() and False)

    def pair_device(self, d, again=False):
        """Pair or connect, step by step on a page of its own."""
        blue = self.sys.blue
        blue.cancel()
        blue.begin(d['mac'], d['name'], again=again)
        self.push(d['name'], lambda: self.pairing_rows(lambda again: blue.begin(d['mac'], d['name'], again=again), self.pop),
                  leave=blue.cancel)
        self.stack[-1]['blue'] = True
        self.keep_focus(lambda: None)

    def pairing_rows(self, retry, close):
        blue = self.sys.blue
        job = blue.job
        if not job:
            return []
        words = {'done': 'Done', 'work': '', 'failed': 'Failed', 'wait': ''}
        rows = [{**row(label, words[how] or (f'{secs} s' if how == 'work' else ''), 'info'), 'step': how}
                for label, how, secs in blue.progress()]
        if job['step'] == 'done':
            c = self.ui.controllers
            mac = (job['mac'] or '').upper()
            key = next((p.key for p in c.connected if c.names().get(p.key, {}).get('address') == mac), None)
            return rows + [row('Connected', act=close, do='Done')] + (
                [row('Set up this controller', act=lambda: (close(), self.open_pad(key)))] if key else [])
        if job['step'] == 'failed':
            rows += [{**row(job['text'], '', 'info'), 'note': True}, row('Try again', act=lambda: retry(False), do='Try')]
            if not job['pairing']:
                rows.append(row('Pair again', 'Put it in pairing mode first', act=lambda: retry(True), do='Pair', hold=CHANGE,
                                id='bluetooth.pair'))
            return rows
        note = f"Type {job['code']} on it, then press Enter" if job['code'] else {
            'find': 'Keep it close and in pairing mode', 'pair': 'Keep it close', 'connect': 'Almost there'}[job['step']]
        return rows + [{**row(note, '', 'info'), 'note': True}, row('Stop pairing' if job['pairing'] else 'Stop connecting', act=close, do='Stop')]

    def rows_controllers(self):
        ui = self.ui
        c = ui.controllers
        from controller_menu import short_name
        from shell_paint import pad_status
        names = c.names()
        present = {pad.key for pad in c.connected}
        rows = []
        for pad in c.connected:
            model = short_name(names.get(pad.key, {}).get('model', pad.name))
            parts = [model if model != pad.name else '', pad_status(c.link(pad.path)),
                     'In use' if pad.path == ui.active_pad else '']
            rows.append(row(pad.name, ' · '.join(p for p in parts if p), act=lambda k=pad.key: self.open_pad(k)))
        for key, record in names.items():
            if key not in present:
                rows.append(row(record['name'], 'Not connected', act=lambda k=key: self.open_pad(k)))
        if not rows:
            rows.append(row('No controllers yet. Connect one by USB or with its wireless receiver.', '', 'info'))
        return rows + [
            row('Connect a controller', act=self.open_pair),
            row('All controllers', '', 'header'),
            self.level_row('Vibration', 'haptics', LEVELS, 'Medium'),
            self.level_row('Vibration in games', 'game_haptics', LEVELS, 'Medium'),
            row('Button help', f'{ui.profile} layout', act=self.open_guide),
            row('When a controller has too few buttons', fits.RULES[fits.rule(self.sys.prefs)], 'cycle', adjust=self.step_pad_rule,
                detail='Checked before a game starts, for every player'),
            row('Timing', 'How long to hold, wait and show', act=lambda: self.open_sub('timing'))]

    def step_pad_rule(self, d):
        rules = list(fits.RULES)
        self.sys.prefs['pad_rule'] = rules[(rules.index(fits.rule(self.sys.prefs)) + d) % len(rules)]
        self.sys.save_prefs()

    def rows_timing(self):
        """Every time that a person notices: the table in timing.py."""
        prefs = self.sys.prefs

        def change(todo, *what):
            todo(prefs, *what)
            self.sys.save_prefs()
            self.ui.feel('move')
        rows = []
        for title, part in timing.PARTS:
            rows.append(row(title, '', 'header'))
            rows += [row(label, timing.words(key), 'cycle', adjust=lambda d, key=key: change(timing.step, key, d))
                     for key, (label, _, _) in part.items()]
        if timing.now != timing.USUAL:
            rows += [row('', '', 'header'), row('Everything as usual', act=lambda: change(lambda p: p.pop('timing', None)), do='Reset',
                                                hold=CHANGE)]
        return rows

    def open_pair(self, controllers=True):
        """Connect something new. It searches as soon as it opens, and lists what it hears at once."""
        ui, s, blue = self.ui, self.sys, self.sys.blue
        c = ui.controllers
        more = []  # other devices too

        def rows():
            b = s.bluetooth
            out = [row('USB cable or wireless receiver', f'{len(c.connected)} connected', act=c.refresh, do='Check',
                       detail='Plug it in and turn the controller on'), row('Bluetooth', '', 'header')] if controllers else []
            if not b['present']:
                return out + [row('Looking for Bluetooth…' if b['present'] is None else 'No Bluetooth adapter found', '', 'info')]
            if not b['powered']:
                return out + [row('Bluetooth', 'Off', 'toggle', s.toggle_bluetooth, on=False, id='bluetooth.on')]
            if controllers:
                out.append(row('PS5 controller', act=self.open_pair_ps5))
                out.append(row('Switch controller', 'Joy-Con or Pro Controller', act=self.open_pair_switch))
            near = [d for mac in blue.found if (d := blue.get(mac)) and not d['paired']]
            others = [d for d in near if d['kind'] != 'Controller'] if controllers else []
            if controllers and not more:
                near = [d for d in near if d['kind'] == 'Controller']
            left = max(0, round(blue.until - time.monotonic()))
            out.append({**row('Searching…' if blue.searching else 'Search again', f'{left} s' if blue.searching else '',
                              act=blue.stop_search if blue.searching else blue.search, do='Stop' if blue.searching else 'Search',
                              detail='Put the device in pairing mode', id='bluetooth.search'), 'step': blue.searching and 'work',
                        'mac': 'search'})
            out.append(row('Found', '' if near else 'Nothing yet' if blue.searching else 'Nothing', 'header'))
            for d in near:
                out.append({**row(d['name'], ' · '.join(x for x in (d['kind'], signal(d['rssi'])) if x), do='Pair', hold=CHANGE,
                                  act=lambda d=d: self.pair_device(d), id='bluetooth.pair'), 'mac': d['mac']})
            if others:
                out.append({**row('Show other devices', f'{len(others)} found', 'toggle', on=bool(more), hold=NORMAL, id='bluetooth.more',
                                  act=lambda: self.keep_focus(lambda: more.clear() if more else more.append(1))), 'mac': 'more'})
            return out
        blue.load()
        self.push('Connect a controller' if controllers else 'Add a device', rows, leave=blue.stop_search)
        self.stack[-1]['blue'] = True
        if s.bluetooth['powered']:
            blue.search()

    def open_pair_ps5(self):
        """A DualSense in pairing mode, found and connected in one go."""
        if not self.ui.controllers.bluetooth_available():
            self.ui.message('No Bluetooth adapter found. Connect the controller by USB.', 4)
            return
        blue = self.sys.blue

        def begin(again=False):
            blue.cancel()
            blue.begin(name='PS5 controller', match=PS5)

        def rows():
            if blue.job:
                return self.pairing_rows(begin, self.pop)
            return [row('Turn the controller off', 'It is off when its light bar is dark', 'info'),
                    row('Hold Create and PS together', 'Until the light bar flashes quickly', 'info'),
                    row('', '', 'header'),
                    row('Find the controller', act=begin, do='Search', hold=CHANGE, id='bluetooth.pair')]
        blue.cancel()
        self.push('Pair a PS5 controller', rows, leave=blue.cancel, paint='pair', height=170)
        self.stack[-1]['blue'] = True
        self.set_row = next(i for i, r in enumerate(rows()) if r['do'])

    def open_pair_switch(self, partner=False):
        """A Joy-Con or Pro Controller in pairing mode, found and connected in one go. After a Joy-Con, the page offers its
        partner at once: two Joy-Cons become one controller by themselves."""
        if not self.ui.controllers.bluetooth_available():
            self.ui.message('No Bluetooth adapter found. Connect a Pro Controller by USB.', 4)
            return
        blue, c = self.sys.blue, self.ui.controllers
        page = {}

        def begin(again=False):
            blue.cancel()
            blue.begin(name='Switch controller', match=bluetooth.SWITCH)

        def lonely():
            """A Joy-Con that is here without its other half."""
            kinds = [nintendo.kind(p.path) for p in c.connected]
            return 'left' if 'left' in kinds and 'right' not in kinds else 'right' if 'right' in kinds and 'left' not in kinds else None

        def rows():
            if blue.job:
                out = self.pairing_rows(begin, self.pop)
                alone = lonely() if blue.job['step'] == 'done' else None
                if alone:
                    other = {'left': 'Joy-Con (R)', 'right': 'Joy-Con (L)'}[alone]
                    out[-2:-1] = [row(f'Now the {other}, if you have it', 'The two become one controller', 'info'),
                                  row(f'Find the {other}', act=begin, do='Search', hold=CHANGE, id='bluetooth.pair'),
                                  row('Use it alone', 'Held sideways, like a small controller', act=self.pop, do='Done')]
                return out
            return [row('Press the small sync button', 'On the rail of a Joy-Con, on top of a Pro Controller', 'info'),
                    row('Its green lights run back and forth', 'It is in pairing mode now, for about 30 s', 'info'),
                    row('', '', 'header'),
                    row('Find the controller', act=begin, do='Search', hold=CHANGE, id='bluetooth.pair')]
        blue.cancel()
        self.push('Pair a Switch controller', rows, leave=blue.cancel, paint='pair-switch', height=170)
        self.stack[-1]['blue'] = True
        self.set_row = next(i for i, r in enumerate(rows()) if r['do'])
        if partner:
            begin()

    def rows_switch(self, key, path):
        """A Switch controller's page: one Joy-Con, two used together, or a Pro Controller. path: None when it is not
        connected. Every choice belongs to this one controller."""
        import bitdo
        ui, c = self.ui, self.ui.controllers
        if not key:
            return []
        now = c.switch(key)
        record = c.names().get(key, {})
        kind = nintendo.kind(path) if path else nintendo.model_kind(record.get('model', ''))

        def choose(label, name, options, setter=None, current=None):
            options = list(options)
            value = now.get(name) if current is None else current
            i = options.index(value) if value in options else 0

            def step(d):
                (setter or (lambda n, v: c.set_switch(key, n, v)))(name, options[(i + d) % len(options)])
                ui.feel('move')
            return row(label, options[i], 'cycle', adjust=step)
        rows = [row('Full-screen view', act=ui.open_padview)] if path and path == ui.active_pad else []
        shell = choose('Shell colour', 'shell', nintendo.SHELLS)
        rows.append(shell)
        if kind in ('left', 'right', 'pair'):
            rows.append(row('Joy-Cons', '', 'header'))
            if kind == 'pair':
                rows += [row('Use them apart', 'Two players, each holds one sideways', act=lambda: c.split_pair(path), do='Apart',
                              hold=CHANGE) if path else row('Two Joy-Cons used as one controller', '', 'info'),
                         row('Or hold SL and SR on one of them', '', 'info')]
            elif path:
                for other in c.partners(path):
                    rows.append(row(f'Use together with {other.name}', 'One controller for one player',
                                    act=lambda o=other.path: c.join_with(path, o), do='Together', hold=CHANGE))
                if c.partners(path):
                    rows.append(row('Or hold L on one and R on the other', '', 'info'))
                else:
                    rows.append(row('Pair the other Joy-Con', 'The two become one controller', act=lambda: self.open_pair_switch(True)))
        rows.append(row('Lights', '', 'header'))
        lights = choose('Player lights', 'lights', nintendo.LIGHT_CHOICES)
        rows.append(lights)
        if kind in ('right', 'pair', 'pro'):
            rows.append(choose('Home button light', 'home', ('On', 'Off')))
        if path and not nintendo.lights_writable(nintendo.halves(path)[-1]):
            rows.append({**row('The lights need the Switch permission that comes with Omnix updates', '', 'info'), 'note': True})
        rows += [row('Sticks, motion and vibration', '', 'header'), row('Sensitivity', self.sensitivity_words(key), act=lambda: self.open_sensitivity(key)),
                 choose('Motion in games', 'motion', ('On', 'Off'))]
        if path and kind != 'retro':
            at = nintendo.calibrated(path)
            rows.append(row('Calibrate motion', time.strftime('Done on %-d %B', time.localtime(at)) if at else 'Not yet',
                            act=lambda: self.open_calibration(path)))
        options = c.options(key)
        rows.append(choose('Vibration strength', 'vibration', bitdo.STRENGTHS, lambda n, v: c.set_option(key, n, v),
                           options['vibration']))
        if path:
            rows.append(row('Test vibration', act=lambda: ui.feel.identify(path), do='Vibrate'))
        if path and any(dualsense.address(h) for h in nintendo.halves(path)):
            level, charging = nintendo.battery(path)
            rows += [row('Bluetooth', '', 'header'),
                     row('Battery', 'Not reported' if level is None else f'{level} %' + (' · Charging' if charging else ''), 'info'),
                     choose('Turn off when not used', 'idle', bitdo.IDLE, lambda n, v: c.set_option(key, n, v), options['idle']),
                     row('Turn off the controller', 'Both Joy-Cons' if kind == 'pair' else '', act=lambda: c.turn_off(path),
                         do='Turn off', hold=CHANGE)]
        rows += [row('Controller', '', 'header'), row('Button help', act=self.open_guide)]
        return rows

    calibrating = None  # {'path', 'parts': [{'half', 'name', 'motion', 'rest'}], 'step', 'progress', 'words', 'wrong', 'off'}

    def open_calibration(self, path):
        """Lay it down, let go: what its sensors say then is their own error, which is taken off from then on, in games too."""
        ui = self.ui
        names = {'left': 'Joy-Con (L)', 'right': 'Joy-Con (R)'}

        def begin():
            parts = []
            for half in nintendo.halves(path):
                motion = nintendo.motion(half)
                rest = nintendo.Rest(nintendo.kind(half), motion.scale) if motion else None
                if motion:
                    motion.rest = rest
                parts.append({'half': half, 'name': names.get(nintendo.kind(half), 'Pro Controller'), 'motion': motion, 'rest': rest})
            now.update(parts=parts, step=0, progress=0., words='', wrong=False, saved=False)

        def stop():
            for part in now['parts']:
                if part['motion']:
                    part['motion'].rest = None

        def leave():
            stop()
            if self.calibrating is now:
                self.calibrating = None

        def tick():
            if self.calibrating is not now:
                return False
            rests = [part['rest'] for part in now['parts']]
            for part in now['parts']:
                if part['motion']:
                    part['motion'].read()
            now['wrong'] = False
            if not all(rests) or any(time.monotonic() - part['motion'].seen > 2 for part in now['parts']):
                now.update(words='Nothing comes from its motion sensor', wrong=True, progress=0. if not now['saved'] else 1.)
            elif now['saved']:
                now.update(words=now['end'], progress=1.)
            elif any(rest.state == 'odd' for rest in rests):
                now.update(step=0, progress=0., words='That cannot be right. Is the table level? Choose Start again', wrong=True)
            elif all(rest.state == 'done' for rest in rests):
                stop()
                kept = [nintendo.keep_calibration(part['motion'].address, own=part['rest'].result) for part in now['parts']]
                now.update(step=2, progress=1., saved=True, end='Done. Games use it from now on' if all(kept) else 'It could not be saved')
                now['words'] = now['end']
                for part in now['parts']:
                    part['motion'].checked = 0  # at once
                    part['motion'].read()
                nintendo.face(path)
                ui.feel('hello')
            else:
                least = min(rest.progress for rest in rests)
                measuring = all(rest.state in ('measure', 'done') for rest in rests)
                now.update(step=1 if measuring else 0, progress=least if measuring else 0.,
                           words='Measuring…' if measuring else 'Waiting until it lies flat and still')
            ui.area.queue_draw()
            return True

        def status(part):
            rest = part['rest']
            if not rest:
                return 'No motion'
            if rest.state == 'done':
                return f'Its turning was off by {rest.off:.1f}° a second'
            return {'place': 'Waiting', 'measure': f'{round(rest.progress * 100)} %', 'odd': 'Not right'}[rest.state]

        def remove():
            for part in now['parts']:
                nintendo.keep_calibration(nintendo.address(part['half']), own=None)
                if part['motion']:
                    part['motion'].checked = 0
            ui.message('Calibration removed. The controller’s own values count again.', 4)
            begin()

        def rows():
            out = [row(part['name'], status(part), 'info') for part in now['parts']]
            out.append(row('Start again', act=begin, do='Start'))
            if nintendo.calibrated(path):
                out.append(row('Remove this calibration', 'Goes back to what the controller has stored', act=remove, do='Remove', hold=CHANGE))
            return out
        now = {'path': path}
        begin()
        self.calibrating = now
        self.push('Calibrate motion', rows, leave=leave, paint='calibrate', height=290)
        GLib.timeout_add(40, tick)

    def open_pad(self, key):
        """A controller's own page. The one in use opens the live controller page."""
        c = self.ui.controllers
        pad = next((p for p in c.connected if p.key == key), None)
        if pad and pad.path == self.ui.active_pad:
            self.open_hub(key)
            return
        names = c.names()

        def rows():
            record = names.get(key, {})
            live = next((p for p in c.connected if p.key == key), None)
            out = [self.name_row(key), self.color_row(key), self.owner_row(key)]
            if nintendo.model_kind(record.get('model', '')) or (live and c.is_switch(live.path)):
                out += self.rows_switch(key, live.path if live else None)
            elif not (c.is_ps5(live.path) if live else 'DualSense' in record.get('model', '')):
                out += self.rows_pad(key, live.path if live else None)
            elif live:
                out.append(row('Find it', 'Vibrates this controller', act=lambda: self.ui.feel.identify(live.path), do='Vibrate'))
                out.append(firmware_row(self, key))
            out += [row('Controller', '', 'header'), row('Model', record.get('model', ''), 'info'),
                   row('Connection', c.link(live.path)['link'] if live else 'Not connected', 'info')]
            if not live:
                out.append(row('Forget this controller', 'Removes its name and pairing', hold=CHANGE, id='controllers.forget',
                               act=lambda: (c.forget(key), self.pop()), do='Forget'))
            return out
        self.push(names.get(key, {}).get('name', 'Controller'), rows)

    def name_row(self, key):
        c = self.ui.controllers

        def done(text):
            if c.rename(key, text):
                if self.stack:
                    self.stack[-1]['title'] = c.names()[key]['name']
                if any(p.key == key and p.path == self.ui.active_pad for p in c.connected):
                    self.ui.controller_name = c.names()[key]['name']
                self.ui.message(f'Named “{c.names()[key]["name"]}”.', 3)
        current = c.names().get(key, {}).get('name', '')
        return row('Name', current, act=lambda: self.keyboard('Name this controller', current, on_done=done,
                                                               hint='Up to 40 characters'))

    def color_row(self, key):
        """The colour that shows on the button overlay when this controller presses something."""
        from padart import TAGS
        c = self.ui.controllers
        record = c.names().get(key, {})
        colors = list(TAGS)
        now = record.get('color', 'White')

        def step(d):
            record['color'] = colors[(colors.index(now) + d) % len(colors)]
            c.save_names(c.names())
        r = row('Overlay colour', now, 'cycle', adjust=step)
        r['tag'] = TAGS[now]
        r['ps5'] = 'DualSense' in record.get('model', '')
        r['switch'] = nintendo.model_kind(record.get('model', ''))
        return r

    def console_page(self, system, parent=None):
        """Control Center › Consoles › <console>, from anywhere. parent: the page that Back returns to."""
        self.go('sysset')
        self.cat = self.category('consoles')
        self.ui.controllers.refresh()
        self.open_console(system)
        self.stack[-1]['parent'] = parent
        self.set_focus = 'rows'

    # the live controller hub
    def open_hub(self, key=None):
        from gamepad import action_name
        ui = self.ui
        prefs = self.sys.prefs
        self.anim['trail'] = {'l': [], 'r': []}

        def cycle(key, names, default):
            names = list(names)
            cur = action_name(prefs.get(key, default))
            i = names.index(cur) if cur in names else names.index(default)

            def step(d):
                prefs[key] = names[(i + d) % len(names)]
                self.sys.save_prefs()
                ui.feel('select' if key == 'haptics' else 'move')
            return step

        def rows():
            named = [self.name_row(key), self.color_row(key), self.owner_row(key)] if key else []
            if ui.controllers.is_ps5(ui.active_pad):
                return named + self.rows_ps5(key, cycle)
            if ui.controllers.is_switch(ui.active_pad):
                return named + self.rows_switch(key, ui.active_pad)
            return named + [row('Full-screen view', act=ui.open_padview), *self.rows_pad(key, ui.active_pad),
                            row('Button help', act=self.open_guide)]
        if key is None:
            key = next((p.key for p in ui.controllers.connected if p.path == ui.active_pad), None)
        title = ui.controllers.names().get(key, {}).get('name') if key else None
        self.push(title or 'Your controller', rows, live='scope', paint='hub', height=300)

    def pad_stays_still(self, path):
        import bitdo
        c = self.ui.controllers
        return bitdo.stays_still(c.names().get(c.key_for(path), {}))

    def rows_pad(self, key, path):
        """What any controller but a PS5 one can be set to. All of it belongs to this one controller. path: None when it is
        not connected."""
        import bitdo
        from gamepad import PADDLE_ACTIONS
        from padart import SHELLS
        ui, c = self.ui, self.ui.controllers
        now = c.options(key)
        record = c.names().get(key, {})
        blue = bool(record.get('address'))

        def choose(label, name, options):
            options = list(options)
            i = options.index(now[name]) if now[name] in options else 0

            def step(d):
                c.set_option(key, name, options[(i + d) % len(options)])
                ui.feel('move')
            return row(label, options[i], 'cycle', adjust=step)
        if not key:
            return []
        rows = [choose('Shell colour', 'shell', SHELLS), row('Sensitivity', self.sensitivity_words(key), act=lambda: self.open_sensitivity(key)),
                row('Back buttons', '', 'header')]
        rows += [choose(side, side, PADDLE_ACTIONS) for side in ('L4', 'R4')]
        rows += [choose(side + ' in games', 'game_' + side, bitdo.GAME) for side in ('L4', 'R4')]
        still = bitdo.stays_still(record)
        rows += [row('Vibration', '', 'header'), row('Vibration strength', 'Not over Bluetooth', 'info') if still
                 else choose('Vibration strength', 'vibration', bitdo.STRENGTHS)]
        if still:
            rows.append(row('This controller cannot vibrate over Bluetooth. It can through its own wireless receiver.', '', 'info'))
        if path and not still:
            rows.append(row('Test vibration', act=lambda: ui.feel.identify(path), do='Vibrate'))
        if blue:
            rows += [row('Bluetooth', '', 'header')]
            if path:
                level = c.link(path)['battery']
                rows.append(row('Battery', 'Not reported' if level is None else f'{level} %', 'info'))
            rows.append(choose('Turn off when not used', 'idle', bitdo.IDLE))
            if path:
                rows.append(row('Turn off the controller', act=lambda: c.turn_off(path), do='Turn off', hold=CHANGE))
        return rows

    def sensitivity_words(self, key):
        import sensitivity
        now = self.ui.controllers.sensitivity(key)
        if now == {**now, **sensitivity.DEFAULTS}:
            return 'As it comes'
        curves = {now['left_curve'], now['right_curve']} - {'Default'}
        return ' · '.join(sorted(curves)) or 'Changed'

    def open_sensitivity(self, key):
        """Sticks, triggers and motion of one controller, as a DualSense Edge has them, with a live picture of both
        sticks and triggers going through them. Those only test here: the D-pad moves the menu (gamepad.TRYING)."""
        import sensitivity as S
        ui, c = self.ui, self.ui.controllers

        def rows():
            now = c.sensitivity(key)

            def choose(label, name, detail=''):
                options = S.CHOICES[name]
                i = options.index(now[name])

                def step(d):
                    c.set_sensitivity(key, name, options[(i + d) % len(options)])
                    ui.feel('move')
                return row(label, options[i], 'cycle', adjust=step, detail=detail)
            out = []
            for side, title in (('left', 'Left stick'), ('right', 'Right stick')):
                out += [row(title, '', 'header'), choose(f'{title[:-6]} curve', side + '_curve', S.ABOUT[now[side + '_curve']]),
                        choose(f'Adjust the {side} curve', side + '_adjust', 'Lower gives less on the way, higher gives more'),
                        choose(f'{title} dead zone', side + '_dead', 'How far it moves before a game notices'),
                        choose(f'{title} full at', side + '_full', 'From here on a game gets all of it')]
            out += [row('Triggers', '', 'header'), choose('L2 starts at', 'l2_start', 'A lighter press than this counts as none'),
                    choose('L2 full at', 'l2_end', 'Pressed this far counts as all the way'),
                    choose('R2 starts at', 'r2_start'), choose('R2 full at', 'r2_end')]
            path = next((p.path for p in c.connected if p.key == key), None)
            if c.is_ps5(path) or c.is_switch(path):
                out += [row('Motion', '', 'header'), choose('Motion sensitivity', 'motion', 'How far a turn of the controller turns in a game')]
            out += [row('Only in games: the menus stay as they are.', '', 'info'),
                    row('Back to the defaults', act=lambda: c.set_sensitivity(key), do='Reset', hold=CHANGE)]
            return out
        self.push('Sensitivity', rows, live='test', paint='sensitivity', height=300)
        self.stack[-1]['key'] = key

    def rows_ps5(self, key, cycle):
        """The rest of a PS5 controller's page. Everything here belongs to this one controller, except vibration and
        sounds."""
        import dualsense
        import padps
        from gamepad import PADDLE_ACTIONS, PADDLE_DEFAULTS, PS5_ACTIONS, action_name
        ui, prefs = self.ui, self.sys.prefs
        c = ui.controllers
        path = ui.active_pad
        pad = dualsense.get(path)
        now = c.ps5(key)

        def choose(label, name, options):
            options = list(options)
            i = options.index(now[name]) if now[name] in options else options.index(dualsense.DEFAULTS[name])

            def step(d):
                c.set_ps5(key, name, options[(i + d) % len(options)])
                ui.feel('move')
            return row(label, options[i], 'cycle', adjust=step)

        edge = dualsense.model(path) == 'DualSense Edge'
        mute = choose('Mute button', 'mute', PS5_ACTIONS['mute'])
        if now['mute'] == 'Microphone':
            mute['detail'] = 'Press: microphone off. Hold: all sound off too, as on a PS5'
        import bitdo
        level = c.options(key)['vibration']
        names = list(bitdo.STRENGTHS)

        def louder(d):
            c.set_option(key, 'vibration', names[(names.index(level) + d) % len(names)])
            ui.feel('move')
        strength = row('Vibration strength', level, 'cycle', adjust=louder)
        rows = [row('Full-screen view', act=ui.open_padview), firmware_row(self, key),
                choose('Shell colour', 'shell', padps.SHELLS)]
        if not pad:
            rows.append(row('Lights, triggers and touchpad', 'No permission to use them', 'info'))
        else:
            lit = choose('Light bar', 'light', dualsense.LIGHTS)
            rgb = dualsense.colour({**now, 'brightness': 'High'}, c.names().get(key, {}).get('color', 'Blue'), pad.state)
            lit['tag'], lit['ps5'] = tuple(v / 255 for v in rgb), True
            rows += [row('Lights', '', 'header'), lit, choose('Light brightness', 'brightness', dualsense.BRIGHTNESS),
                     choose('Player lights', 'players', dualsense.PLAYER_LIGHTS),
                     row('Adaptive triggers', '', 'header'),
                     choose('L2 trigger', 'l2', dualsense.TRIGGERS), choose('R2 trigger', 'r2', dualsense.TRIGGERS),
                     choose('Triggers in games', 'shake', ('As chosen', 'Shake with the game')),
                     row('Sticks and vibration', '', 'header'),
                     row('Sensitivity', self.sensitivity_words(key), act=lambda: self.open_sensitivity(key)),
                     strength,
                     row('Touchpad and buttons', '', 'header'),
                     choose('Swipe to move', 'touch', ('On', 'Off')),
                     choose('Press the touchpad', 'press', PS5_ACTIONS['press']),
                     mute]
            if edge:
                rows += [choose('Left Fn', 'fn1', PS5_ACTIONS['fn1']), choose('Right Fn', 'fn2', PS5_ACTIONS['fn2'])]
        if edge:
            rows += [row({'L4': 'Left back button', 'R4': 'Right back button'}[side], action_name(prefs.get('paddle_' + side, default)),
                         'cycle', adjust=cycle('paddle_' + side, PADDLE_ACTIONS, default))
                     for side, default in PADDLE_DEFAULTS.items()]
        if pad:
            rows.append(row('Motion and sound', '', 'header'))
        if pad:
            rows.append(choose('Motion in games', 'motion', ('On', 'Off')))
        if pad and not pad.wireless:  # Linux has no sound over Bluetooth for this controller
            rows += [choose('Play menu sounds on', 'speaker', ('TV', 'Controller')),
                     choose('Controller volume', 'volume', dualsense.VOLUMES)]
        rows += [row('Controller', '', 'header'), row('Button help', act=self.open_guide)]
        if pad and pad.wireless:
            rows += [choose('Turn off when not used', 'idle', dualsense.IDLE),
                     row('Turn off the controller', act=lambda: c.turn_off(path), do='Turn off', hold=CHANGE)]
        if pad and pad.firmware:
            rows.append(row('Firmware build date', pad.firmware, 'info'))
        return rows

    def shoulders(self):
        from gamepad import PROFILES
        return PROFILES[self.ui.profile]['shoulder'].replace(' / ', ' + ')


    def controller_systems(self):
        ui = self.ui
        c = ui.controllers
        keys = set(ui.definitions) | {k for k in ui.groups if c.backend(k)}
        keys = [k for k in keys if ui.groups.get(k, {}).get('games')]
        return sorted(keys, key=lambda k: ui.console_name(k).casefold())

    def console_status(self, system):
        c = self.ui.controllers
        slots = c.assignments.get(system, {})
        players = 'Emulator controls' if slots.get('_native') else (
            f'{len(slots)} player' + ('' if len(slots) == 1 else 's') + ' set' if slots else 'Automatic players')
        mapped = 'custom buttons' if self.ui.console_preferences.get(system, {}).get('bindings') else ''
        return players + (' · ' + mapped if mapped else '') if c.backend(system) else (mapped.capitalize() or 'Default')

    def rows_consoles(self):
        """Everything about a console is on its own page."""
        ui = self.ui
        playable = set(self.controller_systems())
        names = {ui.console_name(k) for k in playable}  # some consoles are known by two ids, like genesis and megadrive
        keys = sorted((k for k in {*ui.console_keys(), *playable} if k in playable or ui.console_name(k) not in names),
                      key=lambda k: ui.console_name(k).casefold())

        def called(k):  # two folders of one console, like megadrive and megadrivejp, are told apart by the folder
            name = ui.console_name(k)
            return f'{name} ({k})' if sum(ui.console_name(o) == name for o in keys) > 1 else name
        rows = [row('Tiles for every console', 'Pictures and details from the internet', act=self.open_console_tiles)]
        for has, title in ((True, 'With games'), (False, 'Without games')):
            some = [k for k in keys if (k in playable) is has]
            if some:
                rows.append(row(title, '', 'header'))
            rows += [row(called(k), self.console_status(k) if has else '', act=lambda k=k: self.open_console(k)) for k in some]
        return rows

    def open_console(self, system):
        ui = self.ui
        ui.controllers.system = system
        ui.controllers.refresh()
        if system in ui.definitions:
            ui.console_settings.load(system)
        self.push(ui.console_name(system), lambda: self.rows_console(system))

    def rows_console(self, system):
        ui = self.ui
        c, cs = ui.controllers, ui.console_settings
        c.system = system
        rows = [row('Tile and details', 'Picture, maker, year', act=lambda: self.console_edit(system))]
        if system in self.controller_systems():
            rows.append(self.need_row(system))
        if c.backend(system):
            rows.append(row('Players', '', 'header'))
            seats = (self.pads_for(system) or ({},))[0]
            for label, detail, value in c.choices('controller-ports'):
                if value.startswith('player-'):
                    less = seats.get(int(value[7:]), (None, ()))[1]
                    rows.append(row(label, detail + ' · Too few buttons' * bool(less), detail='It has no ' + fits.words(less).replace(' and ', ' or ')
                                    if less else '', act=lambda v=value: self.pick_player(system, int(v[7:]))))
                elif value == 'controller-order':
                    rows.append(row('Join in order', f'Each player presses {self.shoulders()} together', act=self.open_order))
                elif value == 'controller-auto':
                    rows.append(row('Use automatic order', 'Forget saved players', act=lambda: c.choose('controller-auto'), do='Use',
                                    hold=CHANGE))
        if system in ui.definitions and cs.system == system:
            rows += [row('Buttons', '', 'header'),
                     row('Button mapping', f"{len(cs.bindings)} changed" if cs.bindings else 'Default layout',
                         act=lambda: self.open_mapping(system)),
                     row('Emulator', '', 'header'),
                     row('Emulator and game folder', ui.definitions[system].emulator, act=lambda: self.open_emulator(system))]
        return rows

    def pick_player(self, system, port):
        c = self.ui.controllers
        c.system, c.port = system, port
        c.refresh()
        options = [(label, detail, value) for label, detail, value in c.choices('controller-devices')
                   if value.startswith('pad-') or value == 'controller-unassigned']
        if len(options) == 1:
            self.ui.message('No controllers found. Connect one and try again.', 4)
        self.pick(f'Player {port} · {self.ui.console_name(system)}', options, None, c.choose, id='player')

    def open_order(self):
        c = self.ui.controllers
        c.order.clear()
        c.refresh()

        def rows():
            out = []
            for port in range(1, c.limit + 1):
                pad = c.order[port - 1] if port <= len(c.order) else None
                out.append(row(f'Player {port}', pad.name if pad else (
                    f'Press {self.shoulders()} together now' if port == len(c.order) + 1 else 'Waiting'), 'info'))
            out += [row('', '', 'header'),
                    row('Save this order', f'{len(c.order)} of {c.limit} joined', act=self.save_order, do='Save', hold=CHANGE),
                    row('Start over', act=c.order.clear, do='Clear')]
            return out
        self.push('Join in order', rows, live='order')

    def save_order(self):
        c = self.ui.controllers
        if not c.order:
            self.ui.message(f'Press {self.shoulders()} together on the first controller.', 4)
            return
        c.choose('controller-order-save')
        self.pop()

    def open_mapping(self, system):
        cs = self.ui.console_settings
        if system not in self.ui.definitions:
            return
        if cs.system != system:
            cs.load(system)

        def rows():
            out = []
            held = cs.held if cs.testing else set()
            for key, label in cs.mapping().items():
                if cs.capture == key:
                    value = 'Press a button…'
                else:
                    value = cs.source_label(key)
                    if cs.bindings.get(key, key) in held or any(cs.bindings.get(p) == key for p in held & {'l4', 'r4'}):
                        value = '● ' + value
                r = row(label, value, act=lambda key=key: cs.arm(key), do='Change', hold=CHANGE)
                r['target'] = key
                r['on'] = cs.capture == key
                out.append(r)
            out += [row('', '', 'header'),
                    row('Test buttons', 'Pressing…' if cs.testing else 'See each button light up',
                        act=lambda: setattr(cs, 'testing', True), do='Test'),
                    row('Restore default buttons', act=lambda: cs.reset_bindings(), do='Restore', hold=CHANGE)]
            return out
        self.push('Button mapping', rows, live='mapping', leave=cs.stop_input)

    def game_mapping(self, system, game):
        """The button layout of one game, from its options."""
        def opener():
            self.open_console(system)
            self.open_game_mapping(system, game)
        self.go_setting(self.category('consoles'), None, opener)

    def open_game_mapping(self, system, game):
        ui = self.ui
        cs, key = ui.console_settings, title_id(system, game)
        definition = ui.definitions[system]
        backend = compatible_backend(system, game['path'], game['backend'])
        labels = control_labels(system, backend, 'core' if backend.startswith('retrodeck-core-') else definition.kind,
                                game['name'])

        def save(bindings):
            try:
                values = save_mapping(system, bindings, key)
            except OSError as error:
                ui.message(f'Could not save this layout. {error}')
                return
            ui.console_preferences[system] = values
            if cs.system == system:
                cs.values = values
            if bindings is None:
                ui.message('This game follows the console again.', 4)
            elif cs.enable_launcher_bindings(system):
                ui.message(f'Buttons saved for {game["name"]}.', 4)

        def change(target, source):
            save(assign_binding(effective_bindings(ui.console_preferences.get(system, {}), key), target, source))

        def rows():
            values = ui.console_preferences.get(system, {})
            now = effective_bindings(values, key)
            out = []
            for control, label in labels.items():
                source = now.get(control, control)
                r = row(label, 'Press a button…' if cs.capture == control else
                        host_label(source, ui.profile) if source else 'Unassigned',
                        act=lambda control=control: cs.arm(control, change), do='Change', hold=CHANGE)
                r['target'] = control
                r['clear'] = lambda control=control: change(control, None)
                r['on'] = cs.capture == control
                out.append(r)
            own = title_bindings(values, key) is not None
            return out + [row('', '', 'header'),
                          row('Follow the console', 'Drop this game’s own layout' if own else 'It does now',
                              act=lambda: save(None), do='Reset', hold=CHANGE) if own else
                          row('Follow the console', 'Yes, until you change a button', 'info')]
        self.push('Button mapping · ' + game['name'], rows, live='mapping', leave=cs.stop_input)
        self.stack[-1]['game'] = True

    def open_guide(self):
        """What every button does, in one list."""
        from gamepad import ALONE, PROFILES, SWAPPED, leave_names
        ui = self.ui
        p = PROFILES[ui.profile]
        alone = ui.profile in ALONE
        if alone:  # its buttons go by their place, which a word cannot show: drawn
            p = {name: key and f'«{key}»' for name, key in p.items()}
        south, east = (p['back'], p['accept']) if ui.profile in SWAPPED else (p['accept'], p['back'])
        both = ' and '.join(f'«{key}»' if alone else key for key in leave_names(ui.profile))
        twin = lambda name: ''.join(' / ' + side for side in self.twins(name))
        parts = [('', [('Select', p['accept']), ('Back', p['back']), ('Options', p['view'] + twin('Options')),
                       ('Quick Menu', p['more'] + twin('Quick Menu')), ('Apps', p['guide'] + twin('Apps')), ('Home', 'Hold ' + p['guide']),
                       ('Another game or console', p['shoulder']), ('A page up or down', p['page']), ('Leave the game', 'Hold ' + both)]),
                 ('While typing', [('Delete', p['alt']), ('Space', p['consoles']), ('Done', p['more']), ('Move the cursor', p['page']),
                                   ('Choose a word', p['shoulder'])]),
                 ('Hold ' + p['guide'] + ' and press', [('Quick Menu', south), ('Mute', east), ('Volume', '▲ / ▼'),
                                                        ('Screenshot', p['alt']), ('Performance overlay', p['consoles'])]),
                 ('In desktop programs', [('Pointer', 'Left stick (press to drag)'), ('Scroll', 'Right stick'),
                                          ('Click / right click', p['accept'] + ' / left trigger'),
                                          ('Leave', p['guide'] + ', or hold ' + both)])]
        if alone:  # one stick, no page buttons
            parts = [(title, [(a, b) for a, b in pairs if a not in ('A page up or down', 'Move the cursor', 'Scroll')])
                     for title, pairs in parts]
            parts[-1] = (parts[-1][0], [('Pointer', 'Stick (press to drag)'), ('Click', p['accept']), *parts[-1][1][-1:]])
        elif not ui.controllers.is_ps5(ui.active_pad):
            parts.append(('Back buttons', [('Set up L4 / R4', 'Back button + both sticks + − (L4) or + (R4), then Mapping')]))
        rows = [row('Detected', f'{ui.controller_name} · {ui.profile} layout', 'info')]
        for title, pairs in parts:
            rows += [row(title.translate({171: None, 187: None}), '', 'header')] + [row(a, b, 'info') for a, b in pairs]
        self.push('Button help', lambda: rows)

    def open_folder(self, start):
        from pathlib import Path as _P
        self.folder = {'path': _P(start), 'children': [], 'loading': True, 'token': 0}
        self.read_folder(start)
        self.push('Choose the ROM folder', self.rows_folder)

    def read_folder(self, path):
        import os
        from pathlib import Path as _P
        f = self.folder
        f['path'] = _P(path)
        f['token'] += 1
        f['children'] = []
        f['loading'] = True
        token = f['token']

        def work():
            try:
                with os.scandir(path) as entries:
                    found = sorted((e.name for e in entries if not e.name.startswith('.') and e.is_dir()),
                                   key=str.casefold)
                error = ''
            except OSError as e:
                found, error = [], f'Could not read this folder. {e.strerror or e}'
            GLib.idle_add(done, found, error)

        def done(found, error):
            if f['token'] == token:
                f['children'], f['loading'] = found, False
                if error:
                    self.ui.message(error, 4)
                self.ui.area.queue_draw()
            return False
        threading.Thread(target=work, name='folder-read', daemon=True).start()

    def rows_folder(self):
        f = self.folder
        cs = self.ui.console_settings
        here = f['path']
        rows = [row(str(here), 'Reading…' if f['loading'] else f"{len(f['children'])} folders", 'header'),
                row('Use this folder', act=lambda: (cs.change_folder(str(here)), self.pop()), do='Use', hold=MAJOR),
                row('Up one level', str(here.parent), act=lambda: self.read_folder(str(here.parent))),
                row('Home folder', act=lambda: self.read_folder(str(Path.home()))),
                row('Network shares', '/var/mnt', act=lambda: self.read_folder('/var/mnt')),
                row('USB drives', '/run/media', act=lambda: self.read_folder('/run/media'))]
        if f['children']:
            rows.append(row('Folders', '', 'header'))
        for name in f['children'][:300]:
            rows.append(row(name, '', act=lambda name=name: self.read_folder(str(here/name))))
        return rows

    # Screens of their own once, pages of Settings now: name -> (category, row to land on, page to open).
    PLACES = {'game-cards': ('library', 'Which consoles', None),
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

    def transfers_label(self):
        ui = self.ui
        running = sum(not j.done for j in ui.transfers.jobs.values()) + bool(ui.card_downloads.job and not ui.card_downloads.job.done)
        return f'{running} running' if running else 'Nothing running'

    def rows_library(self):
        ui = self.ui
        rows = [row('Refresh the library', 'Working…' if ui.working else 'Scan for new games',
                    act=ui.look_for_games, do='Scan')]
        from gamepad import PROFILES
        g = ui.guide
        rows += [row('In a game', '', 'header'),
                 row('Guide', 'On' if g.on else 'Off', 'toggle', act=g.switch, on=g.on,
                     detail=f"New: {PROFILES[ui.profile]['guide']} in a game opens a panel at the right instead of Apps")]
        return rows + self.card_rows()

    def card_rows(self):
        """Downloading descriptions and artwork. The rows keep their places while a download runs."""
        ui = self.ui
        job = ui.card_downloads.job
        busy = job and not job.done
        scope = ui.card_console()
        scopes = [None, *(k for k in ui.keys if k in PLATFORMS)]  # what to download: no setting, so no hold

        def step_scope(by):
            ui.card_scope = scopes[(scopes.index(scope) + by) % len(scopes)] or 'all'

        def step_filter(by):
            ui.card_update = not ui.card_update

        kind = 'info' if busy else 'cycle'
        rows = [row('Game cards', 'Descriptions and artwork', 'header'),
                row('Which consoles', job.name if busy else ui.console_name(scope) if scope else 'All consoles', kind,
                    adjust=step_scope, hold=0)]
        if busy and job.key:  # one game's card, started from its own page
            rows[-1] = row('Game', job.name, 'info')
        rows.append(row('Cards to update', 'All cards' if ui.card_update else 'Missing info or cover art', kind,
                        adjust=step_filter, hold=0))
        on = self.sys.prefs.get('steam_cards', True) is True

        def switch_steam():
            self.sys.prefs['steam_cards'] = not on
            self.sys.save_prefs()

        rows.append(row('Also look on Steam', 'On' if on else 'Off', 'toggle', act=switch_steam, on=on,
                        detail='For newer consoles, when LaunchBox has no game or cover. Sends the title to Steam.'))
        if busy:
            return rows + [row('Downloading', job.status, 'meter', on=job.at / max(1, job.total)),
                           row('Cancel the download', 'Cancelling…' if job.stop.is_set() else 'Keeps finished cards',
                               act=job.stop.set, do='Cancel')]
        return rows + [row('Download game cards', job.status if job else 'From LaunchBox and Steam' if on else 'From LaunchBox',
                           act=ui.download_cards, do='Download')]

    def rows_downloads(self):
        ui = self.ui
        rows = []
        if ui.working:
            rows.append(row('Library refresh', 'Looking for games…', 'info'))
        job = ui.card_downloads.job
        if job and not job.done:
            rows += [row('Game cards · ' + job.name, job.status, 'meter', on=job.at / max(1, job.total)),
                     row('Cancel the game cards', 'Keeps finished cards', act=job.stop.set, do='Cancel')]
        elif job:
            rows.append(row('Game cards · ' + job.name, job.status, act=lambda: self.open_place('game-cards')))
        for job in reversed(list(ui.transfers.jobs.values())):
            name = job.game['name']
            if job.done:
                rows.append(row(name, job.label(), act=lambda job=job: ui.open_properties(job.system, job.game,
                                                                                         parent='activity')))
                continue
            _, amount, total = job.progress
            rows.append(row(name, job.label(), 'meter', on=amount / total if total else 0))
            if job.action not in ('clear', 'remove'):
                rows.append(row('Cancel ' + name, 'Keeps the original', act=job.stop.set, do='Cancel'))
        return rows or [row('Nothing is downloading or installing.', '', 'info')]

    def open_cached(self):
        self.ui.storage.reload()
        self.push('Installed games', self.rows_cached)

    def rows_cached(self):
        ui = self.ui
        games = ui.disk_rows()
        ui.disk_marked &= {g['key'] for g in games}
        if not games:
            return [row('Games you install from the network share appear here.', '', 'info')]
        sorts = list(DISK_SORTS)

        def step(d):
            ui.disk_sort = sorts[(sorts.index(ui.disk_sort) + d) % len(sorts)]
        used = sum(g['bytes'] for g in games)
        rows = [row('Sort by', DISK_SORTS[ui.disk_sort], 'cycle', adjust=step, hold=0)]
        marked = [g for g in games if g['key'] in ui.disk_marked]
        if marked:
            rows.append(row(f'Uninstall {len(marked)} selected', human_size(sum(g['bytes'] for g in marked)), do='Uninstall',
                            act=lambda: ui.remove_from_disk([g['key'] for g in marked]), hold=CHANGE))
        rows.append(row(f'{len(games)} game' + ('' if len(games) == 1 else 's'), human_size(used), 'header'))
        for g in games:
            r = row(g['name'], ' · '.join(filter(None, (g['console'], g['kind'] if g['stored'] == 'Archive' else '', human_size(g['bytes'])))),
                    act=lambda g=g: self.open_cached_game(g))
            r['mark'] = g['key'] in ui.disk_marked
            r['toggle'] = lambda g=g: ui.disk_marked.symmetric_difference_update({g['key']})
            if marked:  # selecting several: A goes on with it
                r['act'], r['do'] = r['toggle'], 'Unselect' if r['mark'] else 'Select'
            rows.append(r)
        return rows

    def open_cached_game(self, g):
        ui = self.ui

        def then(act):
            return lambda: (act(), self.pop())

        def rows():
            out = []
            if g['system']:
                out.append(row('Play', 'Installed', act=lambda: ui.request_play(g['system'], g['game']), do='Play'))
            out.append(row('Uninstall', 'The original stays on the network share', do='Uninstall', hold=CHANGE,
                           act=then(lambda: ui.remove_from_disk([g['key']]))))
            if g['system']:
                out.append(row('Game options', act=lambda: ui.open_properties(g['system'], g['game'],
                                                                              parent='local-disk')))
            return out + [row('', '', 'header'), row('Console', g['console'], 'info'),
                          row('Size', human_size(g['bytes']), 'info'), row('Last played', g['played'] or '—', 'info')]
        self.push(g['name'], rows)

    def rows_tools(self):
        """The few desktop programs that do what nothing here does. All OS settings has the rest."""
        tools = self.ui.os_controls.useful()
        return [row('These open a desktop window', '', 'header')] + [
            row(name, detail, act=lambda key=key: self.open_panel(key), do='Open', hold=MAJOR) for key, (name, detail, _) in tools]

    def open_emulator(self, system):
        ui = self.ui
        ui.controllers.system = system
        if system in ui.definitions:
            ui.console_settings.load(system)
        self.push(ui.console_name(system) + ' · Emulator', lambda: self.rows_emulator(system))

    def rows_emulator(self, system):
        ui = self.ui
        c, cs = ui.controllers, ui.console_settings
        rows = []
        if c.backend(system) and not c.assignments.get(system, {}).get('_native'):
            rows.append(row('Use the emulator’s own controls', 'Skip Omnix players', do='Use', hold=MAJOR,
                            act=lambda: (setattr(c, 'system', system), c.choose('controller-native'))))
        if system in ui.definitions and cs.system == system:
            routes = cs.routes()
            if len(routes) > 1:
                rows.append(row('Emulator to configure', cs.emulator[1], 'cycle', hold=0,
                                adjust=lambda d: setattr(cs, 'route', (cs.route + d) % len(routes))))
            for key, (title, choices) in cs.options().items():
                value = cs.option_value(key)

                def step(d, key=key, n=len(choices)):
                    for _ in range(1 if d > 0 else n - 1):
                        cs.cycle_option(key)
                rows.append(row(title, dict(choices).get(value, choices[0][1]), 'cycle' if len(choices) > 1 else 'info', adjust=step, hold=MAJOR))
            rows += [row('Games folder', '', 'header'),
                     row('ROM folder', cs.location, act=lambda: self.open_folder(cs.location)),
                     row('Type a folder path', act=lambda: self.keyboard('ROM folder', cs.location, hold=MAJOR, words=Folders(self.redraw_later),
                                                                         on_done=cs.change_folder)),
                     row('Use the default folder', str(cs.definition.folder), act=lambda: cs.change_folder(None),
                         do='Use', hold=MAJOR)]
        return rows or [row('This console has no emulator settings.', '', 'info')]

    def rows_storage(self):
        ui, s = self.ui, self.sys
        st = s.storage
        rows = []
        rows.append(row('Network drives', self.drives_label(), act=lambda: self.open_sub('drives')))
        rows.append(row('Downloads', self.transfers_label(), act=lambda: self.open_sub('downloads')))
        rows.append(row('Installed games', ui.disk_summary(), act=self.open_cached))
        if self.saves is None:
            label = 'Looking for saves…'
        else:
            label = f"{len(self.saves)} save{'' if len(self.saves) == 1 else 's'} · {human_size(sum(x['size'] for x in self.saves))}"
        rows.append(row('Save data', label, act=lambda: self.go('saves')))
        count, size = save_data.total_backups()
        rows.append(row('Back up every save now', f'{count} backups · {human_size(size)}' if count else
                        'Backups go to the Saves folder', act=self.back_up_all, do='Back up', id='saves.backup'))
        return rows

    def rows_performance(self):
        p = self.profiles
        picked = profiles.IDS[self.profile_col]
        strip = row('Profile', '', 'profiles', act=lambda: p.select(picked), do='Use',
                    hold=0 if picked == p.current else CHANGE, id='profile.' + picked)
        modes = list(profiles.MATCH)
        if p.error:
            now = 'Could not be set'
        elif p.actual:
            now = f'{p.actual[0]}–{p.actual[1]} MHz · Processor {profiles.CPU.get(p.actual[2], p.actual[2]).lower()}'
        else:
            now = 'Reading…'

        def step(d):
            self.sys.prefs['profile_match'] = modes[(modes.index(p.match) + d) % len(modes)]
            self.sys.save_prefs()

        def rule(d):
            rules = list(memory.RULES)
            self.sys.prefs['memory_rule'] = rules[(rules.index(memory.rule(self.sys.prefs)) + d) % len(rules)]
            self.sys.save_prefs()
        rows = [row('Performance profile', '', 'header'), strip, row('Graphics now', now, 'info'), *self.units_row(),
                row('When a game needs another profile', profiles.MATCH[p.match], 'cycle', adjust=step,
                    detail='What its console needs is set under Consoles'),
                row('When a game needs more memory than is free', memory.RULES[memory.rule(self.sys.prefs)], 'cycle', adjust=rule,
                    detail='Omnix learns what each game takes while you play'),
                row('Customize', '', 'header')]
        for name in profiles.IDS:
            rows.append(row(profiles.NAMES[name], p.summary(name) + (' · Changed' if p.changed(name) and name != 'custom'
                                                                      else ''), act=lambda name=name: self.open_profile(name)))
        return rows + [row('Overlay and frame rate', '', 'header')] + self.perf_rows() + [row('These apply to games started from Omnix. While a game runs with the '
                                       'overlay on, changes apply right away.', '', 'info')]

    def open_profile(self, name):
        p = self.profiles

        def cycle(label, key, options, shown):
            value = p.values(name)[key]
            at = options.index(value) if value in options else 0
            return row(label, shown(value), 'cycle',
                       adjust=lambda d: p.edit(name, key, options[(at + d) % len(options)]))

        def rows():
            v = p.values(name)
            mhz = lambda value: f'{value} MHz'
            speeds = [x for x in profiles.SPEEDS if p.floor <= x <= p.ceiling]
            return [cycle('Fastest graphics speed', 'max', speeds, mhz),
                    cycle('Slowest speed in a game', 'min', [x for x in speeds if x <= v['max']], mhz),
                    cycle('Graphics speed up', 'ramp', list(profiles.RAMP), lambda x: profiles.RAMP[x][0]),
                    *([{**cycle('Graphics units in a game', 'units', list(units.CHOICES), lambda x: f'{x} of 40'),
                        'detail': 'Fewer is much slower and only a little cooler. Counts from the next game you start in Omnix'}] if p.has_units() else []),
                    cycle('Processor in a game', 'cpu', list(profiles.CPU), profiles.CPU.get),
                    row('', '', 'header'),
                    row('Use this profile', 'In use' if p.current == name else '', 'info') if p.current == name else
                    row('Use this profile', act=lambda: p.select(name), do='Use', hold=CHANGE, id='profile.' + name),
                    row('Restore the original values', act=lambda: p.reset(name), do='Restore', hold=CHANGE)
                    if p.changed(name) else row('Original values', 'Not changed', 'info'),
                    row(profiles.ABOUT[name] + '. The heat protection stays on with every setting here, and '
                        f'{p.ceiling} MHz is the fastest speed this console was tested at.', '', 'info')]
        self.push(profiles.NAMES[name] + ' profile', rows)

    def need_row(self, system):
        """The performance profile that a console's games want."""
        p, ids = self.profiles, profiles.IDS[:3]

        def step(d):
            self.sys.prefs.setdefault('profile_needs', {})[system] = ids[(ids.index(p.needed(system)) + d) % 3]
            self.sys.save_prefs()
        return row('Performance profile', profiles.NAMES[p.needed(system)], 'cycle', adjust=step)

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
            options.append(('Put both Joy-Cons together', 'One controller with every button', 'join'))
        if wrong and singles and kind == 'pair':
            options.append(('Use the Joy-Cons apart', 'One for each player', 'split'))
        if automatic and fitting:
            options.append((f'Play with {fitting[0].name}', 'It becomes Player 1', 'other'))
        elif not automatic:
            if first != 1:
                options.append((f'Play without {pad.name}', '', 'other'))
            options.append(('Choose the players', '', 'players'))
        home = ('Go back', '', 'back')
        options = (options or [home]) + [('Check again', 'After you have connected another controller', 'again')] + (
            [('Start anyway', 'The game may not accept it' if wrong else 'What is missing cannot be pressed', 'run')] if rule == 'ask' else []) + ([home] if options else [])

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
        self.pick(f'{pad.name} does not fit this game' if wrong else f'{pad.name} has too few buttons', id='controller for a game', options=options,
                  current=None, done=answer, detail=('This game is played with one Joy-Con for each player.' if singles else
                  'This game cannot be played with this kind of controller.' if wrong else
                  f'{console} games also need {fits.words(less)}.') + (f' It is set as Player {first}.' if not automatic else ''))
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
        self.pick('Not enough memory for this game', id='memory for a game', options=[
            ('Go back', '', 'back'), ('Start anyway', 'It may close by itself', 'run') if rule == 'ask' else
            ('Check again', 'After you have closed something else', 'again')], current=None,
            done=lambda v: go(v == 'run') if v != 'back' else None,
            detail=f'It needs about {gb(need)} of free memory, and {gb(free)} is free.' + (
                f' {gb(graphics)} is set aside for graphics in the BIOS. 512 MB there leaves the most for games.' if graphics > 1 else ' You can change this rule under Performance.' if rule == 'stop' else ''))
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
        self.pick(f'This game fits the {name} profile', id='profile for a game', options=[
            (f'Change to {name} and play', '', 'change'), ('Run anyway', f'Stay on {now}', 'run'),
            ('Always change by itself', 'Do not ask again', 'auto')], current=None, done=answer, secs={'change': CHANGE, 'auto': CHANGE},
            detail=f'{now} may be too slow for {console}.' if p.too_slow(need) else
            f'{now} uses more power than {console} needs.')
        return True

    def rows_time(self):
        s, t = self.sys, self.sys.time
        rows = [row('Time zone', t.get('zone', '…'), act=self.pick_region),
                row('Set the time automatically', 'On' if t.get('ntp') else 'Off', 'toggle',
                    act=lambda: s.set_ntp(not t.get('ntp')), on=t.get('ntp'))]
        if t.get('ntp'):
            rows.append(row('Date and time', 'Synced with internet time' if t.get('synced') else 'Waiting for internet time',
                            'info'))
            rows.append(row('Sync now', act=s.sync_time, do='Sync'))
        else:
            rows.append(row('Date and time', self.clock('%a %b %-d %Y  %H:%M'), act=self.open_timeedit))
        return rows

    def rows_personalize(self):
        th = self.theme
        rows = [row('Theme', th['name'], act=self.pick_theme)]
        rows.append(row('Colours', f'{len(COLOR_FIELDS)} colours', act=lambda: self.open_sub('colours')))
        fonts = self.available_fonts()
        rows.append(row('Font', th['font'], act=lambda: self.pick('Font', [(f, '', f) for f in fonts], th['font'],
                                                                  lambda v: self.theme.set('font', v))))

        def stepper(key, values, labels):
            cur = th[key]
            i = values.index(cur) if cur in values else 0
            return lambda d: self.theme.set(key, values[(i + d) % len(values)])
        sizes = [.85, .9, .95, 1.0, 1.05, 1.1, 1.15, 1.2, 1.25]
        rows.append(row('Text size', f"{round(th['text_scale'] * 100)} %", 'cycle',
                        adjust=stepper('text_scale', sizes, None)))
        radii = [0, .25, .5, .75, 1.0, 1.25, 1.5, 2.0]
        rows.append(row('Corner roundness', f"{round(th['radius'] * 100)} %", 'cycle', adjust=stepper('radius', radii, None)))
        rows.append(row('Cover size', th['cover_size'].capitalize(), 'cycle',
                        adjust=stepper('cover_size', list(COVER_SIZES), None)))
        rows.append(row('Home background art', HERO[th['hero']], 'cycle', adjust=stepper('hero', list(HERO), None)))
        rows.append(row('Start on', STARTS[th['start']], 'cycle', adjust=stepper('start', list(STARTS), None)))
        rows.append(row('Clock format', '24-hour' if th['clock24'] else '12-hour', 'cycle',
                        adjust=lambda d: self.theme.set('clock24', not th['clock24'])))
        rows.append(row('Button hints', 'On' if th['hints'] else 'Off', 'toggle',
                        act=lambda: self.theme.set('hints', not th['hints']), on=th['hints']))
        rows.append(row('Animations', 'On' if th['animations'] else 'Off', 'toggle',
                        act=lambda: self.theme.set('animations', not th['animations']), on=th['animations']))
        shown = sum(map(bool, th['shelves'].values()))
        rows.append(row('Home ribbons', f"{shown} of {len(th['shelves'])} shown", act=lambda: self.open_sub('shelves')))
        rows.append(row('Saved themes', f'{len(th.saved())} saved' if th.saved() else 'None', act=lambda: self.open_sub('themes')))
        rows.append(row('Reset to the default look', STANDARD, act=lambda: self.apply_theme(preset=STANDARD), do='Reset', hold=MAJOR))
        return rows

    def rows_colours(self):
        return [row(label, '', 'swatch', act=lambda key=key, label=label: self.open_color(key, label), on=self.theme[key])
                for key, label in COLOR_FIELDS]

    def rows_shelves(self):
        rows = []
        for shelf in self.theme.shelf_order():
            rows.append(row(SHELF_TITLES.get(shelf, shelf), 'Hidden' if not self.theme['shelves'].get(shelf, True) else
                            'Shown' if shelf != PINNED or self.pinned() else 'None added yet',
                            act=lambda shelf=shelf: self.push(SHELF_TITLES.get(shelf, shelf), lambda: self.rows_shelf(shelf))))
        return rows

    def rows_shelf(self, shelf):
        """One row of Home: whether it shows, and its place."""
        order, on = self.theme.shelf_order(), self.theme['shelves'].get(shelf, True)
        at = order.index(shelf)

        def flip():
            self.theme.set('shelves', {**self.theme['shelves'], shelf: not on})
            self.home_cache = None

        def move(step):
            if self.theme.move_shelf(shelf, step):
                self.stack[-1]['back_row'] = at + step  # Back returns to this row, where it is now
                self.home_cache = None
        show = row('Show on Home', 'On' if on else 'Off', 'toggle', act=flip, on=on)
        if not at:
            return [show, row('Its carousel is always the first thing on Home.', '', 'info')]
        return [show,
                row('Move up', f'Place {at + 1} of {len(order)}', act=lambda: move(-1), do='Move'),
                row('Move down', f'Place {at + 1} of {len(order)}', act=lambda: move(1), do='Move')]

    def rows_themes(self):
        th = self.theme
        rows = [row('Save as a new theme', 'Keep these settings under a name', act=self.save_theme_as)]
        if th.custom():
            rows.append(row(f'Update “{th["name"]}”', 'Save changes to this theme', act=self.update_theme, do='Save', hold=CHANGE))
            rows.append(row(f'Delete “{th["name"]}”', 'Remove it from your saved themes', act=self.delete_theme_now, do='Delete', hold=MAJOR))
        return rows

    UNITS_LOST = '24 of 40 graphics units run until its driver is built.'

    def power(self, what, sure=False):
        """Sleep, restart or shut down; first a warning when the start after it costs graphics units."""
        ui = self.ui
        if what != 'suspend' and ui.running and not sure:
            word = 'Restart' if what == 'reboot' else 'Shut down'
            return self.pick(f"{ui.running['game']['name']} is still open", [('Cancel', '', None), (word + ' anyway', '', what)], '',
                             lambda v: v and self.power(v, True), detail='Progress that the game has not saved is lost', secs='normal',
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
            self.pick(f"The next start uses Linux {units.short(u['next'])}", [('Cancel', '', None), (
                'Restart anyway' if what == 'reboot' else 'Shut down anyway', '', what)], '', lambda v: v and ui.power_now(v),
                detail=self.UNITS_LOST, secs='normal', id='units lost')
        self.sys.load_updates(go)
        GLib.timeout_add_seconds(4, lambda: go() and False)  # never wait longer than this for rpm-ostree

    def install_updates(self):
        """An update usually brings a newer Linux, and the 40-unit driver fits exactly one."""
        if not units.wanted():
            return self.sys.install_updates()
        self.pick('Update the system?', [('Cancel', '', None), ('Update anyway', '', 'go')], '', lambda v: v and self.sys.install_updates(),
                  detail='With a newer Linux, ' + self.UNITS_LOST, secs='normal', id='update units')

    def units_row(self):
        """For the BC-250 with all 40 units switched on: whether they really run."""
        u = self.sys.update['units']
        if not u:
            return []
        use = self.profiles.values(self.profiles.current)['units']
        game = self.ui.running and self.ui.running.get('units')
        now = f"This game uses {game} of 40" + (f', the next one {use}' if use != game else '') if game else f'Games use {use} of 40'
        rows = [row('Graphics units', now if u['on'] else f"24 of 40 · No driver for Linux {units.short(u['kernel'])}", 'info')]
        if u['next']:
            rows.append(row('After a restart', f"Linux {units.short(u['next'])} · " + ('24 of 40 graphics units' if u['lost'] else
                                                                                           '40 of 40 graphics units'), 'info'))
        return rows

    def rows_power(self):
        ui = self.ui
        g = self.guard
        times = {g.seconds(BUTTONS['power.' + name]) for name in POWER_ACTIONS}
        big = lambda icon, col, r: {**r, 'big': (icon, col)}  # side by side, as large buttons
        return [big('moon', (.48, .46, .95, 1), row('Sleep', act=lambda: self.power('suspend'), do='Sleep', hold=MAJOR, id='power.sleep')),
                big('refresh', (.98, .62, .16, 1), row('Restart', act=lambda: self.power('reboot'), do='Restart', hold=MAJOR, id='power.restart')),
                big('power', (.95, .31, .30, 1), row('Shut down', act=lambda: self.power('poweroff'), do='Shut down', hold=MAJOR, id='power.shutdown')),
                big('desktop', (.25, .52, .96, 1), row('Switch to desktop', 'KDE Plasma desktop', act=ui.desktop, do='Switch', hold=MAJOR, id='power.desktop')),
                row('Power button hold time', guard.span(times.pop()) if len(times) == 1 else 'Different for each',
                    act=lambda: self.open_group('Apps and power'),
                    detail='For Sleep, Restart and Shut down, here and in Apps')]

    # ----- security: levels, buttons and the PIN -----
    def rows_security(self):
        me = self.people.me
        kind = {'pin': 'PIN', 'sequence': 'Button sequence', None: 'None'}
        rows = [row('Administrator lock', '', 'header')] + [
            row(p['name'], kind[self.people.lock(p['id']).kind], act=lambda p=p: self.choose_lock(p), id='people.admin.lock')
            for p in ([me] if me['admin'] else []) + [p for p in self.people.admins() if p is not me]]
        return rows + self.rows_buttons()

    def rows_buttons(self):
        g = self.guard
        rows = [row('Security Levels', '', 'header')]
        for key, level in g.levels.items():
            r = row(level['name'], 'Hold ' + guard.span(level['secs']) if level['secs'] else 'No delay', detail=level['about'],
                    act=lambda key=key: self.open_level(key))
            r['dot'] = g.color(key)
            rows.append(r)
        rows.append(row('New Security Level', 'Your own name, description, time and colours', do='Add', hold=CHANGE, act=lambda: self.keyboard(
            'Name of the new Security Level', '', on_done=self.add_level)))

        def step(d):
            names = list(guard.HALOS)
            g.halos = names[(names.index(g.halos) + d) % len(names)]
            g.save()
        rows += [row('Coloured halos', guard.HALOS[g.halos], 'cycle', adjust=step), row('Buttons', '', 'header'),
                 row('Tip: press Options on any button in Apps, the Quick Menu or the Control Center to open its controls.', '', 'info')]
        for group, buttons in self.all_buttons().items():
            changed = sum(b[0] in g.buttons for b in buttons)
            rows.append(row(group, f'{len(buttons)} buttons' + (f' · {changed} changed' if changed else ''),
                            act=lambda group=group: self.open_group(group)))
        if g.buttons:
            rows += [row('Maintenance', '', 'header'), row('Buttons you changed', str(len(g.buttons)), act=lambda: self.open_group(None)),
                     row('Restore every button', 'Back to its own level and time', do='Restore', hold=CHANGE,
                         act=lambda: self.change_guard(lambda n: n.buttons.clear(), 'Every button is back to its default.'))]
        return rows

    def all_buttons(self):
        """{group: [button]}: every button that can be listed. Others are reached with + on the button itself."""
        g = self.guard
        if time.monotonic() - self.button_cache[0] > 60 or not self.button_cache[1]:
            groups = {name: list(buttons) for name, buttons in BUTTON_GROUPS.items()}
            seen = set(BUTTONS)
            groups['Games'] += [(i, SHEET_NAMES[i], CHANGE if i in SHEET_CHANGES else NORMAL) for i in SHEET_NAMES]
            for key, label in CATEGORIES:
                found = []
                if key != 'security':
                    try:
                        found = [self.row_button(r, key, title) for title, page in ((None, key), *SUBPAGES.get(key, ()))
                                 if page != 'downloads' for r in getattr(self, 'rows_' + page)() if r['kind'] in ('toggle', 'choice', 'slider', 'cycle') or r['kind'] == 'action' and r['do']]
                    except (KeyError, TypeError, ValueError, OSError, AttributeError) as error:
                        print('Buttons of a page could not be listed:', key, error)
                found = [b for b in dict.fromkeys([*found, *LATER.get(key, ())]) if b[0] not in seen]
                seen.update(b[0] for b in found)
                if found:
                    groups[label] = groups.get(label, []) + found
            self.button_cache = (time.monotonic(), groups)
        groups = self.button_cache[1]
        listed = {b[0] for buttons in groups.values() for b in buttons}
        other = [(i, b['name'], b['default']) for i, b in g.buttons.items() if i not in listed]
        return {**groups, 'Other': other} if other else groups

    def open_group(self, group):
        """The buttons of a group; None: the ones that were changed."""
        g = self.guard

        def rows():
            groups = self.all_buttons()
            buttons = groups.get(group, []) if group else [b for x in groups.values() for b in x if b[0] in g.buttons]
            out = []
            for b in buttons:
                level = g.level(b)
                r = row(b[1], g.levels[level]['name'] + ' · ' + guard.span(g.seconds(b)) + (' · Changed' if b[0] in g.buttons else ''),
                        act=lambda b=b: self.open_button(b))
                r['dot'] = g.color(level)
                out.append(r)
            return out or [row('No buttons changed.', '', 'info')]
        self.push(group or 'Buttons you changed', rows)

    def open_options(self, b):
        """The Options button on a button: what else can be done with it, and its own controls."""
        page, r = self.ui.overlay, self.focused_row() if self.ui.overlay == 'sysset' else None
        items = self.menu_items() if page == 'center' else []
        more, name = [], 'button options'
        if items and items[min(self.ui.cursor, len(items) - 1)][1] == 'app':
            more, name = [('Move this icon', '', 'move', self.start_moving)], 'icon'
        elif r and self.live() == 'mapping' and r.get('target'):
            more, name = [('Clear this button', '', 'clear', r.get('clear') or (
                lambda: self.ui.console_settings.change_binding(r['target'], None)))], 'mapping'
        elif r and r.get('toggle'):
            more, name = [('Unselect' if r['mark'] else 'Select', 'To remove several at once', 'mark', r['toggle'])], 'select'
        if not more:
            return self.open_button(b)
        if self.mini:
            return self.pick(b[1], [o[:3] for o in more], None, lambda v: more[0][3](), secs={'clear': CHANGE}, id=name)
        go = {value: act for _, _, value, act in more} | {'button': lambda: self.open_button(b)}
        self.pick(b[1], [o[:3] for o in more] + [('Button controls', 'Its Security Level and hold time', 'button')], None, lambda v: go[v](),
                  secs={'move': CHANGE, 'clear': CHANGE}, id=name)

    def twins(self, name):
        """The back buttons that do the same as the button called `name`, on the controller in use."""
        from gamepad import PADDLE_DEFAULTS
        c = self.ui.controllers
        path = self.ui.active_pad or next((pad.path for pad in c.connected), None)
        if not c.has_back_buttons(path):
            return []
        now = c.options(c.key_for(path))
        return [side for side in PADDLE_DEFAULTS if now[side] == name]

    def open_button(self, b):
        """One button's own controls."""
        g = self.guard
        page, ui = self.ui.overlay, self.ui
        back = None
        if page == 'pick':
            page = self.pick_parent
        if page == 'sysset':  # on top of the page it is on, so that Back leads there
            ui.overlay = 'sysset'
        else:
            back = {'center': lambda: ui.menu('center'), 'quick': self.open_quick}.get(page)
            self.go('sysset')
            self.cat = self.category('security')
            self.load_category()

        def set_level(level):
            own = g.buttons.get(b[0]) or {}
            self.change_guard(lambda n: n.set_button(b, level, own.get('secs')), f"{b[1]}: {g.levels[level]['name']}")

        def set_secs(secs):
            own = g.buttons.get(b[0]) or {}
            self.change_guard(lambda n: n.set_button(b, own.get('level'), None if secs == 'level' else secs), b[1] + ' changed.')

        def rows():
            own, level = g.buttons.get(b[0]) or {}, g.level(b)
            own_secs = own.get('secs')
            usual = g.seconds((b[0], b[1], b[2])) if own_secs is None else None
            choices = [('Follow the level', '', 'level')] + [(guard.span(x), '', x) for x in guard.steps(level)]
            r = row('Security Level', g.levels[level]['name'], act=lambda: self.pick(
                'Security Level', [(v['name'], guard.span(v['secs']), k) for k, v in g.levels.items()], level, set_level,
                detail=b[1], id='guard.level'), id='guard.open level')
            r['dot'] = g.color(level)
            return [r, row('Hold time', guard.span(own_secs) if usual is None else f'{guard.span(usual)} · Follows the level',
                           act=lambda: self.pick('Hold time', choices, 'level' if own_secs is None else own_secs,
                                                                  set_secs, detail=b[1], id='guard.time'), id='guard.open time'),
                    row('Restore the default', g.levels[b[2]]['name'], do='Restore', hold=CHANGE, id='guard.restore',
                        act=lambda: self.change_guard(lambda n: n.set_button(b), b[1] + ' is back to its default.'))
                    if own else row('Default', g.levels[b[2]]['name'] + ' · In use', 'info')]
        self.push(b[1], rows)
        self.stack[-1]['return'] = back

    def open_level(self, key):
        g = self.guard

        def edit(field, value):
            self.change_guard(lambda n: n.levels[key].update({field: value}), '')

        def rename(text):
            if text.strip():
                edit('name', text.strip()[:guard.NAME])
                self.stack[-1]['title'] = g.levels[key]['name']

        def reset():
            self.change_guard(lambda n: n.reset_level(key), 'Back to the default.')
            self.stack[-1]['title'] = g.levels[key]['name']

        def delete():
            self.pop()
            self.change_guard(lambda n: n.delete_level(key), 'Level deleted. Its buttons are back to their defaults.')

        def rows():
            level = g.levels.get(key)
            if not level:
                return []
            groups = self.all_buttons()
            every = [b for x in groups.values() for b in x]
            out = [row('Name', level['name'], act=lambda: self.keyboard('Name of the Security Level', level['name'], on_done=rename)),
                   row('Description', level['about'] or 'None', act=lambda: self.keyboard(
                       'Description of the Security Level', level['about'], hint='Leave empty for none',
                       on_done=lambda t: edit('about', ' '.join(t.split())[:guard.ABOUT])))]
            colour = row('Halo colour', level['color'], act=lambda: self.pick(
                'Halo colour', [(c, '', c) for c in guard.COLORS], level['color'], lambda c: edit('color', c)))
            colour['dot'] = g.color(key)
            same = 'Same as the halo'
            chaser = row('Chaser colour', level['chaser'] or same, detail='The line that runs around a button while it is held',
                         act=lambda: self.pick('Chaser colour', [(same, '', None)] + [(c, '', c) for c in guard.COLORS],
                                               level['chaser'], lambda c: edit('chaser', c)))
            chaser['dot'] = g.chaser(key)
            out += [row('Hold time', guard.span(level['secs']), act=lambda: self.pick(
                        'Hold time', [(guard.span(x), '', x) for x in guard.steps(key)], level['secs'],
                        lambda x: edit('secs', x), detail=level['name'], id='level time')), colour, chaser,
                    row('Choose the buttons on this level', f'{sum(g.level(b) == key for b in every)} now',
                        act=lambda: self.open_assign(key))]
            if key == 'critical':
                out.append(row('Less than 2 seconds, or moving a button to another level, needs an administrator’s PIN or button sequence.',
                               '', 'info'))
            if key in guard.BUILT_IN:
                out.append(row('Reset to default', 'Name, description, time and colours', do='Reset', hold=CHANGE, act=reset)
                           if level != guard.BUILT_IN[key] else row('Reset to default', 'Nothing changed', 'info'))
            else:
                out.append(row('Delete this Security Level', 'Its buttons go back to their defaults', do='Delete', hold=CHANGE,
                               act=delete))
            return out
        self.push(g.levels[key]['name'], rows)

    def open_assign(self, key):
        """Every button, with the ones on this level marked; choosing one puts it on the level or takes it off."""
        g = self.guard

        def toggle(b):
            own = g.buttons.get(b[0]) or {}
            if g.level(b) == key and b[2] == key:
                return self.ui.message('This is its own level. Open the button to choose another one.', 4)
            level = None if g.level(b) == key else key
            self.change_guard(lambda n: n.set_button(b, level, own.get('secs') if level else None), '')

        def rows():
            out = []
            for group, buttons in self.all_buttons().items():
                out.append(row(group, '', 'header'))
                for b in buttons:
                    r = row(b[1], '', 'toggle', act=lambda b=b: toggle(b), on=g.level(b) == key,
                            detail='Now ' + g.levels[g.level(b)]['name'])
                    r['dot'] = g.color(g.level(b))
                    out.append(r)
            return out
        self.push(g.levels[key]['name'] + ' · Buttons', rows)

    def add_level(self, name):
        if name.strip():
            made = []
            self.guard.apply(lambda n: made.append(n.add_level(name.strip()[:guard.NAME])))
            self.open_level(made[0])

    def category(self, key):
        return next(i for i, c in enumerate(CATEGORIES) if c[0] == key)

    def change_guard(self, change, done):
        """Make a change to the levels or buttons; one that weakens a Critical button needs an administrator's lock."""
        def apply():
            self.guard.apply(change)
            if done:
                self.ui.message(done, 3)
        if self.guard.preview(change)[1]:
            self.prove_admin('Change the Security Level', apply)
        else:
            apply()

    def rows_updates(self):
        ui, s = self.ui, self.sys
        u = s.update
        rows = self.rows_omnix_updates(row, MAJOR) + [row('Bazzite, the system under Omnix', '', 'header')]
        rows += [row('Installed version', u['version'] or '…', 'info')]
        if u['staged']:
            rows.append(row('Ready to install', f"{u['staged']} · Restart to finish", 'info'))
            rows.append(row('Restart now', act=lambda: self.power('reboot'), do='Restart', hold=MAJOR, id='power.restart'))
        rows.append(row('Check for updates', u['check'] or ('Checking…' if 'update-check' in s.busy else ''),
                        act=s.check_updates, do='Check'))
        rows.append(row('Update everything now', 'Updating…' if u['running'] else 'System, apps and drivers',
                        act=self.install_updates, do='Update', hold=MAJOR, id='updates.install'))
        return rows

    def rows_system(self):
        name = self.sys.hostname()
        rows = [row('System name', name, act=lambda: self.keyboard('System name', name, on_done=self.sys.set_hostname,
                                                                   hint='Letters, numbers and hyphens'))]
        u = self.sys.update
        return rows + [row('Updates', f"{u['staged']} is ready" if u['staged'] else self.update_words()[0] if self.news else u['version'], act=lambda: self.open_sub('updates')),
                       row('Date & time', self.clock('%a %b %-d  %H:%M'), act=lambda: self.open_sub('time')),
                       row('Linux notifications', 'On' if self.sys.prefs.get('linux_notices') else 'Off', 'toggle', self.sys.toggle_notices,
                           on=bool(self.sys.prefs.get('linux_notices')), detail='Pop-ups from the desktop and its programs'),
                       row('Desktop tools', 'Terminal, disks, firewall and more', act=lambda: self.open_sub('tools')),
                       row('About Omnix', f'OMNIX {brand.MODEL}', act=self.open_about)]

    def open_about(self):
        def rows():
            return [row('Model', f'OMNIX {brand.MODEL}', 'info'), row('System name', self.sys.hostname(), 'info')] + [
                row(a, b, 'info') for a, b in self.sys.info] + [
                row('Built on', 'Bazzite and Fedora Linux, by Universal Blue and the Fedora Project', 'info')]
        self.push('About Omnix', rows, paint='about', height=190)

    def network_choose(self, net):
        s = self.sys
        ssid = net['ssid']
        if net['active']:
            self.pick(ssid, [('Disconnect', '', 'off'), ('Forget this network', '', 'forget')], None,
                      lambda v: s.disconnect_wifi() if v == 'off' else s.forget_wifi(ssid), id='wi fi network')
        elif ssid in s.network['saved']:
            self.pick(ssid, [('Connect', '', 'on'), ('Forget this network', '', 'forget')], None,
                      lambda v: s.connect_wifi(ssid) if v == 'on' else s.forget_wifi(ssid), id='wi fi network')
        elif net['secure']:
            self.keyboard('Password for ' + ssid, '', on_done=lambda text: s.connect_wifi(ssid, text), secret=True,
                          hint='The password is used only to join this network.')
        else:
            s.connect_wifi(ssid)

    def bluetooth_choose(self, mac):
        blue = self.sys.blue
        d = blue.get(mac)
        if not d:
            return
        first = [('Disconnect', '', 'off')] if d['connected'] else [('Connect', '', 'on')] if d['paired'] else [('Pair', '', 'on')]

        def chosen(what):
            if what == 'off':
                blue.disconnect(mac)
            elif what == 'remove':
                blue.remove(mac)
            else:
                self.pair_device(d, what == 'again')
        self.pick(self.given_name(d), first + ([('Pair again', '', 'again')] if d['paired'] and not d['connected'] else []) +
                  [('Remove this device', '', 'remove')], None, chosen, id='bluetooth device')

    def settings_action(self, action):
        self.seek = None
        if self.overview:
            return self.overview_action(action)
        if self.set_focus == 'cats':
            if action == 'up' and self.cat == 0:
                self.open_overview()
                self.set_focus = 'cats'
            elif action in ('up', 'down'):
                self.cat = max(0, min(len(CATEGORIES) - 1, self.cat + (1 if action == 'down' else -1)))
                self.set_row = 0
                self.load_category()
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
            self.go_setting(self.category('storage'), 'Save data')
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
        options = [('Back up now', 'Keep a copy in the Saves folder', 'backup')]
        if count:
            options.append(('Restore a backup', f'{count} backup' + ('' if count == 1 else 's'), 'restore'))
        options.append(('Delete this save', 'A backup is kept first', 'delete'))
        shown = self.save_rows()
        if len(shown) > 1:
            options.append(('Back up all shown', f'{len(shown)} saves', 'all'))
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
            self.pick('Restore which backup?', [(f.name.removesuffix('.tar.gz'), human_size(f.stat().st_size), str(f))
                                                for f in files], None,
                      lambda path: self.pick('Replace the current save?',
                                             [('Keep the current save', '', 'no'),
                                              ('Restore this backup', 'The current save is backed up first', 'yes')],
                                             None, lambda v: v == 'yes' and self.save_job(
                                                 lambda: save_data.restore(save, path), f'Restored {save["name"]}.',
                                                 rescan=True), hold={'yes'}))
        elif choice == 'delete':
            self.pick(f'Delete {save["name"]}?', [('Keep it', '', 'no'),
                                                  ('Delete', 'A backup is kept in the Saves folder', 'yes')], None,
                      lambda v: v == 'yes' and self.save_job(lambda: save_data.delete(save),
                                                             f'Deleted {save["name"]}. A backup was kept.',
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
            self.ui.message('No saves found yet.', 3)
            return

        def job():
            for s in rows:
                save_data.back_up(s)
        self.save_job(job, f'Backed up {len(rows)} save' + ('' if len(rows) == 1 else 's') + ' to the Saves folder.')

    # ----- themes -----
    def available_fonts(self):
        if not hasattr(self, '_fonts'):
            try:
                from gi.repository import PangoCairo
                have = {f.get_name() for f in PangoCairo.FontMap.get_default().list_families()}
            except Exception:
                have = set()
            extra = sorted(f for f in have if f not in FONTS and not f.startswith(('Noto Sans ', 'Noto Serif ')))[:40]
            self._fonts = [f for f in FONTS if f in have or not have] + extra
        return self._fonts

    def pick_theme(self):
        options = [(name, '', 'preset:' + name) for name in PRESETS]
        options += [(name, 'Saved', 'file:' + str(path)) for name, path in self.theme.saved()]
        current = next((o[2] for o in options if o[0] == self.theme['name']), None)
        self.pick('Theme', options, current, lambda v: self.apply_theme(**({'preset': v[7:]} if v.startswith('preset:')
                                                                           else {'path': v[5:]})))
        self.picker['colors'] = {o[2]: preset(o[0]) if o[2].startswith('preset:') else load_theme(o[2][5:]) for o in options}

    def apply_theme(self, preset=None, path=None):
        if preset:
            self.theme.apply_preset(preset)
        elif path:
            self.theme.apply_file(path)
        self.data_changed()
        self.ui.message('Theme: ' + self.theme['name'], 3)

    def save_theme_as(self):
        self.keyboard('Name this theme', '' if not self.theme.custom() else self.theme['name'],
                      on_done=lambda text: text.strip() and self.ui.message(
                          'Saved theme “' + self.theme.save_as(text) + '”.', 3))

    def update_theme(self):
        name = self.theme.update_saved()
        if name:
            self.ui.message(f'Updated “{name}”.', 3)

    def delete_theme_now(self):
        name = self.theme['name']
        self.theme.delete_saved(name)
        self.theme.set('name', name + ' (unsaved)')
        self.ui.message(f'Deleted “{name}”.', 3)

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
        self.pick('Time zone · region', [(r, '', r) for r in regions], current.split('/')[0],
                  lambda region: self.pick_zone(region, zones), secs=0)

    def pick_zone(self, region, zones):
        if region == 'UTC':
            self.sys.set_timezone('UTC')
            return
        cities = [z for z in zones if z.startswith(region + '/')]
        self.pick('Time zone · ' + region, [(z.split('/', 1)[1].replace('_', ' '), '', z) for z in cities],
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
        label = {'restart': 'Restart game', 'close': 'Close game'}[name]

        def done(choice):
            if choice and ui.running is run:  # not a game that came up meanwhile
                (ui.restart_game if name == 'restart' else ui.close_game)()
        self.pick(f"{label[:-5]} {run['game'].get('name', 'the game')}?", [('Cancel', '', False), (label, '', True)], False, done,
                  'Progress you have not saved is lost.', secs=NORMAL, id='end.' + name)
        self.picker['current'] = None  # no check mark: nothing is set here

    def pick_action(self, action):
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
