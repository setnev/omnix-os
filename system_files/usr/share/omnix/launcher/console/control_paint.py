"""Drawing for the Control Center: the list at the left, Overview, and the live readings of Performance."""
import math
import time

import cairo
import brand
import control_center as C
import shell_paint as P
from gi.repository import GLib
from pages import CATEGORIES, ICONS

RAIL, RAIL_ROW, INNER = 117, 42, 31


def panel(s, x, y, w, h, r=14, strong=False):
    P.fill_gradient(s, x, y, w, h, x, y, x, y + h, [(0, (*P.CARD[:3], .95 if strong else .72)), (1, (*P.PANEL[:3], .9))], r)
    s.box(x, y, w, h, r, (*P.DIM[:3], .34), 1)


def rail(s, focus_here):
    """Overview and the two groups. Only the group in use shows its categories."""
    sh = s.ui.shell
    folded = sh.folded
    inner_row = INNER if len(sh.groups) < 3 else 28  # room for the third group
    if not folded:
        P.spaced(s, 'CONTROL CENTER', 54, 88, 13, 2.2, P.MUTED)
    s.text('»' if folded else '«', 62 if folded else 308, 82, 24, 20, True, P.MUTED)
    P.hit(s, 44 if folded else 296, 76, 40, 32, 'fold', None)
    now = None if sh.overview else CATEGORIES[sh.cat][0]
    y = RAIL
    beside = []

    def line(icon, label, at, on, inner, kind, value, arrow=None):
        lit = on and sh.set_focus == 'cats' and focus_here
        x, h = (62, inner_row - 2) if inner else (40, RAIL_ROW - 4)
        if folded:  # only the icon; the name of the one with the focus stands beside it, above the page
            if on:
                s.box(44, y, 44, h, 9, P.FOCUS if lit else P.SEL)
            col = P.INK if lit else P.WHITE if on or at else P.MUTED
            size = 18 if inner else 22
            P.glyph(s, icon, 66 - size / 2, y + (h - size) / 2, size, col)
            if lit:
                beside.append((label, y, h))
            P.hit(s, 40, y, 54, h, kind, value)
            return
        if on:
            s.box(x, y, 330 - x, h, 9, P.FOCUS if lit else P.SEL)
            if not lit:
                s.box(x, y + 6, 4, h - 12, 2, P.ACCENT)
        col = P.INK if lit else P.WHITE if on or at else P.MUTED
        P.glyph(s, icon, x + 14, y + (6 if inner else 8), 18 if inner else 22, col)
        s.text(label, x + (44 if inner else 50), y + (5 if inner else 8), 330 - x - 70, 15 if inner else 17, True, col)
        if arrow:
            s.text(arrow, 306, y + 7, 18, 18, True, col)
        P.hit(s, 40, y, 290, h, kind, value)

    top = sh.overview and sh.set_focus == 'cats'
    line('grid', 'Overview', False, sh.overview and sh.rail_at is None, False, 'overview', None)
    y += RAIL_ROW + 6
    for i, (_, label, icon, some) in enumerate(sh.groups):
        here = any(key == now for key, _ in some)
        line(icon, label, here, top and sh.rail_at == i, False, 'group', i, '⌄' if here else '›')
        y += RAIL_ROW
        if here:
            for key, name in some:
                line(ICONS.get(key, key), name, False, key == now, True, 'cat', sh.category(key))
                y += inner_row
            y += 4
    s.box(95 if folded else 343, 92, 1, 572, 0, (*P.DIM[:3], .25))
    return beside[0] if beside else None


def rail_name(s, found):
    """The name beside a folded list; drawn after the page, so that it stands above it."""
    label, y, h = found
    w = P.measure(s, label, 15, True) + 28
    s.box(96, y - 1, w, h + 2, 9, (*P.RAISED[:3], 1))
    s.box(96, y - 1, w, h + 2, 9, P.ACCENT, 1.4)
    s.text(label, 110, y + h / 2 - 11, w, 15, True)


def overview(s, focus_here):
    sh = s.ui.shell
    names, places = dict(CATEGORIES), C.spots()
    at = sh.over_at if focus_here and sh.set_focus == 'over' else None
    s.text('Control Center', C.X, 80, 500, 28, True)
    hero(s, places['hero'], at == 'hero')
    facts(s, places, at)
    for i, (_, label, icon, some) in enumerate(C.GROUPS[:2]):
        x, y, w, h = C.group_box(i)
        panel(s, x, y, w, h)
        if focus_here and sh.set_focus == 'cats' and sh.rail_at == i:  # its title has the focus, at the left
            s.box(x, y, w, h, 14, P.ACCENT, 1.8)
        P.glyph(s, icon, x + 16, y + 9, 20, P.ACCENT)
        s.text(label, x + 46, y + 9, w - 60, 15, True)
        for key, _ in some:
            bx, by, bw, bh = places[key]
            on = at == key
            if on:
                s.box(bx, by, bw, bh, 9, P.FOCUS)
            col = P.INK if on else P.WHITE
            P.glyph(s, ICONS.get(key, key), bx + 11, by + 10, 20, col)
            s.text(names[key], bx + 44, by + 2, bw - 68, 15, True, col)
            s.text(sh.overview_state(key), bx + 44, by + 21, bw - 68, 12, False, (*P.INK[:3], .8) if on else P.MUTED)
            s.text('›', bx + bw - 18, by + 7, 14, 20, False, col if on else P.MUTED)
            P.hit(s, bx, by, bw, bh, 'overitem', key)


