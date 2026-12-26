"""Sony's catalogue and the wired DualSense update protocol. No GUI and no system changes.

The only function that starts a hardware update is install(). Run the read-only
self-check with python3 dualsense_firmware.py [folder-with-official-images].
"""
import contextlib
import fcntl
import hashlib
import http.client
import json
import os
import re
import select
import struct
import time
from dataclasses import dataclass
from pathlib import Path

import dualsense as ds

HOST = 'fwupdater.dl.playstation.net'
BLOCK, CHUNK, SIZE = 0x8000, 57, 950272
MIN_BATTERY = 50
# (USB PID, update version, SHA-256). Sony's info.json only publishes versions.
# Never let an unreviewed catalogue change silently enable a different image.
RELEASES = {
    0x04: (0x0ce6, 0x0630, '861ad95a99b16805ff20f5690372988662c4f69c6ad0b266e793d7fc2292315a'),
    0x0b: (0x0ce6, 0x0630, 'b66528795683d214ca06fe4672d298de75bf019bd5046442cbec63fc02974f86'),
    0x0e: (0x0ce6, 0x0641, 'b9c217d8ded5f09f03034e7e5037af0c174c3c77a3cbd201ee5fd219ee448fc8'),
    0x44: (0x0df2, 0x0217, 'c157eec635f809232e06c255a0847e6b915b0032ca661b12ae35fb2e4eac49df'),
}


class UpdateError(Exception):
    """Short text suitable for the controller page."""


def fetch(name, limit):
    # No device identifiers, redirects, mirrors or executable downloads.
    conn = http.client.HTTPSConnection(HOST, timeout=15)
    try:
        conn.request('GET', '/fwupdater/' + name)
        response = conn.getresponse()
        if response.status != 200:
            raise UpdateError(f'Sony returned HTTP {response.status}. Try again later.')
        data = response.read(limit + 1)
        if len(data) > limit:
            raise UpdateError('Unexpected download size from Sony.')
        return data
    except (OSError, http.client.HTTPException) as error:
        raise UpdateError('Cannot reach Sony. Check the internet connection and try again.') from error
    finally:
        conn.close()


def catalogue():
    try:
        value = json.loads(fetch('info.json', 64 * 1024))
        if isinstance(value, dict):
            return value
    except ValueError:
        pass
    raise UpdateError('Sony returned an unreadable firmware list.')


def latest(catalog, series):
    value = catalog.get(f'FwUpdate{series:04X}LatestVersion')
    if not isinstance(value, str) or not re.fullmatch(r'0x[0-9a-fA-F]{4}', value) or not int(value, 16):
        raise UpdateError('Sony has no matching release for this controller.')
    return int(value, 16)


def validate(image, pid, series, version):
    if series not in RELEASES or RELEASES[series][:2] != (pid, version):
        raise UpdateError('This release needs support in a newer Omnix build.')
    # Sony stores the PID at 0x62, software series at 0x74 and update version at 0x78.
    if len(image) != SIZE or struct.unpack_from('<H16xIH', image, 0x62) != (pid, series, version):
        raise UpdateError('Firmware size, model, series or version does not match.')
    if hashlib.sha256(image).hexdigest() != RELEASES[series][2]:
        raise UpdateError('Firmware checksum failed. Nothing was written.')


def download(pid, series, version):
    name = f'fwupdate{series:04X}/0x{version:04X}/FWUPDATE{series:04X}.bin'
    image = fetch(name, SIZE)
    validate(image, pid, series, version)
    return image


@dataclass(frozen=True)
class Controller:
    address: str
    bus: int
    pid: int
    series: int
    hardware: int
    version: int

    def identity(self):
        return self.address, self.bus, self.pid, self.series, self.hardware


@dataclass(frozen=True)
class Check:
    pad: Controller
    latest: int | None
    battery: int | None
    problem: str = ''

    def blocked(self):
        if self.latest is None:
            return self.problem or 'Check for updates again.'
        if self.pad.version >= self.latest:
            return 'Up to date' if self.pad.version == self.latest else 'Installed version is newer'
        if self.latest != RELEASES[self.pad.series][1]:
            return 'This release needs support in a newer Omnix build.'
        if self.pad.bus != ds.USB:
            return 'Connect a USB data cable and check again.'
        if self.battery is None:
            return 'Check the battery and USB cable, then check again.'
        if self.battery < MIN_BATTERY:
            return f'Charge to at least {MIN_BATTERY} % and check again.'
        return ''


