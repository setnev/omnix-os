"""Control Center: Appearance and Home screen. Pages of Shell; pages.py has their places."""

from page_menus import PINNED
from pages import CHANGE, MAJOR, row
from shell_data import SHELF_TITLES
from theme import COLOR_FIELDS, COVER_SIZES, FONTS, HERO, PRESETS, STANDARD, STARTS, load_theme, preset


class LookPages:
    def stepper(self, key, values):
        cur = self.theme[key]
        i = values.index(cur) if cur in values else 0
        return lambda d: self.theme.set(key, values[(i + d) % len(values)])

    def flag(self, label, key):
        th = self.theme
        return row(label, 'On' if th[key] else 'Off', 'toggle', act=lambda: th.set(key, not th[key]), on=th[key])

    def rows_personalize(self):
        th = self.theme
        return [row('Theme', th['name'], act=lambda: self.open_sub('theme')),
                row('Text Size', f"{round(th['text_scale'] * 100)} %", 'cycle',
                    adjust=self.stepper('text_scale', [.85, .9, .95, 1.0, 1.05, 1.1, 1.15, 1.2, 1.25])),
                row('Corner Radius', f"{round(th['radius'] * 100)} %", 'cycle', adjust=self.stepper('radius', [0, .25, .5, .75, 1.0, 1.25, 1.5, 2.0])),
                self.flag('Animations', 'animations'), self.flag('Button Hints', 'hints'), *self.time_rows('message', 'overlay')]

    def rows_theme(self):
        th = self.theme
        fonts = self.available_fonts()
        return [row('Preset', th['name'], act=self.pick_theme), row('Colors', act=lambda: self.open_sub('colours')),
                row('Font', th['font'], act=lambda: self.pick('Font', [(f, '', f) for f in fonts], th['font'], lambda v: self.theme.set('font', v))),
                row('Saved Themes', str(len(th.saved())), act=lambda: self.open_sub('themes')),
                row('Reset Appearance', act=lambda: self.apply_theme(preset=STANDARD), do='Reset', hold=MAJOR,
                    detail=f'Goes back to {STANDARD}. Saved themes stay.')]

    def rows_homescreen(self):
        th = self.theme
        return [row('Startup Page', STARTS[th['start']], 'cycle', adjust=self.stepper('start', list(STARTS))),
                row('Background Art', HERO[th['hero']], 'cycle', adjust=self.stepper('hero', list(HERO))),
                row('Cover Size', th['cover_size'].capitalize(), 'cycle', adjust=self.stepper('cover_size', list(COVER_SIZES))),
                row('Rows', f"{sum(map(bool, th['shelves'].values()))} of {len(th['shelves'])} shown", act=lambda: self.open_sub('shelves'))]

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
        show = row('Show on Home Screen', 'On' if on else 'Off', 'toggle', act=flip, on=on)
        if not at:
            return [show, row('Position', 'Always first', 'info')]
        return [show,
                row('Move Up', f'Place {at + 1} of {len(order)}', act=lambda: move(-1), do='Move'),
                row('Move Down', f'Place {at + 1} of {len(order)}', act=lambda: move(1), do='Move')]

    def rows_themes(self):
        th = self.theme
        rows = [row('Save Theme As…', '', act=self.save_theme_as)]
        if th.custom():
            rows.append(row(f'Update “{th["name"]}”', act=self.update_theme, do='Save', hold=CHANGE))
            rows.append(row(f'Delete “{th["name"]}”', act=self.delete_theme_now, do='Delete', hold=MAJOR))
        return rows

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