def tip(s, words, x, w, row):
    """The Advanced Tooltip next to its row (top, height): name and state, a sentence or two, then facts. Y opens, any button closes it."""
    title, state, text, facts = words
    room = w - 44
    big = s.tscale
    lines = P.lines_of(s, text, 15, room - 6, 7) if text else 0
    names = min(room * .42, max([P.measure(s, name, 14) for name, _ in facts], default=0) + 24)
    tall = [21 * big * P.lines_of(s, str(value), 14, room - names - 6, 3) + 5 for _, value in facts]
    h = 50 * big + (lines * 21 * big + 8 if lines else 0) + (sum(tall) + 10 if facts else 0)
    top = row[0] + row[1]
    if top + h > 672:
        top = row[0] - h - 4 if row[0] - h - 4 >= 24 else max(24, 672 - h)
    s.box(x - 5, top - 3, w + 10, h + 12, 17, (0, 0, 0, .34))  # a shadow, so that it stands above the page
    s.box(x, top, w, h, 13, (*P.RAISED[:3], 1))
    s.box(x, top, w, h, 13, P.ACCENT, 1.5)
    side = min(room * .5, P.measure(s, state, 15, True)) if state else 0
    s.text(title, x + 22, top + 14, room - side - 14, 17, True, lines=1)
    if state:
        P.rtext(s, state, x + w - 22, top + 16, 15, True, P.ACCENT, maxw=room * .5)
    y = top + 44 * big
    if lines:
        s.text(text, x + 22, y, room, 15, False, (*P.WHITE[:3], .82), lines=7)
        y += lines * 21 * big + 8
    if facts:
        s.box(x + 22, y, room, 1, 0, (*P.MUTED[:3], .35))
        y += 9
    for (name, value), high in zip(facts, tall):
        s.text(name, x + 22, y, names, 14, False, P.MUTED, lines=1)
        s.text(str(value), x + 22 + names, y, room - names, 14, True, lines=3)
        y += high


def hero(s, button, on):
    sh, c = s.ui.shell, s.c
    dark = P.THEME.palette()['DARK']
    x, y, w, h = C.HERO
    panel(s, x, y, w, h, 16, True)
    c.save()
    s.box(x, y, w, h, 16, None)
    c.clip()
    glow = cairo.RadialGradient(x + w - 130, y + h / 2, 10, x + w - 130, y + h / 2, 250)
    glow.add_color_stop_rgba(0, *P.ACCENT[:3], .26)
    glow.add_color_stop_rgba(1, *P.ACCENT[:3], 0)
    c.set_source(glow)
    c.paint()
    brand.draw(c, brand.SYMBOL, x + w - 130 - brand.width(brand.SYMBOL, 120) / 2, y + (h - 120) / 2, 120, dark)
    c.restore()
    c.new_path()
    brand.draw(c, brand.WORDMARK, x + 27, y + 22, 13, dark)
    s.text(brand.MODEL, x + 25, y + 38, 260, 34, True)
    icon, words, fine = sh.readiness()
    P.glyph(s, icon, x + 27, y + 91, 18, P.ACCENT if fine else P.WARN)
    s.text(words, x + 54, y + 90, 300, 16, True, P.WHITE if fine else P.WARN)
    bx, by, bw, bh = button
    s.box(bx, by, bw, bh, 11, P.FOCUS if on else (*P.RAISED[:3], .9))
    if not on:
        s.box(bx, by, bw, bh, 11, (*P.ACCENT[:3], .8), 1.5)
    col = P.INK if on else P.WHITE
    P.glyph(s, 'performance', bx + 14, by + 10, 22, col)
    s.text('Performance', bx + 46, by + 11, bw - 52, 16, True, col)
    s.text(sh.overview_state('performance'), bx + bw + 16, by + 12, 160, 14, False, P.MUTED)
    P.hit(s, *button, 'overitem', 'hero')


def facts(s, places, at):
    ui, sh = s.ui, s.ui.shell
    info = ui.controllers.link(ui.active_pad) if ui.active_pad else None
    charge = info['battery'] if info else None
    pad = f'{charge} %' if charge is not None else info['link'] if info else 'Not Connected'
    values = {'storage': ('Free Storage', sh.overview_state('storage').removesuffix(' free')),
              'controllers': ('Controller Battery' if charge is not None else 'Controller', pad),
              'display': ('Display', sh.screen_words())}
    for key, (label, value) in values.items():
        x, y, w, h = places['card.' + key]
        on = at == 'card.' + key
        panel(s, x, y, w, h, 12)
        if on:
            s.box(x, y, w, h, 12, P.FOCUS)
        col, soft = (P.INK, (*P.INK[:3], .8)) if on else (P.WHITE, P.MUTED)
        P.glyph(s, key, x + 18, y + 16, 28, col)
        s.text(label, x + 64, y + 7, 180, 13, False, soft)
        s.text(value, x + 64, y + 25, 200, 21, True, col)
        if key == 'controllers' and charge is not None:
            bx = x + 78 + P.measure(s, value, 21, True)
            s.box(bx, y + 31, 34, 16, 4, col, 1.5)
            s.box(bx + 35.5, y + 36, 3, 6, 1, col)
            s.box(bx + 3, y + 34, max(2, 28 * min(100, charge) / 100), 10, 2, col if on else P.ACCENT if charge > 15 else P.WARN)
        s.text('›', x + w - 24, y + 14, 16, 22, False, soft)
        P.hit(s, x, y, w, h, 'overitem', 'card.' + key)