def decode_info(data, address, bus, pid):
    if len(data) != 64 or data[0] != 0x20:
        raise UpdateError('Invalid firmware report from the controller.')
    series, hardware = struct.unpack_from('<HI', data, 22)
    version, = struct.unpack_from('<H', data, 44)
    if series not in RELEASES or RELEASES[series][0] != pid:
        raise UpdateError(f'Unsupported controller firmware series {series:04X}.')
    if not hardware or version in (0, 65535):
        raise UpdateError('Cannot identify the installed firmware.')
    return Controller(address, bus, pid, series, hardware, version)


def battery_percent(report):
    if len(report) != 64 or report[0] != 1:
        return None
    charge, level = divmod(report[53], 16)
    if charge == 2:
        return 100
    if charge in (0, 1) and level <= 10:
        return min(100, level * 10 + 5)
    return None


def nodes(address):
    """The same physical controller can have a new event number after USB reset."""
    if not re.fullmatch(r'(?:[0-9A-F]{2}:){5}[0-9A-F]{2}', address) or address in (
            '00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF') or address.startswith('02:00:4F:4D:58:'):
        raise UpdateError('Cannot identify a physical DualSense. Reconnect it by USB.')
    found = set()
    for event in Path('/sys/class/input').glob('event*'):
        bus, vendor, pid = ds.ids(event)
        if vendor != ds.SONY or pid not in ds.MODELS or bus not in (ds.USB, ds.BT):
            continue
        if ds.address(event) != address:
            continue
        folder = ds.hid_folder(event)
        if bus == ds.USB and 'virtual' in folder.parts:
            continue  # never send firmware to a game bridge or a virtual controller
        for node in (folder / 'hidraw').glob('hidraw*'):
            found.add((bus, pid, '/dev/' + node.name))
    return found


class Device:
    def __init__(self, fd, address, bus, pid):
        self.fd = fd
        self.address, self.bus, self.pid = address, bus, pid
        # Recheck the open descriptor, not just the reusable /dev/hidrawN name.
        info, uniq = bytearray(8), bytearray(64)
        fcntl.ioctl(fd, 0x80084803, info)   # HIDIOCGRAWINFO
        fcntl.ioctl(fd, 0x80404808, uniq)   # HIDIOCGRAWUNIQ(64)
        if (struct.unpack('=IHH', info) != (bus, ds.SONY, pid)
                or uniq.split(b'\0')[0].upper() != address.encode('ascii')):
            raise UpdateError('The controller changed. Check again.')

    def feature(self, number, size):
        report = bytearray(size)
        report[0] = number
        n = fcntl.ioctl(self.fd, 0xc0004807 | size << 16, report)
        if n != size or report[0] != number:
            raise UpdateError(f'Invalid controller report 0x{number:02X}.')
        return bytes(report)

    def info(self):
        return decode_info(self.feature(0x20, 64), self.address, self.bus, self.pid)

    def battery(self):
        if self.bus != ds.USB:
            return None
        # This handle is separate from the gamepad reader. Discard queued samples.
        for _ in range(64):
            try:
                os.read(self.fd, 128)
            except BlockingIOError:
                break
        until = time.monotonic() + 2
        while (left := until - time.monotonic()) > 0 and select.select([self.fd], [], [], left)[0]:
            report = os.read(self.fd, 128)
            if not report or report[0] == 1:
                return battery_percent(report)
        return None

    def send(self, packet):
        if self.bus != ds.USB or len(packet) != 64 or packet[0] != 0xf4:
            raise UpdateError('Unsafe update request.')
        if fcntl.ioctl(self.fd, 0xc0404806, bytearray(packet)) != 64:  # HIDIOCSFEATURE(64)
            raise UpdateError('Incomplete USB write.')


