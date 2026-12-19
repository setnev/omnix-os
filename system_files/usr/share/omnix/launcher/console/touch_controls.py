"""Translate Player 1's touch controls while their emulator has focus."""

import ctypes as C
import os
import subprocess
import time

from evdev import UInput, ecodes as E

from game_process import window_pid, x11_libraries


class TouchControls:
    def __init__(self):
        self.display = None
        self.pointer = None
        self.pressed = False
        self.focus_owned = False
        self.check_focus_at = 0

    def __enter__(self):
        try:
            self.x11, _ = x11_libraries()
            self.x11.XGetInputFocus.argtypes = [C.c_void_p, C.POINTER(C.c_ulong), C.POINTER(C.c_int)]
            self.display = self.x11.XOpenDisplay(None)
            if self.display:
                self.pointer = UInput({E.EV_REL: [E.REL_X, E.REL_Y],
                                       E.EV_KEY: [E.BTN_LEFT, E.BTN_RIGHT, E.BTN_MIDDLE]},
                                      name='Omnix Touch Pointer', devnode='/dev/uinput')
        except OSError:
            pass
        return self

    def __exit__(self, *exc):
        if self.pointer:
            self.click(False)
            self.pointer.close()
        if self.display:
            self.x11.XCloseDisplay(self.display)

    def focus(self):
        window = C.c_ulong()
        revert = C.c_int()
        self.x11.XGetInputFocus(self.display, C.byref(window), C.byref(revert))
        if window.value > 1 and self.owns_window(window.value):
            return True
        try:
            # KWin may leave an XWayland child as input focus while the top-level
            # emulator window is the active window.
            result = subprocess.run(['xdotool', 'getactivewindow'], capture_output=True, text=True, timeout=.35)
            return result.returncode == 0 and self.owns_window(int(result.stdout.strip()))
        except (ValueError, OSError, subprocess.TimeoutExpired):
            return False

    def owns_window(self, window):
        pid = window_pid(hex(window))
        try:
            return bool(pid and os.getsid(pid) == os.getsid(0))
        except ProcessLookupError:
            return False

    def click(self, state):
        if state != self.pressed:
            self.pointer.write(E.EV_KEY, E.BTN_LEFT, int(state))
            self.pointer.syn()
            self.pressed = state

    def move(self, dx, dy):
        self.pointer.write(E.EV_REL, E.REL_X, dx)
        self.pointer.write(E.EV_REL, E.REL_Y, dy)
        self.pointer.syn()

    def update(self, x, y, touch):
        if not self.pointer:
            return
        dx, dy = (round(value * 24) if abs(value) > .18 else 0 for value in (x, y))
        if not (dx or dy or touch or self.pressed):
            return
        now = time.monotonic()
        if now >= self.check_focus_at or touch != self.pressed:
            self.focus_owned = self.focus()
            self.check_focus_at = now + .15
        if self.focus_owned and (dx or dy):
            self.move(dx, dy)
        self.click(touch and self.focus_owned)
