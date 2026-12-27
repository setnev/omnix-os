"""Save data manager: find every emulator's saves, name them, back them up, restore and delete them.

Backups are .tar.gz files in ~/Saves/Backups/<console>/<save name>/<date>.tar.gz holding the save file or folder
(relative to its parent), so a restore puts it back exactly where it was. Deleting always keeps a backup first."""
import os
import re
import shutil
import struct
import tarfile
import time
from pathlib import Path

HOME = Path.home()
BACKUPS = HOME/'Saves'/'Backups'
SAVE_EXT = {'.srm', '.sav', '.eep', '.fla', '.sra', '.mpk', '.dsv', '.mcr', '.mcd', '.ps2', '.gci', '.raw', '.bkr',
            '.brm', '.nv', '.rtc', '.vmu', '.bin.sav'}
RETRODECK = HOME/'retrodeck'/'saves'
VAR = HOME/'.var'/'app'
NAMES = {'gb': 'Game Boy', 'gbc': 'Game Boy Color', 'gba': 'Game Boy Advance', 'nes': 'NES', 'snes': 'Super Nintendo',
         'n64': 'Nintendo 64', 'nds': 'Nintendo DS', 'n3ds': 'Nintendo 3DS', 'gc': 'GameCube', 'wii': 'Wii',
         'wiiu': 'Wii U', 'switch': 'Switch', 'psx': 'PlayStation', 'ps2': 'PlayStation 2', 'ps3': 'PlayStation 3',
         'ps5': 'PlayStation 5', 'psp': 'PSP', 'psvita': 'PS Vita', 'genesis': 'Genesis', 'megadrive': 'Mega Drive',
         'saturn': 'Saturn', 'dreamcast': 'Dreamcast', 'xbox': 'Xbox', 'xbox360': 'Xbox 360', 'pce': 'PC Engine'}


def sfo(path):
    """Fields of a PlayStation PARAM.SFO file (PS3/PS4/PS5/PSP/Vita saves)."""
    try:
        return sfo_fields(Path(path).read_bytes())
    except OSError:
        return {}


def sfo_fields(d):
    try:
        if d[:4] != b'\0PSF':
            return {}
        keys, data, count = struct.unpack_from('<III', d, 8)
        out = {}
        for i in range(count):
            koff, fmt, length, _, doff = struct.unpack_from('<HHIII', d, 20 + i * 16)
            key = d[keys + koff:d.index(b'\0', keys + koff)].decode('utf-8', 'replace')
            raw = d[data + doff:data + doff + length]
            out[key] = struct.unpack('<I', raw[:4])[0] if fmt == 0x0404 else raw.rstrip(b'\0').decode('utf-8', 'replace')
        return out
    except (ValueError, struct.error, IndexError):
        return {}


def size_and_time(path):
    if path.is_file():
        st = path.stat()
        return st.st_size, st.st_mtime
    total, newest = 0, 0
    for root, _, files in os.walk(path):
        for f in files:
            try:
                st = os.stat(os.path.join(root, f))
            except OSError:
                continue
            total += st.st_size
            newest = max(newest, st.st_mtime)
    return total, newest or path.stat().st_mtime


def clean(stem):
    stem = re.sub(r'\.(srm|sav|eep|fla|sra|mpk|dsv|mcr|mcd|ps2|gci|raw|bkr|brm|nv|rtc|vmu|bin)$', '', stem, flags=re.I)
    return re.sub(r'\s+', ' ', stem.replace('_', ' ')).strip()


def safe(name):
    return re.sub(r'[^\w\-. ()\[\]]+', '', name).strip()[:80] or 'save'


class Save(dict):
    @property
    def backup_dir(self):
        return BACKUPS/safe(self['console'])/safe(self['name'] + ' · ' + self['id'])


