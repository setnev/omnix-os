"""The hardware test: what this chip can do, and what its cooling can hold. Works on hwtest.Session, without a page of its own.

    python3 hwsearch.py quick|full [--name "Printed case 1"] [--room 22] [--top 1700]

1. rest     the temperature without work, at the slowest speed
2. units    all 40 graphics units, and when they give wrong answers the original 24
3. chip     faster and faster, each speed with calculation, drawing and heat; before each it cools down to the same temperature.
            Wrong answers or a crash: once more with a little more voltage, as far as the helper allows, and then the limit is found
4. base     always the same work at the same speed, and then the cooling down: to compare one case or cooler with another
5. cooling  graphics and a game's share of the processor, for a long time: the fastest speed that stays below WARM
A test that crashed the console goes on where it was: every step is saved, and the helper knows which one it crashed at."""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import hwtest

FOLDER = Path.home() / '.local/state/omnix/hardware-tests'
CURVE = ((1000, 800), (1175, 850), (1500, 900), (1600, 910), (1700, 920), (1850, 930), (2000, 960), (2100, 1000), (2230, 1060))
TOP, MORE, MOST = 2230, 75, 1075   # as in the helper, which has the last word
EXTRA = 25                         # millivolts more at a time
WARM, QUIET = 85, 80               # degrees of the hottest sensor, for Next-Gen and for Modern
BASE = 1500
GAME = ('heavy', 'play')
CRASHES = 3
# seconds: one load of a speed, the fixed part, its cooling down, the long part; the speeds; how far below a fault to stay
KINDS = {'quick': {'load': 6, 'base': 180, 'after': 60, 'hold': 600, 'coarse': 100, 'margin': 100},
         'full': {'load': 12, 'base': 300, 'after': 120, 'hold': 1800, 'coarse': 50, 'margin': 50}}
FAULT = ('errors', 'lost', 'stuck', 'crash', 'broken off')


def voltage(mhz, extra=0):
    for (a, low), (b, high) in zip(CURVE, CURVE[1:]):
        if mhz <= b:
            mv = round(low + (high - low) * (max(mhz, a) - a) / (b - a))
            return min(mv + min(extra, MORE), MOST)
    raise ValueError(mhz)


def extra(r, mhz):
    """What this speed needs above the table: as much as the next speed that passed. While searching, what is being tried."""
    return next((p['extra'] for p in (r.get('chip') or {}).get('passed', []) if p['mhz'] >= mhz), r['extra'])


def speeds(kind, top=TOP):
    out = [1000, 1250, 1500, 1600, 1700]
    while out[-1] < TOP:
        out.append(min(TOP, out[-1] + KINDS[kind]['coarse']))
    return [s for s in out if s <= top]


def hottest(r):
    return max(r['gpu'], r['cpu'])