# ----- Performance: what the graphics and the memory do right now -----
def readings(s, x, y, w, h):
    sh, sys = s.ui.shell, s.ui.shell.sys
    if P.time_due(sh):
        sh.perf_at = GLib.get_monotonic_time()
        sys.perf = sys.sample_perf()
    keep_going(s)
    past, perf = list(sys.perf_past), sys.perf or {}
    each = (w - 2 * 12) / 3
    top = sh.profiles.ceiling
    for i, (icon, label, value, key, low, high) in enumerate((
            ('chip', 'GPU Temperature', perf.get('gpu_temp'), 'temp', 30, 95),
            ('performance', 'GPU Speed', perf.get('gpu_clock'), 'mhz', 0, top),
            ('layers', 'Memory Used', (perf.get('ram') or '').split(' / ')[0] and perf['ram'].split(' / ')[0] + ' GiB', 'ram', 0, None))):
        px = x + i * (each + 12)
        panel(s, px, y, each, h)
        P.glyph(s, icon, px + 16, y + 15, 28, P.ACCENT)
        s.text(label, px + 60, y + 9, each - 70, 13, False, P.MUTED)
        s.text(value or 'Not Available', px + 60, y + 27, each - 70, 22 if value else 16, True, P.WHITE if value else P.MUTED)
        seen = [p[key] for p in past if p.get(key) is not None]
        if not value or not seen:
            continue
        high = high or past[-1].get('ram_total') or 1
        part = lambda v: max(0, min(1, (v - low) / max(1e-9, high - low)))
        gx, gy, gw, gh = px + 16, y + 62, each - 32, h - 76
        if key == 'temp':
            curve(s, gx, gy, gw, gh, [part(v) for v in seen], sys.perf_past.maxlen)
        elif key == 'ram':
            n = sys.perf_past.maxlen
            bar = gw / n
            for j, v in enumerate(seen):
                tall = max(2, gh * part(v))
                s.box(gx + (n - len(seen) + j) * bar, gy + gh - tall, bar - 2, tall, 1.5, (*P.ACCENT[:3], .45 + .5 * j / len(seen)))
        else:
            s.box(gx, gy + gh - 14, gw, 10, 5, (*P.MUTED[:3], .22))
            s.box(gx, gy + gh - 14, max(10, gw * part(seen[-1])), 10, 5, P.ACCENT)


def curve(s, x, y, w, h, values, room):
    c = s.c
    each = w / (room - 1)
    points = [(x + (room - len(values) + i) * each, y + h - h * v) for i, v in enumerate(values)]
    if len(points) < 2:
        points = [(x + w - each, points[0][1]), points[0]]
    c.save()
    c.new_path()
    c.move_to(points[0][0], y + h)
    for p in points:
        c.line_to(*p)
    c.line_to(points[-1][0], y + h)
    c.close_path()
    shade = cairo.LinearGradient(0, y, 0, y + h)
    shade.add_color_stop_rgba(0, *P.ACCENT[:3], .5)
    shade.add_color_stop_rgba(1, *P.ACCENT[:3], .04)
    c.set_source(shade)
    c.fill()
    c.move_to(*points[0])
    for p in points[1:]:
        c.line_to(*p)
    c.set_source_rgba(*P.ACCENT[:3], 1)
    c.set_line_width(2)
    c.set_line_join(cairo.LINE_JOIN_ROUND)
    c.stroke()
    c.restore()


def keep_going(s):
    """Draw again in a second, for as long as the readings are on screen and nothing is played over them."""
    ui, sh = s.ui, s.ui.shell
    if sh.perf_timer or ui.behind():
        return

    def again():
        sh.perf_timer = 0
        if ui.overlay == 'sysset':
            ui.area.queue_draw()
        return False
    sh.perf_timer = GLib.timeout_add(1000, again)


# ----- Storage: what the drive is filled with -----
def storage(s, x, y, w, h):
    ui, sh = s.ui, s.ui.shell
    st = sh.sys.storage
    panel(s, x, y, w, h)
    P.glyph(s, 'storage', x + 18, y + 17, 32, P.ACCENT)
    if not st:
        s.text('Reading…', x + 68, y + 22, 300, 20, True, P.MUTED)
        return
    size = P.human_size
    s.text(size(st['free']) + ' free', x + 68, y + 9, 360, 24, True)
    s.text('of ' + size(st['total']) + ' on This Console', x + 68, y + 41, 360, 13, False, P.MUTED)
    with ui.storage.mutex:
        games = sum(rec.get('bytes', 0) for _, rec in ui.storage.entries.values())
    saves = sum(v['size'] for v in sh.saves or [])
    games = min(games, st['used'])
    saves = min(saves, st['used'] - games)
    parts = [('Installed Games', games, P.ACCENT), ('Save Data', saves, P.GOLD),
             ('System & Other', st['used'] - games - saves, (*P.MUTED[:3], .75)), ('Free', st['free'], (*P.MUTED[:3], .2))]
    drives = sh.drives_label()
    bad = 'Not Connected' in drives
    if sh.drive_list:
        words = 'Network Drives: ' + ('connected' if not bad else drives)
        P.rtext(s, words, x + w - 18, y + 16, 14, True, P.WARN if bad else P.MUTED, maxw=360)
        if bad:
            P.glyph(s, 'warning', x + w - 44 - min(360, P.measure(s, words, 14, True)), y + 15, 18, P.WARN)
    bx, by, bw, total = x + 18, y + 68, w - 36, max(1, st['total'])
    s.c.save()
    s.box(bx, by, bw, 18, 9, None)
    s.c.clip()
    at = bx
    for _, amount, col in parts:
        wide = bw * amount / total
        if amount:
            wide = max(wide, 3)  # what is there can be seen, however little
        s.box(at, by, wide + .5, 18, 0, col)
        at += wide
    s.c.restore()
    s.c.new_path()
    at = bx
    for label, amount, col in parts[:3]:
        s.box(at, y + 101, 11, 11, 3, col)
        words = f'{label}  {size(amount)}'
        s.text(words, at + 18, y + 97, 300, 13, False, P.MUTED)
        at += 18 + P.measure(s, words, 13) + 26


