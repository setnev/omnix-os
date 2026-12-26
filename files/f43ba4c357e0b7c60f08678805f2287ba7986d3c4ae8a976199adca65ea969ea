"""The PlayStation 5 DualSense and DualSense Edge, drawn live: front, back, touchpad, light bar and player lights.

Geometry is in millimetres of the real controller: x from its middle, y down from the top edge of the touchpad. Pressed
indices are gamepad.py's, plus dualsense.py's TOUCH, MUTE, FN1 and FN2."""
import math

import cairo

from dualsense import FN1, FN2, MUTE, TOUCH
from padart import _halo, _round_rect, _well, dome, layer, mix, stick, stick_base, text_center

MM = 4.9    # one millimetre at scale 1, so that it comes out as wide as the 8BitDo drawing
MID = 52    # the middle of its height
# name: (shell light, shell shade, inner part, buttons, touchpad)
BLACK = ((.15, .155, .17), (.06, .062, .07))
SHELLS = {
    'White': ((.96, .96, .97), (.72, .73, .76), BLACK, (.84, .85, .88), None),
    'Midnight black': ((.21, .215, .235), (.075, .078, .09), BLACK, (.15, .155, .17), None),
    'Cosmic red': ((.80, .10, .17), (.42, .03, .08), BLACK, (.15, .155, .17), None),
    'Nova pink': ((.97, .42, .62), (.70, .20, .40), BLACK, (.15, .155, .17), None),
    'Starlight blue': ((.50, .74, .92), (.26, .48, .68), BLACK, (.15, .155, .17), None),
    'Galactic purple': ((.52, .38, .78), (.28, .18, .48), BLACK, (.15, .155, .17), None),
    'Grey camouflage': ((.66, .67, .69), (.40, .41, .43), BLACK, (.15, .155, .17), None),
    'Volcanic red': ((.66, .17, .15), (.32, .06, .06), BLACK, (.15, .155, .17), None),
    'Cobalt blue': ((.16, .27, .62), (.06, .11, .32), BLACK, (.15, .155, .17), None),
    'Sterling silver': ((.76, .77, .79), (.46, .47, .50), BLACK, (.15, .155, .17), None),
    'Chroma teal': ((.16, .62, .60), (.10, .30, .46), BLACK, (.15, .155, .17), None),
    'Anniversary grey': ((.71, .71, .70), (.50, .50, .50), ((.60, .60, .60), (.40, .40, .41)), (.55, .55, .56), None),
}
DPAD, FACE = (-53, 29), (53, 29)
STICKS = ((-25.5, 51), (25.5, 51))
FACES = ((0, 0, 11.6, '×'), (1, 11.6, 0, '○'), (2, -11.6, 0, '□'), (3, 0, -11.6, '△'))

# The right half, clockwise from the top middle
_OUTLINE = [((12, -1.4), (22, -1.6), (30, -1)), ((36, -3.2), (50, -4), (60, 0)), ((69, 4), (73, 16), (76, 32)),
            ((80, 50), (83, 72), (81, 90)), ((80, 102), (73, 108), (66, 106)), ((59, 104), (55, 96), (51, 85)),
            ((47, 75), (43, 69), (34, 68)), ((22, 67), (10, 67), (0, 67))]
# The coloured wing: the same outer edge, then back up around the stick and along the touchpad
_WING = [((36, -3.2), (50, -4), (60, 0)), ((69, 4), (73, 16), (76, 32)), ((80, 50), (83, 72), (81, 90)),
         ((80, 102), (73, 108), (67, 106)), ((66, 94), (62, 74), (51, 63)), ((44, 56), (41.5, 50), (40.5, 44)),
         ((39, 37), (34, 35), (28.5, 34.5)), ((29.5, 24), (30.5, 10), (30.6, -1))]


def transform(cx, cy, k):
    return lambda x, y: (cx + x * MM * k, cy + (y - MID) * MM * k)


def shell(name):
    return SHELLS.get(name, SHELLS['White'])


