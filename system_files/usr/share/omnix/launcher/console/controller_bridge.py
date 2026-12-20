"""Route SDL gamepad input to stable per-player devices for the emulator."""

import ctypes as C
import json
import time
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path

from evdev import AbsInfo, InputDevice, UInput, ecodes as E

import bitdo
import dualsense
import people
from motion import MotionServer
from vibration import Vibration
from controller_slots import VIRTUAL_VENDOR, default_assignments, scan_controllers, virtual_product
from console_preferences import transform_inputs
from gamepad import AXES, RAW, SDL, decode_paddles, raw_sample

INPUT_KEYS = RAW[:11]
VIDEO_GAME_BUS = 0x03  # BUS_USB keeps SDL's GUIDs compatible with controller databases.
VERSION = 0x0101
HATS = (E.ABS_HAT0X, E.ABS_HAT0Y)
MAPPING = (
    'a:b0,b:b1,x:b2,y:b3,leftshoulder:b4,rightshoulder:b5,back:b6,start:b7,guide:b8,'
    'leftstick:b9,rightstick:b10,leftx:a0,lefty:a1,lefttrigger:a2,rightx:a3,righty:a4,'
    'righttrigger:a5,dpup:h0.1,dpright:h0.2,dpdown:h0.4,dpleft:h0.8,platform:Linux,'
)


class GUID(C.Structure):
    _fields_ = [('data', C.c_ubyte * 16)]


@dataclass
class Player:
    port: int
    key: str
    name: str
    product: int
    pad: UInput
    guid: str = ''
    buttons: frozenset = frozenset()
    axes: tuple = (0,) * 8
    motion: int | None = None  # the place of its motion among the emulator's motion devices
    rumble: bool = False


def axis_info():
    stick = AbsInfo(0, -32768, 32767, 0, 128, 0)
    trigger = AbsInfo(0, 0, 32767, 0, 0, 0)
    hat = AbsInfo(0, -1, 1, 0, 0, 0)
    return [
        *[(axis, stick) for axis in AXES[:4]],
        *[(axis, trigger) for axis in AXES[4:]],
        *[(axis, hat) for axis in HATS],
    ]


def sdl_function(sdl, name, restype, args):
    fn = getattr(sdl.lib, name)
    fn.restype = restype
    fn.argtypes = args
    return fn


class ControllerPrefs:
    """The controller pages' settings, followed while a game runs."""
    def __init__(self, path=people.ROOT / 'system.json', load=people.load_prefs):
        self.read = load
        self.path, self.stamp, self.at, self.data = path, None, 0, {}

    def load(self):
        now = time.monotonic()
        if now < self.at:
            return self.data
        self.at = now + .5
        try:
            stamp = self.path.stat().st_mtime_ns
            if stamp != self.stamp:
                self.data, self.stamp = self.read(), stamp
        except (OSError, ValueError):
            pass
        return self.data

    def value(self, name, default):
        return self.load().get(name, default)

    def controller(self, key):
        pads = self.value('pad_names', {})
        return dualsense.settings(pads.get(key) if isinstance(pads, dict) else None)

    def options(self, key):
        pads = self.value('pad_names', {})
        return bitdo.settings(pads.get(key) if isinstance(pads, dict) else None)


