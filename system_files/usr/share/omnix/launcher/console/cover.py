#!/usr/bin/python3
"""The page "Updating" over the whole screen while the launcher restarts, so that the desktop never shows.

A program of its own, outside the launcher's service (update_pages.restart_omnix starts it): it is there before the old
launcher goes, and leaves when the new one has drawn its first page (Handover.shown touches SHOWN), or after timing 'cover'."""
import math
import os
import sys
import time
from pathlib import Path

os.environ['GDK_BACKEND'] = 'x11'  # a window that no window manager moves or covers
import gi

gi.require_version('Gdk', '3.0')
gi.require_version('Gtk', '3.0')
from gi.repository import Gdk, GLib, Gtk

import brand

RUN = Path(os.environ.get('XDG_RUNTIME_DIR') or '/tmp')
SHOWN = RUN / 'omnix-shown'      # the launcher's first page is on the screen
COVERED = RUN / 'omnix-covered'  # this page is
SLOW = 25  # seconds before it says that it takes longer


class Cover:
    def __init__(self, title, limit):
        self.title, self.limit = title, limit
        self.since, self.wall, self.windows, self.leaving = time.monotonic(), time.time(), [], False
        display = Gdk.Display.get_default()
        for i in range(display.get_n_monitors()):
            box = display.get_monitor(i).get_geometry()
            window = Gtk.Window(type=Gtk.WindowType.POPUP, title='Omnix is updating')
            window.set_default_size(box.width, box.height)
            window.move(box.x, box.y)
            area = Gtk.DrawingArea()
            area.connect('draw', self.paint)
            window.add(area)
            window.realize()
            window.get_window().set_opacity(.01)  # until it is drawn
            window.show_all()
            window.get_window().set_cursor(Gdk.Cursor.new_for_display(display, Gdk.CursorType.BLANK_CURSOR))
            self.windows.append(window)
        clock = self.windows[0].get_frame_clock()

        def painted(*_):
            clock.disconnect(ident)
            for window in self.windows:
                window.get_window().set_opacity(1)
                window.queue_draw()
            GLib.timeout_add(60, lambda: COVERED.write_text(str(os.getpid())) and False)
        ident = clock.connect('after-paint', painted)
        GLib.timeout_add(33, self.step)

    def step(self):
        for window in self.windows:
            window.queue_draw()
            window.get_window().raise_()
        try:
            there = SHOWN.stat().st_mtime > self.wall
        except OSError:
            there = False
        if (there or time.monotonic() - self.since > self.limit) and not self.leaving:
            self.leaving = True
            GLib.timeout_add(150, Gtk.main_quit)
        return True

    def paint(self, area, c):
        w, h = area.get_allocated_width(), area.get_allocated_height()
        k, t = min(w / 1280, h / 720), time.monotonic() - self.since
        c.set_source_rgb(*brand.OBSIDIAN)
        c.paint()
        c.translate(w / 2 - 640 * k, h / 2 - 360 * k)
        c.scale(k, k)
        tall = 64
        brand.draw(c, brand.WORDMARK, 640 - brand.width(brand.WORDMARK, tall) / 2, 250, tall, True)
        self.line(c, self.title, 400, 30, brand.ICE)
        self.line(c, 'This takes a little longer than usual.' if t > SLOW else 'Omnix comes back by itself.', 440, 18, brand.SLATE)
        c.set_line_width(5)
        c.set_line_cap(1)
        c.set_source_rgba(*brand.CYAN, .18)
        c.arc(640, 540, 22, 0, 2 * math.pi)
        c.stroke()
        c.set_source_rgb(*brand.CYAN)
        c.arc(640, 540, 22, t * 5, t * 5 + 1.6)
        c.stroke()

    @staticmethod
    def line(c, text, y, size, color):
        c.select_font_face('Inter')
        c.set_font_size(size)
        box = c.text_extents(text)
        c.set_source_rgb(*color)
        c.move_to(640 - box.width / 2 - box.x_bearing, y)
        c.show_text(text)
        c.new_path()


def main():
    title = sys.argv[1] if len(sys.argv) > 1 else 'Updating'
    limit = float(sys.argv[2]) if len(sys.argv) > 2 else 90
    COVERED.unlink(missing_ok=True)
    Cover(title, limit)
    Gtk.main()
    COVERED.unlink(missing_ok=True)


if __name__ == '__main__':
    main()