def body_path(c, tf):
    c.new_path()
    c.move_to(*tf(0, -1.4))
    start, starts = (0, -1.4), []
    for a, b, end in _OUTLINE:
        starts.append(start)
        c.curve_to(*tf(*a), *tf(*b), *tf(*end))
        start = end
    for (a, b, end), s in zip(reversed(_OUTLINE), reversed(starts)):
        c.curve_to(*tf(-b[0], b[1]), *tf(-a[0], a[1]), *tf(-s[0], s[1]))
    c.close_path()


def wing_path(c, tf, side):
    c.new_path()
    c.move_to(*tf(side * 30.6, -1))
    for a, b, end in _WING:
        c.curve_to(*tf(side * a[0], a[1]), *tf(side * b[0], b[1]), *tf(side * end[0], end[1]))
    c.close_path()


def touch_path(c, tf, grow=0):
    """The touchpad: a little wider at the top than at the bottom."""
    t, b, g = 27.6, 25.6, grow
    c.new_path()
    c.move_to(*tf(-t - g, -.8 - g))
    c.line_to(*tf(t + g, -.8 - g))
    c.curve_to(*tf(t + g, 12), *tf(b + 1 + g, 24), *tf(b + g, 28))
    c.curve_to(*tf(b - .6 + g, 31.6 + g), *tf(b - 2, 32.4 + g), *tf(b - 5, 32.4 + g))
    c.line_to(*tf(-b + 5, 32.4 + g))
    c.curve_to(*tf(-b + 2, 32.4 + g), *tf(-b + .6 - g, 31.6 + g), *tf(-b - g, 28))
    c.curve_to(*tf(-b - 1 - g, 24), *tf(-t - g, 12), *tf(-t - g, -.8 - g))
    c.close_path()


def symbol(c, name, x, y, r, col, width):
    """× ○ □ △ as lines, the way they are printed."""
    c.save()
    c.new_path()
    c.set_source_rgba(*col)
    c.set_line_width(width)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.set_line_join(cairo.LINE_JOIN_ROUND)
    if name == '×':
        d = r * .78
        for s in (-1, 1):
            c.move_to(x - d, y - s * d)
            c.line_to(x + d, y + s * d)
    elif name == '○':
        c.arc(x, y, r * .95, 0, 2 * math.pi)
    elif name == '□':
        c.rectangle(x - r * .8, y - r * .8, r * 1.6, r * 1.6)
    else:
        c.move_to(x, y - r)
        c.line_to(x + r * .98, y + r * .7)
        c.line_to(x - r * .98, y + r * .7)
        c.close_path()
    c.stroke()
    c.restore()


def ps_mark(c, x, y, size, col):
    text_center(c, 'PS', x, y, size, col)


def create_mark(c, x, y, s, col):
    """Three short rays: the sign on the Create button."""
    c.save()
    c.new_path()
    c.set_source_rgba(*col)
    c.set_line_width(max(1, s * .16))
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    for dx, lean in ((-.42, -.16), (0, 0), (.42, .16)):
        c.move_to(x + dx * s, y + s * .38)
        c.line_to(x + (dx + lean) * s, y - s * (.5 if not dx else .34))
    c.stroke()
    c.restore()


def _gradient(c, p0, p1, a, b):
    g = cairo.LinearGradient(*p0, *p1)
    g.add_color_stop_rgb(0, *a)
    g.add_color_stop_rgb(1, *b)
    c.set_source(g)


def _shadow(c, tf, u):
    for i in range(7):
        c.save()
        c.translate(0, (3 + i * .4) * u)
        body_path(c, tf)
        c.set_line_width((.8 + i * 1.4) * u)
        c.set_source_rgba(0, 0, 0, .05)
        c.stroke_preserve()
        c.fill()
        c.restore()


