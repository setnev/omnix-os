"""Persistent physical-controller assignments for each emulated console."""

import hashlib
import json
import os
import tempfile
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

import people
import virtual_dualsense

VIRTUAL_VENDOR = 0x1209
VIRTUAL_PRODUCT = 0x6c00

# Player limits refer to the emulated console and the supported input adapter.
PORTS = {
    'ryujinx': 8, 'rpcs3': 7, 'dolphin': 4, 'primehack': 1, 'cemu': 8,
    'pcsx2': 4, 'duckstation': 4, 'xemu': 4, 'xenia': 4,
    'snes9x': 4, 'nestopia': 4, 'flycast': 4, 'rmg': 4, 'shadps4': 4, 'kyty': 4, 'blastem': 2,
    'sameboy': 1, 'mgba': 1, 'melonds': 1, 'azahar': 1, 'ppsspp': 1, 'vita3k': 1, 'ares': 4,
}
SYSTEM_BACKENDS = {
    'switch': 'ryujinx', 'ps3': 'rpcs3', 'gc': 'dolphin', 'wii': 'dolphin',
    'wiiu': 'cemu', 'ps2': 'pcsx2', 'psx': 'duckstation', 'xbox': 'xemu',
    'xbox360': 'xenia', 'snes': 'snes9x', 'nes': 'nestopia', 'n64': 'rmg',
    'dreamcast': 'flycast', 'naomi': 'flycast', 'naomi2': 'flycast', 'atomiswave': 'flycast',
    'ps4': 'shadps4', 'ps5': 'kyty', 'psvita': 'vita3k', 'genesis': 'blastem', 'megadrive': 'blastem',
    'sfc': 'snes9x', 'snesna': 'snes9x', 'primehack': 'primehack',
    'gb': 'sameboy', 'gbc': 'sameboy', 'gba': 'mgba', 'nds': 'melonds', 'n3ds': 'azahar', 'psp': 'ppsspp',
}
RETROARCH_SYSTEMS = {
    '3do': 4, 'arcade': 4, 'cps': 4, 'cps1': 4, 'cps2': 4, 'cps3': 4,
    'famicom': 4, 'fba': 4, 'fbneo': 4, 'fds': 4, 'n64dd': 4, 'naomigd': 4,
    'neogeo': 2, 'neogeocd': 2, 'neogeocdjp': 2, 'pcengine': 4, 'pcenginecd': 4,
    'saturn': 4, 'saturnjp': 4, 'satellaview': 4, 'sufami': 4, 'stv': 4,
    'supergrafx': 4, 'tg16': 4, 'tg-cd': 4, 'mastersystem': 2, 'mark3': 2,
    'megacd': 4, 'megacdjp': 4, 'megadrivejp': 4, 'segacd': 4,
    'sega32x': 2, 'sega32xjp': 2, 'sega32xna': 2,
    'genesis': 2,
}


@dataclass(frozen=True)
class Controller:
    key: str
    name: str
    path: str
    transport: str
    address: str = ''  # what it is known by: its own address or serial number, else the USB port
    port: bool = False


def virtual_product(port):
    return VIRTUAL_PRODUCT + port


def is_virtual(vendor, product):
    return vendor == VIRTUAL_VENDOR and VIRTUAL_PRODUCT < product <= VIRTUAL_PRODUCT + 8


def is_player_pad(path):
    """Whether an event device is one of our own virtual pads, from the kernel's list, so without opening it.

    A game that stores an effect on its pad keeps the device locked until the bridge has answered. evdev asks a device
    what it is without letting go of Python's lock, so a bridge that opens a player's pad in that moment waits for the
    game, and the game for the bridge: both stand still until the kernel gives up after 30 seconds."""
    folder = Path('/sys/class/input')/Path(path).name/'device'
    try:
        if is_virtual(*(int((folder/'id'/name).read_text(), 16) for name in ('vendor', 'product'))):
            return True
    except (OSError, ValueError):
        return False
    try:  # the DualSense the bridge makes for PS4 and PS5 games (virtual_dualsense.py): the kernel's driver names its nodes
        return virtual_dualsense.is_virtual((folder/'uniq').read_text().strip(), (folder/'phys').read_text().strip())
    except OSError:
        return False


def aliases(directory):
    try:
        return {str(path.resolve()): path.name for path in sorted(directory.glob('*event*'))}
    except OSError:
        return {}


@dataclass(frozen=True)
class Facts:
    """What a device says about itself. That stays the same for as long as it is there."""
    info: tuple
    name: str
    phys: str
    uniq: str
    keys: tuple
    axes: tuple = ()


_facts = {}  # path -> (which device it was, Facts)


