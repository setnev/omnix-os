"""Nintendo Switch controllers drawn in 3D: the Joy-Con (L) and (R) upright or sideways, the two together, and the Pro
Controller. Every button, stick and shoulder button moves when it is used, and the controller turns the way it is held.

The shapes are real 3D models (padnx_models.py, from Larf's 3D Controller Overlay, MIT): every part is a mesh with a normal at
each corner. Each frame the parts are moved (sticks tilt on their pivot, triggers swing, buttons sink), turned, lit at every
corner, sorted back to front and painted as one smoothly shaded cairo mesh. Letters, lights and glows are painted in between
at their own depth. Millimetres: x to the right, y down, z out of the face."""
import math
import time

from operator import itemgetter

import cairo

import nintendo
from nintendo import CAPTURE, SL_L, SL_R, SR_L, SR_R
import padnx_models


def unit(v):
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) or 1
    return v[0] / n, v[1] / n, v[2] / n


def shade(col, k):
    return tuple(max(0, min(1, v * k)) for v in col[:3])


def mix(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a[:3], b[:3]))


FOCAL = 900.0
KEY = unit((-.42, -.64, .64))  # the main light: above, to the left, in front (y is down)
FILL = unit((.6, .2, .45))     # a weaker one from the right
HALF = unit((KEY[0], KEY[1], KEY[2] + 1))
INK = (.86, .88, .92)
RAIL = (.13, .13, .14)
DARK = (.14, .14, .15)
FACE_LABELS = {0: 'B', 1: 'A', 2: 'Y', 3: 'X'}
PADDLES = {'SL_L': SL_L, 'SR_L': SR_L, 'SL_R': SL_R, 'SR_R': SR_R}
ARROWS = {11: -math.pi / 2, 12: math.pi / 2, 13: math.pi, 14: 0.}
# how each kind of part looks: (shininess, how much shine)
FINISH = {'shell-jc': (14, .2), 'shell-pro': (34, .42), 'back': (22, .24), 'grip': (9, .1), 'button': (30, .4),
          'stick': (10, .12), 'shoulder': (26, .3), 'paddle': (20, .22)}


# ----- turning -----
def rotation(yaw, pitch, roll):
    """Turn about y (yaw), then x (pitch), then z (roll): a 3 x 3 matrix as rows."""
    cy, sy, cp, sp, cr, sr = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch), math.cos(roll), math.sin(roll)
    ry = ((cy, 0, sy), (0, 1, 0), (-sy, 0, cy))
    rx = ((1, 0, 0), (0, cp, -sp), (0, sp, cp))
    rz = ((cr, -sr, 0), (sr, cr, 0), (0, 0, 1))
    return mul(rz, mul(rx, ry))


def mul(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def apply(m, v):
    return (m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2], m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
            m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2])


def seen(q):
    """How a controller that is turned by the quaternion `q` (nintendo.Orientation) looks to who holds it in front of the
    screen, looking down at it a little. The models are x right, y down, z out of the face, like the picture."""
    w, x, y, z = q
    room = ((1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)),
            (2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)),
            (2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)))
    cu, su = math.cos(LOOK), math.sin(LOOK)
    return mul(((1, 0, 0), (0, -cu, su), (0, su, cu)), mul(room, ((1, 0, 0), (0, 0, 1), (0, 1, 0))))


LOOK = math.radians(48)  # how far down one looks at one's hands: a controller held as usual shows its face
IDENTITY = ((1, 0, 0), (0, 1, 0), (0, 0, 1))
SIDEWAYS = {'left': ((0, 1, 0), (-1, 0, 0), (0, 0, 1)),   # upright top -> left, the rail on top
            'right': ((0, -1, 0), (1, 0, 0), (0, 0, 1))}  # upright bottom -> left, the rail on top


# ----- the models -----
class Part:
    __slots__ = ('name', 'role', 'pts', 'nrm', 'faces', 'sides', 'pivot', 'tilt', 'turn', 'centre', 'size', 'top', 'finish',
                 'swing')


_models = None
_parts = {}  # a part as last placed -> its faces on the screen
_order = itemgetter(0, 1)
_first = itemgetter(0)


def models():
    """The three controllers, read once: {'left' | 'right' | 'pro': {'parts': [Part], 'lights': {...}, 'size': ...}}."""
    global _models
    if _models is None:
        data = padnx_models.load()
        _models = {}
        for key in ('left', 'right', 'pro'):
            m = data[key]
            parts = [_part(p, key) for p in m['parts']]
            _models[key] = {'parts': parts, 'lights': m['lights'], 'size': m['size']}
    return _models


