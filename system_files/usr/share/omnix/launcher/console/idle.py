"""What the screen and the console do when nobody touches them: dim, turn off, sleep, and what keeps them awake.

KDE's power service does the work; its settings are in ~/.config/powerdevilrc, shared with KDE's own panel."""
from gi.repository import Gio, GLib

FILE = 'powerdevilrc'
DISPLAY, SLEEP = ('AC', 'Display'), ('AC', 'SuspendAndShutdown')
DIM_TIMES = (30, 60, 120, 180, 300, 600, 900, 1200, 1800, 2700)
OFF_TIMES = (60, 120, 180, 300, 600, 900, 1200, 1800, 2700, 3600, 7200)
SLEEP_TIMES = (300, 600, 900, 1200, 1800, 2700, 3600, 7200, 10800, 18000)
BRIGHT = 'org.kde.ScreenBrightness'
LOWEST = 10  # percent: never a black screen


def span(seconds):
    if seconds is None:
        return 'Never'
    if seconds < 60:
        return f'{seconds} seconds'
    n, unit = (seconds // 3600, 'hour') if seconds % 3600 == 0 else (seconds // 60, 'minute')
    return f'{n} {unit}' + ('' if n == 1 else 's')


class Idle:
    def __init__(self, run):
        self.run = run
        self.times = {}        # 'dim', 'off', 'sleep' -> seconds, or None for never
        self.level = None      # brightness in percent
        self.display = None    # (D-Bus name, highest value)
        self.bus = None
        self.held = {}         # 'sleep', 'screen' -> cookie that keeps KDE from it

    # ----- reading and writing (worker threads) -----
    def get(self, group, key, default):
        code, out = self.run(['kreadconfig6', '--file', FILE, '--group', group[0], '--group', group[1], '--key', key,
                              '--default', str(default)])
        return out.strip() if code == 0 and out.strip() else str(default)

    def put(self, group, key, value):
        code, out = self.run(['kwriteconfig6', '--file', FILE, '--group', group[0], '--group', group[1], '--key', key,
                              str(value)])
        if code:
            raise RuntimeError(out.strip()[-120:] or 'could not save')

    def read(self):
        def seconds(group, key, default):
            try:
                n = int(self.get(group, key, default))
            except ValueError:
                n = default
            return n if n > 0 else None
        on = lambda key: self.get(DISPLAY, key, 'true').casefold() in ('true', '1')
        times = {'dim': seconds(DISPLAY, 'DimDisplayIdleTimeoutSec', 300) if on('DimDisplayWhenIdle') else None,
                 'off': seconds(DISPLAY, 'TurnOffDisplayIdleTimeoutSec', 600) if on('TurnOffDisplayWhenIdle') else None,
                 'sleep': seconds(SLEEP, 'AutoSuspendIdleTimeoutSec', 900)
                 if self.get(SLEEP, 'AutoSuspendAction', 1) != '0' else None}
        return times, *self.read_level()

    def read_level(self):
        call = ['busctl', '--user', 'get-property', BRIGHT]
        code, out = self.run([*call, '/org/kde/ScreenBrightness', BRIGHT, 'DisplaysDBusNames'])
        names = out.split('"')[1::2] if code == 0 else []
        for name in names:
            code, out = self.run([*call, '/org/kde/ScreenBrightness/' + name, BRIGHT + '.Display', 'Brightness',
                                  'MaxBrightness'])
            values = [int(w) for w in out.split() if w.isdigit()]
            if code == 0 and len(values) == 2 and values[1]:
                return round(values[0] * 100 / values[1]), (name, values[1])
        return None, None

    def write(self, what, seconds):
        if what == 'sleep':
            self.put(SLEEP, 'AutoSuspendAction', 0 if seconds is None else 1)
            if seconds:
                self.put(SLEEP, 'AutoSuspendIdleTimeoutSec', seconds)
        else:
            key = {'dim': 'DimDisplay', 'off': 'TurnOffDisplay'}[what]
            self.put(DISPLAY, key + 'WhenIdle', 'false' if seconds is None else 'true')
            if seconds:
                self.put(DISPLAY, key + 'IdleTimeoutSec', seconds)

    def apply(self, changes):
        for what, seconds in changes.items():
            self.write(what, seconds)
        for method in ('reparseConfiguration', 'refreshStatus'):
            code, out = self.run(['busctl', '--user', 'call', 'org.kde.Solid.PowerManagement',
                                  '/org/kde/Solid/PowerManagement', 'org.kde.Solid.PowerManagement', method])
            if code:
                raise RuntimeError('saved, but the power service did not answer')

    def write_level(self, percent):
        name, top = self.display
        self.run(['busctl', '--user', 'call', BRIGHT, '/org/kde/ScreenBrightness/' + name, BRIGHT + '.Display',
                  'SetBrightness', 'iu', str(round(top * percent / 100)), '1'])  # 1: no pop-up from KDE

    # ----- choices -----
    def changes(self, what, seconds):
        """What to write for a choice. Dimming always comes before the screen turns off."""
        out = {what: seconds}
        dim = self.times.get('dim')
        if what == 'off' and seconds and dim and dim >= seconds:
            out['dim'] = max(t for t in DIM_TIMES if t < seconds)
        return out

    def options(self, what):
        times = {'dim': DIM_TIMES, 'off': OFF_TIMES, 'sleep': SLEEP_TIMES}[what]
        now, off = self.times.get(what), self.times.get('off')
        if what == 'dim' and off:
            times = [t for t in times if t < off]
        return sorted({*times, *([now] if now else [])}) + [None]

    # ----- staying awake (main loop) -----
    def hold(self, what, wanted, why):
        """Keep KDE from sleeping ('sleep') or from dimming and turning off the screen ('screen') while `wanted`.

        It lets go by itself when the launcher ends."""
        if bool(wanted) == (what in self.held):
            return
        name, path = {'sleep': ('org.freedesktop.PowerManagement.Inhibit', '/org/freedesktop/PowerManagement/Inhibit'),
                      'screen': ('org.freedesktop.ScreenSaver', '/ScreenSaver')}[what]
        service = {'sleep': 'org.freedesktop.PowerManagement', 'screen': name}[what]
        try:
            # kept: KDE drops the hold as soon as the connection that asked for it closes
            bus = self.bus = self.bus or Gio.bus_get_sync(Gio.BusType.SESSION, None)
            if wanted:
                reply = bus.call_sync(service, path, name, 'Inhibit', GLib.Variant('(ss)', ('Omnix', why)), None,
                                      Gio.DBusCallFlags.NO_AUTO_START, 1000, None)
                self.held[what] = reply.unpack()[0]
            else:
                bus.call_sync(service, path, name, 'UnInhibit', GLib.Variant('(u)', (self.held.pop(what),)), None,
                              Gio.DBusCallFlags.NO_AUTO_START, 1000, None)
        except GLib.Error as error:
            print('Keeping awake:', what, error.message)
