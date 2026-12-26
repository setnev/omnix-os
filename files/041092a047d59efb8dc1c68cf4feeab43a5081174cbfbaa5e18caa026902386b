"""Route SDL gamepad input to stable per-player devices for the emulator."""

import ctypes as C
import json
import os
import resource
import struct
import subprocess
import time
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path

from evdev import AbsInfo, InputDevice, UInput, ecodes as E

import bitdo
import dualsense
import fits
import nintendo
import people
import sensitivity
from motion import MotionServer
from vibration import Vibration
from controller_slots import VIRTUAL_VENDOR, default_assignments, scan_controllers, virtual_product
from console_preferences import transform_inputs
from gamepad import AXES, RAW, SDL, decode_paddles, raw_sample
from guide_input import Gate
from presses import Steps
import timing
import virtual_dualsense

INPUT_KEYS = RAW[:11]
VIDEO_GAME_BUS = 0x03  # BUS_USB keeps SDL's GUIDs compatible with controller databases.
VERSION = 0x0101
HATS = (E.ABS_HAT0X, E.ABS_HAT0Y)
AT_REST = {'pressed': frozenset(), 'touches': (), 'sticks': (0, 0, 0, 0), 'triggers': (0, 0), 'gyro': (0, 0, 0)}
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
    kind: str = ''  # a Switch controller: 'pair', 'left', 'right', 'pro' or 'retro'
    slot: int | None = None  # its motion slot on the DSU server; for a pair, the right Joy-Con's
    alt_slot: int | None = None  # a pair's left Joy-Con
    alt_motion: int | None = None  # the place of the left Joy-Con's motion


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
                timing.use(self.data)
        except (OSError, ValueError):
            pass
        return self.data

    def value(self, name, default):
        return self.load().get(name, default)

    def controller(self, key):
        pads = self.value('pad_names', {})
        return dualsense.settings(pads.get(key) if isinstance(pads, dict) else None)

    def sensitivity(self, key):
        pads = self.value('pad_names', {})
        return sensitivity.settings(pads.get(key) if isinstance(pads, dict) else None)

    def switch(self, key):
        pads = self.value('pad_names', {})
        return nintendo.settings(pads.get(key) if isinstance(pads, dict) else None)

    def options(self, key):
        pads = self.value('pad_names', {})
        return bitdo.settings(pads.get(key) if isinstance(pads, dict) else None)


SHARE = 1000  # of processor time for the group this program runs in, where 100 is usual


def share_file():
    """Where the share of this program's group is set, or None."""
    try:
        group = Path('/proc/self/cgroup').read_text().split('::', 1)[1].split('\n', 1)[0]
    except (OSError, IndexError):
        return None
    path = Path('/sys/fs/cgroup' + group) / 'cpu.weight'
    return path if group.endswith('.service') and os.access(path, os.W_OK) else None


MCL_CURRENT, MCL_FUTURE, MCL_ONFAULT = 1, 2, 4


