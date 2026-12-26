"""Carry a game's vibration from its virtual player pad to the controller in the player's hands."""
import os
import select
import sys
import threading
import time

from evdev import InputDevice, UInputError, ecodes as E, ff

import bitdo
import dualsense
import timing

LEVELS = {'Off': 0, 'Light': .55, 'Medium': 1.0, 'Strong': 1.6}
HOLD_MS, RENEW = 1200, .5  # a motor never runs on for longer than this if we should vanish
FAINT = .02  # weaker than this is off: Switch games let a vibration fade to about .01, and a Joy-Con buzzes on at that


class Motors:
    """The physical side: one effect that is rewritten as the strength changes."""
    def __init__(self, path):
        self.path = path
        self.effect = -1
        self.now = (0, 0)
        self.at = 0
        self.dev = InputDevice(path)
        if E.FF_RUMBLE not in self.dev.capabilities().get(E.EV_FF, []):
            self.dev.close()
            raise OSError('no motors')

    def set(self, strong, weak):
        now = time.monotonic()
        if (strong, weak) == self.now and not ((strong or weak) and now - self.at > RENEW):
            return
        self.now, self.at = (strong, weak), now
        if strong or weak:
            self.effect = self.dev.upload_effect(ff.Effect(
                E.FF_RUMBLE, self.effect, 0, ff.Trigger(0, 0), ff.Replay(HOLD_MS, 0),
                ff.EffectType(ff_rumble_effect=ff.Rumble(strong_magnitude=strong, weak_magnitude=weak))))
            self.dev.write(E.EV_FF, self.effect, 1)
        elif self.effect >= 0:
            self.dev.write(E.EV_FF, self.effect, 0)

    def close(self):
        try:
            self.set(0, 0)
        except (OSError, SystemError):
            pass
        self.dev.close()


class BluetoothMotors(bitdo.Motors):
    """An 8BitDo pad over Bluetooth. Its motors keep going by themselves, so only changes are sent, and a reminder."""
    now, at = (0, 0), 0

    def set(self, strong, weak):
        now = time.monotonic()
        if (strong, weak) != self.now or (strong or weak) and now - self.at > RENEW:
            self.now, self.at = (strong, weak), now
            super().set(strong, weak)


class Halves:
    """Both Joy-Cons of a pair: each has a motor of its own, and each gets the game's whole vibration."""
    def __init__(self, path):
        import nintendo
        self.path = path
        self.parts = []
        for half in nintendo.halves(path):
            try:
                self.parts.append(Motors(half))
            except (OSError, SystemError):
                continue
        if not self.parts:
            raise OSError('no motors')
        self.fd = self.parts[0].dev.fd

    def set(self, strong, weak):
        for part in self.parts:
            part.set(strong, weak)

    def close(self):
        for part in self.parts:
            part.close()


def open_motors(path):
    if '+' in path:
        return Halves(path)
    return BluetoothMotors(path) if bitdo.is_bluetooth(path) else Motors(path)


class Game:
    """The virtual side: the effects that one player's game has stored and started."""
    def __init__(self, pad):
        self.pad = pad
        self.effects = {}  # id -> (strong, weak, seconds)
        self.playing = {}  # id -> when it ends
        self.gain = 1.0

    def event(self, event):
        if event.type == E.EV_UINPUT and event.code == E.UI_FF_UPLOAD:
            upload = self.pad.begin_upload(event.value)
            effect = upload.effect
            if effect.type == E.FF_RUMBLE:
                rumble = effect.u.ff_rumble_effect
                self.effects[effect.id] = rumble.strong_magnitude, rumble.weak_magnitude, effect.ff_replay.length / 1000
            upload.retval = 0 if effect.type == E.FF_RUMBLE else -22
            self.pad.end_upload(upload)
        elif event.type == E.EV_UINPUT and event.code == E.UI_FF_ERASE:
            erase = self.pad.begin_erase(event.value)
            self.effects.pop(erase.effect_id, None)
            self.playing.pop(erase.effect_id, None)
            erase.retval = 0
            self.pad.end_erase(erase)
        elif event.type == E.EV_FF:
            if event.code == E.FF_GAIN:
                self.gain = max(0, min(1, event.value / 0xffff))
            elif event.value and event.code in self.effects:
                seconds = self.effects[event.code][2]
                self.playing[event.code] = time.monotonic() + seconds * event.value if seconds else float('inf')
            else:
                self.playing.pop(event.code, None)

    def strength(self):
        now = time.monotonic()
        strong = weak = 0
        for i, end in list(self.playing.items()):
            if now >= end or i not in self.effects:
                del self.playing[i]
                continue
            strong += self.effects[i][0]
            weak += self.effects[i][1]
        asked = (min(1, v / 0xffff) * self.gain for v in (strong, weak))
        return tuple(v if v >= FAINT else 0 for v in asked)


def pulse(power):
    """A trigger that shakes as hard as the game does."""
    if power < .04:
        return None
    return dualsense.effect(0x26, dualsense.spread([max(1, min(8, round(power * 8)))] * 10) + bytes([0, 0, 22]))


