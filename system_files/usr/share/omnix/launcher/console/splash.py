"""The page shown while a game or Steam opens. The launcher's window is never hidden for them: first it lies over
everything, so that neither the desktop nor a half-open emulator shows, then it stays below as the backdrop."""

import subprocess
import time

from gi.repository import GLib
import timing

COVER_LIMIT = 4.0   # seconds a window that does not fill the screen may stay covered: it could be asking something
STEAM_LIMIT = 12.0  # before another Steam window (an update, a login) is let through


class Splash:
    def __init__(self, ui):
        self.ui = ui
        self.now = None     # {'name', 'system', 'game', 'since', 'window', 'ready', 'find'}
        self.timer = 0
        self.beat = 0

    def open(self, name, find, system=None, game=None, ready=False, note=''):
        """find() gives the id of the window to wait for, or None. ready: it is there already (resuming a game).
        note: a line that stays there until the game is seen."""
        self.now = {'name': name, 'system': system, 'game': game, 'since': time.monotonic(), 'find': find,
                    'window': None, 'seen': 0, 'away': 0, 'ready': False, 'note': note}
        if ready:
            self.reveal()
            return
        self.ui.window.set_keep_above(True)
        self.ui.window.present()
        self.ui.main_area.queue_draw()
        if not self.timer:
            self.timer = GLib.timeout_add(50, self.step)

    def close(self):
        """The launcher itself is in front again."""
        if self.now:
            self.now = None
            self.ui.window.set_keep_above(False)

    def waiting(self):
        return bool(self.now and not self.now['ready'])

    def step(self):
        now = self.now
        if not now or now['ready']:
            self.timer = 0
            return False
        self.beat += 1
        self.ui.main_area.queue_draw()
        if self.beat % 5 == 0:
            self.look(now)
        return True

    def look(self, now):
        t = time.monotonic()
        window = now['find']()
        if window:
            now['seen'] = now['seen'] or t
            now['window'] = window
            if self.fills(window) or t - now['seen'] > COVER_LIMIT:
                self.reveal()
        elif self.ui.window.is_active():
            now['away'] = 0
        else:  # something has the focus that cannot be found by its process: do not stay in its way
            now['away'] = now['away'] or t
            if t - now['away'] > COVER_LIMIT:
                self.reveal()

    def fills(self, window):
        """Whether the window is as large as the launcher's own."""
        rows = {}
        try:
            for line in subprocess.run(['wmctrl', '-lG'], capture_output=True, text=True, timeout=1).stdout.splitlines():
                part = line.split(None, 7)
                rows[int(part[0], 16)] = int(part[4]), int(part[5])
        except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
            return False
        own, other = rows.get(self.ui.window.get_window().get_xid()), rows.get(int(window, 16))
        return bool(own and other and other[0] >= own[0] * .95 and other[1] >= own[1] * .95)

    def reveal(self):
        now = self.now
        now['ready'] = True
        self.ui.window.set_keep_above(False)
        self.ui.main_area.queue_draw()
        self.hand_over()

    def hand_over(self):
        """Give the focus to the game if the launcher, which now lies below it, still has it."""
        now = self.now
        if now and now['ready'] and (window := now['find']() or now['window']):
            subprocess.run(['wmctrl', '-ia', window], check=False)

    def activated(self, *_):
        """The launcher got the focus while a game should have it: an emulator swapped its window."""
        if self.now and self.now['ready'] and not self.ui.hud_on and self.ui.window.is_active():
            def later():
                if self.now and self.now['ready'] and self.ui.window.is_active() and self.now['find']():
                    self.hand_over()
                return False
            GLib.timeout_add(250, later)

    def slow(self):
        return self.now and time.monotonic() - self.now['since'] > timing.now['slow']