def step25(mhz):
    return int(mhz // 25 * 25)


class Stop(Exception):
    """The test ends here: 'stopped' by somebody, or something that makes going on senseless."""


class Test:
    def __init__(self, session, result, path=None, tell=None):
        self.s, self.r, self.path = session, result, path
        self.tell = tell or (lambda *a: None)
        self.k = KINDS[result['kind']]
        self.last = []

    # ----- what is kept -----
    def save(self):
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix('.tmp')
            with open(tmp, 'w') as f:
                json.dump(self.r, f, indent=1)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)

    def step(self, mhz, seconds, kinds, watch=None, part=''):
        mv = voltage(mhz, extra(self.r, mhz))
        env = {'AMD_CU_MASK': '0x3f'} if self.r.get('units') == 24 else None
        self.tell('step', mhz, mv, '+'.join(kinds), part)
        for again in range(6):
            a = self.s.step(mhz, mv, seconds, env, kinds, watch)
            if a['result'] == 'refused' and a.get('why') == 'too hot':
                self.s.rest(15)  # still warm from before
                continue
            break
        self.tell('result', a)
        self.r['steps'].append({'part': part, 'kinds': list(kinds), **{k: a[k] for k in ('asked', 'mv', 'result', 'mhz', 'rate', 'errors',
                                                                                       'peak', 'why', 'slowed', 'seconds') if k in a}})
        self.save()
        if a['result'] == 'stopped' or self.s.stopped.is_set():
            raise Stop('stopped')
        if a['result'] in ('ended', 'end', 'sensors', 'refused'):
            raise Stop(a.get('why') or a['result'])
        return a

    # ----- the parts -----
    def rest(self):
        if 'rest' in self.r:
            return
        self.tell('part', 'rest')
        seen = self.s.rest(60 if self.r['kind'] == 'full' else 30)
        self.gone()
        if not seen:
            raise Stop('no temperature')
        self.r['rest'] = min(hottest(x) for x in seen)
        self.save()

    def gone(self):
        if self.s.stopped.is_set():
            raise Stop('stopped')
        if self.s.ended:
            raise Stop('ended')

    def cool(self, longest=180):
        """Down to about the temperature of the start, so that no step is worse off than another. Not for ever: the case warms up too."""
        for _ in range(longest // 5):
            seen = self.s.rest(5)
            self.gone()
            if seen and hottest(seen[-1]) <= self.r['rest'] + 4:
                return

    def units(self):
        if 'units' in self.r:
            return
        self.tell('part', 'units')
        crashed = self.crashes_at(1000)
        a = None if crashed else self.step(1000, 10, ('check',), part='units')
        if a and a['result'] == 'passed':
            self.r['units'] = 40 if a['rate'] and self.whole() else None
        elif crashed or a['result'] in FAULT:
            self.r['units'] = 24
            if self.step(1000, 10, ('check',), part='units')['result'] != 'passed':
                raise Stop('wrong answers at the slowest speed')
        else:
            raise Stop('too hot at the slowest speed')
        self.save()

    @staticmethod
    def whole():
        import units
        return units.LOADED.exists()

    def crashes_at(self, mhz):
        return sum(s['result'] in ('crash', 'broken off', 'stuck') and s['asked'] == mhz for s in self.r['steps'])

    def speed(self, mhz):
        """'passed', 'limit', 'heat' or 'slowed'."""
        while True:
            fault = None
            for kind in ('check', 'draw', 'heavy'):
                self.cool()
                a = self.step(mhz, self.k['load'], (kind,), part='chip')
                if a['result'] == 'heat':
                    return 'heat'
                if a['result'] != 'passed':
                    fault = a['result']
                    break
                if a['slowed']:
                    return 'slowed'
            if not fault:
                return 'passed'
            if not self.raise_voltage(mhz):
                return 'limit'

    def raise_voltage(self, mhz):
        if self.crashes_at(mhz) >= 2 or sum(s['result'] == 'crash' for s in self.r['steps']) >= CRASHES:
            return False  # it has been given its chance
        more = self.r['extra'] + EXTRA
        if more > MORE or voltage(mhz, more) <= voltage(mhz, self.r['extra']):
            return False
        self.r['extra'] = more
        self.save()
        return True

    def firmer(self, mhz):
        """A little more voltage for a speed that passed the short steps but not the long one; once."""
        more = extra(self.r, mhz) + EXTRA
        done = self.r['cooling'].setdefault('firmer', [])
        if mhz in done or more > MORE or voltage(mhz, more) <= voltage(mhz, more - EXTRA):
            return False
        done.append(mhz)
        for p in self.r['chip']['passed']:
            if p['mhz'] >= mhz and p['extra'] < more:
                p.update(extra=more, mv=voltage(p['mhz'], more))
        self.r['extra'] = max(self.r['extra'], more)
        return True

    def chip(self):
        c = self.r.setdefault('chip', {'passed': [], 'end': None})
        if c['end']:
            return
        self.tell('part', 'chip')
        for mhz in speeds(self.r['kind'], self.r['top']):
            if any(p['mhz'] == mhz for p in c['passed']):
                continue
            how = 'limit' if self.r.pop('crashed_at', None) == mhz and not self.raise_voltage(mhz) else self.speed(mhz)
            if how == 'passed':
                c['passed'].append({'mhz': mhz, 'mv': voltage(mhz, self.r['extra']), 'extra': self.r['extra']})
                self.save()
                continue
            c['end'], c['at'] = how, mhz
            break
        else:
            c['end'] = 'top'
        if not c['passed']:
            raise Stop({'heat': 'too hot at the slowest speed'}.get(c['end'], 'nothing passed'))
        best = c['passed'][-1]['mhz']
        self.r['extra'] = c['passed'][-1]['extra']  # more did not help the next one
        c['best'] = max(1000, best - self.k['margin']) if c['end'] == 'limit' else best  # a fault was near
        self.save()

    def base(self):
        if 'base' in self.r:
            return
        self.tell('part', 'base')
        if self.r['chip']['best'] < BASE:
            self.r['base'] = None
            return self.save()
        self.cool(300)
        trace = []

        def watch(r, at):
            if not trace or at - trace[-1][0] >= 5:
                trace.append([round(at), r['gpu'], r['cpu'], r.get('board')])
        a = self.step(BASE, self.k['base'], GAME, watch, 'base')
        out = {'mhz': BASE, 'result': a['result'], 'seconds': a['seconds'], 'rate': a['rate'], 'trace': trace, 'after': []}
        began = time.monotonic()
        while time.monotonic() - began < self.k['after'] and (seen := self.s.rest(5)):
            r = seen[-1]
            out['after'].append([round(time.monotonic() - began), r['gpu'], r['cpu'], r.get('board')])
        self.gone()
        end = [max(t[1], t[2]) for t in trace if t[0] >= trace[-1][0] - 30] if trace else []
        if a['result'] == 'passed' and end:
            out['level'] = round(sum(end) / len(end), 1)
        self.r['base'] = out
        self.save()

    def cooling(self):
        c = self.r.setdefault('cooling', {'tried': [], 'mhz': None})
        if c.get('done'):
            return
        self.tell('part', 'cooling')
        self.r.pop('crashed_at', None)
        mhz = min([self.r['chip']['best']] + [t['mhz'] - 100 for t in c['tried'] if t['result'] not in FAULT])
        while mhz >= 1000:
            late = []

            def watch(r, at):
                late.append((at, hottest(r)))
                some = [v for when, v in late if when > at - 5]  # the sensor jumps by some degrees
                return 'warm' if at >= 5 and sum(some) / len(some) >= WARM else None
            a = self.step(mhz, self.k['hold'], GAME, watch, 'cooling')
            c['tried'].append({'mhz': mhz, 'result': a['result'], 'seconds': a['seconds']})
            self.save()
            if a['result'] == 'passed' and not a['slowed']:
                end = [v for at, v in late if at >= self.k['hold'] - 60]
                c.update(mhz=mhz, level=round(sum(end) / len(end), 1) if end else None)
                break
            if a['result'] not in FAULT:
                mhz -= 100
            elif not self.firmer(mhz):  # it only looked good in the short steps
                mhz -= self.k['margin']
                self.r['chip'].update(best=max(1000, mhz), end='limit')
            for _ in range(24):  # not as far down as before the short steps: that would hide a case full of warm air
                seen = self.s.rest(5)
                self.gone()
                if seen and hottest(seen[-1]) < WARM - 8:
                    break
        c['done'] = True
        self.save()

    def go(self):
        try:
            for part in (self.rest, self.units, self.chip, self.base, self.cooling):
                part()
            self.r['profiles'] = profiles(self.r)
            self.r['end'] = 'done'
        except Stop as why:
            self.r['end'] = str(why)
        self.r['finished'] = int(time.time())
        self.save()
        return self.r


def profiles(r):
    """Retro, Modern and Next-Gen from the results: {name: {'max', 'mv', 'limit': 'chip' | 'cooling' | 'top'}}. {} without a cooling result."""
    chip, held = r['chip']['best'], (r.get('cooling') or {}).get('mhz')
    if not held:
        return {}
    best = min(chip, held)
    modern = best * .85
    base, level = r.get('base') or {}, r['cooling'].get('level')
    if level and level > QUIET:  # between the two speeds whose temperature is known
        low = base.get('level')
        modern = min(modern, BASE + (best - BASE) * (QUIET - low) / (level - low)) if low and low < QUIET and best > BASE else \
            min(modern, best - 25 * (level - QUIET))
    modern = max(1000, step25(modern))
    retro = max(1000, min(modern, step25(best * .6)))
    limit = 'cooling' if held < chip else 'top' if r['chip']['end'] == 'top' else 'cooling' if r['chip']['end'] == 'heat' else 'chip'
    return {n: {'max': v, 'mv': voltage(v, extra(r, v)), 'limit': limit} for n, v in (('retro', retro), ('modern', modern), ('nextgen', best))}


def new(kind, name='', room=None, top=TOP):
    return {'version': 1, 'kind': kind, 'name': name, 'room': room, 'top': top, 'started': int(time.time()), 'linux': os.uname().release,
            'extra': 0, 'steps': []}


def unfinished(folder=FOLDER):
    """(path, result) of the latest test when the console crashed or lost power during it, else None."""
    for path in sorted(folder.glob('*.json'), reverse=True)[:1]:
        try:
            r = json.loads(path.read_text())
            if 'end' not in r and r['kind'] in KINDS:
                return path, r
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return None


def take_up(r, crash):
    """The step that the console crashed at belongs to the result; the search then knows what to do."""
    if crash and crash.get('at', 0) >= r['started'] and not any(s.get('at') == crash['at'] for s in r['steps']):
        r['steps'].append({'part': 'crash', 'asked': crash['mhz'], 'mv': crash['mv'], 'at': crash['at'], 'result': 'crash'})
        r['crashed_at'] = crash['mhz']
        if 'chip' in r and r['chip']['end'] and not (r.get('cooling') or {}).get('done'):  # in one of the long parts
            r['chip'].update(best=max(1000, min(r['chip']['best'], crash['mhz'] - 100)), end='limit')  # a crash costs more than a step
            r.setdefault('cooling', {'tried': [], 'mhz': None})['tried'].append({'mhz': crash['mhz'], 'result': 'crash'})
    return r


def governor_range(new=None):
    """The range of speeds that the performance profile had set, and back to it. The helper only knows the governor's own."""
    import profiles as p
    if new is None:
        out = [p.command(['get-property', p.GOVERNOR, p.OBJECT + '/Range/Current', p.GOVERNOR + '.Range', k]) for k in ('Min', 'Max')]
        return [int(x.split()[-1]) for ok, x in out if ok and x.split()[-1].isdigit()]
    return len(new) == 2 and p.command(['call', p.GOVERNOR, p.OBJECT, p.GOVERNOR + '.PerformanceMode', 'SetRange', 'uu', *map(str, new)])[0]


def main(argv, command=None):
    p = argparse.ArgumentParser()
    p.add_argument('kind', choices=[*KINDS, 'resume'])
    p.add_argument('--name', default='')
    p.add_argument('--room', type=float)
    p.add_argument('--top', type=int, default=TOP)
    o = p.parse_args(argv)
    if o.kind == 'resume':
        if not (found := unfinished()):
            return print('Nothing to go on with') or 1
        path, r = found
        take_up(r, hwtest.last_crash())
    else:
        r = new(o.kind, o.name, o.room, min(o.top, TOP))
        path = FOLDER / time.strftime('%Y%m%d-%H%M%S.json')
    before = governor_range()
    s = hwtest.Session(command)
    if not s.ready:
        return print('The helper did not start:', s.refused) or 1
    try:
        Test(s, r, path, lambda *a: print(time.strftime('%H:%M:%S'), *a, flush=True)).go()
    finally:
        print('Normal settings again:', s.close() and governor_range(before))  # the range of the profile in use
    print(json.dumps({k: v for k, v in r.items() if k not in ('steps', 'base')}, indent=1))
    print(path)
    return 0 if r['end'] == 'done' else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
