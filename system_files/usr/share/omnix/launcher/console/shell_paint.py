"""Drawing for the dashboard shell pages (see shell.py). Logical canvas: 1280 × 720."""
import math
import re
import time

import cairo
import brand
from gi.repository import GLib, Pango, PangoCairo

from gamepad import ALONE, NAMES, PROFILES, SWAPPED, leave_names
from finder import KINDS, genre
from profiles import NAMES as PROFILE_NAMES
from pages import group_of
from shell import BASE_PAGES, BUTTONS, CATEGORIES, FOUND_ROWS, MX, QG, QU, QX, TABS, TOP_ICONS, \
    CONSOLE_COLS, lib_cols
from library_screens import paint_favorites
from shell_data import ALL, NEEDS, OFFLINE, SHELF_TITLES, SHOW, SORT
from storage import human_size, title_id
from theme import COVER_SIZES
import timing
from library_prefs import MODES

THEME = None
BG_TOP = (.05, .085, .15, 1)
FOCUS = (.96, .98, 1, 1)
ON_ACCENT = (.03, .05, .08, 1)
BG = (.018, .026, .049, 1)
PANEL = (.047, .062, .090, .985)
CARD = (.095, .125, .180, 1)
RAISED = (.13, .17, .24, 1)
SEL = (.20, .27, .37, 1)
ACCENT = (.46, .86, 1, 1)
GOLD = (1, .83, .32, 1)
WARN = (1, .74, .36, 1)
WHITE = (.96, .98, 1, 1)
MUTED = (.72, .79, .88, 1)
DIM = (.52, .58, .67, 1)
INK = (.03, .05, .08, 1)


def apply_theme(theme):
    """Point the module colours at the theme's palette (called by Screen when the theme changes)."""
    global THEME
    THEME = theme
    globals().update({k: v for k, v in theme.palette().items() if k != 'DARK'})


def bg(alpha):
    return (*BG[:3], alpha)


def scrim(alpha):
    """A darkening layer that suits both dark and light themes."""
    return (*BG[:3], alpha) if THEME and not THEME.palette()['DARK'] else (.005, .01, .02, alpha)


# ----- primitives -----
def measure(s, text, size, bold=False):
    layout = PangoCairo.create_layout(s.c)
    font = Pango.FontDescription.from_string(s.font + (' Bold' if bold else ''))
    font.set_absolute_size(size * s.tscale * Pango.SCALE)
    layout.set_font_description(font)
    layout.set_text(text or '', -1)
    return layout.get_pixel_size()[0]


def rtext(s, text, right, y, size, bold=False, col=None, maxw=600):
    col = col or WHITE
    w = min(maxw, measure(s, text, size, bold))
    s.text(text, right - w, y, maxw, size, bold, col)


def ctext(s, text, cx, y, size, bold=False, col=None):
    w = measure(s, text, size, bold)
    s.text(text, cx - w / 2, y, w + 4, size, bold, col or WHITE)


def clip(s, x, y, w, h):
    s.c.save()
    s.c.rectangle(x, y, w, h)
    s.c.clip()


def fill_gradient(s, x, y, w, h, x0, y0, x1, y1, stops, r=0):
    if r:
        s.c.save()
        s.box(x, y, w, h, r, None)
        s.c.clip()
    else:
        clip(s, x, y, w, h)
    s.gradient(x0, y0, x1, y1, stops)
    s.c.restore()


def backdrop(s):
    mid = tuple((BG_TOP[i] + BG[i] * 2) / 3 for i in range(3))
    fill_gradient(s, 0, 0, 1280, 720, 0, 0, 0, 720, [(0, BG_TOP), (.5, (*mid, 1)), (1, BG)])


def dim(s, alpha=.55):
    s.c.set_source_rgba(*scrim(alpha))
    s.c.paint()


def hold_progress(s):
    """0..1 while A is being held on a hold-to-confirm control, else None."""
    hold = getattr(s.ui, 'hold', None)
    if not hold:
        return None
    return min(1, (GLib.get_monotonic_time() / 1e6 - hold['start']) / hold['secs'])


def button_indices(profile, token):
    """The button numbers (gamepad.Router) behind a prompt glyph."""
    import padart
    if token in padart.DPAD_TOKENS or token in padart.STICK_TOKENS:
        return (padart.DPAD_TOKENS.get(token) or padart.STICK_TOKENS[token])
    p = PROFILES[profile]
    swap = profile in SWAPPED
    known = {p['accept']: 1 if swap else 0, p['back']: 0 if swap else 1, p['alt']: 2, p['consoles']: 3, p['view']: 4,
             p['guide']: 5, p['more']: 6, 'L4': 15, 'R4': 16}
    for names, numbers in ((p['shoulder'], (9, 10)), (p['page'], (17, 18))):
        if names:
            known.update(zip(names.split(' / '), numbers))
    return (known[token],) if token in known else ()


def pressed_color(s, token):
    ui = s.ui
    for path, pressed in ui.pressed.items():
        if pressed and any(i in pressed for i in button_indices(ui.profile, token)):
            return ui.controllers.color(path)
    return None


def who(s, x, y, only=None):
    """The controllers at work, at the left of the button bar. Returns the width taken. Never empty: before the first
    press those that are connected, and a grey one when there are none. only: the one that is listened to."""
    import padart
    import padps
    s.tagged = True
    now = GLib.get_monotonic_time() / 1e6
    ui = s.ui
    recent = [p for p, at in sorted(ui.pressed_at.items(), key=lambda i: -i[1])
              if ui.pressed.get(p) or now - at < timing.now['overlay'] or p == ui.active_pad]
    if only:
        recent = [only]
    elif not recent:
        recent = [ui.active_pad] if ui.active_pad else [pad.path for pad in ui.controllers.connected]
    for i, path in enumerate(recent[:4]):
        if ui.controllers.is_switch(path):
            import nintendo
            import padnx
            padnx.mini(s.c, x + i * 36, y, 28, ui.controllers.color(path), bool(ui.pressed.get(path)), nintendo.kind(path))
            continue
        (padps if ui.controllers.is_ps5(path) else padart).mini(s.c, x + i * 36, y, 28, ui.controllers.color(path), bool(ui.pressed.get(path)))
    if not recent:
        padart.mini(s.c, x, y, 28, DIM[:3])
    s.c.new_path()
    return max(1, len(recent[:4])) * 36 + 8


def halo(s, button, x, y, w, h, r, on):
    """The ring around a button, in the colour of its security level: bright on the selected one, faint on the others
    and while the chaser runs over it."""
    g = s.ui.shell.guard
    if g.halos == 'off' or g.halos == 'focus' and not on:
        if on:
            s.box(x, y, w, h, r, FOCUS, 3)
        return
    col = g.color(g.level(button))
    if on and s.live_hints and hold_progress(s) is not None:
        s.box(x, y, w, h, r, (*col, .3), 3)
    elif on:
        s.box(x, y, w, h, r, (*col, .28), 9)
        s.box(x, y, w, h, r, (*col, 1), 3)
    else:
        s.box(x, y, w, h, r, (*col, .62), 1.6)


def held(s, x, y, w, h, r):
    """While a button is held to confirm: the chaser, a line that runs around the control it is for."""
    progress = hold_progress(s)
    if progress is None or not s.live_hints:
        return
    import padart
    s.box(x, y, w, h, r, None)
    sh = s.ui.shell
    button = sh.button(s.ui.hold['action'])
    padart.trace(s.c, progress, sh.guard.chaser(sh.guard.level(button)) if button else WHITE[:3], 5)
    s.c.new_path()


def key_glyphs(s, key, x, y, h=24, progress=None, ring=None):
    """Draw a prompt as controller-shaped glyphs ('LB / RB', '▲ ▼', 'A' …). Returns the width, or None if
    some part has no glyph (the caller then falls back to a text chip)."""
    import padart
    joins = (' / ', ' + ')  # with spaces: a bare '+' is the button
    tokens = [key] if key in padart.DPAD_TOKENS else re.split(r'( / | \+ )', key)
    if not all(t in joins or padart.glyph_known(t) for t in tokens):
        return None
    start = x
    for t in tokens:
        if t in joins:
            s.text(t.strip(), x + 2, y + 2, 20, 14, True, DIM)
            x += 16
            continue
        lit = pressed_color(s, t)  # held down right now: the glyph takes the colour of that controller
        x += padart.draw_glyph(s.c, t, x, y, h, (*(lit or RAISED[:3]), 1), (.03, .04, .07, 1) if lit else
                               (*WHITE[:3], 1), ring or ACCENT[:3], progress) + 4
    s.c.new_path()
    return x - start - 4


def key_words(s, words, x, y, size, bold=False, col=None, h=24):
    """A text with buttons in it, each between « and »: 'Hold «L» and «−»'. Returns its width."""
    start = x
    for i, part in enumerate(re.split('[«»]', words)):
        if not part:
            continue
        w = key_glyphs(s, part, x, y + size * .67 * s.tscale - h / 2, h) if i % 2 else None
        if w is None:
            w = measure(s, part, size, bold)
            s.text(part, x, y, w + 4, size, bold, col or WHITE)
        x += w
    return x - start


def key_words_width(s, words, size, bold=False, h=24):
    return sum((key_width(s, part, h) if i % 2 else None) or measure(s, part, size, bold)
               for i, part in enumerate(re.split('[«»]', words)) if part)


def key_width(s, key, h=24):
    """How wide key_glyphs() draws it, or None: drawn where nothing shows."""
    s.c.save()
    s.c.rectangle(0, 0, 0, 0)
    s.c.clip()
    wide = key_glyphs(s, key, 0, 0, h)
    s.c.restore()
    return wide


PROFILE_ICONS = {'retro': 'leaf', 'modern': 'performance', 'nextgen': 'bolt', 'custom': 'expert'}


ALL_BUTTONS = ('accept', 'back', 'view', 'more', 'guide')


def button_bar(s, *buttons, y=684, x=52, force=False, room=None, only=None, names=()):
    """The button bar. Every button has one name (gamepad.NAMES) and one place in the row, whatever the page; `buttons`
    are those that do something on it. force: drawn even when hints are off (dialogs and drawers). room: the width there
    is, on a narrow panel. only: the one controller that is listened to. names: what a button does on this page, where
    that is more than its usual name."""
    if s.ui.shell.firmware_busy:
        s.text('Checking Firmware…', x, y, 1000, 15, col=MUTED)
        return
    if y == 684 and s.live_hints and s.ui.drive_notice and not (s.ui.overlay == 'sysset' and s.ui.shell.overview):  # on every full page; the overview says it itself
        share_warning(s, y)
    p = PROFILES[s.ui.profile]
    keys = {**p, 'move': '▲ ▼' if 'updown' in buttons else '◀ ▶' if 'sideways' in buttons else '◀ ▶ ▲ ▼'}
    if s.ui.profile in ALONE:  # no d-pad
        keys['move'] = p['shoulder'] if 'sides' in buttons else 'Stick' if keys['move'] == '◀ ▶ ▲ ▼' else 'Stick ' + keys['move']
    elif 'sides' in buttons:
        keys['move'] = p['shoulder']
    keys['help'] = p['consoles']
    names = {**NAMES, 'help': 'Help', **dict(names)}
    parts = [(keys[name] + ''.join(' / ' + side for side in s.ui.shell.twins(NAMES.get(name))), names[name])
             for name in ('accept', 'back', 'help', 'view', 'more', 'guide', 'shoulder', 'move') if name in buttons]
    if THEME and not THEME['hints'] and not force and not s.ui.hold:
        if s.live_hints and not s.tagged:
            who(s, x, y - 2, only)
    else:
        _hint(s, parts, y, x, room, only)


def share_warning(s, y):
    """At the right end of the button bar, for as long as games wait for a network drive."""
    words = 'Network Drive Offline'
    x = 1228 - measure(s, words, 14, True)
    s.text(words, x, y, 1236 - x, 14, True, WARN)
    glyph(s, 'warning', x - 28, y - 2, 22, WARN)


def _hint(s, parts, y, x, room=None, only=None):
    ui = s.ui
    size, gap, end = 15, 24, x + (room or 0)
    p = PROFILES[ui.profile]
    acts = {p['accept']: 'play', p['back']: 'back', p['alt']: 'steam', p['consoles']: 'consoles'}
    if s.live_hints and not s.tagged:
        x += who(s, x, y - 2, only)
    if room:  # closer together, then smaller, until all of it fits
        keys = sum((key_width(s, key) or measure(s, key, 14, True) + 14) + 8 for key, _ in parts)
        while size > 9 and x + keys + sum(measure(s, label, size) for _, label in parts) + gap * (len(parts) - 1) > end:
            gap, size = (gap - 2, size) if gap > 12 else (gap, size - .5)
    down = (15 - size) * .67 * s.tscale + (s.tscale - 1) * -10 * bool(room)  # level with the buttons
    for key, label in parts:
        progress = ring = None
        holding = False
        button = ui.shell.button(acts[key]) if s.live_hints and key in acts else None
        seconds = ui.shell.guard.seconds(button) if button else 0
        if seconds:
            ring = ui.shell.guard.chaser(ui.shell.guard.level(button))
            if ui.hold and ui.hold['action'] == acts[key]:
                progress = hold_progress(s)
                holding = seconds >= 1
            elif seconds >= 1:  # a short delay needs no announcement
                progress = 0
        if holding:  # grows while its ring fills
            key_glyphs(s, key, x - 3, y - 7, 32, progress, ring)
            w = 26
        else:
            w = key_glyphs(s, key, x, y - 3, 24, progress, ring=ring)
        if w is None:
            w = max(26, measure(s, key, 14, True) + 14)
            s.box(x, y - 3, w, 24, 7, RAISED)
            s.text(key, x + 7, y, w, 14, True, WHITE)
        x += w + (12 if seconds >= 1 else 8)  # room for the ring
        s.text(label, x, y + down, 260, size, col=MUTED)
        x += measure(s, label, size) + gap


