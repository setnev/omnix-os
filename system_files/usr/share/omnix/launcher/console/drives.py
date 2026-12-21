"""Network drives: what is set up, whether it works, finding servers and their folders, and which console each folder is for.

The setting up itself is done by system/omnix-drives, which is started as root. Nothing here waits for a drive on the main
loop: one whose server is gone can take many seconds to answer."""
import concurrent.futures
import json
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

CONFIG = Path('/etc/omnix/drives.json')
FSTAB = Path('/etc/fstab')
HELPERS = ('/usr/local/libexec/omnix/omnix-drives', '/usr/libexec/omnix/omnix-drives')
ENV = {**os.environ, 'LC_ALL': 'C.UTF-8'}
NETWORK = ('cifs', 'smb3', 'nfs', 'nfs4')
KINDS = {'smb': 'Windows or Samba', 'nfs': 'NFS'}

STATES = {'ok': 'Connected', 'off': 'Off', 'empty': 'Connected, but it is empty', 'missing': 'The server is there, its drive is not',
          'stale': 'The connection has to be made again',
          'server': 'The server does not answer', 'denied': 'Wrong user name or password', 'share': 'The shared folder was not found',
          'unknown': 'Not checked yet'}
ERRORS = {'server': 'The server does not answer. Is it on, and is its address right?',
          'denied': 'The user name or password is wrong, or this user may not open the folder.',
          'share': 'The server has no shared folder with that name, or it is not shared with this console.',
          'protocol': 'The server only speaks a version of file sharing that is too old to be safe.',
          'unreadable': 'It connects, but the folder cannot be read. Is the drive in the server working?',
          'busy': 'Something is still using this drive. Close the game and try again.',
          'invalid': 'One of the entries has a character that cannot be used: {text}.',
          'password': 'The server or user changed, so enter the password again.',
          'full': 'There are already 12 drives.', 'unknown': 'That drive is not there any more.',
          'helper': 'The part of Omnix that connects drives is not installed yet.',
          'refused': 'This console did not allow it. Sign in at the console itself and try again.',
          'system': 'The console could not set it up. {text}', 'other': 'It could not connect. {text}'}

# Folder names that other programs use for a console, besides its own name and its short name here
ALIASES = {'genesis': 'megadrive segagenesis segamegadrive md', 'gc': 'gamecube ngc nintendogamecube', 'n3ds': '3ds nintendo3ds',
           'nds': 'ds nintendods', 'psx': 'ps1 psone playstation1 playstation', 'ps2': 'playstation2', 'ps3': 'playstation3',
           'ps4': 'playstation4', 'ps5': 'playstation5', 'psp': 'playstationportable', 'psvita': 'vita playstationvita',
           'nes': 'famicom nintendo nintendoentertainmentsystem', 'snes': 'sfc supernintendo superfamicom supernes',
           'n64': 'nintendo64', 'gb': 'gameboy', 'gbc': 'gameboycolor', 'gba': 'gameboyadvance', 'switch': 'nintendoswitch nsw',
           'wii': 'nintendowii', 'wiiu': 'nintendowiiu', 'xbox': 'microsoftxbox', 'xbox360': 'x360 microsoftxbox360',
           'mastersystem': 'sms segamastersystem', 'gamegear': 'gg segagamegear', 'dreamcast': 'dc segadreamcast',
           'saturn': 'segasaturn', 'segacd': 'megacd', 'sega32x': '32x', 'pcengine': 'tg16 turbografx16 pce',
           'atari2600': '2600', 'atari7800': '7800', 'atarilynx': 'lynx', 'atarijaguar': 'jaguar', 'dos': 'msdos',
           'neogeo': 'neogeomvs neogeoaes', 'colecovision': 'coleco', 'arcade': 'mame'}


def run(argv, timeout=15, data=None):
    """(return code, output, errors); 124 for no answer in time."""
    try:
        p = subprocess.run(argv, capture_output=True, text=True, errors='replace', timeout=timeout, env=ENV,
                           **({'input': data} if data is not None else {'stdin': subprocess.DEVNULL}))
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return 124, '', 'timed out'
    except OSError as error:
        return 127, '', str(error)


