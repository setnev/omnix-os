"""Developer Mode and its console: a third group in the list of the Control Center, for the administrator who turned it on.

On System › About Omnix with Model selected: hold the upper button (Y, △) and press Menu (+, Options) twelve times in time. The same turns
it off again, which hides the pages and the colors of the logo and touches nothing that was changed meanwhile."""
import time

import brand
import gamedata
import profiles
import timing
import updates
from gi.repository import GLib
from pages import CHANGE, GROUPS, MAJOR, row
from shell_data import duration

PRESSES = 12
NAME = 'omnix-dev'


def when(moment):
    return time.strftime('%b %-d · %H:%M', time.localtime(moment))


def many(n, one, more=None):
    return f"{n:,} {one if n == 1 else more or one + 's'}"


class DeveloperPages:
    dev_held, dev_presses = False, ()
    dev_games = dev_sessions = None  # None: still being read

    @property
    def developer(self):
        """Only for an administrator, whoever turned it on."""
        return bool(self.sys.prefs.get('developer')) and bool(self.people.me['admin'])

    @property
    def groups(self):
        return GROUPS if self.developer else GROUPS[:2]

    # ----- the combination -----
    def on_model(self):
        r = self.focused_row() if self.ui.overlay == 'sysset' and self.stack and self.stack[-1].get('paint') == 'about' else None
        return bool(r and self.set_focus == 'rows' and r['label'] == 'Model' and self.people.me['admin'])

    def dev_press(self, action):
        """Hears every button before anything else does. True: it was part of the combination and does nothing besides."""
        if action == 'consoles-up' or not self.on_model():
            self.dev_held = False
            return False
        if action == 'consoles':
            self.dev_held, self.dev_presses = True, ()
            return True
        if not self.dev_held or action not in ('activity', 'quick-access'):
            return False
        now = time.monotonic()
        self.dev_presses = (*(t for t in self.dev_presses if now - t <= timing.now['developer']), now)
        self.ui.feel('move')
        if len(self.dev_presses) >= PRESSES:
            self.dev_presses = ()
            self.set_developer(not self.developer)
        return True

    def set_developer(self, on):
        self.sys.prefs['developer'] = on
        self.sys.save_prefs()
        self.button_cache = (0, None)
        self.finder_cache = None
        self.ui.feel('select')
        self.ui.message('Developer Mode on.' if on else 'Developer Mode off.', 5)

    # ----- the sidebar -----
    @property
    def folded(self):
        return bool(self.sys.prefs.get('sidebar_folded'))

    def folds(self):
        """Does Left fold or open the list now? Only at its top level: inside a group Left leads up to the titles."""
        return self.overview and self.set_focus == 'cats'

    def fold(self):
        self.sys.prefs['sidebar_folded'] = not self.folded
        self.sys.save_prefs()
        self.ui.feel('toggle')

    # ----- Game Data -----
    def read_games(self):
        self.ui.gamedata.games(lambda got: GLib.idle_add(self.dev_read, 'dev_games', got))

    def read_sessions(self):
        self.ui.gamedata.sessions(lambda got: GLib.idle_add(self.dev_read, 'dev_sessions', got))

    def dev_read(self, name, got):
        setattr(self, name, got if got is not None else [])
        self.ui.area.queue_draw()
        return False

    @staticmethod
    def session_state(r):
        return f"{r['result']} · {when(r['began'])}"

    def rows_gamedata(self):
        if self.dev_games is None:
            return [row('Reading…', '', 'info')]
        return [row(g['name'], many(g['sessions'], 'Session') + (f" · {many(g['crashes'], 'Crash', 'Crashes')}" if g['crashes'] else ''),
                    act=lambda g=g: self.open_gamedata(g), id='dev.game',
                    facts=[('Console', self.ui.console_name(g['system'])), ('Play Time', duration(g['seconds'])), ('Last Session', when(g['last']))])
                for g in self.dev_games] or [row('No Sessions', '', 'info')]

    def open_gamedata(self, g):
        found = {}
        self.ui.gamedata.sessions(lambda got: found.update(all=got or []) or GLib.idle_add(lambda: self.ui.area.queue_draw() and False), g['key'])

        def rows():
            if 'all' not in found:
                return [row('Reading…', '', 'info')]
            some, last = found['all'], found['all'][0] if found['all'] else {}
            out = [row('Console', self.ui.console_name(g['system']), 'info'), row('Emulator', last.get('emulator') or 'None', 'info'),
                   row('Version', last.get('version') or 'Not Detected', 'info'), row('Patch', last.get('patch') or 'Not Detected', 'info'),
                   row('Play Time', duration(g['seconds']), 'info'), row('Crashes', str(g['crashes']), 'info'), row('Sessions', '', 'header')]
            return out + [self.session_row(r, r['result'], when(r['began'])) for r in some]
        self.push(g['name'], rows)

    # ----- Session Logs -----
    def session_row(self, r, state, label=None):
        return row(label or r['name'], state, act=lambda: self.open_session(r), id='dev.session',
                   facts=[('Emulator', r['emulator'] or 'None'), ('Controller', r['controller'] or 'None'),
                          ('Length', duration(r['seconds']) if r['seconds'] is not None else 'Unknown')])

    def rows_sessions(self):
        if self.dev_sessions is None:
            return [row('Reading…', '', 'info')]
        return [self.session_row(r, self.session_state(r)) for r in self.dev_sessions] or [row('No Sessions', '', 'info')]

    def open_session(self, r):
        def rows():
            out = [row('Result', r['result'], 'info', detail=r['detail'] or '')]
            if r['code'] not in (None, 0):
                out.append(row('Exit Code', str(r['code']), 'info'))
            out += [row('Started', when(r['began']), 'info'), row('Length', duration(r['seconds']) if r['seconds'] is not None else 'Unknown', 'info'),
                    row('Emulator', r['emulator'] or 'None', 'info'), row('Version', r['version'] or 'Not Detected', 'info'),
                    row('Controller', r['controller'] or 'None', 'info'), row('Performance Profile', r['profile'] or 'None', 'info'),
                    row('Omnix Version', r['omnix'] or 'Unknown', 'info')]
            return out + [row('Log', act=lambda: self.open_log(r), id='dev.log')]
        self.push(r['name'], rows)

    def open_log(self, r):
        found = {}
        self.ui.gamedata.log(r['id'], lambda text: found.update(text=text or '') or GLib.idle_add(lambda: self.ui.area.queue_draw() and False))

        def rows():
            if 'text' not in found:
                return [row('Reading…', '', 'info')]
            if 'rows' not in found:  # the last ones first: that is where a crash is
                found['rows'] = [{**row(line[:600], '', 'info'), 'note': True} for line in reversed(found['text'].splitlines()[-300:]) if line.strip()]
            return found['rows'] or [row('No Log', '', 'info')]
        self.push('Log', rows)

    # ----- Developer Options -----
    def rows_developer(self):
        days = self.log_days()

        def keep(d):
            steps = list(gamedata.KEEP)
            self.sys.prefs['log_days'] = steps[(steps.index(days) + d) % len(steps)]
            self.sys.save_prefs()

        def delete(answer):
            if answer:
                self.ui.gamedata.delete_logs(lambda n: GLib.idle_add(lambda: self.ui.message(f"{many(n or 0, 'log')} deleted.", 4) and False))
        return [row('Keep Logs', gamedata.KEEP[days], 'cycle', adjust=keep, id='dev.keep', hold=CHANGE,
                    detail='Older logs are deleted at startup. Sessions and results stay.'),
                row('Delete All Logs', act=lambda: self.pick('Delete All Logs?', [('Cancel', '', None), ('Delete', '', 'go')], None, delete,
                                                             hold=('go',), detail='Sessions and results stay.', id='delete logs'), do='Delete', hold=MAJOR, id='dev.delete'),
                *self.time_rows('developer'),
                row('Developer Mode', 'On', act=self.leave_developer, do='Turn Off', hold=CHANGE, id='dev.off',
                    detail='Hides the Developer Console. Changes made with it stay.')]

    def leave_developer(self):
        self.set_developer(False)
        self.open_overview()

    def log_days(self):
        days = self.sys.prefs.get('log_days')
        return days if days in gamedata.KEEP and not isinstance(days, bool) else gamedata.USUAL_KEEP

    # ----- recording: called by Console -----
    def session_begins(self, run, backend):
        game, system = run['game'], run['system']
        definition = self.ui.definitions.get(system)
        emulator = definition.emulator if definition and definition.backend == backend else (backend or '').replace('retrodeck-core-', '')
        self.ui.gamedata.begin(run, key=run['key'], system=system, name=game.get('name') or '', version=self.catalog.version(system, game),
                               emulator=emulator, controller=self.ui.controller_name if self.ui.active_pad else '',
                               profile=profiles.NAMES[self.profiles.current],
                               omnix=self.news['version'] if self.news else lambda: updates.Updates().status()['version'])
