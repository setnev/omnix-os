"""Performance profiles: how fast the BC-250's graphics and processor may run, and which profile a console needs.

The graphics side goes through the cyan-skillfish governor, which takes changes live and without a password and keeps
its own heat protection; its configured range is the limit here as well. The processor side is the desktop's power mode."""
import subprocess

import units

GOVERNOR = 'com.cyanskillfish.Governor'
OBJECT = '/com/cyanskillfish/Governor'
IDS = ('retro', 'modern', 'nextgen', 'custom')
NAMES = {'retro': 'Retro', 'modern': 'Modern', 'nextgen': 'Next-Gen', 'custom': 'Custom'}
ABOUT = {'retro': 'Saves power, for older consoles', 'modern': 'More power, for demanding emulators',
         'nextgen': 'Everything this chip can give', 'custom': 'Your own settings'}
# max/min: graphics MHz (the minimum counts only while a game runs); 0 = the most the governor allows
DEFAULTS = {'retro': {'max': 1175, 'min': 1000, 'cpu': 'power-saver', 'ramp': 'relaxed', 'units': 40},
            'modern': {'max': 1500, 'min': 1000, 'cpu': 'balanced', 'ramp': 'normal', 'units': 40},
            'nextgen': {'max': 0, 'min': 1500, 'cpu': 'performance', 'ramp': 'quick', 'units': 40},
            'custom': {'max': 0, 'min': 1000, 'cpu': 'balanced', 'ramp': 'normal', 'units': 40}}
CPU = {'power-saver': 'Power saving', 'balanced': 'Balanced', 'performance': 'Full speed'}
# how busy (from, to) the graphics are kept: less busy means the clock rises sooner
RAMP = {'relaxed': ('Relaxed', .70, .85), 'normal': ('Normal', .50, .65), 'quick': ('Quick', .35, .50)}
SPEEDS = (1000, 1175, 1350, 1500, 1600, 1700)
MATCH = {'ask': 'Ask me', 'auto': 'Change by itself', 'off': 'Do not check'}
NEEDS = {**dict.fromkeys(('ps3', 'ps4', 'ps5', 'xbox360', 'switch', 'steam', 'windows', 'pc'), 'nextgen'),
         **dict.fromkeys(('ps2', 'gc', 'wii', 'wiiu', 'xbox', 'dreamcast', 'saturn', 'saturnjp', 'n3ds', 'psp',
                          'psvita', 'naomi', 'naomi2', 'naomigd', 'atomiswave', 'model2', 'model3', 'triforce',
                          'chihiro'), 'modern')}


