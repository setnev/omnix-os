"""The generated picture around a console's photo: a lit stage in the console's own colour, with a pattern that goes with
its maker and time, a floor that mirrors the console and a glow behind it. The same console always gets the same picture."""

import colorsys
import math
import random

FLOOR = .735        # where the wall ends and the floor begins, as a share of the height
KINDS = {'auto': 'Made for this console', 'pixels': 'Pixels', 'sunset': 'Retro sunset', 'waves': 'Waves', 'rings': 'Rings',
         'speed': 'Speed lines', 'hex': 'Hexagons', 'beams': 'Light beams', 'bokeh': 'Soft lights', 'plain': 'Plain colour'}
FAMILIES = {
    'pixels': 'gb gbc nes famicom fds snes sfc satellaview pcengine pcenginecd supergrafx mastersystem mark3 sg-1000 multivision '
              'supervision arcadia pico8 tic80 msx msx1 msx2 msxturbor zxspectrum c64 vic20 plus4 amstradcpc',
    'waves': 'psx ps2 ps3 ps4 ps5 psp psvita pcfx cdimono1 cdtv 3do',
    'rings': 'gba n64 n64dd gc wii wiiu dreamcast wonderswan wonderswancolor wswan wswanc',
    'bokeh': 'nds n3ds switch virtualboy palm android',
    'speed': 'genesis megadrive megadrivejp segacd megacd megacdjp sega32x sega32xna sega32xjp saturn saturnjp gamegear naomi',
    'hex': 'xbox xbox360 windows windows3x windows9x pc dos x68000 x1',
    'beams': 'neogeo neogeocd neogeocdjp ngp ngpc arcade mame cps cps1 cps2 cps3 fbneo model2 model3 atomiswave steam',
    'sunset': 'atari2600 atari5200 atari7800 atari800 atarixe atarist atarijaguar atarilynx colecovision intellivision vectrex '
              'odyssey2 videopac channelf crvision gx4000 amiga amiga1200 amigacd32 coco to8 zx81'}
KIND_OF = {key: kind for kind, keys in FAMILIES.items() for key in keys.split()}


def kind_for(key):
    return KIND_OF.get(key) or random.Random(key).choice([k for k in KINDS if k not in ('auto', 'plain')])