def memory_status(*names):
    """Bytes of these lines of /proc/self/status (VmSize, VmLck, VmRSS, VmSwap ...)."""
    found = {}
    try:
        with open('/proc/self/status') as status:
            for line in status:
                key, _, value = line.partition(':')
                if key in names:
                    found[key] = int(value.split()[0]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return found


def kept_bytes():
    """What is really held in memory for this program (VmLck counts all the address space that is marked)."""
    try:
        with open('/proc/self/smaps_rollup') as rollup:
            return next(int(line.split()[1]) * 1024 for line in rollup if line.startswith('Locked:'))
    except (OSError, ValueError, IndexError, StopIteration):
        return 0


def lock_limit():
    soft = resource.getrlimit(resource.RLIMIT_MEMLOCK)[0]
    return None if soft == resource.RLIM_INFINITY else soft


def keep_in_memory():
    """Keep what this program touches in memory. A PS5 game can leave the console with less than 100 MB free; the kernel
    then swaps out what has not been used for a moment, this program included, and it stalls for seconds at the next
    controller report (4.2, 6.2 and 31 s on 26 December 2026). MCL_ONFAULT locks only the pages really used, about 30 MB;
    the programs it starts are not affected. The kernel counts all the address space it spans against the limit, so it
    must stay well below it (loosen_memory). Returns why not, or None."""
    limit = lock_limit()
    size = memory_status('VmSize').get('VmSize', 0)
    if limit is not None and size > limit // 2:
        return f'it spans {size >> 20} MB and only {limit >> 20} MB may be kept'
    libc = C.CDLL(None, use_errno=True)
    if libc.mlockall(MCL_CURRENT | MCL_FUTURE | MCL_ONFAULT) != 0:
        return os.strerror(C.get_errno())
    return None


def short_turns():
    """Ask for many short turns on a processor instead of a few long ones: such a program does not have to wait until another
    one's turn is over. For this thread only, not for what it starts."""
    if os.uname().machine == 'x86_64':
        wish = struct.pack('=IIQiIQQQ', 48, 0, 1, os.nice(0), 0, 100_000, 0, 0)  # struct sched_attr: usual policy, .1 ms
        C.CDLL(None).syscall(C.c_long(314), 0, wish, 0)


# PS4 and PS5 emulators that read controllers through SDL get Player 1 as a DualSense made in software, which carries motion,
# touches, the light bar and trigger effects (virtual_dualsense.py). The other players keep their uinput stand-ins.
VIRTUAL_DUALSENSE = {'kyty', 'shadps4'}


def sony_products():
    """The product ids of the PlayStation 5 controllers connected now, not counting the ones made here."""
    found = set()
    try:
        names = os.listdir('/sys/bus/hid/devices')
    except OSError:
        return found
    for name in names:
        parts = name.replace('.', ':').split(':')
        if len(parts) < 3 or parts[1].upper() != f'{virtual_dualsense.SONY:04X}':
            continue
        try:
            uevent = Path('/sys/bus/hid/devices', name, 'uevent').read_text()
        except OSError:
            continue
        uniq = next((line[9:] for line in uevent.splitlines() if line.startswith('HID_UNIQ=')), '')
        phys = next((line[9:] for line in uevent.splitlines() if line.startswith('HID_PHYS=')), '')
        if not virtual_dualsense.is_virtual(uniq, phys):
            found.add(int(parts[2], 16))
    return found


def mac_bytes(mac, number):
    return bytes.fromhex(mac.replace(':', '') or f'02000000000{number}')


def turn(vector):
    """Half a turn about the axis out of the face: a sideways Joy-Con (R) as a sideways Wii Remote."""
    x, y, z = vector
    return -x, y, -z


class ControllerBridge:
    feeds = {}  # set in __init__ (here for stand-ins in the tests)
    virtual = {}
    kept, kept_checked = False, 0
    def __init__(self, assignments, contiguous=False, automatic=False, stick_dpad=False, touch=None,
                 bindings=None, deadzone=None, gate=None, backend='', digital=False):
        nintendo.ASK_COLOURS = False  # in a game's own process: the launcher has asked already
        self.assignments = dict(assignments)
        self.backend = backend
        self.switch = {}  # path -> nintendo.Source
        self.lit = {}  # port -> the Switch controller whose player lights show it
        if contiguous:
            for port in range(1, max(map(int, assignments), default=0)):
                self.assignments.setdefault(str(port), {'key': None})
        self.stack = ExitStack()
        self.players = {}
        self.sources = {}
        self.raw = {}
        self.paths = {}
        self.motion = None
        self.feeds = {}
        self.virtual = {}  # port -> virtual_dualsense.VirtualDualSense
        self.virtual_nodes = {}  # port -> its event nodes by name, once the kernel has made them
        self.virtual_held = {}  # port -> its game pad node, kept open: KWin plays mouse with a controller nobody has open
        self.virtual_since = {}
        self.virtual_quiet = {}  # port -> until when what it is sent is the kernel's driver greeting it, not the game
        self.game_triggers = {}  # port -> {'l2': effect, 'r2': effect} that the game has set, None for its own off
        self.prefs = ControllerPrefs()
        self.scan_at = 0
        self.automatic = automatic
        self.stick_dpad = stick_dpad
        self.digital = digital  # the console has no stick: a controller without a D-pad steers with its own
        self.steer = set()  # the ports of those
        self.touch = touch
        self.bindings = bindings or {}
        self.deadzone = deadzone
        self.touch_input = (0, 0, False)
        self.gate = Gate(gate) if gate else None  # the launcher closes it while its Guide lies over the game
        self.told = None
        self.was_shut = False
        self.round_at = None
        self.rounds = self.late = self.longest = 0
        self.share = share_file()
        self.kept = False  # its memory is kept in place (keep_in_memory)
        self.kept_checked = 0
        Steps.LEAST = Steps.GAME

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
            self.vibration = Vibration(self.players, lambda port: self.paths.get(port), self.options,
                                       lambda port: self.virtual[port].rumble if port in self.virtual else None)
            self.stack.callback(self.vibration.close)  # ahead of the pads it listens to
            if self.backend in VIRTUAL_DUALSENSE and 1 in self.players:
                self.make_virtual(1)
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
            if self.gate:
                self.stack.callback(self.gate.close)
                self.gate.here()
            return self
        except BaseException:
            self.stack.close()
            raise

    def __exit__(self, *exc):
        kept = f', {kept_bytes() >> 20} MB kept in memory' if self.kept else ''
        print(f'Controllers: {self.rounds} rounds, {self.late} of them late by .05 s or more, the longest took {self.longest:.2f} s{kept}', flush=True)
        for pad in self.raw.values():
            pad.close()
        for source in self.switch.values():
            source.close()
        nintendo.keep(())
        self.stack.close()
        dualsense.keep(())

    @staticmethod
    def mapping(pad):
        return f'{pad.guid},{pad.name},{MAPPING}'

    def environment(self):
        # Other SDL devices stay visible to Bazzite and the launcher.
        stand_ins = [pad for port, pad in self.players.items() if port not in self.virtual]
        only_players = ','.join([*(f'0x{virtual_dualsense.SONY:04x}/0x{v.product:04x}' for v in self.virtual.values()),
                                 *(f'0x{VIRTUAL_VENDOR:04x}/0x{pad.product:04x}' for pad in stand_ins)])
        env = {
            'SDL_GAMECONTROLLERCONFIG': '\n'.join(self.mapping(pad) for pad in self.players.values()),
            'SDL_GAMECONTROLLER_IGNORE_DEVICES_EXCEPT': only_players,
            'SDL_GAMECONTROLLER_IGNORE_DEVICES': '',
            'SDL_GAMECONTROLLER_USE_BUTTON_LABELS': '0',
            'SDL_JOYSTICK_HIDAPI': '0',
            # SDL adds explicitly provided Linux event devices in this order.
            'SDL_JOYSTICK_DEVICE': ':'.join(pad.pad.device.path for pad in stand_ins),
            'SDL_JOYSTICK_LINUX_CLASSIC': '0',
            'SDL_LINUX_JOYSTICK_CLASSIC': '0',
        }
        if self.virtual:  # SDL's own PS5 driver reads the virtual DualSense whole: touchpad, motion, lights, triggers
            env.update({'SDL_JOYSTICK_HIDAPI': '1', 'SDL_JOYSTICK_HIDAPI_PS5': '1'})
        return env

    def make_virtual(self, port):
        """Player `port` as a DualSense made in software, if the console lets this program make one."""
        there = sony_products()
        product = next((p for p in (virtual_dualsense.EDGE, virtual_dualsense.DUALSENSE) if p not in there), None)
        if product is None:  # both kinds in hands already: the game could not tell ours from theirs
            print('Controllers: no virtual DualSense: a DualSense and a DualSense Edge are both connected', flush=True)
            return
        try:
            pad = virtual_dualsense.VirtualDualSense(port, product, on_output=lambda found: self.game_output(port, found))
        except OSError as error:
            print('Controllers: no virtual DualSense:', error, flush=True)
            return
        self.stack.callback(pad.close)
        self.virtual[port] = pad
        self.virtual_since[port] = time.monotonic()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:  # the kernel's driver asks it a few things first
            nodes = pad.nodes()
            if pad.name in nodes and pad.nodes('hidraw'):
                self.virtual_nodes[port] = nodes
                self.virtual_quiet[port] = time.monotonic() + 1  # its light bar to blue: the game starts later than that
                break
            time.sleep(.02)
        else:
            print('Controllers: the virtual DualSense did not appear in time', flush=True)
            return
        hidraw = next(iter(pad.nodes('hidraw').values()))
        game_pad = self.virtual_nodes[port][pad.name]
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and not (os.access(hidraw, os.R_OK | os.W_OK) and os.access(game_pad, os.R_OK)):
            time.sleep(.02)  # udev lets the player at them a moment after they appear
        # KWin turns a controller that nobody has open into a mouse and keyboard, and the game reads this one through
        # hidraw: the bridge keeps its game pad node open, once now and once more when KWin surely watches it
        self.virtual_held[port] = held = []
        self.stack.callback(lambda: [device.close() for device in held])
        self.hold_virtual(port)
        self.keep_virtual_touchpad()
        if not os.access(hidraw, os.R_OK | os.W_OK):
            print(f'Controllers: the game may not open {hidraw}: only buttons and sticks will reach it', flush=True)

    def hold_virtual(self, port):
        try:
            self.virtual_held[port].append(InputDevice(self.virtual_nodes[port][self.virtual[port].name]))
        except (OSError, KeyError):
            pass

    def keep_virtual_touchpad(self):
        """The desktop takes a DualSense's touchpad for a mouse. The game reads the virtual one itself: KWin is asked to
        leave it alone, again in the first seconds, before which KWin may not know it yet."""
        for port, pad in self.virtual.items():
            age = time.monotonic() - self.virtual_since.get(port, 0)
            if age > 8:
                continue
            if len(self.virtual_held.get(port, ())) < (1 if age <= 1.5 else 2):
                self.hold_virtual(port)
            node = self.virtual_nodes.get(port, {}).get(f'{pad.name} Touchpad')
            if not node:
                continue
            try:
                subprocess.Popen(['busctl', '--user', 'set-property', 'org.kde.KWin',
                                  '/org/kde/KWin/InputDevice/' + Path(node).name, 'org.kde.KWin.InputDevice', 'enabled',
                                  'b', 'false'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
            except OSError:
                pass

    def game_output(self, port, found):
        """What the game sent to its virtual DualSense, on that controller's thread: vibration goes to the vibration
        thread, the light bar and trigger effects to the DualSense in the player's hands."""
        if time.monotonic() < self.virtual_quiet.get(port, float('inf')):
            return
        if 'rumble' in found:
            self.vibration.poke()
        pad = dualsense.get(self.paths.get(port)) if port in self.players else None
        if not pad:
            return
        settings = self.prefs.controller(self.players[port].key)
        if 'light' in found and settings['light'] != 'Off':
            scale = dualsense.BRIGHTNESS.get(settings['brightness'], 1)
            pad.set(light=tuple(round(v * scale) for v in found['light']))
        sides = {side: found[side] for side in ('l2', 'r2') if side in found}
        if sides:
            mine = self.game_triggers.setdefault(port, {})
            for side, effect in sides.items():
                mine[side] = None if effect[0] in (0x00, 0x05) else effect
            if port not in self.vibration.shaking:  # while it shakes them, the vibration thread puts them back after
                chosen = self.options(port)['chosen']
                pad.set(l2=chosen[0], r2=chosen[1])

    def keep_share(self):
        """The desktop gives the window in front a hundred times the processor time of any other program, this one included.
        While Gran Turismo 6 loaded and kept all processors busy, its buttons came through up to 1.4 s late (25 December
        2026). Ten times the usual share gets this program its turn at once and leaves the game its own: a twentieth of one
        processor is all it needs. With every change of the window in front the desktop takes it back."""
        try:
            if self.share and int(self.share.read_text()) < SHARE:
                self.share.write_text(str(SHARE))
        except (OSError, ValueError):
            self.share = None

    def keep_in_memory(self):
        """From the game's start on, in the game's controller process only."""
        why = keep_in_memory()
        self.kept = why is None
        print('Controllers: kept in memory' if self.kept else f'Controllers: not kept in memory: {why}', flush=True)

    def loosen_memory(self):
        """Should this program ever span three quarters of what it may keep, it lets go of it rather than be refused
        memory in the middle of a game."""
        if not self.kept or time.monotonic() < self.kept_checked + 5:
            return
        self.kept_checked = time.monotonic()
        limit = lock_limit()
        size = memory_status('VmSize').get('VmSize', 0)
        if limit is not None and size > limit * 3 // 4:
            C.CDLL(None, use_errno=True).munlockall()
            self.kept = False
            print(f'Controllers: no longer kept in memory: it spans {size >> 20} MB of {limit >> 20} MB', flush=True)

    def refresh(self):
        self.keep_share()
        self.loosen_memory()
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
        for path in self.switch.keys() - paths:
            self.switch.pop(path).close()
        nintendo.keep(self.switch.keys() | paths)
        sources = {}
        for pad in self.players.values():
            path = inventory.get(pad.key)
            if not path:
                continue
            if nintendo.kind(path):
                # Ryujinx wants a Joy-Con as it is and turns it itself; every other emulator gets it held sideways
                try:
                    source = self.switch.get(path) or nintendo.Source(path, self.backend == 'ryujinx')
                except (OSError, SystemError):
                    continue
                self.switch[path] = source
                pad.kind = source.kind
                sources[pad.port] = (nintendo.Source.sample, source)
                if self.lit.get(pad.port) != path:
                    self.lit[pad.port] = path
                    nintendo.set_lights(path, nintendo.pattern(self.prefs.switch(pad.key)['lights'], pad.port))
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
        if self.virtual:
            self.keep_virtual_touchpad()
        if self.digital:
            there = {port: fits.has(self.paths[port]) or fits.ALL for port in sources}
            self.steer = {port for port, names in there.items() if 'up' not in names}
        self.scan_at = time.monotonic() + .5
        if self.gate:
            playing = {port: pad.key for port, pad in self.players.items() if port in sources}
            if playing != self.told:
                self.told = playing
                self.gate.tell(playing)

    def options(self, port):
        """What this player's controller page says about vibration in games."""
        settings = self.prefs.controller(self.players[port].key)
        game = self.game_triggers.get(port, {})  # a game's own trigger effects come first, as on a PS5
        return {'scale': bitdo.STRENGTHS.get(self.prefs.options(self.players[port].key)['vibration'], 1),
                'level': self.prefs.value('game_haptics', 'Medium'), 'triggers': settings['shake'] == 'Shake with the game',
                'chosen': [game.get(side) or dualsense.TRIGGERS.get(settings[side], dualsense.TRIGGERS['Off'])
                           for side in ('l2', 'r2')]}

    def start_motion(self):
        """Offer the motion of every PS5 and Switch controller to the emulator. The slot is the player's number; the left
        Joy-Con of a pair gets a slot that no player has."""
        slots, alt = {}, []
        self.feeds = {}  # slot -> ('ps5', port) or ('switch', the half's event path, turned)
        self.slot_port = {}  # slot -> the player whose controller it is
        for port, pad in sorted(self.players.items()):
            path = self.paths.get(port)
            pad.rumble = bool(path) and self.prefs.value('game_haptics', 'Medium') != 'Off'
            if port > 4 or not path:
                continue
            if dualsense.model(path) and self.prefs.controller(pad.key)['motion'] == 'On' and dualsense.get(path):
                slots[port - 1] = bytes.fromhex(dualsense.address(path).replace(':', '') or f'02000000000{port}')
                self.feeds[port - 1] = ('ps5', port)
                self.slot_port[port - 1] = port
            elif nintendo.kind(path) and self.prefs.switch(pad.key)['motion'] == 'On':
                parts = nintendo.halves(path)
                if not nintendo.motion(parts[-1]):
                    continue
                # a Joy-Con (R) held sideways points the other way than a Wii Remote does
                turned = self.backend in ('dolphin', 'primehack') and nintendo.kind(path) == 'right'
                slots[port - 1] = mac_bytes(nintendo.address(parts[-1]), port)
                self.feeds[port - 1] = ('switch', parts[-1], turned)
                self.slot_port[port - 1] = port
                pad.slot = port - 1
                if len(parts) > 1 and nintendo.motion(parts[0]):
                    alt.append((pad, parts[0]))
        free = [slot for slot in range(4) if slot not in slots and slot + 1 not in self.players]
        for (pad, half), slot in zip(alt, free):
            slots[slot] = mac_bytes(nintendo.address(half), slot + 1)
            self.feeds[slot] = ('switch', half, False)
            self.slot_port[slot] = pad.port
            pad.alt_slot = slot
        if not slots:
            return
        try:
            self.motion = MotionServer(dict(sorted(slots.items())))
        except OSError:  # another program offers motion on this console already
            for pad in self.players.values():
                pad.slot = pad.alt_slot = None
            return
        self.stack.callback(self.motion.close)
        places = {slot: place for place, slot in enumerate(sorted(slots))}
        for port, pad in self.players.items():
            if port - 1 in places:
                pad.motion = places[port - 1]
            if pad.alt_slot is not None:
                pad.alt_motion = places[pad.alt_slot]

    def update_motion(self, shut=False):
        self.motion.update(self.motion_states(shut))

    def motion_states(self, shut=False):
        """slot -> the motion of the controller behind it now, turned as far as its player likes."""
        states = {}
        for slot in self.feeds or (self.motion.slots if self.motion else ()):
            feed = self.feeds.get(slot, ('ps5', slot + 1))
            if feed[0] == 'ps5':
                pad = dualsense.get(self.paths.get(feed[1]))
                state = pad.read() if pad else None
                if state:
                    states[slot] = {**state, 'wireless': pad.wireless, **(AT_REST if shut else {})}
                continue
            found = nintendo.motion(feed[1])
            state = found.read() if found else None
            if state:
                if feed[2]:
                    state = {**state, 'accel': turn(state['accel']), 'gyro': turn(state['gyro'])}
                states[slot] = {**state, 'wireless': found.bluetooth, **(AT_REST if shut else {})}
        for slot, state in states.items():  # how much a turn of the hand turns in the game: the player's own choice
            port = self.slot_port.get(slot)
            if port in self.players and (k := sensitivity.number(self.prefs.sensitivity(self.players[port].key)['motion']) / 100) != 1:
                states[slot] = {**state, 'gyro': tuple(v * k for v in state['gyro'])}
        return states

    def feed_virtual(self, port, virtual, buttons, values, hat, shut, motion):
        """One round for a virtual DualSense: what the bridge made of the player's buttons and sticks, with the touches
        and the motion of the controller in their hands, which a uinput stand-in could not carry."""
        real = dualsense.get(self.paths.get(port))
        state = (real.read() if real else None) or {}  # read here too: with motion off nothing else reads it in a game
        moved = motion.get(port - 1) or {}  # the player's own controller has slot port - 1 (start_motion)
        virtual.set(buttons=tuple(sorted(b for b in buttons if b <= 10)),
                    sticks=tuple(min(1, max(-1, v)) for v in values[:4]),
                    triggers=tuple(min(1, max(0, v)) for v in values[4:6]), hat=hat,
                    touches=() if shut else tuple(state.get('touches', ())[:2]),
                    touchpad=not shut and dualsense.TOUCH in state.get('pressed', ()),
                    gyro=tuple(moved.get('gyro', (0, 0, 0))), accel=tuple(moved.get('accel', (0, 1, 0))),
                    battery=state.get('battery', 100), charging=bool(state.get('charging')))

    def update(self):
        now, before = time.monotonic(), self.round_at
        if before:  # a hundredth of a second is usual; a game that shakes its pad may be waiting too
            took = now - before
            self.rounds, self.late, self.longest = self.rounds + 1, self.late + (took > .05), max(self.longest, took)
            if took > 1:
                print(f'Controllers: the bridge stood still for {took:.1f} s', flush=True)
        self.round_at = now
        shut = bool(self.gate and self.gate.wait.up())
        if shut != self.was_shut:  # looking for controllers takes a while: not while they change hands
            self.was_shut = shut
            self.scan_at = max(self.scan_at, time.monotonic() + .2)
        motion = self.motion_states(shut) if self.motion or self.feeds and self.virtual else {}
        if self.motion:
            self.motion.update(motion)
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
            if shut:  # the launcher has the controllers: the game sees them at rest
                buttons, values = set(), (0,) * 6
            values = sensitivity.shaper(self.prefs.sensitivity(pad.key))(values)  # dead zones and curves of this controller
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
            if (self.stick_dpad or port in self.steer) and not (hat_x or hat_y):
                hat_x = int(values[0] > .55) - int(values[0] < -.55)
                hat_y = int(values[1] > .55) - int(values[1] < -.55)
            axes = (
                *(round(min(1, max(-1, value)) * 32767) for value in values[:4]),
                *(round(min(1, max(0, value)) * 32767) for value in values[4:]),
                hat_x, hat_y,
            )
            if virtual := self.virtual.get(port):
                self.feed_virtual(port, virtual, buttons, values, (hat_x, hat_y), shut, motion)
            keys = frozenset(k for k in buttons if k < len(INPUT_KEYS))
            if (keys, axes) != (pad.buttons, pad.axes):
                for button in keys ^ pad.buttons:
                    pad.pad.write(E.EV_KEY, INPUT_KEYS[button], int(button in keys))
                for code, old, current in zip((*AXES, *HATS), pad.axes, axes):
                    if old != current:
                        pad.pad.write(E.EV_ABS, code, current)
                pad.pad.syn()
                pad.buttons, pad.axes = keys, axes
        if self.gate:
            self.gate.answer(shut)