def _front_static(c, tf, u, paint):
    top, bottom, inner, _, pad = paint
    _shadow(c, tf, u)
    body_path(c, tf)
    _gradient(c, tf(0, 20), tf(0, 70), *inner)
    c.fill_preserve()
    c.set_source_rgba(0, 0, 0, .6)
    c.set_line_width(max(.7, .4 * u))
    c.stroke()
    for side in (-1, 1):
        wing_path(c, tf, side)
        _gradient(c, tf(side * 45, -3), tf(side * 66, 106), mix(top, (1, 1, 1), .10), bottom)
        c.fill_preserve()
        c.save()
        c.clip_preserve()
        g = cairo.RadialGradient(*tf(side * 50, 12), 2 * u, *tf(side * 55, 24), 62 * u)
        g.add_color_stop_rgba(0, 1, 1, 1, .20)
        g.add_color_stop_rgba(1, 1, 1, 1, 0)
        c.set_source(g)
        c.paint()
        g = cairo.RadialGradient(*tf(side * 74, 104), 2 * u, *tf(side * 70, 96), 34 * u)
        g.add_color_stop_rgba(0, 0, 0, 0, .30)
        g.add_color_stop_rgba(1, 0, 0, 0, 0)
        c.set_source(g)
        c.paint()
        c.restore()
        c.set_source_rgba(0, 0, 0, .38)
        c.set_line_width(max(.5, .28 * u))
        c.stroke()
        # the shallow dish the D-pad and the face buttons sit in
        x, y = tf(*(DPAD if side < 0 else FACE))
        g = cairo.RadialGradient(x, y - 3 * u, 6 * u, x, y, 20.5 * u)
        g.add_color_stop_rgba(0, 0, 0, 0, .13)
        g.add_color_stop_rgba(.86, 0, 0, 0, .05)
        g.add_color_stop_rgba(1, 1, 1, 1, .07)
        c.arc(x, y, 20.5 * u, 0, 2 * math.pi)
        c.set_source(g)
        c.fill()
    touch_path(c, tf)
    face = pad or (top, mix(top, bottom, .45))
    _gradient(c, tf(0, -1), tf(0, 33), *face)
    c.fill_preserve()
    c.set_source_rgba(0, 0, 0, .35)
    c.set_line_width(max(.5, .25 * u))
    c.stroke()
    for x, y in STICKS:
        stick_base(c, *tf(x, y), 13.4 * u / 48)
    c.set_source_rgba(0, 0, 0, .75)  # speaker
    for row, n in ((39.4, 5), (41.4, 6), (43.4, 5)):
        for i in range(n):
            c.new_sub_path()
            c.arc(*tf((i - (n - 1) / 2) * 2.1, row), .5 * u, 0, 2 * math.pi)
    c.fill()


def _arrow(c, tf, u, dx, dy, on, base, accent):
    """One key of the D-pad: a rounded block that comes to a point towards the middle."""
    x, y = DPAD
    px, py = -dy, dx

    def at(along, across):
        return tf(x + dx * along + px * across, y + dy * along + py * across)
    c.new_path()
    c.move_to(*at(3, 0))
    c.line_to(*at(6.6, 3.9))
    c.line_to(*at(13.2, 3.9))
    c.curve_to(*at(14.6, 3.9), *at(14.6, 3.2), *at(14.6, 2.4))
    c.line_to(*at(14.6, -2.4))
    c.curve_to(*at(14.6, -3.2), *at(14.6, -3.9), *at(13.2, -3.9))
    c.line_to(*at(6.6, -3.9))
    c.close_path()
    cx, cy = at(9.5, 0)
    path = c.copy_path()
    if on:
        _halo(c, cx, cy, 5 * u, accent, 1)
    else:
        _well(c, cx, cy, 5.6 * u, .22)
    c.new_path()
    c.append_path(path)
    _gradient(c, tf(x + dx * 9 - 4, y + dy * 9 - 6), tf(x + dx * 9 + 4, y + dy * 9 + 6), mix(base, (1, 1, 1), .22), mix(base, (0, 0, 0), .28))
    c.fill_preserve()
    if on:
        c.set_source_rgba(*accent[:3], .6)
        c.fill_preserve()
    c.set_source_rgba(0, 0, 0, .45)
    c.set_line_width(max(.5, .28 * u))
    c.stroke()
    c.move_to(*at(12.6, 0))
    c.line_to(*at(10.4, 1.5))
    c.line_to(*at(10.4, -1.5))
    c.close_path()
    dark = sum(base) > 1.5
    c.set_source_rgba(*((.30, .31, .35) if dark else (.78, .79, .83)), .85)
    c.fill()


