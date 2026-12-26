"""Who has the controllers while the Guide lies over a game.

There is one lease at a time. The launcher's controller thread (gamepad.poll_pads) takes the pads for itself, the game's
own controller bridge (controller_bridge.py) is told to hold still and answers that it does, and only then is the Guide
shown. The way back is the same in reverse: everything is let go first, then the game gets its input again.

The bridge is part of another process. What the two tell each other are locks on small files. The kernel drops a lock
when its process ends, however it ends, so a crash on either side never leaves a game without its controllers."""
import fcntl
import json
import os
import threading
import time
from pathlib import Path

CLOSED, ACQUIRING, OPEN, RELEASING = 'closed', 'acquiring', 'open', 'releasing'
PATIENCE = 2.0    # seconds to wait for a moment with nothing pressed, before the usual menu opens instead
TAKE, GIVE = .30, .35  # how far a stick or trigger may be from rest to take a pad, and to hand it back
VARIABLE = 'OMNIX_PAD_GATE'  # where a game's bridge finds the files


def neutral(buttons, axes, limit=TAKE):
    """Nothing pressed, no stick pushed and no trigger pulled."""
    return not buttons and max(map(abs, axes), default=0) < limit


class Flag:
    """Up for as long as the process that raised it lives and has not lowered it."""
    def __init__(self, path):
        self.path, self.mine, self.probe = Path(path), None, None

    def open(self):
        return os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)

    def raise_(self):
        """False when somebody else is just looking at it, or has raised it: try again."""
        if self.mine is None:
            fd = self.open()
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                os.close(fd)
                return False
            self.mine = fd
        return True

    def lower(self):
        if self.mine is not None:
            os.close(self.mine)
            self.mine = None

    def up(self):
        if self.mine is not None:
            return True
        if self.probe is None:
            self.probe = self.open()
        try:
            fcntl.flock(self.probe, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(self.probe, fcntl.LOCK_UN)
        return False

    def close(self):
        self.lower()
        if self.probe is not None:
            os.close(self.probe)
            self.probe = None


class Gate:
    """Between the launcher and the bridge of one game. Each side makes its own from the same path."""
    def __init__(self, base):
        self.base = str(base)
        self.wait, self.bridge, self.still = (Flag(self.base + end) for end in ('.wait', '.bridge', '.still'))
        self.players = Path(self.base + '.players')

    # ----- the launcher's side -----
    def shut(self):
        """Ask the bridge to hold still. True once it does, or when this game has none."""
        return self.wait.raise_() and (not self.bridge.up() or self.still.up())

    def lift(self):
        """Let the bridge go on. True once it has."""
        self.wait.lower()
        return not self.bridge.up() or not self.still.up()

    def who(self):
        """{player: key of the controller} as the bridge has it, or None when it has not said."""
        try:
            data = json.loads(self.players.read_text())
            return {int(port): key for port, key in data.items()} if self.bridge.up() else None
        except (OSError, ValueError, AttributeError):
            return None

    # ----- the bridge's side -----
    def here(self):
        for _ in range(50):
            if self.bridge.raise_():
                return True
            time.sleep(.002)
        return False

    def answer(self, still):
        """After the players' virtual pads were brought to rest, or after their first real input again."""
        if still:
            self.still.raise_()
        else:
            self.still.lower()

    def tell(self, players):
        try:
            tmp = Path(self.base + '.tmp')
            tmp.write_text(json.dumps(players))
            tmp.replace(self.players)
        except OSError:
            pass

    def close(self):
        for flag in (self.still, self.bridge, self.wait):
            flag.close()

    def remove(self):
        """The game is over."""
        self.close()
        for path in (*(f.path for f in (self.wait, self.bridge, self.still)), self.players):
            path.unlink(missing_ok=True)


def gate_folder():
    return Path(os.environ.get('XDG_RUNTIME_DIR') or f'/tmp/omnix-{os.getuid()}') / 'omnix-pads'


def new_gate(ident, folder=None):
    """A gate for a game that starts now; None when there is no place for its files."""
    folder = Path(folder or gate_folder())
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        for old in folder.iterdir():  # of a launcher that did not get to tidy up
            pid = old.name.split('-')[0]
            if pid.isdigit() and not Path('/proc', pid).exists():
                old.unlink(missing_ok=True)
        return Gate(folder / f'{os.getpid()}-{ident}')
    except OSError:
        return None


class Lease:
    """The state of the hand-over. The launcher asks and releases; the controller thread reports what it has got.

    tell(token, what, detail) is called from the controller thread: 'open', 'denied', 'lost', 'found' or 'closed'."""
    def __init__(self, tell, clock=time.monotonic, patience=PATIENCE):
        self.tell, self.clock, self.patience = tell, clock, patience
        self.lock = threading.Lock()
        self.state, self.token, self.count = CLOSED, None, 0
        self.owner = None      # the path of the pad that opened the Guide: the others are not listened to
        self.gate = None
        self.since = 0
        self.lost = False
        self.held = self.present = frozenset()
        self.strict = False    # the Guide is switched on: pads change hands only with sticks and triggers at rest too

    # ----- the launcher -----
    def request(self, owner=None, gate=None):
        """A token for a new lease. An earlier one has no say any more."""
        with self.lock:
            if self.gate is not gate and self.gate:
                self.gate.lift()
            self.count += 1
            self.token, self.owner, self.gate = self.count, owner, gate
            self.state, self.since, self.lost = ACQUIRING, self.clock(), False
            return self.token

    def release(self, token):
        """Safe to call more than once, and from any path that ends things. False when that lease is not the current one."""
        with self.lock:
            if token is None or token != self.token or self.state not in (ACQUIRING, OPEN):
                return False
            self.state, self.since = RELEASING, self.clock()
            return True

    def own(self, token, path):
        """Who is listened to from now on; None: every pad."""
        with self.lock:
            if token == self.token and self.state in (ACQUIRING, OPEN):
                self.owner, self.lost = path, False

    def forget(self, gate):
        """Its game is over: the files can go."""
        with self.lock:
            if self.gate is gate:
                self.gate = None
        gate.remove()

    # ----- the controller thread -----
    def wanted(self):
        return self.state in (ACQUIRING, OPEN)

    def busy(self):
        return self.state in (ACQUIRING, RELEASING)

    def muted(self, path):
        """True for a pad that must not move the Guide: the game may still hear it, or it is not the one that opened it."""
        with self.lock:
            return self.state == OPEN and (path not in self.held or self.owner in self.present and path != self.owner)

    def report(self, held, present):
        """After each look at the pads. held: those taken for ourselves."""
        news = []
        with self.lock:
            self.held, self.present = frozenset(held), frozenset(present)
            token = self.token
            if self.state in (ACQUIRING, OPEN):
                still = self.gate.shut() if self.gate else True
                there = self.owner in self.present if self.owner else bool(self.present)
            if self.state == ACQUIRING:
                if not there:
                    self.state = RELEASING
                    news.append(('denied', 'the controller is gone'))
                elif still and (self.owner in self.held if self.owner else self.held):
                    self.state = OPEN
                    news.append(('open', round(self.clock() - self.since, 3)))
                elif self.clock() - self.since > self.patience:
                    self.state = RELEASING
                    news.append(('denied', 'the bridge does not answer' if not still else 'something stays pressed'))
            elif self.state == OPEN and self.lost == there:
                self.lost = not there
                news.append(('lost' if self.lost else 'found', ''))
            if self.state == RELEASING and not self.held and (not self.gate or self.gate.lift()):
                self.state, self.gate, self.owner = CLOSED, None, None
                news.append(('closed', round(self.clock() - self.since, 3)))
        for what, detail in news:
            self.tell(token, what, detail)
