"""Drawing for user profiles: avatars, "Who's playing?", and the page for a button sequence."""
import math

import brand
import padart
import shell_paint as P
from gamepad import PROFILES, SWAPPED
from people_pages import AVATAR_COLORS

NAMES = {11: '▲', 12: '▼', 13: '◀', 14: '▶'}


def avatar(s, person, x, y, size):
    """A round picture: a file, a symbol, or the first letter of the name."""
    a, c = person['avatar'], s.c
    col = AVATAR_COLORS.get(a.get('color'), AVATAR_COLORS['Cyan'])
    picture = s.pic(a['picture'], size > 80) if a.get('picture') else None
    c.save()
    c.new_path()
    c.arc(x + size / 2, y + size / 2, size / 2, 0, 2 * math.pi)
    c.clip()
    c.set_source_rgb(*col)
    c.paint()
    if picture:
        s.image(picture, x, y, size, size)
    c.restore()
    c.new_path()
    if picture:
        return
    kind = a.get('symbol', 'Initial')
    if kind == 'Initial':
        letter = (person['name'] or '?')[0].upper()
        scale, s.tscale = s.tscale, 1
        P.ctext(s, letter, x + size / 2, y + size * .5 - size * .5 * .62, size * .5, True, (1, 1, 1, 1))
        s.tscale = scale
    else:
        symbol(s, kind, x + size * .24, y + size * .24, size * .52)


def symbol(s, kind, x, y, size):
    if kind in ('Star', 'Bolt', 'Moon', 'Leaf', 'Controller'):
        P.glyph(s, {'Star': 'star', 'Bolt': 'bolt', 'Moon': 'moon', 'Leaf': 'leaf', 'Controller': 'controllers'}[kind], x, y, size, (1, 1, 1, 1))
        return
    c = s.c
    c.save()
    c.new_path()
    c.translate(x, y)
    c.scale(size / 24, size / 24)
    c.set_source_rgb(1, 1, 1)
    c.set_line_width(2)
    c.set_line_cap(1)
    c.set_line_join(1)

    def shape(*pts):
        c.move_to(*pts[0])
        for p in pts[1:]:
            c.line_to(*p) if len(p) == 2 else c.curve_to(*p)
        c.close_path()
        c.fill()

    def hole(px, py, r):
        c.save()
        c.set_source_rgba(0, 0, 0, .55)
        c.arc(px, py, r, 0, 2 * math.pi)
        c.fill()
        c.restore()
    if kind == 'Heart':
        shape((12, 22), (-3, 12, 1, 2, 7, 2), (10, 2, 12, 5, 12, 6.5), (12, 5, 14, 2, 17, 2), (23, 2, 27, 12, 12, 22))
    elif kind == 'Sun':
        c.arc(12, 12, 5, 0, 2 * math.pi)
        c.fill()
        for i in range(8):
            a = i * math.pi / 4
            c.move_to(12 + 8 * math.cos(a), 12 + 8 * math.sin(a))
            c.line_to(12 + 11 * math.cos(a), 12 + 11 * math.sin(a))
            c.stroke()
    elif kind == 'Flame':
        shape((12, 1), (13, 7, 20, 9, 20, 15.5), (20, 20, 16.5, 23, 12, 23), (7.5, 23, 4, 20, 4, 15.5), (4, 12, 6, 10, 7, 7.5),
              (8, 10, 9, 10.5, 10, 10.5), (9, 7, 10, 3, 12, 1))
    elif kind == 'Crown':
        shape((2, 6), (7.5, 11), (12, 3), (16.5, 11), (22, 6), (20, 20), (4, 20))
    elif kind == 'Diamond':
        shape((6, 3), (18, 3), (23, 9.5), (12, 22), (1, 9.5))
        c.set_source_rgba(0, 0, 0, .3)
        c.set_line_width(1.2)
        c.move_to(1, 9.5)
        c.line_to(23, 9.5)
        c.stroke()
    elif kind == 'Rocket':
        shape((12, 0), (18, 5, 17.5, 12, 16, 18), (8, 18), (6.5, 12, 6, 5, 12, 0))
        shape((7, 11), (2.5, 16), (3.5, 21), (8, 18))
        shape((17, 11), (21.5, 16), (20.5, 21), (16, 18))
        shape((10, 19.5), (14, 19.5), (12, 24))
        hole(12, 8.5, 2)
    elif kind == 'Planet':
        c.arc(12, 12, 6.5, 0, 2 * math.pi)
        c.fill()
        c.save()
        c.translate(12, 12)
        c.rotate(-.45)
        c.scale(1, .34)
        c.arc(0, 0, 11.5, -.55, math.pi + .55)
        c.restore()
        c.stroke()
    elif kind == 'Ghost':
        shape((3, 22), (3, 11), (3, -2, 21, -2, 21, 11), (21, 22), (18, 19.5), (15, 22), (12, 19.5), (9, 22), (6, 19.5))
        hole(9, 10, 1.7)
        hole(15, 10, 1.7)
    elif kind == 'Cat':
        shape((3, 2), (8.5, 6), (10.5, 5.5, 13.5, 5.5, 15.5, 6), (21, 2), (22, 13), (22, 19, 17, 22, 12, 22), (7, 22, 2, 19, 2, 13))
        hole(8.3, 13, 1.6)
        hole(15.7, 13, 1.6)
    c.restore()
    c.new_path()