# ----- Display: the screen as it is set now -----
def display(s, x, y, w, h):
    sh = s.ui.shell
    out = sh.sys.output()
    panel(s, x, y, w, h)
    tw, th = 152, 86
    tx, ty = x + 20, y + (h - th - 12) / 2
    s.box(tx, ty, tw, th, 6, (*P.BG[:3], 1))
    s.box(tx, ty, tw, th, 6, P.MUTED if out else P.DIM, 2.5)
    s.box(tx + tw / 2 - 26, ty + th + 6, 52, 4, 2, P.MUTED if out else P.DIM)
    if out:
        tall = 40
        brand.draw(s.c, brand.SYMBOL, tx + (tw - brand.width(brand.SYMBOL, tall)) / 2, ty + (th - tall) / 2, tall, P.THEME.palette()['DARK'])
        s.c.new_path()
    left = tx + tw + 28
    if not out:
        s.text('Reading…' if 'display' in sh.sys.busy else 'Not Available', left, y + 46, 400, 20, True, P.MUTED)
        return
    now = out['current']
    s.text(sh.screen_words(), left, y + 14, 330, 28, True)
    s.text(f"{now['w']} × {now['h']}  ·  Screen {out['name']}", left, y + 56, 340, 15, False, P.MUTED)
    if out['modes']:
        best = max(out['modes'], key=lambda m: (m['w'] * m['h'], m['hz']))
        here = (best['w'], best['h'], best['hz']) == (now['w'], now['h'], now['hz'])
        s.text('Maximum' if here else f"Maximum {best['w']} × {best['h']} · {best['hz']} Hz", left, y + 82, 340, 14,
               False, P.ACCENT if here else P.MUTED)
    level = sh.sys.idle.level
    for i, (label, value) in enumerate((('Interface Scale', f"{round(out['scale'] * 100)} %"),
                                        ('Brightness', f'{level} %' if level is not None else 'Fixed'))):
        px = x + w - 300 + i * 148
        s.box(px - 16, y + 24, 1, h - 48, 0, (*P.DIM[:3], .35))
        s.text(label, px, y + 32, 128, 13, False, P.MUTED)
        s.text(value, px, y + 54, 134, 22 if len(value) < 8 else 15, True)


# ----- Controllers: who is connected -----
def controllers(s, x, y, w, h):
    import padart
    import padps
    ui = s.ui
    c = ui.controllers
    pads = sorted(c.connected, key=lambda p: p.path != ui.active_pad)[:4]
    if not pads:
        panel(s, x, y, w, h)
        P.glyph(s, 'controllers', x + 24, y + h / 2 - 24, 48, P.DIM)
        s.text('No Controller', x + 96, y + 34, 500, 20, True)
        s.text('Press a button on a paired controller, or choose Add Controller.', x + 96, y + 66, w - 120, 14, False, P.MUTED)
        return
    each = (w - 12 * (len(pads) - 1)) / len(pads)
    roomy = each > 380
    for i, pad in enumerate(pads):
        px = x + i * (each + 12)
        used = pad.path == ui.active_pad
        panel(s, px, y, each, h, strong=used)
        if used:
            s.box(px, y, each, h, 14, (*P.ACCENT[:3], .8), 1.5)
        left = px + 18
        if roomy:
            live = P.pad_scene(s) if used else {}
            pressed, axes = live.get('pressed', frozenset()), live.get('axes', (0,) * 6)
            if c.is_switch(pad.path):
                import padnx
                padnx.live(s.c, ui, pad.path, px + 12, y + 10, 190, h - 20, pressed, axes, P.ACCENT[:3], still=not used)
            elif c.is_ps5(pad.path):
                padps.draw_front(s.c, px + 106, y + h / 2 + 2, .17, pressed=pressed, axes=axes, accent=P.ACCENT[:3],
                                 shell_name=c.ps5(pad.key)['shell'])
            else:
                padart.draw_front(s.c, px + 106, y + h / 2 + 2, .19, pressed=pressed, axes=axes, accent=P.ACCENT[:3],
                                  shell=c.options(pad.key)['shell'])
            s.c.new_path()
            left = px + 206
        room = px + each - left - 14
        s.box(left, y + 22, 10, 10, 5, (*c.color(pad.path), 1))
        s.text(pad.name, left + 18, y + 14, room - 18, 18 if roomy else 16, True)
        info = c.link(pad.path)
        s.text(info['link'] + (' · In Use' if used else ''), left, y + 44, room, 14, False, P.MUTED)
        charge = info['battery']
        if charge is None:
            s.text('Battery Unknown', left, y + 78, room, 14, False, P.MUTED)
            continue
        low = charge <= 15 and not info.get('charging')
        s.box(left, y + 80, 48, 22, 5, P.WARN if low else P.MUTED, 1.8)
        s.box(left + 50, y + 87, 3.5, 8, 1.2, P.WARN if low else P.MUTED)
        s.box(left + 4, y + 84, max(3, 40 * min(100, charge) / 100), 14, 2.5, P.WARN if low else P.ACCENT)
        if info.get('charging') and not roomy:
            P.glyph(s, 'bolt', left + room - 22, y + 80, 20, P.ACCENT)
        s.text(f'{charge} %' + (' · Charging' if info.get('charging') and roomy else ' · Low' if low else ''), left + 64, y + 78, room - 64, 18, True,
               P.WARN if low else P.WHITE)


