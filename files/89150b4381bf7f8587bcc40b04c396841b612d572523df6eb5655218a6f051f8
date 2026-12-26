"""What the Guide knows about the game that runs: measurements, controllers, pictures and saves.

Everything here is read on worker threads and kept with the time it was read. An answer that belongs to an earlier game
is thrown away. Nothing is made up: what could not be read is missing, and what is old says so."""
import os
import re
import shutil
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import saves as save_data
from game_process import session_of

FRESH, OLD = 3.5, 30   # seconds: a measurement counts as live, and as worth showing at all
PICTURES = Path.home() / 'Pictures/Screenshots'


@dataclass(frozen=True)
class Reading:
    """One measurement. quality: 'measured', 'old' (with its age) or 'none'."""
    value: str | None
    at: float

    def quality(self, now):
        if self.value is None or now - self.at > OLD:
            return 'none'
        return 'measured' if now - self.at <= FRESH else 'old'


def readings(perf, at):
    """The Performance tab's cells from SystemSettings.sample_perf: [(label, Reading)].

    Omnix cannot measure a game's frame rate itself; the overlay in the game shows it."""
    get = lambda key: Reading((perf or {}).get(key) or None, at)
    memory = (perf or {}).get('ram')
    return [('Frame rate', Reading(None, at)), ('Frame time', Reading(None, at)), ('Power', get('power')),
            ('Graphics load', get('gpu')), ('Graphics speed', get('gpu_clock')), ('Graphics heat', get('gpu_temp')),
            ('Memory in use', Reading(memory.split(' / ')[0] + ' GiB' if memory else None, at)),
            ('Processor speed', get('cpu_clock')), ('Processor heat', get('cpu_temp'))]


class Facts:
    """Background readings, one of each kind at a time. later(function) runs something on the main loop."""
    def __init__(self, later, changed, clock=time.monotonic):
        self.later, self.changed, self.clock = later, changed, clock
        self.game = None      # whose answers count
        self.data = {}        # name: (answer, when)
        self.busy = set()

    def start(self, game):
        if game != self.game:
            self.game, self.data = game, {}

    def get(self, name, default=None):
        return self.data[name][0] if name in self.data else default

    def at(self, name):
        return self.data[name][1] if name in self.data else 0

    def read(self, name, job):
        """job() on a thread; its answer is kept unless another game has started meanwhile."""
        game = self.game
        if (game, name) in self.busy:
            return False
        self.busy.add((game, name))

        def work():
            try:
                answer, worked = job(), True
            except Exception as error:  # a reading that fails is a reading that is missing
                answer, worked = error, False
            self.later(lambda: done(answer, worked))

        def done(answer, worked):
            self.busy.discard((game, name))
            if game == self.game:
                self.data[name] = (answer if worked else None, self.clock())
                self.changed(name)
            return False
        threading.Thread(target=work, name='guide-' + name, daemon=True).start()
        return True


# ----- pictures -----
def can_capture(which=shutil.which, folder=PICTURES):
    """'' when a picture can be taken, else why not."""
    if not which('spectacle') or not which('systemd-run'):
        return 'This system has no screenshot program that Omnix can use.'
    place = folder
    while not place.exists() and place != place.parent:
        place = place.parent
    return '' if os.access(place, os.W_OK) else 'The folder for pictures cannot be written to.'


def newest(folder=PICTURES, count=3):
    """The latest pictures: [(path, when)]. Only real files of the folder itself, whatever it holds."""
    found = []
    try:
        with os.scandir(folder) as entries:
            for e in entries:
                if e.name.lower().endswith('.png') and not e.name.startswith('.') and e.is_file(follow_symlinks=False):
                    info = e.stat(follow_symlinks=False)
                    if info.st_size:
                        found.append((e.path, info.st_mtime))
    except OSError:
        return []
    return sorted(found, key=lambda f: -f[1])[:count]


# ----- saves -----
def plain(text):
    return re.sub(r'[^a-z0-9]+', '', re.sub(r'[(\[].*?[)\]]', '', text or '').casefold())


def own_saves(found, console, game):
    """The save files of one game among all that were found (saves.scan). Memory cards hold many games and do not count."""
    names = {plain(game.get('name')), plain(Path(game.get('path') or '').stem)} - {''}
    same = [s for s in found if plain(s['name']) in names or plain(Path(s['path']).stem) in names]
    sure = [s for s in same if plain(s['console']) == plain(console)]
    return sure or [s for s in same if s['console'] in ('Other', 'Multi-system', 'RetroArch')]


def last_backup(some):
    """When any of these saves was last backed up, or None."""
    times = []
    for save in some:
        for f in save_data.backups(save)[:1]:
            try:
                times.append(f.stat().st_mtime)
            except OSError:
                pass
    return max(times, default=None)


# ----- the game's processes -----
def reads_raw(leader, event):
    """Whether the game reads this controller past the kernel's input devices, where a pad cannot be taken from it.

    Only what can be seen counts: a program in a sandbox may hide its open files."""
    try:
        node = Path('/sys/class/input', Path(event).name, 'device/device/hidraw')
        raw = {'/dev/' + p.name for p in node.iterdir()}
    except (OSError, TypeError):
        return False
    for pid in session_of(leader):
        try:
            if any(os.readlink(f) in raw for f in Path('/proc', str(pid), 'fd').iterdir()):
                return True
        except OSError:
            continue
    return False
