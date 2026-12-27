"""What a game file says about itself: serial, version, and the patches its emulator applies. Reads a few kilobytes and writes nothing.

facts(system, path) -> {'serial': 'BLUS31584', 'version': '1.02', 'patch': 'Name, Name'}, with '' for what is not known. Never raises.
The serial is what a game is called on every console in the world; the key in the library is only good on this one."""
import json
import re
import struct
import sys
import zipfile
from pathlib import Path

from saves import sfo_fields

HOME = Path.home()
RETRODECK = HOME / '.var/app/net.retrodeck.retrodeck'
RPCS3 = (HOME / 'retrodeck/storage/rpcs3', RETRODECK / 'config/rpcs3')
RYUJINX = tuple(HOME / f'.var/app/{app}/config/Ryujinx' for app in ('io.github.ryubing.Ryujinx', 'app.ryujinx.Ryujinx'))
PCSX2 = RETRODECK / 'config/PCSX2/gamesettings'
DOLPHIN = RETRODECK / 'data/dolphin-emu/GameSettings'
SOFT = ('.ips', '.ups', '.bps')
HEAD = 0x10200  # enough for every cartridge header there is
NOTE = re.compile(r'[(\[](?:(Rev) ?([A-Z0-9.]+)|[vV](\d[\w.]*))[)\]]')
NUMBER = re.compile(r'(?<![\d.])v?(\d+(?:\.\d+)+)(?![\d.])')


def tidy(version):
    """01.02 and 01.000.004 are how Sony writes 1.02 and 1.000.004."""
    version = str(version or '').strip()
    return re.sub(r'^0+(?=\d)', '', version) if re.fullmatch(r'\d+(\.\d+)+', version) else version


def revision(number):
    return f'Rev {number}' if number else '1.0'


def printable(data):
    return data.split(b'\0')[0].decode('ascii', 'ignore').strip()


# ----- cartridges -----
def start_of(path, size=HEAD):
    if path.suffix.lower() == '.zip':
        with zipfile.ZipFile(path) as z:
            inside = [i for i in z.infolist() if not i.is_dir()]
            with z.open(max(inside, key=lambda i: i.file_size)) as f:
                return f.read(size)
    with path.open('rb') as f:
        return f.read(size)


def gameboy(d):
    return ('', revision(d[0x14C])) if d[0x104:0x108] == b'\xce\xed\x66\x66' else ('', '')


def advance(d):
    return (printable(d[0xAC:0xB0]), revision(d[0xBC])) if d[0xB2] == 0x96 else ('', '')


def ds(d):
    return printable(d[0x0C:0x10]), revision(d[0x1E])


def n64(d):
    order = {b'\x80\x37': None, b'\x37\x80': 2, b'\x40\x12': 4}.get(d[:2], 0)
    if order == 0:
        return '', ''
    h = d[:0x40]
    if order:
        h = b''.join(h[i:i + order][::-1] for i in range(0, 0x40, order))
    return printable(h[0x3B:0x3F]), revision(h[0x3F])


def genesis(d):
    if d[0x100:0x104] != b'SEGA':
        return '', ''
    found = re.search(r'([A-Z0-9]{1,4}[- ]?[A-Z0-9]{4,8}) *-(\d\d)', d[0x180:0x18E].decode('ascii', 'ignore').replace('GM ', ''))
    return (found[1].strip(), revision(int(found[2]))) if found else ('', '')


def snes(d):
    d = d[len(d) % 1024:] if len(d) < HEAD else d
    for skip in (0, 512):  # some have the header of a copier in front
        for at in (0x7FC0, 0xFFC0):
            h = d[at + skip:at + skip + 0x20]
            if len(h) == 0x20 and h[0x1C] ^ h[0x1E] == 0xFF and h[0x1D] ^ h[0x1F] == 0xFF:
                return '', revision(h[0x1B])
    return '', ''


CARTRIDGES = {'gb': gameboy, 'gbc': gameboy, 'gba': advance, 'nds': ds, 'n64': n64, 'genesis': genesis, 'megadrive': genesis, 'snes': snes}