def entry(console, emulator, path, name=None, ident=None, detail=''):
    try:
        size, mtime = size_and_time(path)
    except OSError:
        return None
    if not size:
        return None
    return Save(console=console, emulator=emulator, path=str(path), name=name or clean(path.name),
                id=ident or path.name, size=size, mtime=mtime, detail=detail)


def children(root, files=None, dirs=None):
    try:
        for p in sorted(root.iterdir()):
            if p.name.startswith('.') or p.is_symlink():
                continue
            if (p.is_dir() and dirs) or (p.is_file() and files and (files is True or p.suffix.lower() in SAVE_EXT)):
                yield p
    except OSError:
        return


def scan(lookup=None):
    """[Save] for every save found. lookup(console, ident) can name a save from the game library."""
    lookup = lookup or (lambda console, ident: None)
    out = []
    covered = set()

    def add(*args, **kw):
        e = entry(*args, **kw)
        if e:
            out.append(e)
            covered.add(e['path'])

    # PS5 (KytyPS5): one folder per title id
    kyty = HOME/'.local/share/KytyPS5-Native/data/_SaveData'
    for d in children(kyty, dirs=True):
        title = next((sfo(f).get('MAINTITLE') or sfo(f).get('TITLE') for f in d.glob('*/sce_sys/param.sfo')
                      if sfo(f)), None)
        add('PlayStation 5', 'KytyPS5', d, title or lookup('ps5', d.name) or d.name, d.name)
    # PS3 (RPCS3)
    for d in children(HOME/'retrodeck/storage/rpcs3/dev_hdd0/home/00000001/savedata', dirs=True):
        info = sfo(d/'PARAM.SFO')
        add('PlayStation 3', 'RPCS3', d, (info.get('TITLE') or d.name).replace('\n', ' '), d.name,
            detail=info.get('SUB_TITLE', '').replace('\n', ' '))
    # PS2 (PCSX2) memory cards
    for f in children(RETRODECK/'ps2/pcsx2/memcards', files=True):
        add('PlayStation 2', 'PCSX2', f, 'Memory card ' + clean(f.stem), f.name)
    # GameCube (Dolphin) memory card saves
    for card in list(RETRODECK.glob('gc/dolphin/*/Card *')) + list(VAR.glob('net.retrodeck.retrodeck/data/dolphin-emu/GC/*/Card *')):
        for f in children(card, files=True):
            m = re.match(r'^\w{2}-(\w{4})-(.*)$', f.stem)
            code, rest = (m.group(1), m.group(2)) if m else ('', f.stem)
            add('GameCube', 'Dolphin', f, lookup('gc', code) or clean(rest), code or f.name, detail=clean(rest))
    # Wii (Dolphin NAND): title/00010000/<id>/data
    for d in list(RETRODECK.glob('wii/dolphin/**/title/00010000/*')):
        if (d/'data').is_dir():
            ident = bytes.fromhex(d.name).decode('ascii', 'replace') if re.fullmatch(r'[0-9a-f]{8}', d.name) else d.name
            add('Wii', 'Dolphin', d/'data', lookup('wii', ident) or f'Wii game {ident}', ident)
    # Switch (Ryujinx): numbered user saves
    ryujinx = next((VAR/a for a in ('app.ryujinx.Ryujinx', 'io.github.ryubing.Ryujinx') if (VAR/a).exists()), VAR/'app.ryujinx.Ryujinx')
    for d in children(ryujinx/'config/Ryujinx/bis/user/save', dirs=True):
        add('Switch', 'Ryujinx', d, f'Switch save {int(d.name, 16) if re.fullmatch("[0-9a-fA-F]+", d.name) else d.name}',
            d.name)
    # Xbox 360 (Xenia): content/<profile>/<title id>
    for d in (HOME/'.local/share/Xenia/content').glob('*/*'):
        if d.is_dir():
            add('Xbox 360', 'Xenia', d, lookup('xbox360', d.name) or f'Xbox 360 title {d.name}', d.name)
    # RetroArch and other RetroDECK saves: every save file under saves/<system>
    for system_dir in children(RETRODECK, dirs=True):
        if system_dir.name in ('ps2', 'gc', 'wii', 'ps3'):
            continue
        console = NAMES.get(system_dir.name.lower(), system_dir.name.replace('-', ' '))
        for root, _, files in os.walk(system_dir):
            for f in files:
                p = Path(root)/f
                if str(p) not in covered and not f.startswith('.'):
                    add(console, 'RetroDECK', p, ident=str(p.relative_to(RETRODECK)))
    # Flatpak emulators: any save-looking file in their data/config folders
    for app in children(VAR, dirs=True):
        if app.name in ('app.ryujinx.Ryujinx', 'io.github.ryubing.Ryujinx', 'net.retrodeck.retrodeck') or 'chrom' in app.name.lower() \
                or app.name.split('.')[-1].lower() in ('firefox', 'waterfox', 'edge', 'librewolf'):
            continue
        for sub in ('data', 'config'):
            for root, dirs, files in os.walk(app/sub):
                dirs[:] = [d for d in dirs if d.lower() not in ('cache', 'shaders', 'shadercache', 'logs')]
                for f in files:
                    p = Path(root)/f
                    if p.suffix.lower() in SAVE_EXT and str(p) not in covered:
                        emulator = app.name.split('.')[-1]
                        add(emulator_console(app.name), emulator, p, ident=str(p.relative_to(VAR)))
    out.sort(key=lambda s: -s['mtime'])
    return out


