"""Control Center: Performance profiles, overlay and frame rate. Pages of Shell; pages.py has their places."""

import memory
import profiles
import units
from pages import CHANGE, row
from system_settings import FPS_LIMITS, OVERLAY


class PerformancePages:
    def perf_rows(self):
        s = self.sys
        level = s.prefs.get('overlay', 0)
        fps = s.prefs.get('fps', 0)
        i = FPS_LIMITS.index(fps) if fps in FPS_LIMITS else 0
        return [row('Performance Overlay', OVERLAY[level], 'cycle',
                    adjust=lambda d: s.set_perf('overlay', (level + d) % len(OVERLAY))),
                row('Frame Rate Limit', s.fps_label(), 'cycle',
                    adjust=lambda d: s.set_perf('fps', FPS_LIMITS[(i + d) % len(FPS_LIMITS)]))]

    def rows_performance(self):
        p = self.profiles
        picked = profiles.IDS[self.profile_col]
        strip = row('Profile', '', 'profiles', act=lambda: p.select(picked), do='Use',
                    hold=0 if picked == p.current else CHANGE, id='profile.' + picked)
        modes = list(profiles.MATCH)
        if p.error:
            now = 'Failed'
        elif p.actual:
            now = f'{p.actual[0]}–{p.actual[1]} MHz · CPU {profiles.CPU.get(p.actual[2], p.actual[2])}'
        else:
            now = 'Reading…'

        def step(d):
            self.sys.prefs['profile_match'] = modes[(modes.index(p.match) + d) % len(modes)]
            self.sys.save_prefs()

        def rule(d):
            rules = list(memory.RULES)
            self.sys.prefs['memory_rule'] = rules[(rules.index(memory.rule(self.sys.prefs)) + d) % len(rules)]
            self.sys.save_prefs()
        return [strip, row('GPU', now, 'info'), *self.units_row(),
                row('Profile Mismatch', profiles.MATCH[p.match], 'cycle', adjust=step,
                    detail='For games that need a different performance profile.',
                    facts=[('Ask', 'Choose before the game starts'), ('Switch Automatically', 'Change the profile, then start'), ('Ignore', 'Keep the active profile')]),
                row('Low Memory', memory.RULES[memory.rule(self.sys.prefs)], 'cycle', adjust=rule,
                    detail='For games that need more memory than is free.',
                    facts=[('Block', 'The game does not start'), ('Ask', 'Choose before the game starts'), ('Allow', 'Always start the game')]),
                row('Edit Profiles', act=lambda: self.open_sub('profiles'))]

    def rows_profiles(self):
        p = self.profiles
        return [row(profiles.NAMES[name], p.summary(name) + (' · Changed' if p.changed(name) and name != 'custom' else ''),
                    act=lambda name=name: self.open_profile(name)) for name in profiles.IDS]

    def open_profile(self, name):
        p = self.profiles

        def cycle(label, key, options, shown):
            value = p.values(name)[key]
            at = options.index(value) if value in options else 0
            return row(label, shown(value), 'cycle',
                       adjust=lambda d: p.edit(name, key, options[(at + d) % len(options)]))

        def rows():
            v = p.values(name)
            mhz = lambda value: f'{value} MHz'
            speeds = [x for x in profiles.SPEEDS if p.floor <= x <= p.ceiling]
            return [cycle('GPU Maximum', 'max', speeds, mhz),
                    cycle('GPU Minimum', 'min', [x for x in speeds if x <= v['max']], mhz),
                    cycle('GPU Response', 'ramp', list(profiles.RAMP), lambda x: profiles.RAMP[x][0]),
                    *([{**cycle('Compute Units', 'units', list(units.CHOICES), lambda x: f'{x} of 40'),
                        'detail': 'Applies to the next game. Fewer units reduce performance.'}] if p.has_units() else []),
                    cycle('CPU Mode', 'cpu', list(profiles.CPU), profiles.CPU.get),
                    row('Profile', 'Active', 'info') if p.current == name else
                    row('Use This Profile', act=lambda: p.select(name), do='Use', hold=CHANGE, id='profile.' + name)] + (
                        [row('Reset to Default', act=lambda: p.reset(name), do='Reset', hold=CHANGE)] if p.changed(name) else [])
        self.push(profiles.NAMES[name] + ' Profile', rows)

    def need_row(self, system):
        """The performance profile that a console's games want."""
        p, ids = self.profiles, profiles.IDS[:3]

        def step(d):
            self.sys.prefs.setdefault('profile_needs', {})[system] = ids[(ids.index(p.needed(system)) + d) % 3]
            self.sys.save_prefs()
        return row('Performance Profile', profiles.NAMES[p.needed(system)], 'cycle', adjust=step)