# ----- discs -----
class Disc:
    """The files of an ISO 9660 image, also of one with raw sectors of 2352 bytes."""
    def __init__(self, path):
        self.file = path.open('rb')
        for self.sector, self.skip in ((2048, 0), (2352, 24), (2352, 16)):
            volume = self.read(16)
            if volume[1:6] == b'CD001':
                self.root = struct.unpack_from('<I', volume, 158)[0], struct.unpack_from('<I', volume, 166)[0]
                return
        raise ValueError('no ISO 9660')

    def read(self, block, size=2048):
        out = b''
        for i in range((min(size, 2**20) + 2047) // 2048):
            self.file.seek((block + i) * self.sector + self.skip)
            out += self.file.read(2048)
        return out[:size]

    def get(self, *names):
        block, size = self.root
        for name in names:
            d, at = self.read(block, size), 0
            while at < len(d):
                n = d[at]
                if not n:  # entries do not cross blocks
                    at = (at // 2048 + 1) * 2048
                    continue
                if d[at + 33:at + 33 + d[at + 32]].split(b';')[0].decode('latin1').upper() == name:
                    block, size = struct.unpack_from('<I', d, at + 2)[0], struct.unpack_from('<I', d, at + 10)[0]
                    break
                at += n
            else:
                return b''
        return self.read(block, size)


def sony_disc(path):
    if path.suffix.lower() == '.m3u':
        first = next(line.strip() for line in path.read_text(errors='replace').splitlines() if line.strip() and line[0] != '#')
        path = path.parent / first
    if path.suffix.lower() == '.cue':
        path = path.parent / re.search(r'FILE "(.+?)"', path.read_text(errors='replace'))[1]
    if path.suffix.lower() not in ('.iso', '.bin', '.img'):
        return '', ''
    disc = Disc(path)
    try:
        cnf = disc.get('SYSTEM.CNF').decode('latin1')
    finally:
        disc.file.close()
    boot = re.search(r'BOOT2?\s*=\s*cdrom0?:\\*(?:.*\\)?([A-Z]{4})[_-](\d{3})\.(\d\d)', cnf, re.I)
    version = re.search(r'VER\s*=\s*([\d.]+)', cnf)
    return f'{boot[1].upper()}-{boot[2]}{boot[3]}' if boot else '', tidy(version[1]) if version else ''


def psp(path):
    if path.suffix.lower() == '.pbp':
        with path.open('rb') as f:
            head = f.read(16)
            begin, end = struct.unpack_from('<II', head, 8)
            f.seek(begin)
            info = sfo_fields(f.read(min(end - begin, 2**20)))
    elif path.suffix.lower() == '.iso':
        disc = Disc(path)
        try:
            info = sfo_fields(disc.get('PSP_GAME', 'PARAM.SFO'))
        finally:
            disc.file.close()
    else:
        return '', ''
    return info.get('DISC_ID', ''), tidy(info.get('APP_VER') or info.get('DISC_VERSION'))


def nintendo_disc(path):
    d = start_of(path, 0x400)
    at = {b'WBFS': 0x200, b'RVZ\x01': 0x58, b'WIA\x01': 0x58}.get(d[:4], 0)
    if d[:4] == b'CISO':
        with path.open('rb') as f:
            f.seek(0x8000)
            d, at = f.read(0x40), 0
    h = d[at:at + 0x20]
    if h[0x18:0x1C] != b'\x5d\x1c\x9e\xa3' and h[0x1C:0x20] != b'\xc2\x33\x9f\x3d':
        return '', ''
    return printable(h[:6]), revision(h[7])


# ----- consoles whose games get updates -----
def ps3(path):
    if path.is_dir():
        info = next((i for i in (sfo_fields(read(path / f)) for f in ('PS3_GAME/PARAM.SFO', 'PARAM.SFO')) if i), {})
        serial = info.get('TITLE_ID', '')
    elif path.suffix.lower() == '.ps3' and path.stat().st_size < 100:
        info, serial = {}, path.read_text().strip()
    else:
        return '', ''
    if not re.fullmatch(r'[A-Z]{4}\d{5}', serial):
        return '', ''
    versions = [info.get('APP_VER') or info.get('VERSION')]
    for root in RPCS3:  # an update is installed there, beside or in place of the game
        got = sfo_fields(read(root / 'dev_hdd0/game' / serial / 'PARAM.SFO'))
        versions.append(got.get('APP_VER') or got.get('VERSION'))
    return serial, tidy(max((v for v in versions if v), default=''))


def ps45(path):
    folder = path.parent if path.name == 'eboot.bin' else path
    try:
        info = json.loads(read(folder / 'sce_sys/param.json') or b'{}')
    except ValueError:
        info = {}
    if info:
        return info.get('titleId') or '', tidy(info.get('contentVersion') or info.get('masterVersion'))
    info = sfo_fields(read(folder / 'sce_sys/param.sfo'))
    return info.get('TITLE_ID', ''), tidy(info.get('APP_VER') or info.get('VERSION'))


def read(path, most=2**20):
    try:
        with path.open('rb') as f:
            return f.read(most)
    except OSError:
        return b''


def switch(path):
    """The title is in the name of the ticket inside. The version is that of the update chosen in Ryujinx, by the name of its file:
    what is in the file itself is encrypted."""
    serial = ''
    if path.suffix.lower() == '.nsp':
        with path.open('rb') as f:
            magic, count, names = struct.unpack('<4sII4x', f.read(16))
            if magic == b'PFS0' and count < 1000 and names < 2**20:
                f.seek(16 + count * 24)
                found = re.search(rb'(01[0-9a-f]{14})[0-9a-f]{16}\.tik', f.read(names), re.I)
                serial = found[1].decode().upper() if found else ''
    if not serial:
        found = re.search(r'\[(01[0-9A-F]{14})\]', path.name, re.I)
        serial = found[1].upper() if found else ''
    if not serial:
        return '', ''
    serial = f'{int(serial, 16) & ~0x1FFF:016X}'  # that of the game, also when the ticket was that of its update
    for root in RYUJINX:
        try:
            chosen = json.loads(read(root / 'games' / serial.lower() / 'updates.json') or b'{}').get('selected') or ''
        except ValueError:
            continue
        if chosen:
            found = NUMBER.search(Path(chosen).stem)
            return serial, found[1] if found else 'Updated'
    return serial, '1.0.0' if any((r / 'games').is_dir() for r in RYUJINX) else ''


READERS = {**{s: (lambda p, f=f: f(start_of(p))) for s, f in CARTRIDGES.items()}, 'psx': sony_disc, 'ps2': sony_disc, 'psp': psp,
           'gc': nintendo_disc, 'wii': nintendo_disc, 'ps3': ps3, 'ps4': ps45, 'ps5': ps45, 'switch': switch}


# ----- patches -----
def rpcs3_patches(serial):
    """patch_config.yml: hash > name of the patch > title of the game > serial > version > Enabled. By indentation; it has no more YAML."""
    out = []
    for root in RPCS3:
        path = []
        for line in read(root / 'patch_config.yml').decode('utf-8', 'replace').splitlines():
            if not line.strip():
                continue
            depth = (len(line) - len(line.lstrip())) // 2
            key, _, value = line.strip().rpartition(':')
            path = [*path[:depth], key.strip('"\'')]
            if key == 'Enabled' and value.strip() == 'true' and len(path) == 6 and path[3] in (serial, 'All'):
                out.append(path[1])
    return out


def section(text, *wanted):
    here = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('['):
            here = line.strip('[]')
        elif here in wanted and line:
            yield line


def patches(system, path, serial):
    out = [f.name for f in (path.with_suffix(e) for e in SOFT) if f.is_file()] if path.is_file() else []
    if system == 'ps3' and serial:
        out += rpcs3_patches(serial)
    if system == 'ps2' and serial:
        for file in sorted(PCSX2.glob(serial + '_*.ini')):
            out += [line.split('=', 1)[1].strip() for line in section(read(file).decode('utf-8', 'replace'), 'Patches', 'Cheats')
                    if re.match(r'Enable\s*=', line)]
    if system in ('gc', 'wii') and serial:
        for name in (serial, serial[:3]):
            out += [line[1:] for line in section(read(DOLPHIN / (name + '.ini')).decode('utf-8', 'replace'), 'Gecko_Enabled', 'OnFrame_Enabled',
                                                 'ActionReplay_Enabled') if line[0] == '$']
    if system == 'switch' and serial:
        for root in RYUJINX:
            folder = root / 'mods/contents' / serial.lower()
            if folder.is_dir():
                out += [f.name for f in sorted(folder.iterdir()) if f.is_dir()]
    return list(dict.fromkeys(out))


def facts(system, path):
    path, serial, version, patch = Path(path), '', '', ''
    try:
        if system in READERS:
            serial, version = READERS[system](path)
    except Exception as error:  # a damaged file; whatever it is, a game must start without this
        print('Game facts:', system, repr(error), file=sys.stderr, flush=True)
    noted = NOTE.search(path.name)
    if noted and version in ('', '1.0'):  # what the header does not tell apart, the name of the file may
        version = f'Rev {noted[2]}' if noted[1] else noted[3]
    try:
        patch = ', '.join(patches(system, path, serial))
    except Exception as error:
        print('Game facts: patches:', system, repr(error), file=sys.stderr, flush=True)
    return {'serial': str(serial), 'version': str(version), 'patch': patch}


if __name__ == '__main__':  # gamefacts.py SYSTEM FILE
    print(json.dumps(facts(*sys.argv[1:3])))
