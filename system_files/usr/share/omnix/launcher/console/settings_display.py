"""Control Center: Display and idle timers. Pages of Shell; pages.py has their places."""

import timing
from idle import span
from pages import MAJOR, NORMAL, row
from system_settings import SCALES


class DisplayPages:
    def rows_display(self):
        s = self.sys
        out = s.output()
        if not out:
            return [row('Reading the display…' if 'display' in s.busy else 'No display information', '', 'info')]
        cur = out['current']
        modes = [(f"{m['w']} × {m['h']}", f"{m['hz']} Hz", m['id']) for m in out['modes']]
        return [row('Resolution', f"{cur['w']} × {cur['h']} · {cur['hz']} Hz",
                    act=lambda: self.pick('Resolution', modes, cur['id'], s.set_mode, secs=MAJOR,
                                          detail=f'You can keep or undo the change for {timing.words("display")}')),
                row('Interface Scale', f"{round(out['scale'] * 100)} %",
                    act=lambda: self.pick('Interface Scale', [(f'{round(x * 100)} %', '', x) for x in SCALES],
                                          out['scale'], s.set_scale, secs=MAJOR)),
                row('Adaptive Sync', {0: 'Never', 1: 'Always', 2: 'Automatic'}.get(out.get('vrr'), 'Not supported'),
                    'info')] + self.brightness_rows()

    def brightness_rows(self):
        s, idle = self.sys, self.sys.idle
        return [row('Brightness', f'{idle.level} %', 'slider', adjust=lambda d: s.set_brightness(idle.level + 5 * d),
                    on=idle.level, hold=NORMAL, id='display.brightness')] if idle.times and idle.level is not None else []

    def rows_idle(self):
        """What happens when nobody plays."""
        s, idle = self.sys, self.sys.idle
        after = lambda t: span(t) if t else 'Never'

        def line(what, label, detail=''):
            now = idle.times.get(what)
            return row(label, after(now), detail=detail, act=lambda: self.pick(
                label, [(after(t), '', t or 0) for t in idle.options(what)], now or 0, lambda v: s.set_idle(what, v or None)))
        awake = bool(s.prefs.get('awake_in_games'))
        rows = [line('dim', 'Dim'), line('off', 'Screen Off'),
                line('sleep', 'Sleep', 'Waits for downloads to finish.')] if idle.times else [row('Idle Timers', 'Reading…' if 'display' in s.busy else 'Not available', 'info')]
        return rows + [row('Prevent Sleep in Games', 'On' if awake else 'Off', 'toggle', s.toggle_awake, on=awake)]
