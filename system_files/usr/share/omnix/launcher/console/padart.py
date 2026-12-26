"""Realistic controller art (8BitDo Ultimate 2C layout) and button glyphs with hold rings.

Geometry is in the units of 8BitDo's own manual illustration (front view centred on CX0, CY0), so every
control sits where it does on the real pad. Everything is cairo vector work: it scales to any size.

Pressed indices follow gamepad.py: 0 A, 1 B, 2 X, 3 Y, 4 View/−, 5 Home, 6 Menu/+, 7 LS, 8 RS, 9 LB, 10 RB,
11-14 D-pad up/down/left/right, 15 L4, 16 R4. Axes: LX, LY, RX, RY in -1..1, LT, RT in 0..1.
"""
import math
import time

import cairo

CX0, CY0 = 797.5, 595.0

# Shell colours: (top light, bottom shade). Close to 8BitDo's 2C colourways.
SHELLS = {
    'Graphite': ((.25, .26, .28), (.085, .09, .10)),
    'Transparent black': ((.20, .21, .24), (.05, .055, .07)),
    'Mint': ((.66, .88, .80), (.36, .60, .53)),
    'Peach': ((.99, .79, .70), (.80, .52, .45)),
    'Purple': ((.74, .66, .92), (.45, .38, .66)),
    'Green': ((.55, .76, .50), (.27, .47, .26)),
    'White': ((.95, .95, .94), (.70, .71, .72)),
}
# The colour that stands for one controller, wherever the app shows who is pressing
TAGS = {'Blue': (.27, .58, 1), 'Red': (1, .33, .33), 'Green': (.31, .83, .43), 'Yellow': (1, .81, .24),
        'Purple': (.69, .47, 1), 'Orange': (1, .56, .20), 'Pink': (1, .50, .76), 'Teal': (.20, .83, .80),
        'White': (.94, .95, .97), 'Black': (.36, .38, .43)}
FACE_POS = ((0, (1015, 527)), (1, (1068, 472)), (2, (960, 472)), (3, (1015, 418)))
SMALL = {'minus': (697, 408), 'home': (797.5, 408), 'plus': (895, 408), 'square': (745, 465),
         'star': (847, 465), 'led': (797.5, 465)}
LSTICK, RSTICK, DPAD = (578, 473), (900, 593), (692, 593)
HEART = ('.XX.XX.', 'XXXXXXX', 'XXXXXXX', '.XXXXX.', '..XXX..', '...X...')

# Right half of the outline, clockwise from the top centre: cubic segments (c1, c2, end).
_RIGHT = [((864, 336), (897, 336), (930, 336)),
          ((992, 322), (1074, 330), (1098, 370)),
          ((1138, 425), (1170, 560), (1176, 690)),
          ((1181, 795), (1150, 852), (1092, 856)),
          ((1058, 859), (1036, 838), (1018, 808)),
          ((990, 760), (962, 700), (925, 692)),
          ((882, 690), (840, 690), (797.5, 690))]


_CACHE = {}


def layer(c, key, bounds, draw):
    """Paint `draw(context)` from a cached bitmap at the current device scale.

    The shell, its shadow and the stick wells never change while you play, so they are rendered once per
    size; only the moving parts are drawn each frame (a 4K frame went from ~200 ms to a few ms)."""
    m = c.get_matrix()
    sx = math.hypot(m.xx, m.yx)  # the same however the picture is turned
    x0, y0, x1, y1 = bounds
    full = (key, round(sx, 4), round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1))
    surface = _CACHE.get(full)
    if surface is None:
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, int((x1 - x0) * sx) + 2, int((y1 - y0) * sx) + 2)
        cc = cairo.Context(surface)
        cc.scale(sx, sx)
        cc.translate(-x0, -y0)
        draw(cc)
        if len(_CACHE) > 16:
            _CACHE.clear()
        _CACHE[full] = surface
    c.save()
    c.translate(x0, y0)
    c.scale(1 / sx, 1 / sx)
    c.set_source_surface(surface, 0, 0)
    if m.yx:  # turned: the default filter takes three times as long for no visible gain
        c.get_source().set_filter(cairo.FILTER_FAST)
    c.paint()
    c.restore()


def _mirror(p):
    return (2 * CX0 - p[0], p[1])


def body_path(c, tf):
    """Trace the pad's silhouette with the transform tf(u, v) -> (x, y)."""
    start = (CX0, 336)
    c.move_to(*tf(*start))
    prev = start
    starts = []
    for c1, c2, end in _RIGHT:
        starts.append(prev)
        c.curve_to(*tf(*c1), *tf(*c2), *tf(*end))
        prev = end
    for (c1, c2, end), s in zip(reversed(_RIGHT), reversed(starts)):
        c.curve_to(*tf(*_mirror(c2)), *tf(*_mirror(c1)), *tf(*_mirror(s)))
    c.close_path()