def _part(p, key):
    part = Part()
    part.name, part.role = p['name'], p['role']
    part.pts = [tuple(v[:3]) for v in p['v']]
    part.nrm = [unit(v[3:6]) for v in p['v']]
    faces = []
    flat = {}
    for f in p['f']:
        tris = [tuple(f)] if len(f) <= 4 else [(f[0], f[i], f[i + 1]) for i in range(1, len(f) - 1)]
        for t in tris:
            a, b, c = part.pts[t[0]], part.pts[t[1]], part.pts[t[2]]
            g = _cross((b[0] - a[0], b[1] - a[1], b[2] - a[2]), (c[0] - a[0], c[1] - a[1], c[2] - a[2]))
            n = [sum(part.nrm[i][k] for i in t) for k in range(3)]
            if g[0] * n[0] + g[1] * n[1] + g[2] * n[2] < 0:  # wound the other way: turn it round so the cross points out
                t = t[::-1]
                g = (-g[0], -g[1], -g[2])
            longest = max(math.dist(part.pts[t[i]], part.pts[t[i - 1]]) for i in range(len(t)))
            g = unit(g)
            if FLATTEN.get(key) and longest > 7 and any(sum(a * b for a, b in zip(part.nrm[i], g)) > .9995 for i in t):
                # a long face on a flat area (one of its corners lies flat): its corners on the rounded rim would bend the
                # light across all of it (streaks), so the corners that are nearly flat take the face's own normal
                fixed = []
                for i in t:
                    nv = part.nrm[i]
                    if nv[0] * g[0] + nv[1] * g[1] + nv[2] * g[2] > .8:
                        corner = (i, round(g[0], 2), round(g[1], 2), round(g[2], 2))
                        if corner not in flat:
                            flat[corner] = len(part.pts)
                            part.pts.append(part.pts[i])
                            part.nrm.append(g)
                        i = flat[corner]
                    fixed.append(i)
                t = tuple(fixed)
            faces.append(t)
    part.faces = faces
    part.sides = [0 if sum(part.pts[t][0] for t in f) < 0 else 1 for f in faces]
    part.pivot = tuple(p['pivot'])
    part.tilt, part.turn = p.get('tilt', 0.), p.get('turn', 0.)
    part.centre, part.size, part.top = tuple(p['centre']), tuple(p['size']), p['top']
    role = part.role
    part.finish = FINISH['shell-pro' if key == 'pro' else 'shell-jc'] if role == 'shell' else FINISH['back'] if role == 'back' \
        else FINISH['grip'] if role == 'grip' else FINISH['stick'] if role in ('lstick', 'rstick') \
        else FINISH['shoulder'] if role in (9, 10, 17, 18) else FINISH['paddle'] if role in PADDLES else FINISH['button']
    part.swing = 1.
    if part.turn:  # which way a trigger swings when pulled: its far end toward the body
        far = max(part.pts, key=lambda v: (v[1] - part.pivot[1]) ** 2 + (v[2] - part.pivot[2]) ** 2)
        moved = [_turn_x(far, part.pivot, s * part.turn) for s in (1, -1)]
        part.swing = 1. if (moved[0][1] ** 2 + moved[0][2] ** 2) < (moved[1][1] ** 2 + moved[1][2] ** 2) else -1.
    return part


FLATTEN = {'left': True, 'right': True}  # the models whose large flat faces streak without the fix (the Pro's face is curved)


def _cross(a, b):
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def _turn_x(v, pivot, angle):
    c, s = math.cos(angle), math.sin(angle)
    y, z = v[1] - pivot[1], v[2] - pivot[2]
    return v[0], pivot[1] + y * c - z * s, pivot[2] + y * s + z * c


def _rx(a):
    c, s = math.cos(a), math.sin(a)
    return (1, 0, 0), (0, c, -s), (0, s, c)


def _ry(a):
    c, s = math.cos(a), math.sin(a)
    return (c, 0, s), (0, 1, 0), (-s, 0, c)


def glow_of(accent, on):
    return accent if on else None


def tinted(col, accent, on):
    return mix(col, accent, .6) if on else col


