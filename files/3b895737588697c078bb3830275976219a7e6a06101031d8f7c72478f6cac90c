"""A DualSense made in software (uhid), for PS4 and PS5 emulators that read controllers through SDL.

The stand-in controllers the bridge makes on uinput cannot have a unique id, and SDL only pairs a controller with its motion
sensors and touchpad by that id, so a game never got tilt or touches through them. To the kernel this one is a DualSense
Edge on a cable: hid-playstation drives it, and SDL's own PS5 driver can read it through its hidraw node like a real one.
It gets the player's buttons and sticks from the bridge, the motion and touches of the controller in the player's hands,
and passes what the game sends back (vibration, light bar, trigger effects) to whoever asks for it.

An Edge rather than a plain DualSense: the game's SDL is told to take only this product id, and the player's own
DualSense, which has the other one, stays out of the game's way. Its address is a local one, 02:00:4f:4d:58:0N, which no
real controller has; the kernel refuses two controllers with the same address."""
import os
import select
import struct
import threading
import time

UHID = '/dev/uhid'
PHYS = b'omnix-bridge'  # how the launcher tells these from controllers in someone's hands
SONY, DUALSENSE, EDGE = 0x054c, 0x0ce6, 0x0df2
USB = 0x03
DESTROY, START, STOP, OPEN, CLOSE, OUTPUT, GET_REPORT, GET_REPORT_REPLY, CREATE2, INPUT2, SET_REPORT, SET_REPORT_REPLY = (
    1, 2, 3, 4, 5, 6, 9, 10, 11, 12, 13, 14)
EVENT = 4376  # sizeof(struct uhid_event): the type and the largest request, uhid_create2_req
EVERY = .004  # a DualSense on a cable sends 250 reports a second; SDL decides it is wired by one arriving within 16 ms

# Game pad, report 1 in (63 bytes), report 2 out, feature reports 5 (calibration), 9 (address) and 0x20 (firmware).
DESCRIPTOR = bytes.fromhex(
    '05010905a101'
    '8501' '0600ff' '0920' '1500' '26ff00' '7508' '953f' '8102'
    '8502' '0921' '953f' '9102'
    '8505' '0922' '9528' 'b102'
    '8509' '0923' '9513' 'b102'
    '8520' '0924' '953f' 'b102'
    'c0')

# Raw units chosen so that both the kernel and SDL read them as they are: 16 a degree a second, 8192 a g.
GYRO_UNIT, ACCEL_UNIT = 16, 8192
CALIBRATION = (bytes([0x05]) + struct.pack('<3h', 0, 0, 0) + struct.pack('<6h', 8640, -8640, 8640, -8640, 8640, -8640)
               + struct.pack('<2h', 540, 540) + struct.pack('<6h', 8192, -8192, 8192, -8192, 8192, -8192)).ljust(41, b'\0')
FIRMWARE = (bytes([0x20]) + b'Jun 19 2023' + b'11:40:34').ljust(24, b'\0') + struct.pack(
    '<II', 0x00000615, 0x0110002a) + bytes(12) + struct.pack('<H', 0x0224)
FIRMWARE = FIRMWARE.ljust(64, b'\0')
TOUCH_W, TOUCH_H = 1920, 1080
# (right, down) of the D-pad -> the hat value of the report
HATS = {(0, -1): 0, (1, -1): 1, (1, 0): 2, (1, 1): 3, (0, 1): 4, (-1, 1): 5, (-1, 0): 6, (-1, -1): 7, (0, 0): 8}
# the bridge's button numbers -> (byte, bit) in the report's buttons
BITS = {2: (0, 4), 0: (0, 5), 1: (0, 6), 3: (0, 7), 9: (1, 0), 10: (1, 1), 4: (1, 4), 6: (1, 5), 7: (1, 6), 8: (1, 7),
        5: (2, 0)}
TOUCHPAD = (2, 1)


def address(port):
    """The six bytes of feature report 9, in the order the controller gives them: the kernel prints them backwards."""
    return bytes([port & 0xff, 0x58, 0x4d, 0x4f, 0x00, 0x02])


def mac(port):
    return ':'.join(f'{b:02x}' for b in reversed(address(port)))


def is_virtual(uniq='', phys=''):
    """Whether a device with this unique id or phys is one of these: the launcher and the bridge leave them alone."""
    return str(uniq or '').lower().startswith('02:00:4f:4d:58:') or str(phys or '').startswith(PHYS.decode())


def byte(value, low=-1.0):
    """-1..1 (a stick) or 0..1 (a trigger) -> 0..255."""
    span = 1 - low
    return max(0, min(255, round((value - low) / span * 255)))