def emulator_console(app):
    a = app.lower()
    for key, console in (('snes9x', 'Super Nintendo'), ('mgba', 'Game Boy Advance'), ('sameboy', 'Game Boy'),
                         ('rmg', 'Nintendo 64'), ('mupen', 'Nintendo 64'), ('blastem', 'Genesis'),
                         ('flycast', 'Dreamcast'), ('stella', 'Atari 2600'), ('nestopia', 'NES'),
                         ('bigpemu', 'Atari Jaguar'), ('hatari', 'Atari ST'), ('shadps4', 'PlayStation 4'),
                         ('ares', 'Multi-system'), ('dosbox', 'DOS'), ('scummvm', 'ScummVM'), ('retroarch', 'RetroArch')):
        if key in a:
            return console
    return 'Other'


def backups(save):
    d = save.backup_dir
    return sorted(d.glob('*.tar.gz'), reverse=True) if d.is_dir() else []


def back_up(save, reason=''):
    src = Path(save['path'])
    d = save.backup_dir
    d.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime('%Y-%m-%d %H.%M.%S') + (f' {reason}' if reason else '')
    target = d/(stamp + '.tar.gz')
    tmp = target.with_suffix('.part')
    with tarfile.open(tmp, 'w:gz') as tar:
        tar.add(src, arcname=src.name)
    tmp.replace(target)
    (d/'source.txt').write_text(str(src) + '\n')
    return target


def restore(save, archive):
    """Put a backup back in place (the current save is backed up first)."""
    src = Path(save['path'])
    if src.exists():
        back_up(save, 'before restore')
        if src.is_dir():
            shutil.rmtree(src)
        else:
            src.unlink()
    src.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, 'r:gz') as tar:
        members = [m for m in tar.getmembers() if m.name == src.name or m.name.startswith(src.name + '/')]
        tar.extractall(src.parent, members=members, filter='data')


def delete(save):
    """Remove a save after keeping a backup of it."""
    backup = back_up(save, 'before delete')
    src = Path(save['path'])
    if src.is_dir():
        shutil.rmtree(src)
    elif src.exists():
        src.unlink()
    return backup


def total_backups():
    count = size = 0
    if BACKUPS.is_dir():
        for f in BACKUPS.rglob('*.tar.gz'):
            count += 1
            size += f.stat().st_size
    return count, size