def draw_front(c, cx, cy, k, pressed=frozenset(), axes=(0,) * 6, accent=(.46, .86, 1), shell_name='White', trails=None,
               light=(0, 0, 0), players=0, touches=(), mic=False, edge=False):
    """light: 0..1 per colour, as the light bar shines. players: the five lights as bits. touches: [(id, x, y)] 0..1."""
    axes = list(axes) + [0] * (6 - len(axes))
    u = MM * k
    tf = transform(cx, cy, k)
    paint = shell(shell_name)
    top, bottom, inner, buttons, _ = paint
    lum = max(light)
    for side, idx, amount in ((-1, 9, axes[4]), (1, 10, axes[5])):
        # the trigger rises behind the bumper and sinks as it is pulled
        amount = max(0, min(1, amount))
        x, y = tf(side * 53 - 12, -14 + amount * 5)
        _round_rect(c, x, y, 24 * u, 18 * u, 7 * u)
        _gradient(c, (x, y), (x, y + 14 * u), mix(BLACK[0], (1, 1, 1), .10), BLACK[1])
        c.fill_preserve()
        if amount > .01:
            c.set_source_rgba(*accent[:3], .2 + .6 * amount)
            c.fill_preserve()
        c.set_source_rgba(0, 0, 0, .6)
        c.set_line_width(max(.5, .3 * u))
        c.stroke()
        x, y = tf(side * 53 - 14.5, -5.2 + (.8 if idx in pressed else 0))
        _round_rect(c, x, y, 29 * u, 9 * u, 4 * u)
        bump = mix(top, bottom, .35) if shell_name != 'White' else (.80, .81, .84)
        _gradient(c, (x, y), (x, y + 8 * u), mix(bump, (1, 1, 1), .12), mix(bump, (0, 0, 0), .4))
        c.fill_preserve()
        if idx in pressed:
            c.set_source_rgba(*accent[:3], .85)
            c.fill_preserve()
        c.set_source_rgba(0, 0, 0, .5)
        c.stroke()
    layer(c, ('ds', cx, cy, k, shell_name), (*tf(-96, -12), *tf(96, 122)), lambda cc: _front_static(cc, tf, u, paint))
    # light bar: the gaps on both sides of the touchpad
    for side in (-1, 1):
        for width, alpha in ((7, .10), (4, .22), (1.5, .95)) if lum > .02 else ((1.5, 1),):
            c.new_path()
            c.move_to(*tf(side * 29.2, .4))
            c.curve_to(*tf(side * 29.2, 12), *tf(side * 28, 24), *tf(side * 26.9, 30))
            c.set_line_cap(cairo.LINE_CAP_ROUND)
            c.set_line_width(width * u)
            tint = tuple(min(1, v / lum * .85 + .15 * (width < 2)) for v in light) if lum > .02 else (.05, .05, .06)
            c.set_source_rgba(*tint, alpha * (min(1, .45 + lum) if lum > .02 else 1))
            c.stroke()
    # touchpad
    if TOUCH in pressed or touches:
        touch_path(c, tf)
        c.set_source_rgba(*accent[:3], .30 if TOUCH in pressed else .10)
        c.fill_preserve()
        c.set_source_rgba(*accent[:3], .9)
        c.set_line_width(max(1, (.7 if TOUCH in pressed else .35) * u))
        c.stroke()
    for number, tx, ty in touches:
        half = 27.4 - ty * 2
        x, y = tf(-half + tx * 2 * half, ty * 32)
        _halo(c, x, y, 3 * u, accent, 1)
        c.arc(x, y, 2.6 * u, 0, 2 * math.pi)
        c.set_source_rgba(*accent[:3], .9)
        c.fill()
    for i in range(5):  # player lights, below the touchpad
        x, y = tf((i - 2) * 3.1, 35.2)
        on = players >> i & 1
        if on:
            _halo(c, x, y, .9 * u, (1, 1, 1), .9)
        _round_rect(c, x - .85 * u, y - .4 * u, 1.7 * u, .8 * u, .4 * u)
        c.set_source_rgba(*((1, 1, 1) if on else (.03, .03, .04)), 1)
        c.fill()
    # sticks
    trails = trails or {}
    for (x, y), at, idx, key in ((STICKS[0], 0, 7, 'l'), (STICKS[1], 2, 8, 'r')):
        stick(c, *tf(x, y), 13.4 * u / 48, axes[at], axes[at + 1], idx in pressed, accent, trails.get(key), base=False)
    for idx, dx, dy in ((11, 0, -1), (12, 0, 1), (13, -1, 0), (14, 1, 0)):
        _arrow(c, tf, u, dx, dy, idx in pressed, buttons, accent)
    light_keys = sum(buttons) > 1.5
    for idx, dx, dy, name in FACES:
        x, y = tf(FACE[0] + dx, FACE[1] + dy)
        yy = dome(c, x, y, 5.3 * u, buttons, idx in pressed, accent)
        ink = accent[:3] if idx in pressed and not light_keys else (.33, .34, .38) if light_keys else (.80, .81, .85)
        symbol(c, name, x, yy, 2.5 * u, (*ink, 1), max(1, .62 * u))
    # Create and Options
    for side, idx in ((-1, 4), (1, 6)):
        x, y = tf(side * 35.2, 11.5)
        on = idx in pressed
        if on:
            _halo(c, x, y, 3.4 * u, accent, 1)
        c.save()
        c.translate(x, y)
        c.rotate(side * .10)
        _round_rect(c, -1.5 * u, -3.4 * u, 3 * u, 6.8 * u, 1.5 * u)
        c.set_source_rgba(*(accent[:3] if on else mix(buttons, (0, 0, 0), .12)), 1)
        c.fill_preserve()
        c.set_source_rgba(0, 0, 0, .5)
        c.set_line_width(max(.5, .25 * u))
        c.stroke()
        c.restore()
        ink = (*((.25, .26, .30) if sum(top) > 1.7 else (.85, .86, .9)), .85)
        x, y = tf(side * 36.4, 4.2)
        if idx == 4:
            create_mark(c, x, y, 3 * u, ink)
        else:
            for dy in (-1, 0, 1):
                c.move_to(x - 1.3 * u, y + dy * 1.05 * u)
                c.line_to(x + 1.3 * u, y + dy * 1.05 * u)
            c.set_source_rgba(*ink)
            c.set_line_width(max(.7, .42 * u))
            c.stroke()
    # PS, and the mute button under it
    x, y = tf(0, 50.5)
    on = 5 in pressed
    if on:
        _halo(c, x, y, 5 * u, accent, 1)
    ps_mark(c, x, y, 6.6 * u, (*(accent[:3] if on else (.62, .63, .67)), 1))
    x, y = tf(0, 58.6)
    on = MUTE in pressed
    if on or mic:
        _halo(c, x, y, 3 * u, accent if on else (1, .56, .16), 1)
    _round_rect(c, x - 3.4 * u, y - 1.2 * u, 6.8 * u, 2.4 * u, 1.2 * u)
    c.set_source_rgba(*(accent[:3] if on else (1, .56, .16) if mic else (.03, .03, .035)), 1)
    c.fill_preserve()
    c.set_source_rgba(1, 1, 1, .14)
    c.set_line_width(max(.5, .22 * u))
    c.stroke()
    if edge:  # the two Fn levers under the sticks
        for side, idx in ((-1, FN1), (1, FN2)):
            x, y = tf(side * 27, 66.6)
            _round_rect(c, x - 5 * u, y - 1.3 * u, 10 * u, 2.8 * u, 1.3 * u)
            c.set_source_rgba(*(accent[:3] if idx in pressed else (.30, .31, .34)), 1)
            c.fill()


