"""Controller navigation for console folders, emulator preferences and bindings."""

import threading

from gi.repository import GLib

from console_preferences import (COMMON_OPTIONS, INPUT_NAMES, assign_binding, check_folder, extra_buttons,
                                 clean_bindings, console_preferences, digital_controls,
                                 input_values, save_preferences)
from controller_layouts import control_labels, host_label
from controller_slots import write_assignments
from emulator_preferences import option_rows


class ConsoleSettings:
    def __init__(self, ui):
        self.ui = ui
        self.system = ''
        self.values = {}
        self.route = 0
        self.device = None
        self.held = set()
        self.capture = None
        self.capture_handler = None
        self.testing = False
        self.capture_timeout = 0
        self.folder_token = 0

    def load(self, system):
        """Prepare a console for the dashboard Settings pages."""
        self.system = system
        self.values = console_preferences(system)
        self.route = 0

    @property
    def definition(self):
        return self.ui.definitions[self.system]

    @property
    def location(self):
        return self.values.get('rom_folder') or str(self.definition.folder)

    @property
    def bindings(self):
        return clean_bindings(self.values.get('bindings'))

    def routes(self):
        definition = self.definition
        default = (definition.backend, definition.emulator, definition.kind)
        alternatives = {game.get('backend') for game in self.ui.groups.get(self.system,{}).get('games',[])}
        alternatives.discard(definition.backend)
        names = {'a5200': 'a5200', 'genesis_plus_gx': 'Genesis Plus GX'}
        return [default, *((backend, names.get(core, core.replace('_',' ')), 'core')
                           for backend in sorted(key for key in alternatives if key and key.startswith('retrodeck-core-'))
                           for core in [backend.removeprefix('retrodeck-core-')])]

    @property
    def emulator(self):
        routes = self.routes()
        return routes[min(self.route,len(routes)-1)]

    def save(self, key, value, *, backend=None):
        values = dict(self.values)
        if backend:
            sections = dict(values.get('emulator', {}))
            options = dict(sections.get(backend, {}))
            if value is None:
                options.pop(key, None)
            else:
                options[key] = value
            if options:
                sections[backend] = options
            else:
                sections.pop(backend, None)
            key, value = 'emulator', sections
        if value is None or isinstance(value, dict) and not value:
            values.pop(key, None)
        else:
            values[key] = value
        try:
            save_preferences(self.system, values)
        except OSError as error:
            self.ui.message(f'Could not save console settings. {error}')
            return False
        self.values = values
        self.ui.console_preferences[self.system] = values
        self.ui.area.queue_draw()
        return True

    def options(self):
        backend, _, kind = self.emulator
        return {**COMMON_OPTIONS, **option_rows(backend, kind)}

    def option_value(self, key):
        if key in COMMON_OPTIONS:
            return self.values.get(key, COMMON_OPTIONS[key][1][0][0])
        return self.values.get('emulator', {}).get(self.emulator[0], {}).get(key)

    def cycle_option(self, key):
        _, choices = self.options()[key]
        current = next((i for i, (value, _) in enumerate(choices) if value == self.option_value(key)), 0)
        value = choices[(current+1) % len(choices)][0]
        key_backend = None if key in COMMON_OPTIONS else self.emulator[0]
        self.save(key, None if value == 'default' else value, backend=key_backend)

    def mapping(self):
        backend, _, kind = self.emulator
        return control_labels(self.system, backend, kind)

    def source_label(self, target):
        source = self.bindings.get(target, target)
        family = self.device[1] if self.device else self.ui.profile
        extra = [name.upper() for name in extra_buttons(self.values.get('bindings'), target)]
        label = host_label(source, family) if source else ('' if extra else 'Unassigned')
        return ' + '.join(filter(None, [label, *extra]))

    def reset_bindings(self):
        if self.save('bindings', {}):
            self.ui.message('Default button layout restored.')

    def change_folder(self, value):
        if value is None:
            self.finish_folder(self.system, None)
            return
        self.folder_token += 1
        system, token = self.system, self.folder_token
        self.ui.message('Checking the ROM folder…', seconds=0)

        def validate():
            try:
                path = check_folder(value)
                GLib.idle_add(self.finish_folder, system, str(path), token)
            except (OSError, ValueError, RuntimeError) as error:
                GLib.idle_add(self.folder_error, token, str(error))

        threading.Thread(target=validate,name='rom-folder-check',daemon=True).start()

    def folder_error(self, token, error):
        if token == self.folder_token:
            self.ui.message(f'Could not use this ROM folder. {error}')
        return False

    def finish_folder(self, system, value, token=None):
        if self.system != system or token is not None and token != self.folder_token:
            return False
        if value == str(self.definition.folder):
            value = None
        if self.save('rom_folder', value):
            self.ui.scan()
            self.ui.message('ROM folder saved. Refreshing games in the background.')
        return False

    def arm(self, target, handler=None):
        self.capture = target
        self.capture_handler = handler or self.change_binding
        self.capture_timeout = GLib.timeout_add_seconds(14, self.expire_capture)
        self.ui.area.queue_draw()

    def expire_capture(self):
        self.capture = None
        self.capture_handler = None
        self.capture_timeout = 0
        self.ui.message('No button pressed. Select a control to try again.')
        return False

    def stop_input(self):
        if self.capture_timeout:
            GLib.source_remove(self.capture_timeout)
        self.capture_timeout = 0
        self.capture = None
        self.capture_handler = None
        self.testing = False

    def input_state(self, name, family, path, pressed, axes):
        if self.device and self.device[2] != path:
            self.held = set()
        self.device = (name, family, path)
        values = input_values(pressed, axes)
        held = digital_controls(values)
        new_controls = held - self.held - {'guide'}
        self.held = held
        if self.capture and new_controls:
            source = max(new_controls, key=lambda key: (values[INPUT_NAMES.index(key)], -INPUT_NAMES.index(key)))
            target, handler = self.capture, self.capture_handler
            self.stop_input()
            handler(target, source)
        self.ui.area.queue_draw()

    def change_binding(self, target, source):
        bindings = assign_binding(self.bindings, target, source)
        if not self.save('bindings', bindings):
            return
        if self.enable_launcher_bindings(self.system):
            self.ui.message(f'{self.mapping()[target]} · {self.source_label(target)}')

    def enable_launcher_bindings(self, system):
        controllers = self.ui.controllers
        if controllers.assignments.get(system, {}).get('_native'):
            try:
                assignments = {key: ports for key, ports in controllers.assignments.items() if key != system}
                write_assignments(assignments)
                controllers.assignments = assignments
            except OSError as error:
                self.ui.message(f'Binding saved. Could not switch from emulator controls. {error}')
                return False
        return True
