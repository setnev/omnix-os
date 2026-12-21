"""The hardware test from the launcher's side: it drives the root helper (system/omnix-hwtest), which holds speed and voltage and
watches the heat, and the load (hwload.py), which finds wrong answers. One session at a time, on a thread of the caller.

Only the base is here: one step at a time with a result. Which steps a test takes is in hwsearch.py."""
import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

PLACES = ('/usr/libexec/omnix/omnix-hwtest', '/usr/local/libexec/omnix/omnix-hwtest')
STATE = Path('/var/lib/omnix/hwtest.json')
LOAD = Path(__file__).with_name('hwload.py')
SILENT = 10   # seconds without a round until the load counts as stuck; the helper counts longer
OFF = 40      # MHz below what was asked: the chip slowed itself down


def helper():
    return next((p for p in PLACES if os.access(p, os.X_OK)), None)


def last_crash(path=STATE):
    """The step that the console crashed at, when that is the last thing that happened. None otherwise."""
    try:
        state = json.loads(path.read_text())
        boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        trying = state.get('trying')
        if trying and trying.get('boot') != boot:
            return trying
        last = state['steps'][-1]
        return last if last.get('result') == 'crash' else None
    except (OSError, ValueError, KeyError, IndexError, AttributeError):
        return None


class Lines:
    """The lines of JSON that a process prints, read on a thread."""
    def __init__(self, process):
        self.process, self.queue = process, queue.Queue()
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        for line in self.process.stdout:
            try:
                self.queue.put(json.loads(line))
            except ValueError:
                pass
        self.queue.put(None)

    def next(self, wait):
        """A line, {} when none came in time, None at the end."""
        try:
            return self.queue.get(timeout=wait)
        except queue.Empty:
            return {}