def facts(path):
    """Opening and closing every device again and again held up the bridge for a moment twice a second."""
    node = os.stat(path)
    which = node.st_rdev, node.st_ino, node.st_ctime_ns
    known = _facts.get(path)
    if known and known[0] == which:
        return known[1]
    from evdev import InputDevice, ecodes as E

    device = InputDevice(path)
    try:
        can = device.capabilities(absinfo=False)
        found = Facts(device.info, device.name, device.phys, device.uniq, tuple(can.get(E.EV_KEY, [])), tuple(can.get(E.EV_ABS, [])))
    finally:
        device.close()
    _facts[path] = which, found
    return found


def scan_controllers(names=None):
    """Use a serial or stable kernel path rather than a recyclable event number. Two Joy-Cons that belong together come back
    as one controller (nintendo.combine); names: pad_names to decide that by, else system.json's."""
    from evdev import ecodes as E, list_devices
    import nintendo

    by_id = aliases(Path('/dev/input/by-id'))
    by_path = aliases(Path('/dev/input/by-path'))
    result = []
    paths = list_devices()
    for path in set(_facts) - set(paths):
        _facts.pop(path, None)
    for path in paths:
        try:
            if is_player_pad(path):
                continue
            device = facts(path)
            ids, keys = device.info, device.keys
            if is_virtual(ids.vendor, ids.product):
                continue
            if E.BTN_SOUTH not in keys and E.BTN_TRIGGER not in keys and E.BTN_DPAD_UP not in keys:
                continue
            # Evdev may be supplied by Steam Input. Its identity is distinct from
            # the physical pad and can change each time Steam starts.
            if ids.vendor == 0x28de and str(device.phys).startswith(('input', 'steam')):
                continue
            identity = device.uniq or by_path.get(path) or device.phys or by_id.get(path)
            if not identity:
                continue
            # A PlayStation pad gives its Bluetooth address on a cable too: one controller, one name, either way
            bus = 0x05 if ids.vendor == 0x054c and device.uniq else ids.bustype
            token = f'{bus}:{ids.vendor:04x}:{ids.product:04x}:{identity}'
            key = hashlib.sha256(token.encode()).hexdigest()[:24]
            transport = {0x05: 'Bluetooth', 0x03: 'USB'}.get(ids.bustype, 'Connected')
            result.append(Controller(key, device.name, path, transport, str(identity), not device.uniq))
        except (OSError, SystemError):
            continue
    result = nintendo.combine(result, names)
    # Disambiguate identical product names without exposing serial numbers.
    counts = Counter(pad.name for pad in result)
    used = Counter()
    ordered = []
    for pad in sorted(result, key=lambda item: (item.name.casefold(), item.key)):
        used[pad.name] += 1
        name = f'{pad.name} ({used[pad.name]})' if counts[pad.name] > 1 else pad.name
        ordered.append(replace(pad, name=name))
    return ordered


def player_limit(system, backend):
    return min(4, RETROARCH_SYSTEMS.get(system, 0) if backend == 'retroarch' else PORTS.get(backend, 0))


def automatic_limit(system, backend):
    # Multitap can change how a game identifies controllers on its original ports.
    limit = player_limit(system, backend)
    return min(limit, 2) if backend in {'duckstation', 'pcsx2', 'snes9x'} else limit


def default_assignments(controllers, limit, first_path=''):
    """Give Player 1 to the controller in use, then follow connection order."""
    def order(pad):
        number = pad.path.split('+')[0].removeprefix('/dev/input/event')
        return pad.path != first_path, int(number) if number.isdecimal() else float('inf'), pad.key

    unique = {pad.key: pad for pad in controllers}
    return {str(i): {'key': pad.key, 'name': pad.name}
            for i, pad in enumerate(sorted(unique.values(), key=order)[:limit], 1)}


def load_assignments(path=None):
    path = path or people.folder() / 'controllers.json'
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    clean = {}
    for system, slots in data.items():
        if not isinstance(slots, dict):
            continue
        if slots.get('_native') is True:
            clean[system] = {'_native': True}
            continue
        mapping = {}
        for port, value in slots.items():
            if not port.isdecimal() or not 1 <= int(port) <= 8:
                continue
            if isinstance(value, dict) and isinstance(value.get('key'), str) and isinstance(value.get('name'), str):
                mapping[port] = {'key': value['key'], 'name': value['name']}
        if mapping:
            clean[system] = mapping
    return clean


def write_assignments(data, path=None):
    path = path or people.folder() / 'controllers.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as output:
        tmp = Path(output.name)
        try:
            json.dump(data, output, ensure_ascii=False, indent=2)
            output.write('\n')
            output.close()
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def assign(data, system, port, controller):
    """Each controller can occupy one player slot on a given console."""
    previous = data.get(system, {})
    slots = {key: value for key, value in previous.items() if key.isdecimal() and key != str(port)}
    if controller:
        slots = {key: value for key, value in slots.items() if value['key'] != controller.key}
        slots[str(port)] = {'key': controller.key, 'name': controller.name}
    if slots:
        data[system] = slots
    else:
        data.pop(system, None)
