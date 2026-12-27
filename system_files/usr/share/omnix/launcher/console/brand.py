"""The OMNIX Nexus identity: the logo as supplied (vector outlines, never re-drawn or stretched), drawn with cairo.

Colours and outlines come from the brand kit (Logos/SVG, Guidelines/brand-tokens.json). On a dark page the logo is ice
white with electric cyan, on a light one graphite with the darker cyan, as the guide asks."""
import re
from functools import lru_cache

NAME = 'Omnix'
SYSTEM = 'OMNIX OS'
MODEL = 'OX-01'
TAGLINE = 'Every generation. One system.'

CYAN = (0, 212 / 255, 1)
CYAN_ON_LIGHT = (0, 126 / 255, 154 / 255)
OBSIDIAN = (9 / 255, 13 / 255, 18 / 255)
GRAPHITE = (17 / 255, 21 / 255, 27 / 255)
ICE = (245 / 255, 248 / 255, 250 / 255)
SLATE = (156 / 255, 170 / 255, 184 / 255)

DEV = False  # Developer Mode: the X is blue and orange
BLUE, ORANGE = (.13, .47, 1), (1, .53, .08)
# (is it the cyan part, outline)
SYMBOL = (187, 138), (
    (False, 'M33 0 H95 L127 32 L106 52 L83 28 H47 L25 50 V91 L47 113 H70 L45 138 H32 L0 106 V32 Z'),
    (True, 'M149 18 H187 L142 68 L187 119 H149 L124 90 L85 138 H47 L105 69 Z'))
WORDMARK = (632, 104), (
    (False, 'M0 25 L23 0 H108 L131 25 V79 L108 104 H23 L0 79 Z M28 39 V65 L41 78 H90 L103 65 V39 L90 26 H41 Z'),
    (False, 'M145 104 V0 H173 L220 51 L267 0 H295 V104 H265 V45 L220 93 L175 45 V104 Z'),
    (False, 'M310 104 V0 H340 L404 64 V0 H433 V104 H405 L339 39 V104 Z'),
    (False, 'M449 0 H478 V104 H449 Z'),
    (True, 'M483 -2 H526 L574 48 H515 Z'),
    (True, 'M632 -2 H591 L564 25 L584 44 Z'),
    (True, 'M483 106 H526 L574 55 H515 Z'),
    (True, 'M632 106 H591 L564 79 L584 60 Z'))


@lru_cache(None)
def outline(d):
    """The steps of an SVG path made of M, L, H, V and Z."""
    out, x, y = [], 0, 0
    for op, args in re.findall(r'([MLHVZ])([^MLHVZ]*)', d):
        v = [float(n) for n in args.split()]
        if op == 'Z':
            out.append(None)
            continue
        x = v[0] if op != 'V' else x
        y = v[-1] if op != 'H' else y
        out.append((op == 'M', x, y))
    return tuple(out)


def draw(c, logo, x, y, height, dark=True, alpha=1):
    """Draw SYMBOL or WORDMARK with its top left corner at x, y. Returns the width."""
    import cairo
    (w, h), parts = logo
    k = height / h
    c.save()
    c.translate(x, y)
    c.scale(k, k)
    c.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
    for cyan, d in parts:
        c.new_path()
        for step in outline(d):
            if step is None:
                c.close_path()
            else:
                (c.move_to if step[0] else c.line_to)(step[1], step[2])
        if cyan and DEV:
            if len(parts) > 2:  # the wordmark: two arms at the left, two at the right
                c.set_source_rgba(*(ORANGE if d.startswith('M632') else BLUE), alpha)
            else:  # the symbol is one piece, and crosses itself at 115
                split = cairo.LinearGradient(114.5, 0, 115.5, 0)
                split.add_color_stop_rgba(0, *BLUE, alpha)
                split.add_color_stop_rgba(1, *ORANGE, alpha)
                c.set_source(split)
        else:
            c.set_source_rgba(*((CYAN if dark else CYAN_ON_LIGHT) if cyan else (ICE if dark else GRAPHITE)), alpha)
        c.fill()
    c.restore()
    return w * k


def width(logo, height):
    return logo[0][0] * height / logo[0][1]