def mix(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def lights(color):
    """(wall, glow, accent) for 'rrggbb': a deep wall, a bright light behind the console and a neighbouring colour."""
    r, g, b = (int(color[i:i + 2], 16) / 255 for i in (0, 2, 4))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    grey = s < .12
    s = s * .6 if grey else max(s, .55)
    wall = colorsys.hls_to_rgb(h, .17, s)
    glow = colorsys.hls_to_rgb(h, .66 if grey else .62, min(1, s * 1.05))
    accent = colorsys.hls_to_rgb((h + .08) % 1, .72, min(1, s * 1.1))
    return wall, glow, accent


def stage(size, color, kind, seed):
    """The empty stage as a picture (PIL, RGB)."""
    import cairo
    from PIL import Image
    wall, glow, accent = lights(color)
    night = (.018, .027, .055)
    dice = random.Random(seed)
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    c = cairo.Context(surface)
    c.scale(size, size)

    def fill(pattern, *stops):
        for at, col, alpha in stops:
            pattern.add_color_stop_rgba(at, *col, alpha)
        c.set_source(pattern)
        c.paint()
    fill(cairo.LinearGradient(0, 0, 0, 1), (0, mix(wall, night, .35), 1), (.6, wall, 1), (1, mix(wall, night, .7), 1))
    fill(cairo.RadialGradient(.5, .46, 0, .5, .46, .62), (0, mix(glow, (1, 1, 1), .25), .95), (.35, glow, .62), (1, glow, 0))
    c.save()
    c.rectangle(0, 0, 1, FLOOR)
    c.clip()
    PATTERNS[kind](c, dice, glow, accent)
    c.restore()
    # the floor: darker, with a pool of light under the console
    c.save()
    c.rectangle(0, FLOOR, 1, 1 - FLOOR)
    c.clip()
    fill(cairo.LinearGradient(0, FLOOR, 0, 1), (0, mix(wall, night, .25), 1), (1, night, 1))
    if kind == 'sunset':
        lines(c, accent)
    c.translate(.5, FLOOR + .05)
    c.scale(1, .26)
    fill(cairo.RadialGradient(0, 0, 0, 0, 0, .62), (0, mix(glow, (1, 1, 1), .3), .8), (.45, glow, .36), (1, glow, 0))
    c.restore()
    edge = cairo.LinearGradient(0, 0, 1, 0)
    for at, alpha in ((0, 0), (.5, .75), (1, 0)):
        edge.add_color_stop_rgba(at, *mix(glow, (1, 1, 1), .55), alpha)
    c.set_source(edge)
    c.rectangle(0, FLOOR - .0016, 1, .0032)
    c.fill()
    fill(cairo.RadialGradient(.5, .48, .42, .5, .48, .78), (0, night, 0), (1, night, .78))
    surface.flush()
    return Image.frombuffer('RGBA', (size, size), bytes(surface.get_data()), 'raw', 'BGRa', surface.get_stride(), 1).convert('RGB')


# ----- what is on the wall -----
def pixels(c, dice, glow, accent):
    """Blocks that gather in the upper corners."""
    n = 20
    for i in range(n):
        for j in range(round(n * FLOOR) + 1):
            away = min(math.hypot(i, j * 1.15), math.hypot(n - 1 - i, j * 1.15)) / n
            if dice.random() < .95 - away * 1.55:
                c.set_source_rgba(*(accent if dice.random() < .4 else glow), dice.uniform(.10, .62) * (1.05 - away))
                c.rectangle(i / n + .003, j / n + .003, 1 / n - .006, 1 / n - .006)
                c.fill()


def sunset(c, dice, glow, accent):
    """A striped sun on the horizon."""
    c.save()
    c.arc(.5, .42, .33, 0, 2 * math.pi)
    c.clip()
    c.set_source_rgba(*mix(accent, (1, 1, 1), .1), .6)
    y, gap = .09, 0
    while y < FLOOR:
        tall = max(.006, .05 - gap * .6)
        c.rectangle(0, y, 1, tall)
        y += tall + gap
        gap += .0045
    c.fill()
    c.restore()
    for _ in range(46):
        c.arc(dice.random(), dice.random() * .42, dice.uniform(.0012, .0032), 0, 2 * math.pi)
        c.set_source_rgba(1, 1, 1, dice.uniform(.2, .8))
        c.fill()


def lines(c, accent):
    c.set_line_width(.0028)
    c.set_source_rgba(*accent, .5)
    for i in range(-14, 15):
        c.move_to(.5 + i * .05, FLOOR)
        c.line_to(.5 + i * .2, 1)
    for k in range(1, 8):
        y = FLOOR + (1 - FLOOR) * (k / 7) ** 1.9
        c.move_to(0, y)
        c.line_to(1, y)
    c.stroke()


def waves(c, dice, glow, accent):
    """Long ribbons that cross behind the console."""
    import cairo
    turn = dice.uniform(0, 6)
    for k in range(9):
        y = .24 + k * .036
        lift, phase = .12 - k * .008, turn + k * .26
        c.new_path()
        points = [(x / 40, y + lift * math.sin(x / 40 * 4.4 + phase) * math.cos(x / 40 * 1.7)) for x in range(-1, 42)]
        c.move_to(*points[0])
        for p in points[1:]:
            c.line_to(*p)
        path = c.copy_path()
        for px, py in reversed(points):
            c.line_to(px, py + .05 + .02 * math.sin(px * 5 + k))
        c.close_path()
        shade = cairo.LinearGradient(0, 0, 1, 0)
        for at, alpha in ((0, .05), (.3, .36), (.7, .24), (1, .05)):
            shade.add_color_stop_rgba(at, *mix(glow, accent, k / 8), alpha)
        c.set_source(shade)
        c.fill()
        c.append_path(path)
        c.set_source_rgba(*mix(accent, (1, 1, 1), .5), .5)
        c.set_line_width(.0024)
        c.stroke()


def rings(c, dice, glow, accent):
    for k in range(7):
        r = .2 + k * .075
        c.set_line_width(dice.choice((.003, .006, .014, .022)))
        start = dice.uniform(0, 2 * math.pi)
        c.new_sub_path()
        c.arc(.5, .44, r, start, start + dice.uniform(2.6, 5.6))
        c.set_source_rgba(*(accent if k % 2 else mix(glow, (1, 1, 1), .35)), .5 - k * .045)
        c.stroke()
        c.set_line_width(.0018)
        c.arc(.5, .44, r + .03, 0, 2 * math.pi)
        c.set_source_rgba(1, 1, 1, .13)
        c.stroke()


def speed(c, dice, glow, accent):
    """Slanted streaks."""
    import cairo
    for _ in range(34):
        x, y, long, thick = dice.uniform(-.3, 1), dice.uniform(0, FLOOR), dice.uniform(.2, .75), dice.uniform(.004, .03)
        streak = cairo.LinearGradient(x, 0, x + long, 0)
        col = dice.choice((glow, accent, (1, 1, 1)))
        streak.add_color_stop_rgba(0, *col, 0)
        streak.add_color_stop_rgba(.8, *col, dice.uniform(.10, .42))
        streak.add_color_stop_rgba(1, *col, 0)
        rise = long * .34
        c.move_to(x, y + rise)
        c.line_to(x + long, y)
        c.line_to(x + long, y + thick)
        c.line_to(x, y + rise + thick)
        c.close_path()
        c.set_source(streak)
        c.fill()


def hexagons(c, dice, glow, accent):
    r = .068
    for row in range(9):
        for col in range(-1, 10):
            x = col * r * math.sqrt(3) + (row % 2) * r * math.sqrt(3) / 2
            y = row * r * 1.5
            far = math.hypot(x - .5, y - .42)
            c.new_path()
            for k in range(6):
                a = math.pi / 6 + k * math.pi / 3
                c.line_to(x + r * .92 * math.cos(a), y + r * .92 * math.sin(a))
            c.close_path()
            if dice.random() < .34:
                c.set_source_rgba(*(accent if dice.random() < .5 else glow), dice.uniform(.08, .4))
                c.fill_preserve()
            c.set_source_rgba(*mix(glow, (1, 1, 1), .4), max(.05, .46 - far * .55))
            c.set_line_width(.0026)
            c.stroke()


def beams(c, dice, glow, accent):
    """Spotlights from above."""
    import cairo
    for k in range(9):
        top, foot = .5 + (k - 4) * .07, .5 + (k - 4) * .235 + dice.uniform(-.03, .03)
        wide = dice.uniform(.05, .13)
        ray = cairo.LinearGradient(0, -.05, 0, FLOOR)
        col = mix(glow if k % 2 else accent, (1, 1, 1), .35)
        ray.add_color_stop_rgba(0, *col, dice.uniform(.3, .62))
        ray.add_color_stop_rgba(1, *col, .02)
        c.move_to(top - .012, -.05)
        c.line_to(top + .012, -.05)
        c.line_to(foot + wide / 2, FLOOR)
        c.line_to(foot - wide / 2, FLOOR)
        c.close_path()
        c.set_source(ray)
        c.fill()


def bokeh(c, dice, glow, accent):
    for _ in range(30):
        x, y, r = dice.random(), dice.uniform(0, FLOOR), dice.uniform(.014, .085)
        col = dice.choice((glow, accent, mix(glow, (1, 1, 1), .5)))
        c.arc(x, y, r, 0, 2 * math.pi)
        c.set_source_rgba(*col, dice.uniform(.08, .3))
        c.fill_preserve()
        c.set_source_rgba(*mix(col, (1, 1, 1), .4), .3)
        c.set_line_width(.0022)
        c.stroke()


PATTERNS = {'pixels': pixels, 'sunset': sunset, 'waves': waves, 'rings': rings, 'speed': speed, 'hex': hexagons, 'beams': beams,
            'bokeh': bokeh}


# ----- the console on it -----
def shown(im, size, share):
    """`im` (cut out, RGBA) scaled for the stage, and where it goes. share: how large, 0 to 1."""
    from PIL import Image
    ratio = min(size * share / im.width, size * (FLOOR - .03) * min(1, share * 1.12) / im.height)
    im = im.resize((max(1, round(im.width * ratio)), max(1, round(im.height * ratio))), Image.LANCZOS)
    foot = round(size * (FLOOR + .075))
    return im, ((size - im.width) // 2, foot - im.height)


def compose(im, size, color, kind, seed, share=.86, floats=False):
    """The finished picture (RGB). floats: a logo, which hangs in front of the wall and has no feet."""
    from PIL import Image, ImageChops, ImageFilter
    im, (x, y) = shown(im, size, share)
    if floats:
        y = round(size * .44 - im.height / 2)
    out = stage(size, color, kind, seed)
    _, glow, _ = lights(color)
    shape = Image.new('L', (size, size))
    shape.paste(im.getchannel('A'), (x, y))
    # light that comes round the edges
    halo = shape.filter(ImageFilter.GaussianBlur(size * .032)).point(lambda v: min(255, round(v * .62)))
    out.paste(Image.new('RGB', out.size, tuple(round(v * 255) for v in mix(glow, (1, 1, 1), .62))), (0, 0), halo)
    if not floats:
        foot = y + im.height
        mirror = im.transpose(Image.FLIP_TOP_BOTTOM).filter(ImageFilter.GaussianBlur(size * .0035))
        deep = min(mirror.height, size - foot)
        if deep > 0:
            mirror = mirror.crop((0, 0, mirror.width, deep))
            fade = Image.linear_gradient('L').resize((mirror.width, max(1, round(size * .2)))).transpose(Image.FLIP_TOP_BOTTOM)
            veil = Image.new('L', mirror.size)
            veil.paste(fade, (0, 0))
            out.paste(mirror.convert('RGB'), (x, foot - 2), ImageChops.multiply(mirror.getchannel('A'), veil.point(lambda v: round(v * .42))))
        flat = im.getchannel('A').resize((im.width, max(2, round(size * .05))))
        ground = Image.new('L', (size, size))
        ground.paste(flat, (x, foot - flat.height // 2 - round(size * .006)))
        ground = ground.filter(ImageFilter.GaussianBlur(size * .014)).point(lambda v: round(v * .72))
        out.paste(Image.new('RGB', out.size, (3, 5, 11)), (0, 0), ground)
    out.paste(im.convert('RGB'), (x, y), im.getchannel('A'))
    return out