# ----- one picture -----
class Scene:
    """Parts placed, turned and lit, then painted back to front."""

    def __init__(self, c, cx, cy, k, rot, accent):
        self.c, self.cx, self.cy, self.k, self.rot, self.accent = c, cx, cy, k, rot, accent
        self.faces = []    # (depth, screen points, corner colours)
        self.extras = []   # (depth, 1, draw(), None) painted between the faces at their depth
        self.tops = []     # (depth, draw()) painted over all the faces, farthest first: the marks on the face
        self.group = None  # a list while marks are being gathered into one layered group

    def project(self, v):
        s = FOCAL / (FOCAL - v[2])
        return self.cx + v[0] * self.k * s, self.cy + v[1] * self.k * s, v[2]

    def add(self, part, matrix, offset, colour, by_side=None, glow=0., bias=0.):
        """One part: model point v -> matrix . v + offset in the turned picture. by_side: (left colour, right colour) for a
        part painted in two colours split at x = 0 (the Pro Controller's grips). bias: added to its depth in the painting
        order (parts on the face come after the face they sit on). Returns the depths its faces are painted at, or None.
        A part placed exactly as before (everything but the stick that moved) is not worked out again."""
        key = (id(part), matrix, offset, colour, by_side, glow, bias, self.cx, self.cy, self.k, self.accent)
        got = _parts.get(key)
        if got is None:
            got = _parts[key] = self.build(part, matrix, offset, colour, by_side, glow, bias)
            if len(_parts) > 600:
                _parts.pop(next(iter(_parts)))
        self.faces.extend(got[0])
        return got[1]

    def build(self, part, matrix, offset, colour, by_side, glow, bias):
        (a00, a01, a02), (a10, a11, a12), (a20, a21, a22) = matrix
        b0, b1, b2 = offset
        cx, cy, kk, focal = self.cx, self.cy, self.k, FOCAL
        world = [(a00 * x + a01 * y + a02 * z + b0, a10 * x + a11 * y + a12 * z + b1, a20 * x + a21 * y + a22 * z + b2)
                 for x, y, z in part.pts]
        screen = [(cx + w[0] * s, cy + w[1] * s) for w, s in zip(world, [focal * kk / (focal - w[2]) for w in world])]
        nrm = part.nrm
        shininess, shine = part.finish
        kx, ky, kz = KEY
        fx, fy, fz = FILL
        hx, hy, hz = HALF
        bases = (colour,) if by_side is None else by_side
        looks = [((mix(base, self.accent, .6) if glow else base), glow, [None] * len(world)) for base in bases]
        sides = part.sides
        out = []
        lo, hi = 1e9, -1e9
        for n, face in enumerate(part.faces):
            p, q, r = world[face[0]], world[face[1]], world[face[2]]
            ux, uy, uz = q[0] - p[0], q[1] - p[1], q[2] - p[2]
            vx, vy, vz = r[0] - p[0], r[1] - p[1], r[2] - p[2]
            if (uz * vx - ux * vz) * -p[1] - (uy * vz - uz * vy) * p[0] + (ux * vy - uy * vx) * (focal - p[2]) <= 0:
                continue  # facing away
            (br, bg, bb), emit, cache = looks[0] if by_side is None else looks[sides[n]]
            depth = 0.
            cols = []
            for t in face:
                w = world[t]
                depth += w[2]
                col = cache[t]
                if col is None:
                    nx, ny, nz = nrm[t]
                    mx = a00 * nx + a01 * ny + a02 * nz
                    my = a10 * nx + a11 * ny + a12 * nz
                    mz = a20 * nx + a21 * ny + a22 * nz
                    d = mx * kx + my * ky + mz * kz
                    f = mx * fx + my * fy + mz * fz
                    h = mx * hx + my * hy + mz * hz
                    lit = .24 + .08 * (1 - my) + (.72 * d if d > 0 else 0) + (.18 * f if f > 0 else 0)
                    if mz < .35:  # edges seen side on darken a little, like real plastic
                        lit *= .78 + (.22 / .35 * mz if mz > 0 else 0)
                    lit *= 1.06 - .0016 * w[1] - .0006 * w[0]  # and the light falls off toward the bottom right
                    sp = (shine * h ** shininess if h > 0 else 0.) + emit
                    cr, cg, cb = br * lit + sp, bg * lit + sp, bb * lit + sp
                    col = cache[t] = (cr if cr < 1 else 1., cg if cg < 1 else 1., cb if cb < 1 else 1.)
                cols.append(col)
            depth = depth / len(face) + bias
            if depth < lo:
                lo = depth
            if depth > hi:
                hi = depth
            out.append((depth, 0, [screen[t] for t in face], cols))
        return out, ((lo, hi) if out else None)

    def extra(self, depth, draw):
        """A mark: over all the faces (letters, arrows, glows on the face, nothing hides them there), or into the group
        being gathered."""
        if self.group is not None:
            self.group.append((depth, draw))
        else:
            self.tops.append((depth, draw))

    def layered(self, draws):
        """Marks that something else can hide (the lights on the rails of a pair, behind the other Joy-Con): painted
        between the faces, all at the depth of the farthest-forward one, so the faces are cut only once."""
        if draws:
            draws.sort(key=_first)
            self.extras.append((draws[-1][0], 1, lambda: [d() for _, d in draws], None))

    def paint(self):
        c = self.c
        items = self.faces + self.extras
        items.sort(key=_order)
        mesh = None
        for depth, kind, what, cols in items:
            if kind == 0:
                if mesh is None:
                    mesh = cairo.MeshPattern()
                    begin, end, move, line, corner = (mesh.begin_patch, mesh.end_patch, mesh.move_to, mesh.line_to,
                                                      mesh.set_corner_color_rgb)
                begin()
                move(*what[0])
                line(*what[1])
                line(*what[2])
                corner(0, *cols[0])
                corner(1, *cols[1])
                corner(2, *cols[2])
                if len(what) == 4:
                    line(*what[3])
                    corner(3, *cols[3])
                else:
                    corner(3, *cols[2])
                end()
            else:
                if mesh is not None:
                    c.set_source(mesh)
                    c.paint()
                    mesh = None
                what()
        if mesh is not None:
            c.set_source(mesh)
            c.paint()
        self.tops.sort(key=_first)
        for _, draw in self.tops:
            draw()
        self.faces, self.extras, self.tops = [], [], []

    # ----- things painted on the parts -----
    def plane(self, matrix, offset, at, u, v):
        """The cairo matrix that puts 1 unit of (u, v) at model point `at` on the screen, and whether that side shows."""
        o = _place(matrix, offset, at)
        pu = _place(matrix, offset, (at[0] + u[0], at[1] + u[1], at[2] + u[2]))
        pv = _place(matrix, offset, (at[0] + v[0], at[1] + v[1], at[2] + v[2]))
        so, su, sv = self.project(o), self.project(pu), self.project(pv)
        normal = apply(matrix, _cross(u, v))
        return cairo.Matrix(su[0] - so[0], su[1] - so[1], sv[0] - so[0], sv[1] - so[1], so[0], so[1]), normal[2], o[2]

    def text(self, matrix, offset, at, s, size, col, u=(1, 0, 0), v=(0, 1, 0), lift=.05, depth=None):
        m, facing, where = self.plane(matrix, offset, (at[0], at[1], at[2] + lift), u, v)
        if facing < .12:
            return
        depth = where + .01 if depth is None else depth

        def draw():
            c = self.c
            c.save()
            c.transform(m)
            c.select_font_face('Sans', cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            c.set_font_size(size)
            e = c.text_extents(s)
            c.move_to(-e.x_bearing - e.width / 2, -e.y_bearing - e.height / 2)
            c.set_source_rgba(*col[:3], .92)
            c.show_text(s)
            c.new_path()
            c.restore()
        self.extra(depth, draw)

    def mark(self, matrix, offset, at, shape, col, u=(1, 0, 0), v=(0, 1, 0), line=0., alpha=.92, lift=.05, glow=None,
             depth_bias=.01, depth=None):
        """A flat shape on a surface: shape = points in (u, v) millimetres around `at`, or ('circle', r)."""
        m, facing, where = self.plane(matrix, offset, (at[0], at[1], at[2] + lift), u, v)
        if facing < .05:
            return
        depth = where + depth_bias if depth is None else depth

        def draw():
            c = self.c
            c.save()
            c.transform(m)
            c.new_path()
            if shape[0] == 'circle':
                c.arc(0, 0, shape[1], 0, 2 * math.pi)
            else:
                c.move_to(*shape[0])
                for pt in shape[1:]:
                    c.line_to(*pt)
                c.close_path()
            c.restore()
            if glow:
                c.set_source_rgba(*glow[:3], .45)
                c.set_line_width(max(2., self.k * 1.6))
                c.stroke_preserve()
            c.set_source_rgba(*col[:3], alpha)
            if line:
                c.set_line_width(max(.8, line * self.k))
                c.stroke()
            else:
                c.fill()
        self.extra(depth, draw)

    def halo(self, matrix, offset, at, r, col, alpha=.5, u=(1, 0, 0), v=(0, 1, 0), ring=None, depth=None):
        """A soft light on a surface around `at`: a glow under a pressed button, the Home light. depth: paint it at
        this depth (just before the button's own faces)."""
        m, facing, where = self.plane(matrix, offset, at, u, v)
        if facing < .05:
            return
        depth = where - .5 if depth is None else depth

        def draw():
            c = self.c
            c.save()
            c.transform(m)
            g = cairo.RadialGradient(0, 0, 0, 0, 0, r)
            if ring:
                g.add_color_stop_rgba(0, *col[:3], 0)
                g.add_color_stop_rgba(ring, *col[:3], alpha)
                g.add_color_stop_rgba(min(1, ring + .18), *col[:3], alpha * .35)
            else:
                g.add_color_stop_rgba(0, *col[:3], alpha)
                g.add_color_stop_rgba(.55, *col[:3], alpha * .5)
            g.add_color_stop_rgba(1, *col[:3], 0)
            c.set_source(g)
            c.arc(0, 0, r, 0, 2 * math.pi)
            c.fill()
            c.restore()
        self.extra(depth, draw)


def _place(matrix, offset, v):
    w = apply(matrix, v)
    return w[0] + offset[0], w[1] + offset[1], w[2] + offset[2]


# ----- one controller -----
def controller(s, key, colours, pressed, axes, accent, lights, home=True, sync=False, place=IDENTITY, shift=(0., 0., 0.),
               inner=False):
    """One Joy-Con ('left' / 'right', upright in its model) or the Pro Controller ('pro') into the scene. place: how it is
    turned in the picture before the view (sideways), shift: where it sits (the two of a pair). inner: its rail faces
    the other Joy-Con of a pair, which can hide what is on it."""
    m = models()[key]
    body, buttons = colours[0], colours[1]
    grips = (colours[2], colours[3]) if len(colours) > 3 else (body, body)
    view = mul(s.rot, place)
    base = apply(s.rot, shift)
    stick_axes = {'lstick': (axes[0], axes[1], 7), 'rstick': (axes[2], axes[3], 8)}
    pro = key == 'pro'
    # what sits on the face is painted after the face when the face shows, before it when the back shows
    front = 4. if apply(view, (0, 0, 1))[2] > 0 else -4.
    ranges = {}
    rail = []  # what is on the rail of a pair's Joy-Con, painted as one layer
    for part in m['parts']:
        role = part.role
        local, move = IDENTITY, (0., 0., 0.)
        on = False
        if role in stick_axes:
            ax, ay, button = stick_axes[role]
            on = button in pressed
            local = mul(_ry(ax * part.tilt), _rx(-ay * part.tilt))
            if on:
                move = (0., 0., -1.)
        elif role in (17, 18):
            on = role in pressed
            if on:
                local = _rx(part.swing * part.turn)
        elif role in (9, 10):
            on = role in pressed
            if on:
                move = (0., .8, 0.)
        elif role in PADDLES:
            on = PADDLES[role] in pressed
            if on:
                move = (-.5 if key == 'left' else .5, 0., 0.)
        elif isinstance(role, int):
            on = role in pressed
            if on:
                move = (0., 0., -min(1., part.size[2] * .55))
        matrix = mul(view, local)
        pv = part.pivot
        lp = apply(local, pv)
        off = (pv[0] - lp[0] + move[0], pv[1] - lp[1] + move[1], pv[2] - lp[2] + move[2])
        off = apply(view, off)
        off = (off[0] + base[0], off[1] + base[1], off[2] + base[2])
        colour = body if role == 'shell' else (DARK if pro else RAIL) if role == 'back' \
            else shade(buttons, .9) if role in ('lstick', 'rstick') else mix(buttons, DARK, .45) if role in (9, 10, 17, 18) \
            else shade(RAIL, 1.5) if role in PADDLES else buttons
        on_face = role in stick_axes or (isinstance(role, int) and role not in (9, 10, 17, 18))
        if role == 'grip':
            rng = s.add(part, matrix, off, colour, by_side=grips)
        else:
            rng = s.add(part, matrix, off, colour, glow=.22 if on else 0., bias=front if on_face else 0.)
        if rng is None:
            continue
        ranges[role] = rng
        if on and on_face and role not in stick_axes:
            r = max(part.size[0], part.size[1]) * .8
            s.halo(matrix, off, (part.centre[0], part.centre[1], part.top - part.size[2] + .1), r, accent, .6, ring=.6,
                   depth=rng[0] - .01)
        s.group = rail if inner and role in PADDLES else None
        marks(s, key, part, matrix, off, on, accent, home, rng)
        s.group = None
    s.group = rail if inner else None
    rail_lights(s, key, m, view, base, lights, sync, accent, ranges.get('shell' if pro else 'back'))
    s.group = None
    s.layered(rail)


def marks(s, key, part, matrix, off, on, accent, home, rng):
    """What is printed or lit on a part: letters, arrows, the minus and plus, the capture circle, the house, SL and SR.
    rng: the depths the part itself is painted at; its marks come right after it."""
    role = part.role
    after = rng[1] + .01
    x, y = part.centre[0], part.centre[1]
    top = part.top
    if role in FACE_LABELS:
        s.text(matrix, off, (x, y, top), FACE_LABELS[role], part.size[0] * .5, INK, depth=after)
    elif role in ARROWS:
        a = ARROWS[role]
        size = 1.5 if key != 'pro' else 1.6
        cx, cy = (x, y) if key != 'pro' else (x + math.cos(a) * 1.4, y + math.sin(a) * 1.4)
        tri = [(math.cos(a) * size, math.sin(a) * size), (math.cos(a + 2.3) * size * .8, math.sin(a + 2.3) * size * .8),
               (math.cos(a - 2.3) * size * .8, math.sin(a - 2.3) * size * .8)]
        s.mark(matrix, off, (cx, cy, top), tri, INK, alpha=.85, depth=after)
    elif role == 4 and key == 'pro':
        s.mark(matrix, off, (x, y, top), [(-1.6, -.4), (1.6, -.4), (1.6, .4), (-1.6, .4)], INK, depth=after)
    elif role == 6 and key == 'pro':
        s.mark(matrix, off, (x, y, top), [(-1.6, -.4), (-.4, -.4), (-.4, -1.6), (.4, -1.6), (.4, -.4), (1.6, -.4), (1.6, .4),
                                          (.4, .4), (.4, 1.6), (-.4, 1.6), (-.4, .4), (-1.6, .4)], INK, depth=after)
    elif role == CAPTURE:
        s.mark(matrix, off, (x, y, top), ('circle', part.size[0] * .2), INK, line=.35, alpha=.8, depth=after)
    elif role == 5:
        r = part.size[0] / 2
        if home:
            s.halo(matrix, off, (x, y, top - part.size[2]), r * 1.75, (.42, .72, 1), .9, ring=.55, depth=rng[0] - .01)
        k = r * .42
        house = [(0, -k), (k, -.1 * k), (.68 * k, -.1 * k), (.68 * k, .9 * k), (-.68 * k, .9 * k), (-.68 * k, -.1 * k),
                 (-k, -.1 * k)]
        s.mark(matrix, off, (x, y, top), house, INK, alpha=.85, depth=after)
    elif role in PADDLES:
        out = 1 if key == 'left' else -1
        at = (part.centre[0] + out * part.size[0] / 2, y, 0.)
        label = 'SL' if role.startswith('SL') else 'SR'
        s.text(matrix, off, at, label, 2.6, INK, u=(0, out, 0), v=(0, 0, 1), depth=after)


def rail_lights(s, key, m, view, base, lights, sync, accent, rng):
    """The four player lights (on the rail of a Joy-Con, under the face of the Pro Controller) and the sync button.
    rng: the depths of the part they sit on, so they are painted right after it."""
    after = None if rng is None else rng[1] + .01
    info = m['lights']
    at, step, normal = info['at'], info['step'], info['normal']
    beat = int(time.monotonic() * 6) % 4
    if key == 'pro':
        u, v = (1, 0, 0), (0, normal[2], -normal[1])
        shape = [(-.9, -.45), (.9, -.45), (.9, .45), (-.9, .45)]
    else:
        out = normal[0]
        u, v = (0, out, 0), (0, 0, 1)
        shape = [(-1.1, -.45), (1.1, -.45), (1.1, .45), (-1.1, .45)]
    for i in range(4):
        p = (at[0] + step[0] * i, at[1] + step[1] * i, at[2] + step[2] * i)
        lit = (beat == i) if sync else bool(lights >> i & 1)
        s.mark(view, base, p, shape, (.4, 1, .5) if lit else (.2, .23, .21), u=u, v=v, alpha=1,
               glow=(.3, 1, .4) if lit else None, lift=0, depth_bias=.3, depth=after)
    if 'sync' in info:
        s.mark(view, base, info['sync'], ('circle', 1.0), accent if sync else (.3, .3, .32), u=u, v=v, alpha=1,
               glow=accent if sync else None, lift=0, depth_bias=.3, depth=after)


# ----- what the controller shows from the numbers gamepad.py uses -----
def physical(kind, pressed, axes):
    """(pressed, axes) of the controller as used -> the same in upright numbers, the way the drawings are made."""
    axes = list(axes) + [0.] * (6 - len(axes))
    pressed = set(pressed)
    if axes[4] > .5:
        pressed.add(17)
    if axes[5] > .5:
        pressed.add(18)
    if kind in ('left', 'right'):
        back = {v: k for k, v in nintendo.SIDEWAYS[kind].items()}
        out = {back[i] for i in pressed if i in back}
        sx, sy = axes[0], axes[1]
        if kind == 'left':
            return out, [-sy, sx, 0., 0., 0., 0.]
        return out, [0., 0., sy, -sx, 0., 0.]
    return pressed, axes


ROUND = {'left': 112., 'right': 112., 'pro': 170.}  # millimetres each needs to turn in any direction
PAIR_GAP = 20.4  # each Joy-Con's middle this far from the middle of a pair: the rails 4 mm apart


def extent(kind):
    """Width and height of what is drawn, in millimetres."""
    if kind == 'pro' or kind == 'retro':
        return 160., 112.
    if kind == 'pair':
        return 84., 110.
    if kind in ('left', 'right'):
        return 108., 46.
    return 42., 108.  # one Joy-Con upright


def draw(c, kind, x, y, w, h, pressed=frozenset(), axes=(0.,) * 6, colours=None, pose=None, accent=(.46, .86, 1),
         lights=0b0001, home=True, sync=False, view=(.24, -.32), used=True, turned=None):
    """The controller in the box (x, y, w, h). kind: 'pair', 'left' or 'right' (held sideways, as used alone),
    'left-up' / 'right-up' (one Joy-Con upright), 'pro'. pressed and axes as the controller reports them in use (used=False:
    already in upright numbers). colours: per Joy-Con (pair: left, right), each (body, buttons, grip, grip), 0..1.
    pose: (steer, pitch, turn) in radians. view: the turn and tilt to show it at. turned: instead of both, how it is held:
    a quaternion for each half (nintendo.Orientation), or None for one that is not known; it is drawn small enough to
    turn all the way round.

    Drawn into a picture of its own and kept: the same controller in the same state is only copied. While it keeps
    changing (a stick moving, the controller turning) it is drawn at a lower resolution, and sharp again once it rests."""
    upright_kind = kind.removesuffix('-up')
    if used:
        pressed, axes = physical(kind, pressed, axes)
    else:
        axes = list(axes) + [0.] * (6 - len(axes))
    if colours is None:
        colours = [nintendo.body_colours(p) for p in (('left', 'right') if kind == 'pair' else (upright_kind,))]
    # small wobbles of the motion sensor or a stick at rest do not make a new picture
    axes = tuple(round(a * 50) / 50 for a in axes[:6])
    pose = tuple(round(a * 60) / 60 for a in pose) if pose else None
    turned = tuple(tuple(round(v * 250) / 250 for v in q) if q else None for q in turned) if turned and any(turned) else None
    beat = int(time.monotonic() * 6) % 4 if sync else -1
    state = (kind, tuple(sorted(pressed)), axes, tuple(tuple(tuple(round(v, 3) for v in col) for col in cols) for cols in colours),
             pose, turned, lights, home, beat, tuple(round(v, 4) for v in view), tuple(round(v, 3) for v in accent[:3]), round(w, 1),
             round(h, 1))
    matrix = c.get_matrix()
    xx, yx = matrix[0], matrix[1]
    dev = math.hypot(xx, yx) or 1.  # device pixels per unit here: 3 on the 4K screen
    slot = (kind, round(x), round(y), round(w), round(h))
    now = time.monotonic()
    last = _slots.get(slot)
    sharp = last is None or (last[0] == state and now - last[1] > SETTLE) or now - (last[2] if last else 0) > 1.
    if last is None or last[0] != state:
        _slots[slot] = (state, now, now)
    else:
        _slots[slot] = (last[0], last[1], now)
    scale = max(dev, SUPER) if sharp else min(dev, max(1., dev * DRAFT))  # at rest: smooth edges on a small screen too
    got = _pictures.get(state)
    if got is None or got[1] < scale - 1e-6:
        if got is not None and not sharp:
            scale = got[1]  # a draft of this very state exists; keep it until it is time for the sharp one
        else:
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, max(1, math.ceil(w * scale)), max(1, math.ceil(h * scale)))
            m = cairo.Context(surface)
            m.scale(scale, scale)
            render(m, kind, w, h, pressed, axes, colours, pose, accent, lights, home, sync, view, turned)
            _pictures.pop(state, None)
            got = _pictures[state] = (surface, scale)
            while len(_pictures) > 1 and sum(p[0].get_stride() * p[0].get_height() for p in _pictures.values()) > BUDGET:
                _pictures.pop(next(iter(_pictures)))
        if len(_slots) > 64:
            _slots.pop(next(iter(_slots)))
    surface, scale = got
    c.save()
    c.translate(x, y)
    c.scale(1 / scale, 1 / scale)
    c.set_source_surface(surface, 0, 0)
    c.get_source().set_filter(cairo.FILTER_GOOD)
    c.paint()
    c.restore()
    c.new_path()


