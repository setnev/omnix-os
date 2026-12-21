"""The Favorites screen: layout rows for navigation and its painter (1280x720 logical)."""
from library_prefs import LAYOUTS, SORTS, ago

GRID_COLUMNS = 6
GROUP_COLUMNS = 8
# Rows shown at once, per layout.
VISIBLE = {'strip': 1, 'grid': 2, 'list': 8, 'grouped': 3}
DISK_SORTS = {'size': 'Size', 'name': 'Name', 'console': 'Console', 'recent': 'Recently played'}


def favorite_rows(layout, systems):
    """Rows of indices into the ordered favorites, for up/down navigation. `systems`: each favorite's console."""
    n = len(systems)
    if layout == 'strip':
        return [list(range(n))] if n else []
    if layout == 'list':
        return [[i] for i in range(n)]
    if layout == 'grid':
        return [list(range(i, min(n, i + GRID_COLUMNS))) for i in range(0, n, GRID_COLUMNS)]
    rows, start = [], 0
    while start < n:
        end = start
        while end < n and systems[end] == systems[start]:
            end += 1
        rows += [list(range(i, min(end, i + GROUP_COLUMNS))) for i in range(start, end, GROUP_COLUMNS)]
        start = end
    return rows


def row_of(rows, index):
    return next((r for r, row in enumerate(rows) if index in row), 0)


def scroll(top, row, visible):
    if row < top:
        return row
    if row >= top + visible:
        return row - visible + 1
    return top


def favorite_bar(fav):
    """What can be changed above the games: [(name, label, value)]."""
    return [('layout', 'Layout', LAYOUTS[fav.layout]), ('sort', 'Sort', SORTS[fav.sort])]


def paint_favorites(s, active=True):
    import shell_paint as P  # it imports shell, which loads after this module
    ui = s.ui
    fav, sh = ui.favorites, ui.shell
    items = ui.favorite_items()
    P.backdrop(s)
    P.top_bar(s, 'collections')
    s.text('Favorites', 56, 78, 400, 26, True)
    s.text(f'{len(items):,} game' + ('' if len(items) == 1 else 's'), 68 + P.measure(s, 'Favorites', 26, True), 88, 300, 16, col=P.MUTED)
    x = 1232
    for i, (_, label, value) in reversed(list(enumerate(favorite_bar(fav)))):
        on = active and ui.fav_focus == 'bar' and i == ui.fav_bar
        w = P.measure(s, label, 14, True) + P.measure(s, value, 15, True) + 46
        x -= w
        s.box(x, 76, w, 38, 10, P.FOCUS if on else P.RAISED)
        s.text(label, x + 14, 86, w, 14, True, (*P.INK[:3], .7) if on else P.MUTED)
        s.text(value, x + 26 + P.measure(s, label, 14, True), 85, w, 15, True, P.INK if on else P.WHITE)
        s.hit(x, 76, w, 38, ('favbar', i))
        x -= 12
    if active:
        P.button_bar(s, *(('accept', 'back', 'move') if ui.fav_moving else P.ALL_BUTTONS))
    if not items:
        s.text('No favorites yet', 56, 250, 1100, 30, True)
        s.text('Select a game, press Options and choose Add to favorites.', 58, 298, 1100, 18, col=P.MUTED)
        return
    cur = min(ui.fav_cursor, len(items) - 1)
    rows = favorite_rows(fav.layout, [system for system, _ in items])
    top, layout = ui.fav_top, fav.layout
    here = cur if active and ui.fav_focus == 'grid' and not sh.top_on else -1

    def card(i, x, y, size, r=12):
        game = items[i][1]
        s.box(x, y, size, size, r, P.CARD)
        pic = s.pic(P.art_of(game, 'covers', 'miximages', 'screenshots'), False)
        if pic:
            s.image(pic, x, y, size, size, r, contain=True)
        else:
            s.text(game['name'], x + 8, y + 12, size - 16, 14 if size > 90 else 12, True, lines=4)
        if i == here:
            P.ring(s, x, y, size, size, r)
            if ui.fav_moving:
                P.ctext(s, '◀  ▶', x + size / 2, y + size - 26, 18, True, P.ACCENT)
    if layout == 'strip':
        page = cur // 6 * 6
        x = 56
        for i in range(page, min(len(items), page + 6)):
            size = 150 if i == cur else 120
            card(i, x, 150 if i == cur else 165, size)
            s.hit(x, 150, size, size, ('fav', i))
            x += size + 18
        s.text(f'{cur + 1:,} / {len(items):,}', 58, 320, 300, 16, col=P.MUTED)
        system, game = items[cur]
        s.text(ui.console_name(system).upper(), 58, 355, 900, 15, True, P.ACCENT)
        s.text(game['name'], 56, 379, 1100, 42, True, lines=2)
        last, played = fav.stats(system, game)
        facts = '   ·   '.join(filter(None, (game.get('genre', ''), game.get('year', ''), ui.storage_status(system, game),
                                             ago(last), f'{played} plays' if played > 1 else '')))
        s.text(facts, 58, 488, 1120, 17, col=P.MUTED)
        s.text(' '.join(game.get('description', '').split()), 58, 520, 1100, 17, lines=3)
        return
    if layout == 'list':
        for r in range(top, min(len(rows), top + VISIBLE['list'])):
            i = rows[r][0]
            system, game = items[i]
            y = 136 + (r - top) * 64
            s.box(54, y, 1172, 58, 12, P.SEL if i == here else P.CARD)
            if i == here:
                P.ring(s, 54, y, 1172, 58, 12)
            pic = s.pic(P.art_of(game, 'covers', 'miximages', 'screenshots'), False)
            if pic:
                s.image(pic, 64, y + 6, 46, 46, 6, contain=True)
            s.text(game['name'], 126, y + 7, 480, 19, True)
            s.text(ui.console_name(system), 127, y + 32, 470, 14, col=P.MUTED)
            s.text(ui.storage_status(system, game), 640, y + 19, 330, 15, col=P.MUTED)
            last, played = fav.stats(system, game)
            s.text(ago(last) + (f' · {played} plays' if played > 1 else ''), 1000, y + 19, 215, 15, col=P.MUTED)
            s.hit(54, y, 1172, 58, ('fav', i))
        return
    if layout == 'grid':
        for r in range(top, min(len(rows), top + VISIBLE['grid'])):
            for c, i in enumerate(rows[r]):
                system, game = items[i]
                x, y = 56 + c * 202, 140 + (r - top) * 252
                card(i, x, y, 168)
                s.text(game['name'], x, y + 178, 168, 15, True, P.WHITE if i == here else P.MUTED, lines=2)
                s.text(ui.console_name(system), x, y + 218, 168, 13, col=P.MUTED)
                s.hit(x, y, 168, 230, ('fav', i))
        return
    # Grouped by console: a heading per console, its games in rows below.
    y, shown = 136, None
    for r in range(top, min(len(rows), top + VISIBLE['grouped'])):
        system = items[rows[r][0]][0]
        if system != shown:
            s.text(ui.console_name(system), 58, y, 800, 18, True, P.ACCENT)
            y += 30
            shown = system
        for c, i in enumerate(rows[r]):
            x = 60 + c * 124
            card(i, x, y, 100, 10)
            s.hit(x, y, 100, 100, ('fav', i))
        y += 116
    system, game = items[cur]
    s.text(game['name'] + '   ·   ' + ui.console_name(system), 58, 628, 1100, 18, True)