class Session:
    def __init__(self, command=None, load=None, tell=None):
        self.tell = tell or (lambda event: None)  # every answer of the helper, for a page; called on the caller's thread
        self.load = load or [sys.executable, '-I', str(LOAD)]
        self.stopped = threading.Event()
        command = command or ['pkexec', helper() or PLACES[0], 'run']
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        self.lines = Lines(self.process)
        self.ready = self.wait_for('ready', 60)
        self.ended = None if self.ready else 'start'

    def ask(self, **request):
        try:
            self.process.stdin.write(json.dumps(request) + '\n')
            self.process.stdin.flush()
        except (OSError, ValueError):
            self.ended = self.ended or 'closed'

    def wait_for(self, event, seconds):
        """That answer, or None when another end came first."""
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            a = self.lines.next(left)
            if a is None:
                self.ended = 'closed'
                return None
            if a:
                self.tell(a)
                if a.get('event') == event:
                    return a
                if a.get('event') in ('refused', 'end'):
                    self.refused = a.get('why')
                    return None
        return None

    def stop(self):
        """From any thread: the step that runs ends within a moment."""
        self.stopped.set()

    def rest(self, seconds):
        """The readings of some seconds at the slowest speed, without a load: [{'gpu', 'cpu', 'board', 'mhz'}]"""
        out, end = [], time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0 and not self.ended and not self.stopped.is_set():
            a = self.lines.next(min(left, .5))
            if a is None:
                self.ended = 'ended'
            elif a:
                self.tell(a)
                if a['event'] == 'reading' and 'gpu' in a and 'cpu' in a:
                    out.append(a)
                elif a['event'] == 'end':
                    self.ended = 'ended'
        return out

    def step(self, mhz, mv, seconds, env=None, kinds=('check',), watch=None):
        """Run the load at this speed. kinds: what hwload.py does, at the same time; the first one shows that the graphics live.
        watch(reading, seconds): called with every reading; what it returns ends the step with that result. {'result': 'passed', 'errors', 'stuck', 'heat', 'stopped', 'refused' ..., 'rate', 'mhz', 'peak'}"""
        out = {'asked': mhz, 'mv': mv, 'result': 'refused', 'rate': 0, 'errors': 0, 'peak': {}}
        self.refused = None
        if self.ended:
            return {**out, 'result': 'ended'}
        while a := self.lines.next(0):  # what is left of before
            self.tell(a)
        self.ask(do='step', mhz=mhz, mv=mv)
        if not self.wait_for('set', 15):
            return {**out, 'why': self.refused or self.ended}
        works = [subprocess.Popen([*self.load, kind, str(seconds + 30)], stdout=subprocess.PIPE, text=True,
                                  env={**os.environ, **(env or {})}) for kind in kinds]
        rounds, *others = map(Lines, works)
        speeds, rates, result = [], [], None
        began = heard = time.monotonic()
        end = None
        try:
            while not result:
                while (r := rounds.next(0)) != {}:
                    if r is None or 'lost' in r:
                        result = 'lost'
                        break
                    heard = time.monotonic()
                    self.ask(do='beat')
                    if 'round' in r:
                        end = end or heard + seconds  # the time counts from the first answer
                        rates.append(r['rate'])
                        out['errors'] = r['errors']
                        if r['errors']:
                            result = 'errors'
                for other in others:
                    while (r := other.next(0)) != {}:
                        if r is None or 'lost' in r:
                            result = result or 'lost'
                            break
                        if r.get('errors'):
                            out['errors'], out['part'] = r['errors'], 'processor'
                            result = 'errors'
                a = self.lines.next(.1)
                if a is None:
                    self.ended = result = 'ended'
                elif a:
                    self.tell(a)
                    if a['event'] == 'reading':
                        if rates and a.get('mhz'):
                            speeds.append(a['mhz'])
                        for k in ('gpu', 'cpu', 'board'):
                            if k in a:
                                out['peak'][k] = max(out['peak'].get(k, 0), a[k])
                        if watch and end and not result and 'gpu' in a and 'cpu' in a:
                            result = watch(a, time.monotonic() - end + seconds)
                    elif a['event'] in ('heat', 'stuck', 'sensors', 'end'):
                        result = a['event']
                    elif a['event'] == 'refused':
                        result, out['why'] = 'refused', a.get('why')
                if result:
                    break
                if self.stopped.is_set():
                    result = 'stopped'
                elif time.monotonic() - heard > SILENT:
                    result = 'stuck'
                elif end and time.monotonic() >= end:
                    result = 'passed'
        finally:
            for work in works:
                work.kill()
                if result != 'stuck':  # a process that waits for frozen graphics cannot be collected
                    work.wait()
        if result == 'passed':
            self.ask(do='passed')
            done = self.wait_for('done', 10)  # the helper has the last word: it may have stopped the step just now
            result = done['result'] if done else 'ended'
        elif result not in ('heat', 'sensors', 'end', 'ended', 'refused'):
            self.ask(do='failed', why=result)
        speeds.sort()
        middle = speeds[len(speeds) // 2] if speeds else None
        out.update(result=result, rate=round(sum(rates[1:]) / len(rates[1:]), 2) if rates[1:] else 0, mhz=middle,
                   slowed=bool(middle and middle < mhz - OFF), seconds=round(time.monotonic() - began))
        return out

    def close(self):
        """Back to the normal settings. True when the helper confirmed that."""
        self.ask(do='stop')
        done = self.wait_for('end', 30)
        try:
            self.process.stdin.close()
        except OSError:
            pass
        try:
            self.process.wait(10)
        except subprocess.TimeoutExpired:
            pass
        self.ended = self.ended or 'closed'
        return bool(done and done.get('normal'))


def prove(command, say=print):
    """Show on a real board that the base can be trusted, see install-hwtest.sh. Mostly at speeds that it runs at every day."""
    bad = []

    def check(what, ok, *more):
        say('OK ' if ok else 'BAD', what, *more)
        if not ok:
            bad.append(what)
    s = Session(command)
    check('ready', s.ready, s.ready or s.refused)
    if not s.ready:
        return False
    say('   watchdog:', 'on' if s.ready['watchdog'] else 'cannot be used here')
    short = lambda a: {k: a.get(k) for k in ('result', 'why', 'mhz', 'rate', 'errors', 'peak')}
    rates = {}
    for mhz, mv in ((1000, 800), (1500, 900), (1700, 920)):
        a = s.step(mhz, mv, 10)
        rates[mhz] = a['rate']
        check(f'{mhz} MHz at {mv} mV', a['result'] == 'passed' and not a['slowed'], short(a))
    check('faster with more speed', rates[1500] > rates[1000] * 1.3, rates)
    now = {}
    s.tell = lambda a: now.update(a) if a.get('event') == 'reading' else None
    for _ in range(20):  # seconds to cool down; the load then has to pass a limit just above
        s.wait_for('reading', 3)
        time.sleep(1)
    while s.wait_for('reading', .2):  # the latest one
        pass
    hot = int(max(now.get('gpu', 99), now.get('cpu', 99))) + 3
    if 60 <= hot <= 90:
        s.ask(do='limit', hot=hot)
        a = s.step(1700, 920, 60)
        check(f'the heat stop, set to {hot} degrees for once', a['result'] == 'heat', short(a))
        s.ask(do='limit', hot=90)
    a = s.step(2050, 1000, 4)
    say('   above 2000 MHz:', short(a), 'expected about', round(rates[1500] * 2050 / 1500, 1))
    check('back to the normal settings', s.close())
    return not bad


if __name__ == '__main__' and sys.argv[1:2] == ['prove']:
    sys.exit(0 if prove(['sudo', '-n', helper(), 'run']) else 1)