# ----- what is set up -----
def unescape(path):
    return re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), path)


def by_hand(text=None):
    """Network drives from /etc/fstab: they work, and can be taken over."""
    try:
        text = FSTAB.read_text() if text is None else text
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        cols = line.split()
        if len(cols) >= 4 and not line.lstrip().startswith('#') and cols[2] in NETWORK and cols[1].startswith('/'):
            what, kind = unescape(cols[0]), 'nfs' if cols[2].startswith('nfs') else 'smb'
            server, share = what.split(':/', 1) if kind == 'nfs' and ':/' in what else (what.lstrip('/').split('/', 1) + [''])[:2]
            out.append({'id': None, 'name': share.split('/')[-1] or server, 'kind': kind, 'server': server, 'share': '/' * (kind == 'nfs') + share,
                        'user': '', 'where': unescape(cols[1]), 'on': True})
    return out


def configured():
    try:
        found = json.loads(CONFIG.read_text())['drives']
        out = [{**d, 'id': i} for i, d in found.items()]
    except (OSError, ValueError, KeyError, AttributeError):
        out = []
    places = {d['where'] for d in out}
    return sorted(out, key=lambda d: d['name'].casefold()) + [d for d in by_hand() if d['where'] not in places]


def ask(action, **request):
    """Let the helper do something. The password goes through a pipe, never through the command line."""
    helper = next((h for h in HELPERS if Path(h).is_file()), None)
    if not helper:
        return {'ok': False, 'error': 'helper'}
    code, out, errors = run(['pkexec', '--disable-internal-agent', helper, action], 120, json.dumps(request))
    if code in (126, 127):
        return {'ok': False, 'error': 'refused'}
    try:
        return json.loads(out)
    except ValueError:
        return {'ok': False, 'error': 'system', 'text': 'timed out' if code == 124 else ''}


def explain(answer):
    return ERRORS.get(answer.get('error'), ERRORS['other']).format(text=answer.get('text') or '').strip()


# ----- does it work? -----
# What an old connection says after the server got its disk back, or got it somewhere else. It never recovers by itself.
OLD = ('stale', 'remote address changed', 'no such device')
renewed, renewing = {}, threading.Lock()


def probe(where, timeout=25):
    """Use the drive once: 'ok', 'empty', 'missing' or 'server'. A mount whose own disk is gone lists as empty or gives errors."""
    code, out, errors = run(['ls', '-UA', '--', str(where)], timeout)
    names = out.splitlines()
    if code in (0, 1) and names:
        # A server goes on showing the first folder from memory after its disk was pulled out: look inside some, too.
        # Other ones each time, and more than one, because a few may be remembered and one may be damaged.
        some = [str(Path(where)/n) for n in random.sample(names, min(5, len(names)))]
        _, _, errors = run(['ls', '-UA', '--', *some], timeout)
        lines = errors.lower().splitlines()
        old = sum(any(word in line for word in OLD) for line in lines)
        if (old + sum('input/output' in line for line in lines)) * 2 <= len(some):
            return 'ok'
        return 'stale' if old else 'missing'
    if code == 0:
        return 'empty'
    low = errors.lower()
    if any(word in low for word in OLD):
        return 'stale'
    return 'missing' if 'input/output' in low else 'server'


def check(d):
    """probe(), and a new connection when the old one is of no use any more."""
    state = probe(d['where'])
    if state != 'stale' or not d.get('id'):
        return state
    with renewing:  # one at a time, and not over and over
        if time.monotonic() - renewed.get(d['where'], -99) < 15:
            return probe(d['where'])
        answer = ask('reconnect', id=d['id'])
        renewed[d['where']] = time.monotonic()
        if not answer.get('ok'):
            print('Network drive could not be connected again:', answer.get('error'), answer.get('text', ''), file=sys.stderr, flush=True)
    return probe(d['where'])


