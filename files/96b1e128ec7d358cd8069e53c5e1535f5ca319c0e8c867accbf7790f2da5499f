"""Button presses one after the other, so that none is missed by a program that looks at a controller now and then.

Over Bluetooth the news of a while can arrive in one go, a press and its release among them. Whoever only asks what is down now
never hears of such a press: 25 of 494 in a game of 25 December 2026."""

import time

from evdev import ecodes as E

HATS = (E.ABS_HAT0X, E.ABS_HAT0Y)


class Steps:
    """The presses and releases of one controller. Those that arrived together are passed on one by one, each for LEAST seconds;
    all others at once, as they come."""
    LEAST = 0  # a menu acts on every step it is given; a game has to be given each for as long as one of its pictures lasts
    GAME = .035  # a game with 30 pictures a second
    TOGETHER = .015  # closer than a hand can press and let go
    MOST = 4  # steps still to come: with more of them the oldest are left out, rather than the game running behind the hand

    def __init__(self):
        self.shown = {}  # button -> (whether it is down, since when it was passed on like that, when that was heard)
        self.to_come = {}  # button -> [(down, when it was heard)]

    def heard(self, button, down, now):
        steps = self.to_come.setdefault(button, [])
        steps.append((bool(down), now))
        del steps[:-2 * self.MOST]  # nobody may be looking

    def look(self, down, now):
        """down: the buttons held at this moment. Returns the ones to pass on."""
        for button in {*down, *self.shown, *self.to_come}:
            is_down, since, at = self.shown.get(button, (False, -1., -1.))
            steps, last = [], is_down
            for step, when in (*self.to_come.get(button, ()), (button in down, now)):  # it always ends with how things are
                if step != last:
                    steps.append((step, when))
                    last = step
            if len(steps) > self.MOST:
                del steps[:(len(steps) - self.MOST + 1) // 2 * 2]
            if steps:
                step, when = steps[0]
                if now - since >= (self.LEAST if when - at < self.TOGETHER else min(self.LEAST, when - at)):
                    self.shown[button] = step, now, when
                    del steps[0]
            if steps:
                self.to_come[button] = steps
            else:
                self.to_come.pop(button, None)
        return {button for button, (is_down, _, _) in self.shown.items() if is_down}


def held(dev, hats):
    """What to pass on of an event device: (key codes, {hat axis: -1, 0 or 1}). hats: {axis: its value now}."""
    steps, now = dev.__dict__.setdefault('steps', Steps()), time.monotonic()
    try:
        while True:
            for e in dev.read():
                if e.type == E.EV_KEY and e.value < 2:
                    steps.heard(e.code, e.value, now)
                elif e.type == E.EV_ABS and e.code in HATS:
                    for way in (-1, 1):
                        steps.heard((e.code, way), e.value * way > 0, now)
    except BlockingIOError:  # that was all
        pass
    shown = steps.look({*dev.active_keys(), *((axis, way) for axis, v in hats.items() for way in (-1, 1) if v * way > 0)}, now)
    return ({key for key in shown if not isinstance(key, tuple)},
            {axis: ((axis, 1) in shown) - ((axis, -1) in shown) for axis in hats})
