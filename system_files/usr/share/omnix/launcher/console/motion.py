"""Motion and touch for emulators over the open DSU ("cemuhook") protocol, which Dolphin, Cemu, Azahar and Ryujinx read.

Runs inside a game's controller bridge, answers on this machine only, and lives as long as the game does."""
import os
import socket
import struct
import time
import zlib

PORT = 26760
VERSION, PORTS, DATA = 0x100000, 0x100001, 0x100002
LISTEN_SECONDS = 5  # an emulator asks again and again for as long as it wants data


def packet(magic, ident, kind, body):
    head = magic + struct.pack('<HHII', 1001, len(body) + 4, 0, ident) + struct.pack('<I', kind) + body
    return head[:8] + struct.pack('<I', zlib.crc32(head)) + head[12:]


def read_request(data):
    """(kind, body) of a client's message, or None."""
    if len(data) < 20 or data[:4] != b'DSUC':
        return None
    version, length, crc, _ = struct.unpack_from('<HHII', data, 4)
    if version != 1001 or length < 4 or len(data) < 16 + length:
        return None
    data = data[:16 + length]
    if zlib.crc32(data[:8] + bytes(4) + data[12:]) != crc:
        return None
    return struct.unpack_from('<I', data, 16)[0], data[20:]


def byte(v):
    return max(0, min(255, round(v)))


class MotionServer:
    def __init__(self, slots, port=PORT):
        """slots: {slot 0-3: MAC bytes}"""
        self.slots = slots
        self.ident = struct.unpack('<I', os.urandom(4))[0]
        self.clients = {}  # address -> {slot: when it asked}
        self.count = dict.fromkeys(slots, 0)
        self.states = {}
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.sock.setblocking(False)
            self.sock.bind(('127.0.0.1', port))
        except OSError:
            self.sock.close()
            raise

    def shared(self, slot):
        state = self.states.get(slot)
        if slot not in self.slots or not state:
            return struct.pack('<4B6sB', slot, 0, 0, 0, bytes(6), 0)
        battery = 0xef if state['full'] else 0xee if state['charging'] else (
            1 if state['battery'] < 10 else 2 if state['battery'] < 30 else 3 if state['battery'] < 60 else
            4 if state['battery'] < 90 else 5)
        return struct.pack('<4B6sB', slot, 2, 2, 2 if state['wireless'] else 1, self.slots[slot], battery)

    def send(self, address, kind, body):
        try:
            self.sock.sendto(packet(b'DSUS', self.ident, kind, body), address)
        except OSError:
            pass

    def listen(self):
        now = time.monotonic()
        for _ in range(32):
            try:
                data, address = self.sock.recvfrom(256)
            except OSError:  # nothing more, or a client that went away
                break
            request = read_request(data)
            if not request:
                continue
            kind, body = request
            if kind == VERSION:
                self.send(address, VERSION, struct.pack('<HH', 1001, 0))
            elif kind == PORTS and len(body) >= 4:
                for slot in body[4:4 + max(0, min(4, struct.unpack_from('<i', body)[0]))]:
                    if slot < 4:
                        self.send(address, PORTS, self.shared(slot) + b'\0')
            elif kind == DATA and len(body) >= 8:
                flags, slot, mac = body[0], body[1], bytes(body[2:8])
                wanted = list(self.slots) if not flags & 3 else [
                    s for s in self.slots if flags & 1 and s == slot or flags & 2 and self.slots[s] == mac]
                for s in wanted:
                    if address in self.clients or len(self.clients) < 8:
                        self.clients.setdefault(address, {})[s] = now
        for address in list(self.clients):
            asked = {s: at for s, at in self.clients[address].items() if now - at < LISTEN_SECONDS}
            if asked:
                self.clients[address] = asked
            else:
                del self.clients[address]

    def body(self, slot, state):
        p, g, a = state['pressed'], state['gyro'], state['accel']

        def bits(*buttons):
            return sum(1 << i for i, b in enumerate(buttons) if b in p)
        self.count[slot] += 1
        lx, ly, rx, ry = (128 + v * 127 for v in state['sticks'])
        out = self.shared(slot) + struct.pack('<BI', 1, self.count[slot])
        l2, r2 = (byte(v * 255) for v in state['triggers'])
        out += bytes([bits(4, 7, 8, 6, 11, 14, 12, 13), (l2 > 30) | (r2 > 30) << 1 | bits(9, 10, 3, 1, 0, 2) << 2,
                      5 in p, 19 in p, byte(lx), byte(255 - ly), byte(rx), byte(255 - ry)])
        out += bytes(255 * (b in p) for b in (13, 12, 14, 11, 2, 0, 1, 3, 10, 9)) + bytes([r2, l2])
        touches = list(state['touches'])[:2]
        for i in range(2):
            out += struct.pack('<BBHH', 1, touches[i][0], round(touches[i][1] * 1919), round(touches[i][2] * 1079)) \
                if i < len(touches) else bytes(6)
        return out + struct.pack('<Q6f', time.monotonic_ns() // 1000, a[0], -a[1], -a[2], g[0], -g[1], -g[2])

    def update(self, states):
        """states: {slot: a dualsense state, with 'wireless'}. Missing: switched off."""
        self.states = states
        self.listen()
        for slot, state in states.items():
            listeners = [address for address, slots in self.clients.items() if slot in slots]
            if listeners:
                body = self.body(slot, state)
                for address in listeners:
                    self.send(address, DATA, body)

    def close(self):
        self.sock.close()
