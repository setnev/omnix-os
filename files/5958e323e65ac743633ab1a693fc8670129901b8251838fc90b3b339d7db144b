"""The Guide: a panel at the right over a running game, for what is wanted without leaving it.

Five tabs (Session, Quick, Performance, Controllers, Media) of rows. Everything a row does goes through what the launcher
already has: the Quick Menu's settings and Security Levels, the performance profiles, the Control Center, the saves.
Off until it is switched on in Control Center › Games; off, nothing here is ever reached.

It opens only over a game that Omnix started, whose window it knows and whose controllers it could take over (see
guide_input.Lease). In every other case the menus open that always did."""
import subprocess
import sys
import time
from collections import deque
from pathlib import Path

from gi.repository import GLib

import guide_session as session
import profiles
import saves as save_data
from controller_slots import scan_controllers
from guide_input import CLOSED, Lease
from shell_data import duration
from system_settings import FPS_LIMITS, OVERLAY
import timing

VERSION = 1            # of the preference
TABS = (('session', 'Session'), ('quick', 'Quick'), ('performance', 'Performance'), ('controllers', 'Controllers'), ('media', 'Media'))
X, Y, W, H = 752, 30, 476, 660   # the panel, inside what every television shows
BODY, GAP, ROW = 242, 8, 48      # where the rows begin, the space between them, and their height
IX, IW = X + 24, W - 48          # the rows
METRICS = 172                    # the height of the readings
# Rows that do the same as a named button elsewhere are that button: the same Security Level, hold time and approval
SAME = {'resume': 'game.resume', 'restart': 'game.restart', 'close': 'game.close', 'force': 'game.close', 'volume': 'sound.volume',
        'mute': 'sound.mute', 'output': 'sound.output', 'overlay': 'overlay', 'fps': 'fps', 'center': 'menu.sysset', 'home': 'menu.home',
        'backup': 'saves.backup'}
STEPPED = ('volume', 'overlay', 'fps')  # A unlocks them, then left and right change them


def switched_on(prefs):
    saved = prefs.get('guide')
    return isinstance(saved, dict) and saved.get('version') == VERSION and saved.get('on') is True


def cell(ident, label, value='', kind='row', why='', h=ROW, **more):
    """One row, or one part of a row. why: it cannot be used now, and this is the reason."""
    return {'id': ident, 'label': label, 'value': value, 'kind': kind, 'why': why, 'h': h, **more}


SHOWN = ('metrics', 'text', 'pad', 'shots', 'space')  # kinds that only show something


def place(lines, x=IX, y=BODY, w=IW, gap=GAP):
    """Where every cell goes: [(id, kind, x, y, w, h, cell)]. Cells of one line share its width."""
    out = []
    for line in lines:
        wide = (w - gap * (len(line) - 1)) / len(line)
        for i, c in enumerate(line):
            out.append((c['id'], c['kind'], x + i * (wide + gap), y, wide, c['h'], c))
        y += max(c['h'] for c in line) + (gap if line[0]['kind'] != 'space' else 0)
    return out