def status(d):
    """More than probe(): why it does not work, and how full it is."""
    if not d['on']:
        return {'state': 'off'}
    state = check(d)
    found = {'state': state}
    if state in ('ok', 'empty'):
        code, out, _ = run(['stat', '-f', '-c', '%S %b %a', '--', d['where']], 10)
        try:
            size, total, free = map(int, out.split())
            found.update(total=size * total, free=size * free)
        except ValueError:
            pass
    elif state == 'server':
        _, name, _ = run(['systemd-escape', '--path', '--suffix=mount', d['where']])
        _, log, _ = run(['journalctl', '-u', name.strip(), '-n', '6', '-o', 'cat', '--since', '-3min', '--no-pager'])
        for code, what in ((r'\((13|126|127|128|129)\)', 'denied'), (r'\((2|6)\)|denied by server', 'share')):
            if re.search(code, log):
                found['state'] = what
    return found


def broken(drives=None):
    """The places of the drives that should have games now but cannot be read."""
    on = [d for d in (configured() if drives is None else drives) if d['on']]
    if not on:
        return set()
    with concurrent.futures.ThreadPoolExecutor(len(on)) as pool:
        return {d['where'] for d, state in zip(on, pool.map(check, on)) if state != 'ok'}


def drive_of(path, places):
    """The drive that a path leads to, found without touching the drive: links are only followed outside of it."""
    path, todo = Path('/'), [p for p in Path(path).parts if p != '/']
    for _ in range(400):
        here = str(path)
        if here in places:
            return here
        if not todo:
            return None
        part = todo.pop(0)
        if part == '..':
            path = path.parent
            continue
        step = path/part
        if str(step) not in places and step.is_symlink():
            target = os.readlink(step)
            if target.startswith('/'):
                path = Path('/')
            todo = [p for p in Path(target).parts if p != '/'] + todo
        else:
            path = step
    return None


# ----- finding servers and folders -----
def own_networks():
    _, out, _ = run(['ip', '-4', '-o', 'addr', 'show', 'up', 'scope', 'global'])
    return re.findall(r'inet (\d+\.\d+\.\d+)\.(\d+)/', out)


def answers(address, port):
    try:
        with socket.create_connection((address, port), .6):
            return True
    except OSError:
        return False


def servers():
    """[(address, name, kinds)]: those that announce themselves, and those in this network that share files."""
    found = {}
    with concurrent.futures.ThreadPoolExecutor(64) as pool:
        heard = [pool.submit(run, ['avahi-browse', '-rptk', f'_{s}._tcp'], 6) for s in ('smb', 'nfs')]
        nets = own_networks()
        mine = {f'{net}.{last}' for net, last in nets}
        spots = [(f'{net}.{n}', kind, port) for net in sorted({n for n, _ in nets}) for n in range(1, 255)
                 for kind, port in (('smb', 445), ('nfs', 2049)) if f'{net}.{n}' not in mine]
        for (address, kind, _), up in zip(spots, pool.map(lambda s: answers(s[0], s[2]), spots)):
            if up:
                found.setdefault(address, ['', set()])[1].add(kind)
        for kind, job in zip(('smb', 'nfs'), heard):
            for line in job.result()[1].splitlines():
                cols = line.split(';')
                if cols[0] == '=' and len(cols) > 7 and cols[2] == 'IPv4' and cols[7] not in mine:
                    entry = found.setdefault(cols[7], ['', set()])
                    entry[0] = cols[6].removesuffix('.local')
                    entry[1].add(kind)
        unnamed = [a for a, e in found.items() if not e[0]]
        for address, name in zip(unnamed, pool.map(name_of, unnamed)):
            found[address][0] = name
    return sorted(((a, n, sorted(k)) for a, (n, k) in found.items()), key=lambda x: (not x[1], x[1].casefold(), x[0]))


def name_of(address):
    _, out, _ = run(['nmblookup', '-A', address], 4)
    if m := re.search(r'^\s+(\S+)\s+<20>', out, re.M):
        return m[1].capitalize() if m[1].isupper() else m[1]
    code, out, _ = run(['getent', 'hosts', address], 3)
    return out.split()[1].split('.')[0] if code == 0 and len(out.split()) > 1 else ''