def command(argv):
    """(worked, output) of a system bus call."""
    try:
        p = subprocess.run(['busctl', '--system', *argv], capture_output=True, text=True, timeout=8)
        return p.returncode == 0, (p.stdout or p.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, str(error)


class Profiles:
    def __init__(self, ui, sys):
        self.ui, self.sys = ui, sys
        self.command = command
        self.applied = None      # the last request made
        self.actual = None       # (min, max, processor mode) read back from the hardware
        self.error = ''
        self.ceiling = 1700      # both are read from the governor
        self.floor = 1000

    # ----- what is chosen -----
    @property
    def current(self):
        name = self.sys.prefs.get('profile')
        return name if name in IDS else 'modern'

    def values(self, name):
        own = self.sys.prefs.get('profiles', {}).get(name, {})
        v = {**DEFAULTS[name], **{k: x for k, x in own.items() if k in DEFAULTS[name]}}
        v['units'] = v['units'] if v['units'] in units.CHOICES else units.CHOICES[-1]
        v['max'] = min(v['max'] or self.ceiling, self.ceiling)
        v['min'] = max(self.floor, min(v['min'], v['max']))
        return v

    def changed(self, name):
        return bool(self.sys.prefs.get('profiles', {}).get(name))

    def summary(self, name):
        v = self.values(name)
        some = f" · {v['units']} units" if self.has_units() else ''
        return f"{v['max']} MHz{some} · {CPU[v['cpu']]}"

    def effects(self, name):
        """What choosing it changes: [(what, the value now, the value with it)], the same twice where nothing changes."""
        new, now = self.values(name), self.values(self.current)
        speed = lambda v: f"{v['min']}–{v['max']}" if v['min'] < v['max'] else str(v['max'])
        a, b = speed(now), speed(new)
        if a == b and now['ramp'] != new['ramp']:  # only how soon the clock rises
            a, b = (f"{speed(v)} MHz, {RAMP[v['ramp']][0].lower()}" for v in (now, new))
        elif a == b:
            a = b = b + ' MHz'
        else:
            b += ' MHz'
        if self.has_units():
            a, b = (a + f" · {now['units']} units", b + f" · {new['units']} units") if a != b or now['units'] != new['units'] else (
                b + f" · {new['units']} units",) * 2
        return [('Graphics', a, b), ('Processor', CPU[now['cpu']], CPU[new['cpu']])]

    def has_units(self):
        """Whether all 40 graphics units run, so that a profile can choose how many of them a game gets."""
        return units.LOADED.exists()

    def game_env(self):
        """For a game that starts now. The other settings are applied to the chip itself, by sync()."""
        return units.limit(self.values(self.current)['units']) if self.has_units() else {}

    def select(self, name):
        self.sys.prefs['profile'] = name
        self.sys.save_prefs()
        self.sync()

    def edit(self, name, key, value):
        self.sys.prefs.setdefault('profiles', {}).setdefault(name, {})[key] = value
        self.sys.save_prefs()
        self.sync()

    def reset(self, name):
        self.sys.prefs.get('profiles', {}).pop(name, None)
        self.sys.save_prefs()
        self.sync()

    # ----- which one a game needs -----
    @property
    def match(self):
        mode = self.sys.prefs.get('profile_match')
        return mode if mode in MATCH else 'ask'

    def needed(self, system):
        own = self.sys.prefs.get('profile_needs', {}).get(system)
        return own if own in IDS else NEEDS.get(system, 'retro')

    def mismatch(self, system):
        """The profile this console should have, or None when the current one will do."""
        need, now = self.needed(system), self.current
        if need == now:
            return None
        if now == 'custom' and self.values('custom')['max'] >= self.values(need)['max']:
            return None  # hand-made, and fast enough
        return need

    def too_slow(self, need):
        return self.values(self.current)['max'] < self.values(need)['max']

    # ----- applying -----
    def target(self):
        """What the hardware should be set to now. Full clocks are for games: in the menus the chip may rest."""
        v = self.values(self.current)
        playing = bool(self.ui.running) or self.ui.external == 'steam'
        cpu = v['cpu'] if playing or v['cpu'] != 'performance' else 'balanced'
        return v['min'] if playing else self.floor, v['max'], cpu, v['ramp']

    def sync(self):
        """Bring the hardware in line; cheap when nothing changed. Called every two seconds and after a change."""
        want = self.target()
        if want == self.applied or 'profile' in self.sys.busy:
            return

        def job():
            limits = [self.read_range('Initial'), self.read_range('Allowed')]
            if limits[0]:
                self.floor = limits[0][0] or self.floor
                self.ceiling = limits[0][1] or (limits[1] or (0, self.ceiling))[1]
            low, high, cpu, ramp = self.target()
            _, lo, hi = RAMP[ramp]
            errors = []
            for argv in (['call', GOVERNOR, OBJECT, GOVERNOR + '.PerformanceMode', 'SetRange', 'uu', str(low), str(high)],
                         ['call', GOVERNOR, OBJECT, GOVERNOR + '.PerformanceMode', 'SetLoadTarget', 'dd', str(lo),
                          str(hi)],
                         ['set-property', 'net.hadess.PowerProfiles', '/net/hadess/PowerProfiles',
                          'net.hadess.PowerProfiles', 'ActiveProfile', 's', cpu]):
                ok, out = self.command(argv)
                if not ok:
                    errors.append(out.splitlines()[0] if out else 'no answer')
            ok, out = self.command(['get-property', 'net.hadess.PowerProfiles', '/net/hadess/PowerProfiles',
                                    'net.hadess.PowerProfiles', 'ActiveProfile'])
            now = self.read_range('Current')
            actual = (*now, out.split('"')[1] if ok and '"' in out else '') if now else None
            if now and now != (low, high) and not errors:
                errors.append(f'the graphics stayed at {now[0]}–{now[1]} MHz')
            return (low, high, cpu, ramp), actual, '; '.join(errors)

        def done(result):
            self.applied, self.actual, error = result
            if error and error != self.error:
                self.sys.say('Could not set the performance profile: ' + error)
            self.error = error
        self.sys.work('profile', job, done)

    def read_range(self, which):
        values = []
        for key in ('Min', 'Max'):
            ok, out = self.command(['get-property', GOVERNOR, f'{OBJECT}/Range/{which}', GOVERNOR + '.Range', key])
            if not ok or not out.split()[-1:] or not out.split()[-1].isdigit():
                return None
            values.append(int(out.split()[-1]))
        return tuple(values)
