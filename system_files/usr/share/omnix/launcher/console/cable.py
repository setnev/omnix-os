"""Wi-Fi only when it is needed: while the cable works it is off.

On many consoles, the BC-250 with its USB stick among them, Wi-Fi and Bluetooth share one radio. A game that loads over Wi-Fi
then leaves its controllers too little time: a Joy-Con was measured at 48 reports a second with it and 81 without, with
pauses of up to three seconds. The system does not see to this itself: whichever connection is there first gets the drives.

Everything is read from the kernel, every two seconds, without starting a program."""
import socket
import struct
import time
from pathlib import Path

RULES = {'on': 'On', 'auto': 'Only without the cable', 'off': 'Off'}
SETTLE = 5  # seconds a cable must have worked before Wi-Fi goes: longer than a router takes to restart its port
ROOT = Path('/')


def rule(prefs):
    return prefs.get('wifi_rule') if prefs.get('wifi_rule') in RULES else 'auto'


def _read(path):
    try:
        return path.read_text().strip()
    except (OSError, ValueError):
        return ''


def works():
    """A network cable is in, and the way to everywhere else leads through it."""
    ways = {line.split()[0] for line in _read(ROOT / 'proc/net/route').splitlines()[1:]
            if line.split()[1:2] == ['00000000']}
    for name in ways:
        card = ROOT / 'sys/class/net' / name
        if (card / 'device').exists() and not (card / 'wireless').exists() and _read(card / 'carrier') == '1':
            return True
    return False


def radio():
    """Whether Wi-Fi is on; None without an adapter."""
    states = [_read(r / 'soft') for r in sorted((ROOT / 'sys/class/rfkill').glob('*')) if _read(r / 'type') == 'wlan']
    return None if not states else '0' in states


def drives_on_wifi():
    """A network drive (SMB or NFS) is connected over Wi-Fi."""
    wireless = {ip for name, ip in addresses().items() if (ROOT / 'sys/class/net' / name / 'wireless').exists()}
    for line in _read(ROOT / 'proc/net/tcp').splitlines()[1:]:
        here, there, state = line.split()[1:4]
        if state == '01' and int(there.split(':')[1], 16) in (445, 2049) and int(here.split(':')[0], 16) in wireless:
            return True
    return False


def addresses():
    """{interface: its IPv4 address as the kernel writes it in /proc/net/tcp}"""
    import fcntl
    out = {}
    for card in (ROOT / 'sys/class/net').glob('*'):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            try:
                got = fcntl.ioctl(s.fileno(), 0x8915, struct.pack('256s', card.name[:15].encode()))  # SIOCGIFADDR
            except OSError:
                continue
        out[card.name] = struct.unpack('<I', got[20:24])[0]
    return out


class Watch:
    """look() every two seconds -> True: Wi-Fi on now, False: off now, None: as it is."""
    def __init__(self, prefs):
        self.prefs = prefs
        self.since = None  # (the cable works, since when)
        self.told = 0

    def look(self, playing, wait):
        """playing: a game runs, which may have its files from a drive over Wi-Fi: nothing is switched off under it.
        wait: seconds without a cable before Wi-Fi comes back."""
        if rule(self.prefs) != 'auto':
            self.since = None
            return None
        now, cable = time.monotonic(), works()
        if self.since is None or self.since[0] != cable:
            self.since = (cable, now)
        on = radio()
        if on is None or now - self.told < 6:  # no adapter, or it has just been told
            return None
        so_long = now - self.since[1]
        if cable and so_long >= SETTLE:
            if not on:
                if not self.prefs.get('wifi_by_cable'):  # off already: it comes back without the cable all the same
                    self.prefs['wifi_by_cable'] = True
                return None
            if playing:
                return None
            self.prefs['wifi_by_cable'] = True
            self.told = now
            return False
        if not cable and not on and so_long >= wait and self.prefs.get('wifi_by_cable'):
            self.prefs.pop('wifi_by_cable')
            self.told = now
            return True
        return None


def choose(prefs, wanted):
    """Somebody chose a rule -> whether Wi-Fi is switched on (True) or off (False) for it at once, or not (None)."""
    prefs['wifi_rule'] = wanted
    prefs.pop('wifi_by_cable', None)
    if wanted == 'auto':
        if works():
            prefs['wifi_by_cable'] = True
            return None  # look() sees to it, but not under a game
        return True
    return wanted == 'on'


def toggled(prefs, on):
    """The plain switch in the quick controls -> the rule it stands for."""
    cable = works()
    return ('on' if cable else 'auto') if on else ('auto' if cable else 'off')