class ControllerBridge:
    def __init__(self, assignments, contiguous=False, automatic=False, stick_dpad=False, touch=None,
                 bindings=None, deadzone=None):
        self.assignments = dict(assignments)
        if contiguous:
            for port in range(1, max(map(int, assignments), default=0)):
                self.assignments.setdefault(str(port), {'key': None})
        self.stack = ExitStack()
        self.players = {}
        self.sources = {}
        self.raw = {}
        self.paths = {}
        self.motion = None
        self.prefs = ControllerPrefs()
        self.scan_at = 0
        self.automatic = automatic
        self.stick_dpad = stick_dpad
        self.touch = touch
        self.bindings = bindings or {}
        self.deadzone = deadzone
        self.touch_input = (0, 0, False)

    def __enter__(self):
        try:
            self.sdl = SDL()
            self.stack.callback(self.sdl.close)
            vendor = sdl_function(self.sdl, 'SDL_JoystickGetDeviceVendor', C.c_uint16, [C.c_int])
            product = sdl_function(self.sdl, 'SDL_JoystickGetDeviceProduct', C.c_uint16, [C.c_int])
            guid = sdl_function(self.sdl, 'SDL_JoystickGetDeviceGUID', GUID, [C.c_int])
            add = sdl_function(self.sdl, 'SDL_GameControllerAddMapping', C.c_int, [C.c_char_p])
            for key, record in sorted(self.assignments.items(), key=lambda item: int(item[0])):
                port = int(key)
                name = f'Omnix Player {port}'
                pid = virtual_product(port)
                pad = self.stack.enter_context(UInput(
                    {E.EV_KEY: INPUT_KEYS, E.EV_ABS: axis_info(), E.EV_FF: [E.FF_RUMBLE]},
                    name=name, bustype=VIDEO_GAME_BUS, vendor=VIRTUAL_VENDOR, product=pid,
                    version=VERSION, devnode='/dev/uinput', max_effects=16,
                ))
                self.players[port] = Player(port, record['key'], name, pid, pad)
            self.vibration = Vibration(self.players, lambda port: self.paths.get(port), self.options)
            self.stack.callback(self.vibration.close)  # ahead of the pads it listens to
            by_product = {pad.product: pad for pad in self.players.values()}
            deadline = time.monotonic() + 4
            while not all(pad.guid for pad in self.players.values()):
                if time.monotonic() >= deadline:
                    raise OSError('The virtual player controllers did not become available.')
                self.sdl.update()
                for i in range(self.sdl.lib.SDL_NumJoysticks()):
                    pid = product(i)
                    if vendor(i) != VIRTUAL_VENDOR or pid not in by_product:
                        continue
                    pad = by_product[pid]
                    if not pad.guid:
                        pad.guid = bytes(guid(i).data).hex()
                        if add(self.mapping(pad).encode()) < 0:
                            raise OSError(f'Could not map the virtual controller for player {pad.port}.')
                if not all(pad.guid for pad in self.players.values()):
                    time.sleep(.04)
            self.refresh()
            self.start_motion()
            return self
        except BaseException:
            self.stack.close()
            raise

    def __exit__(self, *exc):
        for pad in self.raw.values():
            pad.close()
        self.stack.close()
        dualsense.keep(())

    @staticmethod
    def mapping(pad):
        return f'{pad.guid},{pad.name},{MAPPING}'

    def environment(self):
        # Other SDL devices stay visible to Bazzite and the launcher.
        only_players = ','.join(f'0x{VIRTUAL_VENDOR:04x}/0x{pad.product:04x}' for pad in self.players.values())
        return {
            'SDL_GAMECONTROLLERCONFIG': '\n'.join(self.mapping(pad) for pad in self.players.values()),
            'SDL_GAMECONTROLLER_IGNORE_DEVICES_EXCEPT': only_players,
            'SDL_GAMECONTROLLER_IGNORE_DEVICES': '',
            'SDL_GAMECONTROLLER_USE_BUTTON_LABELS': '0',
            'SDL_JOYSTICK_HIDAPI': '0',
            # SDL adds explicitly provided Linux event devices in this order.
            'SDL_JOYSTICK_DEVICE': ':'.join(pad.pad.device.path for pad in self.players.values()),
            'SDL_JOYSTICK_LINUX_CLASSIC': '0',
            'SDL_LINUX_JOYSTICK_CLASSIC': '0',
        }

    def refresh(self):
        devices = scan_controllers()
        inventory = {device.key: device.path for device in devices}
        if self.automatic and not self.players[1].key:
            if first := default_assignments(devices, 1).get('1'):
                self.players[1].key = first['key']
        handles = {details[3]: details[-1] for details in self.sdl.devices().values()}
        self.paths = {port: inventory[pad.key] for port, pad in self.players.items() if pad.key in inventory}
        dualsense.keep(self.paths.values())
        paths = {inventory[pad.key] for pad in self.players.values() if pad.key in inventory}
        for path in self.raw.keys() - paths | self.raw.keys() & handles.keys():
            self.raw.pop(path).close()
        sources = {}
        for pad in self.players.values():
            path = inventory.get(pad.key)
            if not path:
                continue
            if path in handles:
                sources[pad.port] = (self.sdl.sample, handles[path])
            else:
                try:
                    device = self.raw.get(path)
                    if device is None:
                        self.raw[path] = device = InputDevice(path)
                    sources[pad.port] = (raw_sample, device)
                except OSError:
                    continue
        self.sources = sources
        self.scan_at = time.monotonic() + .5

    def options(self, port):
        """What this player's controller page says about vibration in games."""
        settings = self.prefs.controller(self.players[port].key)
        return {'scale': bitdo.STRENGTHS.get(self.prefs.options(self.players[port].key)['vibration'], 1),
                'level': self.prefs.value('game_haptics', 'Medium'), 'triggers': settings['shake'] == 'Shake with the game',
                'chosen': [dualsense.TRIGGERS.get(settings[side], dualsense.TRIGGERS['Off']) for side in ('l2', 'r2')]}

    def start_motion(self):
        """Offer the motion of every PS5 controller to the emulator; the slot is the player's number."""
        slots = {}
        for port, pad in sorted(self.players.items()):
            path = self.paths.get(port)
            pad.rumble = bool(path) and self.prefs.value('game_haptics', 'Medium') != 'Off'
            if port <= 4 and path and dualsense.model(path) and self.prefs.controller(pad.key)['motion'] == 'On' \
                    and dualsense.get(path):
                slots[port - 1] = bytes.fromhex(dualsense.address(path).replace(':', '') or f'02000000000{port}')
        if not slots:
            return
        try:
            self.motion = MotionServer(slots)
        except OSError:  # another program offers motion on this console already
            return
        self.stack.callback(self.motion.close)
        for place, slot in enumerate(slots):
            self.players[slot + 1].motion = place

    def update_motion(self):
        states = {}
        for slot in self.motion.slots:
            pad = dualsense.get(self.paths.get(slot + 1))
            state = pad.read() if pad else None
            if state:
                states[slot] = {**state, 'wireless': pad.wireless}
        self.motion.update(states)

    def update(self):
        if self.motion:
            self.update_motion()
        self.sdl.update()
        if time.monotonic() >= self.scan_at:
            self.refresh()
        for port, pad in self.players.items():
            try:
                if source := self.sources.get(port):
                    sample, handle = source
                    buttons, values = sample(handle)
                else:
                    buttons, values = set(), (0,) * 6
            except (OSError, SystemError):
                buttons, values = set(), (0,) * 6
                self.scan_at = 0
            buttons = decode_paddles(buttons)  # L4/R4 combos never reach the game as stick clicks
            held = {15, 16} & buttons
            buttons, values = transform_inputs(buttons, values, self.bindings, self.deadzone)
            if held:
                buttons = bitdo.add_game_buttons(buttons | held, self.prefs.options(pad.key))
            if self.touch and port == 1:
                pointer_mode = self.touch == 'melonds' or 7 in buttons
                self.touch_input = (*values[2:4], 8 in buttons) if pointer_mode else (0, 0, 8 in buttons)
                if pointer_mode and self.touch == 'azahar':
                    values = (*values[:2], 0, 0, *values[4:])
            hat_x = int(14 in buttons) - int(13 in buttons)
            hat_y = int(12 in buttons) - int(11 in buttons)
            if self.stick_dpad and not (hat_x or hat_y):
                hat_x = int(values[0] > .55) - int(values[0] < -.55)
                hat_y = int(values[1] > .55) - int(values[1] < -.55)
            axes = (
                *(round(min(1, max(-1, value)) * 32767) for value in values[:4]),
                *(round(min(1, max(0, value)) * 32767) for value in values[4:]),
                hat_x, hat_y,
            )
            keys = frozenset(k for k in buttons if k < len(INPUT_KEYS))
            if (keys, axes) != (pad.buttons, pad.axes):
                for button in keys ^ pad.buttons:
                    pad.pad.write(E.EV_KEY, INPUT_KEYS[button], int(button in keys))
                for code, old, current in zip((*AXES, *HATS), pad.axes, axes):
                    if old != current:
                        pad.pad.write(E.EV_ABS, code, current)
                pad.pad.syn()
                pad.buttons, pad.axes = keys, axes