def shares(kind, server, user='', password=''):
    """(names of the shared folders, error code). Servers may keep some to themselves, so a name can be typed as well."""
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.:-]*', server):
        return [], 'invalid'
    if kind == 'nfs':
        code, out, errors = run(['showmount', '--no-headers', '-e', server], 12)
        return [line.split()[0] for line in out.splitlines() if line.startswith('/')], '' if code == 0 else 'server'
    folder = tempfile.mkdtemp(dir=os.environ.get('XDG_RUNTIME_DIR') or None)  # 0700, in memory
    try:
        key = Path(folder)/'key'
        domain, _, name = user.rpartition('\\')
        key.write_text(f'username={name}\npassword={password}\n' + (f'domain={domain}\n' if domain else ''))
        code, out, errors = run(['smbclient', '-g', '-t', '8', *(['-A', str(key)] if user else ['-N']), '-L', '//' + server], 15)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    names = [line.split('|')[1] for line in out.splitlines() if line.startswith('Disk|') and not line.split('|')[1].endswith('$')]
    if code == 0 or names:
        return names, ''
    said = out + errors
    return [], 'denied' if re.search('LOGON_FAILURE|ACCESS_DENIED|ACCOUNT_', said) else 'server'


# ----- which folder is for which console -----
def plain(name):
    return re.sub(r'[^a-z0-9]', '', name.casefold())


def match(folders, definitions):
    """{console: folder} for the folders that are clearly named after a console. The best name wins."""
    best = {}
    for folder in folders:
        name = plain(folder)
        hits = []
        for key, definition in definitions.items():
            names = [plain(key), plain(definition.folder.name), plain(definition.name), *ALIASES.get(key, '').split()]
            if name and name in names:
                hits.append((names.index(name), key))
        if hits:
            rank, key = min(hits)
            if key not in best or rank < best[key][0]:
                best[key] = rank, folder
    return {key: folder for key, (_, folder) in best.items()}


def use_of(definition, where, places):
    """What a console's game folder is now: 'this' drive, 'other' drive, 'own' games on the console, or 'free'."""
    link = definition.folder
    if link.is_symlink():
        at = drive_of(link, places)
        if at:
            return 'this' if at == where else 'other'
        if link.is_dir():  # a folder that joins several folders of a drive
            joined = {drive_of(f, places) for f in link.iterdir() if f.is_symlink()} - {None}
            if joined:
                return 'this' if where in joined else 'other'
        return 'own' if link.exists() and any(link.iterdir()) else 'free'
    if not link.is_dir():
        return 'free'
    return 'own' if any(not f.name.startswith('.') and f.name.lower() not in ('systeminfo.txt', 'media', 'images')
                        for f in link.iterdir()) else 'free'


def connect_folder(definition, target, places, force=False):
    """Let a console read its games from target. A folder with games in it is moved aside, never deleted. Returns success."""
    link = definition.folder
    state = use_of(definition, str(target), places)
    if state in ('own', 'other') and not force:
        return False
    link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink():
        link.unlink()
    elif link.is_dir():
        try:
            link.rmdir()
        except OSError:
            n, aside = 1, link.with_name(link.name + '.before-network-drive')
            while aside.exists():
                n, aside = n + 1, link.with_name(f'{link.name}.before-network-drive-{n}')
            link.rename(aside)
    link.symlink_to(target, target_is_directory=True)
    return True


def disconnect_folder(definition, where, places):
    """Back to an empty folder of its own, or to the games that were moved aside."""
    link = definition.folder
    if not link.is_symlink() or use_of(definition, where, places) != 'this':
        return
    link.unlink()
    aside = link.with_name(link.name + '.before-network-drive')
    aside.rename(link) if aside.is_dir() else link.mkdir()


def let_emulators(where, catalog):
    """Emulators that run as a Flatpak only see the folders they are given."""
    idents = {'net.retrodeck.retrodeck'}
    try:
        idents |= {c[5] for c in (line.split('|') for line in catalog.read_text().splitlines() if not line.startswith('#'))
                   if len(c) > 5 and c[4] == 'flat'}
    except OSError:
        pass
    for ident in sorted(idents):
        if re.fullmatch(r'[\w.-]+', ident):
            run(['flatpak', 'override', '--user', f'--filesystem={where}:ro', ident])