class Guide:
    def __init__(self, ui):
        self.ui = ui
        self.lease = Lease(lambda *news: GLib.idle_add(self.news, *news, priority=GLib.PRIORITY_DEFAULT))
        self.token = None        # of the lease that is ours
        self.coming = None       # (run, tab, focus, when) while the controllers are being taken over
        self.tab, self.at, self.adjust = 'session', {}, False
        self.back = None         # where Back in the Control Center leads: {'run', 'tab', 'at', 'page', …}
        self.child = False       # the Apps menu was opened from here
        self.shooting = False    # hidden for a picture
        self.lost = False        # the controller that opened it is gone
        self.timer, self.look = 0, None
        self.checked = None      # (run, pad, whether it is read past us, when)
        self.facts = session.Facts(GLib.idle_add, self.known)
        self.times = deque(maxlen=200)  # (seconds from the button to the first picture, of which waiting for the pads)
        self.lease.strict = self.on

    # ----- the preference -----
    @property
    def on(self):
        return switched_on(self.ui.shell.sys.prefs)

    def switch(self):
        sys_ = self.ui.shell.sys
        sys_.prefs['guide'] = {'version': VERSION, 'on': not self.on}
        sys_.save_prefs()
        self.lease.strict = self.on

    def note(self, *words):
        """One line per change of state in the journal: no names of games, people or devices."""
        print('Guide:', *words, file=sys.stderr, flush=True)

    # ----- opening -----
    def composited(self):
        """Whether a see-through window can lie over the game at all."""
        screen = self.ui.window.get_screen()
        return screen.is_composited() and screen.get_rgba_visual() is not None

    def refusal(self):
        """Why the Guide cannot be shown over what is running, or ''."""
        ui, run = self.ui, self.ui.running
        if ui.external != 'game' or not run:
            return 'no game of ours is in front'
        if run['process'] is None or run['process'].poll() is not None:
            return 'the game has ended'
        if not run['window']:
            ui.capture_game()
        if not run['window']:
            return 'the window of the game is not known'
        if not self.composited():
            return 'nothing can lie over the game here'
        if not ui.active_pad:
            return 'no controller'
        if not run.get('bridge'):
            known = self.checked
            if not known or known[:2] != (run['id'], ui.active_pad) or time.monotonic() - known[3] > 20:
                known = self.checked = (run['id'], ui.active_pad, session.reads_raw(run['process'].pid, ui.active_pad), time.monotonic())
            if known[2]:
                return 'the game reads the controller by itself'
        return ''

    def showing(self):
        """The Guide is up, also under a question that it asked."""
        return self.ui.overlay == 'guide' or self.ui.overlay in ('pick', 'lock', 'textentry') and self.ui.shell.over_page() == 'guide'

    def take(self, tab):
        """The Guide button ('session') or the Quick Menu's ('quick') was pressed. False: do what was always done."""
        self.lease.strict = self.on
        if not self.on:
            return False
        if self.coming or self.shooting:
            return True
        if self.showing():
            if tab == 'session' or self.ui.overlay == 'guide' and self.tab == 'quick':
                self.resume()
            else:
                self.ui.overlay = 'guide'
                self.turn('quick')
            return True
        if self.ui.external != 'game' or not self.ui.running or self.ui.hud_active():
            return False
        why = self.refusal()
        if why:
            self.note('not shown,', why)
            return False
        self.ask_for_pads(tab)
        return True

    def ask_for_pads(self, tab, focus=None):
        run = self.ui.running
        self.coming = (run, tab, focus, time.monotonic())
        self.token = self.lease.request(self.ui.active_pad, run.get('gate'))

    def news(self, token, what, detail):
        """From the controller thread, by way of the main loop."""
        if token != self.token and what != 'closed':
            return False  # about an earlier one
        if what == 'open' and self.coming:
            self.appear(detail)
        elif what == 'denied':
            coming, self.coming, self.token = self.coming, None, None
            self.note('not shown,', detail)
            if coming and self.ui.running is coming[0] and self.ui.external == 'game' and not self.ui.hud_active() and self.ui.active_pad:
                self.ui.usual_menu('quick' if coming[1] == 'quick' else 'center')
        elif what in ('lost', 'found'):
            self.lost = what == 'lost'
            if self.lost:
                GLib.timeout_add(int(timing.now['nopad'] * 1000), self.alone)
            self.redraw()
        return False

    def appear(self, waited):
        run, tab, focus, since = self.coming
        self.coming = None
        ui = self.ui
        if ui.running is not run or ui.external != 'game':
            self.settle()
            return
        ui.show_hud()
        self.child = self.lost = False
        self.asked_at = (since, waited)
        self.open(tab, focus)

    def open(self, tab, focus=None):
        ui, s = self.ui, self.ui.shell.sys
        self.at, self.adjust = {}, False
        self.facts.start(ui.running and ui.running['id'])
        self.facts.data.pop('saves', None)  # it may have saved since the last look
        ui.overlay = 'guide'
        self.turn(tab)
        if focus:
            self.at[tab] = focus
        s.load_audio()
        s.load_network()
        s.load_bluetooth()
        if not self.timer:
            self.timer = GLib.timeout_add(1000, self.tick)

    def listens(self):
        """The controller that moves the Guide, for its button bar."""
        lease = self.lease
        return lease.owner if lease.owner in lease.present else self.ui.active_pad

    def painted(self):
        """The first picture after opening."""
        since = getattr(self, 'asked_at', None)
        if since:
            self.asked_at = None
            self.times.append((time.monotonic() - since[0], since[1]))
            self.note(f'shown after {1000 * self.times[-1][0]:.0f} ms, {1000 * since[1]:.0f} of them for the controllers')

    # ----- closing -----
    def resume(self):
        """Back to the game, which never stopped."""
        ui, run = self.ui, self.ui.running
        self.adjust = False
        if not run:
            ui.overlay = ui.shell.page
        else:
            if run['closing'] and run.get('asked'):
                run['closing'] = False  # it was only asked to close: maybe it has a question of its own on the screen
            ui.resume_game()
        self.settle()
        ui.area.queue_draw()

    def settle(self):
        """After anything that may have changed what is on the screen: the game gets its controllers back unless something of ours still
        needs them."""
        ui, back = self.ui, self.back
        if back and (ui.running is not back['run'] or ui.external or ui.shell.page != back['page']):
            self.back = None
        if self.coming:
            if ui.running is self.coming[0] and ui.external == 'game':
                return
            self.coming = None
        if not ui.hud_active():
            self.child = False
        if self.token and not (ui.hud_active() or self.back or self.shooting):
            self.lease.release(self.token)
            self.token = None

    def ended(self, run):
        """The game is over, however that came: nothing that was asked or shown about it counts any more."""
        if gate := run.get('gate'):
            self.lease.forget(gate)
        if self.showing():
            self.ui.overlay = self.ui.shell.page
        self.adjust = self.shooting = self.lost = False
        self.facts.start(None)
        self.settle()

    def alone(self):
        """Every controller has been gone for a while. The keyboard only works in the launcher's own window: bring it up."""
        ui = self.ui
        if self.lost and not ui.active_pad and ui.hud_on and self.showing() and ui.running:
            ui.overlay = 'guide'
            ui.capture_game()
            ui.restore()
            self.settle()
            ui.message('No controller. Arrow keys, Enter and Esc work here.', 8)
        return False

    def pad_changed(self):
        """Another controller took over because the first one is gone."""
        if self.token and self.lost:
            self.lease.own(self.token, self.ui.active_pad)
            self.lost = False
            self.redraw()

    # ----- what is live -----
    def tick(self):
        if not self.showing():
            self.timer = 0
            return False
        self.read()
        run = self.ui.running
        look = (self.ui.shell.clock(), run and int(time.monotonic() - run['started']) // 60, run and run['closing'], self.tab)
        late = self.tab == 'performance' and time.monotonic() - self.facts.at('perf') > 2  # else every new reading draws it (known)
        if look != self.look or late:
            self.look = look
            self.redraw()
        return True

    def read(self):
        """What the tab in front shows and nobody else reads."""
        sh, run = self.ui.shell, self.ui.running
        if self.tab == 'performance':
            self.facts.read('perf', sh.sys.sample_perf)
        elif self.tab == 'controllers':
            self.facts.read('pads', lambda: [(pad, self.ui.controllers.link(pad.path)) for pad in scan_controllers()])
            if run and run.get('gate'):
                self.facts.read('players', run['gate'].who)
        elif self.tab == 'media':
            self.facts.read('shots', session.newest)
            if run and 'saves' not in self.facts.data:
                self.read_saves(run)

    def read_saves(self, run):
        sh = self.ui.shell
        console, game = self.ui.console_name(run['system']), run['game']

        def job():
            names = sh.save_lookup()
            some = session.own_saves(save_data.scan(lambda c, ident: names.get((c, ident))), console, game)
            return some, session.last_backup(some)
        self.facts.read('saves', job)

    def known(self, name):
        if self.showing():
            if name == 'perf':  # every second: only the numbers
                if self.tab == 'performance':
                    self.redraw((IX, BODY, IW, METRICS))
            else:
                self.redraw()

    def redraw(self, part=(X - 12, Y - 12, W + 24, H + 24)):
        """Only the panel, or this part of it: the rest of the screen is the game's."""
        ui = self.ui
        if ui.hud_on and ui.overlay == 'guide' and not ui.shell.drawers_moving:
            (x, y, w, h), k, (ox, oy) = part, ui.screen.scale, ui.screen.origin
            ui.area.queue_draw_area(int(ox + x * k), int(oy + y * k), int(w * k) + 2, int(h * k) + 2)
        else:
            ui.area.queue_draw()

    # ----- the rows -----
    def lines(self):
        return getattr(self, 'lines_' + self.tab)()

    def lines_session(self):
        run = self.ui.running
        if not run:
            return [[cell('none', 'No active game', 'Start a game, then press this button again.', 'text', h=60)],
                    [cell('home', 'Go to Home', icon='home')]]
        busy = 'The game is closing.' if run['closing'] else ''
        out = [[cell('resume', 'Back to the game' if run['closing'] else 'Resume game', icon='play')],
               [cell('shot', 'Take a screenshot', icon='shot', why=session.can_capture())],
               [cell('center', 'Control Center', 'All settings', 'link', icon='sysset')],
               [cell('apps', 'Apps', 'Search, switch user, power', 'link', icon='grid')],
               [cell('home', 'Go to Home', 'The game keeps running', 'link', icon='home')],
               [cell('gap', '', kind='space', h=10)],
               [cell('restart', 'Restart game', icon='refresh', why=busy), cell('close', 'Close game', icon='close', why=busy)]]
        if run.get('refused') and not run['closing']:
            out.append([cell('force', 'Force close', 'It did not close when asked', icon='warning')])
        return out

    def live_overlay(self):
        """'' when a change of the overlay or frame limit reaches the running game, else what to say about it."""
        run = self.ui.running
        return '' if run and run.get('wrapped') else 'From the next start'

    def overlay_cells(self):
        s = self.ui.shell.sys
        later = self.live_overlay()
        level, fps = s.prefs.get('overlay', 0), s.prefs.get('fps', 0)
        return (cell('overlay', 'Overlay', OVERLAY[level] if level < len(OVERLAY) else '…', 'step', note=later, icon='overlay'),
                cell('fps', 'Frame limit', s.fps_label(), 'step', note=later, icon='fps', on=fps))

    def lines_quick(self):
        s = self.ui.shell.sys
        a, n, b = s.audio, s.network, s.bluetooth
        silent = '' if a['volume'] is not None else 'No sound output was found.'
        wired = any(w.get('state') == 'connected' for w in n['wired'])
        joined = (n.get('wifi') or {}).get('connection')
        blue = 'No adapter' if b['present'] is False else 'On' if b['powered'] else 'Off'
        return [[cell('volume', 'Volume', '—' if silent else f"{a['volume']} %", 'slider', silent, 60, on=min(100, a['volume'] or 0) / 100,
                      icon='mute' if a['muted'] else 'sound')],
                [cell('mute', 'Mute', 'On' if a['muted'] else 'Off', 'toggle', silent, on=a['muted'], icon='mute')],
                [cell('output', 'Sound output', s.sink_label(), 'link', '' if a['sinks'] else 'No sound output was found.', icon='output')],
                [self.overlay_cells()[0]],
                [cell('network', 'Network', 'Cable' if wired else 'Wi-Fi · ' + joined if joined else 'Not connected', 'link', icon='wifi')],
                [cell('bluetooth', 'Bluetooth', blue, 'link', icon='bluetooth')],
                [cell('to-performance', 'Performance', icon='performance'), cell('to-controllers', 'Controllers', icon='controllers')]]

    def in_effect(self):
        """(the profile that was chosen, what the chip runs at because of it, what waits for the next start)."""
        p, run = self.ui.shell.profiles, self.ui.running
        want = p.values(p.current)
        if p.error:
            now = 'Could not be set'
        elif not p.actual or p.applied != p.target():
            now = 'Being set…'
        else:
            now = f'{p.actual[0]}–{p.actual[1]} MHz · {profiles.CPU.get(p.actual[2], p.actual[2])}'
        later = ''
        if p.has_units() and run and run.get('units') and run['units'] != want['units']:
            later = f"{want['units']} graphics units from the next start, {run['units']} now"
        return profiles.NAMES[p.current], now, later

    def lines_performance(self):
        return [[cell('metrics', '', kind='metrics', h=METRICS)],
                [cell('p-' + name, profiles.NAMES[name], kind='profile', h=56) for name in profiles.IDS],
                [cell('effect', '', kind='text', h=40)],
                [*self.overlay_cells()],
                [cell('set-performance', 'Performance settings', 'Control Center', 'link', icon='sysset')]]

    def lines_controllers(self):
        found = self.facts.get('pads')
        pads = found if found is not None else [(pad, {}) for pad in self.ui.controllers.connected]
        out = [[cell('pad-' + str(i), pad.name, kind='pad', h=58, pad=pad, link=link)] for i, (pad, link) in enumerate(pads[:4])]
        if not out:
            out = [[cell('none', 'No controller connected', 'Switch one on, or pair a new one.', 'text', h=60)]]
        return out + [[cell('pair', 'Pair a controller', 'Control Center', 'link', icon='bluetooth')],
                      [cell('players', 'Players, buttons and vibration', 'Control Center', 'link', icon='controllers')]]

    def lines_media(self):
        run = self.ui.running
        known = self.facts.get('saves')
        if not run:
            words = ('No active game', '')
        elif known is None:
            words = ('Looking for its saves…', '') if (self.facts.game, 'saves') in self.facts.busy else ('Its saves could not be read', '')
        elif not known[0]:
            words = ('No save file of its own found', 'It may use a memory card or the emulator’s own folder.')
        else:
            words = ('Saved in the game ' + self.when(max(s['mtime'] for s in known[0])),
                     'Last backup ' + (self.when(known[1]) if known[1] else '· none yet'))
        return [[cell('shot', 'Take a screenshot', icon='shot', why=session.can_capture())],
                [cell('shots', '', kind='shots', h=106, shots=self.facts.get('shots'))],
                [cell('saved', *words, 'text', h=44)],
                [cell('backup', 'Back up its saves', 'After you close the game', icon='saves',
                      why='A save can change while the game runs. Close the game first, then back it up under Save data.')],
                [cell('saves', 'Save data', 'All saves and backups', 'link', icon='saves')]]

    def when(self, stamp):
        then, now = time.localtime(stamp), time.localtime()
        hour = '%H:%M' if self.ui.shell.theme['clock24'] else '%-I:%M %p'
        if then[:3] == now[:3]:
            return time.strftime('today at ' + hour, then)
        return time.strftime('on %-d %B at ' + hour if then[0] == now[0] else 'on %-d %B %Y', then)

    def items(self):
        return place(self.lines())

    def focusable(self):
        return [i for i in self.items() if i[1] not in SHOWN]

    def current(self, items=None):
        """The cell in focus: where it was left on this tab, else the first one."""
        items = self.focusable() if items is None else items
        found = next((i for i in items if i[0] == self.at.get(self.tab)), None) or (items[0] if items else None)
        if found:
            self.at[self.tab] = found[0]
        return found

    def mark(self):
        """For Console.focus_signature: changes whenever the focus does."""
        return self.tab, self.at.get(self.tab), self.adjust

    def button(self, ident):
        """The button (id, name, level) behind a row, as shell.BUTTONS knows it."""
        from shell import BUTTONS
        return BUTTONS['profile.' + ident[2:] if ident.startswith('p-') else SAME.get(ident, 'press.select')]

    def focused_button(self):
        now = self.current()
        if not now or self.adjust or now[6]['why'] or now[0] == 'p-' + self.ui.shell.profiles.current:
            return None  # A changes nothing here
        return self.button(now[0])

    # ----- input -----
    def turn(self, tab):
        self.tab, self.adjust = tab, False
        self.current()
        self.read()
        self.ui.area.queue_draw()

    def action(self, action):
        items = self.focusable()
        now = self.current(items)
        if self.adjust:
            if action in ('left', 'right') and now:
                self.step(now[0], 1 if action == 'right' else -1)
            elif action in ('play', 'back', 'up', 'down', 'center'):
                self.adjust = False
                if action in ('up', 'down'):
                    self.action(action)
            return
        if action in ('previous', 'next'):
            names = [t for t, _ in TABS]
            self.turn(names[(names.index(self.tab) + (1 if action == 'next' else -1)) % len(names)])
        elif action in ('back', 'center'):
            self.resume()
        elif action == 'activity':
            self.take('quick')
        elif action in ('up', 'down', 'left', 'right') and now:
            plain = [i[:6] for i in items]
            self.at[self.tab] = self.ui.shell.nearest(plain, plain[items.index(now)], action)[0]
        elif action == 'play' and now:
            self.press(now[0])

    def click(self, value):
        """The mouse: a tab or a row."""
        if value in dict(TABS):
            self.turn(value)
            return
        self.at[self.tab], self.adjust = value, False
        self.ui.press()

    def press(self, ident):
        """A row was chosen. What can be done is looked at again: the picture may be a moment old."""
        ui = self.ui
        now = next((i[6] for i in self.focusable() if i[0] == ident), None)
        if not now:
            return
        if now['why']:
            ui.feel('error')
            ui.message(now['why'], 5)
        elif ident in STEPPED:
            self.adjust = True
        elif ident.startswith('p-'):
            if ident[2:] in profiles.IDS and ident[2:] != ui.shell.profiles.current:
                ui.shell.profiles.select(ident[2:])
        elif ident.startswith('to-'):
            self.turn(ident[3:])
        else:
            getattr(self, 'do_' + ident.replace('-', '_'))()

    def step(self, ident, d):
        s = self.ui.shell.sys
        if ident == 'volume' and s.audio['volume'] is not None:
            s.set_volume(s.audio['volume'] + 5 * d)
            self.check_sound('volume', s.audio['volume'])
        elif ident == 'overlay':
            s.set_perf('overlay', max(0, min(len(OVERLAY) - 1, s.prefs.get('overlay', 0) + d)))
        elif ident == 'fps':
            fps = s.prefs.get('fps', 0)
            i = FPS_LIMITS.index(fps) if fps in FPS_LIMITS else 0
            s.set_perf('fps', FPS_LIMITS[max(0, min(len(FPS_LIMITS) - 1, i + d))])

    def check_sound(self, what, wanted):
        """Read back what the sound system made of a change, a moment after the last one."""
        self.heard = getattr(self, 'heard', 0) + 1
        turn, s = self.heard, self.ui.shell.sys

        def compare():
            if turn == self.heard and self.showing() and s.audio[what] != wanted:
                self.ui.feel('error')
                self.ui.message('The sound system did not take the change.', 5)

        def later():
            if turn == self.heard:
                s.load_audio(compare)
            return False
        GLib.timeout_add(500, later)

    # ----- what the rows do -----
    def do_resume(self):
        self.resume()

    def do_shot(self):
        self.shoot()

    def shoot(self):
        """A picture of the game, without the Guide on it. The game keeps waiting for its controllers until it is taken."""
        ui, run = self.ui, self.ui.running
        why = session.can_capture()
        if why or not ui.hud_on:
            ui.message(why or 'Take it from inside the game.', 5)
            return
        self.shooting, self.adjust = True, False
        ui.overlay = None
        ui.hide_hud()

        def taken(path):
            self.shooting = False
            if ui.running is run and ui.external == 'game':
                ui.toast('Screenshot saved to Pictures › Screenshots' if path else 'The screenshot could not be saved.')
            self.settle()

        def go():
            if self.shooting and not ui.capture_screen(taken):
                taken(None)
            return False
        GLib.timeout_add(200, go)  # the window has to be off the screen first

    def do_center(self):
        self.to_center()

    def do_network(self):
        self.to_center('network')

    def do_bluetooth(self):
        self.to_center('bluetooth')

    def do_set_performance(self):
        self.to_center('performance')

    def do_pair(self):
        self.to_center('bluetooth')

    def do_players(self):
        self.to_center('controllers')

    def do_saves(self):
        self.to_center(page='saves')

    def do_apps(self):
        """The Apps menu over the game, as before; Back comes here again."""
        ui = self.ui
        ui.center_from_game = True
        ui.menu('center')
        self.child = True

    def apps_back(self):
        if not (self.child and self.ui.hud_on and self.ui.running):
            return False
        self.child = False
        self.ui.center_from_game = False
        self.ui.overlay = 'guide'
        return True

    def do_home(self):
        ui = self.ui
        if ui.external == 'game':
            ui.capture_game()
        ui.restore()
        ui.shell.go('home')
        self.settle()

    def do_mute(self):
        s = self.ui.shell.sys
        s.toggle_mute()
        self.check_sound('muted', s.audio['muted'])

    def do_output(self):
        a, s = self.ui.shell.sys.audio, self.ui.shell.sys
        self.ui.shell.pick('Sound output', [(x['label'], '', x['name']) for x in a['sinks']], a['default'], s.set_sink)

    def do_restart(self):
        self.ask('restart')

    def do_close(self):
        self.ask('close')

    def do_force(self):
        self.ask('force')

    # ----- closing the game -----
    def ask(self, what):
        """The question after the hold. The answer is for the game it was asked about and for no other."""
        ui, run = self.ui, self.ui.running
        if not run or run['closing']:
            return
        name = run['game'].get('name', 'the game')
        label, detail = {'restart': ('Restart game', 'It is asked to close, then starts again. Progress you have not saved is lost.'),
                         'close': ('Close game', 'It is asked to close. Progress you have not saved is lost.'),
                         'force': ('Force close', 'It is stopped at once. Progress you have not saved is lost.')}[what]

        def done(yes):
            if yes and ui.running is run and not run['closing']:
                if what == 'force':
                    ui.force_close(run)
                else:
                    ui.ask_to_close(run, what == 'restart')
        ui.shell.pick({'restart': f'Restart {name}?', 'close': f'Close {name}?', 'force': f'Force {name} to close?'}[what],
                      [('Cancel', '', False), (label, '', True)], False, done, detail, secs='normal', id='end.' + what)
        ui.shell.picker['current'] = None  # no check mark: nothing is set here

    def not_closed(self, run, restart, forced=False):
        """The game was asked and is still there. Nothing more happens to it unless somebody says so."""
        ui = self.ui
        if ui.running is not run:
            return False
        waiting = run['closing']   # nobody went back to the game meanwhile
        run['closing'], run['refused'] = False, True
        run.pop('restart', None)
        if not waiting or not self.showing():
            return False
        ui.overlay = 'guide'
        name = run['game'].get('name', 'The game')

        def done(choice):
            if ui.running is not run or run['closing']:
                return
            if choice == 'wait':
                ui.wait_for_close(run, restart)
            elif choice == 'force':
                ui.force_close(run, restart)
            else:
                self.resume()
        ui.shell.pick(f'{name} has not closed', [('Back to the game', 'It may be asking something', 'back'), ('Keep waiting', '', 'wait'),
                                                 ('Force close' + (' and restart' if restart else ''), '', 'force')], None, done,
                      'It could not be stopped. Try again.' if forced else 'Forcing it loses progress you have not saved.',
                      secs={'force': 'risky'}, id='end.refused')
        return False

    # ----- the Control Center and back -----
    def to_center(self, category=None, page='sysset'):
        """A page of the launcher, with the way back to this tab. The controllers stay ours meanwhile."""
        ui, sh = self.ui, self.ui.shell
        run = ui.running
        self.adjust = False
        if run:
            self.back = {'run': run, 'tab': self.tab, 'at': self.at.get(self.tab), 'page': page, 'cat': category}
            if self.token:
                self.lease.own(self.token, None)
        sh.page = page
        if ui.external == 'game':
            ui.center_from_game = False
            ui.capture_game()
            ui.restore()
        if page != 'sysset':
            sh.go(page)
        elif category:
            sh.go_setting(sh.category(category))
        else:
            sh.go('sysset')
        if self.back:
            self.back['depth'] = len(sh.stack)
            ui.message('Back returns you to the game.', 5)
        self.settle()

    def step_back(self):
        """Back was pressed in the launcher. True when that led to the game and the Guide again."""
        ui, sh, back = self.ui, self.ui.shell, self.back
        if not back or ui.running is not back['run'] or ui.external or ui.overlay != back['page'] or sh.top_on:
            return False
        if back['page'] == 'sysset':
            cs = ui.console_settings
            if sh.set_adjust or cs.capture or cs.testing:
                return False
            if back['cat'] is None and not sh.overview:
                return False
            if back['cat'] and not sh.overview and (sh.cat != sh.category(back['cat']) or len(sh.stack) > back['depth']):
                return False
        ui.resume_game()
        if ui.external != 'game':
            return False  # its window is not there (yet)
        self.back = None
        if ui.active_pad:
            self.ask_for_pads(back['tab'], back['at'])
        self.settle()
        return True

    def options(self, button):
        """The Options button: the row's own hold time and Security Level, in the Control Center."""
        ui = self.ui
        self.to_center('security')
        ui.shell.open_button(button)
        self.back = self.back and {**self.back, 'depth': len(ui.shell.stack)}

    # ----- for the picture -----
    def status(self):
        """(words, whether it is a warning) under the title."""
        run = self.ui.running
        if not run:
            return 'No active game', False
        if self.lost:
            return 'Controller disconnected', True
        if run['closing']:
            return ('Restarting…' if run.get('restart') else 'Closing…'), True
        played = time.monotonic() - run['started']
        return 'Running · ' + (duration(played) if played >= 60 else 'less than a minute'), False

    def closed(self):
        return self.lease.state == CLOSED