def glyph(s, kind, x, y, size, col=None):
    col = col or WHITE
    c = s.c
    known = {'home', 'activity', 'settings', 'power', 'switcher', 'desktop', 'refresh', 'game-cards', 'steam',
             'local-disk', 'star'}
    alias = {'sysset': 'settings', 'update': 'refresh', 'updates': 'refresh', 'downloads': 'activity',
             'favorites': 'star', 'info': 'system'}
    kind = alias.get(kind, kind)
    if kind in known:
        s.glyph(kind, x, y, size, col)
        return
    c.save()
    c.new_path()
    c.translate(x, y)
    c.scale(size / 24, size / 24)
    s.source(col)
    c.set_line_width(1.9)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.set_line_join(cairo.LINE_JOIN_ROUND)

    def line(*pts):
        c.move_to(*pts[0])
        for p in pts[1:]:
            c.line_to(*p)
        c.stroke()
    if kind == 'plus':
        line((12, 4), (12, 20))
        line((4, 12), (20, 12))
    elif kind == 'search':
        c.arc(10, 10, 6.5, 0, 2 * math.pi); c.stroke(); line((15, 15), (21, 21))
    elif kind == 'database':
        for y in (5, 12, 19):
            c.save(); c.translate(12, y); c.scale(1, .36); c.arc(0, 0, 8, 0, 2 * math.pi if y == 5 else math.pi); c.restore(); c.stroke()
        line((4, 5), (4, 19)); line((20, 5), (20, 19))
    elif kind == 'log':
        s.box(4, 2.5, 16, 19, 2, col, 1.7)
        for y, end in ((8, 16), (12, 16), (16, 13)):
            line((8, y), (end, y))
    elif kind == 'code':
        line((8, 6), (2, 12), (8, 18)); line((16, 6), (22, 12), (16, 18)); line((13.6, 4.5), (10.4, 19.5))
    elif kind in ('library', 'grid'):
        for gx in (3, 13):
            for gy in (3, 13):
                s.box(gx, gy, 8, 8, 2, col, 1.7)
    elif kind == 'consoles':  # a box with a disc slot and feet
        c.rectangle(2.5, 7, 19, 9)
        c.stroke()
        line((6, 11.5), (13, 11.5))
        line((17.4, 11.5), (17.6, 11.5))
        line((6, 19), (8, 19))
        line((16, 19), (18, 19))
    elif kind == 'controllers':
        c.move_to(7, 7); c.line_to(17, 7); c.curve_to(23, 7, 24, 19, 20, 19); c.curve_to(17, 19, 16, 15, 12, 15)
        c.curve_to(8, 15, 7, 19, 4, 19); c.curve_to(0, 19, 1, 7, 7, 7); c.stroke()
        line((7, 9.5), (7, 13.5)); line((5, 11.5), (9, 11.5))
        c.arc(16.5, 11.5, 1.2, 0, 2 * math.pi); c.fill()
    elif kind == 'people':
        c.arc(12, 7.5, 4.3, 0, 2 * math.pi); c.stroke(); c.arc(12, 23, 8.5, math.pi * 1.08, math.pi * 1.92); c.stroke()
    elif kind == 'display':
        s.box(2, 3, 20, 14, 2, col, 1.7); line((8, 21), (16, 21))
    elif kind == 'sound':
        c.move_to(3, 9); c.line_to(7, 9); c.line_to(12, 4); c.line_to(12, 20); c.line_to(7, 15); c.line_to(3, 15)
        c.close_path(); c.stroke()
        c.arc(12, 12, 5, -.9, .9); c.stroke(); c.arc(12, 12, 9, -.9, .9); c.stroke()
    elif kind == 'network':
        for r in (3, 8, 13):
            c.arc(12, 20, r, -2.36, -.78); c.stroke()
        c.arc(12, 20, 1.3, 0, 2 * math.pi); c.fill()
    elif kind == 'bluetooth':
        line((6, 7), (17, 16), (12, 21), (12, 3), (17, 8), (6, 17))
    elif kind == 'performance':
        c.arc(12, 14, 9, math.pi, 2 * math.pi); c.stroke(); line((12, 14), (17, 8))
        line((3, 18), (21, 18))
    elif kind == 'system':
        c.arc(12, 12, 9.5, 0, 2 * math.pi); c.stroke(); line((12, 11), (12, 17))
        c.arc(12, 7.5, 1.2, 0, 2 * math.pi); c.fill()
    elif kind == 'moon':
        c.arc(12, 12, 9, math.radians(20), math.radians(250)); c.arc_negative(16.2, 7.8, 7.4, math.radians(205), math.radians(65))
        c.close_path(); c.fill()
    elif kind == 'security':
        s.box(4, 10.5, 16, 11, 2.5, col, 1.8); c.new_path(); c.arc(12, 9, 4.8, math.pi, 2 * math.pi); c.stroke()
        line((7.2, 9), (7.2, 10.5)); line((16.8, 9), (16.8, 10.5)); c.arc(12, 16, 1.5, 0, 2 * math.pi); c.fill()
    elif kind == 'leaf':
        c.move_to(4, 20); c.curve_to(2, 8, 10, 3, 21, 3); c.curve_to(21, 14, 16, 21, 6, 18); c.stroke(); line((4, 21), (14, 10))
    elif kind == 'bolt':
        c.move_to(14, 1.5); c.line_to(4, 14); c.line_to(11, 14); c.line_to(9.5, 22.5); c.line_to(20, 9.5); c.line_to(13, 9.5)
        c.close_path(); c.fill()
    elif kind == 'expert':
        for ly, kx in ((5, 16), (12, 8), (19, 14)):
            line((2, ly), (22, ly)); c.arc(kx, ly, 2.6, 0, 2 * math.pi); c.fill()
    elif kind in ('resume', 'play'):
        c.move_to(7, 4); c.line_to(20, 12); c.line_to(7, 20); c.close_path(); c.fill()
    elif kind == 'close':
        line((5, 5), (19, 19)); line((19, 5), (5, 19))
    elif kind == 'now':
        c.move_to(7, 4); c.line_to(20, 12); c.line_to(7, 20); c.close_path(); c.stroke()
    elif kind == 'quick':
        for yy in (6, 12, 18):
            line((3, yy), (21, yy))
        for xx, yy in ((8, 6), (16, 12), (10, 18)):
            c.arc(xx, yy, 2.2, 0, 2 * math.pi); c.fill()
    elif kind == 'perf':
        line((3, 20), (3, 4)); line((3, 20), (21, 20)); line((6, 15), (11, 10), (14, 13), (20, 6))
    elif kind == 'notes':
        line((9, 18), (9, 5), (20, 3), (20, 16)); c.arc(6.2, 18, 2.8, 0, 2 * math.pi); c.fill(); c.arc(17.2, 16, 2.8, 0, 2 * math.pi); c.fill()
    elif kind == 'router':
        s.box(2.5, 13, 19, 7, 2, col, 1.8); line((6, 13), (6, 5)); line((18, 13), (18, 5)); c.arc(17, 16.5, 1.1, 0, 2 * math.pi); c.fill()
    elif kind == 'globe':
        c.arc(12, 12, 9.5, 0, 2 * math.pi); c.stroke(); line((2.5, 12), (21.5, 12))
        c.save(); c.translate(12, 12); c.scale(.45, 1); c.arc(0, 0, 9.5, 0, 2 * math.pi); c.restore(); c.stroke()
    elif kind == 'layers':
        for yy in (7, 12, 17):
            c.move_to(2.5, yy)
            if yy == 7:
                c.line_to(12, 2); c.line_to(21.5, yy)
            c.line_to(12, yy + 5); c.line_to(21.5, yy)
            if yy == 7:
                c.close_path()
            c.stroke()
    elif kind == 'chip':
        s.box(5.5, 5.5, 13, 13, 2, col, 1.8); s.box(9.5, 9.5, 5, 5, 1, col, 1.5)
        for at in (9, 15):
            line((at, 2), (at, 5)); line((at, 19), (at, 22)); line((2, at), (5, at)); line((19, at), (22, at))
    elif kind == 'check':
        line((4, 12), (10, 18), (20, 6))
    elif kind == 'warning':
        c.move_to(12, 3.5); c.line_to(21.5, 20); c.line_to(2.5, 20); c.close_path(); c.stroke()
        line((12, 10), (12, 14.5)); c.arc(12, 17.2, 1.1, 0, 2 * math.pi); c.fill()
    elif kind == 'unplugged':  # a drive with a line through it
        s.box(3, 8, 18, 10, 3, col, 1.7); c.arc(17, 13, 1.2, 0, 2 * math.pi); c.fill(); line((4, 3), (20, 22))
    elif kind in ('storage', 'saves'):
        s.box(3, 5, 18, 14, 3, col, 1.7); line((3, 13), (21, 13)); c.arc(17, 16, 1.2, 0, 2 * math.pi); c.fill()
    elif kind == 'time':
        c.arc(12, 12, 9.5, 0, 2 * math.pi); c.stroke(); line((12, 6), (12, 12), (16, 15))
    elif kind == 'personalize':
        c.arc(12, 12, 9.5, 0, 2 * math.pi); c.stroke()
        for px, py in ((8, 9), (12, 7), (16, 9)):
            c.arc(px, py, 1.5, 0, 2 * math.pi); c.fill()
        c.arc(15.5, 15.5, 2.3, 0, 2 * math.pi); c.fill()
    elif kind == 'wifi':
        for r in (3.5, 8, 12.5):
            c.arc(12, 19, r, -2.36, -.78); c.stroke()
        c.arc(12, 19, 1.4, 0, 2 * math.pi); c.fill()
    elif kind == 'mute':
        c.move_to(3, 9); c.line_to(7, 9); c.line_to(12, 4); c.line_to(12, 20); c.line_to(7, 15); c.line_to(3, 15)
        c.close_path(); c.stroke(); line((15, 9), (21, 15)); line((21, 9), (15, 15))
    elif kind == 'overlay':
        s.box(2, 4, 20, 16, 3, col, 1.7); line((6, 15), (10, 11), (13, 13), (18, 8))
    elif kind == 'fps':
        c.arc(12, 13, 9, math.pi * .8, math.pi * 2.2); c.stroke(); line((12, 13), (16, 8))
    elif kind == 'shot':  # a camera
        s.box(2.5, 7, 19, 13, 3, col, 1.8); line((8, 7), (9.5, 4), (14.5, 4), (16, 7)); c.arc(12, 13.3, 3.4, 0, 2 * math.pi); c.stroke()
    elif kind == 'output':
        s.box(4, 3, 16, 18, 3, col, 1.7); c.arc(12, 14, 3.5, 0, 2 * math.pi); c.stroke()
        c.arc(12, 7.5, 1.2, 0, 2 * math.pi); c.fill()
    else:
        for i in range(3):
            c.arc(4 + i * 8, 12, 1.7, 0, 2 * math.pi); c.fill()
    c.restore()


def hit(s, x, y, w, h, kind, value=None):
    s.hit(x, y, w, h, ('shell', (kind, value)))


def art_of(game, *roles):
    a = game.get('art', {}) if game else {}
    return next((a[r] for r in roles if a.get(r)), None)


def cover(s, system, game, x, y, w, h, selected=False, label=True):
    ui = s.ui
    s.box(x, y, w, h, 10, CARD)
    pic = s.pic(art_of(game, 'covers', 'miximages'), False)
    scene = None if art_of(game, 'covers', 'miximages') else s.pic(art_of(game, 'fanart', 'screenshots'), False)
    if pic:
        s.image(pic, x, y, w, h, 10, contain=True)
    elif scene:  # no cover anywhere: a picture of the game with its name on it, so that it reads as one
        s.image(scene, x, y, w, h, 10)
        fill_gradient(s, x, y, w, h, 0, y, 0, y + h, [(0, (.02, .04, .08, .25)), (.45, (.02, .04, .08, .45)), (1, (.02, .04, .08, .95))], 10)
        s.text(game.get('name', ''), x + 10, y + h - 74, w - 20, 14, True, (1, 1, 1, 1), lines=3)
    else:
        fill_gradient(s, x, y, w, h, x, y, x + w, y + h, [(0, RAISED), (1, CARD)])
        icon = s.pic(s.ui.consoles.icon(system), False)
        if icon:
            s.image(icon, x + w * .2, y + 14, w * .6, w * .45, 6, True)
        s.text(game.get('name', ''), x + 9, y + h * .52, w - 18, 14, True, WHITE, lines=4)
    cover_badges(s, system, game, x, y, w, h)
    if selected:
        s.box(x - 4, y - 4, w + 8, h + 8, 13, FOCUS, 3)


def cover_badges(s, system, game, x, y, w, h):
    """On top of a Game's art: favorite, on this console, playing now, not allowed."""
    ui = s.ui
    if ui.favorites.has(system, game):
        s.box(x + w - 26, y + 5, 21, 21, 10.5, (.02, .04, .08, .8))
        s.glyph('star', x + w - 24, y + 7, 17, GOLD)
    with ui.storage.mutex:
        local = title_id(system, game) in ui.storage.entries
    if local:
        s.box(x + 5, y + h - 24, 19, 19, 9.5, (.02, .04, .08, .8))
        s.glyph('local-disk', x + 7, y + h - 22, 15, ACCENT if THEME.palette()['DARK'] else (*brand.CYAN, 1))  # the badge is always dark
    if ui.running and ui.running['game'].get('path') == game.get('path'):
        s.box(x + 5, y + 5, 64, 21, 10, ACCENT)
        s.text('Playing', x + 12, y + 7, 60, 13, True, ON_ACCENT)
    if ui.shell.blocked(system, game):  # needs an administrator
        s.box(x, y, w, h, 10, (.02, .04, .08, .55))
        s.box(x + w / 2 - 19, y + h / 2 - 19, 38, 38, 19, (.02, .04, .08, .85))
        glyph(s, 'security', x + w / 2 - 10, y + h / 2 - 11, 20, (1, 1, 1, 1))


def hero(s, system, game, top=0, height=520, cover_fallback=True):
    """Full-bleed art behind a page header; falls back to the cover art on the right."""
    mode = THEME['hero'] if THEME else 'full'
    if mode == 'off':
        return
    wide = s.pic(art_of(game, 'fanart', 'screenshots'), True)
    if wide:
        s.image(wide, 300, top, 980, height)
        fill_gradient(s, 0, top, 1280, height, 300, 0, 1150, 0,
                      [(0, BG), (.35, bg(.78)), (1, bg(.55 if mode == 'dim' else .08))])
    elif cover_fallback:
        art = s.pic(art_of(game, 'covers', 'miximages'), True)
        if art:
            s.image(art, 880, top + 70, 330, height - 150, 14, contain=True)
        elif system:
            icon = s.pic(s.ui.consoles.icon(system), False)
            if icon:
                s.c.push_group()
                s.image(icon, 860, top + 90, 340, 260, 20, True)
                s.c.pop_group_to_source()
                s.c.paint_with_alpha(.35)
    fill_gradient(s, 0, top, 1280, height, 0, top + height * .45, 0, top + height, [(0, bg(0)), (1, BG)])
    fill_gradient(s, 0, 0, 1280, 120, 0, 0, 0, 120, [(0, bg(.75)), (1, bg(0))])


def ring(s, x, y, w, h, r):
    """The focus on something other than a button: a bright line with a soft glow."""
    s.box(x - 3, y - 3, w + 6, h + 6, r + 3, (*FOCUS[:3], .22), 8)
    s.box(x - 2, y - 2, w + 4, h + 4, r + 2, FOCUS, 2.5)


def spaced(s, text, x, y, size, gap, col=None, bold=False):
    """Letters set apart, as in the logo. Returns where they end."""
    for letter in text:
        s.text(letter, x, y, 60, size, bold, col)
        x += measure(s, letter, size, bold) + gap
    return x - gap


def top_bar(s, active):
    ui, sh = s.ui, s.ui.shell
    focus = sh.top_on is not None and sh.top_on == ui.overlay
    x = 42 + brand.draw(s.c, brand.WORDMARK, 42, 24, 23, THEME.palette()['DARK'])
    x = spaced(s, 'VAULT', x + 14, 27, 14, 5, MUTED)
    s.box(x + 24, 24, 1.5, 24, 0, (*DIM[:3], .5))
    x += 42
    size, pad = 19, 30
    while x + sum(measure(s, label, size, True) + pad for _, label in TABS) + 4 * (len(TABS) - 1) > 908 and size > 12:
        size, pad = size - .5, max(16, pad - 2)
    for i, (name, label) in enumerate(TABS):
        w = measure(s, label, size, True) + pad
        sel = focus and sh.top == i
        if sel:
            s.box(x, 17, w, 38, 10, FOCUS)
        elif name == active:
            s.box(x + pad / 2 - 2, 54, w - pad + 4, 3.5, 1.7, ACCENT)
        s.text(label, x + pad / 2, 24 + (19 - size) * .67, w, size, True, INK if sel else (WHITE if name == active else MUTED))
        hit(s, x, 14, w, 44, 'top', i)
        x += w + 4
    for j, name in enumerate(TOP_ICONS):
        i = len(TABS) + j
        ix = 926 + j * 52
        sel = focus and sh.top == i
        if sel:
            s.box(ix - 9, 16, 42, 42, 21, FOCUS)
        if name == active and not sel:
            s.box(ix - 1, 54, 26, 3.5, 1.7, ACCENT)
        if name == 'people':
            people_paint.avatar(s, sh.people.me, ix - 3, 22, 30)
        else:
            glyph(s, name, ix, 25, 24, INK if sel else WHITE)
        hit(s, ix - 10, 12, 46, 50, 'top', i)
    busy = any(not j.done for j in ui.transfers.jobs.values()) or (
        ui.card_downloads.job and not ui.card_downloads.job.done)
    if busy:
        s.box(1000, 22, 8, 8, 4, ACCENT)
    s.box(1126, 24, 1.5, 24, 0, (*DIM[:3], .5))
    size = 21
    while size > 14 and measure(s, sh.clock(), size, True) > 106:  # only with enlarged text
        size -= 1
    rtext(s, sh.clock(), 1240, 25 + (21 - size) / 2, size, True, WHITE, maxw=110)


# ----- pages -----
def paint(s):
    ui, sh = s.ui, s.ui.shell
    brand.DEV = sh.developer
    page = ui.overlay
    if page == 'padview':
        paint_padview(s)
        return
    if page in ('signin', 'lock') or sh.signin:
        if sh.signin:
            people_paint.paint_signin(s, page == 'signin')
            return
        page = sh.lock['parent'] if sh.lock else sh.page
    base = page if page in BASE_PAGES else None
    parents = {'quick': sh.quick_parent, 'textentry': sh.entry_parent, 'pick': sh.pick_parent,
               'display-confirm': sh.confirm_parent, 'color': getattr(sh, 'color_parent', None),
               'timeedit': (sh.timeedit or {}).get('parent')}
    if page in parents:
        base = parents[page]
        # a picker opened from the keyboard or another overlay paints over the page underneath
        for _ in range(3):
            if base in parents:
                base = parents[base]
    if base not in BASE_PAGES:
        base = sh.page
    paint_base(s, base, active=page == base)


def paint_top(s):
    """The drawers, and the dialogs that open over them."""
    page = s.ui.overlay
    paint_drawers(s)
    if page not in BASE_PAGES and page not in ('quick', 'center', 'finder', 'guide', 'padview', 'signin'):
        s.hits = []  # a dialog: what lies under it cannot be clicked
    if page == 'textentry':
        paint_keyboard(s)
    elif page == 'pick':
        paint_pick(s)
    elif page == 'lock':
        people_paint.paint_lock(s)
    elif page == 'display-confirm':
        paint_display_confirm(s)
    elif page == 'color':
        paint_color(s)
    elif page == 'timeedit':
        paint_timeedit(s)


def paint_base(s, page=None, active=False):
    page = page or s.ui.shell.page
    if page == 'sysset' and s.ui.shell.mini:
        return paint_mini(s, active)
    {'home': paint_home, 'favorites': paint_favorites, 'collections': paint_collections, 'consoles': paint_consoles, 'library': paint_library, 'details': paint_details, 'sysset': paint_settings,
     'saves': paint_saves}.get(page, paint_home)(s, active)


def cover_size():
    k = COVER_SIZES.get(THEME['cover_size'], 1.0) if THEME else 1.0
    return round(132 * k), round(176 * k)


HERO = (40, 72, 1200)  # Home's carousel with the games of its row: x, y, width
SHELVES_VIEW = 592     # what fits between the top bar and the button bar


def lead_height():
    return 232 + strip_size()[1] + 18


def strip_size():
    """The cards in the carousel."""
    return 174, 80 + round(42 * text_room())


def home_scroll(places, shelf):
    """How far Home moves up so that the row with the focus shows whole, and no row above it is cut in two."""
    end = places[shelf][0] + places[shelf][2]
    if end <= SHELVES_VIEW:
        return 0
    tops = [0 if i == 0 else top - 30 for i, (top, _, _) in enumerate(places[:shelf + 1])]
    return next((t for t in tops if end - t <= SHELVES_VIEW), tops[-1])


def text_room():
    """How much taller text makes what it stands in."""
    return max(1.0, THEME['text_scale']) if THEME else 1.0


def wide_art(s, game, x, y, w, h, r, big=False):
    """Art that fills a wide space. A cover alone is shown whole, in front of itself out of focus."""
    pic = s.pic(art_of(game, 'fanart', 'screenshots'), big)
    if pic:
        s.image(pic, x, y, w, h, r, rise=.22)
        return True
    pic = s.pic(art_of(game, 'covers', 'miximages'), big)
    if pic:
        s.image(pic, x, y, w, h, r)
        s.box(x, y, w, h, r, scrim(.66))
        s.image(pic, x + 8, y + 6, w - 16, h - 12, 4, contain=True)
    return bool(pic)


