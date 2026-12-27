"""Control Center › Storage › Network Drives. Pages of Shell; drives.py does the work."""
import threading
from pathlib import Path

from gi.repository import GLib

import drives
from library import CATALOG, console_definitions
from storage import human_size

CHANGE, MAJOR, NORMAL = 'risky', 'critical', 'normal'


def row(*args, **more):
    import shell  # it imports this module
    return shell.row(*args, **more)


class DrivePages:
    def init_drives(self):
        self.drive_list = drives.configured()
        self.drive_state = {}     # place -> what drives.status() found
        self.drive_busy = set()   # places, and 'draft', 'servers', 'shares'
        self.draft = None         # the drive being added or changed
        self.drive_folders = {}   # place -> names of its folders
        self.drive_servers = None

    # ----- work in the background -----
    def drive_work(self, name, job, done):
        if name in self.drive_busy:
            return
        self.drive_busy.add(name)

        def work():
            try:
                result = job()
            except Exception as error:
                result = error
            GLib.idle_add(finish, result)

        def finish(result):
            self.drive_busy.discard(name)
            if isinstance(result, Exception):
                self.ui.message(f'Network drives: {type(result).__name__}', 5)
            else:
                done(result)
            self.ui.area.queue_draw()
            return False
        threading.Thread(target=work, name='drive-' + name, daemon=True).start()
        self.ui.area.queue_draw()

    def check_drives(self, again=False):
        self.drive_list = drives.configured()
        for d in self.drive_list:
            self.drive_work(d['where'], lambda d=d: drives.status(d), lambda s, d=d: self.drive_state.__setitem__(d['where'], s))

    def drive_now(self, d):
        """How it is, in words."""
        if not d['on']:
            return 'Off'
        if d['where'] in self.drive_busy:
            return 'Checking…'
        return drives.STATES[self.drive_state.get(d['where'], {}).get('state', 'unknown')]

    def drives_label(self):
        n = len(self.drive_list)
        bad = sum(self.drive_state.get(d['where'], {}).get('state', 'ok') not in ('ok', 'off') for d in self.drive_list)
        return 'None' if not n else f'{n - bad} of {n} Connected' if bad else f'{n} Drive' + ('s' if n > 1 else '')

    def rows_drives(self):
        rows = []
        for d in self.drive_list:
            rows.append(row(d['name'], self.drive_now(d), act=lambda d=d: self.open_drive(d['where']),
                            facts=[('Server', d['server']), ('Shared Folder', d['share'])]))
        if not rows:
            rows.append(row('None', '', 'info'))
        rows.append(row('Add Network Drive', act=self.add_drive, do='Add', id='drives.add', hold=CHANGE))
        if self.drive_list:
            rows.append(row('Refresh', act=self.check_drives, do='Refresh'))
        return rows

    # ----- one drive -----
    def drive_at(self, where):
        return next((d for d in self.drive_list if d['where'] == where), None)

    def open_drive(self, where):
        def rows():
            d = self.drive_at(where)
            if not d:
                return [row('Removed', '', 'info')]
            s, busy = self.drive_state.get(where, {}), where in self.drive_busy
            out = [row('Status', self.drive_now(d), 'info')]
            if s.get('total') and not busy:
                out.append(row('Space', f"{human_size(s['free'])} free of {human_size(s['total'])}", 'meter',
                               on=(s['total'] - s['free']) / s['total']))
            out += [row('Server', d['server'], 'info'), row('Shared Folder', d['share'], 'info'),
                    row('Access', 'Read Only', 'info')]
            if d['id'] is None:
                return out + [
                    row('', '', 'header'),
                    row('Manage in Omnix', act=lambda: self.adopt_drive(d), do='Take Over', hold=MAJOR, id='drives.adopt',
                        detail='Set up outside Omnix. Location, games and password stay the same.'),
                    row('Console Folders', act=lambda: self.open_folders(where))]
            out += [row('User', d.get('user') or 'Guest', 'info')]
            if d['kind'] == 'smb':
                out.append(row('Encrypted', 'Yes' if d.get('how') == 'sealed' else 'No', 'info'))
            return out + [
                row('', '', 'header'),
                row('Use Drive', 'On' if d['on'] else 'Off', 'toggle', on=d['on'], id='drives.use',
                    act=lambda: self.drive_do(d, 'off' if d['on'] else 'on', f"{d['name']} is " + ('off.' if d['on'] else 'on.'))),
                row('Console Folders', act=lambda: self.open_folders(where)),
                row('Reconnect', 'Working…' if busy else '', do='Connect', hold=CHANGE, id='drives.reconnect',
                    act=lambda: self.drive_do(d, 'reconnect', '')),
                row('Edit Drive', act=lambda: self.edit_drive(d), do='Edit', id='drives.edit', hold=CHANGE),
                row('Remove Drive', detail='The games stay on the server.', do='Remove', hold=MAJOR, id='drives.remove',
                    act=lambda: self.drive_do(d, 'remove', f"{d['name']} removed."))]
        self.push(self.drive_at(where)['name'], rows)

    def drive_free(self):
        if self.ui.running:
            self.ui.message('Close the game first.', 4)
        return not self.ui.running

    def drive_do(self, d, action, words):
        if not self.drive_free():
            return

        def done(answer):
            if not answer['ok']:
                self.ui.feel('error')
                self.ui.message(drives.explain(answer), 8)
            elif answer.get('state'):
                self.ui.message(drives.STATES.get(answer['state'], drives.STATES['server']) + '.', 8)
            elif words or action == 'reconnect':
                self.ui.message(words or 'Connected.', 5)
            if answer['ok'] and action == 'remove':
                places = {x['where'] for x in self.drive_list}
                for definition in console_definitions().values():
                    drives.disconnect_folder(definition, d['where'], places)
                self.pop()
            self.check_drives()
            self.ui.scan()
        self.drive_work(d['where'], lambda: drives.ask(action, id=d['id']), done)

    def adopt_drive(self, d):
        if not self.drive_free():
            return

        def done(answer):
            if answer['ok']:
                self.ui.message('Drive added to Omnix.', 5)
            else:
                self.ui.feel('error')
                self.ui.message(drives.explain(answer), 8)
            self.check_drives()
        self.drive_work(d['where'], lambda: drives.ask('adopt', where=d['where'], name=d['name'][:40]), done)

    # ----- adding and changing -----
    def add_drive(self):
        self.open_draft('Add Network Drive', {'id': None, 'kind': 'smb', 'server': '', 'shown': '', 'share': '', 'user': '',
                                                'password': '', 'name': ''})

    def edit_drive(self, d):
        self.open_draft('Change ' + d['name'], {'id': d['id'], 'kind': d['kind'], 'server': d['server'], 'shown': '',
                                                'share': d['share'], 'user': d.get('user', ''), 'password': None, 'name': d['name']})

    def open_draft(self, title, draft):
        self.draft = {**draft, 'result': None, 'good': False, 'shares': None}
        self.push(title, self.rows_draft, leave=lambda: setattr(self, 'draft', None))

    def draft_set(self, **values):
        self.draft.update(values, result=None, good=False)
        if set(values) & {'kind', 'server', 'user', 'password'}:
            self.draft['shares'] = None

    def rows_draft(self):
        d = self.draft
        if d is None:
            return []
        busy = 'draft' in self.drive_busy
        kinds = list(drives.KINDS)

        def typed(key, title, hint, **more):
            return lambda: self.keyboard(title, d[key] or '', on_done=lambda text: self.draft_set(**{key: text.strip()}), hint=hint,
                                         hold=NORMAL, words=None, **more)
        rows = [row('Kind', drives.KINDS[d['kind']], 'cycle', hold=NORMAL, id='drives.kind', adjust=lambda step: self.draft_set(
                    kind=kinds[(kinds.index(d['kind']) + step) % len(kinds)], share='')),
                row('Server', (f"{d['shown']} · " if d['shown'] else '') + d['server'] if d['server'] else 'Choose', act=self.pick_server)]
        if d['kind'] == 'smb':
            rows += [row('User Name', d['user'] or 'Guest', act=typed('user', 'User Name', 'Empty: guest')),
                     row('Password', 'Unchanged' if d['password'] is None else '•' * min(12, len(d['password'])) or 'None',
                         act=lambda: self.keyboard('Password', '', on_done=lambda text: self.draft_set(password=text), secret=True,
                                                   hold=NORMAL, words=None, hint='Stored on this console only'))]
        rows += [row('Shared Folder', d['share'] or 'Choose', act=self.pick_share),
                 row('Name', d['name'] or 'Choose', act=typed('name', 'Name', '')),
                 row('', '', 'header')]
        ready = d['server'] and d['share']
        if busy:
            rows.append({**row('Connecting…', '', 'info'), 'step': 'work'})
        elif d['result']:
            rows.append({**row(d['result'], '', 'info'), 'step': 'done' if d['good'] else 'failed'})
        else:
            rows.append(row('Not Tested' if ready else 'Server and Shared Folder Required', '', 'info'))
        if ready:  # also while it works, so that the focus stays where it is
            rows += [row('Test Connection', act=lambda: self.try_draft(False), do='Test', hold=NORMAL, id='drives.test',
                         detail=''),
                     row('Save & Connect', act=lambda: self.try_draft(True), do='Save', hold=CHANGE, id='drives.save',
                         detail='Saved once the connection works.')]
        return rows

    def pick_server(self, again=False):
        d = self.draft

        def show():
            options = [(name or address, address if name else '', (address, name))
                       for address, name, kinds in self.drive_servers or [] if d['kind'] in kinds]
            options += [('Enter Address', 'Name or IP address', 'type'), ('Search', '', 'again')]

            def done(value):
                if value == 'type':
                    self.keyboard('Server', d['server'], hold=NORMAL, words=None, hint='Name or IP address',
                                  on_done=lambda text: self.draft_set(server=text.strip().strip('/\\'), shown=''))
                elif value == 'again':
                    self.pick_server(True)
                else:
                    self.draft_set(server=value[0], shown=value[1], share='' if value[0] != d['server'] else d['share'])
            self.pick('Server', options, None, done, secs=0, id='drives.server',
                      detail=f'{len(options) - 2} found')

        def found(result):
            self.drive_servers = result
            if self.draft is d and self.ui.overlay == 'sysset':
                show()
        if self.drive_servers is not None and not again:
            return show()
        self.ui.message('Searching for servers…', 6)
        self.drive_work('servers', drives.servers, found)

    def pick_share(self):
        d = self.draft
        if not d['server']:
            self.ui.message('Choose a server first.', 4)
            return
        hint = '/export/games' if d['kind'] == 'nfs' else 'Games or Games/ROMs'

        def type_it():
            self.keyboard('Shared Folder', d['share'], hold=NORMAL, words=None, hint=hint,
                          on_done=lambda text: chosen(text.strip().replace('\\', '/').strip('/' if d['kind'] == 'smb' else '')))

        def chosen(share):
            self.draft_set(share=share, name=d['name'] or share.strip('/').split('/')[-1][:40])

        def show(names, error):
            if error == 'denied':
                self.ui.message('Sign-in required to list the folders.', 7)
            options = [(name, '', name) for name in names] + [('Enter Name', '', None)]
            self.pick('Shared Folder', options, d['share'], lambda v: type_it() if v is None else chosen(v), secs=0,
                      id='drives.share', detail=f'{len(names)} found' if names else 'None listed')

        def found(result):
            if self.draft is d:
                if not result[1]:
                    d['shares'] = result
                if self.ui.overlay == 'sysset':
                    show(*result)
        if d['shares']:
            return show(*d['shares'])
        if d['password'] is None and d['kind'] == 'smb' and d['user']:  # the stored password is not readable here
            return type_it()
        self.ui.message('Reading shared folders…', 5)
        self.drive_work('shares', lambda: drives.shares(d['kind'], d['server'], d['user'], d['password'] or ''), found)

    def try_draft(self, save):
        d = self.draft
        if save and not self.drive_free():
            return
        request = {k: d[k] for k in ('kind', 'server', 'share', 'user', 'password')}
        if d['id']:
            request['id'] = d['id']
        if save:
            request['name'] = d['name'] or d['share'].strip('/').split('/')[-1][:40]

        def done(answer):
            if not answer['ok']:
                self.ui.feel('error')
            if self.draft is not d:
                return self.check_drives()
            d['good'] = answer['ok']
            d['result'] = drives.explain(answer)
            if answer['ok']:
                n = answer['count']
                d['result'] = ('Connected · ' + (f"{n} Item{'s' if n != 1 else ''}" if n else 'Empty Folder')
                               + ('' if answer['sealed'] or d['kind'] == 'nfs' else ' · Not Encrypted'))
            if answer['ok'] and save:
                self.ui.feel('hello')
                where = answer['where']
                self.drive_folders[where] = answer['folders']
                self.pop()
                self.check_drives()
                if d['id']:
                    self.ui.message('Drive connected.', 5)
                    self.ui.scan()
                else:
                    self.new_drive(where, answer['folders'])
        self.drive_work('draft', lambda: drives.ask('save' if save else 'test', **request), done)

    def new_drive(self, where, folders):
        """Connect what is clearly named after a console, and show what was done."""
        definitions = console_definitions()
        places = {d['where'] for d in drives.configured()}
        found = drives.match(folders, definitions)
        made = [k for k, folder in found.items() if drives.connect_folder(definitions[k], Path(where)/folder, places)]
        threading.Thread(target=drives.let_emulators, args=(where, CATALOG), daemon=True).start()
        self.ui.message(f"Drive connected. {len(made)} console folder{'s' if len(made) != 1 else ''} found.", 7)
        self.open_folders(where)
        self.ui.scan()

    # ----- which folder is for which console -----
    def open_folders(self, where):
        def read():
            code, out, _ = drives.run(['find', where, '-maxdepth', '1', '-mindepth', '1', '-type', 'd', '-printf', '%f\\n'], 25)
            return sorted((n for n in out.splitlines() if not n.startswith(('.', '$'))), key=str.casefold)

        definitions = console_definitions()
        memo = {}

        def facts():
            """Reading links is quick, but not for every frame."""
            folders = self.drive_folders.get(where)
            if memo.get('for') != (id(folders), memo.get('n', 0), len(self.drive_list)):
                places = {d['where'] for d in self.drive_list} | {where}
                memo['match'] = drives.match(folders or [], definitions)
                memo['use'] = {k: drives.use_of(v, where, places) for k, v in definitions.items()}
                memo['for'] = (id(folders), memo.setdefault('n', 0), len(self.drive_list))
            return memo['match'], memo['use']

        def set_folder(key, folder):
            if not self.drive_free():
                return
            places = {d['where'] for d in self.drive_list} | {where}
            if folder is None:
                drives.disconnect_folder(definitions[key], where, places)
            else:
                drives.connect_folder(definitions[key], Path(where)/folder, places, force=True)
            memo['n'] = memo.get('n', 0) + 1
            self.ui.scan()

        def choose(key):
            match, use = facts()
            options = [(n, '', n) for n in self.drive_folders.get(where) or []]
            if use[key] == 'this':
                options.insert(0, ('None', '', None))
            self.pick(definitions[key].name, options, match.get(key), lambda v: set_folder(key, v), id='drives.folder',
                      detail='')

        def shown(key):
            link = definitions[key].folder
            return link.readlink().name if link.is_symlink() else ''

        def rows():
            if self.drive_folders.get(where) is None:
                return [row('Reading…', '', 'info')]
            match, use = facts()
            order = sorted(definitions, key=lambda k: definitions[k].name.casefold())
            used, can = [k for k in order if use[k] == 'this'], [k for k in order if k in match and use[k] != 'this']
            rest = [k for k in order if k not in used and k not in can]
            out = [row('In Use', '' if used else 'None', 'header')]
            out += [row(definitions[k].name, shown(k), act=lambda k=k: choose(k), do='Choose', id='drives.folder', hold=CHANGE) for k in used]
            if can:
                out.append(row('Available', '', 'header'))
                words = {'own': 'Has Games', 'other': 'Other Drive', 'free': ''}
                out += [row(definitions[k].name, words[use[k]], act=lambda k=k: set_folder(k, match[k]), do='Use', id='drives.folder', hold=CHANGE,
                            detail='The console’s own games are moved aside and kept.' if use[k] == 'own' else '') for k in can]
            return out + [row('Other Consoles', '', 'header')] + [
                row(definitions[k].name, '', act=lambda k=k: choose(k), do='Choose', id='drives.folder', hold=CHANGE) for k in rest]
        if self.drive_folders.get(where) is None:
            self.drive_work('folders', read, lambda names: self.drive_folders.__setitem__(where, names))
        self.push('Console Folders', rows)
