"""How far a stick or trigger has to move before a game notices, and how quickly it then gets to full: settings of each
controller, the ones a DualSense Edge has on a PS5. The controller bridge applies them to what a game gets; the menus and
the controller itself stay as they are. With the defaults nothing changes at all."""
import math

# The curves by the names Sony gives them, as points of (how far the stick is, what the game gets) between 0 and 1
CURVES = {
    'Default': ((0, 0), (1, 1)),                                  # as far as the stick goes
    'Quick': ((0, 0), (.25, .45), (.6, .85), (1, 1)),             # gets going early: quick turns
    'Precise': ((0, 0), (.4, .12), (.75, .5), (1, 1)),            # small moves stay small: careful aiming
    'Steady': ((0, 0), (.5, .3), (.9, .62), (1, 1)),              # held back even far out: smooth movement
    'Digital': ((0, 0), (.12, .92), (1, 1)),                      # a little is almost everything, like a D-pad
    'Dynamic': ((0, 0), (.3, .12), (.7, .88), (1, 1)),            # slow at both ends, quick in the middle
}
ABOUT = {
    'Default': 'What the stick does, the game gets',
    'Quick': 'A small tilt already moves fast',
    'Precise': 'Small tilts stay small, for careful aiming',
    'Steady': 'Held back even far out, for smooth movement',
    'Digital': 'A little tilt is nearly full, like a D-pad',
    'Dynamic': 'Slow at both ends, quick in the middle',
}
ADJUST = ('−5', '−4', '−3', '−2', '−1', '0', '+1', '+2', '+3', '+4', '+5')
DEAD = tuple(f'{v} %' for v in range(0, 35, 5))            # the stick has to pass this before anything happens
FULL = tuple(f'{v} %' for v in range(100, 65, -5))         # from here on the game gets everything
START = tuple(f'{v} %' for v in range(0, 55, 5))           # a trigger counts from here
END = tuple(f'{v} %' for v in range(100, 45, -5))          # and is full here
MOTION = ('50 %', '75 %', '100 %', '125 %', '150 %', '200 %')
STICKS = ('left', 'right')
TRIGGERS = ('l2', 'r2')
DEFAULTS = {**{f'{s}_{n}': v for s in STICKS for n, v in (('curve', 'Default'), ('adjust', '0'), ('dead', '0 %'), ('full', '100 %'))},
            **{f'{t}_{n}': v for t in TRIGGERS for n, v in (('start', '0 %'), ('end', '100 %'))}, 'motion': '100 %'}
CHOICES = {**{f'{s}_{n}': v for s in STICKS for n, v in (('curve', tuple(CURVES)), ('adjust', ADJUST), ('dead', DEAD), ('full', FULL))},
           **{f'{t}_{n}': v for t in TRIGGERS for n, v in (('start', START), ('end', END))}, 'motion': MOTION}


def settings(record):
    """A controller's sensitivity, with the default for anything missing or not one of the choices."""
    stored = record.get('sensitivity') if isinstance(record, dict) else None
    stored = stored if isinstance(stored, dict) else {}
    return {name: stored[name] if stored.get(name) in CHOICES[name] else value for name, value in DEFAULTS.items()}


def number(text):
    return int(str(text).replace('−', '-').rstrip(' %'))


def curve(name, adjust, r):
    """0..1 -> 0..1 along a curve; adjust -5..5 makes it give less or more on the way."""
    r = min(1., max(0., r))
    points = CURVES.get(name, CURVES['Default'])
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if r <= x1:
            out = y0 + (y1 - y0) * (r - x0) / (x1 - x0)
            break
    else:
        out = 1.
    return out ** (2 ** (-adjust / 8)) if adjust and 0 < out < 1 else out


class Shaper:
    """One controller's settings, ready to use on (left x, left y, right x, right y, L2, R2)."""
    def __init__(self, chosen):
        self.sticks = []
        for side in STICKS:
            dead, full = number(chosen[side + '_dead']) / 100, number(chosen[side + '_full']) / 100
            self.sticks.append((dead, max(dead + .05, full), chosen[side + '_curve'], number(chosen[side + '_adjust'])))
        self.triggers = []
        for side in TRIGGERS:
            start, end = number(chosen[side + '_start']) / 100, number(chosen[side + '_end']) / 100
            self.triggers.append((start, max(start + .05, end)))
        self.motion = number(chosen['motion']) / 100
        self.plain = chosen == {**chosen, **DEFAULTS}

    def stick(self, which, x, y):
        """Along the direction the stick points: the dead zone, the full point and the curve. A stick that is round
        stays round."""
        dead, full, name, adjust = self.sticks[which]
        m = math.hypot(x, y)
        if m <= dead or m == 0:
            return 0., 0.
        k = curve(name, adjust, (m - dead) / (full - dead)) / m
        return x * k, y * k

    def trigger(self, which, v):
        start, end = self.triggers[which]
        return min(1., max(0., (v - start) / (end - start)))

    def __call__(self, values):
        if self.plain:
            return values
        values = list(values)
        if len(values) < 6:
            values += [0.] * (6 - len(values))
        values[0:2] = self.stick(0, *values[0:2])
        values[2:4] = self.stick(1, *values[2:4])
        values[4], values[5] = self.trigger(0, values[4]), self.trigger(1, values[5])
        return values


_made = {}


def shaper(chosen):
    """The same settings give the same Shaper: the bridge asks for it every round."""
    key = tuple(sorted(chosen.items()))
    if key not in _made:
        if len(_made) > 32:
            _made.clear()
        _made[key] = Shaper(chosen)
    return _made[key]