def _rear_static(c, tf, u, paint):
    top, bottom, inner, _, _ = paint
    _shadow(c, tf, u)
    body_path(c, tf)
    _gradient(c, tf(0, 0), tf(0, 106), mix(top, (0, 0, 0), .10), mix(bottom, (0, 0, 0), .12))
    c.fill_preserve()
    c.save()
    c.clip_preserve()
    c.new_path()  # the dark strip that holds the ports
    c.move_to(*tf(-84, -6))
    c.line_to(*tf(84, -6))
    c.line_to(*tf(80, 8))
    c.curve_to(*tf(50, 20), *tf(34, 14), *tf(0, 14))
    c.curve_to(*tf(-34, 14), *tf(-50, 20), *tf(-80, 8))
    c.close_path()
    _gradient(c, tf(0, -4), tf(0, 16), *inner)
    c.fill()
    c.restore()
    body_path(c, tf)
    c.set_source_rgba(0, 0, 0, .55)
    c.set_line_width(max(.7, .35 * u))
    c.stroke()
    _round_rect(c, *tf(-4.6, 3.6), 9.2 * u, 3.2 * u, 1.6 * u)  # USB-C
    c.set_source_rgb(.01, .01, .012)
    c.fill_preserve()
    c.set_source_rgba(1, 1, 1, .22)
    c.set_line_width(max(.5, .25 * u))
    c.stroke()