def home_panel(s, active, y):
    """The carousel: the game that is chosen in its row, large, with the row itself along the bottom."""
    ui, sh = s.ui, s.ui.shell
    x, _, w = HERO
    h = lead_height()
    mode = THEME['hero'] if THEME else 'full'
    title_of, items = sh.shelves()[0]
    _, system, game = sh.lead_item()
    on = active and not sh.shelf and sh.top_on != 'home'
    facts = sh.game_facts(system, game)
    fill_gradient(s, x, y, w, h, x, y, x + w, y, [(0, PANEL), (1, CARD)], 14)
    if mode != 'off':
        art, cover_art = art_of(game, 'fanart', 'screenshots'), art_of(game, 'covers', 'miximages')
        pic = s.pic(art or cover_art, True) or s.pic(art or cover_art, False)  # the small one while the large one loads
        if pic and art:
            s.image(pic, x + 420, y, w - 420, h, 14, rise=.22)
        elif pic:
            s.image(pic, x + 420, y, w - 420, h, 14)
            s.box(x + 420, y, w - 420, h, 14, scrim(.7))
            s.image(pic, x + w - 270, y + 14, 240, 208, 8, contain=True)
        dark = .5 if mode == 'dim' else 0
        fill_gradient(s, x, y, w, h, x + 440, y, x + 960, y, [(0, (*PANEL[:3], 1)), (.35, (*PANEL[:3], .88)), (1, (*PANEL[:3], dark))], 14)
        fill_gradient(s, x, y, w, h, 0, y + 150, 0, y + 250, [(0, (*PANEL[:3], 0)), (1, (*PANEL[:3], .86))], 14)
    tx, ty, room = x + 30, y + 20, 640
    spot = min(sh.cols.get(0, 0), len(items) - 1)
    s.text(SHELF_TITLES.get(title_of, title_of).upper() + (f'   ·   {spot + 1} / {len(items)}' if len(items) > 1 else ''), tx, ty, room, 13, True, ACCENT)
    title, size = ' '.join(game.get('name', '').split()), 36
    while size > 22 and measure(s, title, size, True) > room - 20:
        size -= 2
    s.text(title, tx - 1, ty + 20, room, size, True, lines=1)
    ty += 26 + round(size * 1.32)
    meta = [ui.console_name(system), OFFLINE if facts['state'] == 'offline' else '', game.get('genre'), game.get('year')]
    s.text('   ·   '.join(str(v) for v in meta if v), tx, ty, room, 15, col=WHITE)
    s.text(' '.join(game.get('description', '').split()), tx, ty + 25 * text_room(), 580, 14, col=MUTED, lines=2 if text_room() < 1.12 else 1)
    label, by = 'Open Game', y + 164
    bw = measure(s, label, 17, True) + 40
    s.box(tx, by, bw, 42, 10, ACCENT)
    s.text(label, tx + 20, by + 10, bw, 17, True, ON_ACCENT)
    if on:
        halo(s, BUTTONS['game.open'], tx - 4, by - 4, bw + 8, 50, 13, True)
    hit(s, tx, by, bw, 42, 'hero', 0)
    cw, ch = strip_size()
    step, top = cw + 14, y + 224
    fit = int((w - 40) // step)
    ox = sh.ease('home_x0', max(0, min(spot - fit + 2, len(items) - fit)) * step)
    clip(s, x + 2, top - 8, w - 4, ch + 18)
    for j, (_, console, one) in enumerate(items):
        cx = x + 22 + j * step - ox
        if -step < cx < 1290:
            wide_card(s, console, one, cx, top, cw, ch, j == spot, on)
            hit(s, cx, top, cw, ch, 'shelf', (0, j))
    s.c.restore()
    s.box(x, y, w, h, 14, (*ACCENT[:3], .55), 1.5)


def no_play(s, label, state, x, y, h, size, on, least=0):
    """In place of the bright Play: 'Retry connection' in the colours of the warning, or a dead 'Not available'."""
    back = state not in ('gone', 'missing')  # the share has just come back: not quite ready for a press
    retry = state == 'gone' or back
    w = max(least, measure(s, label, size, True) + (54 + size * 1.2 if retry else 44))
    s.box(x, y, w, h, h * .23, (*RAISED[:3], 1 if retry else .5))
    col = ACCENT if back else WARN if retry else DIM
    if retry:
        glyph(s, 'check' if back else 'refresh', x + 20, y + (h - size * 1.2) / 2, size * 1.2, col)
    s.text(label, x + (30 + size * 1.2 if retry else 22), y + (h - size * 1.3) / 2, w, size, True, WHITE if retry else DIM)
    if on:
        halo(s, BUTTONS['game.play'], x - 4, y - 4, w + 8, h + 8, h * .3, True)
    else:
        s.box(x, y, w, h, h * .23, (*col[:3], .7 if retry else .4), 1.4)
    return w


def games_count(n):
    return f'{n:,} Game' + ('' if n == 1 else 's')


def cannot_start(s, words, x, y, h=36):
    """Beside Play: why the game cannot start now."""
    w = measure(s, words, 15, True) + 54
    s.box(x, y, w, h, h / 2, (*PANEL[:3], .9))
    s.box(x, y, w, h, h / 2, (*WARN[:3], .7), 1.2)
    glyph(s, 'unplugged', x + 14, y + (h - 20) / 2, 20, WARN)
    s.text(words, x + 42, y + (h - 20) / 2, w, 15, True, WARN)


def wide_card(s, system, game, x, y, w, h, selected, focus=True):
    """focus: False when another row has it: the chosen game stays marked, but without the glow."""
    ui = s.ui
    t = text_room()
    art_h = h - round(42 * t)
    s.box(x, y, w, h, 10, SEL if selected else CARD)
    s.c.save()
    s.box(x, y, w, h, 10, None)
    s.c.clip()
    if not wide_art(s, game, x, y, w, art_h, 0):
        icon = s.pic(ui.consoles.icon(system), False)
        if icon:
            s.image(icon, x + 20, y + 8, w - 40, art_h - 16, 0, True)
    s.c.restore()
    s.text(game.get('name', ''), x + 10, y + art_h + 4, w - 20, 14, True)
    s.text(ui.console_name(system), x + 10, y + art_h + 22 * t, w - 20, 12, col=MUTED)
    cover_badges(s, system, game, x, y, w, art_h)
    if selected and focus:
        ring(s, x, y, w, h, 10)
    elif selected:
        s.box(x, y, w, h, 10, (*FOCUS[:3], .6), 2)


def console_tile(s, key, x, y, w, h, selected):
    ui = s.ui
    s.box(x, y, w, h, 10, SEL if selected else CARD)
    icon = s.pic(ui.consoles.icon(key), False)
    if icon:
        s.c.save()
        s.box(x, y, w, h, 10, None)
        s.c.clip()
        s.image(icon, x, y, 72, h, 0, rise=.6)
        s.c.restore()
    left = x + (82 if icon else 14)
    name = ui.console_name(key)
    two = measure(s, name, 14, True) > x + w - left - 8
    s.text(name, left, y + (8 if two else 16), x + w - left - 8, 14, True, lines=2)
    s.text(games_count(len(ui.groups.get(key, {}).get('games', []))), left, y + h - (22 if two else 30) * text_room(), x + w - left - 8, 12, col=MUTED)
    if selected:
        ring(s, x, y, w, h, 10)
    else:
        s.box(x, y, w, h, 10, (*DIM[:3], .35), 1)


def home_layout(rows, lead):
    """[(top, width, height)] of every row's cards, from the top of Home. The carousel, its row and the row below it
    always fit on the screen together, whatever the sizes that are set."""
    out, y = [], 0
    for i, (title, items) in enumerate(rows):
        if lead and not i:
            out.append((0, 1200, lead_height()))
            y = lead_height() + 12
            continue
        kind = items[0][0]
        w, h = (186, round(70 * text_room())) if kind == 'console' else (250, 128) if kind == 'collection' else cover_size()
        if lead and i == 1 and y + 30 + h > SHELVES_VIEW:
            w, h = w * (SHELVES_VIEW - y - 30) / h if kind == 'game' else w, SHELVES_VIEW - y - 30
        out.append((y + 30, w, h))
        y += 30 + h + 14
    return out


def paint_home(s, active=True):
    ui, sh = s.ui, s.ui.shell
    backdrop(s)
    top_bar(s, 'home')
    rows = sh.shelves()
    if not rows:
        if ui.working:
            tall = 92
            brand.draw(s.c, brand.WORDMARK, 640 - brand.width(brand.WORDMARK, tall) / 2, 250, tall, THEME.palette()['DARK'])
            ctext(s, brand.TAGLINE, 640, 378, 20, False, MUTED)
            ctext(s, 'Reading games…', 640, 430, 17, False, MUTED)
        else:
            paint_welcome(s, active)
        return
    lead = sh.has_lead()
    sh.shelf = min(sh.shelf, len(rows) - 1)
    places = home_layout(rows, lead)
    focus_shelf = sh.shelf if active and sh.top_on != 'home' else -1
    oy = sh.ease('home_y', home_scroll(places, sh.shelf))
    clip(s, 0, 64, 1280, 656)
    if lead and oy < lead_height():
        home_panel(s, active, HERO[1] - oy)
    for i, ((title, items), (top, cw, ch)) in enumerate(zip(rows, places)):
        y = HERO[1] + top - oy
        if lead and not i or y + ch < 60 or y > 640:  # a heading alone would only fade into the button bar
            continue
        s.box(42, y - 26, 3.5, 19, 1.7, ACCENT)
        s.text(SHELF_TITLES.get(title, title), 56, y - 28, 600, 18, True, WHITE if i == sh.shelf else MUTED)
        col = min(sh.cols.get(i, 0), len(items) - 1)
        step = cw + 17
        fit = max(1, int(1200 // step))
        ox = sh.ease(f'home_x{i}', max(0, min(col - fit + 2, len(items) - fit)) * step)
        for j, it in enumerate(items):
            x = 42 + j * step - ox
            if x < -step or x > 1290:
                continue
            sel = i == focus_shelf and j == col
            if it[0] == 'console':
                console_tile(s, it[1], x, y, cw, ch, sel)
            elif it[0] == 'collection':
                found = next((c for c in sh.collections() if c[0] == it[1]), None)
                if found:
                    collection_card(s, *found, x, y, cw, ch, sel)
            else:
                cover(s, it[1], it[2], x, y, cw, ch, sel)
            hit(s, x, y, cw, ch, 'shelf', (i, j))
    s.c.restore()
    fill_gradient(s, 0, 660, 1280, 60, 0, 660, 0, 678, [(0, bg(0)), (1, bg(1))])
    if active:
        button_bar(s, *ALL_BUTTONS, *(('shoulder',) if lead and len(rows[0][1]) > 1 else ()), names={'shoulder': 'Next Game'})


def paint_welcome(s, active):
    """Home without a single game."""
    x, y, w = HERO
    fill_gradient(s, x, y, w, 258, x, y, x + w, y, [(0, PANEL), (1, CARD)], 14)
    s.box(x, y, w, 258, 14, (*ACCENT[:3], .55), 1.5)
    s.text('WELCOME TO OMNIX VAULT', x + 30, y + 30, 620, 13, True, ACCENT)
    s.text('No Games', x + 28, y + 50, 900, 38, True)
    s.text('Add a network drive or copy games to this console.', x + 30, y + 112, 800, 15, col=MUTED)
    bw = measure(s, 'Add Network Drive', 17, True) + 40
    s.box(x + 30, y + 190, bw, 44, 10, ACCENT)
    s.text('Add Network Drive', x + 50, y + 201, bw, 17, True, ON_ACCENT)
    if active and s.ui.shell.top_on != 'home':
        halo(s, BUTTONS['game.open'], x + 26, y + 186, bw + 8, 52, 13, True)
    hit(s, x + 30, y + 190, bw, 44, 'hero', 0)
    if active:
        button_bar(s, *ALL_BUTTONS)


def collection_card(s, name, title, words, games, x, y, w, h, on):
    """A group of games: pictures of three of them, its name and how many there are."""
    big = h > 150
    art = h - 62 if big else h - 46
    s.box(x, y, w, h, 14, SEL if on else CARD)
    s.c.save()
    s.box(x, y, w, h, 14, None)
    s.c.clip()
    each = w / max(1, min(3, len(games)))
    for j, (system, game) in enumerate(games[:3]):
        wide_art(s, game, x + j * each, y, each + 1, art, 0)
    if not games:
        glyph(s, 'plus' if name == 'new' else 'library', x + w / 2 - 24, y + art / 2 - 18, 48, MUTED)
    else:
        fill_gradient(s, x, y, w, h, 0, y + art * .45, 0, y + art + 1, [(0, (*CARD[:3], 0)), (1, SEL if on else CARD)])
    s.c.restore()
    if name in s.ui.collections.pinned and s.ui.overlay != 'home':  # it is on Home
        s.box(x + w - 34, y + 10, 24, 24, 12, (.02, .04, .08, .8))
        glyph(s, 'home', x + w - 29, y + 15, 14, (1, 1, 1, 1))
    s.text(title, x + 18, y + art + (1 if big else 0), w - 36, 20 if big else 15, True, lines=1)
    s.text(words, x + 18, y + art + (30 if big else 21), w - 36, 14 if big else 12, col=MUTED)
    if on:
        ring(s, x, y, w, h, 14)
    else:
        s.box(x, y, w, h, 14, (*DIM[:3], .35), 1)


def paint_collections(s, active=True):
    """Groups of games: those people made, then those that keep themselves up to date."""
    ui, sh = s.ui, s.ui.shell
    backdrop(s)
    top_bar(s, 'collections')
    focus = active and sh.top_on != 'collections'
    items = sh.collections()
    cur = min(sh.coll_cursor, len(items) - 1)
    oy = sh.ease('coll_y', max(0, cur // 3 - 2) * 196)
    clip(s, 0, 66, 1280, 654)
    for i, one in enumerate(items):
        x, y = 40 + i % 3 * 405, 80 + i // 3 * 196 - oy
        if -190 < y < 720:
            collection_card(s, *one, x, y, 390, 180, focus and i == cur)
            hit(s, x, y, 390, 180, 'collection', i)
    s.c.restore()
    fill_gradient(s, 0, 660, 1280, 60, 0, 660, 0, 678, [(0, bg(0)), (1, bg(1))])
    if active:
        button_bar(s, *ALL_BUTTONS)


def paint_library(s, active=True):
    ui, sh = s.ui, s.ui.shell
    q = sh.query
    backdrop(s)
    top_bar(s, 'library')
    # console tabs
    consoles = sh.lib_consoles()
    names = ['All Games' if k == ALL else ui.console_name(k) for k in consoles]
    widths = [measure(s, n, 16, True) + 26 for n in names]
    sel = consoles.index(q.console) if q.console in consoles else 0
    left = sum(widths[:sel]) + 8 * sel
    ox = sh.ease('lib_tabs', max(0, left - 500))
    x = 52 - ox
    tabs_focus = sh.lib_focus == 'tabs' and active and sh.top_on != 'library'
    clip(s, 40, 68, 1200, 44)
    for i, (name, w) in enumerate(zip(names, widths)):
        if -200 < x < 1300:
            on = i == sel
            s.box(x, 74, w, 32, 16, (FOCUS if tabs_focus else ACCENT) if on else RAISED)
            s.text(name, x + 13, 80, w, 16, True, (INK if tabs_focus else ON_ACCENT) if on else MUTED)
            hit(s, x, 72, w, 36, 'libtab', consoles[i])
        x += w + 8
    s.c.restore()
    # what the page menu has set
    rows = sh.library_rows()
    if sh.collecting:
        store = ui.collections
        words, col = f"Choose Games · “{store.get(sh.collecting)['name']}”", ACCENT
        many = f'{len(store.keys(sh.collecting)):,} Selected'
    else:
        found = [sh.lib_group, f'“{q.text}”' if q.text else '', SHOW[q.show] if q.show != 'all' and not sh.lib_group else '', q.genre or '']
        words, col = '   ·   '.join(filter(None, found)), WHITE
        many = f'{len(rows):,} Game' + ('' if len(rows) == 1 else 's')
    s.text(words or 'Sort By ' + SORT[q.sort], 56, 118, 940, 16, True, col if words else MUTED)
    rtext(s, many, 1228, 118, 16, True, MUTED)
    # grid
    cols = lib_cols(THEME)
    gap = 18
    cw = (1168 - gap * (cols - 1)) / cols
    ch = cw * 4 / 3
    rowh = ch + 42
    cur = min(sh.lib_cursor, max(0, len(rows) - 1))
    oy = sh.ease('lib_y', max(0, cur // cols - 1) * rowh)
    if sh.lib_cache is not None and sh.anim.get('lib_q') != id(sh.lib_cache):
        sh.anim['lib_q'] = id(sh.lib_cache)
        oy = sh.ease('lib_y', max(0, cur // cols - 1) * rowh, snap=True)
    clip(s, 0, 144, 1280, 576)
    first = int(oy // rowh) * cols
    for i in range(first, min(len(rows), first + cols * 4)):
        system, game = rows[i]
        x = 56 + (i % cols) * (cw + gap)
        y = 156 + (i // cols) * rowh - oy
        on = i == cur and sh.lib_focus == 'grid' and active and sh.top_on != 'library'
        cover(s, system, game, x, y, cw, ch, on)
        if sh.collecting and ui.collections.has(sh.collecting, system, game):
            s.box(x, y, cw, ch, 10, (*ACCENT[:3], .22))
            s.box(x + cw / 2 - 19, y + ch / 2 - 19, 38, 38, 19, ACCENT)
            glyph(s, 'check', x + cw / 2 - 12, y + ch / 2 - 12, 24, ON_ACCENT)
        s.text(game.get('name', ''), x, y + ch + 8, cw, 14, on, WHITE if on else MUTED)
        hit(s, x, y, cw, ch + 30, 'lib', i)
    s.c.restore()
    if not rows:
        s.text('No Results', 56, 260, 800, 30, True)
        s.text('Press Back to clear the filters.' if (q.text or q.genre or q.show != 'all')
               else 'Collections › Options › Choose Games' if q.collection
               else 'Control Center › Library › Scan for Games', 58, 304, 900, 18, col=MUTED)
    if rows and sh.lib_focus == 'grid':
        fill_gradient(s, 0, 626, 1280, 94, 0, 626, 0, 642, [(0, bg(0)), (1, bg(1))])
        full_title(s, *rows[cur])
    else:
        fill_gradient(s, 0, 640, 1280, 80, 0, 640, 0, 676, [(0, bg(0)), (1, bg(1))])
    if active:
        names = {'shoulder': 'Console', **({'accept': 'Choose', 'back': 'Done'} if sh.collecting else {})}
        button_bar(s, *ALL_BUTTONS, 'shoulder', names=names)


def full_title(s, system, game, y=646, left=56, right=1228):
    """One line under the covers for the game in focus: its whole name, its console, which version it is, and whether
    it can start. The name always fits; the year gives way first."""
    sh = s.ui.shell
    state, words = sh.availability(system, game)
    gone = state in ('gone', 'missing')
    end = right - measure(s, words, 15, True)
    s.text(words, end, y + 4, right - end + 8, 15, True, WARN if gone else ACCENT if state == 'offline' else MUTED)
    if gone:
        end -= 28
        glyph(s, 'unplugged', end, y + 4, 20, WARN)
    name = ' '.join(game.get('name', '').split())
    facts = [s.ui.console_name(system), sh.catalog.version(system, game), str(game.get('year') or '')]
    size = 20
    while True:
        more = '   ·   '.join(filter(None, facts))
        wide, rest = measure(s, name, size, True), measure(s, more, 16)
        if left + wide + 20 + rest <= end - 24 or size <= 13:
            break
        if facts[2]:
            facts[2] = ''
        else:
            size -= 1
    s.text(name, left, y + (20 - size) * .6, wide + 12, size, True)
    s.text(more, left + wide + 20, y + 3, max(40, end - 24 - left - wide - 20), 16, col=MUTED)


def paint_details(s, active=True):
    ui, sh = s.ui, s.ui.shell
    if not sh.subject:
        return paint_home(s, active)
    system, game = sh.subject
    game = ui.cards.game(system, game)
    backdrop(s)
    pic = s.pic(art_of(game, 'covers', 'miximages'), False)
    hero(s, system, game, 0, 470, cover_fallback=not pic)
    top_bar(s, sh.details_parent)
    facts = sh.game_facts(system, game)
    if pic:
        s.box(54, 96, 190, 254, 14, CARD)
        s.image(pic, 54, 96, 190, 254, 14, contain=True)
    tx = 274 if pic else 54
    s.text(ui.console_name(system).upper(), tx + 2, 112, 600, 15, True, ACCENT)
    title = game.get('name', '')
    s.text(title, tx, 134, 960 - tx, 44 if len(title) < 32 else 34, True, lines=2)
    s.text('   ·   '.join(x for x in (game.get('genre'), game.get('year'), game.get('developer')) if x),
           tx + 2, 246, 900, 17, col=MUTED)
    x = tx + 2
    for label, value in (('LAST PLAYED', facts['last']), ('PLAY TIME', facts['time']),
                         ('TIMES PLAYED', str(facts['count'])),
                         ('AVAILABILITY', NEEDS if facts['state'] == 'gone' else ' · '.join(filter(None, (facts['where'], facts['size']))))):
        width = max(60, 1230 - x)
        s.text(label, x, 290, width, 12, True, DIM)
        s.text(value, x, 308, width, 17, True)
        x += max(150, measure(s, value, 17, True) + 40)
    buttons = sh.detail_buttons()
    cur = min(sh.detail_button, len(buttons) - 1)
    focus = active and sh.top_on != 'details'
    dead = facts['state'] in ('gone', 'missing')

    def wide(name, label, k):
        size = (22 if name == 'play' else 17) - 5 * k
        if name == 'ways':
            return 52
        return max(200 - 60 * k, measure(s, label, size, True) + 80) if name == 'play' else measure(s, label, size, True) + 40 - 12 * k + 26 * (name == 'favorite')
    anchor = 54
    k = 0  # 0..1: how much closer together the buttons are, until they all fit
    while k < 1 and 54 + sum(wide(*b, k) + 12 for b in buttons) > 1236:
        k += .1
    x = 54
    for i, (name, label) in enumerate(buttons):
        on = i == cur and focus
        size = (22 if name == 'play' else 17) - 5 * k
        if name == 'play' and (dead or label == 'Connected'):
            w = no_play(s, label, facts['state'], x, 392, 60, 22, on, 200)
        elif name == 'play':
            w = wide(name, label, k)
            s.box(x, 392, w, 60, 14, ACCENT)
            glyph(s, 'activity' if label.startswith(('Install', 'Uninstall')) else 'play', x + 22, 410, 24, ON_ACCENT)
            anchor = x
            s.text(label, x + 56, 407 + 3 * k, w - 60, size, True, ON_ACCENT)
            if on:
                halo(s, BUTTONS['game.play'], x - 4, 388, w + 8, 68, 17, True)
            else:
                halo(s, BUTTONS['game.play'], x, 392, w, 60, 14, False)
        elif name == 'ways':  # part of the button before it
            x -= 8
            w, here = 52, on or sh.ways_at is not None
            s.box(x, 392, w, 60, 14, FOCUS if here else (*ACCENT[:3], .8))
            glyph(s, 'settings', x + 14, 410, 24, INK if here else ON_ACCENT)
            halo(s, BUTTONS['game.ways'], x, 392, w, 60, 14, on and sh.ways_at is None)
        else:
            icon = name == 'favorite'
            w = wide(name, label, k)
            s.box(x, 398, w, 48, 12, FOCUS if on else RAISED)
            halo(s, BUTTONS['game.' + name], x, 398, w, 48, 12, on)
            if icon:
                s.glyph('star', x + 16, 412, 20, GOLD if ui.favorites.has(system, game) else (INK if on else MUTED))
            s.text(label, x + (46 if icon else 20) - 6 * k, 410 + 3 * k, w, size, True, INK if on else WHITE)
        hit(s, x, 390, w, 64, 'detail', i)
        x += w + 12
    if facts['state'] in ('gone', 'missing'):
        cannot_start(s, facts['where'], x + 4, 404)
    job = ui.transfers.active(facts['key'])
    last = ui.transfers.jobs.get(facts['key'])
    status = job.label() if job else (last.error if last and last.error else '')
    if status:
        s.text(status, 56, 466, 1100, 16, True, ACCENT if job else (1, .55, .45, 1))
    desc = ' '.join(game.get('description', '').split())
    s.text('ABOUT', 56, 500, 300, 13, True, DIM)
    s.text(desc or 'No Description', 56, 522, 720, 17,
           col=MUTED, lines=6)
    s.box(820, 496, 404, 160, 14, (*CARD[:3], .92))
    d, backend = ui.definitions.get(system), game.get('backend', '')
    info = [('Emulator', d.emulator if d and d.backend == backend else backend.replace('retrodeck-core-', '') or 'Built In'),
            ('Publisher', game.get('publisher', '')), ('Players', str(game.get('players') or '')),
            ('ESRB', sh.ratings.label(facts['key']) if sh.ratings.of(facts['key']) else ''), ('Rating', str(game.get('rating') or ''))]
    y = 512
    for label, value in [r for r in info if r[1]][:5]:
        s.text(label, 840, y, 120, 15, col=DIM)
        s.text(value, 960, y, 250, 15, True)
        y += 28
    ways = sh.other_ways() if sh.ways_at is not None else ()
    if ways:
        ways_menu(s, ways, anchor)
    if active:
        button_bar(s, 'accept', 'back', 'view', 'more', 'guide')


def ways_menu(s, ways, x):
    """The menu that hangs under Install."""
    sh = s.ui.shell
    w = max(measure(s, MODES[m][0], 17, True) for m in ways) + 76
    s.box(x, 460, w, 12 + 52 * len(ways), 14, (*PANEL[:3], 1))
    s.box(x, 460, w, 12 + 52 * len(ways), 14, (*ACCENT[:3], .55), 1.5)
    for i, mode in enumerate(ways):
        y, on = 466 + 52 * i, i == sh.ways_at
        if on:
            s.box(x + 6, y, w - 12, 48, 10, FOCUS)
        halo(s, BUTTONS['game.' + mode], x + 6, y, w - 12, 48, 10, on)
        glyph(s, 'play', x + 20, y + 14, 20, INK if on else WHITE)
        s.text(MODES[mode][0], x + 52, y + 13, w - 60, 17, True, INK if on else WHITE)
        hit(s, x + 6, y, w - 12, 48, 'way', i)


def step_mark(s, how, x, y):
    """One step of something that takes a while: a turning ring, a tick, a cross, or a ring that waits."""
    c = s.c
    c.set_line_width(2.6)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.new_path()
    if how == 'done':
        s.box(x - 11, y - 11, 22, 22, 11, ACCENT)
        glyph(s, 'check', x - 8, y - 8, 16, ON_ACCENT)
    elif how == 'failed':
        c.set_source_rgba(1, .5, .45, 1)
        for d in (-1, 1):
            c.move_to(x - 6, y - 6 * d)
            c.line_to(x + 6, y + 6 * d)
        c.stroke()
    else:
        c.arc(x, y, 9, 0, 2 * math.pi)
        c.set_source_rgba(*MUTED[:3], .35)
        c.stroke()
        if how == 'work':
            turn = GLib.get_monotonic_time() / 1e6 * 5
            c.arc(x, y, 9, turn, turn + 1.8)
            c.set_source_rgba(*ACCENT[:3], 1)
            c.stroke()


def row_height(r):
    if r.get('card'):
        return 132
    if r['kind'] == 'profiles':
        return 88
    if r['kind'] == 'tiles':
        return 190
    if r['kind'] == 'header':
        return 40
    if r['kind'] == 'info' and not r['value'] and len(r['label']) > 60:
        return 70 if not r.get('note') else 46 + 22 * math.ceil(len(r['label']) / 88)
    return 62


def paint_settings(s, active=True):
    ui, sh = s.ui, s.ui.shell
    backdrop(s)
    top_bar(s, 'sysset')
    focus_here = active and sh.top_on != 'sysset'
    if group_of(CATEGORIES[sh.cat][0]) >= len(sh.groups):  # Developer Mode went off
        sh.open_overview()
    control_paint.C.place(sh.folded)
    left, wide = control_paint.C.X, control_paint.C.WIDE
    beside = control_paint.rail(s, focus_here)
    names = {'shoulder': 'Section', 'move': 'Expand' if sh.folded else 'Collapse'}
    if sh.overview:
        control_paint.overview(s, focus_here)
        if beside:
            control_paint.rail_name(s, beside)
        if active:
            button_bar(s, *[b for b in ALL_BUTTONS if b != 'view'], 'shoulder', *(('move', 'sideways') if sh.folds() else ()), names=names)
        return
    s.box(left, 78, wide, 596, 18, (*PANEL[:3], .9))
    if sh.stack:
        crumbs = [CATEGORIES[sh.cat][1]] + [page['title'] for page in sh.stack[:-1]]
        s.text('  ›  '.join(crumbs), left + 34, 90, wide - 70, 13, True, MUTED)
        s.text(sh.stack[-1]['title'], left + 32, 108, wide - 70, 24, True)
    else:
        s.text(CATEGORIES[sh.cat][1], left + 32, 98, wide - 70, 26, True)
    rows = sh.settings_rows()
    sh.find_row(rows)
    if rows:  # a row can go away under the cursor, like Cancel when a download ends
        sh.set_row = min(sh.set_row, len(rows) - 1)
        if rows[sh.set_row]['kind'] == 'header' and (real := [i for i, r in enumerate(rows) if r['kind'] != 'header']):
            sh.set_row = min(real, key=lambda i: abs(i - sh.set_row))
    cur = sh.set_row if sh.set_focus == 'rows' and focus_here else -1
    live = None if sh.stack else control_paint.TOPS.get(CATEGORIES[sh.cat][0])
    page = sh.stack[-1] if sh.stack else {'paint': 'top', 'height': control_paint.TALL} if live else {}
    top = page.get('height', 0)
    if page.get('paint') == 'hub':
        paint_hub(s, left + 12, 142, wide - 24, top - 10)
    elif page.get('paint') == 'console':
        paint_console(s, page['console'], left + 12, 142, wide - 24, top - 10)
    elif live:
        live(s, left + 32, 142, wide - 56, top - 10)
    elif page.get('paint') == 'update':
        control_paint.update_page(s, page.get('update'), left + 32, 142, wide - 56, top - 10)
    elif page.get('paint') == 'about':
        paint_about(s, left + 12, 142, wide - 24, top - 10)
    elif page.get('paint') == 'person' and (person := sh.people.get(page['person'])):
        people_paint.paint_person(s, person, left + 12, 142, wide - 24, top - 10)
    elif page.get('paint') == 'pair':
        paint_pair(s, left + 12, 142, wide - 24, top - 10)
    elif page.get('paint') == 'sensitivity':
        paint_sensitivity(s, page['key'], left + 12, 142, wide - 24, top - 10)
    elif page.get('paint') == 'calibrate':
        paint_calibrate(s, left + 12, 142, wide - 24, top - 10)
    elif page.get('paint') == 'pair-switch':
        paint_pair_switch(s, left + 12, 142, wide - 24, top - 10)
    view = 500 - top
    tall = [(0 if i + 1 < len(rows) and rows[i + 1].get('big') else control_paint.BIG) if r.get('big') else row_height(r) for i, r in enumerate(rows)]
    focus_y = sum(tall[:max(0, cur)])
    total = sum(tall)
    oy = sh.ease('set_y', max(0, min(focus_y - view * .45, total - view)))
    clip(s, left, 142 + top, wide, 528 - top)
    y, at = 150 + top - oy, (150 + top, 62)
    for i, r in enumerate(rows):
        h = row_height(r)
        if r.get('big'):  # side by side: only the last one of them takes up height
            side = [j for j, x in enumerate(rows) if x.get('big')]
            each = (wide - 56 - 12 * (len(side) - 1)) / len(side)
            control_paint.big_button(s, r, left + 32 + side.index(i) * (each + 12), y + 6, each, control_paint.BIG - 22, i == cur, ('setrow', i))
            y += control_paint.BIG if i == side[-1] else 0
            continue
        if -h < y < 720 and r.get('card'):
            control_paint.update_card(s, r, left + 20, y, wide - 40, h, i == cur, ('setrow', i))
        elif -h < y < 720:
            paint_row(s, r, left + 20, y, wide - 40, h, i == cur, ('setrow', i), adjusting=sh.set_adjust and i == cur)
        if i == cur:
            at = (y, h)
        y += h
    s.c.restore()
    if active and (t := sh.tip_open()):
        control_paint.tip(s, t, left + 118 + (wide - 890) / 2, 700, at)
    if total > 520 - top:  # scroll indicator
        track = 500 - top
        size = max(40, track * track / total)
        pos = (track - size) * min(1, oy / max(1, total - track))
        s.box(1232, 156 + top + pos, 4, size, 2, (*MUTED[:3], .5))
    if beside:
        control_paint.rail_name(s, beside)
    if active:
        cs = ui.console_settings
        if sh.live() == 'mapping' and (cs.capture or cs.testing):
            button_bar(s, 'back')
        elif sh.set_adjust:
            button_bar(s, 'accept', 'back', 'move', 'sideways', *test_sides(s))
        else:
            button_bar(s, *[b for b in ALL_BUTTONS if b != 'view' or sh.focused_button()], *(('help',) if sh.tooltip() else ()),
                       *(('shoulder',) if sh.sections() else ()), *(('move', *test_sides(s)) if sh.live() == 'test' else ()),
                       names={'shoulder': 'Section'})


def test_sides(s):
    """On the Sensitivity page of a controller without a D-pad its shoulder buttons move the menu: the stick is being tested."""
    from gamepad import has_dpad
    return ('sides',) if s.ui.shell.live() == 'test' and not has_dpad(s.ui.profile, s.ui.active_pad) else ()


def paint_row(s, r, x, y, w, h, on, target, adjusting=False):
    kind = r['kind']
    if kind == 'profiles':
        each = (w - 24 - 3 * 12) / 4
        for i, name in enumerate(PROFILE_NAMES):
            px = x + 12 + i * (each + 12)
            profile_button(s, name, px, y + 8, each, h - 20, on and s.ui.shell.profile_col == i)
            hit(s, px, y + 8, each, h - 20, 'prof', i)
        return
    if kind == 'tiles':
        each = (w - 24 - 3 * 12) / 4
        for i, it in enumerate(r['tiles']):
            px, col = x + 12 + i * (each + 12), min(s.ui.shell.tile_col, len(r['tiles']) - 1)
            s.box(px, y + 6, each, 146, 12, (.46, .50, .58, 1))  # both black and white logos can be seen on this
            pic = s.pic(it['path'], False)
            if pic:
                s.image(pic, px + 8, y + 12, each - 16, 134, 6, contain=True)
            s.text(it['label'], px + 4, y + 158, each - 8, 13, col=WHITE if on and i == col else MUTED, lines=1)
            if on and i == col:
                halo(s, s.ui.shell.row_button(r), px, y + 6, each, 146, 12, True)
            hit(s, px, y + 6, each, 170, 'settile', (target[1], i))
        return
    if kind == 'header':
        s.text(r['label'] if r['label'].startswith('/') else r['label'].upper(), x + 12, y + 16,
               w - 200 if r['value'] else w - 24, 13, True, DIM)
        if r['value']:
            rtext(s, r['value'], x + w - 16, y + 15, 14, False, MUTED)
        return
    guard = s.ui.shell.guard
    button = s.ui.shell.row_button(r) if kind not in ('info', 'meter') else None
    if on:
        s.box(x, y + 2, w, h - 6, 11, SEL)
        if button and not adjusting:
            halo(s, button, x, y + 2, w, h - 6, 11, True)
        else:
            s.box(x, y + 2, w, h - 6, 11, ACCENT if adjusting else FOCUS, 2)
    if kind == 'info':
        long = not r['value'] and len(r['label']) > 60 and not r.get('note')
        if r.get('note'):  # as many lines as it takes
            s.text(r['label'], x + 16, y + 17, w - 36, 16, col=WHITE, lines=6)
            return hit(s, x, y, w, h - 4, *target)
        if r.get('step'):
            step_mark(s, r['step'], x + 27, y + 30)
            wide = not r['value'] and len(r['label']) > 50
            s.text(r['label'], x + 52, y + (10 if wide else 17), 380 if r['value'] else w - 70, 15 if wide else 18, r['step'] == 'work',
                   MUTED if r['step'] == 'wait' else WHITE, lines=2 if wide else 1)
            rtext(s, r['value'], x + w - 18, y + 19, 16, False, (1, .5, .45, 1) if r['step'] == 'failed' else MUTED)
            return
        s.text(r['label'], x + 16, y + (12 if long else 18), w - 32 if long or r.get('note') else 380, 15 if long else 17,
               col=MUTED if long else WHITE, lines=2 if long else 1)
        if r['detail'] or r['facts']:
            glyph(s, 'info', x + 26 + min(380, measure(s, r['label'], 17)), y + 21, 17, ACCENT if on else DIM)
        if r['value']:
            if '«' in r['value']:  # with buttons in it
                key_words(s, r['value'], x + w - 18 - key_words_width(s, r['value'], 16), y + 19, 16, False, MUTED)
            else:
                rtext(s, r['value'], x + w - 18, y + 19, 16, False, MUTED, maxw=max(110, w - 400))
        hit(s, x, y, w, h - 4, *target)
        return
    right = x + w - 18
    label_w = w * .46
    if kind == 'action':  # a short name leaves more room for what stands at the right
        label_w = min(label_w, measure(s, r['label'], 18, True) + 24)
    lx = x + 16
    if r.get('mark') is not None:  # can be selected, to act on several at once
        s.box(lx, y + 19, 22, 22, 6, ACCENT if r['mark'] else (*MUTED[:3], .6), 0 if r['mark'] else 2)
        if r['mark']:
            glyph(s, 'check', lx + 3, y + 22, 16, ON_ACCENT)
        lx += 36
    if r.get('person'):
        people_paint.avatar(s, r['person'], lx, y + 11, 34)
        lx += 48
    if r.get('dot'):  # the colour of a security level
        s.box(lx, y + 20, 20, 20, 10, (*r['dot'], 1))
        lx += 32
    if r.get('step'):
        step_mark(s, r['step'], lx + 11, y + 30)
        lx += 36
    s.text(r['label'], lx, y + 17, label_w, 18, True)
    if r['detail'] or r['facts']:  # Y shows what they say
        glyph(s, 'info', lx + min(label_w, measure(s, r['label'], 18, True)) + 10, y + 21, 17, ACCENT if on else DIM)
    if kind == 'toggle':
        on_ = bool(r['on'])
        s.box(right - 52, y + 15, 52, 28, 14, ACCENT if on_ else (*DIM[:3], .55))
        s.box(right - (26 if on_ else 50), y + 17, 24, 24, 12, (1, 1, 1, 1))
        halo(s, button, right - 55, y + 12, 58, 34, 17, False)
        right -= 66
        if r['value'] and r['value'] not in ('On', 'Off'):
            rtext(s, r['value'], right, y + 19, 16, False, MUTED, maxw=max(110, w - label_w - 100))
    elif kind == 'choice':  # one of several: a filled dot marks the one in use
        s.box(right - 26, y + 16, 26, 26, 13, ACCENT if r['on'] else (*MUTED[:3], .6), 0 if r['on'] else 2)
        if r['on']:
            s.box(right - 18, y + 24, 10, 10, 5, ON_ACCENT)
        halo(s, button, right - 30, y + 12, 34, 34, 17, False)
    elif kind == 'slider':
        value_w = 70
        bar_x = x + 16 + label_w + 20
        bar_w = max(60, right - value_w - bar_x - 26)
        value = r['on'] or 0
        frac = min(value, 100) / 100
        s.box(bar_x, y + 24, bar_w, 10, 5, (*DIM[:3], .45))
        s.box(bar_x, y + 24, max(10, bar_w * frac), 10, 5, ACCENT)
        s.box(bar_x + bar_w * frac - 11, y + 18, 22, 22, 11, (1, 1, 1, 1))
        halo(s, button, bar_x + bar_w * frac - 14, y + 15, 28, 28, 14, False)
        if adjusting:
            if frac > 0:
                s.text('‹', bar_x - 18, y + 15, 16, 20, True, ACCENT)
            if frac < 1:
                s.text('›', bar_x + bar_w + 4, y + 15, 16, 20, True, ACCENT)
        rtext(s, r['value'], right, y + 19, 16, True, WHITE, maxw=value_w)
    elif kind == 'cycle':
        text = r['value']
        if r.get('tag'):
            import padart
            import padps
            if r.get('switch'):
                import padnx
                padnx.mini(s.c, right - 30, y + 18, 30, r['tag'], False, r['switch'])
            else:
                (padps if r.get('ps5') else padart).mini(s.c, right - 30, y + 18, 30, r['tag'])
            s.c.new_path()
            right -= 44
        if adjusting:
            tw = measure(s, text, 16, True) + 64
            s.box(right - tw + 8, y + 12, tw, 34, 17, ACCENT)
            rtext(s, '‹   ' + text + '   ›', right - 8, y + 19, 16, True, ON_ACCENT, maxw=w - label_w - 40)
        else:
            rtext(s, text, right - 10, y + 19, 16, True, WHITE if on else MUTED, maxw=w - label_w - 60)
            tw = min(measure(s, text, 16, True), w - label_w - 60) + 28
            halo(s, button, right - tw + 4, y + 12, tw, 34, 17, False)
    elif kind == 'meter':
        frac = max(0, min(1, r['on'] or 0))
        bar_x = x + 16 + label_w + 20
        bar_w = right - bar_x
        s.box(bar_x, y + 38, bar_w, 8, 4, (*DIM[:3], .45))
        s.box(bar_x, y + 38, max(8, bar_w * frac), 8, 4, ACCENT if frac < .9 or s.ui.shell.firmware_busy else (1, .45, .4, 1))
        rtext(s, r['value'], right, y + 12, 15, False, MUTED, maxw=bar_w)
    elif kind == 'swatch':
        col = r['on'] or (1, 1, 1)
        s.box(right - 74, y + 13, 50, 32, 9, (*col[:3], 1))
        s.box(right - 74, y + 13, 50, 32, 9, (*MUTED[:3], .6), 1.5)
        rtext(s, '›', right, y + 17, 20, True, MUTED)
    elif kind == 'network':
        bars = 1 + min(3, (r['on'] or 0) // 25)
        for b in range(4):
            s.box(right - 40 + b * 9, y + 38 - b * 6, 6, 6 + b * 6, 1.5, WHITE if b < bars else (*DIM[:3], .5))
        rtext(s, r['value'], right - 56, y + 19, 15, False, MUTED)
    elif r['do'] or r['hold'] != 'normal':  # acts right here: a button, not an arrow
        verb = r['do'] or r['label']
        holding = on and guard.seconds(button) >= 1
        icon = 34 if holding else 0
        bw = max(76, measure(s, verb, 15, True) + 32 + icon)
        bx = right - bw
        s.box(bx, y + 11, bw, 34, 17, FOCUS if on and not holding else (*WHITE[:3], .13))
        s.text(verb, bx + (bw - icon - measure(s, verb, 15, True)) / 2, y + 18, bw, 15, True,
               INK if on and not holding else WHITE)
        halo(s, button, bx, y + 11, bw, 34, 17, False)
        if holding:
            key_glyphs(s, PROFILES[s.ui.profile]['accept'], right - 36, y + 14, 28, hold_progress(s) or 0,
                       ring=guard.chaser(guard.level(button)))
        if r['value']:
            rtext(s, r['value'], bx - 14, y + 19, 16, False, MUTED, maxw=max(110, w - label_w - bw - 54))
    elif r['act']:
        if r['value']:
            rtext(s, r['value'] + '   ›', right, y + 19, 16, False, MUTED, maxw=max(110, w - label_w - 40))
        else:
            rtext(s, '›', right, y + 17, 20, True, MUTED)
    else:
        rtext(s, r['value'], right, y + 19, 16, False, MUTED, maxw=max(110, w - label_w - 40))
    if on:
        held(s, x, y + 2, w, h - 6, 11)
    hit(s, x, y, w, h - 4, *target)


# ----- the Quick Menu: control-centre tiles -----
def tile_box(s, x, y, w, h, on=False, lit=False, adjusting=False, radius=22, button=None):
    base = (*WHITE[:3], .10) if not lit else (*ACCENT[:3], 1)
    s.box(x, y, w, h, radius, base)
    if button and not adjusting:
        halo(s, button, x, y, w, h, radius, on)
    elif on:
        s.box(x - 3, y - 3, w + 6, h + 6, radius + 3, ACCENT if adjusting else FOCUS, 3)


def paint_drawers(s):
    """Apps (left) and the Quick Menu (right), each as far out as Shell.step_drawers has pulled it."""
    ui, sh = s.ui, s.ui.shell
    if ui.overlay == 'padview':
        return
    out = {name: state[0] for name, state in sh.drawers.items() if state[0] > 0}
    if not out:
        return
    dim(s, min(1, max(x * (.32 if name == 'guide' else .5) for name, x in out.items())))  # the Guide leaves more of the game to see
    live = {'quick': ('quick',), 'center': ('center',), 'finder': ('center', 'keys'), 'guide': ('guide',)}.get(ui.overlay, ())
    under, over = s.hits, []
    for name, x in out.items():
        s.hits = []
        # whole device pixels, so that text stays crisp while it moves
        shift = round((1 - x) * {'keys': 480, 'guide': 540}.get(name, 450) * s.scale) / s.scale
        s.live_hints = name in live and ui.overlay != 'pick'
        s.c.save()
        s.c.translate(*{'quick': (shift, 0), 'guide': (shift, 0), 'center': (-shift, 0), 'keys': (0, shift)}[name])
        {'quick': lambda: paint_quick(s, active=ui.overlay != 'pick'), 'center': lambda: paint_menu(s),
         'keys': lambda: paint_finder_keys(s), 'guide': lambda: paint_guide(s)}[name]()
        s.c.restore()
        if name in live:  # the others are on their way back in
            over = s.hits + over  # the first match wins, so the last painted goes first
    s.live_hints = True
    s.hits = over if live else under


def paint_guide(s):
    import guide_paint
    guide_paint.paint(s, active=s.ui.overlay != 'pick')


def now_playing(s, x, y):
    game = s.ui.running['game']
    full = 4 * QU + 3 * QG
    s.box(x, y, full, 86, 22, (*WHITE[:3], .10))
    pic = s.pic(art_of(game, 'covers', 'miximages'), False)
    if pic:
        s.image(pic, x + 14, y + 10, 50, 66, 8, contain=True)
    else:
        s.box(x + 14, y + 10, 50, 66, 8, CARD)
    on = s.ui.shell.quick_item == 'resume' and s.ui.overlay == 'quick'
    s.text('Resume Game' if on else 'NOW PLAYING', x + 82, y + (11 if on else 14), 200, 14 if on else 11, True, ACCENT)
    s.text(game.get('name', ''), x + 82, y + 32, full - 220, 16, True, lines=2)


def round_button(s, icon, x, y, w, h, on):
    s.box(x, y, w, h, h / 2, FOCUS if on else (*WHITE[:3], .16))
    glyph(s, icon, x + 14, y + 14, 24, INK if on else WHITE)
    halo(s, s.ui.shell.quick_button(icon), x, y, w, h, h / 2, on)


def profile_button(s, name, x, y, w, h, on):
    """One of the four performance profiles. The one in use has the check mark, the one in focus the bright ring."""
    used = s.ui.shell.profiles.current == name
    s.box(x, y, w, h, 14, (*WHITE[:3], .22 if on else .10))
    if h >= 60:
        glyph(s, PROFILE_ICONS[name], x + (w - 24) / 2, y + h / 2 - 24, 24)
        ctext(s, PROFILE_NAMES[name], x + w / 2, y + h / 2 + 6, 14, True)
    else:
        ctext(s, PROFILE_NAMES[name], x + w / 2, y + h / 2 - 6, 14, True)
    if used:
        d = 19 if h >= 60 else 14
        s.box(x + w - d - 5, y + (6 if h >= 60 else 4), d, d, d / 2, ACCENT)
        glyph(s, 'check', x + w - d - 5 + d * .18, y + (6 if h >= 60 else 4) + d * .18, d * .64, ON_ACCENT)
    halo(s, s.ui.shell.quick_button('p-' + name), x, y, w, h, 14, on)
    if on:
        held(s, x, y, w, h, 14)


def profile_effects(s, name, x, y, w, h):
    """Under the four profiles: what the one in focus changes, or, with the focus elsewhere, what the one in use does."""
    used = s.ui.shell.profiles.current == name
    facts = s.ui.shell.profiles.effects(name)
    first = x + 14 + max(measure(s, label, 13, True) for label, *_ in facts)
    for i, (label, now, new) in enumerate(facts):
        yy, at = y + i * h / 2, first
        s.text(label, x + 4, yy, 120, 13, True, MUTED)
        if now != new and at + measure(s, now + '  →  ' + new, 13, True) < x + w:
            s.text(now + '  →  ', at, yy, w, 13, False, MUTED)
            at += measure(s, now + '  →  ', 13)
        s.text(new, at, yy, x + w - at, 13, True, ACCENT if now != new else WHITE)
    if used:
        rtext(s, 'In Use', x + w - 4, y, 13, True, MUTED)


APP_LOOKS = {  # name: (icon, label, top and bottom of the gradient)
    'home': ('home', 'Home', (1, .56, .50), (.92, .20, .36)),
    'library': ('library', 'Library', (.76, .52, 1), (.42, .20, .88)),
    'favorites': ('favorites', 'Favorites', (1, .84, .32), (.98, .55, .06)),
    'activity': ('activity', 'Downloads', (.48, .90, .50), (.10, .65, .32)),
    'steam': ('steam', 'Steam', (.18, .42, .66), (.05, .09, .18)),
    'desktop': ('desktop', 'Desktop', (.36, .78, 1), (.08, .36, .90)),
    'sysset': ('settings', 'Control Center', (.70, .72, .76), (.34, .36, .41))}


def app_icon(s, name, x, y, w, h, on, moving=False, badge=0):
    """A Mac-style app icon: a rounded square with a soft gradient and the name underneath. moving: all icons can
    be rearranged and wiggle; the one under the cursor is lifted."""
    icon, label, top, bottom = APP_LOOKS[name]
    c = s.c
    if on:
        s.box(x, y, w, h, 22, (*WHITE[:3], .10))
        if moving:
            s.box(x, y, w, h, 22, ACCENT, 3)
        else:
            halo(s, s.ui.shell.menu_button(name), x, y, w, h, 22, True)
        held(s, x, y, w, h, 22)
    size = 78
    ix, iy = x + (w - size) / 2, y + 12
    c.save()
    if moving:
        turn = 0
        if not THEME or THEME['animations']:
            turn = math.radians(2) * math.sin(GLib.get_monotonic_time() / 1e6 * 16 + sum(map(ord, name)))
        grow = 1.08 if on else .94
        c.translate(ix + size / 2, iy + size / 2)
        c.rotate(turn)
        c.scale(grow, grow)
        c.translate(-ix - size / 2, -iy - size / 2)
    s.box(ix, iy + 2, size, size, 19, (0, 0, 0, .28))
    s.box(ix, iy, size, size, 19, None)
    shade = cairo.LinearGradient(0, iy, 0, iy + size)
    shade.add_color_stop_rgba(0, *top, 1)
    shade.add_color_stop_rgba(1, *bottom, 1)
    c.set_source(shade)
    c.fill_preserve()
    c.set_source_rgba(1, 1, 1, .22)  # the thin light edge
    c.set_line_width(1.2)
    c.stroke()
    if not on:
        halo(s, s.ui.shell.menu_button(name), ix - 2.5, iy - 2.5, size + 5, size + 5, 21, False)
    glyph(s, icon, ix + 18, iy + 18, size - 36, (1, 1, 1, 1))
    if badge:
        s.box(ix + size - 18, iy - 7, 26, 26, 13, (.95, .23, .21, 1))
        ctext(s, str(min(badge, 99)), ix + size - 5, iy - 2, 13, True, (1, 1, 1, 1))
    c.restore()
    ctext(s, label, x + w / 2, y + h - 27, 14, True)


def power_button(s, name, x, y, w, h, on):
    icon, label, col = {'switch': ('people', 'Switch User', (.13, .68, .72, 1)), 'sleep': ('moon', 'Sleep', (.48, .46, .95, 1)), 'restart': ('refresh', 'Restart', (.98, .62, .16, 1)),
                        'shutdown': ('power', 'Shut Down', (.95, .31, .30, 1))}[name]
    tile_box(s, x, y, w, h, on, button=s.ui.shell.menu_button(name))
    s.box(x + (w - 42) / 2, y + 10, 42, 42, 21, col)
    glyph(s, icon, x + (w - 22) / 2, y + 20, 22, (1, 1, 1, 1))
    size = 14
    while size > 10 and max(measure(s, i, size, True) for i in ('Switch User', 'Shut Down')) > w - 8:  # only with enlarged text
        size -= 1
    ctext(s, label, x + w / 2, y + 60, size, True)
    if on:
        held(s, x, y, w, h, 22)


def wide_tile(s, icon, label, detail, x, y, w, h, on):
    tile_box(s, x, y, w, h, on, button=s.ui.shell.quick_button('output'))
    glyph(s, icon, x + 18, y + (h - 24) / 2, 24)
    y += (h - 58) / 2
    s.text(label, x + 56, y + 9, w - 90, 12, True, MUTED)
    s.text(detail, x + 56, y + 27, w - 90, 16, True)
    rtext(s, '›', x + w - 18, y + 16, 22, True, MUTED)


def paint_quick(s, active=True):
    ui, sh = s.ui, s.ui.shell
    sys = sh.sys
    panel_x = QX - 20
    s.box(panel_x, 10, 1270 - panel_x, 700, 28, PANEL)
    hit(s, 0, 0, panel_x - 8, 720, 'outside')
    now = GLib.DateTime.new_now_local()
    middle = (panel_x + 1270) / 2
    ctext(s, now.format('%A, %B %-d'), middle, 24, 15, True, MUTED)
    ctext(s, sh.clock(), middle, 42, 44, True)
    if time_due(sh):
        sh.perf_at = GLib.get_monotonic_time()
        sys.perf = sys.sample_perf()
    items = sh.quick_focus() if active else sh.quick_items()
    focus = sh.quick_item if active else None
    a = sys.audio
    level = sys.prefs.get('overlay', 0)
    labels = {'wifi': ('Wi-Fi', sys.network['wifi_on'] and bool(sys.network['wifi_device']),
                       'No Adapter' if not sys.network['wifi_device'] else ('On' if sys.network['wifi_on'] else 'Off')),
              'bluetooth': ('Bluetooth', bool(sys.bluetooth['present'] and sys.bluetooth['powered']),
                            'No Adapter' if sys.bluetooth['present'] is False else
                            ('On' if sys.bluetooth['powered'] else 'Off')),
              'mute': ('Mute', bool(a['muted']), 'On' if a['muted'] else 'Off'),
              'overlay': ('Overlay', level > 0, sh_overlay_label(level))}
    groups_drawn = False
    for name, kind, x, y, w, h in sh.quick_items():
        on = name == focus
        adjusting = on and sh.quick_adjust
        if kind == 'toggle':
            if not groups_drawn:  # the 2 × 2 connectivity module
                s.box(QX, y - QG, 2 * QU + QG, 2 * QU + QG, 22, (*WHITE[:3], .08))
                groups_drawn = True
            label, lit, state = labels[name]
            s.box(x + (w - 46) / 2, y + 8, 46, 46, 23, ACCENT if lit else (*WHITE[:3], .14))
            glyph(s, {'wifi': 'wifi', 'bluetooth': 'bluetooth', 'mute': 'mute', 'overlay': 'overlay'}[name],
                  x + (w - 24) / 2, y + 19, 24, ON_ACCENT if lit else WHITE)
            tw = measure(s, label, 12, True)
            s.text(label, x + (w - tw) / 2, y + 58, w, 12, True)
            halo(s, sh.quick_button(name), x + (0 if on else (w - 52) / 2), y if on else y + 5, w if on else 52, h if on else 52,
                 16 if on else 26, on)
            if on:
                held(s, x, y, w, h, 16)
        elif kind == 'vslider':
            if name == 'volume':
                vol = a['volume'] or 0
                frac = min(vol, 100) / 100
                text = '—' if a['volume'] is None else f'{vol}%'
                icon = 'mute' if a['muted'] else 'sound'
            else:
                from system_settings import FPS_LIMITS
                fps = sys.prefs.get('fps', 0)
                i = FPS_LIMITS.index(fps) if fps in FPS_LIMITS else 0
                frac = i / (len(FPS_LIMITS) - 1) if fps else 0
                text = sys.fps_label()
                icon = 'fps'
            s.box(x, y, w, h, 26, (*WHITE[:3], .12))
            if frac > 0:
                fh = max(26 * 2, h * frac) if frac > .02 else 0
                s.c.save()
                s.box(x, y, w, h, 26, None)
                s.c.clip()
                s.box(x, y + h - fh, w, fh, 0, (1, 1, 1, .92) if THEME and THEME.palette()['DARK'] else ACCENT)
                s.c.restore()
            icol = INK if frac > .12 else WHITE
            if THEME and not THEME.palette()['DARK'] and frac > .12:
                icol = ON_ACCENT
            glyph(s, icon, x + (w - 26) / 2, y + h - 62, 26, icol)
            ctext(s, {'volume': 'Volume', 'fps': 'Frame Rate'}[name], x + w / 2, y + h - 31, 13, True, icol)
            ctext(s, text, x + w / 2, y + 12, 15, True, INK if frac > .9 else WHITE)
            if not adjusting:
                halo(s, sh.quick_button(name), x, y, w, h, 26, on)
            if on:
                if adjusting:
                    s.box(x - 3, y - 3, w + 6, h + 6, 29, ACCENT, 3)
                held(s, x, y, w, h, 26)
                if adjusting:
                    s.text('▲', x + w / 2 - 6, y - 20, 20, 12, True, ACCENT)
                    s.text('▼', x + w / 2 - 6, y + h + 6, 20, 12, True, ACCENT)
        elif kind == 'game':
            closing = ui.running['closing']
            busy = bool(closing) and (name == 'restart') == bool(ui.running.get('restart'))
            tile_box(s, x, y, w, h, on, button=sh.quick_button(name))
            col = DIM if closing else WHITE
            glyph(s, 'refresh' if name == 'restart' else 'close', x + 18, y + (h - 22) / 2, 22, col)
            label = {'restart': ('Restart Game', 'Restarting…'), 'close': ('Close Game', 'Closing…')}[name][busy]
            s.text(label, x + 52, y + (h - 20) / 2, w - 58, 16, True, col)
            if on and not closing:
                held(s, x, y, w, h, 22)
        elif kind == 'profile':
            profile_button(s, name[2:], x, y, w, h, on)
        elif kind == 'wide':
            wide_tile(s, 'output', 'Sound Output', sys.sink_label(), x, y, w, h, on)
        elif kind == 'about':
            profile_effects(s, focus[2:] if focus and focus.startswith('p-') else sh.profiles.current, x, y, w, h)
        elif kind == 'info':
            tile_box(s, x, y, w, h)
            s.box(x + 6, y - 13, 7, 7, 3.5, ACCENT)  # what the chip does now, not what a profile allows
            s.text('Live', x + 18, y - 19, 70, 13, True, MUTED)
            perf = sys.perf or {}
            heat = lambda key: perf[key].replace(' °C', '°') if perf.get(key) else ''
            stats = [(label, ' · '.join(filter(None, (perf.get(chip + '_clock'), heat(chip + '_temp')))) or '—')
                     for label, chip in (('GRAPHICS', 'gpu'), ('PROCESSOR', 'cpu'))]
            stats.append(('MEMORY', perf['ram'].split(' / ')[0] + ' GB' if perf.get('ram') else '—'))
            edges = (0, .37, .74, 1)
            for k, (label, value) in enumerate(stats):
                cx = x + (edges[k] + edges[k + 1]) / 2 * w
                ctext(s, label, cx, y + h / 2 - 22, 11, True, MUTED)
                ctext(s, value, cx, y + h / 2 - 3, 15, True)
                if k:
                    s.box(x + edges[k] * w, y + h / 2 - 13, 1, 26, 0, (*WHITE[:3], .12))
        elif kind == 'round':
            if name == 'resume':  # the Now Playing module behind both buttons
                now_playing(s, QX, y - 17)
            round_button(s, name, x, y, w, h, on)
        if kind not in ('info', 'about'):
            hit(s, x, y, w, h, 'quick', name)
    if active:
        button_bar(s, *(('accept', 'back', 'move', 'updown') if sh.quick_adjust else ('accept', 'back', 'view')), y=676, x=QX + 2, force=True)


def time_due(sh):
    return GLib.get_monotonic_time() - sh.perf_at > 900_000


def sh_overlay_label(level):
    from system_settings import OVERLAY
    return OVERLAY[level]


def paint_menu(s):
    """Apps: the same panel and tiles as the Quick Menu, pulled out from the left."""
    ui, sh = s.ui, s.ui.shell
    s.box(10, 10, 1270 - (QX - 20), 700, 28, PANEL)
    hit(s, 450, 0, 830, 720, 'outside')
    if ui.overlay == 'center':
        sh.menu_cursor = ui.cursor  # kept while it slides back in, when the cursor has moved on
        sh.menu_search = False
    elif ui.overlay == 'finder':
        sh.menu_search = True
    if sh.menu_search and sh.finder:
        paint_found(s)
        return
    items = sh.menu_items()
    cur = min(sh.menu_cursor, len(items) - 1)
    moving = sh.menu_moving and ui.overlay == 'center'
    for i, (name, kind, x, y, w, h) in enumerate(items):
        on = i == cur
        if kind == 'search':
            search_box(s, x, y, w, h, '', on)
        else:
            if kind == 'app':
                px, py = x, y
                if moving and (not THEME or THEME['animations']):  # glide to a new place
                    fx, fy = sh.menu_spots.get(name, (x, y))
                    px, py = fx + (x - fx) * .35, fy + (y - fy) * .35
                    sh.menu_spots[name] = (px, py)
                app_icon(s, name, px, py, w, h, on, moving, ui.active_transfers() if name == 'activity' else 0)
            else:
                power_button(s, name, x, y, w, h, on)
        hit(s, x, y, w, h, 'menu', i)
    button_bar(s, *(('accept', 'move') if moving else ('accept', 'back', 'view')), y=676, x=MX + 2, force=True)


def text_line(s, text, caret, x, y, w, size):
    """One line of text being edited. It slides along so that the text cursor always shows."""
    at, whole = measure(s, text[:caret], size, True), measure(s, text, size, True)
    off = max(0, min(at - w * .8, whole + 3 - w))
    clip(s, x - 2, y - 6, w + 4, size * s.tscale * 1.5 + 12)
    if text:
        s.text(text, x - off, y, whole + 40, size, True)
    s.c.rectangle(x - off + at, y, 2, size * s.tscale * 1.35)
    s.c.set_source_rgba(*ACCENT)
    s.c.fill()
    s.c.restore()


def suggestions(s, e, x, y, w, active=True):
    """The words on offer, between the two shoulder buttons that step through them. The focus can also go there."""
    offers = e.suggestions()
    if not offers:
        return
    left, right = PROFILES[s.ui.profile]['shoulder'].split(' / ')
    wide = key_glyphs(s, left, x, y + 5, 24) or 37
    key_glyphs(s, right, x + w - wide, y + 5, 24)
    x0, room = x + wide + 10, w - 2 * wide - 20
    widths = [min(300, measure(s, label, 16, True) + 28) for label, _, _ in offers]
    start, at = 0, e.choice if e.offer is None else e.offer
    while start < at and sum(widths[start:at + 1]) + 8 * (at - start) > room:
        start += 1
    for i in range(start, len(offers)):
        if x0 + widths[i] > x + w - wide - 10:
            break
        on = i == e.choice
        s.box(x0, y, widths[i], 34, 11, ACCENT if on else RAISED)
        focus = active and i == e.offer
        if focus:
            s.box(x0 - 3, y - 3, widths[i] + 6, 40, 13, FOCUS)
        s.text(offers[i][0], x0 + 14, y + 7, widths[i] - 24, 16, True, INK if focus else ON_ACCENT if on else WHITE)
        hit(s, x0, y, widths[i], 34, 'suggest', i)
        x0 += widths[i] + 8


def search_box(s, x, y, w, h, text, on, typing=None):
    """typing: the TextEntry behind it while searching."""
    s.box(x, y, w, h, h / 2, (*WHITE[:3], .10))
    if not typing:
        halo(s, s.ui.shell.menu_button('search'), x, y, w, h, h / 2, on)
    glyph(s, 'search', x + 18, y + (h - 22) / 2, 22, WHITE if typing else MUTED)
    if typing:
        text_line(s, text, typing.caret, x + 54, y + 14, w - 76, 18)
        if not text:
            s.text('Games, settings, programs', x + 62, y + 16, w - 80, 16, col=DIM)
    else:
        s.text('Search', x + 54, y + 15, w - 70, 17, col=MUTED)


def paint_found(s):
    """The menu panel while searching: the box and the matches."""
    ui, sh = s.ui, s.ui.shell
    f = sh.finder
    e = f['entry']
    search_box(s, MX, 26, 396, 52, e.text, False, typing=e)
    rows, cur = f['results'], f['cursor']
    q = f['filters']
    width = 396 / len(KINDS)
    for k, (kind, label) in enumerate(KINDS.items()):
        x, lit = MX + k * width, q.kind == kind
        s.box(x + 2, 88, width - 4, 40, 12, ACCENT if lit else (*WHITE[:3], .08))
        many = f['counts'].get(kind, 0)
        known = bool(f['counts'].get('all'))
        ctext(s, label, x + width / 2, 92 if known else 99, 13, True, ON_ACCENT if lit else WHITE if many or not known else DIM)
        if known:
            ctext(s, f'{many:,}', x + width / 2, 109, 11, False, ON_ACCENT if lit else MUTED)
        hit(s, x + 2, 88, width - 4, 40, 'findkind', kind)
    typed = bool(e.text.strip()) or q.kind != 'all'
    caption = (f"{f['total']:,} Result{'' if f['total'] == 1 else 's'}" if rows else 'No Results') if typed else (
        'Recently Played' if rows else '')
    s.text(caption, MX + 4, 136, 380, 13, True, MUTED)
    if typed and not rows:
        for k, tip in enumerate((('Fewer filters give more results.', '') if q.kind == 'game' and q.active() else
                                 ('Search Terms', '')) + (
                '1990s   or   year:1994', 'genre:puzzle   or   console:snes', '-hockey   to leave a word out',
                '“exact words”   in quotes')):
            s.text(tip, MX + 4, 168 + k * 26, 380, 15, col=MUTED)
    start = max(0, min(cur - FOUND_ROWS // 2, len(rows) - FOUND_ROWS))
    if len(rows) > FOUND_ROWS and f['focus'] == 'list':
        rtext(s, f'{cur + 1} / {len(rows)}', MX + 390, 136, 13, True, MUTED)
    for k, it in enumerate(rows[start:start + FOUND_ROWS]):
        i = start + k
        y = 158 + k * 63
        on = i == cur and f['focus'] == 'list'
        tile_box(s, MX, y, 396, 54, on, radius=16, button=sh.found_button(it) if on or it.get('button') else None)
        if on:
            held(s, MX, y, 396, 54, 16)
        pic = None
        if it['kind'] == 'game':
            pic = s.pic(art_of(it['game'], 'covers', 'miximages', 'screenshots'), False)
        elif it['kind'] == 'console':
            pic = s.pic(s.ui.consoles.icon(it['system']), False)
        elif it['kind'] == 'program':
            pic = s.pic(program_icon(it['icon']), False)
        if pic:
            s.image(pic, MX + 10, y + 6, 42, 42, 6, contain=True)
        else:
            icon = it['icon'] if isinstance(it['icon'], str) and it['icon'] else {
                'game': 'play', 'program': 'library'}.get(it['kind'], 'system')
            glyph(s, icon, MX + 19, y + 15, 24, MUTED)
        s.text(it['name'], MX + 64, y + 8, 322, 16, True)
        caption = it['caption']
        if it['game'] and q.kind == 'game':
            caption = '  ·  '.join(filter(None, (caption, str(it['game'].get('year') or ''), genre(it['game']))))
        s.text(caption, MX + 64, y + 30, 322, 12, col=MUTED)
        hit(s, MX, y, 396, 54, 'found', i)


ICONS = {}


def program_icon(icon):
    """The file of a desktop entry's icon, looked up once."""
    if icon is None:
        return None
    key = icon.to_string() or id(icon)
    if key not in ICONS:
        import gi
        gi.require_version('Gtk', '3.0')
        from gi.repository import Gtk
        info = Gtk.IconTheme.get_default().lookup_by_gicon(icon, 96, 0)
        ICONS[key] = info.get_filename() if info else None
    return ICONS[key]


def paint_finder_keys(s):
    ui, sh = s.ui, s.ui.shell
    if not sh.finder:
        return
    f = sh.finder
    s.box(454, 250, 816, 460, 28, PANEL)
    q = f['filters']
    tiles = sh.finder_tiles()
    for i, (key, label, value) in enumerate(tiles):
        x, y = 471 + i % 4 * 197, 262 + i // 4 * 61
        on = f['focus'] == 'filters' and f['tile'] == i
        lit = key in q.active() and q.kind == 'game'
        tile_box(s, x, y, 191, 56, on, radius=14)
        if lit:
            s.box(x, y, 191, 56, 14, (*ACCENT[:3], .28))
        if key == 'clear':
            ctext(s, label, x + 95, y + 18, 15, True, WHITE if q.active() else DIM)
        else:
            s.text(label, x + 14, y + 8, 160, 12, True, MUTED)
            s.text(value, x + 14, y + 26, 148, 16, True, WHITE)
            rtext(s, '›', x + 178, y + 16, 20, True, MUTED)
        hit(s, x, y, 191, 56, 'findtile', i)
    suggestions(s, f['entry'], 474, 387, 776, f['focus'] == 'keys')
    key_grid(s, f['entry'], 468, 429, 788, 'findkey', f['focus'] == 'keys', 48)
    button_bar(s, 'accept', 'back', 'view', *(() if f['focus'] == 'keys' and f['entry'].text else ('shoulder',)), y=676, x=474, force=True)


def swatch(s, theme, x, y):
    """A theme in small: its background, a card, its text and its accent."""
    s.box(x - 1, y - 1, 108, 32, 10, (.5, .5, .5, .6))
    s.box(x, y, 106, 30, 9, (*theme['bg_top'], 1))
    for k, part in enumerate(('card', 'text', 'accent')):
        s.box(x + 11 + k * 30, y + 6, 24, 18, 6, (*theme[part], 1))


def lines_of(s, text, size, width, most):
    """How many lines a text takes when it is wrapped, at most `most`."""
    lines, line = 1, ''
    for word in text.split():
        if line and measure(s, line + ' ' + word, size) > width:
            lines, line = lines + 1, word
        else:
            line = (line + ' ' + word).strip()
    return min(most, lines)


def paint_pick(s):
    ui, sh = s.ui, s.ui.shell
    p = sh.picker
    dim(s, .6)
    opts = p['options']
    visible = min(8, len(opts))
    told = lines_of(s, p['detail'], 15, 532, 5)
    more = round((told - 1) * 21 * s.tscale)  # what the explanation takes beyond one line
    h = 150 + more + visible * 52
    y0 = (720 - h) / 2
    s.box(340, y0, 600, h, 20, PANEL)
    size = 24
    while size > 17 and measure(s, p['title'], size, True) > 536:
        size -= 1
    s.text(p['title'], 372, y0 + 26, 540, size, True)
    if p['detail']:
        s.text(p['detail'], 372, y0 + 60, 540, 15, col=MUTED, lines=told)
    start = max(0, min(p['cursor'] - 3, len(opts) - visible))
    for k, (label, detail, value, *help_) in enumerate(opts[start:start + visible]):
        i = start + k
        y = y0 + 96 + more + k * 52
        on = i == p['cursor']
        if on:
            s.box(356, y, 568, 46, 11, FOCUS)
        picked = sh.pick_button(i)
        if on or sh.guard.level(picked) != 'normal':
            halo(s, picked, 356, y, 568, 46, 11, on)
        col = INK if on else WHITE
        if value == p['current'] and value is not None or (value is None and p['current'] is None and i == 0
                                                          and p['title'] in ('Genre',)):
            glyph(s, 'check', 372, y + 12, 20, col)
        s.text(label, 404, y + 12, 490 - (measure(s, detail, 15) + 14 if detail else 0), 18, True, col)
        if help_ and help_[0]:
            glyph(s, 'info', 414 + measure(s, label, 18, True), y + 15, 17, col if on else DIM)
        right = 906
        if on:
            held(s, 356, y, 568, 46, 11)
        if value in p.get('colors', ()):
            swatch(s, p['colors'][value], right - 106, y + 8)
            right -= 120
        if detail:
            rtext(s, detail, right, y + 13, 15, False, (*INK[:3], .7) if on else MUTED, maxw=300)
        hit(s, 356, y, 568, 46, 'pick', i)
    if len(opts) > visible:
        rtext(s, f"{p['cursor'] + 1} / {len(opts)}", 906, y0 + h - 34, 14, True, MUTED)
    button_bar(s, 'accept', 'back', *(('help',) if sh.tooltip() else ()), y=y0 + h - 34, x=372, force=True)
    if t := sh.tip_open():
        control_paint.tip(s, t, 372, 536, (y0 + 96 + more + (p['cursor'] - start) * 52, 46))


def paint_keyboard(s):
    ui, sh = s.ui, s.ui.shell
    e = sh.entry
    s.c.set_source_rgba(*scrim(.35))
    s.c.paint()
    top = 318 if e.digits else 278
    s.box(20, top, 1240, 710 - top, 20, PANEL)
    s.text(e.title, 52, top + 14, 800, 20, True)
    s.box(50, top + 44, 1180, 48, 12, BG)
    shown = ('•' * len(e.text) if e.secret and not e.reveal else e.text)
    text_line(s, shown, e.caret, 68, top + 55, 1140, 21)
    if not e.text and e.hint:
        s.text(e.hint, 78, top + 57, 1100, 18, col=DIM)
    suggestions(s, e, 56, 378, 1168)
    key_grid(s, e, *((400, 424, 480) if e.digits else (50, 422, 1180)), 'key', True)
    if e.secret:  # what the shoulder buttons do while a password or PIN is typed
        label = ('Show' if not e.reveal else 'Hide') + (' PIN' if e.digits else ' password')
        w = key_glyphs(s, PROFILES[ui.profile]['shoulder'], 1010, top + 16, 22) or 0
        s.text(label, 1018 + w, top + 17, 180, 15, col=MUTED)
    button_bar(s, 'accept', 'back', force=True)


def key_grid(s, e, x0, y0, width, kind, active, pitch=50):
    p = PROFILES[s.ui.profile]
    twin = {'⌫': p['alt'], 'Space': p['consoles'], **({'Done': p['more']} if kind == 'key' else {})}
    if not e.digits and p['page']:
        twin.update(zip('◀▶', p['page'].split(' / ')))
    i = 0
    for r, keys in enumerate(e.rows()):
        unit = width / sum(map(e.width, keys))
        y, h = y0 + r * pitch, pitch - 6
        x = x0
        for key in keys:
            w = unit * e.width(key)
            on = active and e.cursor == i and e.offer is None
            special = len(key) > 1
            lit = key == 'Shift' and e.shift
            s.box(x + 3, y, w - 6, h, 9, FOCUS if on else ACCENT if lit else RAISED if special or key in '◀▶⌫' else CARD)
            if on and key == 'Done':
                held(s, x + 3, y, w - 6, h, 9)
            col = INK if on else ON_ACCENT if lit else WHITE
            label = e.label(key)
            if key in '◀▶':
                cx, cy, d = x + w / 2 + (18 if key in twin and w > 80 else 0), y + h / 2, 7 if key == '▶' else -7
                s.c.new_path()
                s.c.move_to(cx - d, cy - 9)
                s.c.line_to(cx + d, cy)
                s.c.line_to(cx - d, cy + 9)
                s.c.close_path()
                s.c.set_source_rgba(*col)
                s.c.fill()
            elif key == '⌫':  # drawn: not every font has it
                cx, cy = x + w / 2 + (10 if key in twin else 0), y + h / 2
                s.c.new_path()
                for dx, dy in ((-12, 0), (-5, -8), (12, -8), (12, 8), (-5, 8)):
                    s.c.line_to(cx + dx, cy + dy)
                s.c.close_path()
                for sign in (1, -1):
                    s.c.move_to(cx, cy - 3.5 * sign)
                    s.c.line_to(cx + 7, cy + 3.5 * sign)
                s.c.set_source_rgba(*col)
                s.c.set_line_width(2)
                s.c.stroke()
            else:
                size = 15 if special else 19
                ctext(s, label, x + w / 2 + (14 if key in twin and w > 92 else 0), y + h / 2 - size * .67 * s.tscale, size, True, col)
            if key in twin and w > 80:  # the button that does the same
                token = twin[key]
                import padart
                padart.draw_glyph(s.c, token, x + 12, y + h / 2 - 10, 20, (*(BG if on else DIM)[:3], .9 if on else .55), (*(WHITE)[:3], 1), ACCENT[:3])
                s.c.new_path()
            hit(s, x + 3, y, w - 6, h, kind, i)
            i += 1
            x += w


def paint_display_confirm(s):
    ui, sh = s.ui, s.ui.shell
    dim(s, .55)
    s.box(340, 230, 600, 250, 20, PANEL)
    kind = sh.sys.revert[2] if sh.sys.revert else 'display'
    s.text('Keep Network Settings?' if kind == 'network' else 'Keep Display Settings?', 372, 258, 540, 26,
           True)
    left = sh.sys.revert[0] if sh.sys.revert else 0
    s.text(f'Reverting in {left} seconds', 372, 304, 540, 17, col=MUTED)
    p = PROFILES[ui.profile]
    s.box(372, 380, 250, 56, 12, FOCUS)
    key_words(s, f"«{p['accept']}»  Keep", 400, 396, 20, True, INK, 28)
    s.box(642, 380, 266, 56, 12, RAISED)
    key_words(s, f"«{p['back']}»  Undo", 670, 396, 20, True, None, 28)


# ----- save data -----
def paint_saves(s, active=True):
    ui, sh = s.ui, s.ui.shell
    backdrop(s)
    top_bar(s, 'sysset')
    s.text('Save Data', 52, 76, 600, 28, True)
    rows = sh.save_rows()
    total = sum(x['size'] for x in rows)
    from saves import BACKUPS
    s.text((f"{len(rows)} Saves · {human_size(total)}" if sh.saves is not None else 'Reading saves…') +
           f"   ·   {str(BACKUPS).replace(str(BACKUPS.home()), '~')}", 54, 114, 1000, 15, col=MUTED)
    # console filter chips
    consoles = sh.save_consoles()
    x = 52
    clip(s, 40, 140, 1200, 40)
    sel = consoles.index(sh.saves_console) if sh.saves_console in consoles else 0
    widths = [measure(s, 'All' if c is None else c, 15, True) + 26 for c in consoles]
    ox = sh.ease('save_tabs', max(0, sum(widths[:sel]) + 8 * sel - 600))
    x -= ox
    for i, c in enumerate(consoles):
        w = widths[i]
        on = i == sel
        s.box(x, 146, w, 30, 15, ACCENT if on else RAISED)
        s.text('All' if c is None else c, x + 13, 152, w, 15, True, ON_ACCENT if on else MUTED)
        x += w + 8
    s.c.restore()
    cur = min(sh.saves_cursor, max(0, len(rows) - 1))
    focus = active and sh.top_on != 'saves'
    oy = sh.ease('saves_y', max(0, cur - 5) * 58)
    clip(s, 40, 188, 1200, 482)
    y = 194 - oy
    import time as _t
    for i, save in enumerate(rows):
        if -60 < y < 720:
            on = i == cur and focus
            s.box(48, y, 1184, 52, 11, SEL if on else (*CARD[:3], .7))
            if on:
                s.box(48, y, 1184, 52, 11, FOCUS, 2)
            s.text(save['name'], 68, y + 7, 560, 17, True)
            s.text(save['console'] + ' · ' + save['emulator'] + (' · ' + save['detail'] if save.get('detail') else ''),
                   68, y + 29, 640, 13, col=MUTED)
            rtext(s, _t.strftime('%b %-d %Y, %H:%M' if THEME['clock24'] else '%b %-d %Y, %-I:%M %p',
                                 _t.localtime(save['mtime'])), 1060, y + 17, 15, False, MUTED, maxw=260)
            rtext(s, human_size(save['size']), 1212, y + 17, 15, True, WHITE, maxw=120)
            hit(s, 48, y, 1184, 52, 'save', i)
        y += 58
    s.c.restore()
    if sh.saves is not None and not rows:
        s.text('No Saves', 56, 220, 800, 20, True, MUTED)
    if active:
        button_bar(s, *ALL_BUTTONS, 'move', 'sideways', names={'move': 'Console'})


# ----- theme colour editor -----
def paint_color(s):
    ui, sh = s.ui, s.ui.shell
    from theme import SWATCHES
    c = sh.color
    dim(s, .35)
    s.box(330, 150, 620, 430, 22, PANEL)
    s.text(c['label'], 362, 174, 400, 24, True)
    col = sh.theme[c['key']]
    s.box(812, 170, 106, 48, 12, (*col[:3], 1))
    s.box(812, 170, 106, 48, 12, (*MUTED[:3], .6), 1.5)
    # swatches row
    y = 248
    on = c['row'] == 0
    s.text('Presets', 362, y, 200, 15, True, WHITE if on else MUTED)
    for i, sw in enumerate(SWATCHES):
        x = 362 + i * 46
        s.box(x, y + 26, 36, 36, 18, (*sw, 1))
        if on and i == c['swatch']:
            s.box(x - 4, y + 22, 44, 44, 22, FOCUS, 3)
    import colorsys
    h_, s_, v_ = c['hsv']
    for k, (label, value) in enumerate((('Hue', h_), ('Saturation', s_), ('Brightness', v_))):
        y = 348 + k * 64
        on = c['row'] == k + 1
        s.text(label, 362, y, 200, 15, True, WHITE if on else MUTED)
        bx, bw = 362, 556
        steps = 48
        for j in range(steps):
            t = j / (steps - 1)
            hsv = [h_, s_, v_]
            hsv[k] = t
            if k == 0:
                hsv = [t, 1, 1]
            r, g, b = colorsys.hsv_to_rgb(*hsv)
            s.c.set_source_rgba(r, g, b, 1)
            s.c.rectangle(bx + j * bw / steps, y + 24, bw / steps + .6, 18)
            s.c.fill()
        s.box(bx, y + 24, bw, 18, 9, (*MUTED[:3], .5), 1)
        kx = bx + bw * value
        s.box(kx - 9, y + 20, 18, 26, 9, (1, 1, 1, 1))
        if on:
            s.box(kx - 11, y + 18, 22, 30, 11, ACCENT, 2.5)
    button_bar(s, 'accept', 'back', 'move', y=548, x=362, force=True)


# ----- manual date and time -----
def paint_timeedit(s):
    ui, sh = s.ui, s.ui.shell
    t = sh.timeedit
    dim(s, .55)
    s.box(330, 220, 620, 280, 22, PANEL)
    s.text('Set Date & Time', 362, 246, 500, 24, True)
    labels = ['Year', 'Month', 'Day', 'Hour', 'Minute']
    x = 362
    for i, value in enumerate(t['values']):
        w = 130 if i == 0 else 96
        on = i == t['field']
        s.box(x, 320, w - 12, 76, 14, FOCUS if on else RAISED)
        text = f'{value:04d}' if i == 0 else f'{value:02d}'
        tw = measure(s, text, 32, True)
        s.text(text, x + (w - 12 - tw) / 2, 336, w, 32, True, INK if on else WHITE)
        s.text(labels[i], x + 4, 296, w, 13, True, MUTED)
        if on:
            s.text('▲', x + (w - 12) / 2 - 7, 302, 20, 12, True, ACCENT)
            s.text('▼', x + (w - 12) / 2 - 7, 400, 20, 12, True, ACCENT)
        x += w + (18 if i == 2 else 0)
    button_bar(s, 'accept', 'back', 'move', y=462, x=362, force=True)


# ----- the controller: realistic art in Settings and full screen -----
FACE = {'Xbox': ('A', 'B', 'X', 'Y'), '8BitDo': ('A', 'B', 'X', 'Y'), 'PlayStation': ('×', '○', '□', '△'), 'Nintendo': ('B', 'A', 'Y', 'X'),
        'Gamepad': ('A', 'B', 'X', 'Y')}


def exit_seconds(ui):
    return timing.now['alone' if ui.profile in ALONE else 'view']


def pad_scene(s):
    """Live state for the art: pressed set, axes, stick trails, shell colour, face labels."""
    ui, sh = s.ui, s.ui.shell
    pressed, axes = ui.pad_state
    axes = list(axes) + [0] * (6 - len(axes))
    trails = sh.anim.setdefault('trail', {'l': [], 'r': []})
    for key, (ax, ay) in (('l', axes[0:2]), ('r', axes[2:4])):
        trails[key].append((ax, ay))
        del trails[key][:-12]
    return dict(pressed=frozenset(pressed), axes=axes, trails=trails, accent=ACCENT[:3],
                shell=ui.controllers.options(ui.controllers.key_for(ui.active_pad))['shell'], labels=FACE.get(ui.profile, FACE['Gamepad']))


def pad_status(info):
    text = info['link']
    if info['battery'] is not None:
        text += f" · {info['battery']} %" + (' · Charging' if info.get('charging') else '')
    return text


def ps5_pictures(s, info, front, back):
    """A PS5 controller as it is right now: every control, touches, its real light colours, and how it is held."""
    import dualsense
    import padps
    ui = s.ui
    c = ui.controllers
    path = ui.active_pad
    scene = pad_scene(s)
    pad = dualsense.get(path)
    state = (pad.state if pad else None) or {}
    key = c.key_for(path)
    options = c.ps5(key)
    sent = pad.sent if pad else {}
    light = sent.get('light', (0, 0, 60))
    peak = max(max(light), 1)
    glow = .35 + .65 * dualsense.BRIGHTNESS[options['brightness']] if max(light) else 0
    shared = dict(pressed=scene['pressed'], axes=scene['axes'], accent=scene['accent'], shell_name=options['shell'],
                  edge=dualsense.model(path) == 'DualSense Edge')
    x, y, k = front
    roll, pitch = dualsense.tilt(state['accel']) if state else (0, 0)
    old = ui.shell.anim.get('ps5-roll', 0)
    roll = ui.shell.anim['ps5-roll'] = old + (max(-.35, min(.35, roll)) - old) * .4
    if abs(roll) < .035:  # resting on a table is never quite level
        roll = 0
    s.c.save()
    s.c.translate(x, y)
    s.c.rotate(roll)
    padps.draw_front(s.c, 0, 0, k, trails=scene['trails'], light=tuple(v / peak * glow for v in light),
                     players=sent.get('players', 0) & 31, touches=state.get('touches', ()),
                     mic=bool(sent['mic']) if 'mic' in sent else state.get('mic_muted', False), **shared)
    s.c.restore()
    padps.draw_rear(s.c, *back, **shared)
    s.c.new_path()
    return state


def paint_console(s, key, x, y, w, h):
    """The console being edited: its tile and what is said about it."""
    ui = s.ui
    s.box(x, y, w, h, 16, (*BG[:3], .55))
    size = h - 32
    pic = s.pic(ui.consoles.icon(key), False)
    if pic:
        s.image(pic, x + 16, y + 16, size, size, 14, contain=True)
    else:
        s.box(x + 16, y + 16, size, size, 14, CARD)
        glyph(s, 'consoles', x + 16 + size / 2 - 32, y + 16 + size / 2 - 32, 64, MUTED)
    tx, tw = x + size + 40, w - size - 60
    job = ui.console_downloads.job
    s.text(ui.console_name(key), tx, y + 16, tw, 24, True, lines=1)
    s.text(ui.consoles.facts(key) or 'No Details', tx, y + 50, tw, 15, True, MUTED, lines=1)
    s.text(ui.consoles.value(key, 'description') or 'No Description', tx, y + 76, tw, 14, lines=4)
    shot = ui.consoles.get(key).get('picture') or {}
    busy = ui.console_downloads.busy()
    s.text(job.status if busy else ('Picture: ' + shot['credit'] if shot.get('credit') else ''), tx, y + h - 34, tw, 12,
           busy, ACCENT if busy else MUTED, lines=1)


def paint_pair(s, x, y, w, h):
    """Which two buttons put the controller in pairing mode; its light bar flashes the way the real one does."""
    import padps
    searching = s.ui.shell.sys.blue.working()
    beat = int(GLib.get_monotonic_time() / 1e6 * 5) % 2
    s.box(x, y, w, h, 16, (*BG[:3], .55))
    padps.draw_front(s.c, x + w / 2, y + h * .56, (h - 30) / 610, pressed=frozenset({4, 5}), accent=ACCENT[:3],
                     light=(.1, .3, 1) if beat or not searching else (0, 0, 0))
    s.c.new_path()


def paint_pair_switch(s, x, y, w, h):
    """Where the sync button is: the Joy-Cons and the Pro Controller, their lights running while the search goes on."""
    import padnx
    searching = s.ui.shell.sys.blue.working()
    s.box(x, y, w, h, 16, (*BG[:3], .55))
    padnx.draw(s.c, 'pair', x + 20, y + 10, w * .42, h - 20, accent=ACCENT[:3], lights=0b0001, sync=searching, view=(-.55, -.2))
    padnx.draw(s.c, 'pro', x + w * .46, y + 10, w * .52, h - 20, accent=ACCENT[:3], lights=0b0001, sync=searching,
               view=(.25, -.75))
    s.c.new_path()


def paint_sensitivity(s, key, x, y, w, h):
    """Both sticks and both triggers of one controller as a game gets them: the curve with the dead zone, where the stick
    is (faint) and what the game gets of it (bright). Live while that controller is the one in the hand."""
    import sensitivity as S
    ui, c = s.ui, s.ui.controllers
    s.box(x, y, w, h, 16, (*BG[:3], .55))
    chosen = c.sensitivity(key)
    shape = S.shaper(chosen)
    live = c.key_for(ui.active_pad) == key
    axes = list(ui.pad_state[1]) + [0] * 6 if live else [0.] * 6
    shaped = shape(axes[:6]) if not shape.plain else axes[:6]
    cc = s.c
    for i, side in enumerate(S.STICKS):
        left = x + 18 + i * 300
        dead, full, name, adjust = shape.sticks[i]
        title = f"{side.title()} stick · {name}" + (f" {chosen[side + '_adjust']}" if adjust else '')
        s.text(title, left, y + 14, 280, 14, True, WHITE)
        # the stick from above: dead zone, full point, where it is and what the game gets
        cx, cy, r = left + 62, y + 120, 54
        s.box(cx - r, cy - r, 2 * r, 2 * r, r, (*WHITE[:3], .06))
        s.box(cx - r, cy - r, 2 * r, 2 * r, r, (*WHITE[:3], .25), 1.5)
        if dead:
            s.box(cx - r * dead, cy - r * dead, 2 * r * dead, 2 * r * dead, r * dead, (*WARN[:3], .35))
        if full < 1:
            s.box(cx - r * full, cy - r * full, 2 * r * full, 2 * r * full, r * full, (*ACCENT[:3], .55), 1.2)
        rx, ry = axes[2 * i:2 * i + 2]
        gx, gy = shaped[2 * i:2 * i + 2]
        s.box(cx + rx * r - 5, cy + ry * r - 5, 10, 10, 5, (*WHITE[:3], .35))
        s.box(cx + gx * r - 7, cy + gy * r - 7, 14, 14, 7, ACCENT)
        # the curve: how far the stick is across, what the game gets up
        gl, gt, gs = left + 140, y + 52, 136
        s.box(gl, gt, gs, gs, 8, (*WHITE[:3], .05))
        if dead:
            s.box(gl, gt, gs * dead, gs, 0, (*WARN[:3], .22))
        cc.new_path()
        cc.move_to(gl, gt + gs)
        cc.line_to(gl + gs, gt)
        cc.set_source_rgba(*WHITE[:3], .15)
        cc.set_line_width(1)
        cc.stroke()
        cc.new_path()
        for step in range(61):
            m = step / 60
            out = 0 if m <= dead else S.curve(name, adjust, (m - dead) / (full - dead))
            (cc.move_to if step == 0 else cc.line_to)(gl + gs * m, gt + gs * (1 - out))
        cc.set_source_rgba(*ACCENT[:3], 1)
        cc.set_line_width(2.4)
        cc.stroke()
        m, out = min(1, math.hypot(rx, ry)), min(1, math.hypot(gx, gy))
        if live and m > .02:
            s.box(gl + gs * m - 5, gt + gs * (1 - out) - 5, 10, 10, 5, WHITE)
        s.text('stick', gl, gt + gs + 6, 60, 11, False, MUTED)
        rtext(s, 'game', gl + gs, gt + gs + 6, 11, False, MUTED)
    # the triggers: where they count from and to, how far they are pressed, what the game gets
    left = x + 630
    s.text('Triggers', left, y + 14, 200, 14, True, WHITE)
    for i, side in enumerate(('L2', 'R2')):
        bx, top, bh = left + 20 + i * 100, y + 52, 168
        start, end = shape.triggers[i]
        s.box(bx, top, 36, bh, 8, (*WHITE[:3], .06))
        s.box(bx, top + bh * (1 - end), 36, bh * (end - start), 0, (*ACCENT[:3], .16))
        raw, got = axes[4 + i], shaped[4 + i]
        if raw > .01:
            s.box(bx + 4, top + bh * (1 - raw), 8, bh * raw, 3, (*WHITE[:3], .45))
        if got > 0:
            s.box(bx + 16, top + bh * (1 - got), 16, bh * got, 4, ACCENT)
        for mark in (start, end):
            s.box(bx - 4, top + bh * (1 - mark) - 1, 44, 2, 1, (*WHITE[:3], .7))
        ctext(s, side, bx + 18, top + bh + 6, 13, True, WHITE)
        ctext(s, f'{round(got * 100)} %' if live else '', bx + 18, top + bh + 24, 11, False, MUTED)
    if live:
        words = f"Test mode · «{PROFILES[ui.profile]['shoulder']}» menu" if test_sides(s) else (
            'Test mode · «◀ ▶ ▲ ▼» menu')
        key_words(s, words, x + 18, y + h - 32, 14, False, MUTED, 20)
    else:
        s.text('Use this controller for a live view', x + 18, y + h - 32, 400, 14, False, MUTED)


def paint_calibrate(s, x, y, w, h):
    """The controller as it is turned now, what to do with it, and how far the measuring is."""
    import padnx
    now = s.ui.shell.calibrating
    s.box(x, y, w, h, 16, (*BG[:3], .55))
    if not now:
        return
    padnx.live(s.c, s.ui, now['path'], x + 10, y + 6, w * .46, h - 12, accent=ACCENT[:3])
    s.c.new_path()
    step, both = now['step'], len(now['parts']) > 1
    left, room = x + w * .5, w * .5 - 26
    what = 'both Joy-Cons' if both else 'the controller'
    lines = ((f'Put {what} on a flat surface', 'Buttons Up'),
             ('Let Go', '3 Seconds'),
             ('Turn It', 'Follow the Picture'))
    for i, (head, more) in enumerate(lines):
        top = y + 22 + i * 66
        on = i == step
        s.box(left, top, 30, 30, 15, ACCENT if i <= step else (*WHITE[:3], .12))
        if i < step:
            s.c.new_path()
            for px, py in ((9, 15.5), (13.5, 20), (21.5, 11)):
                s.c.line_to(left + px, top + py)
            s.c.set_source_rgba(*ON_ACCENT)
            s.c.set_line_width(2.6)
            s.c.stroke()
        else:
            ctext(s, str(i + 1), left + 15, top + 5, 15, True, ON_ACCENT if i == step else MUTED)
        s.text(head, left + 44, top - 1, room - 44, 17, True, WHITE if on else MUTED)
        s.text(more, left + 44, top + 24, room - 44, 13, False, MUTED if on else DIM)
    bar = y + h - 44
    s.box(left, bar, room, 10, 5, (*WHITE[:3], .13))
    if now['progress'] > 0:
        s.box(left, bar, max(10, room * now['progress']), 10, 5, ACCENT)
    s.text(now['words'], left, bar + 16, room, 13, True, WARN if now['wrong'] else MUTED)


def switch_pictures(s, x, y, w, h, top=None):
    """A Switch controller as it is right now, from the front, and from behind and above (top: its box), where ZL and ZR
    are."""
    import padnx
    ui = s.ui
    scene = pad_scene(s)
    look = padnx.live(s.c, ui, ui.active_pad, x, y, w, h, scene['pressed'], scene['axes'], scene['accent'])
    if top:  # the sticks cannot be seen from behind: only the triggers' axes, so a moving stick leaves this picture be
        axes = (0., 0., 0., 0., *list(scene['axes'])[4:6])
        padnx.draw(s.c, look['kind'], *top, scene['pressed'], axes, look['colours'], None, scene['accent'],
                   look['lights'], look['home'], view=(math.pi, -.62))
    s.c.new_path()
    return look


def paint_about(s, x, y, w, h):
    s.box(x, y, w, h, 16, (*BG[:3], .55))
    tall = 58
    brand.draw(s.c, brand.WORDMARK, x + w / 2 - brand.width(brand.WORDMARK, tall) / 2, y + h / 2 - tall * .85, tall,
               THEME.palette()['DARK'])
    ctext(s, brand.TAGLINE, x + w / 2, y + h / 2 + 34, 18, False, MUTED)


def paint_hub(s, x, y, w, h):
    ui = s.ui
    import padart
    scene = pad_scene(s)
    s.box(x, y, w, h, 16, (*BG[:3], .55))
    info = ui.controllers.link(ui.active_pad)
    if ui.controllers.is_ps5(ui.active_pad):
        ps5_pictures(s, info, (x + w * .36, y + h * .56, (h - 30) / 610), (x + w * .8, y + h * .5, (h - 30) / 610 * .6))
        s.text(pad_status(info), x + 20, y + 14, 420, 13, True, MUTED)
        return
    if ui.controllers.is_switch(ui.active_pad):
        switch_pictures(s, x + 10, y + 34, w * .62, h - 44, (x + w * .64, y + 40, w * .34, h * .62))
        s.text(pad_status(info), x + 20, y + 14, 420, 13, True, MUTED)
        return
    k = (h - 30) / 560
    padart.draw_front(s.c, x + w * .36, y + h * .53, k, **scene)
    padart.draw_rear(s.c, x + w * .8, y + h * .5, k * .62, scene['pressed'], scene['axes'], scene['accent'],
                     scene['shell'], info['link'])
    s.c.new_path()
    if ui.active_pad:
        s.text(pad_status(info), x + 20, y + 14, 360, 13, True, MUTED)
    else:
        s.text('No Controller', x + 20, y + 14, 360, 13, True, (1, .5, .45, 1))


def paint_glow(s):
    """The background of the full-screen view, kept as a picture: on a 4K screen the glow alone takes 130 ms to work out."""
    c = s.c
    size = (round(1280 * s.scale + 2 * s.origin[0]), round(720 * s.scale + 2 * s.origin[1]))
    key = (size, s.scale, tuple(ACCENT[:3]))
    if not s.glow or s.glow[0] != key:
        surface = c.get_target().create_similar(cairo.CONTENT_COLOR, *size)
        b = cairo.Context(surface)
        b.set_source_rgb(.012, .016, .028)
        b.paint()
        b.translate(*s.origin)
        b.scale(s.scale, s.scale)
        light = cairo.RadialGradient(470, 380, 40, 470, 400, 620)
        light.add_color_stop_rgba(0, *ACCENT[:3], .10)
        light.add_color_stop_rgba(1, *ACCENT[:3], 0)
        b.set_source(light)
        b.paint()
        s.glow = (key, surface)
    c.save()
    c.scale(1 / s.scale, 1 / s.scale)
    c.translate(-s.origin[0], -s.origin[1])
    c.set_source_surface(s.glow[1], 0, 0)
    c.get_source().set_filter(cairo.FILTER_NEAREST)
    c.set_operator(cairo.OPERATOR_SOURCE)
    c.paint()
    c.restore()


def paint_padview(s):
    """Full screen: the pad and nothing else. Every input is shown, none is acted on; holding − and + leaves (on a
    Joy-Con used alone, − and Capture or + and Home)."""
    ui = s.ui
    import padart
    c = s.c
    paint_glow(s)
    info = ui.controllers.link(ui.active_pad)
    p = PROFILES[ui.profile]
    if ui.controllers.is_switch(ui.active_pad):
        look = switch_pictures(s, 40, 64, 860, 590, (920, 110, 330, 300))
        state = look['state']
        sensors = next((x for x in state['sensors'] if x), None)
        if sensors:
            steer, pitch, turn = (math.degrees(v) for v in state['pose'] or (0, 0, 0))
            facts = [('Held', f'roll {steer:+.0f}°   tilt {pitch:+.0f}°   turn {-turn:+.0f}°'),
                     ('Turning', '   '.join(f'{round(v):d}°/s' for v in sensors['gyro'])),
                     ('Tilt', '   '.join(f'{v:.1f} g' for v in sensors['accel']))]
            for i, (label, value) in enumerate(facts):
                s.text(label, 930, 506 + i * 26, 90, 14, True, MUTED)
                s.text(value, 1020, 506 + i * 26, 240, 14, False, WHITE)
    elif ui.controllers.is_ps5(ui.active_pad):
        state = ps5_pictures(s, info, (470, 382, .8), (1060, 300, .44))
        if state:
            facts = [('Touch', '   '.join(f'{round(x * 100)} , {round(y * 100)}' for _, x, y in state['touches']) or '–'),
                     ('Turning', '   '.join(f'{round(v):d}°/s' for v in state['gyro'])),
                     ('Tilt', '   '.join(f'{v:.1f} g' for v in state['accel'])),
                     ('Headset', 'USB' if state['headphones'] else '–')]
            for i, (label, value) in enumerate(facts):
                s.text(label, 930, 506 + i * 26, 90, 14, True, MUTED)
                s.text(value, 1020, 506 + i * 26, 240, 14, False, WHITE)
    else:
        scene = pad_scene(s)
        padart.draw_front(c, 470, 372, .8, **scene)
        padart.draw_rear(c, 1060, 300, .44, scene['pressed'], scene['axes'], scene['accent'], scene['shell'],
                         info['link'])
    c.new_path()
    axes = list(ui.pad_state[1]) + [0] * (6 - len(ui.pad_state[1]))
    for i, (label, v) in enumerate(zip(p['page'].split(' / '), axes[4:6]) if p['page'] else ()):
        rtext(s, f'{label} {round(max(0, v) * 100)}%', 1000 + i * 150, 470, 14, True, MUTED, maxw=120)
    s.text((ui.controller_name or 'No Controller') + (' · ' + pad_status(info) if ui.active_pad else ''), 52, 40, 800,
           15, True, MUTED)
    held = ui.padview_hold
    progress = min(1, (GLib.get_monotonic_time() / 1e6 - held) / exit_seconds(ui)) if held else None
    x = 52
    for token in leave_names(ui.profile):
        x += padart.draw_glyph(c, token, x, 664, 30, (*RAISED[:3], 1), (*WHITE[:3], 1), ACCENT[:3],
                               progress if progress is not None else 0) + 10
    s.text('Leave', x + 6, 670, 400, 15, False, MUTED)
    if ui.controllers.is_switch(ui.active_pad):
        x += measure(s, 'Leave', 15) + 36
        x += padart.draw_glyph(c, 'Stick in', x, 664, 30, (*RAISED[:3], 1), (*WHITE[:3], 1), ACCENT[:3])
        c.new_path()
        s.text('Point at the screen, press the stick', x + 10, 670, 600, 15, False, MUTED)


# ----- while a game or Steam opens -----
def paint_splash(s, splash):
    now = splash.now
    game, system = now['game'], now['system']
    backdrop(s)
    if game:
        wide = s.pic(art_of(game, 'fanart', 'screenshots'), True)
        if wide:
            s.image(wide, 0, 0, 1280, 720)
            s.c.set_source_rgba(*bg(.74))
            s.c.paint()
        pic = s.pic(art_of(game, 'covers', 'miximages'), True) or s.pic(s.ui.consoles.icon(system), False)
        if pic:
            s.image(pic, 490, 96, 300, 330, 14, contain=True)
    else:
        glyph(s, 'steam', 565, 180, 150, WHITE)

    def middle(text, y, size, bold, col):
        tw = min(1120, measure(s, text, size, bold))
        s.text(text, 640 - tw / 2, y, tw + 12, size, bold, col, lines=1)
    middle(now['name'], 448, 34, True, WHITE)
    if now['ready']:  # seen for a moment when the game goes away
        return
    middle('Starting…', 500, 20, False, MUTED)
    x = (time.monotonic() * .8) % 1
    s.box(480, 552, 320, 6, 3, (*WHITE[:3], .16))
    clip(s, 480, 552, 320, 6)
    s.box(480 - 110 + x * 430, 552, 110, 6, 3, ACCENT)
    s.c.restore()
    brand.draw(s.c, brand.WORDMARK, 640 - brand.width(brand.WORDMARK, 20) / 2, 668, 20, THEME.palette()['DARK'], .85)
    if splash.slow():
        middle('Still loading', 584, 17, False, WHITE)
        p = PROFILES[s.ui.profile]
        words = 'Hold «{}» and «{}» to cancel'.format(*leave_names(s.ui.profile))
        key_words(s, words, 640 - key_words_width(s, words, 15) / 2, 612, 15, False, MUTED)
    if now.get('note'):
        middle(now['note'], 638, 16, True, WHITE)


# ----- the Consoles tab and a Game's sheets -----
def console_layout():
    """(width, height of the picture, height) of a console's card, and the space between two."""
    w = (1200 - 14 * (CONSOLE_COLS - 1)) / CONSOLE_COLS
    return w, 152, 152 + round(60 * text_room()), 14


def console_card(s, key, x, y, w, art, h, selected):
    """A console's avatar with its name and how many games there are."""
    ui = s.ui
    many = len(ui.groups.get(key, {}).get('games', []))
    s.box(x, y, w, h, 14, SEL if selected else CARD)
    icon = s.pic(ui.consoles.icon(key), False)
    s.c.save()
    s.box(x, y, w, h, 14, None)
    s.c.clip()
    if icon:
        s.image(icon, x, y, w, art, 0, rise=.62)
    else:
        glyph(s, 'consoles', x + w / 2 - 28, y + art / 2 - 28, 56, MUTED)
    if not many:
        s.box(x, y, w, art, 0, scrim(.45))
    s.c.restore()
    name = ui.console_name(key)
    size = 13 if measure(s, name, 15, True) > w - 22 else 15
    two = measure(s, name, size, True) > w - 22
    s.text(name, x + 12, y + art + (4 if two else 9), w - 20, size, True, lines=2)
    s.text('  ·  '.join(filter(None, (f'{many:,} Game' + ('' if many == 1 else 's') if many else 'No Games', ui.consoles.value(key, 'year')))),
           x + 12, y + art + (39 if two else 32) * text_room(), w - 20, 12, col=MUTED)
    if selected:
        ring(s, x, y, w, h, 14)
    else:
        s.box(x, y, w, h, 14, (*DIM[:3], .35), 1)


def paint_consoles(s, active=True):
    ui, sh = s.ui, s.ui.shell
    backdrop(s)
    top_bar(s, 'consoles')
    focus = active and sh.top_on != 'consoles'
    w, art, h, gap = console_layout()
    places, heads, y = [], [], 0
    for title, keys in sh.console_sections():
        heads.append((title, f'{len(keys)}', y))
        y += 36
        for i, key in enumerate(keys):
            places.append((key, 40 + i % CONSOLE_COLS * (w + gap), y + i // CONSOLE_COLS * (h + gap)))
        y += -(-len(keys) // CONSOLE_COLS) * (h + gap) + 14
    at = next((top for key, _, top in places if key == sh.con_key), 0)
    view = 660 - 78
    oy = sh.ease('con_y', max(0, min(at - 36 - (view - h - 36) * .35, y - view)) if at > 40 else 0)
    clip(s, 0, 72, 1280, 648)
    for title, many, top in heads:
        if -40 < top - oy < 720:
            s.box(42, 84 + top - oy, 3.5, 19, 1.7, ACCENT)
            s.text(title, 56, 82 + top - oy, 600, 18, True)
            s.text(many, 66 + measure(s, title, 18, True), 85 + top - oy, 100, 15, col=MUTED)
    for key, x, top in places:
        top += 82 - oy
        if 72 - h < top < 720:
            console_card(s, key, x, top, w, art, h, focus and key == sh.con_key)
            hit(s, x, top, w, h, 'console', key)
    s.c.restore()
    if not places:
        s.text('No Consoles', 56, 260, 800, 30, True)
    fill_gradient(s, 0, 656, 1280, 64, 0, 656, 0, 676, [(0, bg(0)), (1, bg(1))])
    if active:
        button_bar(s, *ALL_BUTTONS)


SHEET_TITLES = {'launch-mode': 'Not Installed', 'card-matches': 'Choose Match',
                'edit-meta': 'Edit Details', 'card-details': 'Game Info', 'properties': 'Game Options'}


def paint_mini(s, active=True):
    """A page's own menu (page_menus.py): rows of the Control Center in a panel at the right, over the page."""
    ui, sh = s.ui, s.ui.shell
    live, s.live_hints = s.live_hints, False
    paint_base(s, sh.mini, False)
    s.live_hints = live
    dim(s, .55)
    s.hits = []
    hit(s, 0, 0, 1280, 720, 'outside')
    rows = sh.settings_rows()
    sh.find_row(rows)
    page = sh.stack[-1]
    top = 170 if page.get('paint') == 'console' else 0
    sh.set_row = max(0, min(sh.set_row, len(rows) - 1))
    tall = [row_height(r) for r in rows]
    total = sum(tall)
    w = 640
    x, h = 1280 - w - 20, min(680, 76 + top + total + 46)
    y = 700 - h
    s.box(x, y, w, h, 24, PANEL)
    if len(sh.stack) > 1:
        s.text('  ›  '.join(p['title'] for p in sh.stack[:-1]), x + 26, y + 14, w - 52, 13, True, MUTED, lines=1)
    size = 23
    while size > 16 and measure(s, page['title'], size, True) > w - 56:
        size -= 1
    s.text(page['title'], x + 25, y + (32 if len(sh.stack) > 1 else 24), w - 50, size, True, lines=1)
    if top:
        paint_console(s, page['console'], x + 12, y + 70, w - 24, top - 8)
    head = y + 70 + top
    view = y + h - 44 - head
    oy = sh.ease('set_y', max(0, min(sum(tall[:sh.set_row]) - view * .45, total - view)))
    clip(s, x, head, w, view)
    ry, at = head - oy, (head, 62)
    for i, r in enumerate(rows):
        if head - tall[i] < ry < head + view:
            on = active and i == sh.set_row
            paint_row(s, r, x + 12, ry, w - 24, tall[i], on, ('setrow', i), adjusting=sh.set_adjust and on)
            at = (ry, tall[i]) if on else at
        ry += tall[i]
    s.c.restore()
    if total > view + 1:
        bar = max(40, view * view / total)
        s.box(x + w - 8, head + (view - bar) * oy / (total - view), 4, bar, 2, (*MUTED[:3], .5))
    if active:
        button_bar(s, 'accept', 'back', *(('move', 'sideways') if sh.set_adjust else ('help',) if sh.tooltip() else ()), y=y + h - 30, x=x + 24, force=True)
        if t := sh.tip_open():
            control_paint.tip(s, t, x + 32, w - 56, at)


def paint_sheet(s):
    """A Game's options, over the page they were opened from: the same rows, buttons and holds as Settings."""
    ui = s.ui
    kind = ui.overlay
    dim(s, .6)
    s.hits = []
    hit(s, 0, 0, 1280, 720, 'outside')
    x, y, w, h = 580, 20, 680, 680
    s.box(x, y, w, h, 28, PANEL)
    if kind == 'launch-mode':
        system, game = ui.launch_subject
    elif kind in ('card-details', 'edit-meta', 'card-matches'):
        system, game = ui.card_subject()
    else:
        system, game = ui.subject()
    info = kind == 'card-details'
    size = 150 if info else 84
    pic = s.pic(art_of(game, 'covers', 'miximages', 'screenshots'), False) or s.pic(
        s.ui.consoles.icon(system), False)
    s.box(x + 24, y + 24, size, size, 12, CARD)
    if pic:
        s.image(pic, x + 24, y + 24, size, size, 12, contain=True)
    tx, tw = x + 44 + size, w - size - 68
    s.text(SHEET_TITLES.get(kind, '').upper(), tx, y + 26, tw, 12, True, ACCENT)
    s.text(game.get('name', ''), tx, y + 44, tw, 24, True, lines=1)
    if info:
        facts = [game.get('year'), game.get('genre'), game.get('developer')]
        facts += [f"Players {game['players']}"] if game.get('players') else []
        facts += [f"Rated {game['rating']}"] if game.get('rating') else []
        s.text('  ·  '.join(dict.fromkeys(filter(None, facts))), tx, y + 80, tw, 14, col=MUTED, lines=2)
        job = ui.card_downloads.job
        if job and job.key == title_id(system, game):
            s.text(job.status, tx, y + 130, tw, 14, True, ACCENT, lines=2)
        s.text(' '.join(game.get('description', '').split()) or 'No Description',
               x + 26, y + 190, w - 52, 15, lines=8)
        top = y + 376
    else:
        s.text({'properties': ui.storage_status(system, game), 'edit-meta': ''}.get(
            kind, ui.console_name(system)), tx, y + 80, tw, 14, col=MUTED)
        top = y + 124
    rows = ui.sheet_rows()
    ui.cursor = max(0, min(ui.cursor, len(rows) - 1))
    view = y + h - 44 - top
    total = sum(row_height(r) for r in rows)
    focus = sum(row_height(r) for r in rows[:ui.cursor])
    oy = max(0, min(focus - view * .45, total - view))
    clip(s, x, top, w, view)
    ry, at = top - oy, (top, 62)
    for i, r in enumerate(rows):
        rh = row_height(r)
        if top - rh < ry < top + view:
            paint_row(s, r, x + 16, ry, w - 32, rh, i == ui.cursor, ('choice', i))
        at = (ry, rh) if i == ui.cursor else at
        ry += rh
    s.c.restore()
    if total > view:
        bar = max(40, view * view / total)
        s.box(x + w - 10, top + (view - bar) * oy / (total - view), 4, bar, 2, (*MUTED[:3], .5))
    button_bar(s, 'accept', 'back', *(('help',) if ui.shell.tooltip() else ()), y=y + h - 30, x=x + 26, force=True)
    if t := ui.shell.tip_open():
        control_paint.tip(s, t, x + 36, w - 64, at)


import control_paint  # noqa: E402
import people_paint  # noqa: E402  (it draws with the helpers above)