def int16(value):
    return max(-32768, min(32767, round(value)))


def report(buttons, sticks, triggers, hat, touches=(), gyro=(0, 0, 0), accel=(0, 1, 0), battery=100, charging=False,
           touchpad=False, seq=0, tick=0):
    """The 64 bytes of input report 1. sticks: four values -1..1, up and left negative; triggers: two values 0..1;
    hat: (right, down), each -1, 0 or 1; touches: (id, x, y) with x and y 0..1; gyro in degrees a second and accel in g, in
    the DualSense's own axes; tick: the sensor clock, a third of a microsecond each."""
    pressed = bytearray(4)
    pressed[0] = HATS.get(hat, 8)
    for button in buttons:
        if button in BITS:
            at, bit = BITS[button]
            pressed[at] |= 1 << bit
    if triggers[0] > .02:
        pressed[1] |= 1 << 2
    if triggers[1] > .02:
        pressed[1] |= 1 << 3
    if touchpad:
        pressed[TOUCHPAD[0]] |= 1 << TOUCHPAD[1]
    points = b''
    for i in range(2):
        if i < len(touches):
            ident, x, y = touches[i]
            x = max(0, min(TOUCH_W - 1, round(x * TOUCH_W)))
            y = max(0, min(TOUCH_H - 1, round(y * TOUCH_H)))
            points += bytes([ident & 0x7f, x & 0xff, (x >> 8 & 0x0f) | (y & 0x0f) << 4, y >> 4])
        else:
            points += bytes([0x80, 0, 0, 0])
    level = max(0, min(10, round(battery / 10)))
    status = bytes([level | (2 if battery >= 100 and charging else 1 if charging else 0) << 4, 0, 0])
    body = (bytes([*(byte(v) for v in sticks), *(byte(v, 0) for v in triggers), seq & 0xff]) + bytes(pressed) + bytes(4)
            + struct.pack('<3h', *(int16(v * GYRO_UNIT) for v in gyro))
            + struct.pack('<3h', *(int16(v * ACCEL_UNIT) for v in accel))
            + struct.pack('<I', tick & 0xffffffff) + b'\0' + points + bytes(12) + status + bytes(8))
    return b'\x01' + body


def output(data):
    """What an output report from the game says, or None for one that is not report 2: 'rumble' (strong, weak) 0..1,
    'light' (r, g, b), 'r2' and 'l2' (the 11 bytes of a trigger effect). Only what the report marks valid."""
    if len(data) < 48 or data[0] != 0x02:
        return None
    c = data[1:48]
    found = {}
    if c[0] & 0x03 or c[38] & 0x04:
        found['rumble'] = (c[3] / 255, c[2] / 255)
    if c[0] & 0x04:
        found['r2'] = bytes(c[10:21])
    if c[0] & 0x08:
        found['l2'] = bytes(c[21:32])
    if c[1] & 0x04:
        found['light'] = (c[44], c[45], c[46])
    return found