def mix(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def _rgba(col, a=1):
    return (*col[:3], a)


def path_length(c):
    total, last, first = 0.0, None, None
    for kind, pts in c.copy_path_flat():
        if kind == cairo.PATH_MOVE_TO:
            last = first = pts
        elif kind == cairo.PATH_LINE_TO:
            total += math.dist(last, pts)
            last = pts
        elif kind == cairo.PATH_CLOSE_PATH and last and first:
            total += math.dist(last, first)
            last = first
    return total


def trace(c, progress, col, width):
    """Stroke the current path only up to `progress` (0..1) of its length: a ring that follows the shape. At 0 the
    whole ring shows, to say that this is a button to hold."""
    length = path_length(c)
    if length <= 0:
        c.new_path()
        return
    c.save()
    c.set_line_width(width)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.set_source_rgba(*_rgba(col, .22 if progress > 0 else .85))
    c.stroke_preserve()
    if progress <= 0:
        c.new_path()
        c.restore()
        return
    c.set_source_rgba(*_rgba(col, 1))
    c.set_dash([max(.01, length * min(1, progress)), length * 2])
    c.stroke()
    c.restore()


def text_center(c, text, x, y, size, col, bold=True):
    c.save()
    c.select_font_face('Sans', cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    c.set_font_size(size)
    ext = c.text_extents(text)
    c.move_to(x - ext.x_advance / 2, y + ext.height / 2 - (ext.height + ext.y_bearing))
    c.set_source_rgba(*col)
    c.show_text(text)
    c.new_path()  # show_text leaves a current point that the next arc would join with a line
    c.restore()


def _well(c, x, y, r, depth=.55):
    g = cairo.RadialGradient(x, y + r * .08, r * .62, x, y, r * 1.32)
    g.add_color_stop_rgba(0, 0, 0, 0, depth)
    g.add_color_stop_rgba(1, 0, 0, 0, 0)
    c.arc(x, y, r * 1.32, 0, 2 * math.pi)
    c.set_source(g)
    c.fill()


def _halo(c, x, y, r, accent, strength):
    if strength <= 0:
        return
    g = cairo.RadialGradient(x, y, r * .6, x, y, r * 2.1)
    g.add_color_stop_rgba(0, *accent[:3], .55 * strength)
    g.add_color_stop_rgba(1, *accent[:3], 0)
    c.arc(x, y, r * 2.1, 0, 2 * math.pi)
    c.set_source(g)
    c.fill()


def dome(c, x, y, r, base, pressed=False, accent=None):
    """A convex plastic button seen from above."""
    _well(c, x, y, r)
    if pressed:
        _halo(c, x, y, r, accent, 1)
        y += r * .05
        r *= .95
    light = mix(base, (1, 1, 1), .30 if not pressed else .10)
    dark = mix(base, (0, 0, 0), .50 if not pressed else .62)
    g = cairo.RadialGradient(x - r * .38, y - r * .46, r * .05, x, y, r * 1.02)
    g.add_color_stop_rgb(0, *light)
    g.add_color_stop_rgb(.55, *base)
    g.add_color_stop_rgb(1, *dark)
    c.arc(x, y, r, 0, 2 * math.pi)
    c.set_source(g)
    c.fill_preserve()
    c.set_source_rgba(0, 0, 0, .55)
    c.set_line_width(max(.6, r * .06))
    c.stroke()
    c.arc(x, y, r * .86, math.pi * 1.1, math.pi * 1.75)  # specular rim
    c.set_source_rgba(1, 1, 1, .20 if not pressed else .07)
    c.set_line_width(max(.5, r * .07))
    c.stroke()
    if pressed:
        c.arc(x, y, r * 1.06, 0, 2 * math.pi)
        c.set_source_rgba(*accent[:3], .95)
        c.set_line_width(max(1, r * .1))
        c.stroke()
    return y


def stick_base(c, x, y, k):
    R = 48 * k
    _well(c, x, y, R, .75)
    # recess
    g = cairo.RadialGradient(x, y, R * .2, x, y, R)
    g.add_color_stop_rgb(0, .02, .02, .025)
    g.add_color_stop_rgb(1, .07, .07, .08)
    c.arc(x, y, R, 0, 2 * math.pi)
    c.set_source(g)
    c.fill()
    # wear-resistant ring
    ring = cairo.LinearGradient(x - R, y - R, x + R, y + R)
    ring.add_color_stop_rgb(0, .62, .64, .68)
    ring.add_color_stop_rgb(.5, .26, .27, .30)
    ring.add_color_stop_rgb(1, .55, .57, .61)
    c.arc(x, y, R * .97, 0, 2 * math.pi)
    c.set_source(ring)
    c.set_line_width(R * .07)
    c.stroke()


def stick(c, x, y, k, ax, ay, pressed, accent, trail=None, base=True):
    R = 48 * k
    if base:
        stick_base(c, x, y, k)
    if trail:
        for i, (tx, ty) in enumerate(trail[:-1]):
            c.arc(x + tx * R * .3, y + ty * R * .3, R * (.05 + i * .008), 0, 2 * math.pi)
            c.set_source_rgba(*accent[:3], .04 + i * .03)
            c.fill()
    px, py = x + ax * R * .3, y + ay * R * .3
    tilt = min(1, math.hypot(ax, ay))
    cap = 37 * k * (.95 if pressed else 1)
    # shadow cast by the tilted cap
    c.arc(px - ax * R * .1, py - ay * R * .1 + cap * .12, cap * 1.04, 0, 2 * math.pi)
    c.set_source_rgba(0, 0, 0, .45 + .2 * tilt)
    c.fill()
    if pressed or tilt > .15:
        _halo(c, px, py, cap, accent, .55 if pressed else tilt * .45)
    # rubber cap: raised rim, concave dish
    rim = cairo.RadialGradient(px - cap * .3, py - cap * .4, cap * .1, px, py, cap)
    rim.add_color_stop_rgb(0, .30, .31, .33)
    rim.add_color_stop_rgb(1, .07, .07, .08)
    c.arc(px, py, cap, 0, 2 * math.pi)
    c.set_source(rim)
    c.fill()
    c.save()
    c.set_line_width(max(.5, cap * .03))
    for i in range(36):  # knurled grip edge
        a = i / 36 * 2 * math.pi
        c.move_to(px + math.cos(a) * cap * .86, py + math.sin(a) * cap * .86)
        c.line_to(px + math.cos(a) * cap * .98, py + math.sin(a) * cap * .98)
    c.set_source_rgba(0, 0, 0, .45)
    c.stroke()
    c.restore()
    dish = cairo.RadialGradient(px + cap * .15, py + cap * .2, cap * .05, px, py, cap * .74)
    dish.add_color_stop_rgb(0, .05, .05, .055)
    dish.add_color_stop_rgb(.85, .13, .13, .14)
    dish.add_color_stop_rgb(1, .22, .22, .24)
    c.arc(px, py, cap * .74, 0, 2 * math.pi)
    c.set_source(dish)
    c.fill()
    if pressed:
        c.arc(px, py, cap * 1.02, 0, 2 * math.pi)
        c.set_source_rgba(*accent[:3], .95)
        c.set_line_width(max(1, cap * .08))
        c.stroke()


def cross_path(c, x, y, half, arm, radius):
    """A D-pad cross centred on x, y: arms `half` long from centre, `arm` wide, tips rounded by `radius`."""
    w, L, r = arm / 2, half, min(radius, arm / 2)
    c.new_path()
    c.move_to(x - w, y - w)
    for ux, uy in ((0, -1), (1, 0), (0, 1), (-1, 0)):   # up, right, down, left arms, clockwise
        px, py = -uy, ux                                # direction across the arm, clockwise
        a = (x + ux * L - px * w, y + uy * L - py * w)  # tip corners
        b = (x + ux * L + px * w, y + uy * L + py * w)
        c.line_to(a[0] - ux * r, a[1] - uy * r)
        c.curve_to(*a, *a, a[0] + px * r, a[1] + py * r)
        c.line_to(b[0] - px * r, b[1] - py * r)
        c.curve_to(*b, *b, b[0] - ux * r, b[1] - uy * r)
        c.line_to(x + ux * w + px * w, y + uy * w + py * w)
    c.close_path()


def dpad(c, x, y, k, pressed, base, accent):
    half, arm = 62 * k, 46 * k
    _well(c, x, y, half * .9, .5)
    c.save()
    c.translate(0, k * 2)
    cross_path(c, x, y, half + 2 * k, arm + 4 * k, 6 * k)
    c.set_source_rgba(0, 0, 0, .55)
    c.fill()
    c.restore()
    cross_path(c, x, y, half, arm, 6 * k)
    g = cairo.LinearGradient(x - half, y - half, x + half, y + half)
    g.add_color_stop_rgb(0, *mix(base, (1, 1, 1), .25))
    g.add_color_stop_rgb(1, *mix(base, (0, 0, 0), .55))
    c.set_source(g)
    c.fill_preserve()
    c.set_source_rgba(0, 0, 0, .6)
    c.set_line_width(max(.6, k * 1.6))
    c.stroke()
    arms = {11: (0, -1), 12: (0, 1), 13: (-1, 0), 14: (1, 0)}
    for idx, (ux, uy) in arms.items():
        cx_, cy_ = x + ux * half * .62, y + uy * half * .62
        w_, h_ = (arm * .86, half * .72) if ux == 0 else (half * .72, arm * .86)
        if idx in pressed:
            _halo(c, cx_, cy_, arm * .5, accent, .9)
            c.rectangle(cx_ - w_ / 2, cy_ - h_ / 2, w_, h_)
            c.set_source_rgba(*accent[:3], .55)
            c.fill()
        # embossed arrow
        tip = (cx_ + ux * half * .2, cy_ + uy * half * .2)
        side = arm * .15
        c.move_to(*tip)
        c.line_to(cx_ - ux * side * .6 + uy * side, cy_ - uy * side * .6 + ux * side)
        c.line_to(cx_ - ux * side * .6 - uy * side, cy_ - uy * side * .6 - ux * side)
        c.close_path()
        c.set_source_rgba(1, 1, 1, .55 if idx in pressed else .16)
        c.fill()
    dimple = cairo.RadialGradient(x, y, 0, x, y, arm * .32)
    dimple.add_color_stop_rgba(0, 0, 0, 0, .55)
    dimple.add_color_stop_rgba(1, 0, 0, 0, 0)
    c.arc(x, y, arm * .32, 0, 2 * math.pi)
    c.set_source(dimple)
    c.fill()


def guide_mark(c, token, x, y, r, col):
    """What is on the middle button of the other makes: crossing curves on an Xbox pad, else a house."""
    c.save()
    c.set_source_rgba(*col)
    c.set_line_width(r * .42)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.new_path()
    if token == 'Xbox':
        for side in (-1, 1):
            c.move_to(x - side * r * .75, y - r * .85)
            c.curve_to(x + side * r * .1, y - r * .45, x + side * r * .6, y + r * .2, x + side * r * .8, y + r * .95)
        c.stroke()
    else:
        c.move_to(x - r * 1.15, y - r * .05)
        c.line_to(x, y - r * 1.1)
        c.line_to(x + r * 1.15, y - r * .05)
        c.line_to(x + r * .75, y - r * .05)
        c.line_to(x + r * .75, y + r)
        c.line_to(x - r * .75, y + r)
        c.line_to(x - r * .75, y - r * .05)
        c.close_path()
        c.fill()
    c.restore()


def heart(c, x, y, size, col):
    px = size / 7
    for row, line in enumerate(HEART):
        for colm, ch in enumerate(line):
            if ch == 'X':
                c.rectangle(x - size / 2 + colm * px, y - size * .43 + row * px, px * .92, px * .92)
    c.set_source_rgba(*col)
    c.fill()


def star_path(c, x, y, r):
    for i in range(10):
        a = -math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * .45
        (c.move_to if i == 0 else c.line_to)(x + math.cos(a) * rr, y + math.sin(a) * rr)
    c.close_path()


def shell_colours(name):
    return SHELLS.get(name, SHELLS['Graphite'])


def draw_front(c, cx, cy, k, pressed=frozenset(), axes=(0,) * 6, labels=('A', 'B', 'X', 'Y'),
               accent=(.46, .86, 1), shell='Graphite', trails=None, led=None):
    """The face of the pad. Returns nothing; draws at centre cx, cy with scale k (1 = manual pixels)."""
    axes = list(axes) + [0] * (6 - len(axes))
    tf = lambda u, v: (cx + (u - CX0) * k, cy + (v - CY0) * k)  # noqa: E731
    top, bottom = shell_colours(shell)
    plastic = (.10, .10, .11)
    # bumpers peek above the top edge
    for idx, side in ((9, -1), (10, 1)):
        bx = CX0 + side * 205
        lift = 3 if idx in pressed else 0
        x0, y0 = tf(bx - 80, 322 + lift)
        c.save()
        c.translate(*tf(bx, 340))
        c.rotate(side * -.10)
        c.translate(-tf(bx, 340)[0], -tf(bx, 340)[1])
        _round_rect(c, x0, y0, 160 * k, 36 * k, 14 * k)
        bg = cairo.LinearGradient(x0, y0, x0, y0 + 36 * k)
        bg.add_color_stop_rgb(0, *mix(top, (1, 1, 1), .06))
        bg.add_color_stop_rgb(1, *mix(bottom, (0, 0, 0), .45))
        c.set_source(bg)
        c.fill_preserve()
        if idx in pressed:
            c.set_source_rgba(*accent[:3], .8)
            c.fill_preserve()
        c.set_source_rgba(0, 0, 0, .6)
        c.set_line_width(max(.6, k * 1.4))
        c.stroke()
        c.restore()
    layer(c, ('front', cx, cy, k, shell), (*tf(380, 300), *tf(1215, 935)),
          lambda cc: _front_static(cc, tf, k, top, bottom))
    # sticks, D-pad
    tr = trails or {}
    stick(c, *tf(*LSTICK), k, axes[0], axes[1], 7 in pressed, accent, tr.get('l'), base=False)
    stick(c, *tf(*RSTICK), k, axes[2], axes[3], 8 in pressed, accent, tr.get('r'), base=False)
    dpad(c, *tf(*DPAD), k, pressed, plastic, accent)
    # face buttons
    for (idx, pos), label in zip(FACE_POS, labels):
        x, y = tf(*pos)
        yy = dome(c, x, y, 24 * k, plastic, idx in pressed, accent)
        text_center(c, label, x, yy, 22 * k, (*(accent[:3] if idx in pressed else (.86, .87, .89)), 1))
    # centre cluster
    for name, idx in (('minus', 4), ('plus', 6), ('square', None), ('star', None)):
        x, y = tf(*SMALL[name])
        on = idx is not None and idx in pressed
        yy = dome(c, x, y, 15 * k, plastic, on, accent)
        ink = (*(accent[:3] if on else (.80, .81, .84)), 1)
        c.set_source_rgba(*ink)
        if name == 'minus':
            c.rectangle(x - 6 * k, yy - 1.4 * k, 12 * k, 2.8 * k)
            c.fill()
        elif name == 'plus':
            c.rectangle(x - 6 * k, yy - 1.4 * k, 12 * k, 2.8 * k)
            c.rectangle(x - 1.4 * k, yy - 6 * k, 2.8 * k, 12 * k)
            c.fill()
        elif name == 'square':
            _round_rect(c, x - 5 * k, yy - 5 * k, 10 * k, 10 * k, 2.4 * k)
            c.fill()
        else:
            star_path(c, x, yy, 6.5 * k)
            c.fill()
    # Home: pixel heart inside the status LED ring
    x, y = tf(*SMALL['home'])
    ring = led or accent
    glow = 1 if 5 in pressed else .55
    _halo(c, x, y, 27 * k, ring, glow)
    c.arc(x, y, 28 * k, 0, 2 * math.pi)
    c.set_source_rgba(*ring[:3], .95)
    c.set_line_width(3.2 * k)
    c.stroke()
    yy = dome(c, x, y, 24 * k, plastic, False, accent)
    heart(c, x, yy, 17 * k, (*(ring[:3] if 5 in pressed else (.86, .87, .89)), 1))
    # mapping indicator: blinks while a programmed back button is held, like the real one
    x, y = tf(*SMALL['led'])
    lit = bool({15, 16} & set(pressed)) and int(time.monotonic() * 8) % 2 == 0
    if lit:
        _halo(c, x, y, 4 * k, (1, 1, 1), 1)
    c.arc(x, y, 3.6 * k, 0, 2 * math.pi)
    c.set_source_rgba(1, 1, 1, .95) if lit else c.set_source_rgba(0, 0, 0, .6)
    c.fill()


def _front_static(c, tf, k, top, bottom):
    """Shadow, shell, sheen, outline, parting line and stick wells: everything that never moves."""
    # soft floor shadow
    for i in range(7):
        c.save()
        c.translate(0, (16 + i * 2) * k)
        body_path(c, tf)
        c.set_line_width((4 + i * 7) * k)
        c.set_source_rgba(0, 0, 0, .05)
        c.stroke_preserve()
        c.fill()
        c.restore()
    # shell
    body_path(c, tf)
    g = cairo.LinearGradient(*tf(CX0, 330), *tf(CX0, 860))
    g.add_color_stop_rgb(0, *top)
    g.add_color_stop_rgb(.55, *mix(top, bottom, .55))
    g.add_color_stop_rgb(1, *bottom)
    c.set_source(g)
    c.fill_preserve()
    c.save()
    c.clip_preserve()
    sheen = cairo.RadialGradient(*tf(660, 400), 20 * k, *tf(700, 470), 430 * k)
    sheen.add_color_stop_rgba(0, 1, 1, 1, .16)
    sheen.add_color_stop_rgba(1, 1, 1, 1, 0)
    c.set_source(sheen)
    c.paint()
    for gx in (560, 1035):  # grips fall into shade
        grip = cairo.RadialGradient(*tf(gx, 860), 10 * k, *tf(gx, 820), 190 * k)
        grip.add_color_stop_rgba(0, 0, 0, 0, .35)
        grip.add_color_stop_rgba(1, 0, 0, 0, 0)
        c.set_source(grip)
        c.paint()
    c.restore()
    c.set_source_rgba(0, 0, 0, .6)
    c.set_line_width(max(.8, 2.2 * k))
    c.stroke()
    c.save()  # top-edge highlight
    body_path(c, lambda u, v: tf(u, v + 2.2))
    c.set_source_rgba(1, 1, 1, .10)
    c.set_line_width(max(.5, 1.4 * k))
    c.stroke()
    c.restore()
    # parting line of the faceplate
    c.save()
    c.translate(*tf(CX0, 560))
    c.scale(.93, .9)
    c.translate(-tf(CX0, 560)[0], -tf(CX0, 560)[1])
    body_path(c, tf)
    c.restore()
    c.set_source_rgba(0, 0, 0, .14)
    c.set_line_width(max(.5, k))
    c.stroke()
    stick_base(c, *tf(*LSTICK), k)
    stick_base(c, *tf(*RSTICK), k)



def _rear_static(c, tf, k, back_top, back_bottom):
    for i in range(6):
        c.save()
        c.translate(0, (14 + i * 2) * k)
        body_path(c, tf)
        c.set_line_width((4 + i * 6) * k)
        c.set_source_rgba(0, 0, 0, .05)
        c.stroke_preserve()
        c.fill()
        c.restore()
    body_path(c, tf)
    g = cairo.LinearGradient(*tf(CX0, 330), *tf(CX0, 860))
    g.add_color_stop_rgb(0, *back_top)
    g.add_color_stop_rgb(1, *back_bottom)
    c.set_source(g)
    c.fill_preserve()
    c.save()
    c.clip_preserve()
    sheen = cairo.RadialGradient(*tf(CX0, 360), 10 * k, *tf(CX0, 420), 380 * k)
    sheen.add_color_stop_rgba(0, 1, 1, 1, .10)
    sheen.add_color_stop_rgba(1, 1, 1, 1, 0)
    c.set_source(sheen)
    c.paint()
    c.restore()
    c.set_source_rgba(0, 0, 0, .6)
    c.set_line_width(max(.8, 2 * k))
    c.stroke()


def _round_rect(c, x, y, w, h, r):
    r = max(0, min(r, w / 2, h / 2))
    c.new_sub_path()
    c.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    c.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    c.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    c.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    c.close_path()


def draw_rear(c, cx, cy, k, pressed=frozenset(), axes=(0,) * 6, accent=(.46, .86, 1), shell='Graphite',
              link='2.4 GHz wireless'):
    """The back of the pad: triggers, bumpers, L4/R4, port, pair button and the BT / 2.4G switch.

    Seen from behind, the right-hand controls are on the left of the picture."""
    axes = list(axes) + [0] * (6 - len(axes))
    tf = lambda u, v: (cx + (u - CX0) * k, cy + (v - CY0) * k)  # noqa: E731
    top, bottom = shell_colours(shell)
    back_top, back_bottom = mix(top, (0, 0, 0), .25), mix(bottom, (0, 0, 0), .2)
    # triggers (behind the shell edge), analog travel shown as depth and light
    for side, amount, name in ((-1, axes[5], 'RT'), (1, axes[4], 'LT')):
        amount = max(0, min(1, amount))
        tx = CX0 + side * 240
        x, y = tf(tx - 62, 292 + amount * 16)
        _round_rect(c, x, y, 124 * k, 90 * k, 34 * k)
        g = cairo.LinearGradient(x, y, x, y + 90 * k)
        g.add_color_stop_rgb(0, *mix(back_top, (1, 1, 1), .08))
        g.add_color_stop_rgb(1, *back_bottom)
        c.set_source(g)
        c.fill_preserve()
        if amount > .01:
            c.set_source_rgba(*accent[:3], .25 + .6 * amount)
            c.fill_preserve()
        c.set_source_rgba(0, 0, 0, .65)
        c.set_line_width(max(.6, 1.6 * k))
        c.stroke()
    layer(c, ('rear', cx, cy, k, shell), (*tf(380, 320), *tf(1215, 935)),
          lambda cc: _rear_static(cc, tf, k, back_top, back_bottom))
    # bumpers along the top edge
    for side, idx in ((-1, 10), (1, 9)):
        bx = CX0 + side * 150
        x, y = tf(bx - 55, 326 + (2 if idx in pressed else 0))
        _round_rect(c, x, y, 110 * k, 22 * k, 10 * k)
        c.set_source_rgb(*mix(back_bottom, (0, 0, 0), .3))
        c.fill_preserve()
        if idx in pressed:
            c.set_source_rgba(*accent[:3], .85)
            c.fill_preserve()
        c.set_source_rgba(0, 0, 0, .6)
        c.set_line_width(max(.6, 1.4 * k))
        c.stroke()
    # L4 / R4 back buttons, inboard of the triggers
    for side, idx in ((-1, 16), (1, 15)):
        x, y = tf(CX0 + side * 168, 445)
        on = idx in pressed
        if on:
            _halo(c, x, y, 22 * k, accent, 1)
        c.new_path()
        c.save()
        c.translate(x, y)
        c.scale(1, 1.7)
        c.arc(0, 0, 15 * k, 0, 2 * math.pi)
        c.restore()
        g = cairo.RadialGradient(x - 4 * k, y - 10 * k, 2 * k, x, y, 26 * k)
        g.add_color_stop_rgb(0, .30, .31, .33)
        g.add_color_stop_rgb(1, .06, .06, .07)
        c.set_source(g)
        c.fill_preserve()
        if on:
            c.set_source_rgba(*accent[:3], .75)
            c.fill_preserve()
        c.set_source_rgba(0, 0, 0, .7)
        c.set_line_width(max(.6, 1.4 * k))
        c.stroke()
        text_center(c, 'R4' if idx == 16 else 'L4', x, y + 40 * k, 15 * k,
                    (*(accent[:3] if on else (.75, .77, .8)), .9))
    # USB-C, power LED, pair button
    x, y = tf(CX0 - 32, 337)
    _round_rect(c, x, y, 64 * k, 10 * k, 5 * k)
    c.set_source_rgb(.02, .02, .02)
    c.fill()
    x, y = tf(752, 342)
    c.arc(x, y, 3 * k, 0, 2 * math.pi)
    c.set_source_rgba(*accent[:3], .9)
    c.fill()
    x, y = tf(843, 342)
    c.arc(x, y, 5 * k, 0, 2 * math.pi)
    c.set_source_rgb(.05, .05, .06)
    c.fill()
    # mode switch: BT ◀ ▶ 2.4G, set from the live link
    x, y = tf(CX0, 607)
    wireless = '2.4' in (link or '')
    _round_rect(c, x - 22 * k, y - 9 * k, 44 * k, 18 * k, 9 * k)
    c.set_source_rgb(.03, .03, .035)
    c.fill()
    kx = x + (11 if wireless or link != 'Bluetooth' else -11) * k
    c.arc(kx, y, 7 * k, 0, 2 * math.pi)
    c.set_source_rgb(.55, .56, .6)
    c.fill()
    text_center(c, 'BT', x - 40 * k, y, 12 * k, (.7, .72, .76, .9 if link == 'Bluetooth' else .45))
    text_center(c, '2.4G', x + 46 * k, y, 12 * k, (.7, .72, .76, .9 if wireless else .45))


def icon(c, kind, x, y, s, ink):
    """Small line icons: view (two windows), menu (three lines), minus, plus."""
    c.save()
    c.set_source_rgba(*ink)
    c.set_line_width(max(1, s * .14))
    if kind == 'view':
        _round_rect(c, x - s * .55, y - s * .45, s * .75, s * .6, s * .1)
        c.stroke()
        _round_rect(c, x - s * .2, y - s * .15, s * .75, s * .6, s * .1)
        c.fill()
    elif kind == 'menu':
        for dy in (-.32, 0, .32):
            c.move_to(x - s * .5, y + dy * s)
            c.line_to(x + s * .5, y + dy * s)
        c.stroke()
    elif kind == 'create':
        from padps import create_mark
        create_mark(c, x, y, s * .95, ink)
    else:
        c.rectangle(x - s * .5, y - s * .08, s, s * .16)
        if kind == 'plus':
            c.rectangle(x - s * .08, y - s * .5, s * .16, s)
        c.fill()
    c.restore()


# ----- prompt glyphs -----------------------------------------------------------------------------------
FACE_TOKENS = {'A', 'B', 'X', 'Y', '×', '○', '□', '△', 'South', 'East', 'West', 'North'}
BUMPERS = {'LB', 'RB', 'L', 'R', 'L1', 'R1', 'SL', 'SR'}
TRIGGERS = {'LT', 'RT', 'ZL', 'ZR', 'L2', 'R2'}
PILLS = {'View': 'view', 'Menu': 'menu', 'Options': 'menu', 'Start': 'menu', 'Select': 'view', 'Create': 'create',
         'Share': 'view', '−': 'minus', '+': 'plus', 'Back': 'view'}
ROUND = {'−', '+'}  # small round buttons, as on the 8BitDo 2C and Switch pads
HOMES = {'Xbox', 'PS', 'Home', 'Guide', 'Heart', 'Capture'}
PADDLES = {'L4', 'R4'}
DPAD_TOKENS = {'◀ ▶ ▲ ▼': (11, 12, 13, 14), '▲ ▼': (11, 12), '◀ ▶': (13, 14), '▲': (11,), '▼': (12,), '◀': (13,), '▶': (14,)}
STICK_TOKENS = {'Stick': (11, 12, 13, 14), 'Stick ▲ ▼': (11, 12), 'Stick ◀ ▶': (13, 14), 'Stick in': ()}  # a controller without a d-pad
POSITION = {'South': 0, 'East': 1, 'West': 2, 'North': 3}


def glyph_known(token):
    return token in FACE_TOKENS or token in BUMPERS or token in TRIGGERS or token in PILLS or token in HOMES \
        or token in PADDLES or token in DPAD_TOKENS or token in STICK_TOKENS


def glyph_width(token, h):
    if token in BUMPERS or token in TRIGGERS:
        return h * 1.55
    if token in PILLS and token not in ROUND or token in PADDLES:
        return h * 1.2
    return h


def glyph_path(c, token, x, y, h):
    """The silhouette of a button glyph whose box starts at x, y (top-left), h tall."""
    w = glyph_width(token, h)
    cx, cy = x + w / 2, y + h / 2
    c.new_path()
    if token in BUMPERS:
        _round_rect(c, x, y + h * .18, w, h * .64, h * .32)
    elif token in TRIGGERS:
        c.move_to(x + w * .12, y + h)
        c.curve_to(x, y + h * .2, x + w * .3, y, cx, y)
        c.curve_to(x + w * .7, y, x + w, y + h * .2, x + w * .88, y + h)
        c.close_path()
    elif token in PILLS and token not in ROUND:
        _round_rect(c, x, y + h * .14, w, h * .72, h * .36)
    elif token in PADDLES:
        c.save()
        c.translate(cx, cy)
        c.scale(1, 1.25)
        c.arc(0, 0, h * .4, 0, 2 * math.pi)
        c.restore()
    elif token in DPAD_TOKENS:
        cross_path(c, cx, cy, h * .5, h * .36, h * .06)
    else:  # face buttons and Home are round
        c.arc(cx, cy, h / 2, 0, 2 * math.pi)
    return w


def mini(c, x, y, w, col, lit=False):
    """A small filled controller, `w` wide. lit: a button on it is down."""
    k = w / 770
    h = 540 * k
    c.new_path()

    def tf(px, py):
        return x + w / 2 + (px - CX0) * k, y + h / 2 + (py - CY0) * k
    if lit:
        for grow, alpha in ((7, .20), (3.5, .38)):
            body_path(c, tf)
            c.set_source_rgba(*col, alpha)
            c.set_line_width(grow)
            c.stroke()
    body_path(c, tf)
    c.set_source_rgba(*col, 1 if lit else .75)
    c.fill()
    for px, py in ((578, 473), (900, 593)):
        c.arc(*tf(px, py), w * .075, 0, 2 * math.pi)
        c.set_source_rgba(0, 0, 0, .45)
        c.fill()


def draw_glyph(c, token, x, y, h, fill, ink, accent, progress=None, active=False):
    """Draw one prompt glyph and, if `progress` is given, the hold ring tracing its silhouette."""
    w = glyph_path(c, token, x, y, h)
    cx, cy = x + w / 2, y + h / 2
    c.set_source_rgba(*fill)
    c.fill_preserve()
    c.set_source_rgba(0, 0, 0, .25)
    c.set_line_width(1)
    c.stroke()
    if token in DPAD_TOKENS:
        for idx in DPAD_TOKENS[token]:
            ux, uy = {11: (0, -1), 12: (0, 1), 13: (-1, 0), 14: (1, 0)}[idx]
            c.arc(cx + ux * h * .3, cy + uy * h * .3, h * .1, 0, 2 * math.pi)
            c.set_source_rgba(*ink)
            c.fill()
    elif token in STICK_TOKENS:  # the stick from above, and the ways to push it
        c.arc(cx, cy, h * (.19 if STICK_TOKENS[token] else .15), 0, 2 * math.pi)
        c.set_source_rgba(*ink)
        c.fill()
        if not STICK_TOKENS[token]:  # pressed in
            c.arc(cx, cy, h * .29, 0, 2 * math.pi)
            c.set_line_width(h * .07)
            c.stroke()
        for idx in STICK_TOKENS[token]:
            ux, uy = {11: (0, -1), 12: (0, 1), 13: (-1, 0), 14: (1, 0)}[idx]
            c.move_to(cx + ux * h * .42, cy + uy * h * .42)
            for side in (-1, 1):
                c.line_to(cx + ux * h * .29 + uy * side * h * .1, cy + uy * h * .29 + ux * side * h * .1)
            c.close_path()
            c.fill()
    elif token in POSITION:  # by place, as on the Switch: the four buttons as they lie, the one that is meant filled
        for i, (ox, oy) in enumerate(((0, .27), (.27, 0), (-.27, 0), (0, -.27))):
            meant = i == POSITION[token]
            c.arc(cx + ox * h, cy + oy * h, h * (.155 if meant else .115), 0, 2 * math.pi)
            c.set_source_rgba(*ink[:3], 1 if meant else .34)
            c.fill()
    elif token == 'Capture':  # a square with a round dent
        r = h * .25
        _round_rect(c, cx - r, cy - r, 2 * r, 2 * r, h * .07)
        c.new_sub_path()
        c.arc_negative(cx, cy, h * .14, 2 * math.pi, 0)
        c.set_source_rgba(*ink)
        c.fill()
    elif token in ('×', '○', '□', '△'):
        from padps import symbol
        symbol(c, token, cx, cy + (h * .03 if token == '△' else 0), h * .23, ink, max(1.4, h * .085))
    elif token == 'PS':
        text_center(c, 'PS', cx, cy, h * .42, ink)
    elif token == 'Heart':
        heart(c, cx, cy + h * .04, h * .56, ink)
    elif token in HOMES:
        guide_mark(c, token, cx, cy, h * .24, ink)
    elif token in PILLS:
        icon(c, PILLS[token], cx, cy, h * .42, ink)
    else:
        text_center(c, token, cx, cy, h * (.5 if len(token) < 2 else .38), ink)
    if active:
        glyph_path(c, token, x, y, h)
        c.set_source_rgba(*accent[:3], .9)
        c.set_line_width(2)
        c.stroke()
    if progress is not None:
        c.save()
        grow = 1 + 7 / h
        c.translate(cx, cy)
        c.scale(grow, grow)
        c.translate(-cx, -cy)
        glyph_path(c, token, x, y, h)
        c.restore()
        trace(c, progress, accent, 2.6)
    return w
