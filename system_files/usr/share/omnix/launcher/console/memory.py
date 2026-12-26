"""Memory: whether there is enough for a game before it starts, and who has to go when there is none left.

The BIOS divides the board's 16 GB between graphics and programs. With little set aside for graphics, games take what
their graphics need from the programs' part, and a PS5 game always does. Linux does not count that part as the
emulator's, so when memory ran out (24 December 2026) Omnix and the desktop were ended first and the game last.

How large a game is on the disk says nothing about this: a 100 GB game loads a small part of itself. So what a game
needs is what it was seen to take the last times; until then, what games of its console usually take."""
import os
import time
from pathlib import Path

import people

# Free GB below which a game has no chance, by emulator. Large PS5 games fill 12 to 14 of the board's 16 with Linux and Omnix in it.
USUAL = {'kyty': 10, 'shadps4': 6, 'rpcs3': 3.5, 'ryujinx': 3.5, 'xenia': 3, 'cemu': 3, 'vita3k': 2, 'pcsx2': 1.5, 'xemu': 1.5,
         'dolphin': 1.5, 'primehack': 1.5}
OTHERS = .5
MARGIN = .3       # GB on top of the most it was seen to take
LONG = 300        # seconds played after which a game has shown what it takes
RULES = {'stop': 'Do not start it', 'ask': 'Ask first', 'off': 'Start it'}
FIRST = 1000      # Linux's scale for who is ended first: programs of the desktop are at 200, this is the end of it
LAST = (0, 100)   # the lowest places a program may give itself: which one depends on how it was started
SCREEN = ('kwin_wayland', 'Xwayland')  # without them there is no Omnix


def rule(prefs):
    return prefs.get('memory_rule') if prefs.get('memory_rule') in RULES else 'stop'


def table(path):
    try:
        return {k.rstrip(':'): int(v) for k, v, *_ in (line.split() for line in Path(path).read_text().splitlines())}
    except (OSError, ValueError):
        return {}


def free():
    """GB a game could take now, or None when unknown."""
    now = table('/proc/meminfo')
    if 'MemAvailable' not in now:
        return None
    # GPUReclaim: graphics memory the driver keeps for reuse and gives back on demand
    return min(now['MemTotal'], now['MemAvailable'] + now.get('GPUReclaim', 0)) / 1048576


def graphics():
    """GB set aside for graphics in the BIOS, or None when unknown."""
    sizes = []
    for path in Path('/sys/class/drm').glob('card*/device/mem_info_vram_total'):
        try:
            sizes.append(int(path.read_text()) / 1073741824)
        except (OSError, ValueError):
            pass
    return max(sizes, default=None)


def ended():
    """How many programs Linux has ended for lack of memory since the console was started."""
    return table('/proc/vmstat').get('oom_kill', 0)


def first_to_go(pid):
    """If memory runs out, Linux ends this program, and what it starts, before anything else."""
    try:
        Path(f'/proc/{pid}/oom_score_adj').write_text(str(FIRST))
        return True
    except OSError:  # it has already ended
        return False


def last_to_go():
    """Omnix and what draws the screen are ended after everything else.

    Linux may need a second program to end while the memory of the first is still being given back. Then it takes some
    other part of the desktop, which starts again by itself."""
    mine = [os.getpid()]
    for path in Path('/proc').glob('[0-9]*/comm'):
        try:
            if path.read_text().strip() in SCREEN and path.stat().st_uid == os.getuid():
                mine.append(int(path.parent.name))
        except OSError:  # ended meanwhile
            pass
    for pid in mine:
        place = Path(f'/proc/{pid}/oom_score_adj')
        for value in LAST:
            try:
                if int(place.read_text()) > value:
                    place.write_text(str(value))
                break
            except OSError:  # not that low
                pass


class Watch:
    """What one game takes while it runs."""
    def __init__(self):
        self.start = self.low = free()
        self.since, self.ended = time.monotonic(), ended()

    def look(self):
        now = free()
        if now is not None and self.low is not None:
            self.low = min(self.low, now)

    def ran_out(self):
        return ended() > self.ended


class Needs:
    """What every game took, for all people of this console: {game: {split, most, seconds, fine, short}}, in GB."""
    def __init__(self):
        self.path = people.ROOT/'memory.json'
        self.data = people.read(self.path)

    @staticmethod
    def split():
        """What was seen with another division of the memory does not count."""
        return round(graphics() or 0, 1)

    def seen(self, key):
        found = self.data.get(key)
        return found if isinstance(found, dict) and found.get('split') == self.split() else {}

    def need(self, key, backend):
        seen, need = self.seen(key), USUAL.get(backend, OTHERS)
        if seen.get('most'):
            if seen.get('seconds', 0) >= LONG:
                need = seen['most'] + MARGIN
                if seen.get('fine'):  # it ran with this much
                    need = min(need, seen['fine'])
            else:
                need = max(need, seen['most'] + MARGIN)
        if seen.get('short'):  # it was not enough
            need = max(need, seen['short'] + MARGIN)
        return need

    def missing(self, key, backend):
        """(free GB, GB needed) when there is not enough, else None."""
        now, need = free(), self.need(key, backend)
        return (now, need) if now is not None and now < need else None

    def learn(self, key, watch, ran_out):
        if watch.start is None:
            return
        seen, played = dict(self.seen(key)), time.monotonic() - watch.since
        seen.update(split=self.split(), most=round(max(seen.get('most', 0), watch.start - watch.low), 2),
                    seconds=round(max(seen.get('seconds', 0), played)))
        if ran_out:
            seen['short'] = round(max(seen.get('short', 0), watch.start), 2)
        elif played >= LONG:
            seen['fine'] = round(min(seen.get('fine', 99), watch.start), 2)
            if seen.get('short', 0) >= watch.start:
                del seen['short']
        self.data[key] = seen
        people.write(self.path, self.data)