class VirtualDualSense:
    """One player's DualSense. set() belongs to the bridge's thread; a thread of its own answers the kernel and keeps the
    reports coming. on_output(fields) is called on that thread with what output() found."""

    def __init__(self, port, product=EDGE, name=None, on_output=None, device=UHID):
        self.port, self.product = port, product
        self.name = name or f'Omnix Player {port}'
        self.on_output = on_output
        self.lock = threading.Lock()
        self.state = {'buttons': (), 'sticks': (0, 0, 0, 0), 'triggers': (0, 0), 'hat': (0, 0)}
        self.seq = 0
        self.start = time.monotonic()
        self.sent_at = 0
        self.running = self.opened = False
        self.closed = False
        self.rumble = (0, 0)
        self.asked = []  # the feature reports asked for, for the tests
        self.fd = os.open(device, os.O_RDWR | os.O_CLOEXEC)
        self.wake_read, self.wake_write = os.pipe()
        os.set_blocking(self.wake_write, False)
        try:
            self.write(CREATE2, (self.name.encode()[:127].ljust(128, b'\0') + PHYS.ljust(64, b'\0')
                                 + mac(port).encode().ljust(64, b'\0')
                                 + struct.pack('<HHIIII', len(DESCRIPTOR), USB, SONY, product, 0x0100, 0)
                                 + DESCRIPTOR).ljust(EVENT - 4, b'\0'))
        except OSError:
            self.close_fds()
            raise
        self.thread = threading.Thread(target=self.run, name=f'virtual-dualsense-{port}', daemon=True)
        self.thread.start()

    def write(self, kind, body):
        os.write(self.fd, struct.pack('<I', kind) + body)

    def set(self, **state):
        """buttons, sticks, triggers, hat, touches, gyro, accel, battery, charging, touchpad: see report()."""
        with self.lock:
            changed = any(self.state.get(k) != v for k, v in state.items())
            self.state.update(state)
        if changed:
            try:
                os.write(self.wake_write, b'.')
            except (BlockingIOError, OSError):
                pass

    def send(self):
        with self.lock:
            state = dict(self.state)
        tick = round((time.monotonic() - self.start) * 3e6)
        data = report(seq=self.seq, tick=tick, **state)
        self.seq = self.seq + 1 & 0xff
        self.write(INPUT2, struct.pack('<H', len(data)) + data.ljust(64, b'\0'))
        self.sent_at = time.monotonic()

    def answer(self, kind, body):
        if kind == GET_REPORT:
            ident, number, rtype = struct.unpack_from('<IBB', body)
            reply = {0x05: CALIBRATION, 0x09: (bytes([0x09]) + address(self.port)).ljust(20, b'\0'),
                     0x20: FIRMWARE}.get(number)
            self.asked.append(number)
            if reply is None:
                self.write(GET_REPORT_REPLY, struct.pack('<IHH', ident, 5, 0))  # EIO: no such report
            else:
                self.write(GET_REPORT_REPLY, struct.pack('<IHH', ident, 0, len(reply)) + reply)
        elif kind == SET_REPORT:
            ident = struct.unpack_from('<I', body)[0]
            self.write(SET_REPORT_REPLY, struct.pack('<IH', ident, 0))
        elif kind == OUTPUT:
            size = struct.unpack_from('<H', body, 4096)[0]
            found = output(bytes(body[:size]))
            if found:
                if 'rumble' in found:
                    self.rumble = found['rumble']
                if self.on_output:
                    try:
                        self.on_output(found)
                    except Exception as error:  # the reports must keep coming whatever a listener does
                        print('Virtual DualSense: output not passed on:', error, flush=True)
        elif kind == START:
            self.running = True
        elif kind == STOP:
            self.running = False
        elif kind == OPEN:
            self.opened = True
        elif kind == CLOSE:
            self.opened = False

    def run(self):
        while not self.closed:
            wait = max(0, EVERY - (time.monotonic() - self.sent_at)) if self.running else .1
            try:
                ready = select.select([self.fd, self.wake_read], [], [], wait)[0]
            except (OSError, ValueError):
                break
            if self.wake_read in ready:
                try:
                    os.read(self.wake_read, 64)
                except OSError:
                    pass
            if self.fd in ready:
                try:
                    event = os.read(self.fd, EVENT + 64)
                except BlockingIOError:
                    event = b''
                except OSError:
                    break
                if len(event) >= 4:
                    kind = struct.unpack_from('<I', event)[0]
                    try:
                        self.answer(kind, memoryview(event)[4:].tobytes().ljust(EVENT - 4, b'\0'))
                    except (OSError, struct.error):
                        pass
            if self.running and not self.closed and (self.wake_read in ready or time.monotonic() - self.sent_at >= EVERY):
                try:
                    self.send()
                except OSError:
                    pass

    def nodes(self, subsystem='input'):
        """The device nodes the kernel made for this controller: its hidraw node, or its event nodes by name."""
        found = {}
        for hid in os.listdir('/sys/bus/hid/devices'):
            if f':{SONY:04X}:{self.product:04X}.' not in hid:
                continue
            folder = f'/sys/bus/hid/devices/{hid}'
            try:
                if open(f'{folder}/uevent').read().find(f'HID_UNIQ={mac(self.port)}') < 0:
                    continue
            except OSError:
                continue
            if subsystem == 'hidraw':
                for root, dirs, _ in os.walk(folder + '/hidraw'):
                    for d in dirs:
                        if d.startswith('hidraw'):
                            found[d] = '/dev/' + d
            else:
                for root, dirs, _ in os.walk(folder + '/input'):
                    for d in dirs:
                        if d.startswith('event'):
                            try:
                                name = open(f'{root}/{d}/device/name').read().strip()
                            except OSError:
                                name = ''
                            found[name] = '/dev/input/' + d
        return found

    def close_fds(self):
        for fd in (self.fd, self.wake_read, self.wake_write):
            try:
                os.close(fd)
            except OSError:
                pass

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            os.write(self.wake_write, b'.')
        except OSError:
            pass
        if self.thread.is_alive():
            self.thread.join(1)
        try:
            self.write(DESTROY, b'')
        except OSError:
            pass
        self.close_fds()
