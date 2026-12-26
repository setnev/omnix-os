"""Controller-operated player and join-order menus."""

import os
import re
import time

import bitdo
import dualsense
import nintendo
import sensitivity
from controller_adapters import adapter_for
from controller_slots import (SYSTEM_BACKENDS, assign, automatic_limit, default_assignments, load_assignments,
                              player_limit, scan_controllers, write_assignments)
from gamepad import action_name, family
from library import NAMES
from padart import TAGS

def short_name(model):
    """A friendly starting name: '8BitDo Ultimate 2C Wireless Controller' -> 'Ultimate 2C'."""
    switch = nintendo.short(model)
    if switch:
        return switch
    name = model
    for word in ('8BitDo ', 'Microsoft ', 'Sony Interactive Entertainment ', 'Nintendo '):
        if name.startswith(word) and len(name) > len(word):
            name = name[len(word):]
    for tail in (' Wireless Controller', ' Controller', ' Wireless', ' Gamepad'):
        if name.endswith(tail) and len(name) > len(tail):
            name = name[:-len(tail)]
    return name.strip() or model


class ControllerMenu:
    def __init__(self, ui):
        self.ui = ui
        self.assignments = load_assignments()
        self.system = ''
        self.port = 1
        self.connected = []
        self.models = {}
        self.order = []
        self.used_at = {}  # event path -> when something was last pressed on it
        self.warned = set()  # paths whose low battery was mentioned
        self.unknown = set()  # pads pressed that the scan does not list
        self.there = None  # the input devices at the last look
        self.lit = {}  # Switch controller path -> the lights it was given

    def backend(self, system):
        backends = {g.get('backend') for g in self.ui.groups.get(system, {}).get('games', [])}
        definition = self.ui.definitions.get(system)
        backend = next(iter(backends)) if len(backends) == 1 else definition.backend if definition else SYSTEM_BACKENDS.get(system)
        return adapter_for(system, backend)

    @property
    def limit(self):
        return player_limit(self.system, self.backend(self.system))

    def name(self, system):
        return self.ui.groups.get(system, {}).get('name', NAMES.get(system, system))

    def refresh(self):
        """Scan pads and show each by the name it was given (Settings › Controllers)."""
        from dataclasses import replace
        found = scan_controllers()
        self.models = {pad.key: pad.name for pad in found}
        names = self.names()
        changed = False
        for pad in found:  # remember every pad, so a named one still appears when it is switched off
            model = re.sub(r' \(\d+\)$', '', pad.name)  # scan_controllers numbers identical models
            if not (names.get(pad.key) or {}).get('name'):  # new, or a Joy-Con only known so far as half of a pair
                used = {record.get('name') for record in names.values()}
                base = name = short_name(model)
                number = 2
                while name in used:
                    name = f'{base} {number}'
                    number += 1
                names.setdefault(pad.key, {})['name'] = name
                changed = True
            if 'color' not in names[pad.key]:
                names[pad.key]['color'] = self.free_color(names, pad.key)
                changed = True
            mac = pad.address.upper() if pad.transport == 'Bluetooth' and re.fullmatch(r'([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}', pad.address) else ''
            if mac and names[pad.key].get('address') != mac:
                names[pad.key]['address'] = mac
                changed = True
            if names[pad.key].get('model') != model:
                names[pad.key]['model'] = model
                changed = True
        # a Joy-Con that was used alone goes back to its partner once it has been switched off
        halves = {key for pad in found for key in nintendo.PAIRS.get(pad.key, (pad.key,))}
        if nintendo.unsplit(names, [key for key in names if key not in halves]):
            changed = True
        if changed:
            self.save_names(names)
        self.connected = [replace(pad, name=names[pad.key]['name']) for pad in found]

    @staticmethod
    def free_color(names, key):
        """The colour in the controller's name, else one that no other controller has."""
        words = names[key].get('name', '').casefold().split()
        named = next((c for c in TAGS if c.casefold() in words), None)
        used = {r.get('color') for k, r in names.items() if k != key}
        return named or next((c for c in TAGS if c not in used), 'Blue')

    def color(self, path):
        """The colour (r, g, b) of the pad at an event path."""
        pad = next((p for p in self.connected if p.path == path), None)
        if pad is None and path not in self.unknown:  # just plugged in
            self.refresh()
            pad = next((p for p in self.connected if p.path == path), None)
            if pad is None:
                self.unknown.add(path)
        record = self.names().get(pad.key, {}) if pad else {}
        return TAGS.get(record.get('color'), TAGS['White'])

    def has_back_buttons(self, path):
        """L4 and R4: the 8BitDo controllers and the DualSense Edge."""
        return dualsense.model(path) == 'DualSense Edge' if self.is_ps5(path) else self.ui.profile == '8BitDo'

    # ----- PlayStation 5 controllers: their own settings, kept with the controller's name -----
    def is_ps5(self, path):
        return bool(path) and dualsense.model(path) is not None

    def key_for(self, path):
        return next((p.key for p in self.connected if p.path == path), None)

    def ps5(self, key):
        return {k: action_name(v) for k, v in dualsense.settings(self.names().get(key, {})).items()}

    def set_ps5(self, key, name, value):
        record = self.names().get(key)
        if record is None:
            return
        record.setdefault('dualsense', {})[name] = value
        self.save_names(self.names())
        self.sync_ps5()

    # ----- every other controller: what it is set to, kept with its name -----
    def options(self, key):
        return bitdo.settings(self.names().get(key), self.ui.shell.sys.prefs)

    def sensitivity(self, key):
        return sensitivity.settings(self.names().get(key))

    def set_sensitivity(self, key, name=None, value=None):
        """One setting, or all of them back to the defaults without a name."""
        record = self.names().get(key)
        if record is None:
            return
        if name is None:
            record.pop('sensitivity', None)
        else:
            record.setdefault('sensitivity', {})[name] = value
        self.save_names(self.names())

    def set_option(self, key, name, value):
        record = self.names().get(key)
        if record is not None:
            record.setdefault('options', {})[name] = value
            self.save_names(self.names())

    def strength(self, path):
        return bitdo.STRENGTHS.get(self.options(self.key_for(path))['vibration'], 1)

    def battery(self, path):
        """The level that Bluetooth reports; None when it does not."""
        mac = dualsense.address(path)
        found = self.ui.shell.sys.blue.get(mac) if mac else None
        return found['battery'] if found and found['connected'] else None

    def link(self, path):
        """How it is connected and its battery. An 8BitDo pad tells Linux 0 % all the time, so Bluetooth is asked."""
        import feel
        info = feel.link(path)
        if bitdo.is_bluetooth(path):
            info['battery'] = self.battery(path)
            info['charging'] = False  # it does not say
        return info

    def look_after(self):
        """Low batteries, and switching off what nobody uses."""
        now = time.monotonic()
        there = sorted(os.listdir('/dev/input')) if os.path.isdir('/dev/input') else []
        if there != self.there and not self.ui.running:  # plugged in or gone: the button bar shows who is here
            self.there = there
            before = [pad.path for pad in self.connected]
            self.refresh()
            if before != [pad.path for pad in self.connected]:
                if not self.ui.active_pad and self.connected:  # show its buttons before the first press
                    pad = self.connected[0]
                    self.ui.profile = nintendo.layout(pad.path) if self.is_switch(pad.path) else \
                        family(self.models.get(pad.key, ''), vendor=dualsense.ids(pad.path)[1])
                self.ui.area.queue_draw()
        present = {pad.path for pad in self.connected}
        self.warned &= present
        for path in set(self.used_at) - present:
            del self.used_at[path]
        for pad in list(self.connected):
            switch = nintendo.kind(pad.path) and any(dualsense.address(h) for h in nintendo.halves(pad.path))
            if not bitdo.is_bluetooth(pad.path) and not switch:
                continue
            level = None if switch else self.battery(pad.path)  # sync_switch looks after a Switch controller's battery
            if level is not None and level > 25:
                self.warned.discard(pad.path)
            elif level is not None and level <= 15 and pad.path not in self.warned and not self.ui.external:
                self.warned.add(pad.path)
                self.ui.message(f'{pad.name}: battery at {level} %', 6)
            idle = bitdo.IDLE.get(self.options(pad.key)['idle'], 0)
            if idle and not self.ui.running and now - self.used_at.setdefault(pad.path, now) > idle * 60:
                self.used_at[pad.path] = now
                self.turn_off(pad.path)
        return True

    def player(self, key):
        """Which player this controller is when nothing else is set: the order they were connected in."""
        order = default_assignments(self.connected, 5)
        return next((int(n) for n, record in order.items() if record['key'] == key), 0)

    def sync_ps5(self, again=False):
        """Bring every connected PS5 controller in line with its settings. Only differences are sent."""
        now = time.monotonic()
        pads = dualsense.known()
        speaker = None
        for path, pad in pads.items():
            key = self.key_for(path)
            if key is None and path not in self.unknown:
                self.refresh()
                key = self.key_for(path)
                if key is None:
                    self.unknown.add(path)
            options = self.ps5(key)
            tag = self.names().get(key, {}).get('color', 'Blue')
            # The driver sets its own lights shortly after connecting, so say it once more then
            late = not getattr(pad, 'settled', False) and now - pad.since > 2.5
            if late:
                pad.settled = True
            dualsense.apply(pad, options, tag, self.player(key), again or late)
            if options['mute'] == 'Mute / unmute':
                pad.set(mic=int(bool(self.ui.shell.sys.audio.get('muted'))))
            elif options['mute'] == 'Microphone':  # lit: the microphone is off; pulsing: all sound is off
                pad.set(mic={'on': 0, 'mic': 1, 'all': 2}[self.ui.shell.sys.voice])
            if options['speaker'] == 'Controller' and not pad.wireless and path == self.ui.active_pad:
                speaker = 'DualSense'
            self.watch_battery(pad, key)
            idle = dualsense.IDLE.get(options['idle'], 0)
            if idle and pad.wireless and not self.ui.running and now - pad.active_at > idle * 60:
                pad.active_at = now
                self.turn_off(path)
        self.ui.feel.speaker = speaker
        self.sync_switch(again)
        return True

    # ----- Nintendo Switch controllers -----
    def is_switch(self, path):
        return bool(path) and nintendo.kind(path) is not None

    def switch(self, key):
        return nintendo.settings(self.names().get(key, {}))

    def set_switch(self, key, name, value):
        record = self.names().get(key)
        if record is None:
            return
        record.setdefault('switch', {})[name] = value
        self.save_names(self.names())
        self.sync_switch(again=True)

    def halves_of(self, path):
        """The keys of the Joy-Cons behind a controller: both of a pair, else its own."""
        key = self.key_for(path)
        return nintendo.PAIRS.get(key, (key,) if key else ())

    def partners(self, path):
        """Joy-Cons used alone that this one could be put together with."""
        mine = nintendo.kind(path)
        other = {'left': 'right', 'right': 'left'}.get(mine)
        return [pad for pad in self.connected if other and nintendo.kind(pad.path) == other]

    def joycon(self, what, *paths):
        """SL + SR held on a Joy-Con, or L and R held on two: use them apart or together. Never while a game runs: its
        players would lose their controllers."""
        if self.ui.running:
            return False
        names = self.names()
        if what == 'split':
            keys = self.halves_of(paths[0])
            if not keys:
                return False
            was_pair = len(keys) > 1
            nintendo.split(names, keys)
            self.save_names(names)
            self.refresh()
            if was_pair:
                self.ui.message('The Joy-Cons are two controllers now. Hold L and R together to join them again.', 5)
            else:
                self.ui.message('This Joy-Con stays a controller of its own.', 4)
        elif what == 'join':
            left, right = (self.key_for(p) for p in paths)
            if not left or not right:
                return False
            nintendo.join(names, left, right)
            self.save_names(names)
            self.refresh()
            self.ui.message('The two Joy-Cons are one controller now.', 4)
        self.ui.feel('select')
        self.ui.area.queue_draw()
        return False

    def split_pair(self, path):
        self.joycon('split', path)

    def join_with(self, path, other):
        paths = (path, other) if nintendo.kind(path) == 'left' else (other, path)
        self.joycon('join', *paths)

    def sync_switch(self, again=False):
        """Player lights and the Home light of every Switch controller, the way its page says. While a game runs, its
        bridge shows the players instead."""
        if self.ui.running:
            self.lit.clear()
            return
        present = set()
        for pad in self.connected:
            if not nintendo.kind(pad.path):
                continue
            present.add(pad.path)
            options = self.switch(pad.key)
            wanted = (nintendo.pattern(options['lights'], self.player(pad.key)), options['home'] == 'On')
            if again or self.lit.get(pad.path) != wanted:
                self.lit[pad.path] = wanted
                nintendo.set_lights(pad.path, wanted[0], wanted[1])
            nintendo.learn(pad.path)
            level, charging = nintendo.battery(pad.path)
            warned = self.warned
            if level is None or charging or level > 25:
                warned.discard(pad.path)
            elif level <= 25 and pad.path not in warned and not self.ui.external:
                warned.add(pad.path)
                self.ui.message(f'{pad.name}: battery low', 6)
        for path in set(self.lit) - present:
            del self.lit[path]

    def watch_battery(self, pad, key):
        state = pad.state
        if not state or state['charging'] or state['full'] or state['battery'] > 25:
            pad.warned = False
        elif state['battery'] <= 15 and not getattr(pad, 'warned', False) and not self.ui.external:
            pad.warned = True
            name = self.names().get(key, {}).get('name', 'The controller')
            self.ui.message(f"{name}: battery at {state['battery']} %", 6)

    def turn_off(self, path):
        """A controller switches itself off when Bluetooth lets go of it; both Joy-Cons of a pair."""
        for half in nintendo.halves(path):
            mac = dualsense.address(half)
            if mac:
                sysset = self.ui.shell.sys
                sysset.blue.disconnect(mac.upper())

    def names(self):
        prefs = self.ui.shell.sys.prefs
        names = prefs.get('pad_names')
        if not isinstance(names, dict):
            names = prefs['pad_names'] = {}
        return names

    def save_names(self, names):
        self.ui.shell.sys.prefs['pad_names'] = names
        self.ui.shell.sys.save_prefs()

    def rename(self, key, name):
        name = ' '.join(name.split())[:40]
        names = self.names()
        if not name or key not in names:
            return False
        before = self.free_color(names, key) if names[key].get('color') is None else names[key]['color']
        names[key]['name'] = name
        named = next((c for c in TAGS if c.casefold() in name.casefold().split()), None)
        names[key]['color'] = named or before
        self.save_names(names)
        self.refresh()
        return True

    def forget(self, key):
        names = self.names()
        record = names.pop(key, None) or {}
        if record.get('address'):  # paired by Bluetooth: otherwise it comes back by itself
            self.ui.shell.sys.blue.remove(record['address'], quiet=True)
            nintendo.keep_calibration(record['address'].upper())
        self.save_names(names)
        self.refresh()

    def label_for_path(self, path, fallback):
        """The given name of the pad at an event path, else the driver's name."""
        pad = next((p for p in self.connected if p.path == path), None)
        return pad.name if pad else fallback

    def choices(self, menu):
        slots = self.assignments.get(self.system, {})
        native = slots.get('_native', False)
        if native:
            slots = {}
        auto_limit = automatic_limit(self.system, self.backend(self.system))
        automatic = default_assignments(self.connected, auto_limit, self.ui.active_pad or '') if not (slots or native) else {}
        if menu == 'controller-devices':
            owners = {record['key']: port for port, record in slots.items()}
            return [
                (pad.name, pad.transport + (f' · Player {owners[pad.key]}' if pad.key in owners else ''), 'pad-'+pad.key)
                for pad in self.connected
            ] + [('Unassigned', 'Clear this player slot', 'controller-unassigned')]

        present = {pad.key for pad in self.connected}
        choices = []
        for port in range(1, self.limit + 1):
            if record := slots.get(str(port)):
                detail = record['name'] + (' · Disconnected' if record['key'] not in present else '')
            elif record := automatic.get(str(port)):
                detail = record['name'] + ' · Automatic'
            elif native:
                detail = 'Emulator controls'
            elif not slots and port > auto_limit:
                detail = 'Select a controller to use the multitap'
            else:
                detail = 'Unassigned' if slots else 'Assign automatically when connected'
            choices.append((f'Player {port}', detail, 'player-'+str(port)))
        choices.append(('Assign in order', 'Press both shoulder buttons on each controller', 'controller-order'))
        if slots or native:
            choices.append(('Use automatic order', 'Clear saved assignments for this console', 'controller-auto'))
        if not native:
            choices.append(('Use emulator controls', 'Use the emulator’s own bindings for this console', 'controller-native'))
        return choices

    def bluetooth_available(self):
        from pathlib import Path
        return any(Path('/sys/class/bluetooth').glob('hci[0-9]*'))

    def join(self, path):
        if self.ui.shell.live() != 'order':
            return
        self.refresh()
        pad = next((pad for pad in self.connected if pad.path == path), None)
        if pad is None or any(item.key == pad.key for item in self.order):
            return
        if len(self.order) < self.limit:
            self.order.append(pad)
            self.ui.area.queue_draw()

    def save(self):
        try:
            write_assignments(self.assignments)
        except OSError as error:
            self.assignments = load_assignments()
            self.ui.message('Could not save assignments. '+str(error))
            return
        self.ui.message('Players saved.', 3)
        if self.ui.running:
            self.ui.message('Assignments apply the next time a game opens.')

    def choose(self, choice):
        if choice.startswith('player-'):
            self.port = int(choice.removeprefix('player-'))
        elif choice in ('controller-order', 'controller-order-reset'):
            self.order.clear()
        elif choice == 'controller-order-save':
            if not self.order:
                self.ui.message('Press both shoulder buttons on the first controller.')
                return
            self.assignments.pop(self.system, None)
            for port, pad in enumerate(self.order, 1):
                assign(self.assignments, self.system, port, pad)
            self.save()
        elif choice == 'controller-auto':
            self.assignments.pop(self.system, None)
            self.save()
        elif choice == 'controller-native':
            self.assignments[self.system] = {'_native': True}
            self.save()
        elif choice == 'controller-unassigned':
            if not self.assignments.get(self.system, {}).get('_native'):
                assign(self.assignments, self.system, self.port, None)
            self.save()
        elif choice.startswith('pad-'):
            key = choice.removeprefix('pad-')
            pad = next((p for p in self.connected if p.key == key), None)
            if pad is None:
                self.ui.message('That controller disconnected. Reconnect it and select it again.')
                return
            assign(self.assignments, self.system, self.port, pad)
            self.save()