def paint_signin(s, active=True):
    ui, sh = s.ui, s.ui.shell
    P.backdrop(s)
    crowd, state = sh.people, sh.signin or {'cursor': 0, 'first': False}
    brand.draw(s.c, brand.SYMBOL, 621, 66, 38, P.THEME.palette()['DARK'])
    P.ctext(s, "Who's playing?", 640, 124, 34, True)
    n = len(crowd.list)
    many = n > 6
    size, gap, per = (104, 176, 6) if many else (140, 196, 6)
    present = {pad.key for pad in ui.controllers.connected}
    for i, p in enumerate(crowd.list):
        line = i // per
        count = min(per, n - line * per)
        cx = 640 + (i % per - (count - 1) / 2) * gap
        y = (206 + line * 206) if many else 262
        on = active and i == state['cursor']
        if on:
            c = s.c
            c.new_path()
            c.arc(cx, y + size / 2, size / 2 + 8, 0, 2 * math.pi)
            s.source(P.FOCUS)
            c.set_line_width(4)
            c.stroke()
        avatar(s, p, cx - size / 2, y, size)
        P.ctext(s, p['name'], cx, y + size + 18, 20, True, P.WHITE if on else P.MUTED)
        now = not state['first'] and p['id'] == crowd.current
        if now:
            P.ctext(s, 'Current profile', cx, y + size + 46, 14, True, P.ACCENT)
        marks = [k for k, show in (('security', crowd.lock(p['id']).is_set), ('controllers', any(r['key'] in present for r in p['pads']))) if show]
        mx = cx - (len(marks) * 26 - 6) / 2
        for k, mark in enumerate(marks):
            P.glyph(s, mark, mx + k * 26, y + size + (68 if now else 50), 20, P.MUTED)
        P.hit(s, cx - size / 2 - 10, y - 10, size + 20, size + 90, 'person', i)
    P.button_bar(s, 'accept', *(() if state['first'] else ('back',)), force=True)


def token(profile, button):
    """How a button of the sequence is called on this controller."""
    if button in NAMES:
        return NAMES[button]
    p = PROFILES[profile]
    swap = profile in SWAPPED
    known = {0: p['back'] if swap else p['accept'], 1: p['accept'] if swap else p['back'], 2: p['alt'], 3: p['consoles']}
    for names, numbers in ((p['shoulder'], (9, 10)), (p['page'], (17, 18))):
        known.update(zip(numbers, names.split(' / ')))
    return known.get(button) or {17: 'ZL', 18: 'ZR'}[button]  # pressed on another controller than the one in use


def paint_lock(s):
    """A button sequence. What is pressed shows only while a new one is chosen."""
    ui, lock = s.ui, s.ui.shell.lock
    if not lock:
        return
    P.dim(s, .7)
    s.box(310, 190, 660, 330, 22, P.PANEL)
    avatar(s, lock['person'], 342, 218, 56)
    s.text(lock['title'], 416, 220, 530, 23, True, lines=1)
    s.text(lock['person']['name'], 416, 252, 530, 16, col=P.MUTED)
    pressed = lock['pressed']
    step = 46
    x = 640 - len(pressed) * step / 2
    for i, button in enumerate(pressed):
        cx = x + i * step + step / 2
        if lock['show']:
            name = token(ui.profile, button)
            w = P.measure(s, name, 18, True)
            if name in padart.POSITION:
                P.key_glyphs(s, name, cx - 20, 330, 40)
            else:
                s.box(cx - 20, 330, 40, 40, 12, P.RAISED)
                s.text(name, cx - w / 2, 338, w + 4, 18, True)
        else:
            s.box(cx - 9, 341, 18, 18, 9, P.ACCENT)
    if not pressed:
        P.ctext(s, lock['text'], 640, 338, 19, False, P.MUTED)
    p = PROFILES[ui.profile]
    live, s.live_hints = s.live_hints, False  # the buttons below must not light up with what is pressed
    x = 342
    for name, label in (('more', 'Done'), ('view', 'Start over'), ('guide', 'Cancel')):  # every other button can be part of it
        w = P.measure(s, label, 16, True) + 66
        s.box(x, 456, w, 42, 11, P.RAISED)
        P.key_glyphs(s, p[name], x + 14, 465)
        s.text(label, x + 48, 466, w, 16, True)
        x += w + 12
    s.live_hints = live
    s.box(38, 672, 60, 40, 12, P.PANEL)
    P.who(s, 52, 682)


def paint_person(s, person, x, y, w, h):
    s.box(x, y, w, h, 16, P.CARD)
    avatar(s, person, x + 22, y + (h - 86) / 2, 86)
    s.text(person['name'], x + 128, y + h / 2 - 31, w - 150, 26, True)
    s.text('Administrator' if person['admin'] else 'Standard profile', x + 128, y + h / 2 + 6, w - 150, 16, col=P.MUTED)