# ----- Network: from the console to the internet, and to the games -----
def network(s, x, y, w, h):
    sh = s.ui.shell
    panel(s, x, y, w, h)
    stops = sh.network_path()
    each = (w - 24) / len(stops)
    colors = {'ok': P.ACCENT, 'bad': P.WARN, 'wait': P.MUTED, 'none': P.DIM}
    middle = lambda i: x + 12 + each * (i + .5)
    for i, (icon, label, words, how) in enumerate(stops):
        cx, col = middle(i), colors[how]
        if i and label != 'Network Drive':  # the share is a way of its own
            good = how == 'ok'
            s.box(middle(i - 1) + 34, y + 37, each - 68, 2.5, 1, (*col[:3], .8 if good else .4))
            if how == 'bad':
                P.glyph(s, 'close', (middle(i - 1) + cx) / 2 - 8, y + 30, 16, P.WARN)
        elif i:
            s.box(cx - each / 2, y + 20, 1, h - 40, 0, (*P.DIM[:3], .35))
        s.box(cx - 24, y + 14, 48, 48, 24, (*col[:3], .16))
        s.box(cx - 24, y + 14, 48, 48, 24, col, 1.5)
        P.glyph(s, icon, cx - 13, y + 25, 26, col)
        P.ctext(s, label, cx, y + 69, 15, True)
        wide = min(each - 10, P.measure(s, words, 13))
        s.text(words, cx - wide / 2, y + 94, each - 8, 13, False, P.WARN if how == 'bad' else P.MUTED)


# ----- Power -----
BIG = 170  # the height of the row of large buttons


def big_button(s, r, x, y, w, h, on, target):
    """One of the large buttons. What it does and how long it is held is that of its row."""
    sh = s.ui.shell
    icon, col = r['big']
    button = sh.row_button(r)
    s.box(x, y, w, h, 16, P.SEL if on else (*P.CARD[:3], .9))
    s.box(x + w / 2 - 28, y + 16, 56, 56, 28, col)
    P.glyph(s, icon, x + w / 2 - 15, y + 29, 30, (1, 1, 1, 1))
    size = 17
    while size > 11 and P.measure(s, r['label'], size, True) > w - 16:
        size -= 1
    P.ctext(s, r['label'], x + w / 2, y + 82, size, True)
    secs = sh.guard.seconds(button)
    P.ctext(s, f'Hold {secs:g} s' if secs else 'Press', x + w / 2, y + 113, 13, False, P.MUTED)
    P.halo(s, button, x, y, w, h, 16, on)
    if on:
        P.held(s, x, y, w, h, 16)
    P.hit(s, x, y, w, h, *target)


def three(s, x, y, w, h, facts):
    """Three facts side by side: (icon, label, value, detail, is it fine)."""
    each = (w - 24) / 3
    for i, (icon, label, value, detail, fine) in enumerate(facts):
        px = x + i * (each + 12)
        panel(s, px, y, each, h)
        P.glyph(s, icon, px + 16, y + 16, 28, P.ACCENT if fine else P.WARN)
        s.text(label, px + 58, y + 10, each - 68, 13, False, P.MUTED)
        s.text(value, px + 58, y + 29, each - 68, 19, True, P.WHITE if fine else P.WARN)
        s.text(detail, px + 18, y + 74, each - 34, 13.5, False, P.MUTED, lines=2)


def power(s, x, y, w, h):
    three(s, x, y, w, h, s.ui.shell.power_facts())


# ----- Sound -----
def sound(s, x, y, w, h):
    ui, sh = s.ui, s.ui.shell
    a, feel = sh.sys.audio, ui.feel
    wide = w * .62
    panel(s, x, y, wide, h)
    level, muted = a['volume'], a['muted']
    P.glyph(s, 'mute' if muted else 'sound', x + 20, y + 20, 40, P.WARN if muted else P.ACCENT)
    s.text('Muted' if muted else f'{level} %' if level is not None else 'Reading…', x + 80, y + 11, 220, 30, True, P.WARN if muted else P.WHITE)
    s.text(sh.sys.sink_label(), x + 80, y + 52, wide - 100, 14, False, P.MUTED)
    bars = 30
    each = (wide - 40) / bars
    for i in range(bars):  # a staircase: quiet at the left, loud at the right
        tall = 7 + 25 * i / (bars - 1)
        lit = level is not None and (i + 1) * 100 / bars <= level + .01
        s.box(x + 20 + i * each, y + h - 14 - tall, each - 4, tall, 2, (*((P.MUTED if muted else P.ACCENT)[:3]), 1 if lit else .18))
    px = x + wide + 12
    panel(s, px, y, w - wide - 12, h)
    P.glyph(s, 'notes', px + 18, y + 16, 28, P.ACCENT if feel.sounds_on else P.DIM)
    s.text('Menu Sounds', px + 60, y + 10, 200, 13, False, P.MUTED)
    s.text((feel.chosen('move') or 'Custom') if feel.sounds_on else 'Off', px + 60, y + 29, w - wide - 90, 20, True)
    if feel.sounds_on:
        s.text(f'Volume {feel.volume} %', px + 18, y + 72, 240, 14, False, P.MUTED)
        room = w - wide - 48
        s.box(px + 18, y + h - 24, room, 8, 4, (*P.MUTED[:3], .22))
        if feel.volume:
            s.box(px + 18, y + h - 24, max(8, room * feel.volume / 100), 8, 4, P.ACCENT)


