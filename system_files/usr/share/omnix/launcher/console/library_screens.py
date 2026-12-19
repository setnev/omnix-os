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


def prompts(screen, parts, y, x=72):
    from shell_paint import hint  # shell_paint imports shell, which loads after this module
    hint(screen, parts, y, x, force=True)


def _cover(s, game, x, y, size, selected, r=12):
    art = game.get('art', {})
    s.box(x, y, size, size, r, (.10, .13, .19, .97))
    pic = s.pic(art.get('covers') or art.get('miximages') or art.get('screenshots'), False)
    if pic:
        s.image(pic, x, y, size, size, r, contain=True)
    else:
        s.text(game['name'], x + 8, y + 12, size - 16, 14 if size > 90 else 12, True, lines=4)
    if selected:
        s.box(x - 3, y - 3, size + 6, size + 6, r + 3, (.96, .98, 1, 1), 2.6)


def _footer(s, ui, p, extra):
    prompts(s, [(p['accept'], 'Play'), (p['more'], 'Game options'), (p['alt'], 'Layout'), (p['consoles'], 'Sort'),
                *extra, (p['back'], 'Back')], 670)
    s.hit(55, 655, 250, 60, ('back',))


def paint_favorites(s, p):
    ui = s.ui
    fav = ui.favorites
    items = ui.favorite_items()
    white, soft = (.96, .98, 1, 1), (.74, .81, .9, 1)
    from shell_paint import backdrop, top_bar
    remap, s.remap = s.remap, False
    backdrop(s)
    top_bar(s, 'favorites')
    s.remap = remap
    count = f'{len(items):,} game' + ('' if len(items) == 1 else 's')
    s.text(f'{count}   ·   Layout: {LAYOUTS[fav.layout]}   ·   Sort: {SORTS[fav.sort]}', 70, 88, 1100, 18, col=soft)
    manual = [(p['shoulder'], 'Move' if fav.sort == 'manual' else 'Tabs')]
    _footer(s, ui, p, manual)
    if not items:
        s.text('No favorites yet.', 70, 260, 1100, 30, True)
        s.text(f'Select a game, press {p["more"]} for its options and choose Add to favorites.', 70, 310, 1100, 20, col=soft)
        return
    cur = min(ui.fav_cursor, len(items) - 1)
    rows = favorite_rows(fav.layout, [system for system, _ in items])
    top = ui.fav_top
    layout = fav.layout
    if layout == 'strip':
        page = cur // 6 * 6
        x = 70
        for i, (system, game) in enumerate(items[page:page + 6], page):
            sel = i == cur
            size = 150 if sel else 120
            _cover(s, game, x, 150 if sel else 165, size, sel)
            s.hit(x, 150, size, size, ('fav', i))
            x += size + 18
        s.text(f'{cur + 1:,} / {len(items):,}', 72, 320, 300, 16, col=soft)
        system, game = items[cur]
        s.text(ui.console_name(system), 72, 355, 900, 18, True, (.80, .88, .98, 1))
        s.text(game['name'], 70, 383, 1100, 44, True, lines=2)
        last, played = fav.stats(system, game)
        facts = '   ·   '.join(filter(None, (game.get('genre', ''), game.get('year', ''), ui.storage_status(system, game),
                                             ago(last), f'{played} plays' if played > 1 else '')))
        s.text(facts, 72, 488, 1120, 17, col=soft)
        s.text(' '.join(game.get('description', '').split()), 72, 520, 1100, 17, col=(.86, .89, .94, 1), lines=3)
        return
    if layout == 'list':
        for r in range(top, min(len(rows), top + VISIBLE['list'])):
            i = rows[r][0]
            system, game = items[i]
            y = 140 + (r - top) * 62
            sel = i == cur
            s.box(66, y, 1148, 56, 10, (.21, .28, .37, 1) if sel else (.06, .08, .12, 1))
            if sel:
                s.box(64, y - 2, 1152, 60, 12, (.84, .92, 1, 1), 2)
            art = game.get('art', {})
            pic = s.pic(art.get('covers') or art.get('miximages') or art.get('screenshots'), False)
            if pic:
                s.image(pic, 76, y + 5, 46, 46, 6, contain=True)
            s.text(game['name'], 136, y + 6, 480, 20, True)
            s.text(ui.console_name(system), 137, y + 31, 470, 15, col=soft)
            s.text(ui.storage_status(system, game), 640, y + 17, 330, 15, col=soft)
            last, played = fav.stats(system, game)
            s.text(ago(last) + (f' · {played} plays' if played > 1 else ''), 990, y + 17, 215, 15, col=soft)
            s.hit(66, y, 1148, 56, ('fav', i))
        return
    if layout == 'grid':
        for r in range(top, min(len(rows), top + VISIBLE['grid'])):
            for c, i in enumerate(rows[r]):
                system, game = items[i]
                x, y = 82 + c * 190, 145 + (r - top) * 250
                sel = i == cur
                _cover(s, game, x, y, 160, sel)
                s.text(game['name'], x, y + 168, 160, 15, True, white if sel else (.86, .9, .96, 1), lines=2)
                s.text(ui.console_name(system), x, y + 208, 160, 13, col=soft)
                s.hit(x, y, 160, 220, ('fav', i))
        return
    # Grouped by console: a heading per console, its games in rows below.
    y = 140
    shown = None
    for r in range(top, min(len(rows), top + VISIBLE['grouped'])):
        system = items[rows[r][0]][0]
        if system != shown:
            s.text(ui.console_name(system), 72, y, 800, 19, True, (.80, .88, .98, 1))
            y += 30
            shown = system
        for c, i in enumerate(rows[r]):
            game = items[i][1]
            x = 76 + c * 124
            sel = i == cur
            _cover(s, game, x, y, 100, sel, 10)
            s.hit(x, y, 100, 100, ('fav', i))
        y += 116
    system, game = items[cur]
    s.text(game['name'] + '   ·   ' + ui.console_name(system), 72, 622, 1100, 19, True)