SETTLE = .12     # seconds a controller rests before it is drawn sharp again
SUPER = 2.       # a picture at rest has at least this many pixels per unit, so its edges are smooth
DRAFT = .34      # the resolution while it moves, of the screen's: about the 1280 x 720 the pages are laid out in
BUDGET = 48 << 20  # bytes of pictures kept
_pictures = {}   # state -> (surface, scale)
_slots = {}      # where a picture is shown -> (its state, since when, last shown)


def render(c, kind, w, h, pressed, axes, colours, pose, accent, lights, home, sync, view, turned=None):
    """Paint the controller into (0, 0, w, h) of `c`, in upright numbers."""
    upright_kind = kind.removesuffix('-up')
    if turned:
        if kind == 'pair':  # each in its own hand
            k = min(w / 2 / ROUND['left'], h / ROUND['left']) * .94
            for i, side in enumerate(('left', 'right')):
                q = turned[i] if i < len(turned) else None
                s = Scene(c, w / 2 + (i * 2 - 1) * k * ROUND['left'] * .47, h / 2, k, seen(q) if q else rotation(*view, 0.), accent)
                controller(s, side, colours[-i], pressed, axes, accent, lights, home, sync)
                s.paint()
            return
        k = min(w, h) / ROUND[upright_kind if upright_kind in ROUND else 'pro'] * .94
        s = Scene(c, w / 2, h / 2, k, seen(next(filter(None, turned))), accent)
        controller(s, upright_kind if upright_kind in ('left', 'right') else 'pro', colours[0], pressed, axes, accent, lights,
                   home, sync, place=SIDEWAYS.get(upright_kind, IDENTITY))
        s.paint()
        return
    ew, eh = extent(kind if not kind.endswith('-up') else 'one')
    k = min(w / ew, h / eh) * .9
    steer, pitch, turn = pose or (0., 0., 0.)
    rot = rotation(view[0] + turn, view[1] + pitch, steer)
    s = Scene(c, w / 2, h / 2, k, rot, accent)
    if kind == 'pair':
        controller(s, 'left', colours[0], pressed, axes, accent, lights, home, sync, shift=(-PAIR_GAP, 0., 0.), inner=True)
        controller(s, 'right', colours[-1], pressed, axes, accent, lights, home, sync, shift=(PAIR_GAP, 0., 0.), inner=True)
    elif upright_kind in ('left', 'right'):
        place = IDENTITY if kind.endswith('-up') else SIDEWAYS[upright_kind]
        controller(s, upright_kind, colours[0], pressed, axes, accent, lights, home, sync, place=place)
    else:
        controller(s, 'pro', colours[0], pressed, axes, accent, lights, home, sync)
    s.paint()


