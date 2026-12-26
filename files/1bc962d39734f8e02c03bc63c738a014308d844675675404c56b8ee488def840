"""The Guide's panel: a dock at the right of a running game, in the colours of the theme. Nothing here reads a device or a
file; it draws what guide.Guide knows."""
import time

import brand
import guide as G
import guide_session
import padart
import padps
import shell_paint as P
from gamepad import PROFILES

FAINT, PLAIN = .055, .10  # how much lighter than the panel a row is


def fit(s, text, size, w, bold=False, least=10):
    """The largest size up to `size` at which the text is no wider than w."""
    while size > least and P.measure(s, text, size, bold) > w:
        size -= .5
    return size


def level(s, middle, size):
    """The y at which one line of text has its middle there, whatever the text size in Personalize."""
    return middle - size * .68 * s.tscale


def shade(alpha):
    return (*P.WHITE[:3], alpha)


def paint(s, active=True):
    ui, g = s.ui, s.ui.guide
    s.box(G.X, G.Y, G.W, G.H, 24, P.PANEL)
    s.box(G.X, G.Y, G.W, G.H, 24, shade(.10), 1)
    s.box(G.IX, G.Y, 64, 3, 1, P.ACCENT)
    P.hit(s, 0, 0, G.X - 12, 720, 'outside')
    _, top, _, bottom = s.c.clip_extents()  # when only a part is new, only that is drawn
    if top < G.BODY - 4:
        header(s, g)
        title(s, g)
    rail(s, g)
    now = g.current()
    for ident, kind, x, y, w, h, c in g.items():
        on = active and bool(now) and ident == now[0]
        if y - 12 < bottom and y + h + 12 > top:
            DRAW.get(kind, row)(s, c, x, y, w, h, on)
        if kind not in G.SHOWN:
            P.hit(s, x, y, w, h, 'guide', ident)
    if active:
        P.button_bar(s, *(('accept', 'back', 'move', 'sideways') if g.adjust else ('accept', 'back', 'view', 'shoulder')),
                     y=G.Y + G.H - 33, x=G.IX + 2, force=True, room=G.IW - 2, only=g.listens())
        g.painted()


def header(s, g):
    ui, sh, y = s.ui, s.ui.shell, G.Y + 19
    dark = not P.THEME or P.THEME.palette()['DARK']
    wide = brand.draw(s.c, brand.SYMBOL, G.IX, y + 2, 22, dark)
    s.text('GUIDE', G.IX + wide + 12, level(s, y + 14, 21), 160, 21, True)
    clock = sh.clock()
    P.rtext(s, clock, G.IX + G.IW, level(s, y + 14, 21), 21, True)
    if len(sh.people.list) > 1:  # who is playing
        left, right = G.IX + wide + 24 + P.measure(s, 'GUIDE', 21, True), G.IX + G.IW - P.measure(s, clock, 21, True) - 14
        name = sh.people.me['name']
        P.rtext(s, name, right, level(s, y + 15, 14), fit(s, name, 14, right - left), False, P.MUTED, right - left)


def title(s, g):
    ui, x, y, w, h = s.ui, G.IX, G.Y + 58, G.IW, 66
    run = ui.running
    s.box(x, y, w, h, 14, shade(FAINT))
    pic = s.pic(P.art_of(run['game'], 'covers', 'miximages'), False) if run else None
    if pic:
        s.image(pic, x + 12, y + 7, 40, 52, 6, contain=True)
    else:
        s.box(x + 12, y + 7, 40, 52, 6, P.CARD)
        P.glyph(s, 'controllers', x + 21, y + 22, 22, P.DIM)
    words, warn = g.status()
    if run:
        name = run['game'].get('name', '')
        size = fit(s, name, 18, w - 86, True, 15)
        s.text(name, x + 66, level(s, y + 22, size), w - 82, size, True)
    else:
        s.text('Omnix', x + 66, level(s, y + 22, 18), w - 82, 18, True)
    if warn:
        P.glyph(s, 'warning', x + 66, y + 36, 17, P.WARN)
    s.text(words, x + 66 + (24 if warn else 0), level(s, y + 47, 14), w - 106, 14, warn, P.WARN if warn else P.MUTED)


