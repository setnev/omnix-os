"""Developer Mode and its console: a third group in the list of the Control Center, for the administrator who turned it on.

On System › About Omnix with Model selected: hold the upper button (Y, △) and press Menu (+, Options) twelve times in time. The same turns
it off again, which hides the pages and the colors of the logo and touches nothing that was changed meanwhile."""
import time

import brand
import gameconfig
import gamedata
import profiles
import timing
import updates
from gamepad import PROFILES
from gi.repository import GLib
from library import compatible_backend
from pages import CHANGE, GROUPS, MAJOR, row
from shell_data import duration
from storage import title_id

PRESSES = 12
NAME = 'omnix-dev'
UNSET = '·'  # a setting the config does not touch; None is the emulator's own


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
        """g: a line of the list. Everything about one game: what it is, its configs and its sessions."""
        data, key, found = self.ui.gamedata, g['key'], {}
        data.sessions(lambda got: found.update(all=got or []) or self.redraw_later(), key)
        game = self.catalog.by_key.get(key)
        if game:
            data.learn(key, g['system'], game[1]['path'], done=lambda _: self.redraw_later())

        def rows():
            some, facts = found.get('all', []), data.titles.get(key, {})
            crashes = sum(r['result'] in gamedata.BAD for r in some)
            out = [row('Console', self.ui.console_name(g['system']), 'info'), row('Serial', facts.get('serial') or 'Not Detected', 'info'),
                   row('Version', facts.get('version') or 'Not Detected', 'info'), row('Patch', facts.get('patch') or gameconfig.NO_PATCH, 'info'),
                   row('Play Time', duration(sum(r['seconds'] or 0 for r in some)), 'info'), row('Crashes', str(crashes), 'info'),
                   row('Configs', '', 'header')]
            out += [row(self.config_scope(c), self.config_state(c), act=lambda c=c: self.open_config(c, found.get('all', [])), id='dev.config')
                    for c in data.configs if gameconfig.same_game(c, key, {**facts, 'system': g['system']})]
            if game and self.emulator_of(g['system'], game[1])[0]:
                out.append(row('Add Config', act=lambda: self.add_config(key, g, facts, found.get('all', [])), do='Add', hold=CHANGE, id='dev.config.add'))
            else:
                out.append(row('Not in Library', '', 'info'))
            out.append(row('Sessions', '', 'header'))
            if 'all' not in found:
                return out + [row('Reading…', '', 'info')]
            return out + ([self.session_row(r, r['result'], when(r['began'])) for r in some] or [row('No Sessions', '', 'info')])
        self.push(g['name'], rows)

    def open_title_data(self, system, game):
        """From the Options of a game; Back leads there again."""
        key = title_id(system, game)
        self.subject = (system, game)
        self.go('sysset')
        self.cat = self.category('gamedata')
        self.load_category()
        self.open_gamedata({'key': key, 'system': system, 'name': game.get('name', '')})
        self.stack[-1]['parent'] = 'details'
        self.set_focus = 'rows'

    # ----- configs -----
    def emulator_of(self, system, game):
        """(emulator, kind) that starts this game; ('', '') for one that is a program itself."""
        if game.get('spec') or not game.get('backend'):
            return '', ''
        backend = compatible_backend(system, game['path'], game['backend'])
        definition = self.ui.definitions.get(system)
        return backend, 'core' if backend.startswith('retrodeck-core-') else definition.kind if definition else ''

    def config_for(self, key, system, backend, kind):
        """What is in force when this game starts now, and the configs it comes from."""
        data = self.ui.gamedata
        settings, used = gameconfig.settle(data.configs, key, {**data.titles.get(key, {}), 'system': system},
                                           self.ui.profile if self.ui.active_pad else '')
        return gameconfig.clean(settings, backend, kind), used

    def refresh_facts(self, system, game):
        """A config that asks for a version or a patch needs to know the ones of today: read them before the game is started."""
        data, key = self.ui.gamedata, title_id(system, game)
        facts = {**data.titles.get(key, {}), 'system': system}
        if any((c['version'] or c['patch']) and gameconfig.same_game(c, key, facts) for c in data.configs):
            data.learn(key, system, game['path'])

    @staticmethod
    def config_scope(c):
        return ' · '.join((c['version'] and 'Version ' + c['version'] or 'Any Version',
                           {'': 'Any Patch', gameconfig.NO_PATCH: 'No Patch'}.get(c['patch'], c['patch']), c['controller'] or 'Any Controller'))

    @staticmethod
    def config_state(c):
        n = len([k for k in c['settings'] if k != 'env']) + len(c['settings'].get('env', {}))
        return many(n, 'Setting') if c['on'] else 'Off'

    def add_config(self, key, g, facts, sessions):
        config = {'key': key, 'serial': facts.get('serial') or '', 'system': g['system'], 'name': g['name'], 'version': '', 'patch': '',
                  'controller': '', 'on': True, 'settings': {}}
        self.ui.gamedata.save_config(config)
        self.open_config(config, sessions)

    def open_config(self, c, sessions):
        data = self.ui.gamedata

        def save():
            data.save_config(c)
            self.ui.area.queue_draw()

        def pick_when(field, title, seen, labels=()):
            choices = [('Any', '', '')] + [(dict(labels).get(v, v), '', v) for v in dict.fromkeys([*seen, c[field]]) if v]

            def chosen(v):
                c[field] = v
                save()
            self.pick(title, choices, c[field], chosen, id='config ' + field)

        def pick_setting(name, label, choices):
            settings = c['settings']
            now = settings[name] if name in settings else UNSET

            def chosen(v):
                if v == UNSET:
                    settings.pop(name, None)
                else:
                    settings[name] = v
                save()
            self.pick(label, [('Not Set', '', UNSET)] + [(text, '', v) for v, text in choices], now, chosen, id='config setting')

        def set_variable(name, text):
            env = dict(c['settings'].get('env', {}))
            env.pop(name, None)
            if text.strip():
                env[name] = text.strip()
            c['settings'].pop('env', None)
            if env:
                c['settings']['env'] = env
            save()

        def edit_variable(name):
            self.keyboard('Value', c['settings'].get('env', {}).get(name, ''), on_done=lambda text: set_variable(name, text), hint=name, words=None)

        def new_variable():
            def named(text):
                name = text.strip().upper()
                if gameconfig.NAME.fullmatch(name):
                    GLib.idle_add(lambda: edit_variable(name) and False)  # once this keyboard has closed
                elif name:
                    self.ui.message('Name not accepted. Use KYTY_, RADV_ or MESA_.', 6)
            self.keyboard('Variable', on_done=named, hint='KYTY_…', words=None)

        def delete(answer):
            if answer:
                data.delete_config(c)
                self.pop()

        def rows():
            facts = data.titles.get(c['key'], {})
            game = self.catalog.by_key.get(c['key'])
            backend, kind = self.emulator_of(*game) if game else ('', '')
            seen = lambda field: [facts.get(field) or '', *(r[field] or '' for r in sessions)]
            out = [row('Enabled', 'On' if c['on'] else 'Off', 'toggle', act=lambda: (c.update(on=not c['on']), save()), on=c['on'], id='dev.config.on'),
                   row('Version', c['version'] or 'Any', act=lambda: pick_when('version', 'Version', seen('version')), id='dev.config.when'),
                   row('Patch', c['patch'] or 'Any', act=lambda: pick_when('patch', 'Patch', [gameconfig.NO_PATCH, *seen('patch')]), id='dev.config.when'),
                   row('Controller', c['controller'] or 'Any', act=lambda: pick_when('controller', 'Controller', PROFILES), id='dev.config.when'),
                   row('Settings', '', 'header')]
            for name, (label, choices) in gameconfig.options(backend, kind).items():
                now = dict(choices).get(c['settings'][name], 'Not Set') if name in c['settings'] else 'Not Set'
                out.append(row(label, now, act=lambda name=name, label=label, choices=choices: pick_setting(name, label, choices), id='dev.config.setting'))
            out.append(row('Variables', '', 'header'))
            out += [row(name, value, act=lambda name=name: edit_variable(name), id='dev.config.variable') for name, value in c['settings'].get('env', {}).items()]
            return out + [row('Add Variable', act=new_variable, do='Add', id='dev.config.variable.add',
                              detail='Passed to the emulator. An empty value removes it.'),
                          row('Delete Config', act=lambda: self.pick('Delete Config?', [('Cancel', '', None), ('Delete', '', 'go')], None, delete,
                                                                     hold=('go',), id='delete config'), do='Delete', hold=MAJOR, id='dev.config.delete')]
        self.push('Config', rows)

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
                    row('Emulator', r['emulator'] or 'None', 'info'), row('Serial', r['serial'] or 'Not Detected', 'info'),
                    row('Version', r['version'] or 'Not Detected', 'info'), row('Patch', r['patch'] or gameconfig.NO_PATCH, 'info'),
                    row('Configs', str(len(r['configs'].split())) if r['configs'] else 'None', 'info'),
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
        self.ui.gamedata.begin(run, key=run['key'], system=system, name=game.get('name') or '', version=self.ui.gamedata.titles.get(run['key'], {}).get('version') or self.catalog.version(system, game),
                               configs=' '.join(map(str, run.get('configs', ()))),
                               emulator=emulator, controller=self.ui.controller_name if self.ui.active_pad else '',
                               profile=profiles.NAMES[self.profiles.current],
                               omnix=self.news['version'] if self.news else lambda: updates.Updates().status()['version'])
        self.ui.gamedata.learn(run['key'], system, run['path'], run)
