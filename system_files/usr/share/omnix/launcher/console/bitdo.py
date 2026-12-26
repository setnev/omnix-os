"""8BitDo controllers over Bluetooth: the motors, which Linux has no driver for, and what each controller is set to.

Motor strengths are output report 5: large, small, left trigger, right trigger.

The Ultimate 2C (2dc8:301b) describes that report like the others, but over Bluetooth it does not offer it. BlueZ then drops
what is sent there without an error, and the one output report that is offered takes a single byte only (seen with btmon on
21 December 2026). It vibrates through its 2.4G receiver, where Linux has a driver for it. Its input report always says 0 %
battery; the real level comes from its Bluetooth battery service."""
import os
from pathlib import Path

import dualsense
from gamepad import PADDLE_DEFAULTS, action_name

VENDOR, BLUETOOTH = 0x2dc8, 5
# "Output report 5, four bytes, strengths of 0 to 100" in the controller's own description of itself
MOTORS = bytes.fromhex('050f0970850515002564750895049102')
STILL = {0x301b: 'Ultimate 2C'}  # these cannot vibrate over Bluetooth
SAME = 'Same as the others'
STRENGTHS = {SAME: 1, 'Off': 0, 'Light': .5, 'Medium': 1, 'Strong': 1.6}
IDLE = dualsense.IDLE
# What a back button can be in a game: the number gamepad.py gives that button
GAME = {'Shortcut': None, 'A': 0, 'B': 1, 'X': 2, 'Y': 3, 'LB': 9, 'RB': 10, 'L3': 7, 'R3': 8, '−': 4, '+': 6,
        'Up': 11, 'Down': 12, 'Left': 13, 'Right': 14}
DEFAULTS = {'vibration': SAME, 'idle': 'Never', 'game_L4': 'Shortcut', 'game_R4': 'Shortcut'}


def is_bluetooth(path):
    bus, vendor, _ = dualsense.ids(path)
    return bus == BLUETOOTH and vendor == VENDOR


def stays_still(record):
    """Whether a stored controller is one that cannot vibrate the way it is connected: only Bluetooth ones have an address."""
    return bool(record.get('address')) and any(name in record.get('model', '') for name in STILL.values())


def settings(record, prefs=None):
    """A controller's stored settings. What it has none for follows the person's own choice, as it did before."""
    prefs = prefs or {}
    stored = record.get('options') if isinstance(record, dict) else None
    now = {**DEFAULTS, 'shell': prefs.get('pad_shell', 'Graphite'),
           **{side: prefs.get('paddle_' + side, default) for side, default in PADDLE_DEFAULTS.items()},
           **(stored if isinstance(stored, dict) else {})}
    return {**now, **{side: action_name(now[side]) for side in PADDLE_DEFAULTS}}


def add_game_buttons(pressed, options):
    """`pressed` with the buttons that L4 and R4 stand for in a game."""
    extra = {GAME.get(options['game_' + side]) for side, i in (('L4', 15), ('R4', 16)) if i in pressed} - {None}
    return pressed | extra if extra else pressed


class Motors:
    """The two motors. OSError: another controller, or no permission."""
    def __init__(self, path, folder=None):
        if folder is None and not is_bluetooth(path):
            raise OSError('not an 8BitDo controller on Bluetooth')
        if dualsense.ids(path)[2] in STILL:
            raise OSError('no motors over Bluetooth')
        folder = folder or dualsense.hid_folder(path)
        if MOTORS not in (folder/'report_descriptor').read_bytes():
            raise OSError('no motors')
        node = next(iter((folder/'hidraw').glob('hidraw*')), None)
        if node is None:
            raise OSError('no motors')
        self.path = path
        self.fd = os.open(Path('/dev')/node.name, os.O_WRONLY | os.O_NONBLOCK)

    def set(self, strong, weak):
        """0 to 0xffff each. They keep going until told otherwise."""
        if self.fd is None:
            raise OSError('closed')
        os.write(self.fd, bytes([5, *(min(100, round(v / 0xffff * 100)) for v in (strong, weak)), 0, 0]))

    def close(self):
        if self.fd is None:
            return
        fd, self.fd = self.fd, None
        try:
            os.write(fd, bytes([5, 0, 0, 0, 0]))
        except OSError:
            pass
        os.close(fd)