def rail(s, g):
    icons = {'session': 'play', 'quick': 'quick', 'performance': 'performance', 'controllers': 'controllers', 'media': 'shot'}
    y, h, w = G.Y + 136, 62, G.IW / len(G.TABS)
    s.box(G.IX, y, G.IW, h, 14, shade(FAINT))
    size = min(fit(s, name, 12.5, w - 14, True, 8) for _, name in G.TABS)
    for i, (ident, name) in enumerate(G.TABS):
        x, on = G.IX + i * w, ident == g.tab
        if on:
            s.box(x + 3, y + 3, w - 6, h - 6, 12, shade(.15))
            s.box(x + w / 2 - 16, y + h - 7, 32, 3, 1.5, P.ACCENT)
        P.glyph(s, icons[ident], x + w / 2 - 11, y + 10, 22, P.WHITE if on else P.MUTED)
        P.ctext(s, name, x + w / 2, level(s, y + 45, size), size, True, P.WHITE if on else P.MUTED)
        P.hit(s, x, y, w, h, 'guide', ident)


def ring(s, c, x, y, w, h, on):
    """The focus, in the colour of the row's Security Level; faint on the others that take longer than a press."""
    g = s.ui.guide
    if on and g.adjust:
        s.box(x - 2, y - 2, w + 4, h + 4, 15, P.ACCENT, 3)
        return
    button = g.button(c['id'])
    if c['why']:
        if on:
            s.box(x, y, w, h, 14, P.FOCUS, 2.5)
    elif on or s.ui.shell.guard.level(button) != 'normal':
        P.halo(s, button, x, y, w, h, 14, on)
        if on:
            P.held(s, x, y, w, h, 14)


def row(s, c, x, y, w, h, on):
    """An icon, what it is, and at the right what it is set to."""
    off = bool(c['why'])
    s.box(x, y, w, h, 14, shade(FAINT if off else .20 if on else PLAIN))
    ink, soft = (P.DIM, P.DIM) if off else (P.WHITE, P.MUTED)
    left, right = x + 16, x + w - 16
    if c.get('icon'):
        P.glyph(s, c['icon'], left, y + (h - 21) / 2, 21, ink)
        left += 34
    note, value = c.get('note', ''), c['value']
    if c['kind'] == 'link':
        P.rtext(s, '›', right, level(s, y + h / 2 - 1, 21), 21, True, soft)
        right -= 18
    elif c['id'] == 'resume':
        key = PROFILES[s.ui.profile]['guide']
        wide = P.key_width(s, key)
        if wide:
            P.key_glyphs(s, key, right - wide, y + (h - 24) / 2, 24)
    if w < G.IW - 1 and value:  # half a row: the value goes underneath
        words = value + (' · next start' if note else '')
        size, small = fit(s, c['label'], 14, right - left, True), fit(s, words, 13, right - left)
        s.text(c['label'], left, level(s, y + h / 2 - 9, size), right - left, size, True, ink)
        s.text(words, left, level(s, y + h / 2 + 11, small), right - left, small, False, soft)
    else:
        size = fit(s, c['label'], 16, right - left, True, 12)
        named = P.measure(s, c['label'], size, True)
        room = right - left - named - 16
        s.text(c['label'], left, level(s, y + h / 2 - (9 if note else 0), size), right - left, size, True, ink)
        if note:
            s.text(note, left, level(s, y + h / 2 + 12, 12), right - left, 12, False, soft)
        if value and room > 30:
            small = fit(s, value, 14, room, False, 11)
            P.rtext(s, value, right, level(s, y + h / 2, small), small, False, soft, room)
    if on and s.ui.guide.adjust:
        arrows(s, x, y, w, h)
    ring(s, c, x, y, w, h, on)


