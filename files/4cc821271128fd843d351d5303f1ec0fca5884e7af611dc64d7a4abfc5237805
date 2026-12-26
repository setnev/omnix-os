"""Count controller activity in the KDE session and wake a sleeping display."""
import logging
import time

import pyudev
from evdev import InputDevice, ecodes
from gi.repository import Gio, GLib


# Sony and Nintendo controllers connect over Bluetooth only when someone presses a button, and that press is used up by the
# connecting: it never arrives as a button. An 8BitDo Ultimate 2C reconnects by itself, so its connecting means nothing.
CALLERS = {0x054c, 0x057e}
BLUETOOTH = 5


class DisplayWake:
    def __init__(self):
        self.session = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.system = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        self.last_activity = self.last_event = self.last_wake = 0
        self.waking = False
        self.pads = {}
        self.context = pyudev.Context()
        self.monitor = pyudev.Monitor.from_netlink(self.context)
        self.monitor.filter_by('input')
        self.monitor.start()
        GLib.io_add_watch(self.monitor.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN, self.hotplug)
        for device in self.context.list_devices(subsystem='input'):
            self.attach(device)
        self.system.signal_subscribe('org.freedesktop.login1', 'org.freedesktop.login1.Manager',
                                     'PrepareForSleep', '/org/freedesktop/login1', None,
                                     Gio.DBusSignalFlags.NONE, self.sleep_changed)

    def wake_display(self):
        if not self.waking:
            # Let PowerDevil undo its idle dimming at the user's configured brightness.
            self.session.call('org.kde.Solid.PowerManagement', '/org/kde/Solid/PowerManagement',
                              'org.kde.Solid.PowerManagement', 'wakeup', None, None,
                              Gio.DBusCallFlags.NONE, 1500, None)
            # KWin can blank the display while the DRM connector still reports On.
            proc = Gio.Subprocess.new(['kscreen-doctor', '--dpms', 'on'], Gio.SubprocessFlags.NONE)
            self.waking = True
            self.last_wake = time.clock_gettime(time.CLOCK_BOOTTIME)
            proc.wait_check_async(None, self.wake_finished)
        return GLib.SOURCE_REMOVE

    def wake_finished(self, proc, result):
        self.waking = False
        try:
            proc.wait_check_finish(result)
        except GLib.Error as exc:
            logging.warning('Display wake failed: %s', exc.message)

    def sleep_changed(self, bus, sender, path, interface, signal, parameters):
        if not parameters.unpack()[0]:
            self.last_activity = self.last_event = 0
            # Give the compositor time to restore the connector after suspend.
            GLib.timeout_add(800, self.wake_display)
            GLib.timeout_add(2500, self.wake_display)

    def activity(self, guide=False):
        now = time.clock_gettime(time.CLOCK_BOOTTIME)
        after_idle = now - self.last_event >= 2
        self.last_event = now
        if now >= self.last_activity + 15:
            self.last_activity = now
            self.session.call('org.freedesktop.ScreenSaver', '/ScreenSaver', 'org.freedesktop.ScreenSaver',
                              'SimulateUserActivity', None, None, Gio.DBusCallFlags.NONE, 1500, None)
        if (guide or after_idle or now - self.last_wake >= 15) and now - self.last_wake >= .5:
            self.wake_display()

    def attach(self, device):
        node = device.device_node
        if not node or not node.startswith('/dev/input/event') or node in self.pads:
            return
        if device.properties.get('ID_INPUT_JOYSTICK') != '1':
            return
        try:
            pad = InputDevice(node)
            axes = dict(pad.capabilities().get(ecodes.EV_ABS, []))
        except OSError:
            return
        watch = GLib.io_add_watch(pad.fd, GLib.PRIORITY_DEFAULT,
                                  GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self.read_pad, pad, axes)
        self.pads[node] = (pad, watch)
        return pad

    def hotplug(self, fd, condition):
        while (device := self.monitor.poll(timeout=0)) is not None:
            node = device.device_node
            if device.action == 'remove' and node in self.pads:
                pad, watch = self.pads.pop(node)
                GLib.source_remove(watch)
                pad.close()
            elif device.action in ('add', 'change', 'bind'):
                pad = self.attach(device)
                if pad and pad.info.bustype == BLUETOOTH and pad.info.vendor in CALLERS:
                    logging.info('%s connected: waking the display', pad.name)
                    self.activity(guide=True)
        return GLib.SOURCE_CONTINUE

    def read_pad(self, fd, condition, pad, axes):
        try:
            if condition & (GLib.IO_HUP | GLib.IO_ERR):
                raise OSError('Controller disconnected')
            for event in pad.read():
                if event.type == ecodes.EV_KEY and event.value == 1:
                    self.activity(guide=event.code == ecodes.BTN_MODE)
                elif event.type == ecodes.EV_ABS and event.code in axes:
                    axis = axes[event.code]
                    if ecodes.ABS_HAT0X <= event.code <= ecodes.ABS_HAT3Y:
                        deliberate = event.value != 0
                    elif event.code in (ecodes.ABS_X, ecodes.ABS_Y, ecodes.ABS_RX, ecodes.ABS_RY):
                        deliberate = abs(event.value - (axis.max + axis.min) / 2) > (axis.max - axis.min) * .24
                    else:
                        deliberate = False
                    if deliberate:
                        self.activity()
        except BlockingIOError:
            pass
        except OSError:
            self.pads.pop(pad.path, None)
            pad.close()
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(message)s')
    service = DisplayWake()
    GLib.MainLoop().run()
