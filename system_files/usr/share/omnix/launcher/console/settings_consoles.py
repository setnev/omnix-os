"""Control Center: Consoles: players, button mapping, emulator and folder. Pages of Shell; pages.py has their places."""
import threading
from pathlib import Path

from gi.repository import GLib

import finder as find
import fits
from console_preferences import assign_binding, effective_bindings, save_mapping, title_bindings
from controller_layouts import control_labels, host_label
from keyboard import Folders
from library import compatible_backend
from pages import CHANGE, MAJOR, row
from storage import title_id


class ConsolePages:
    def console_page(self, system, parent=None):
        """Control Center › Consoles › <console>, from anywhere. parent: the page that Back returns to."""
        self.go('sysset')
        self.cat = self.category('consoles')
        self.ui.controllers.refresh()
        self.open_console(system)
        self.stack[-1]['parent'] = parent
        self.set_focus = 'rows'

    def controller_systems(self):
        ui = self.ui
        c = ui.controllers
        keys = set(ui.definitions) | {k for k in ui.groups if c.backend(k)}
        keys = [k for k in keys if ui.groups.get(k, {}).get('games')]
        return sorted(keys, key=lambda k: ui.console_name(k).casefold())

    def console_status(self, system):
        c = self.ui.controllers
        slots = c.assignments.get(system, {})
        players = 'Native controls' if slots.get('_native') else (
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
        line = lambda k, state: row(called(k), state, act=lambda: self.open_console(k), id='set.consoles.' + find.norm(called(k)))
        rest = [k for k in keys if k not in playable]
        rows = [line(k, self.console_status(k)) for k in keys if k in playable]
        return rows + ([row('Consoles Without Games', str(len(rest)), act=lambda: self.push(
            'Consoles Without Games', lambda: [line(k, '') for k in rest]))] if rest else [])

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
        rows = [row('Tile & Details', act=lambda: self.console_edit(system))]
        if system in self.controller_systems():
            rows.append(self.need_row(system))
        if c.backend(system):
            rows.append(row('Players', '', 'header'))
            seats = (self.pads_for(system) or ({},))[0]
            for label, detail, value in c.choices('controller-ports'):
                if value.startswith('player-'):
                    less = seats.get(int(value[7:]), (None, ()))[1]
                    rows.append(row(label, detail + ' · Missing buttons' * bool(less), detail='This controller has no ' + fits.words(less).replace(' and ', ' or ') + '.'
                                    if less else '', act=lambda v=value: self.pick_player(system, int(v[7:]))))
                elif value == 'controller-order':
                    rows.append(row('Set Player Order', act=self.open_order))
                elif value == 'controller-auto':
                    rows.append(row('Automatic Order', act=lambda: c.choose('controller-auto'), do='Use',
                                    hold=CHANGE))
        if system in ui.definitions and cs.system == system:
            rows += [row('Button Mapping', f"{len(cs.bindings)} changed" if cs.bindings else 'Default',
                         act=lambda: self.open_mapping(system)),
                     row('Emulator', ui.definitions[system].emulator, act=lambda: self.open_emulator(system))]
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
                    row('Save Order', f'{len(c.order)} of {c.limit} joined', act=self.save_order, do='Save', hold=CHANGE),
                    row('Start Over', act=c.order.clear, do='Clear')]
            return out
        self.push('Set Player Order', rows, live='order')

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
                    row('Test Buttons', 'Testing…' if cs.testing else '',
                        act=lambda: setattr(cs, 'testing', True), do='Test'),
                    row('Reset to Default', act=lambda: cs.reset_bindings(), do='Restore', hold=CHANGE)]
            return out
        self.push('Button Mapping', rows, live='mapping', leave=cs.stop_input)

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
                          row('Use Console Layout', act=lambda: save(None), do='Reset', hold=CHANGE) if own else
                          row('Layout', 'Same as console', 'info')]
        self.push('Button Mapping · ' + game['name'], rows, live='mapping', leave=cs.stop_input)
        self.stack[-1]['game'] = True

    def open_folder(self, start):
        from pathlib import Path as _P
        self.folder = {'path': _P(start), 'children': [], 'loading': True, 'token': 0}
        self.read_folder(start)
        self.push('ROM Folder', self.rows_folder)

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
                row('Use This Folder', act=lambda: (cs.change_folder(str(here)), self.pop()), do='Use', hold=MAJOR),
                row('Parent Folder', str(here.parent), act=lambda: self.read_folder(str(here.parent))),
                row('Home Folder', act=lambda: self.read_folder(str(Path.home()))),
                row('Network Drives', '/var/mnt', act=lambda: self.read_folder('/var/mnt')),
                row('USB Drives', '/run/media', act=lambda: self.read_folder('/run/media'))]
        if f['children']:
            rows.append(row('Folders', '', 'header'))
        for name in f['children'][:300]:
            rows.append(row(name, '', act=lambda name=name: self.read_folder(str(here/name))))
        return rows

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
            rows.append(row('Native Emulator Controls', do='Use', hold=MAJOR, detail='Players and buttons are then set in the emulator, not in Omnix.',
                            act=lambda: (setattr(c, 'system', system), c.choose('controller-native'))))
        if system in ui.definitions and cs.system == system:
            routes = cs.routes()
            if len(routes) > 1:
                rows.append(row('Emulator', cs.emulator[1], 'cycle', hold=0,
                                adjust=lambda d: setattr(cs, 'route', (cs.route + d) % len(routes))))
            for key, (title, choices) in cs.options().items():
                value = cs.option_value(key)

                def step(d, key=key, n=len(choices)):
                    for _ in range(1 if d > 0 else n - 1):
                        cs.cycle_option(key)
                rows.append(row(title, dict(choices).get(value, choices[0][1]), 'cycle' if len(choices) > 1 else 'info', adjust=step, hold=MAJOR))
            rows += [row('ROM Folder', '', 'header'),
                     row('Location', cs.location, act=lambda: self.open_folder(cs.location)),
                     row('Enter Path', act=lambda: self.keyboard('ROM folder', cs.location, hold=MAJOR, words=Folders(self.redraw_later),
                                                                         on_done=cs.change_folder)),
                     row('Default Folder', str(cs.definition.folder), act=lambda: cs.change_folder(None),
                         do='Use', hold=MAJOR)]
        return rows or [row('No emulator settings', '', 'info')]