def arrows(s, x, y, w, h):
    s.text('◀', x - 17, y + h / 2 - 9, 20, 12, True, P.ACCENT)
    s.text('▶', x + w + 7, y + h / 2 - 9, 20, 12, True, P.ACCENT)


def toggle(s, c, x, y, w, h, on):
    row(s, {**c, 'value': ''}, x, y, w, h, on)
    lit, off = c.get('on'), bool(c['why'])
    tx, ty = x + w - 16 - 44, y + (h - 24) / 2
    s.box(tx, ty, 44, 24, 12, P.ACCENT if lit and not off else shade(.18))
    s.box(tx + (22 if lit else 2), ty + 2, 20, 20, 10, P.ON_ACCENT if lit and not off else P.WHITE)
    P.rtext(s, c['value'], tx - 10, level(s, y + h / 2, 14), 14, False, P.DIM if off else P.MUTED)


def slider(s, c, x, y, w, h, on):
    off = bool(c['why'])
    s.box(x, y, w, h, 14, shade(FAINT if off else .20 if on else PLAIN))
    ink = P.DIM if off else P.WHITE
    P.glyph(s, c['icon'], x + 16, y + 10, 21, ink)
    s.text(c['label'], x + 50, level(s, y + 20.5, 16), 200, 16, True, ink)
    P.rtext(s, c['value'], x + w - 16, level(s, y + 20.5, 16), 16, True, ink)
    tx, tw, ty = x + 16, w - 32, y + h - 17
    s.box(tx, ty, tw, 6, 3, shade(.18))
    if not off and c['on'] > 0:
        s.box(tx, ty, max(6, tw * c['on']), 6, 3, P.ACCENT)
        s.box(tx + tw * c['on'] - 7, ty - 4, 14, 14, 7, P.WHITE)
    if on and s.ui.guide.adjust:
        arrows(s, x, y, w, h)
    ring(s, c, x, y, w, h, on)


def profile(s, c, x, y, w, h, on):
    P.profile_button(s, c['id'][2:], x, y, w, h, on)


def words(s, c, x, y, w, h, on):
    if c['id'] == 'effect':
        chosen, now, later = s.ui.guide.in_effect()
        line = 'Chosen: ' + chosen
        s.text(line, x + 4, level(s, y + 11, 13.5), w, 13.5, True)
        room = w - 20 - P.measure(s, line, 13.5, True)
        size = fit(s, 'Now: ' + now, 13.5, room)
        P.rtext(s, 'Now: ' + now, x + w - 4, level(s, y + 11, size), size, False, P.MUTED, room)
        note = later or 'Omnix keeps to the speeds this board was tested at.'
        s.text(note, x + 4, level(s, y + 30, 12.5), w - 8, fit(s, note, 12.5, w - 8, bool(later)), bool(later), P.WARN if later else P.DIM)
        return
    s.text(c['label'], x + 4, level(s, y + 12, 15), w - 8, 15, True)
    s.text(c['value'], x + 4, level(s, y + 33, 13), w - 8, 13, False, P.MUTED, lines=2 if h >= 60 else 1)