def looks(ui, path):
    """How a connected Switch controller is drawn right now: its kind, colours, how it is held and its lights."""
    c = ui.controllers
    key = c.key_for(path)
    options = c.switch(key)
    kind = nintendo.kind(path)
    state = nintendo.state(path)
    sides = ('left', 'right') if kind == 'pair' else (kind if kind in ('left', 'right') else 'pro',)
    own = state['colours']
    colours = [nintendo.body_colours(side, own[i] if i < len(own) else None, options['shell']) for i, side in enumerate(sides)]
    lit = c.lit.get(path) or (nintendo.pattern(options['lights'], c.player(key)), options['home'] == 'On')
    shown = kind if kind in ('pair', 'left', 'right') else 'pro'
    return {'kind': shown, 'colours': colours, 'pose': state['pose'], 'turned': state.get('turned'), 'lights': lit[0], 'home': lit[1], 'state': state}


def live(c, ui, path, x, y, w, h, pressed=frozenset(), axes=(0.,) * 6, accent=(.46, .86, 1), view=(.24, -.32), still=False):
    """A connected Switch controller in the box, as it is now. still: not turned the way it is held."""
    look = looks(ui, path)
    draw(c, look['kind'], x, y, w, h, pressed, axes, look['colours'], None, accent, look['lights'], look['home'], view=view,
         turned=None if still else look['turned'])
    return look


_minis = {}


def mini(c, x, y, w, col, lit=False, kind='pair'):
    """A small picture of a Switch controller for lists, `w` wide, in the controller's overlay colour."""
    h = w * .72
    key = (kind, round(w), tuple(round(v, 2) for v in col[:3]), lit)
    surface = _minis.get(key)
    if surface is None:
        scale = 2
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, int(w * scale) + 4, int(h * scale) + 4)
        m = cairo.Context(surface)
        m.scale(scale, scale)
        tone = tuple(v * (1 if lit else .78) for v in col[:3])
        dark = shade(tone, .35)
        cols = [(tone, dark, tone, tone)] * 2
        draw(m, {'pair': 'pair', 'left': 'left-up', 'right': 'right-up'}.get(kind, kind), 1, 1, w, h,
             colours=cols, view=(.18, -.22), lights=0, accent=col[:3])
        _minis[key] = surface
        if len(_minis) > 64:
            _minis.pop(next(iter(_minis)))
    c.save()
    c.translate(x, y - h * .1)
    c.scale(.5, .5)
    c.set_source_surface(surface, 0, 0)
    c.paint()
    c.restore()
