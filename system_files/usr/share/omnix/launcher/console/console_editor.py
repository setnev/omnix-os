"""Control Panel › Library › Console tiles: choose a console's picture and edit what is said about it."""

import shutil
import threading

from gi.repository import GLib

from library import CACHE
from consoles import COLORS, FIELDS, SIZES

PICTURES = CACHE/'console-pictures'
COLUMNS = 4


class ConsoleEditor:
    """Pages of Shell."""
    tile_col = 0
    found_pictures = None   # {'key', 'text', 'items'}
    draft = None            # (key, settings not drawn yet)

    def console_edit(self, key, parent=None):
        """The editor of one console; parent: the tab it was opened from, where Back returns to."""
        from shell import CATEGORIES
        if parent:
            self.cat = [k for k, _ in CATEGORIES].index('library')
            self.go('sysset')
            self.load_category()
        self.push('Console tile', lambda: self.rows_console_edit(key), paint='console', height=212)
        self.stack[-1]['console'] = key
        self.stack[-1]['parent'] = parent

    def open_console_tiles(self):
        self.push('Console tiles', self.rows_console_tiles)

    def rows_console_tiles(self):
        from shell import row
        ui = self.ui
        job = ui.console_downloads.job
        if ui.console_downloads.busy():
            rows = [row('Downloading', job.status, 'meter', on=job.at / max(1, job.total)),
                    row('Cancel the download', 'Cancelling…' if job.stop.is_set() else 'Keeps what is finished',
                        act=job.stop.set, do='Cancel')]
        else:
            rows = [row('Update every console', act=self.update_consoles, do='Download',
                        detail='Photos and details from Wikipedia. Your own pictures and texts stay.'),
                    row('Use the original tiles', act=self.original_tiles, do='Restore',
                        detail='For every console. Details stay.')]
        rows.append(row('Consoles', '', 'header'))
        for key in ui.console_keys():
            rows.append(row(ui.console_name(key), ui.consoles.facts(key), act=lambda key=key: self.console_edit(key)))
        return rows

    def update_consoles(self):
        ui = self.ui
        if not ui.console_downloads.everything([(k, ui.usual_name(k)) for k in ui.console_keys()]):
            ui.message('A download is already running.')

    def original_tiles(self):
        for key in list(self.ui.consoles.records):
            self.ui.consoles.reset_picture(key)
        self.data_changed()
        self.ui.message('Every console shows its original tile.', 4)

    def rows_console_edit(self, key):
        from shell import row
        ui, store = self.ui, self.ui.consoles
        shot = dict(store.get(key).get('picture') or {})
        if self.draft and self.draft[0] == key:
            shot.update(self.draft[1])

        def cycle(name, choices, default):
            keys = list(choices)
            at = keys.index(shot.get(name, default)) if shot.get(name, default) in keys else 0
            return lambda by: self.redraw_tile(key, **{name: keys[(at + by) % len(keys)]})
        rows = [row('Tile', '', 'header'),
                row('Choose a picture', 'Wikimedia Commons', act=lambda: self.open_pictures(key))]
        if shot.get('source'):
            rows += [row('Tile colour', COLORS.get(shot.get('color'), COLORS['console'])[0], 'cycle', hold=0,
                         adjust=cycle('color', COLORS, 'console')),
                     row('Picture size', SIZES.get(shot.get('size'), SIZES['large'])[0], 'cycle', hold=0,
                         adjust=cycle('size', SIZES, 'large'))]
            if not shot['source'].startswith('theme:'):
                rows.append(row('Remove the white background', kind='toggle', on=shot.get('cut', True), hold=0,
                                act=lambda: self.redraw_tile(key, cut=not shot.get('cut', True)),
                                detail='For photos taken in front of white.'))
            rows.append(row('Use the original tile', act=lambda: (store.reset_picture(key), self.data_changed()), do='Restore'))
        rows += [row('Details', '', 'header'),
                 row('Get the details', act=lambda: self.get_details(key), do='Download',
                     detail='Maker, year and description from Wikipedia. Your own texts stay.'),
                 row('Wikipedia page', store.article(key, ui.usual_name(key)), act=lambda: self.find_article(key))]
        for field, label in FIELDS:
            value = ui.console_name(key) if field == 'name' else store.value(key, field)
            rows.append(row(label, value or 'Not set', act=lambda f=field, l=label, v=value: self.edit_console(key, f, l, v)))
        if store.get(key).get('edits') or store.get(key).get('info'):
            rows.append(row('Clear the details', 'Also your own texts', act=lambda: (store.reset_info(key), self.data_changed()),
                            do='Clear', hold=1))
        return rows

    def edit_console(self, key, field, label, value):
        def done(text):
            text = ' '.join(text.split())
            if field == 'year' and text and not (text.isdigit() and len(text) == 4):
                self.ui.message('Enter a year with four digits.', 4)
                return
            if field == 'name' and text == self.ui.usual_name(key):
                text = ''
            self.ui.consoles.edit(key, field, text)
            self.data_changed()
        self.keyboard(f'{label} · {self.ui.console_name(key)}', value, on_done=done, hold=0, digits=field == 'year',
                      words='names' if field == 'name' else None, hint='Leave it empty for the usual text.')

    def get_details(self, key):
        if not self.ui.console_downloads.details(key, self.ui.usual_name(key)):
            self.ui.message('A download is already running.')

    def find_article(self, key):
        def done(text):
            if text.strip() and not self.ui.console_downloads.search_articles(key, text.strip()):
                self.ui.message('A download is already running.')
        self.keyboard('Find the Wikipedia page', self.ui.usual_name(key), on_done=done, hold=0)

    def redraw_tile(self, key, **changes):
        """Show the new setting at once; draw when the stepping pauses, on a thread."""
        before = self.draft[1] if self.draft and self.draft[0] == key else {}
        draft = self.draft = (key, {**before, **changes})

        def start():
            if self.draft is draft:
                threading.Thread(target=work, daemon=True).start()
            return False

        def work():
            try:
                self.ui.consoles.render(key, **draft[1])
            except Exception as error:
                print('Console tile:', repr(error), flush=True)
                GLib.idle_add(self.ui.message, 'This picture could not be drawn. Choose another one.')
            GLib.idle_add(finish)

        def finish():
            if self.draft is draft:
                self.draft = None
            self.data_changed()
            return False
        GLib.timeout_add(220, start)

    # ----- choosing a picture -----
    def open_pictures(self, key):
        shutil.rmtree(PICTURES, ignore_errors=True)
        self.tile_col = 0
        self.push('Pictures · ' + self.ui.console_name(key), lambda: self.rows_pictures(key), leave=self.leave_pictures)
        self.look_for_pictures(key, '')

    def leave_pictures(self):
        job = self.ui.console_downloads.job
        if job and not job.done and job.kind == 'pictures':
            job.stop.set()
        self.found_pictures = None

    def look_for_pictures(self, key, text):
        store = self.ui.consoles
        own = [{'file': '', 'label': name, 'path': str(store.theme/path), 'theme': path}
               for name, path in (('Original tile', f'icons/{key}.webp'), ('Original logo', f'logos/{key}.png'))
               if (store.theme/path).is_file()] if not text else []
        self.found_pictures = {'key': key, 'text': text, 'own': own, 'items': own}
        if not self.ui.console_downloads.search_pictures(key, self.ui.usual_name(key), text, PICTURES):
            self.ui.message('Another download is still running. Try again when it has finished.')

    def tiles_found(self, key, items):
        found = self.found_pictures
        if found and found['key'] == key:
            found['items'] = found['own'] + items

    def rows_pictures(self, key):
        from shell import row
        found = self.found_pictures or {'text': '', 'items': []}
        job = self.ui.console_downloads.job

        def ask():
            self.keyboard('Look for pictures', found['text'] or self.ui.usual_name(key), hold=0,
                          on_done=lambda text: text.strip() and self.look_for_pictures(key, text.strip()))
        rows = [row('Search for something else', found['text'], act=ask),
                row('Wikimedia Commons', job.status if job else '', 'header')]
        for at in range(0, len(found['items']), COLUMNS):
            some = found['items'][at:at + COLUMNS]
            r = row(f'Pictures {at // COLUMNS + 1}', kind='tiles', do='Use', id='console.picture',
                    act=lambda some=some: self.choose_picture(key, some[min(self.tile_col, len(some) - 1)]))
            r['tiles'] = some
            rows.append(r)
        return rows

    def choose_picture(self, key, item):
        ui, downloads = self.ui, self.ui.console_downloads
        if item.get('theme'):
            if item['theme'].startswith('icons/'):
                ui.consoles.reset_picture(key)
            else:
                ui.consoles.use_built_in(key, item['theme'])
            self.pop()
            self.data_changed()
            return
        if downloads.busy() and downloads.job.kind == 'pictures':  # the rest of the list is not needed any more
            downloads.job.stop.set()
            self.ui.message('Getting the picture…', 0)

            def again():
                if downloads.busy():
                    return True
                downloads.choose(key, item)
                return False
            GLib.timeout_add(60, again)
        elif not downloads.choose(key, item):
            ui.message('A download is already running.')

    def console_job_done(self, job, result):
        if job.failed:
            return
        page = self.stack[-1] if self.stack else {}
        if job.kind == 'choose' and page.get('title', '').startswith('Pictures'):
            self.pop()
        elif job.kind == 'articles' and result and self.ui.overlay == 'sysset' and page.get('console') == job.key:
            def use(title):
                self.ui.consoles.set_article(job.key, title)
                self.get_details(job.key)
            self.pick('Which page is it?', [(title, about[:44], title) for title, about in result], None, use, secs=0)