# ----- Appearance: Home in small, and the colours -----
def personalize(s, x, y, w, h):
    from theme import COLOR_FIELDS, COVER_SIZES
    sh = s.ui.shell
    th = sh.theme
    panel(s, x, y, w, h)
    mx, my, mw, mh = x + 14, y + 12, 186, h - 24
    s.box(mx, my, mw, mh, 8, P.BG)
    P.fill_gradient(s, mx, my, mw, mh, mx, my, mx, my + mh, [(0, P.BG_TOP), (1, P.BG)], 8)
    s.box(mx, my, mw, mh, 8, (*P.MUTED[:3], .5), 1.2)
    s.box(mx + 9, my + 8, 26, 4, 2, P.WHITE)
    for i in range(3):
        s.box(mx + 46 + i * 20, my + 8, 14, 4, 2, P.ACCENT if not i else P.MUTED)
    strength = {'full': .55, 'dim': .28, 'off': 0}[th['hero']]
    s.box(mx + 9, my + 18, mw - 18, 38, 5, P.PANEL)
    if strength:
        P.fill_gradient(s, mx + 9, my + 18, mw - 18, 38, mx + 60, 0, mx + mw, 0, [(0, (*P.ACCENT[:3], 0)), (1, (*P.ACCENT[:3], strength))], 5)
    s.box(mx + 16, my + 25, 50, 6, 2, P.WHITE)
    s.box(mx + 16, my + 40, 28, 10, 4, P.FOCUS)
    cw = 18 * COVER_SIZES[th['cover_size']]
    n = int((mw - 16) // (cw + 5))
    for i in range(n):
        s.box(mx + 9 + i * (cw + 5), my + 62, cw, min(mh - 68, cw * 1.35), 3, P.CARD)
    if n:
        s.box(mx + 9, my + 62, cw, min(mh - 68, cw * 1.35), 3, P.FOCUS, 1.8)
    left = mx + mw + 26
    s.text(th['name'], left, y + 12, 300, 22, True)
    s.text(f"{th['font']}  ·  Text {round(th['text_scale'] * 100)} %", left, y + 48, 300, 14, False, P.MUTED)
    s.text('Aa', x + w - 88, y + 12, 80, 40, True, P.ACCENT)
    each = (x + w - 18 - left) / len(COLOR_FIELDS)
    short = {'bg_top': 'Top', 'bg_bottom': 'Bottom'}
    for i, (key, label) in enumerate(COLOR_FIELDS):
        cx = left + i * each
        s.box(cx, y + 76, each - 8, 22, 6, (*th[key], 1))
        s.box(cx, y + 76, each - 8, 22, 6, (*P.MUTED[:3], .5), 1)
        s.text(short.get(key) or label.split()[0], cx, y + 102, each - 4, 11.5, False, P.MUTED)


# ----- User profiles -----
def disc(s, cx, cy, r, col, line=0):
    """Round whatever the theme's corners are."""
    s.c.new_path()
    s.c.arc(cx, cy, r, 0, 2 * math.pi)
    s.c.set_source_rgba(*col)
    if line:
        s.c.set_line_width(line)
        s.c.stroke()
    else:
        s.c.fill()


def people(s, x, y, w, h):
    import people_paint
    crowd = s.ui.shell.people
    panel(s, x, y, w, h)
    everyone = sorted(crowd.list, key=lambda p: p['id'] != crowd.current)
    each = min(150, (w - 24) / len(everyone))
    left = x + 12
    for i, p in enumerate(everyone):
        cx = left + each * (i + .5)
        here = p['id'] == crowd.current
        size = 62 if here else 52
        top = y + 12 + (62 - size) / 2
        if here:
            disc(s, cx, top + size / 2, size / 2 + 4, P.ACCENT, 2.5)
        people_paint.avatar(s, p, cx - size / 2, top, size)
        if crowd.lock(p['id']).is_set:
            disc(s, cx + size / 2 - 6, top + size - 7, 11, P.PANEL)
            P.glyph(s, 'security', cx + size / 2 - 13, top + size - 14, 14, P.WHITE)
        wide = min(each - 8, P.measure(s, p['name'], 14, True))
        s.text(p['name'], cx - wide / 2, y + 82, each - 6, 14, True, P.WHITE if here else P.MUTED)
        words = 'Signed In' if here else 'Administrator' if p['admin'] else 'Standard'
        wide = min(each - 8, P.measure(s, words, 12))
        s.text(words, cx - wide / 2, y + 104, each - 6, 12, False, P.ACCENT if here else P.DIM)
    used = left + each * len(everyone)
    if x + w - used > 240:
        s.box(used + 14, y + 22, 1, h - 44, 0, (*P.DIM[:3], .35))
        s.text('Saved per Profile', used + 36, y + 30, x + w - used - 50, 13, False, P.MUTED)
        s.text('User Settings · Favorites · History', used + 36, y + 50, x + w - used - 50, 16, True, lines=2)


# ----- Consoles -----
def consoles(s, x, y, w, h):
    ui, sh = s.ui, s.ui.shell
    n = sh.count_games()
    panel(s, x, y, w, h)
    s.text(str(len(n['consoles'])), x + 20, y + 14, 120, 40, True, P.ACCENT)
    s.text('consoles', x + 20, y + 66, 130, 15, True)
    s.text(P.games_count(n['games']), x + 20, y + 90, 130, 13, False, P.MUTED)
    s.box(x + 152, y + 22, 1, h - 44, 0, (*P.DIM[:3], .35))
    room = w - 176
    shown = n['consoles'][:7]
    each = room / 7
    for i, (key, count) in enumerate(shown):
        cx = x + 164 + i * each
        size = min(72, each - 14)
        px = cx + (each - size) / 2
        s.box(px, y + 12, size, size, 12, P.CARD)
        pic = s.pic(ui.consoles.icon(key), False)
        if pic:
            s.image(pic, px, y + 12, size, size, 12)
        P.ctext(s, f'{count:,}', cx + each / 2, y + 88, 14, True)
        P.ctext(s, 'game' if count == 1 else 'games', cx + each / 2, y + 107, 11.5, False, P.MUTED)
    if not shown:
        s.text('No Games', x + 176, y + 50, room - 20, 15, False, P.MUTED, lines=2)


def library(s, x, y, w, h):
    three(s, x, y, w, h, s.ui.shell.library_facts())


def system(s, x, y, w, h):
    """The version of Omnix with that of each of its modules, and beside it updates and uptime."""
    sh = s.ui.shell
    if sh.news is None and 'omnix-status' not in sh.sys.busy:
        sh.read_updates()
    version, parts = sh.module_facts()
    wide = 566
    panel(s, x, y, wide, h)
    brand.draw(s.c, brand.WORDMARK, x + 18, y + 16, 17, P.THEME.palette()['DARK'])
    s.text(version, x + 18, y + 38, 130, 34, True)
    s.text(f'OMNIX {brand.MODEL}', x + 18, y + 92, 130, 13, False, P.MUTED)
    s.box(x + 150, y + 16, 1, h - 32, 0, (*P.DIM[:3], .4))
    for i, (name, number) in enumerate(parts):
        px, py = x + 168 + i // 4 * 200, y + 12 + i % 4 * 27
        s.text(name, px, py, 130, 14, False, P.MUTED)
        P.rtext(s, number, px + 178, py, 14, True)
    px, each, tall = x + wide + 12, w - wide - 12, (h - 8) / 2
    for i, (icon, label, value, detail, fine) in enumerate(sh.system_facts()):
        py = y + i * (tall + 8)
        panel(s, px, py, each, tall)
        P.glyph(s, icon, px + 16, py + tall / 2 - 13, 26, P.ACCENT if fine else P.WARN)
        s.text(label, px + 56, py + 7, each - 66, 12.5, False, P.MUTED)
        s.text(value, px + 56, py + 24, each - 66, 17, True, P.WHITE if fine else P.WARN)


# ----- Updates -----
KIND_COLORS = {'patch': (.30, .78, .47, 1), 'upgrade': (.27, .62, .98, 1), 'feature': (.72, .48, .98, 1)}
STATE_COLORS = {'Installed': (.30, .78, .47, 1), 'Restart to Finish': (.98, .72, .25, 1), 'Rolled Back': (.98, .72, .25, 1), 'Did Not Start': (.95, .38, .36, 1)}


def pill(s, text, x, y, col, size=12, fill=.18):
    """A small label with round ends; returns where the next one can start."""
    wide = P.measure(s, text, size, True) + 18
    s.box(x, y, wide, size + 11, (size + 11) / 2, (*col[:3], fill))
    s.text(text, x + 9, y + 3, wide, size, True, col)
    return x + wide + 7


def update_number(s, u, x, y, size):
    """The number of an update on a plate in the colour of what it mainly brings."""
    col = KIND_COLORS[next((k for k in ('feature', 'upgrade', 'patch') if u['words'].get(k)), 'upgrade')]
    P.fill_gradient(s, x, y, size, size, x, y, x + size, y + size, [(0, (*col[:3], .95)), (1, tuple(v * .45 for v in col[:3]) + (1,))], 14)
    text = str(u['id'])
    tall = size * (.46 if len(text) < 3 else .36)
    s.text(text, x + size / 2 - P.measure(s, text, tall, True) / 2, y + size / 2 - tall * .68, size, tall, True, (1, 1, 1, 1))


def update_top(s, u, x, y, w):
    """Title, date and state, and the parts of Omnix it changes. The same on a card and on the page of one update."""
    from update_pages import day
    state = u['state'] if u['state'] != 'Installed' or not u['at'] else 'Installed'
    col = STATE_COLORS.get(state, P.ACCENT if state == 'Available' else P.MUTED)
    room = P.measure(s, state, 13, True) + 30
    pill(s, state, x + w - room + 12, y + 2, col, 13)
    s.text(u['title'], x, y, w - room - 10, 19, True, lines=1)
    when = time.strftime('%b %-d, %Y', time.localtime(u['at'])) if u['at'] else day(u['date'])
    s.text(when + ' · Preview' * bool(u['preview']), x, y + 26, w - 20, 13, False, P.MUTED)
    at = x
    names = [f"{name} 1.{u['id']}" for name in u['modules']] if len(u['modules']) < 7 else [f"Omnix 1.{u['id']}"]
    for i, name in enumerate(names):  # as many as there is room for, and how many more
        if at + P.measure(s, name, 12, True) + 26 > x + w - (44 if i + 1 < len(names) else 0):
            s.text(f'+{len(names) - i}', at + 2, y + 50, 60, 13, True, P.MUTED)
            break
        at = pill(s, name, at, y + 48, P.MUTED)


def update_card(s, r, x, y, w, h, on, target):
    u = r['card']
    panel(s, x + 2, y + 3, w - 4, h - 10, strong=True)
    if on:
        s.box(x + 2, y + 3, w - 4, h - 10, 14, (*P.SEL[:3], .55))
        P.halo(s, s.ui.shell.row_button(r), x + 2, y + 3, w - 4, h - 10, 14, True)
    update_number(s, u, x + 18, y + 20, 74)
    update_top(s, u, x + 110, y + 15, w - 130)
    at = y + 92
    left = x + 111
    for k, name in (('feature', 'Feature'), ('upgrade', 'Upgrade'), ('patch', 'Patch')):
        n = len(u['words'].get(k, ()))
        if n:
            words = f"{n} {name}{'es' if n > 1 and k == 'patch' else 's' if n > 1 else ''}"
            s.box(left, at + 5, 9, 9, 4.5, KIND_COLORS[k])
            s.text(words, left + 16, at, 200, 13.5, True, KIND_COLORS[k])
            left += P.measure(s, words, 13.5, True) + 40
    P.hit(s, x, y, w, h - 4, *target)


def update_page(s, number, x, y, w, h):
    u = s.ui.shell.one(number)
    if u:
        panel(s, x, y, w, h, strong=True)
        update_number(s, u, x + 16, y + 14, h - 28)
        update_top(s, u, x + h + 6, y + 12, w - h - 26)


# ----- Bluetooth -----
def bluetooth(s, x, y, w, h):
    sh = s.ui.shell
    b = sh.sys.bluetooth
    if not b['present'] or not b['powered']:
        panel(s, x, y, w, h)
        P.glyph(s, 'bluetooth', x + 24, y + h / 2 - 24, 48, P.DIM)
        words = ('Checking Bluetooth…', '') if b['present'] is None else ('No Bluetooth Adapter', 'USB adapter required') if not b['present'] \
            else ('Bluetooth Off', '')
        s.text(words[0], x + 96, y + 34, 500, 20, True)
        s.text(words[1], x + 96, y + 66, w - 120, 14, False, P.MUTED)
        return
    some = [d for d in b['devices'] if d['connected']][:4]
    if not some:
        panel(s, x, y, w, h)
        P.glyph(s, 'bluetooth', x + 24, y + h / 2 - 24, 48, P.ACCENT)
        s.text('No Devices Connected', x + 96, y + 34, 500, 20, True)
        n = sum(d['saved'] for d in b['devices'])
        s.text(f"{n} Paired" if n else '',
               x + 96, y + 66, w - 120, 14, False, P.MUTED)
        return
    each = (w - 12 * (len(some) - 1)) / len(some)
    icons = {'Controller': 'controllers', 'Headset': 'sound', 'Headphones': 'sound', 'Speaker': 'sound'}
    for i, d in enumerate(some):
        px = x + i * (each + 12)
        panel(s, px, y, each, h)
        s.box(px + 16, y + 16, 46, 46, 23, (*P.ACCENT[:3], .16))
        P.glyph(s, icons.get(d['kind'], 'bluetooth'), px + 27, y + 27, 24, P.ACCENT)
        s.text(sh.given_name(d), px + 74, y + 15, each - 86, 17, True)
        s.text(d['kind'] or 'Device', px + 74, y + 41, each - 86, 13, False, P.MUTED)
        charge = d['battery']
        if charge:
            low = charge <= 15
            room = each - 100
            s.box(px + 18, y + 90, room, 10, 5, (*P.MUTED[:3], .22))
            s.box(px + 18, y + 90, max(10, room * min(100, charge) / 100), 10, 5, P.WARN if low else P.ACCENT)
            P.rtext(s, f'{charge} %', px + each - 16, y + 82, 17, True, P.WARN if low else P.WHITE)
        else:
            s.text('Connected', px + 18, y + 84, each - 30, 14, False, P.MUTED)


# ----- Security -----
def security(s, x, y, w, h):
    sh = s.ui.shell
    g = sh.guard
    open_ = [p['name'] for p in sh.people.admins() if not sh.people.lock(p['id']).is_set]
    wide = 250
    panel(s, x, y, wide, h)
    P.glyph(s, 'security', x + 16, y + 16, 30, P.WARN if open_ else P.ACCENT)
    s.text('Administrator Lock', x + 60, y + 10, wide - 70, 13, False, P.MUTED)
    s.text('Off' if open_ else 'On', x + 60, y + 28, wide - 70, 22, True, P.WARN if open_ else P.WHITE)
    s.text('Off' if open_ else 'On', x + 18, y + 72, wide - 32, 13.5, False, P.MUTED, lines=2)
    px, room = x + wide + 12, w - wide - 12
    panel(s, px, y, room, h)
    s.text('Hold Times', px + 18, y + 10, 300, 13, False, P.MUTED)
    levels = sorted(g.levels.items(), key=lambda kv: -kv[1]['secs'])[:5]
    longest = max([v['secs'] for _, v in levels] + [.01])
    tall = (h - 38) / len(levels)
    for i, (key, level) in enumerate(levels):
        ly = y + 32 + i * tall
        col = (*g.color(key), 1)
        s.text(level['name'], px + 18, ly + tall / 2 - 10, 130, 13.5, True)
        bar = room - 270
        s.box(px + 156, ly + tall / 2 - 4, bar, 8, 4, (*P.MUTED[:3], .15))
        s.box(px + 156, ly + tall / 2 - 4, max(8, bar * level['secs'] / longest), 8, 4, col)
        P.rtext(s, f"{level['secs']:g} s" if level['secs'] else 'Press', px + room - 18, ly + tall / 2 - 10, 13.5, False, P.MUTED)


def me(s, x, y, w, h):
    import people_paint
    people_paint.paint_person(s, s.ui.shell.people.me, x, y, w, h)


TOPS = {'me': me, 'homescreen': personalize, 'people': people, 'controllers': controllers, 'consoles': consoles, 'library': library, 'storage': storage, 'display': display,
        'sound': sound, 'personalize': personalize, 'network': network, 'bluetooth': bluetooth, 'performance': readings,
        'security': security, 'power': power, 'system': system}
TALL = 138  # of those, with the space below