class Vibration:
    """A thread of its own: a game that stores an effect waits inside the kernel until it is answered, also while it is
    being closed."""
    def __init__(self, players, path_of, options, rumble_of=None):
        """path_of(port): the event path of that player's controller now. options(port): its 'level' and 'triggers', and
        'chosen', the effects for L2 and R2 that apply when nothing shakes. rumble_of(port): (strong, weak) 0..1 that the
        game asks for some other way than on the player's pad (a virtual DualSense), or None."""
        self.games = {port: Game(player.pad) for port, player in players.items()}
        self.path_of, self.options = path_of, options
        self.rumble_of = rumble_of or (lambda port: None)
        self.poke_read, self.poke_write = os.pipe()
        os.set_blocking(self.poke_write, False)
        self.motors = {}
        self.failed = {}
        self.shaking = set()
        self.held = {}  # port -> [strength, since when, stopped]
        self.stop_read, self.stop_write = os.pipe()
        self.thread = threading.Thread(target=self.run, name='game-vibration', daemon=True)
        self.thread.start()

    def run(self):
        fds = {game.pad.fd: game for game in self.games.values()}
        while True:
            busy = any(game.playing for game in self.games.values()) or any(
                any(self.rumble_of(port) or ()) for port in self.games)
            try:
                ready = select.select([self.stop_read, self.poke_read, *fds], [], [], .03 if busy else .5)[0]
            except (OSError, ValueError):
                break
            if self.stop_read in ready:
                break
            if self.poke_read in ready:
                try:
                    os.read(self.poke_read, 64)
                except OSError:
                    pass
            for fd in ready:
                if fd not in fds:
                    continue
                try:
                    events = list(fds[fd].pad.read())
                except (OSError, SystemError):  # nothing there
                    continue
                for event in events:  # each by itself: behind one that the game gave up on may be one it waits for
                    try:
                        fds[fd].event(event)
                    except (OSError, SystemError, UInputError):
                        continue
            for port, game in self.games.items():
                self.drive(port, self.unstuck(port, self.wanted(port, game)))
        for port in self.games:
            self.drive(port, (0, 0))
        for motors in self.motors.values():
            motors.close()

    def unstuck(self, port, strength, now=None):
        """The strength to give the motors: what the game asks for, unless it has asked for exactly the same vibration for
        timing.now['stuck'] seconds. Then it stops until the game asks for something else. A last resort: see FAINT for the usual case."""
        now = time.monotonic() if now is None else now
        held = self.held.get(port)
        if not held or held[0] != strength:
            self.held[port] = [strength, now, False]
            return strength
        if not any(strength) or now - held[1] < timing.now['stuck']:
            return strength
        if not held[2]:
            held[2] = True
            print(f'Vibration for player {port} stopped: the game asked for the same {strength[0]:.3f}/{strength[1]:.3f} '
                  f'for {timing.now["stuck"]} s without a change', file=sys.stderr, flush=True)
        return (0, 0)

    def drive(self, port, strength):
        path = self.path_of(port)
        motors = self.motors.get(port)
        if motors and motors.path != path:  # another controller, or switched off
            motors.close()
            del self.motors[port]
            motors = None
        if not path:
            return
        if not motors and not any(strength):
            return
        options = self.options(port)
        level = LEVELS.get(options['level'], 1) * options.get('scale', 1)
        if options['triggers'] and level or port in self.shaking:
            self.triggers(port, path, max(strength) * min(1, level) if options['triggers'] else 0, options['chosen'])
        if not motors:
            if time.monotonic() < self.failed.get(path, 0):
                return
            try:
                motors = self.motors[port] = open_motors(path)
            except (OSError, SystemError):
                self.failed[path] = time.monotonic() + 5
                return
        try:
            motors.set(*(min(0xffff, int(v * level * 0xffff)) for v in strength))
        except (OSError, SystemError):
            self.motors.pop(port).close()
            self.failed[path] = time.monotonic() + 1

    def triggers(self, port, path, power, chosen):
        shake = pulse(power)
        if not shake and port not in self.shaking:
            return
        pad = dualsense.get(path)
        if not pad:
            return
        if shake:
            self.shaking.add(port)
            pad.set(l2=shake, r2=shake)
        else:
            self.shaking.discard(port)
            pad.set(l2=chosen[0], r2=chosen[1])

    def wanted(self, port, game):
        """What the game asks of that player's motors now, (strong, weak) 0..1, whichever way it asks."""
        strength = game.strength()
        if other := self.rumble_of(port):
            strength = tuple(max(a, b if b >= FAINT else 0) for a, b in zip(strength, other))
        return strength

    def poke(self):
        """Something other than the pads has changed what the game asks for: look again now."""
        try:
            os.write(self.poke_write, b'.')
        except OSError:
            pass

    def close(self):
        os.write(self.stop_write, b'x')
        self.thread.join(2)
        for fd in (self.stop_read, self.stop_write, self.poke_read, self.poke_write):
            os.close(fd)
