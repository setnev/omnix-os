"""Updates of Omnix in the Control Center: what this console follows, what is new, install and undo. updates.py does the work."""
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from gi.repository import GLib

import timing
import updates
from pages import MAJOR, NORMAL, row
from storage import human_size
from system_settings import run

UNIT = 'app-net.omnix.Console@autostart.service'
FIRST, AGAIN, SETTLED = 90, 1800, 45  # seconds: first look after the start, then how often to ask whether one is due
MOMENT = 60  # seconds: how often to see whether this is a good moment for an update that needs no restart
HERE = Path(__file__).resolve().parent
FREQUENCY = {'Every day': 'Daily', 'Every week': 'Weekly', 'Every month': 'Monthly', 'Never': 'Never'}
MODULE_NAMES = ('Launcher', 'Library', 'Emulation', 'Controllers', 'Graphics & Power', 'Security', 'Updater')
PAGES = ('Updates', 'Update Preferences', 'Update Types', 'Installed Updates', 'Update Catalog')


REASONS = {  # why there is no button, for the tooltip
    'Part of the system image': 'Included in the system image.', 'The base of Omnix': 'Omnix is built on it.',
    'A system image goes back in the boot menu': 'Choose the previous system in the boot menu.',
    'It replaced files from before there were updates': 'Installed before version history began.'}


def moment(at):
    return time.strftime('%b %-d, %Y  %H:%M', time.localtime(at)) if at else ''


def day(text):
    try:
        return time.strftime('%b %-d, %Y', time.strptime(text, '%Y-%m-%d'))
    except (TypeError, ValueError):
        return ''


def count(n):
    return f'{n} Update' + ('' if n == 1 else 's')


