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
from system_settings import run

UNIT = 'app-net.omnix.Console@autostart.service'
FIRST, AGAIN, SETTLED = 90, 1800, 45  # seconds: first look after the start, then how often to ask whether one is due
MOMENT = 60  # seconds: how often to see whether this is a good moment for an update that needs no restart
HERE = Path(__file__).resolve().parent


def count(n):
    return f'{n} update' + ('' if n == 1 else 's')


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
        here = self.ui.overlay == 'sysset' and self.set_focus == 'rows' and page and page['title'] == 'Updates'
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
        if not new:
            return
        if self.news['by_itself'] and all(u['live'] for u in new) and self.ui.handover.link.sock:
            if not self.waiting_for_moment and self.good_moment():
                self.waiting_for_moment = GLib.timeout_add_seconds(MOMENT, self.good_moment)
        elif (ids := [u['id'] for u in new]) != self.told and not self.ui.external:
            self.told = ids
            self.ui.message(count(len(new)) + ' for Omnix. Install in Control Center › System › Updates.', 8)

    def good_moment(self):
        """True: ask again later."""
        if not self.news['by_itself'] or not self.news['waiting']:
            self.waiting_for_moment = 0
            return False
        if self.ui.handover.busy() or updates.Updates().playing():
            return True
        self.waiting_for_moment = 0
        self.install_omnix(quiet=True)
        return False

    def take_over(self, installed, tries=0):
        """The new version replaces this one while it is shown (handover.py)."""
        self.ui.handover.news = [u['title'] for u in installed]

        def ask():
            try:
                done = subprocess.run([sys.executable, str(HERE / 'inflight.py'), 'swap', 'omnix'], capture_output=True, text=True, timeout=90)
                code, said = done.returncode, (done.stdout + done.stderr).strip()
            except (OSError, subprocess.TimeoutExpired) as error:
                code, said = 1, str(error)
            GLib.idle_add(answer, code, said)

        def answer(code, said):  # only heard when this version is still the one that runs
            if code == 3:  # somebody is in the middle of something
                GLib.timeout_add_seconds(5 if tries < 6 else MOMENT, lambda: self.take_over(installed, tries + 1) and False)
            elif code:
                print('Update:', said, file=sys.stderr, flush=True)
                self.sys.work('omnix-install', self.go_back, lambda r: self.after_failure(r))
            return False
        threading.Thread(target=ask, name='take over', daemon=True).start()

    @staticmethod
    def go_back():
        try:
            return updates.Updates().undo()
        except updates.Problem as e:
            return e

    def after_failure(self, result):
        self.sys.say('An update did not start and was taken back. Installing by itself is off now.' if result is True else str(result), 10)
        updates.Updates().set_by_itself(False)  # or it would try the same one again and again
        self.read_updates()

    def install_omnix(self, replace=False, quiet=False):
        def job():
            try:
                return updates.Updates().install(replace), None
            except updates.Problem as e:
                return [], e
        def done(result):
            installed, error = result
            if error and quiet:
                print('Update:', error, file=sys.stderr, flush=True)
            elif isinstance(error, updates.ByHand):
                self.pick('Replace your own changes?', [('Cancel', 'Nothing is changed', None),
                          ('Replace them', 'Undo brings them back', 'go')], None, lambda v: v and self.install_omnix(True),
                          detail=str(error), hold=('go',), id='updates.replace')
            elif error:
                self.sys.say(str(error), 8)
            elif installed and all(updates.live(u) for u in installed) and self.ui.handover.link.sock:
                self.take_over(installed)
            elif any(not u.get('image') for u in installed):
                self.restart_omnix()
            elif installed:
                self.sys.say('The new system starts at the next restart.', 8)
            self.read_updates()
        self.sys.work('omnix-install', job, done, doing='' if quiet else 'Installing updates…')

    def undo_omnix(self):
        self.sys.work('omnix-install', self.go_back, lambda r: self.restart_omnix('Going back') if r is True else self.sys.say(str(r), 8),
                      doing='Going back. Omnix restarts by itself…')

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
            return 'Could not check', False
        if s and s['waiting']:
            return count(len(s['waiting'])) + ' for Omnix', True
        if not s or not s['looked']:
            return 'Not checked yet', False
        return 'Up to date, checked ' + time.strftime('%b %-d %H:%M', time.localtime(s['looked'])), False

    def rows_omnix_updates(self, row, major):
        if self.news is None:
            if 'omnix-status' not in self.sys.busy:
                self.read_updates()
            return [row('Omnix', 'Reading…', 'info')]
        s = self.news
        words, new = self.update_words()
        rows = [row('Omnix', '', 'header')]
        if s['taken_back']:
            rows.append(row(s['taken_back'], '', 'info'))
        rows.append(row('Check for Omnix updates', words, act=self.look_for_updates, do='Check', detail=self.news_error))
        if new:
            rows.append(row('Install ' + count(len(s['waiting'])), 'No restart needed' if self.no_restart() else 'Omnix restarts by itself', act=self.install_omnix, do='Install',
                            hold=major, id='updates.omnix'))
            titles = {t['name']: t['title'] for t in s['tracks']}
            for u in s['waiting']:
                rows.append(row(u['title'], titles.get(u['track'], u['track']) + ('' if u['asked'] else ' · needed by another update'),
                                act=lambda u=u: self.open_update(u, titles)))
        if s['staged']:
            rows.append(row('New system image', 'Starts at the next restart', 'info'))
        rows.append(row('Updates to follow', '', 'header'))
        for t in s['tracks']:
            rows.append(row(t['title'], f"{t['waiting']} new" if t['waiting'] else '', 'toggle', on=t['on'], detail=t['about'],
                            act=lambda t=t: self.follow(t['name'], not t['on']), id='updates.track.' + t['name']))
        rows.append(row('Look for updates', s['look'], act=self.pick_look))
        rows.append(row('Install small updates by itself', '', 'toggle', on=s['by_itself'], act=lambda: self.set_by_itself(not s['by_itself']),
                        detail='Those that need no restart. You only get a message.', hold=major, id='updates.itself'))
        if s['installed']:
            rows.append(row('Installed updates', count(len(s['installed'])), act=lambda: self.open_installed(row)))
        if s['undo']:
            rows.append(row('Undo the last installation', count(s['undo']) + ' · Omnix restarts by itself', act=self.undo_omnix, do='Undo',
                            hold=major, id='updates.undo'))
        return rows

    def no_restart(self):
        return bool(self.ui.handover.link.sock) and all(u['live'] for u in self.news['waiting'])

    def set_by_itself(self, on):
        updates.Updates().set_by_itself(on)
        self.read_updates()

    def pick_look(self):
        def chosen(value):
            updates.Updates().set_look(value)
            self.read_updates()
        self.pick('Look for updates', [(k, '', k) for k in updates.LOOKS], self.news['look'], chosen)

    def open_update(self, u, titles):
        from shell import row
        self.push(u['title'], lambda: [row('Kind', titles.get(u['track'], u['track']), 'info'), row('Date', u['date'] or '', 'info'),
                                       *(row(line, '', 'info') for line in u['notes'])])

    def open_installed(self, row):
        titles = {t['name']: t['title'] for t in self.news['tracks']}
        self.push('Installed updates', lambda: [row(u['title'], titles.get(u['track'], u['track']), act=lambda u=u: self.open_update(u, titles))
                                                for u in self.news['installed']])