def metrics(s, c, x, y, w, h, on):
    """Nine readings. What cannot be measured says N/A; what is old is marked, and the line below says how old."""
    facts, now = s.ui.guide.facts, time.monotonic()
    at = facts.at('perf')
    cells = guide_session.readings(facts.get('perf'), at)
    cw, ch, gap = (w - 12) / 3, 46, 6
    old = False
    for i, (label, r) in enumerate(cells):
        cx, cy = x + i % 3 * (cw + gap), y + i // 3 * (ch + gap)
        quality = r.quality(now)
        old = old or quality == 'old'
        s.box(cx, cy, cw, ch, 10, shade(FAINT))
        value = 'N/A' if quality == 'none' else r.value + (' ?' if quality == 'old' else '')
        size, small = fit(s, value, 16, cw - 20, True), fit(s, label, 11.5, cw - 18, False, 9)
        s.text(label, cx + 10, level(s, cy + 13, small), cw - 14, small, False, P.MUTED)
        s.text(value, cx + 10, level(s, cy + 32, size), cw - 14, size, True, {'none': P.DIM, 'old': P.WARN}.get(quality, P.WHITE))
    age = now - at
    line = 'Measuring…' if not at else 'Nothing could be measured' if not facts.get('perf') else f'Last measured {age:.0f} s ago' if old else 'Measured just now'
    line += '  ·  The overlay in the game shows the frame rate'
    size = fit(s, line, 11.5, w - 8, False, 9)
    s.text(line, x + 4, level(s, y + 3 * (ch + gap) + 5, size), w - 8, size, False, P.WARN if old else P.DIM)


def pad(s, c, x, y, w, h, on):
    ui, found, link = s.ui, c['pad'], c['link']
    s.box(x, y, w, h, 14, shade(FAINT))
    used = found.path == ui.active_pad
    if ui.controllers.is_switch(found.path):
        import nintendo
        import padnx
        padnx.mini(s.c, x + 14, y + 17, 34, ui.controllers.color(found.path), bool(ui.pressed.get(found.path)), nintendo.kind(found.path))
    else:
        (padps if ui.controllers.is_ps5(found.path) else padart).mini(s.c, x + 14, y + 17, 34, ui.controllers.color(found.path), bool(ui.pressed.get(found.path)))
    s.c.new_path()
    name = (ui.controllers.names().get(found.key) or {}).get('name') or found.name
    right = x + w - 14
    charge = link.get('battery')
    if charge is not None:
        text = f'{charge} %' + (' · charging' if link.get('charging') else '')
        P.rtext(s, text, right, level(s, y + h / 2, 14), 14, True, P.WARN if charge <= 15 else P.WHITE)
        right -= P.measure(s, text, 14, True) + 14
    s.text(name, x + 62, level(s, y + 19, 16), right - x - 62, 16, True)
    player = next((port for port, key in (ui.guide.facts.get('players') or {}).items() if key == found.key), None)
    parts = [link.get('link') or found.transport, f'Player {player}' if player else '', 'In use' if used else '',
             'Battery unknown' if charge is None and link and link.get('link') != 'USB cable' else '']
    s.text(' · '.join(p for p in parts if p), x + 62, level(s, y + 41, 13), right - x - 62, 13, False, P.MUTED)


def shots(s, c, x, y, w, h, on):
    some, cw = c['shots'], (w - 16) / 3
    if not some:
        s.box(x, y, w, h, 14, shade(FAINT))
        P.glyph(s, 'shot', x + w / 2 - 14, y + 20, 28, P.DIM)
        P.ctext(s, 'Looking for pictures…' if some is None else 'No screenshots yet', x + w / 2, y + 60, 14, False, P.MUTED)
        return
    for i, (path, when) in enumerate(some):
        cx = x + i * (cw + 8)
        s.box(cx, y, cw, 78, 10, P.CARD)
        pic = s.pic(path, False)
        if pic:
            s.image(pic, cx, y, cw, 78, 10)
        else:
            P.glyph(s, 'shot', cx + cw / 2 - 12, y + 27, 24, P.DIM)
        text = s.ui.guide.when(when)
        size = fit(s, text, 12, cw - 4, False, 8)
        P.ctext(s, text, cx + cw / 2, level(s, y + 92, size), size, False, P.MUTED)


DRAW = {'row': row, 'link': row, 'step': row, 'toggle': toggle, 'slider': slider, 'profile': profile, 'text': words, 'metrics': metrics,
        'pad': pad, 'shots': shots, 'space': lambda s, c, x, y, w, h, on: s.box(x + 4, y + h / 2 - 5, w - 8, 1, 0, shade(.12))}