def draw_rear(c, cx, cy, k, pressed=frozenset(), axes=(0,) * 6, accent=(.46, .86, 1), shell_name='White', edge=False):
    """From behind: what the right hand holds is on the left of the picture."""
    axes = list(axes) + [0] * (6 - len(axes))
    u = MM * k
    tf = transform(cx, cy, k)
    paint = shell(shell_name)
    for side, amount in ((-1, axes[5]), (1, axes[4])):
        amount = max(0, min(1, amount))
        x, y = tf(side * 53 - 13, -17 + amount * 6)
        _round_rect(c, x, y, 26 * u, 24 * u, 8 * u)
        _gradient(c, (x, y), (x, y + 20 * u), (.24, .245, .265), (.07, .072, .08))
        c.fill_preserve()
        if amount > .01:
            c.set_source_rgba(*accent[:3], .2 + .65 * amount)
            c.fill_preserve()
        c.set_source_rgba(0, 0, 0, .6)
        c.set_line_width(max(.5, .35 * u))
        c.stroke()
    layer(c, ('dsr', cx, cy, k, shell_name), (*tf(-96, -12), *tf(96, 122)), lambda cc: _rear_static(cc, tf, u, paint))
    for side, idx, name in ((-1, 10, 'R1'), (1, 9, 'L1')):
        x, y = tf(side * 53 - 14, -2.4)
        _round_rect(c, x, y, 28 * u, 8 * u, 3.6 * u)
        _gradient(c, (x, y), (x, y + 8 * u), (.28, .285, .305), (.10, .10, .11))
        c.fill_preserve()
        on = idx in pressed
        if on:
            c.set_source_rgba(*accent[:3], .85)
            c.fill_preserve()
        c.set_source_rgba(0, 0, 0, .6)
        c.set_line_width(max(.5, .3 * u))
        c.stroke()
        text_center(c, name, x + 14 * u, y + 4 * u, 5 * u, (.04, .05, .07, 1) if on else (.75, .77, .8, .9))
    if edge:
        for side, idx in ((-1, 16), (1, 15)):
            x, y = tf(side * 31, 44)
            on = idx in pressed
            if on:
                _halo(c, x, y, 8 * u, accent, 1)
            c.save()
            c.translate(x, y)
            c.rotate(side * -.35)
            _round_rect(c, -4 * u, -11 * u, 8 * u, 22 * u, 4 * u)
            c.restore()
            c.set_source_rgba(*(accent[:3] if on else (.46, .47, .50)), 1)
            c.fill_preserve()
            c.set_source_rgba(0, 0, 0, .5)
            c.set_line_width(max(.5, .3 * u))
            c.stroke()


def mini(c, x, y, w, col, lit=False):
    """The small controller on the button overlay, `w` wide."""
    k = w / (166 * MM)
    u = MM * k
    tf = transform(x + w / 2, y + 112 * u / 2, k)
    if lit:
        for grow, alpha in ((7, .20), (3.5, .38)):
            body_path(c, tf)
            c.set_source_rgba(*col, alpha)
            c.set_line_width(grow)
            c.stroke()
    body_path(c, tf)
    c.set_source_rgba(*col, 1 if lit else .75)
    c.fill()
    c.set_source_rgba(0, 0, 0, .45)
    for sx, sy in STICKS:
        c.new_sub_path()
        c.arc(*tf(sx, sy), 11.5 * u, 0, 2 * math.pi)
    c.fill()
    touch_path(c, tf)
    c.set_source_rgba(0, 0, 0, .28)
    c.fill()
