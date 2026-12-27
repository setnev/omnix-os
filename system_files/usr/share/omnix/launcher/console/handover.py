"""An update of the launcher without closing it (inflight.py): this version stops moving but stays on the screen, the new one
loads behind it, takes over where this one was, and only then this one goes. If the new one fails, this one goes on.

Without inflight's keeper nothing here does anything."""
import os
import time
from pathlib import Path

from gi.repository import Gio, GLib

import inflight
from storage import title_id

FORMAT = 1
NAME = 'net.omnix.Console'
BUS = ('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus')
SHOWN = Path(os.environ.get('XDG_RUNTIME_DIR') or '/tmp') / 'omnix-shown'  # cover.py waits for it
CHECKING = {'omnix-status', 'omnix-check', 'omnix-good'}  # work that may be cut off
PAGES = ('home', 'favorites', 'consoles', 'collections', 'library', 'details', 'sysset', 'saves', 'finder')
PICTURES = 2.0  # seconds the first page may wait for its pictures before it is shown without


class Handover:
    def __init__(self, ui):
        self.ui, self.frozen, self.state = ui, False, {}
        self.news = []  # titles of the updates that the next version brings
        self.plain = False  # the news is a sentence, not a title
        self.coming = False
        self.link = inflight.Program()
        if self.link.sock:
            state, files = self.link.resume()
            inflight.close(files.values())
            if state and state.get('format') != FORMAT:
                raise SystemExit('The version before this one saved its place in a way this one does not know.')
            self.state, self.coming = state, bool(state)

    # ----- the version that goes -----
    def busy(self):
        """Why now is not the moment, or '' when nothing would be lost."""
        ui, sh = self.ui, self.ui.shell
        entry = sh.stack[-1] if sh.stack else None
        return next((why for why, yes in (
            ('a game or another program is open', ui.running or ui.external or ui.hud_on or ui.splash.now),
            ('a controller is being updated', sh.firmware_busy),
            ('something is downloading or installing', ui.active_transfers() or ui.console_downloads.busy()),
            ('a controller is being connected', sh.linking or sh.sys.blue.working()),
            ('somebody is signing in', sh.signin or sh.lock),
            ('a setting is being changed', sh.set_adjust or entry and (entry['live'] or entry['leave'])),
            ('a change is still being made', sh.sys.busy - CHECKING),
            ('a button is held', ui.hold or ui.typing),
            ('a question or a menu is open', ui.overlay not in PAGES or sh.mini or ui.fav_moving)) if yes), '')

    def watch(self):
        """Once the window is there."""
        if self.link.sock:
            GLib.io_add_watch(self.link.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP, self.heard)

    def heard(self, *_):
        word = self.link.word()
        if word == 'freeze':
            why = self.busy()
            if why:
                self.link.refuse(why)
            else:
                self.ui.remember()
                state = self.save()
                self.frozen = True
                self.name('ReleaseName', '(s)', NAME)  # or the new one would only wake this one up and end
                self.link.lend(state)
        elif word == 'go on':
            self.frozen = False
            self.name('RequestName', '(su)', NAME, 4)
            self.ui.scan()
        elif word == 'leave':
            self.ui.quit()
        return self.link.sock is not None  # None: the keeper is gone, and this version goes on by itself

    def name(self, method, kind, *values):
        bus = self.ui.get_dbus_connection()
        if bus:
            try:
                bus.call_sync(*BUS, method, GLib.Variant(kind, values), None, Gio.DBusCallFlags.NONE, 2000, None)
            except GLib.Error as error:
                print('Handover:', error.message, flush=True)

    def save(self):
        ui, sh = self.ui, self.ui.shell
        rows = sh.library_rows() if ui.overlay == 'library' else []
        return {
            'format': FORMAT, 'news': self.news, 'plain': self.plain, 'person': sh.people.current, 'page': ui.overlay, 'under': sh.page,
            'shelf': sh.shelf, 'cols': list(sh.cols.items()), 'query': vars(sh.query), 'collecting': sh.collecting,
            'library': {'game': title_id(*rows[sh.lib_cursor]) if sh.lib_cursor < len(rows) else None, 'at': sh.lib_cursor,
                        'focus': sh.lib_focus, 'parent': sh.lib_parent},
            'collection': sh.coll_cursor, 'console': sh.con_key, 'favorite': ui.fav_cursor, 'saves': sh.saves_cursor,
            'game': [sh.subject[0], sh.subject[1]['path'], sh.details_parent, sh.detail_button] if sh.subject else None,
            'settings': {'category': self.categories()[sh.cat], 'overview': sh.overview, 'focus': sh.set_focus,
                         'row': sh.stack[0]['back_row'] if sh.stack else sh.set_row, 'at': sh.over_at},
            'search': [sh.finder['entry'].text, sh.finder['entry'].caret, sh.finder['entry'].cursor] if ui.overlay == 'finder' else None,
            'top': [sh.top_on, sh.top], 'cards': [ui.card_scope, ui.card_update]}

    @staticmethod
    def categories():
        from shell import CATEGORIES
        return [c[0] for c in CATEGORIES]

    # ----- the version that comes -----
    def same_person(self):
        """Whoever is using it stays signed in, but only the same person."""
        return bool(self.state) and self.state.get('person') == self.ui.shell.people.current

    def restore(self):
        """Back to the place; whatever does not fit any more is left at its beginning."""
        state, self.state = self.state, {}
        if not state:
            return
        try:
            self.place(state)
        except Exception as error:  # a page that changed is no reason to fail
            print('Handover: opened Home instead:', repr(error), flush=True)
            self.ui.shell.go('home')
        self.said(state)

    def said(self, state):
        news = state.get('news') or []
        if news:
            what = news[0] if len(news) == 1 else f'{len(news)} updates'
            self.ui.message(f'{what}.' if state.get('plain') else f'Updated: {what}', 8)

    def place(self, s):
        ui, sh = self.ui, self.ui.shell
        ui.card_scope, ui.card_update = s['cards']
        sh.shelf, sh.cols = s['shelf'], dict(s['cols'])
        sh.coll_cursor, ui.fav_cursor, sh.con_key = s['collection'], s['favorite'], s['console']
        for name in vars(sh.query):
            if name in s['query']:
                setattr(sh.query, name, s['query'][name])
        page = s['page']
        if s['game'] and (page == 'details' or s['under'] == 'details'):
            system, path, parent, button = s['game']
            game = ui.game_index.get((system, path))
            if game:
                sh.open_details(system, game, parent)
                sh.detail_button = min(button, len(sh.detail_buttons()) - 1)
            else:
                sh.go('home')
        elif s['under'] == 'library' or page == 'library':
            sh.collecting = s['collecting'] if ui.collections.get(s['collecting']) else None
            sh.go('library')
            sh.lib_cache, lib = None, s['library']
            rows = sh.library_rows()
            sh.lib_cursor = next((i for i, r in enumerate(rows) if title_id(*r) == lib['game']), min(lib['at'], max(0, len(rows) - 1)))
            sh.lib_focus, sh.lib_parent = lib['focus'], lib['parent']
        elif page == 'sysset' or s['under'] == 'sysset':
            put = s['settings']
            sh.go('sysset')
            if not put['overview'] and put['category'] in self.categories():
                sh.cat = sh.category(put['category'])
                sh.load_category()
                sh.overview, sh.set_focus, sh.set_row = False, put['focus'], put['row']
            else:
                sh.over_at = put['at']
        else:
            sh.go(s['under'])
            sh.saves_cursor = s['saves']
        if page == 'finder':
            text, caret, key = s['search']
            sh.open_finder()
            entry = sh.finder['entry']
            entry.edit(text, min(caret, len(text)))
            entry.cursor = min(key, sum(map(len, entry.rows())) - 1)
        sh.top_on, sh.top = s['top']

    def before(self):
        """The window is about to open: over the old one it stays invisible until its page is drawn."""
        if self.coming:
            self.ui.window.realize()
            self.ui.window.get_window().set_opacity(.01)  # GTK's own would cut off its drawing, and at 0 KWin stops it

    def shown(self):
        """When the first page is on the screen, this version can take over, and the page "Updating" can go."""
        ui, since = self.ui, time.monotonic()

        def ready():
            try:
                SHOWN.write_text(str(os.getpid()))
            except OSError as error:
                print('Handover:', error, flush=True)
            self.link.ready()
            if self.coming:  # the old window goes now: the keys belong to this one
                for wait in (300, 1500):
                    GLib.timeout_add(wait, lambda: not (ui.external or ui.running) and ui.window.present() and False)

        def fills():
            window = ui.window.get_window()
            box = window.get_display().get_monitor_at_window(window).get_geometry()
            return ui.main_area.get_allocated_width() >= box.width and ui.main_area.get_allocated_height() >= box.height

        def painted(clock, ident):
            clock.disconnect(ident[0])
            if self.coming:
                ui.window.get_window().set_opacity(1)
                ui.area.queue_draw()
            GLib.timeout_add(80, lambda: ready() and False)

        def look():
            if (ui.screen.pending or not fills()) and time.monotonic() - since < PICTURES:
                return True
            ui.area.queue_draw()
            GLib.timeout_add(150, draw)  # what is drawn while the window still grows is cut off
            return False

        def draw():
            clock, ident = ui.window.get_frame_clock(), []
            ident.append(clock.connect('after-paint', lambda c: painted(c, ident)))
            ui.area.queue_draw()
            return False
        GLib.timeout_add(30, look)
