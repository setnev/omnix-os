"""The page menu: what the Options button (−, Share, Select) opens on a page of the launcher, as a small panel over it.

It shows rows of the Control Center (the same buttons, holds and pages within pages), but the page stays where it is:
Back closes the panel. Also the groups of games people make themselves, and how a game that is not installed starts.
Pages of Shell."""
from library_prefs import MODE_ORDER, MODES, RISK
from shell_data import ALL, SHOW, SORT, genres
from storage import title_id

NORMAL, MAJOR = 'normal', 'critical'  # security levels (guard.py)
PINNED = 'Collections'  # the row of Home with the collections that were added to it


def short(text, room=34):
    return text if len(text) <= room else text[:room - 1].rstrip() + '…'


class PageMenus:
    mini = None      # the page a page menu is open over
    collecting = None  # the collection that games are being chosen for, in the Library

    # ----- the panel -----
    def open_mini(self, title, rows, category='personalize', **page):
        """category: whose rules hold for who may change what (people_pages.needs_admin)."""
        parent = self.ui.overlay
        self.start_mini(parent, category)
        self.push(title, rows, **page)

    def start_mini(self, parent, category):
        self.clear_stack()
        self.cat = self.category(category)
        self.set_row, self.mini = 0, parent
        self.ui.overlay = 'sysset'
        self.ui.area.queue_draw()

    def close_mini(self):
        """Back to the page under the menu."""
        if self.mini:
            parent, self.mini = self.mini, None
            self.clear_stack()
            self.set_adjust = False
            self.ui.overlay = parent
            self.ui.area.queue_draw()

    def closing(self, act):
        """For a row that ends the menu: the page is back before `act` runs."""
        return lambda: (self.close_mini(), act())

    def open_page_menu(self):
        """What the Options button does on a page."""
        page = self.ui.overlay
        menu = {'home': self.home_menu, 'favorites': self.favorites_menu, 'library': self.library_menu,
                'collections': self.collections_menu, 'consoles': lambda: self.console_menu(self.con_key)}.get(page)
        if menu:
            menu()

    # ----- rows that several menus have -----
    def favorite_line(self, system, game):
        from shell import row
        ui = self.ui
        on = ui.favorites.has(system, game)

        def flip():
            added = ui.favorites.toggle(system, game)
            self.data_changed()
            ui.message(game['name'] + (' added to favorites.' if added else ' removed from favorites.'), 3)
        return row('Remove from Favorites' if on else 'Add to Favorites', act=self.closing(flip), do='Remove' if on else 'Add',
                   id='page.favorite')

    def hide_line(self, system, game):
        from shell import row
        hidden = self.ui.collections.is_hidden(system, game)
        return row('Unhide Title' if hidden else 'Hide Title', act=self.closing(lambda: self.hide_title(system, game)),
                   do='Unhide' if hidden else 'Hide', id='page.hide')

    def hide_title(self, system, game):
        hidden = self.ui.collections.hide(system, game)
        self.data_changed()
        self.lib_keep = None  # the next one takes its place in the list
        self.ui.message(game['name'] + (' hidden. Library › Show › Hidden lists it.' if hidden else ' is no longer hidden.'), 4)

    def collect_line(self, system, game):
        from shell import row
        return row('Collections', self.collected(system, game), act=lambda: self.open_collect(system, game), id='page.collect')

    def info_line(self, system, game):
        from shell import row

        def go():
            self.ui.property_game = (system, game)
            self.ui.menu('card-details')
        return row('Game info', act=self.closing(go), id='page.info')

    def rules_line(self, system, game):
        from shell import row
        return row('Parental controls', self.ratings.label(title_id(system, game)), id='sheet.parental',
                   act=lambda: self.push('Parental controls', self.title_rules(system, game)))

    def options_line(self, system, game, parent):
        from shell import row
        return row('Game options', 'Install, buttons, more', id='page.options',
                   act=self.closing(lambda: self.ui.open_properties(system, game, parent=parent)))

    def ribbons_line(self):
        from shell import row
        return row('Home ribbons', 'Order, shown or hidden', act=self.open_ribbons, id='page.ribbons')

    def open_ribbons(self):
        rows = self.shelves()
        title = rows[self.shelf][0] if rows else None
        self.push('Home ribbons', self.rows_shelves)
        order = self.theme.shelf_order()
        self.set_row = order.index(title) if title in order else 0

    # ----- Home -----
    def home_menu(self):
        from shell import row
        item = self.focused_home()
        game = item[1:] if item and item[0] == 'game' else None

        def rows():
            out = []
            if game:
                key = title_id(*game)
                if self.ui.favorites.recent(key):
                    out.append(row('Remove from Recently Played', do='Remove', id='sheet.forget-recent',
                                   act=self.closing(lambda: self.forget_recent(*game))))
                out.append(self.favorite_line(*game))
            elif item and item[0] == 'console':
                out.append(row('Console settings', 'Players, buttons, emulator', id='page.console',
                               act=self.closing(lambda: self.console_menu(item[1]))))
            elif item and item[0] == 'collection':
                out.append(self.pin_line(item[1]))
            out.append(self.ribbons_line())
            if game:
                out += [self.info_line(*game), self.rules_line(*game), self.hide_line(*game)]
            return out
        self.open_mini(self.item_name(item) if item else 'Home', rows)

    def item_name(self, item):
        if item[0] == 'game':
            return item[2].get('name', '')
        return self.ui.console_name(item[1]) if item[0] == 'console' else self.collection_name(item[1])

    def forget_recent(self, system, game):
        self.ui.favorites.forget_recent(title_id(system, game))
        self.data_changed()
        self.ui.message(game['name'] + ' removed from Recently Played.', 3)

    # ----- Favorites -----
    def favorites_menu(self):
        from library_prefs import LAYOUTS, SORTS
        from shell import row
        ui = self.ui
        items = ui.favorite_items()
        chosen = items[min(ui.fav_cursor, len(items) - 1)] if items else None

        def rows():
            fav = ui.favorites
            out = [self.favorite_line(*chosen)] if chosen else []
            if chosen:
                def move():
                    if fav.sort != 'manual':  # from the order they are in now
                        fav.arrange(ui.favorite_items())
                    ui.fav_moving = True
                out.append(row('Move in the list', '' if fav.sort == 'manual' else 'Starts your own order', act=self.closing(move), id='page.move'))
            out += [row('Sort by', SORTS[fav.sort], act=lambda: ui.choose_favorites('sort'), id='page.sort'),
                    row('Layout', LAYOUTS[fav.layout], act=lambda: ui.choose_favorites('layout'), id='page.layout')]
            if chosen:
                out += [self.collect_line(*chosen), self.options_line(*chosen, 'favorites'), self.info_line(*chosen), self.rules_line(*chosen)]
            return out
        self.open_mini(chosen[1].get('name', '') if chosen else 'Favorites', rows)

    # ----- Consoles -----
    def console_menu(self, key):
        """The same page as Control Center › Consoles has for it."""
        if key:
            self.start_mini(self.ui.overlay, 'consoles')
            self.open_console(key)

    # ----- Library -----
    def library_menu(self):
        from shell import row
        found = self.library_rows()
        game = found[self.lib_cursor] if found and self.lib_focus == 'grid' else None

        def rows():
            q = self.query
            out = [row('Search', q.text or 'Everything', act=self.closing(self.search), id='page.search'),
                   row('Show', SHOW[q.show], act=lambda: self.filter_choose('show'), id='page.show'),
                   row('Genre', q.genre or 'Any', act=lambda: self.filter_choose('genre'), id='page.genre'),
                   row('Sort by', SORT[q.sort], act=lambda: self.filter_choose('sort'), id='page.sort')]
            if q.active():
                out.append(row('Clear filters', '', act=self.closing(self.clear_filters), do='Clear', id='page.clear'))
            out.append(row('Scan for new games', 'Scanning…' if self.ui.working else '', act=self.closing(self.ui.look_for_games), do='Scan', id='page.scan'))
            if game:
                out += [row(short(game[1].get('name', '')), '', 'header'), self.collect_line(*game), self.favorite_line(*game),
                        self.hide_line(*game)]
            return out
        self.open_mini('Library', rows)

    def clear_filters(self):
        self.query.clear()
        self.lib_cache = self.lib_keep = None
        self.lib_cursor = 0

    def filter_choose(self, name):
        q = self.query
        if name == 'show':
            title, options = 'Show', [(SHOW[k], '', k) for k in SHOW]
        elif name == 'genre':
            title = 'Genre'
            options = [('Any genre', '', None)] + [(g, '', g) for g in genres(self.catalog, self.ui.groups, q.console)]
        else:
            title, options = 'Sort by', [(SORT[k], '', k) for k in SORT]
        self.pick(title, options, getattr(q, name), lambda v: self.set_query(**{name: v}), secs=NORMAL)

    # ----- Collections -----
    def collections_menu(self):
        from shell import row
        ui = self.ui
        items = self.collections()
        name = items[min(self.coll_cursor, len(items) - 1)][0]
        own = ui.collections.get(name)

        def rows():
            out = [self.pin_line(name)] if name != 'new' else []
            if own:
                out = [row('Choose games', f"{len(own['games']):,} in it", act=self.closing(lambda: self.choose_games(name)), id='page.games'), *out,
                       row('Rename', own['name'], act=self.closing(lambda: self.name_collection(name)), id='page.rename'),
                       row('Delete this collection', 'Games stay', do='Delete', hold=MAJOR, id='page.delete',
                           act=self.closing(lambda: self.delete_collection(name)))]
            out.append(row('New collection', act=self.closing(self.new_collection), do='Create', id='page.new'))
            return out + [self.ribbons_line()]
        self.open_mini(self.collection_name(name) if name != 'new' else 'Collections', rows)

    def collection_name(self, name):
        return next((title for key, title, *_ in self.collections() if key == name), PINNED)

    def pin_line(self, name):
        from shell import row
        on = name in self.ui.collections.pinned

        def flip():
            self.ui.collections.pin(name, not on)
            if not on and not self.theme['shelves'].get(PINNED, True):  # adding one shows the row again
                self.theme.set('shelves', {**self.theme['shelves'], PINNED: True})
            self.data_changed()
            self.ui.message(self.collection_name(name) + (' removed from Home.' if on else ' added to Home.'), 3)
        return row('Remove from Home' if on else 'Add to Home', '' if on else 'In the Collections ribbon', act=self.closing(flip),
                   do='Remove' if on else 'Add', id='page.pin')

    def new_collection(self, then=None):
        """then(id): what follows once it has a name; otherwise its games are chosen."""
        def done(text):
            if not (text := ' '.join(text.split())):
                return
            made = self.ui.collections.add(text)
            self.data_changed()
            if then:
                return then(made)
            self.coll_cursor = next(i for i, c in enumerate(self.collections()) if c[0] == made)
            self.choose_games(made)
        self.keyboard('Name the collection', '', on_done=done, hint='For example: Friday night', hold=NORMAL)

    def name_collection(self, name):
        def done(text):
            if text := ' '.join(text.split()):
                self.ui.collections.rename(name, text)
                self.data_changed()
        self.keyboard('Rename the collection', self.ui.collections.get(name)['name'], on_done=done, hold=NORMAL)

    def delete_collection(self, name):
        title = self.collection_name(name)
        self.ui.collections.delete(name)
        self.coll_cursor = max(0, self.coll_cursor - 1)
        self.data_changed()
        self.ui.message(title + ' deleted.', 3)

    def collected(self, system, game):
        """Which collections a game is in, in words."""
        names = [c['name'] for c in self.ui.collections.items if self.ui.collections.has(c['id'], system, game)]
        return short(', '.join(names), 26) if names else 'In none'

    def rows_collect(self, system, game):
        from shell import row
        store = self.ui.collections

        def flip(name):
            store.toggle(name, system, game)
            self.data_changed()

        def rows():
            out = [row(c['name'], kind='toggle', on=store.has(c['id'], system, game), act=lambda n=c['id']: flip(n), hold=NORMAL,
                       id='page.collect') for c in store.items]
            return out + [row('New collection', 'With this game in it', id='page.new', act=lambda: self.new_collection(flip))]
        return rows

    def open_collect(self, system, game):
        self.push('Collections', self.rows_collect(system, game))

    def open_collect_menu(self, system, game):
        """From a game's options."""
        self.open_mini(game.get('name', ''), self.rows_collect(system, game))

    def choose_games(self, name):
        """The Library, where Select puts games in the collection and takes them out."""
        self.query.clear()
        self.collecting = name
        self.open_library(console=ALL)
        self.lib_parent = 'collections'

    def stop_choosing(self):
        self.collecting = None
        self.query.clear()
        self.data_changed()
        self.go('collections')

    # ----- a game that is not installed -----
    def install_ways(self, system, game):
        """How it can start: [mode]. A packed one has to be installed first."""
        return MODE_ORDER[:1] if self.ui.must_install(system, game) else MODE_ORDER

    def warn_play(self, system, game, mode, go):
        """Playing without installing first: go(mode) with what was decided."""
        ui = self.ui
        from shell import BASE_PAGES
        if ui.overlay not in BASE_PAGES:
            ui.overlay = self.page
        self.pick(MODES[mode][0] + '?', [('Install', 'Recommended', 'install'), ('Play Anyway', '', mode)], 'install', go, RISK,
                  secs=NORMAL, id='play without installing')
        self.picker['current'] = ''  # no check mark: nothing is set here
