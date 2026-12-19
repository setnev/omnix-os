#!/usr/bin/python3
"""Draw the moving bar of the boot screen: the supplied boot image's cyan bar, travelling. render-splash.py FOLDER"""
import math
import sys

import cairo

FRAMES, W, H = 45, 240, 6
for i in range(FRAMES):
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    c = cairo.Context(surface)

    def bar(x, w, *rgba):
        c.new_path()
        c.arc(x + H / 2, H / 2, H / 2, math.pi / 2, math.pi * 1.5)
        c.arc(x + w - H / 2, H / 2, H / 2, -math.pi / 2, math.pi / 2)
        c.close_path()
        c.set_source_rgba(*rgba)
        c.fill()
    bar(0, W, 156 / 255, 170 / 255, 184 / 255, .16)
    t = (1 - math.cos(2 * math.pi * i / FRAMES)) / 2
    bar(t * (W - 84), 84, 0, 212 / 255, 1, 1)
    surface.write_to_png(f'{sys.argv[1]}/throbber-{i + 1:04}.png')
