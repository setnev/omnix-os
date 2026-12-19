"""Find game windows and shut down only the launcher-owned process group."""

import ctypes as C
import os
import signal
import subprocess
from functools import lru_cache


class XClientSpec(C.Structure):
    _fields_ = [('client', C.c_ulong), ('mask', C.c_ulong)]


class XClientValue(C.Structure):
    _fields_ = [('spec', XClientSpec), ('length', C.c_long), ('value', C.c_void_p)]


@lru_cache(maxsize=1)
def x11_libraries():
    x11 = C.CDLL('libX11.so.6')
    res = C.CDLL('libXRes.so.1')
    x11.XOpenDisplay.argtypes = [C.c_char_p]
    x11.XOpenDisplay.restype = C.c_void_p
    x11.XCloseDisplay.argtypes = [C.c_void_p]
    res.XResQueryClientIds.argtypes = [
        C.c_void_p, C.c_long, C.POINTER(XClientSpec), C.POINTER(C.c_long),
        C.POINTER(C.POINTER(XClientValue)),
    ]
    res.XResGetClientPid.argtypes = [C.POINTER(XClientValue)]
    res.XResGetClientPid.restype = C.c_int
    res.XResClientIdsDestroy.argtypes = [C.c_long, C.POINTER(XClientValue)]
    return x11, res


def window_pid(window):
    # XWayland knows the host PID even if a Flatpak omits _NET_WM_PID.
    try:
        x11, res = x11_libraries()
    except OSError:
        return None
    display = x11.XOpenDisplay(None)
    if not display:
        return None
    spec = XClientSpec(int(window, 0), 2)  # XRES_CLIENT_ID_PID_MASK
    count = C.c_long()
    values = C.POINTER(XClientValue)()
    try:
        if res.XResQueryClientIds(display, 1, C.byref(spec), C.byref(count), C.byref(values)) == 0:
            for i in range(count.value):
                pid = res.XResGetClientPid(C.byref(values[i]))
                if pid > 0:
                    return pid
        return None
    finally:
        if values:
            res.XResClientIdsDestroy(count, values)
        x11.XCloseDisplay(display)


def owns_window(process, window):
    if process.poll() is not None:
        return False
    pid = window_pid(window)
    if not pid:
        return False
    try:
        return os.getsid(pid) == process.pid
    except ProcessLookupError:
        return False


def exited(process, timeout):
    try:
        process.wait(timeout=timeout)
        return True
    except subprocess.TimeoutExpired:
        return False


def stop(process, window=None, *, timeout=4):
    """Try the normal window close before signalling the game's private group."""
    if process.poll() is not None:
        return True

    if window:
        try:
            request = subprocess.run(['wmctrl', '-ic', window], timeout=2, check=False)
            if request.returncode == 0 and exited(process, timeout):
                return True
        except (OSError, subprocess.TimeoutExpired):
            pass

    for sig in (signal.SIGTERM, signal.SIGKILL):
        if process.poll() is not None:
            return True
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            pass
        if exited(process, timeout):
            return True
    return False
