"""Control Center: Controllers: the list, pairing, one controller, sensitivity, calibration, timing, button reference. Pages of Shell; pages.py has their places."""
import time

from gi.repository import GLib

import bluetooth
import dualsense
import fits
import nintendo
import timing
from bluetooth import PS5, signal
from feel import LEVELS
from firmware_page import firmware_row
from pages import CHANGE, NORMAL, row


class ControllerPages:
    calibrating = None  # {'path', 'parts': [{'half', 'name', 'motion', 'rest'}], 'step', 'progress', 'words', 'wrong', 'off'}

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
            rows.append(row('No controllers connected', '', 'info'))
        return rows + [
            row('Add Controller', act=self.open_pair),
            row('Missing Buttons', fits.RULES[fits.rule(self.sys.prefs)], 'cycle', adjust=self.step_pad_rule,
                detail='What happens when a game needs buttons that a player’s controller does not have.')]

    def rows_controls(self):
        return [row('Button Mapping', act=lambda: self.open_sub('mappings')), row('Input Timing', act=lambda: self.open_sub('timing')),
                row('Timeouts', act=lambda: self.open_sub('timeouts')), row('Button Reference', act=self.open_guide)]

    def rows_mappings(self):
        """Every console with a button layout, for this profile."""
        ui = self.ui
        changed = lambda k: len((ui.console_preferences.get(k) or {}).get('bindings') or ())
        return [row(ui.console_name(k), f'{n} changed' if (n := changed(k)) else 'Default', act=lambda k=k: self.open_mapping(k), id='mapping.open')
                for k in self.controller_systems() if k in ui.definitions] or [row('No consoles with games', '', 'info')]

    def rows_ingame(self):
        g = self.ui.guide
        return [row('Guide', 'On' if g.on else 'Off', 'toggle', act=g.switch, on=g.on, id='ingame.guide',
                    detail='The Apps button opens a panel over the running game instead of leaving to Apps.'),
                *self.perf_rows(), *self.time_rows('slow', 'close', 'nopad')]

    def step_pad_rule(self, d):
        rules = list(fits.RULES)
        self.sys.prefs['pad_rule'] = rules[(rules.index(fits.rule(self.sys.prefs)) + d) % len(rules)]
        self.sys.save_prefs()

    def time_rows(self, *keys):
        """Times that a person notices, from the table in timing.py. Each has its place on a page (the user's rule)."""
        prefs = self.sys.prefs

        def change(d, key):
            timing.step(prefs, key, d)
            self.sys.save_prefs()
            self.ui.feel('move')
        return [row(timing.ALL[key][0], timing.words(key), 'cycle', adjust=lambda d, key=key: change(d, key), id='time.' + key,
                    detail=timing.HELP.get(key, '')) for key in keys]

    def times_page(self, part):
        """One part of the table as a page, with a way back to the defaults."""
        keys = tuple(timing.PARTS[part][1])
        rows = self.time_rows(*keys)
        if any(timing.now[k] != timing.USUAL[k] for k in keys):
            def reset():
                for k in keys:
                    timing.keep(self.sys.prefs, k, timing.USUAL[k])
                self.sys.save_prefs()
            rows.append(row('Reset to Default', act=reset, do='Reset', hold=CHANGE, id='time.reset'))
        return rows

    def rows_timing(self):
        return self.times_page(0)

    def rows_timeouts(self):
        return self.times_page(1)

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
        self.push('Add Controller' if controllers else 'Add a device', rows, leave=blue.stop_search)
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
        rows = [row('Full-Screen View', act=ui.open_padview)] if path and path == ui.active_pad else []
        shell = choose('Shell Color', 'shell', nintendo.SHELLS)
        rows.append(shell)
        if kind in ('left', 'right', 'pair'):
            rows.append(row('Joy-Cons', '', 'header'))
            if kind == 'pair':
                rows += [row('Separate Joy-Cons', act=lambda: c.split_pair(path), do='Separate', hold=CHANGE,
                              detail='For two players, each holding one sideways. Holding SL and SR on one of them does the same.')
                         if path else row('Mode', 'Paired', 'info')]
            elif path:
                for other in c.partners(path):
                    rows.append(row(f'Combine with {other.name}', act=lambda o=other.path: c.join_with(path, o), do='Combine', hold=CHANGE,
                                    detail='Both become one controller. Holding L on one and R on the other does the same.'))
                if not c.partners(path):
                    rows.append(row('Pair Second Joy-Con', act=lambda: self.open_pair_switch(True)))
        rows.append(row('Lights', '', 'header'))
        lights = choose('Player Lights', 'lights', nintendo.LIGHT_CHOICES)
        rows.append(lights)
        if kind in ('right', 'pair', 'pro'):
            rows.append(choose('Home Button Light', 'home', ('On', 'Off')))
        if path and not nintendo.lights_writable(nintendo.halves(path)[-1]):
            lights['detail'] = 'The lights need a permission that comes with an Omnix system update.'
        rows += [row('Sticks, Motion & Vibration', '', 'header'), row('Sensitivity', self.sensitivity_words(key), act=lambda: self.open_sensitivity(key)),
                 choose('Motion in Games', 'motion', ('On', 'Off'))]
        if path and kind != 'retro':
            at = nintendo.calibrated(path)
            rows.append(row('Calibrate Motion', time.strftime('%b %-d', time.localtime(at)) if at else 'Not yet',
                            act=lambda: self.open_calibration(path)))
        options = c.options(key)
        rows.append(choose('Vibration Strength', 'vibration', bitdo.STRENGTHS, lambda n, v: c.set_option(key, n, v),
                           options['vibration']))
        if path:
            rows.append(row('Test Vibration', act=lambda: ui.feel.identify(path), do='Vibrate'))
        if path and any(dualsense.address(h) for h in nintendo.halves(path)):
            level, charging = nintendo.battery(path)
            rows += [row('Bluetooth', '', 'header'),
                     row('Battery', 'Not reported' if level is None else f'{level} %' + (' · Charging' if charging else ''), 'info'),
                     choose('Auto Power Off', 'idle', bitdo.IDLE, lambda n, v: c.set_option(key, n, v), options['idle']),
                     row('Power Off Controller', 'Both Joy-Cons' if kind == 'pair' else '', act=lambda: c.turn_off(path),
                         do='Power Off', hold=CHANGE)]
        rows += [row('Controller', '', 'header'), row('Button Reference', act=self.open_guide)]
        return rows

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
        self.push('Calibrate Motion', rows, leave=leave, paint='calibrate', height=290)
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
                out.append(row('Identify', act=lambda: self.ui.feel.identify(live.path), do='Vibrate'))
                out.append(firmware_row(self, key))
            out += [row('Controller', '', 'header'), row('Model', record.get('model', ''), 'info'),
                   row('Connection', c.link(live.path)['link'] if live else 'Not connected', 'info')]
            if not live:
                out.append(row('Forget Controller', hold=CHANGE, id='controllers.forget',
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
        r = row('Overlay Color', now, 'cycle', adjust=step)
        r['tag'] = TAGS[now]
        r['ps5'] = 'DualSense' in record.get('model', '')
        r['switch'] = nintendo.model_kind(record.get('model', ''))
        return r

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
            return named + [row('Full-Screen View', act=ui.open_padview), *self.rows_pad(key, ui.active_pad),
                            row('Button Reference', act=self.open_guide)]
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
        rows = [choose('Shell Color', 'shell', SHELLS), row('Sensitivity', self.sensitivity_words(key), act=lambda: self.open_sensitivity(key)),
                row('Back buttons', '', 'header')]
        rows += [choose(side, side, PADDLE_ACTIONS) for side in ('L4', 'R4')]
        rows += [choose(side + ' in Games', 'game_' + side, bitdo.GAME) for side in ('L4', 'R4')]
        still = bitdo.stays_still(record)
        rows += [row('Vibration', '', 'header'), row('Vibration Strength', 'Not available', 'info', detail='This controller vibrates only through its own wireless receiver, not over Bluetooth.') if still
                 else choose('Vibration Strength', 'vibration', bitdo.STRENGTHS)]
        if path and not still:
            rows.append(row('Test Vibration', act=lambda: ui.feel.identify(path), do='Vibrate'))
        if blue:
            rows += [row('Bluetooth', '', 'header')]
            if path:
                level = c.link(path)['battery']
                rows.append(row('Battery', 'Not reported' if level is None else f'{level} %', 'info'))
            rows.append(choose('Auto Power Off', 'idle', bitdo.IDLE))
            if path:
                rows.append(row('Power Off Controller', act=lambda: c.turn_off(path), do='Power Off', hold=CHANGE))
        return rows

    def sensitivity_words(self, key):
        import sensitivity
        now = self.ui.controllers.sensitivity(key)
        if now == {**now, **sensitivity.DEFAULTS}:
            return 'Default'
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
            out += [row('Reset to Default', act=lambda: c.set_sensitivity(key), do='Reset', hold=CHANGE)]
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
        mute = choose('Mute Button', 'mute', PS5_ACTIONS['mute'])
        if now['mute'] == 'Microphone':
            mute['detail'] = 'Press to mute the microphone. Hold to mute all sound.'
        import bitdo
        level = c.options(key)['vibration']
        names = list(bitdo.STRENGTHS)

        def louder(d):
            c.set_option(key, 'vibration', names[(names.index(level) + d) % len(names)])
            ui.feel('move')
        strength = row('Vibration Strength', level, 'cycle', adjust=louder)
        rows = [row('Full-Screen View', act=ui.open_padview), firmware_row(self, key),
                choose('Shell Color', 'shell', padps.SHELLS)]
        if not pad:
            rows.append(row('Lights, Triggers, Touchpad', 'Not available', 'info'))
        else:
            lit = choose('Light Bar', 'light', dualsense.LIGHTS)
            rgb = dualsense.colour({**now, 'brightness': 'High'}, c.names().get(key, {}).get('color', 'Blue'), pad.state)
            lit['tag'], lit['ps5'] = tuple(v / 255 for v in rgb), True
            # the stored words stay: the bridge reads them in a game
            shake = choose('Triggers in Games', 'shake', ('As chosen', 'Shake with the game'))
            shake['value'] = {'As chosen': 'As Set', 'Shake with the game': 'Follow Vibration'}[shake['value']]
            rows += [row('Lights', '', 'header'), lit, choose('Light Brightness', 'brightness', dualsense.BRIGHTNESS),
                     choose('Player Lights', 'players', dualsense.PLAYER_LIGHTS),
                     row('Adaptive Triggers', '', 'header'),
                     choose('L2 Trigger', 'l2', dualsense.TRIGGERS), choose('R2 Trigger', 'r2', dualsense.TRIGGERS),
                     shake,
                     row('Sticks & Vibration', '', 'header'),
                     row('Sensitivity', self.sensitivity_words(key), act=lambda: self.open_sensitivity(key)),
                     strength,
                     row('Touchpad & Buttons', '', 'header'),
                     choose('Touchpad Navigation', 'touch', ('On', 'Off')),
                     choose('Touchpad Button', 'press', PS5_ACTIONS['press']),
                     mute]
            if edge:
                rows += [choose('Left Fn', 'fn1', PS5_ACTIONS['fn1']), choose('Right Fn', 'fn2', PS5_ACTIONS['fn2'])]
        if edge:
            rows += [row({'L4': 'Left Back Button', 'R4': 'Right Back Button'}[side], action_name(prefs.get('paddle_' + side, default)),
                         'cycle', adjust=cycle('paddle_' + side, PADDLE_ACTIONS, default))
                     for side, default in PADDLE_DEFAULTS.items()]
        if pad:
            rows.append(row('Motion and sound', '', 'header'))
        if pad:
            rows.append(choose('Motion in Games', 'motion', ('On', 'Off')))
        if pad and not pad.wireless:  # Linux has no sound over Bluetooth for this controller
            rows += [choose('Menu Sound Output', 'speaker', ('TV', 'Controller')),
                     choose('Controller Volume', 'volume', dualsense.VOLUMES)]
        rows += [row('Controller', '', 'header'), row('Button Reference', act=self.open_guide)]
        if pad and pad.wireless:
            rows += [choose('Auto Power Off', 'idle', dualsense.IDLE),
                     row('Power Off Controller', act=lambda: c.turn_off(path), do='Power Off', hold=CHANGE)]
        if pad and pad.firmware:
            rows.append(row('Firmware Build', pad.firmware, 'info'))
        return rows

    def shoulders(self):
        from gamepad import PROFILES
        return PROFILES[self.ui.profile]['shoulder'].replace(' / ', ' + ')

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
        self.push('Button Reference', lambda: rows)