class UpdatePages:
    """Part of Shell."""
    news = None       # updates.Updates.status(), once read
    news_error = ''
    told = None       # the updates that need a restart and were mentioned
    waiting_for_moment = 0

    def watch_updates(self):
        def settled():
            self.sys.work('omnix-good', lambda: updates.Updates().good())
        def look():
            if updates.Updates().due and not updates.Updates().playing():
                self.look_for_updates(quiet=True)
            return True
        def first():
            look()
            GLib.timeout_add_seconds(AGAIN, look)
        GLib.timeout_add_seconds(SETTLED, lambda: settled() and False)
        GLib.timeout_add_seconds(FIRST, lambda: first() and False)

    def set_news(self, news):
        """New rows come and go: the focus stays on the row that it was on."""
        page = self.stack[-1] if self.stack else None
        here = self.ui.overlay == 'sysset' and self.set_focus == 'rows' and page and page['title'] in PAGES
        rows = self.settings_rows() if here else []
        was = rows[self.set_row]['label'] if self.set_row < len(rows) else None
        self.news = news
        if here:
            rows = self.settings_rows()
            live = [i for i, r in enumerate(rows) if r['kind'] != 'header']
            same = [i for i in live if rows[i]['label'] == was]
            self.set_row = same[0] if same else min(live, key=lambda i: abs(i - self.set_row), default=0)
        self.ui.area.queue_draw()

    def read_updates(self):
        def done(result):
            self.set_news(result)
        self.sys.work('omnix-status', lambda: updates.Updates().status(), done)

    def look_for_updates(self, quiet=False):
        def job():
            u = updates.Updates()
            try:
                u.check()
                return u.status(), ''
            except updates.Problem as e:
                return u.status(), str(e)
        def done(result):
            news, error = result
            self.news_error = '' if quiet else error
            self.set_news(news)
            if quiet:
                self.offer_updates()
        self.news_error = ''
        self.sys.work('omnix-check', job, done)

    def follow(self, name, on):
        updates.Updates().set_track(name, on)
        self.read_updates()

    # ----- updates that need no restart -----
    def offer_updates(self):
        """After looking by itself: install what needs no restart, or say once that something waits."""
        new = self.news['waiting']
        if not new or self.news['auto'] == 'Never':
            return
        now = self.by_themselves()
        if now:
            if not self.waiting_for_moment and self.good_moment():
                self.waiting_for_moment = GLib.timeout_add_seconds(MOMENT, self.good_moment)
        rest = [u['id'] for u in new if u['id'] not in now]
        if rest and rest != self.told and not self.ui.external:
            self.told = rest
            self.ui.message(f'{count(len(rest))} available. Control Center › System › Updates.', 8)

    def good_moment(self):
        """True: ask again later."""
        now = self.by_themselves()
        if not now:
            self.waiting_for_moment = 0
            return False
        quiet = self.ui.handover.link.sock and all((u := self.one(i)) and u['live'] for i in now)
        unused = time.monotonic() - self.ui.last_touch
        if self.ui.handover.busy() or updates.Updates().playing() or not quiet and unused < timing.now['unused']:
            return True
        self.waiting_for_moment = 0
        self.install_omnix(quiet=True, only=now)
        return False

    def by_themselves(self):
        """The updates to install without asking: all of them, or those that need no restart, also not for what they are built on."""
        s = self.news
        if s['auto'] == 'Always':
            return [u['id'] for u in s['waiting']]
        if s['auto'] == 'Never' or not s['by_itself'] or not self.ui.handover.link.sock:
            return []
        return [u['id'] for u in s['waiting'] if self.live_with(u)]

    def take_over(self, installed, tries=0, said=''):
        """The new version replaces this one while it is shown (handover.py)."""
        self.ui.handover.news = [said] if said else [u['title'] for u in installed]
        self.ui.handover.plain = bool(said)

        def ask():
            try:
                done = subprocess.run([sys.executable, str(HERE / 'inflight.py'), 'swap', 'omnix'], capture_output=True, text=True, timeout=90)
                code, said = done.returncode, (done.stdout + done.stderr).strip()
            except (OSError, subprocess.TimeoutExpired) as error:
                code, said = 1, str(error)
            GLib.idle_add(answer, code, said)

        def answer(code, said):  # only heard when this version is still the one that runs
            if code == 3:  # somebody is in the middle of something
                GLib.timeout_add_seconds(5 if tries < 6 else MOMENT, lambda: self.take_over(installed, tries + 1, said) and False)
            elif code:
                print('Update:', said, file=sys.stderr, flush=True)
                self.sys.work('omnix-install', self.go_back, lambda r: self.after_failure(r))
            return False
        threading.Thread(target=ask, name='take over', daemon=True).start()

    @staticmethod
    def go_back():
        try:
            return updates.Updates().undo(failed=True)
        except updates.Problem as e:
            return e

    def after_failure(self, result):
        self.sys.say('Update did not start and was rolled back. Install it again from the Update Catalog.' if result is True else str(result), 10)
        self.read_updates()

    def install_omnix(self, replace=False, quiet=False, only=None):
        def job():
            try:
                return updates.Updates().install(replace, only), None
            except updates.Problem as e:
                return [], e
        def done(result):
            installed, error = result
            if error and quiet:
                print('Update:', error, file=sys.stderr, flush=True)
            elif isinstance(error, updates.ByHand):
                self.ask_replace(error, lambda: self.install_omnix(True, only=only))
            elif error:
                self.sys.say(str(error), 8)
            elif installed and all(updates.live(u) for u in installed) and self.ui.handover.link.sock:
                self.take_over(installed)
            elif any(not u.get('image') for u in installed):
                self.restart_omnix()
            elif installed:
                self.sys.say('System image ready. Restart to finish.', 8)
            self.read_updates()
        self.sys.work('omnix-install', job, done, doing='' if quiet else 'Installing updates…')

    def restart_omnix(self, title='Updating'):
        """cover.py lies over the screen first, in a service of its own, and stays until the new launcher is there."""
        covered = Path(os.environ.get('XDG_RUNTIME_DIR') or '/tmp') / 'omnix-covered'
        covered.unlink(missing_ok=True)
        keep = [f'--setenv={k}={os.environ[k]}' for k in ('DISPLAY', 'XAUTHORITY', 'WAYLAND_DISPLAY') if os.environ.get(k)]
        run(['systemd-run', '--user', '--collect', '--quiet', '--unit=omnix-cover', *keep, sys.executable, str(HERE / 'cover.py'),
             title, str(timing.now['cover'])])
        since = time.monotonic()

        def go():
            if not covered.exists() and time.monotonic() - since < 4:
                return True
            run(['systemctl', '--user', 'restart', '--no-block', UNIT])
            return False
        GLib.timeout_add(50, go)

    def update_words(self):
        """The state in a few words, and whether there is something to install."""
        s = self.news
        if {'omnix-check', 'omnix-install'} & self.sys.busy:
            return 'Checking…' if 'omnix-check' in self.sys.busy else 'Installing…', False
        if self.news_error:
            return 'Failed', False
        if s and s['waiting']:
            return f"{len(s['waiting'])} Available", True
        if not s or not s['looked']:
            return 'Not Checked', False
        return 'Up to Date', False

    # ----- the pages -----
    def rows_updates(self):
        s, u = self.news, self.sys.update
        if s is None:
            if 'omnix-status' not in self.sys.busy:
                self.read_updates()
            rows = [row('Omnix', '', 'header'), row('Omnix', 'Reading…', 'info')]
        else:
            rows = [row('Omnix', '', 'header')]
            if s['taken_back']:
                rows.append(row('Last Update', 'Rolled Back', 'info', detail='It did not start.'))
            rows.append(row('Check for Updates', self.update_words()[0], act=self.look_for_updates, do='Check', detail=self.news_error, id='updates.check',
                            facts=[('Version', s['version']), ('Last Checked', moment(s['looked']))]))
            if s['waiting'] and not {'omnix-check', 'omnix-install'} & self.sys.busy:
                rows.append(row('Install ' + count(len(s['waiting'])), '' if self.no_restart() else 'Restart Required', act=self.install_omnix,
                                do='Install', hold=MAJOR, id='updates.omnix', facts=[(f"Update {u['id']}", u['title']) for u in s['waiting'][:8]]))
            if s['staged']:
                rows.append(row('System Image', 'Restart to Finish', 'info'))
            rows += [row('Update Preferences', s['auto'], act=lambda: self.open_sub('update_prefs')),
                     row('Installed Updates', str(len(s['installed'])), act=lambda: self.open_sub('installed')),
                     row('Update Catalog', f"{n} Available" if (n := sum(c['state'] == 'Available' for c in s['catalog'])) else '',
                         act=lambda: self.open_sub('catalog'))]
        rows += [row('Bazzite', '', 'header'), row('Version', u['version'] or '…', 'info')]
        if u['staged']:
            rows.append(row('Ready to Install', u['staged'], 'info'))
            rows.append(row('Restart', act=lambda: self.power('reboot'), do='Restart', hold=MAJOR, id='power.restart'))
        said = u['check'] or ('Checking…' if 'update-check' in self.sys.busy else '')
        return rows + [row('Check for Updates', {'The system is up to date': 'Up to Date', 'Update available': 'Available'}.get(said.partition(': ')[0], 'Failed' if said.startswith('Could not') else said), act=self.sys.check_updates,
                           do='Check', detail=said if said.startswith('Could not') else '', id='updates.bazzite'),
                       row('Update Linux Packages', 'Updating…' if u['running'] else '', act=self.install_updates, do='Update', hold=MAJOR,
                           detail='Bazzite, its apps and its drivers.', id='updates.install')]

    def rows_update_prefs(self):
        s = self.news
        if s is None:
            return [row('Omnix', 'Reading…', 'info')]

        def step(d, choices, now, keep):
            keep(choices[(choices.index(now) + d) % len(choices)])
            self.ui.feel('move')
            self.read_updates()
        look, auto = list(updates.LOOKS), list(updates.AUTO)
        rows = [row('Check Frequency', FREQUENCY[s['look']], 'cycle', adjust=lambda d: step(d, look, s['look'], updates.Updates().set_look), id='updates.look'),
                row('Automatic Installation', s['auto'], 'cycle', adjust=lambda d: step(d, auto, s['auto'], updates.Updates().set_auto), hold=MAJOR,
                    id='updates.auto', detail='Never during a game.',
                    facts=[('Always', 'When the console is idle'), ('Notify Only', 'You choose when'), ('Never', 'No notifications')])]
        if s['auto'] == 'Notify Only':
            rows.append(row('Live Updates', '', 'toggle', on=s['by_itself'], act=lambda: self.set_by_itself(not s['by_itself']), hold=MAJOR,
                            detail='Installs updates that need no restart automatically.', id='updates.itself'))
        else:
            rows.append(row('Live Updates', 'Automatic' if s['auto'] == 'Always' else 'Off', 'info'))
        if s['auto'] == 'Always':
            rows += self.time_rows('unused')
        on = sum(t['on'] for t in s['tracks'])
        return rows + [row('Update Types', f"{on} of {len(s['tracks'])}", act=lambda: self.open_sub('update_types')),
                       row('Preview Channel', '', 'toggle', on=s['preview'], act=lambda: self.set_preview(not s['preview']), hold=MAJOR, id='updates.preview',
                           detail='Early versions, still in testing.')]

    def rows_update_types(self):
        if self.news is None:
            return [row('Omnix', 'Reading…', 'info')]
        return [row(t['title'], f"{t['waiting']} New" if t['waiting'] else '', 'toggle', on=t['on'], detail=t['about'],
                    act=lambda t=t: self.follow(t['name'], not t['on']), id='updates.track.' + t['name']) for t in self.news['tracks']]

    def card(self, u):
        return {**row(u['title'], act=lambda: self.open_update(u['id']), id='updates.card', facts=lambda: self.update_facts(u)), 'card': u}

    def update_facts(self, u):
        """The short version of the page, for the tooltip on a card."""
        out = [(name, ' · '.join(u['words'][key][:3])) for key, name in reversed(updates.KINDS) if u['words'].get(key)]
        return out + [('Restart', 'Not Required' if u['live'] else 'Required'), ('Published', day(u['date'])), ('Size', human_size(u['size']) if u['size'] else '')]

    def rows_installed(self):
        s = self.news
        if s is None:
            return [row('Omnix', 'Reading…', 'info')]
        return [self.card(u) for u in s['installed']] or [row('Installed Updates', 'None', 'info')]

    catalog_show = 'Compatible'

    def rows_catalog(self):
        s = self.news
        if s is None:
            return [row('Omnix', 'Reading…', 'info')]
        fits = {'Compatible': lambda u: u['state'] in ('Available', 'Rolled Back', 'Did Not Start'), 'Installed': lambda u: u['state'] == 'Installed',
                'All': lambda u: True}
        names = list(fits)

        def step(d):
            self.catalog_show = names[(names.index(self.catalog_show) + d) % len(names)]
            self.ui.feel('move')
        some = [u for u in s['catalog'] if fits[self.catalog_show](u)]
        return [row('Show', self.catalog_show, 'cycle', adjust=step, hold=NORMAL, id='updates.show')] + (
            [self.card(u) for u in some] or [row('Up to Date' if self.catalog_show == 'Compatible' and s['looked'] else 'None', '', 'info')])

    def one(self, number):
        s = self.news or {'installed': [], 'catalog': []}
        return next((u for u in [*s['installed'], *s['catalog']] if u['id'] == number), None)

    def open_update(self, number):
        def rows():
            u = self.one(number)
            if not u:
                return [row('No Longer Available', '', 'info')]
            out, busy = [], 'omnix-install' in self.sys.busy
            if busy:
                out.append(row('Working…', '', 'info'))
            elif u['state'] == 'Installed':
                out.append(row('Roll Back', 'Not Available', 'info', detail=REASONS.get(u['stays'], u['stays'] + '.')) if u.get('stays') else
                           row('Roll Back', act=lambda: self.ask_rollback(u), do='Roll Back', hold=MAJOR, id='updates.rollback',
                               facts=[('Also Removes', self.named(u.get('with'))), ('Restart', 'Not Required' if self.live_with(u, 'with') else 'Required')]))
            elif u['state'] in ('Available', 'Rolled Back', 'Did Not Start'):
                out.append(row('Install', '' if self.live_with(u) else 'Restart Required', facts=[('Requires', self.named(u['needs']))],
                               act=lambda: self.install_omnix(only=[number]), do='Install', hold=MAJOR, id='updates.one'))
            else:
                out.append(row('Install', 'Not Available', 'info', detail=REASONS.get(u['state'], u['state'] + '.')))
            for key, name in reversed(updates.KINDS):
                if u['words'].get(key):
                    out += [row(name, '', 'header'), *({**row(line.rstrip('.'), '', 'info'), 'note': True} for line in u['words'][key])]
            out += [row('Details', '', 'header'), row('Type', u['kind'], 'info'), row('Published', day(u['date']), 'info')]
            if u['at']:
                out.append(row('Installed', moment(u['at']), 'info'))
            if u['size']:
                out.append(row('Size', human_size(u['size']), 'info'))
            if u['needs']:
                out.append(row('Requires', self.named(u['needs'], 1), 'info'))
            return out
        self.push(f'Update {number}', rows, paint='update', height=112)
        self.stack[-1]['update'] = number

    def named(self, numbers, most=4):
        """Updates by number and title; only their numbers where there are more."""
        some = [self.one(i) or {'id': i, 'title': ''} for i in numbers or ()]
        return ' · '.join(f"{u['id']} {u['title']}".strip() for u in some) if len(some) <= most else ', '.join(str(u['id']) for u in some)

    def live_with(self, u, others='needs'):
        return bool(self.ui.handover.link.sock) and u['live'] and all((x := self.one(i)) and x['live'] for i in u.get(others) or ())

    def ask_rollback(self, u):
        self.pick(f"Roll Back Update {u['id']}?", [('Cancel', '', None), ('Roll Back', '', 'go')], None, lambda v: v and self.roll_back(u['id']), hold=('go',),
                  detail='Also removes ' + self.named(u['with']) if u['with'] else u['title'], id='updates.rollback')

    def roll_back(self, number, replace=False):
        def job():
            try:
                return updates.Updates().rollback(number, replace), None
            except updates.Problem as e:
                return [], e
        def done(result):
            gone, error = result
            if isinstance(error, updates.ByHand):
                self.ask_replace(error, lambda: self.roll_back(number, True))
            elif error:
                self.sys.say(str(error), 8)
            elif all(updates.live(u) for u in gone) and self.ui.handover.link.sock:
                self.take_over([], said=f'{count(len(gone))} rolled back')
            else:
                self.restart_omnix('Rolling Back')
            self.read_updates()
        self.sys.work('omnix-install', job, done, doing='Rolling back…')

    def ask_replace(self, error, go):
        self.pick('Replace Modified Files?', [('Cancel', '', None), ('Replace', '', 'go')], None, lambda v: v and go(), detail=str(error), hold=('go',), id='updates.replace')

    def no_restart(self):
        return bool(self.ui.handover.link.sock) and all(u['live'] for u in self.news['waiting'])

    def set_by_itself(self, on):
        updates.Updates().set_by_itself(on)
        self.read_updates()

    def set_preview(self, on):
        updates.Updates().set_preview(on)
        self.look_for_updates()

    # ----- the cards -----
    def module_facts(self):
        """(version of Omnix, [(module, version)]) for the panel on the System page."""
        return (self.news['version'], self.news['modules']) if self.news else ('', [(name, '') for name in MODULE_NAMES])
