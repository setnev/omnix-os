"""Updates of Omnix in the Control Center: what this console follows, what is new, install and undo. updates.py does the work."""
import time

from gi.repository import GLib

import updates
from system_settings import run

UNIT = 'app-net.omnix.Console@autostart.service'
FIRST, AGAIN, SETTLED = 90, 1800, 45  # seconds: first look after the start, then how often to ask whether one is due


def count(n):
    return f'{n} update' + ('' if n == 1 else 's')


class UpdatePages:
    """Part of Shell."""
    news = None       # updates.Updates.status(), once read
    news_error = ''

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
        self.news_error = ''
        self.sys.work('omnix-check', job, done)

    def follow(self, name, on):
        updates.Updates().set_track(name, on)
        self.read_updates()

    def install_omnix(self, replace=False):
        def job():
            try:
                return updates.Updates().install(replace), None
            except updates.Problem as e:
                return [], e
        def done(result):
            installed, error = result
            if isinstance(error, updates.ByHand):
                self.pick('Replace your own changes?', [('Cancel', 'Nothing is changed', None),
                          ('Replace them', 'Undo brings them back', 'go')], None, lambda v: v and self.install_omnix(True),
                          detail=str(error), hold=('go',), id='updates.replace')
            elif error:
                self.sys.say(str(error), 8)
            elif any(not u.get('image') for u in installed):
                self.restart_omnix()
            elif installed:
                self.sys.say('The new system starts at the next restart.', 8)
            self.read_updates()
        self.sys.work('omnix-install', job, done, doing='Installing updates. Omnix restarts by itself…')

    def undo_omnix(self):
        def job():
            try:
                return updates.Updates().undo()
            except updates.Problem as e:
                return e
        self.sys.work('omnix-install', job, lambda r: self.restart_omnix() if r is True else self.sys.say(str(r), 8),
                      doing='Going back. Omnix restarts by itself…')

    def restart_omnix(self):
        run(['systemctl', '--user', 'restart', '--no-block', UNIT])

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
            rows.append(row('Install ' + count(len(s['waiting'])), 'Omnix restarts by itself', act=self.install_omnix, do='Install',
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
        if s['installed']:
            rows.append(row('Installed updates', count(len(s['installed'])), act=lambda: self.open_installed(row)))
        if s['undo']:
            rows.append(row('Undo the last installation', count(s['undo']) + ' · Omnix restarts by itself', act=self.undo_omnix, do='Undo',
                            hold=major, id='updates.undo'))
        return rows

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