@contextlib.contextmanager
def connect(address, writing=False):
    matches = nodes(address)
    wired = [match for match in matches if match[0] == ds.USB]
    candidates = wired if wired or writing else list(matches)
    if len(candidates) != 1:
        raise UpdateError('Reconnect the selected controller with a USB data cable.')
    bus, pid, path = candidates[0]
    flags = os.O_RDWR if writing else os.O_RDONLY
    fd = os.open(path, flags | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, (fcntl.LOCK_EX if writing else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        yield Device(fd, address, bus, pid)
    finally:
        os.close(fd)


def check(address):
    with connect(address) as device:
        pad = device.info()
        battery = device.battery()
    try:
        return Check(pad, latest(catalogue(), pad.series), battery)
    except UpdateError as error:
        # Still show the installed firmware when offline.
        return Check(pad, None, battery, str(error))


def packet(phase, payload=b''):
    if len(payload) > CHUNK:
        raise ValueError('Oversized firmware fragment')
    return (bytes([0xf4, phase, len(payload)]) + payload).ljust(64, b'\0')


def wait_status(device, phase):
    deadline = time.monotonic() + (15 if phase == 1 else 60)
    while True:
        raw = device.feature(0xf5, 4)
        if len(raw) != 4 or raw[:2] != bytes([0xf5, phase]):
            raise UpdateError('Unexpected firmware status from the controller.')
        status = raw[2]
        if status == 0 or (phase == 1 and status == 3):
            return
        if status != 0x10 and (phase, status) not in ((0, 4), (1, 1)):
            step = ('header', 'transfer', 'verification')[phase]
            raise UpdateError(f'Controller rejected {step} (0x{status:02X}).')
        if time.monotonic() >= deadline:
            raise UpdateError('Controller stopped responding during the update.')
        time.sleep(.010)


def transfer(device, image, progress):
    """The controller may commit as soon as the last block arrives. Never retry a write."""
    progress('Checking firmware header', 0)
    header = image[:256]
    for start in range(0, len(header), CHUNK):
        device.send(packet(0, header[start:start + CHUNK]))
        if not start:
            time.sleep(.050)
    wait_status(device, 0)
    for base in range(0, len(image), BLOCK):
        block = image[base:base + BLOCK]  # restart framing at every 32 KiB boundary
        for offset in range(0, len(block), CHUNK):
            device.send(packet(1, block[offset:offset + CHUNK]))
            wait_status(device, 1)
            time.sleep(.010)
        progress('Writing firmware', (base + len(block)) / len(image))
    progress('Verifying firmware', 1)
    device.send(packet(2))
    wait_status(device, 2)
    progress('Restarting controller', 1)
    device.send(packet(3))


def readback(before, expected):
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        time.sleep(.75)
        try:
            with connect(before.address) as device:
                now = device.info()
            if now.identity() == before.identity() and now.version == expected:
                return now
        except (OSError, UpdateError):
            pass  # re-enumeration can change the node and temporarily drop access
    raise UpdateError('Update unconfirmed. Reconnect by USB and check the version.')


def install(plan, progress):
    if reason := plan.blocked():
        raise UpdateError(reason)
    before = plan.pad
    progress('Downloading from Sony', 0)
    if latest(catalogue(), before.series) != plan.latest:
        raise UpdateError('Sony changed the release. Check again.')
    image = download(before.pid, before.series, plan.latest)
    with ds.firmware_lock:
        with connect(before.address, writing=True) as device:
            if device.info() != before:
                raise UpdateError('The controller or version changed. Check again.')
            if reason := Check(before, plan.latest, device.battery()).blocked():
                raise UpdateError(reason)
            try:
                transfer(device, image, progress)
            except (OSError, UpdateError) as error:
                # A disconnect can also mean the controller rebooted during finalization.
                trouble = error
            else:
                trouble = None
        progress('Checking installed version', 1)
        try:
            return readback(before, plan.latest)
        except UpdateError:
            if trouble:
                detail = str(trouble) if isinstance(trouble, UpdateError) else 'USB interrupted.'
                raise UpdateError(detail + ' Check the version before retrying.') from trouble
            raise


if __name__ == '__main__':
    import sys
    if len(sys.argv) > 2:
        sys.exit(__doc__)
    catalog = catalogue() if len(sys.argv) == 1 else None
    for target, (product, version, digest) in RELEASES.items():
        if len(sys.argv) == 2:
            validate((Path(sys.argv[1]) / f'FWUPDATE{target:04X}.bin').read_bytes(), product, target, version)
        else:
            if latest(catalog, target) != version:
                sys.exit(f'New Sony release for {target:04X}. Review before enabling.')
            download(product, target, version)
        print(f'Verified {ds.MODELS[product]} {target:04X} 0x{version:04X} {digest}')
