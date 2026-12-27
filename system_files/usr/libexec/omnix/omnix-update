#!/usr/bin/python3 -I
"""Omnix updates: small, signed updates on tracks, so that everybody takes only the kinds they want.

omnix-update status | check | tracks [NAME on|off] | install [--replace] | undo          (add --json for programs)

One program in two places: with the launcher, where it works as the user, and as a copy that belongs to root, started
through pkexec for the few files outside the home folder. Each of them reads the list from GitHub itself and checks its
signature itself; nothing else is ever installed. The list can only be signed by the workflow publish-updates.yml in the
main branch of the repository (sigstore; there is no key that could get lost).

What it never does: install while a game runs, replace a file that somebody changed by hand (unless told to), go back to
an older list, or leave half an update behind. Everything replaced is kept, and "undo" brings it back."""
import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

REPO = 'setnev/omnix-os'
URL = f'https://raw.githubusercontent.com/{REPO}/updates/'
SIGNER = f'https://github.com/{REPO}/.github/workflows/publish-updates.yml@refs/heads/main'
ISSUER = 'https://token.actions.githubusercontent.com'
FORMAT = 1
LARGEST = 32 * 1024 * 1024
TRACKS = (  # name, title, on by default, what it brings
    ('security', 'Security updates', True, 'Closes holes in Omnix. Best left on'),
    ('patches', 'Patches', True, 'Repairs for things that do not work as they should'),
    ('controllers', 'Controller updates', True, 'Support, feel and connection of controllers'),
    ('drivers', 'Drivers', True, 'Graphics, clock, wake and other hardware parts'),
    ('features', 'New features', True, 'New and changed parts of Omnix that are finished'),
    ('emulators', 'Emulators', True, 'Starting games, emulator settings and the library'),
    ('system', 'System image', True, 'A new Bazzite under Omnix. Only on the OMNIX OS image'),
    ('experimental', 'Experimental features', False, 'Unfinished things to try. They can break'))
LOOKS = {'Every day': 86400, 'Every week': 7 * 86400, 'Never': 0}
USER, ROOT = 'user', 'root'
# The only places an update can write to: first part of a name in the list -> who, folder, mode
PLACES = {'console': (USER, '.local/share/omnix-console', 0o644), 'emulators': (USER, '.local/share/omnix-emulators', 0o755),
          'library-bin': (USER, '.local/share/omnix-library/bin', 0o755), 'user-libexec': (USER, '.local/libexec/omnix', 0o755),
          'user-units': (USER, '.config/systemd/user', 0o644),
          'root-libexec': (ROOT, '/usr/local/libexec/omnix', 0o755), 'root-units': (ROOT, '/etc/systemd/system', 0o644),
          'root-udev': (ROOT, '/etc/udev/rules.d', 0o644)}
NEEDS_RESTART = ('console/start', 'console/inflight.py')  # what keeps running while the launcher is replaced
RUNNABLE = ('start', 'steam-entry')
NAME = re.compile(r'[a-z0-9-]+/[A-Za-z0-9_][A-Za-z0-9_.@-]*')
OURS = re.compile(r'(\d\d-)?(omnix|bc250)[a-z0-9.@-]*')
HELPERS = ('/usr/local/libexec/omnix/omnix-update', '/usr/libexec/omnix/omnix-update')
IMAGE = '/usr/share/omnix'
TRIES = 3  # starts after an update that may fail before it is taken back


class Problem(Exception):
    pass


class ByHand(Problem):
    SAYS = 'Changed by hand on this console: '

    def __init__(self, names):
        super().__init__(self.SAYS + ', '.join(names[:3]) + (f' and {len(names) - 3} more' if len(names) > 3 else ''))
        self.names = names


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load(path, default):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default


def write(path, data, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            os.fchmod(f.fileno(), mode)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def save(path, data):
    write(Path(path), json.dumps(data, indent=1, sort_keys=True).encode())


def run(*argv, timeout=120, **more):
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, **more)
        return p.returncode, (p.stdout + p.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, str(e)


def download(address):
    if not address.startswith('https://'):
        raise Problem('Updates only come over a secure connection')
    try:
        with urllib.request.urlopen(urllib.request.Request(address, headers={'User-Agent': 'omnix-update'}), timeout=30) as r:
            data = r.read(LARGEST + 1)
    except OSError as e:
        raise Problem(f'The update server cannot be reached ({getattr(e, "reason", e)})')
    if len(data) > LARGEST:
        raise Problem('The download is larger than an update can be')
    return data


def signed(text, bundle):
    """True if the publishing workflow of our repository signed exactly this text."""
    with tempfile.TemporaryDirectory() as d:
        a, b = Path(d, 'list'), Path(d, 'bundle')
        a.write_text(text)
        b.write_text(json.dumps(bundle))
        code, _ = run('cosign', 'verify-blob', '--bundle', str(b), '--certificate-identity', SIGNER,
                      '--certificate-oidc-issuer', ISSUER, str(a), timeout=90)
    return code == 0


# ----- the list -----
def check_list(index):
    """The list, or Problem if anything in it is not what this version understands."""
    try:
        if index['format'] != FORMAT:
            raise Problem('These updates need a newer Omnix. Install the newest image or launcher by hand')
        known = set()
        for u in index['updates']:
            if not isinstance(u['id'], int) or u['id'] in known or not set(u['needs']) <= known or not isinstance(u['track'], str):
                raise Problem('The list of updates is not in order')
            known.add(u['id'])
            for name, want in u['files'].items():
                place = name.partition('/')[0]
                if (not NAME.fullmatch(name) or place not in PLACES or (want is not None and not re.fullmatch('[0-9a-f]{64}', want))
                        or (PLACES[place][0] == ROOT and not OURS.fullmatch(name.partition('/')[2]))):
                    raise Problem(f'The list names a file that updates may not touch: {name}')
            if not all(OURS.fullmatch(x) and x.endswith('.service') for x in u.get('enable', ())):
                raise Problem('The list names a service that is not ours')
            if u.get('image') and not re.fullmatch(r'sha256:[0-9a-f]{64}', u['image']):
                raise Problem('The list names an image that cannot be right')
        int(index['serial'])
    except (KeyError, TypeError, ValueError, AttributeError):
        raise Problem('The list of updates cannot be read')
    return index


def choose(index, tracks, have, able=lambda u: True):
    """The updates to install, oldest first: everything new on these tracks and whatever that is built on."""
    by = {u['id']: u for u in index['updates']}
    todo = [u['id'] for u in index['updates'] if u['track'] in tracks and not u.get('withdrawn') and able(u)]
    out = set()
    while todo:
        i = todo.pop()
        if i not in out and i not in have:
            out.add(i)
            todo += by[i]['needs']
    return [by[i] for i in sorted(out)]


def live(u):
    """Whether the running launcher can take it over without a restart: whoever made the update said so, and it has only
    files that the launcher, or a game when it starts, reads by itself."""
    return (u.get('live') is True and not u.get('image') and not u.get('enable') and bool(u['files'])
            and all(can_be_live(name) for name in u['files']))


def can_be_live(name):
    return name.partition('/')[0] in ('console', 'emulators', 'library-bin') and name not in NEEDS_RESTART


def result(index, chosen, have, who):
    """{file: (checksum or None, id)}: what these updates change, for this half."""
    ids, last = {u['id'] for u in chosen}, {}
    for u in index['updates']:
        if u['id'] in ids or u['id'] in have:
            for name, want in u['files'].items():
                if PLACES[name.partition('/')[0]][0] == who:
                    last[name] = want, u['id']
    return {n: (w, i) for n, (w, i) in last.items() if i in ids}


# ----- one half: the user's files, or root's -----
class Half:
    def __init__(self, who, home=None, root='/', fetch=download, trust=signed):
        self.who, self.root, self.fetch, self.trust = who, Path(root), fetch, trust
        self.home = Path(home or Path.home())
        self.dir = (self.home / '.local/state/omnix/updates') if who == USER else self.at('/var/lib/omnix/updates')
        self.state = load(self.dir / 'state.json', {})
        for key, empty in (('have', []), ('files', {}), ('serial', 0), ('enabled', [])):
            self.state.setdefault(key, empty)

    def at(self, path):
        return self.root / str(path).lstrip('/')

    def path(self, name):
        place, _, file = name.partition('/')
        folder = PLACES[place][1]
        return (self.home / folder if self.who == USER else self.at(folder)) / file

    def mode(self, name):
        place, _, file = name.partition('/')
        return 0o755 if place == 'console' and file in RUNNABLE else PLACES[place][2]

    def note(self):
        save(self.dir / 'state.json', self.state)

    def lock(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        handle = open(self.dir / 'lock', 'w')
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Problem('Another update is running')
        return handle

    @property
    def included(self):
        """The image was built with every update up to this one."""
        return int(load(self.at(IMAGE + '/release.json'), {}).get('updates') or 0)

    def have(self, index=None):
        return set(self.state['have']) | set(range(1, self.included + 1))

    def list(self, new=True):
        """The signed list: fetched, or the last one that was checked."""
        keep = self.dir / 'list.json'
        if not new:
            return check_list(load(keep, {'format': FORMAT, 'serial': 0, 'updates': []}))
        try:
            outer = json.loads(self.fetch(URL + 'index.json'))
            text, bundle = outer['index'], outer['signature']
        except (ValueError, KeyError, TypeError):
            raise Problem('The list of updates cannot be read')
        if not isinstance(text, str) or not self.trust(text, bundle):
            raise Problem('The list of updates is not signed by Omnix. Nothing was changed')
        try:
            index = check_list(json.loads(text))
        except ValueError:
            raise Problem('The list of updates cannot be read')
        if index['serial'] < self.state['serial']:
            raise Problem('The server sent an older list than before. Nothing was changed')
        self.state['serial'] = index['serial']
        save(keep, index)
        self.note()
        return index

    # ----- change files, all or nothing -----
    def by_hand(self, index, files):
        """Files that are neither as an update left them nor as any published version was."""
        known = {}
        for u in index['updates']:
            for name, want in u['files'].items():
                known.setdefault(name, set()).add(want)
            for name, older in u.get('was', {}).items():  # versions from before there were updates
                known.setdefault(name, set()).update(older)
        out = []
        for name in files:
            try:
                now = sha(self.path(name).read_bytes())
            except FileNotFoundError:
                continue
            image = self.shipped(name)
            if now not in known.get(name, ()) and now != self.state['files'].get(name, {}).get('sha') and (image is None or now != sha(image)):
                out.append(name)
        return sorted(out)

    def shipped(self, name):
        """The image's own copy of a file that lives in the home folder."""
        place, _, file = name.partition('/')
        if place not in ('console', 'emulators', 'library-bin'):
            return None
        try:
            return self.at(f'{IMAGE}/launcher/{name}').read_bytes()
        except OSError:
            return None

    @property
    def console(self):
        return self.home / PLACES['console'][1]

    def from_image(self):
        """On the image the launcher runs from /usr, and the home folder has at most a link to it."""
        return self.at(IMAGE + '/launcher/console').is_dir() and (self.console.is_symlink() or not self.console.exists())

    def whole_launcher(self):
        """An updated one needs a complete copy in the home folder first."""
        self.console.unlink(missing_ok=True)
        shutil.copytree(self.at(IMAGE + '/launcher/console'), self.console)

    def link_launcher(self, link):
        shutil.rmtree(self.console, ignore_errors=True)
        if link:
            self.console.symlink_to(link)

    def apply(self, index, chosen, run_id, replace=False):
        files = result(index, chosen, self.have(), self.who)
        hand = self.by_hand(index, files)
        if hand and not replace:
            raise ByHand(hand)
        new = {}
        for name, (want, _) in files.items():
            old = self.path(name)
            if want is None or (old.is_file() and sha(old.read_bytes()) == want):
                continue
            new[name] = self.fetch(URL + 'files/' + want)
            if sha(new[name]) != want:
                raise Problem(f'{name} did not arrive complete. Nothing was changed')
        change = sorted([*new, *(n for n, (w, _) in files.items() if w is None and self.path(n).exists())])
        kept = self.dir / 'before'
        shutil.rmtree(kept, ignore_errors=True)
        kept.mkdir(parents=True)
        journal = {'run': run_id, 'state': 'changing', 'made': False, 'files': {}, 'enabled': [], 'before': json.loads(json.dumps(self.state))}
        for i, name in enumerate(change):
            old = self.path(name)
            journal['files'][name] = None
            if old.is_file():
                (kept / str(i)).write_bytes(old.read_bytes())
                journal['files'][name] = [str(i), old.stat().st_mode & 0o777]
        units = [x for u in chosen for x in u.get('enable', ())] if self.who == ROOT else []
        journal['enabled'] = [u for u in dict.fromkeys(units) if run('systemctl', 'is-enabled', u)[1].splitlines()[:1] != ['enabled']]
        journal['made'] = self.who == USER and any(n.startswith('console/') for n in change) and self.from_image()
        journal['link'] = os.readlink(self.console) if journal['made'] and self.console.is_symlink() else None
        save(self.dir / 'journal.json', journal)
        try:
            if journal['made']:
                self.whole_launcher()
            for name in change:
                if name in new:
                    write(self.path(name), new[name], self.mode(name))
                else:
                    self.path(name).unlink(missing_ok=True)
            self.after(change, journal['enabled'])
        except Exception as e:
            self.back()
            raise Problem(f'Nothing was changed, it was put back: {e}')
        for name, (want, i) in files.items():
            self.state['files'][name] = {'sha': want, 'id': i}
        self.state['have'] = sorted(set(self.state['have']) | {u['id'] for u in chosen})
        if journal['made']:
            self.state.update(made=True, link=journal['link'])
        self.note()
        journal['state'] = 'done'
        save(self.dir / 'journal.json', journal)
        return change

    def after(self, names, enable=(), disable=()):
        """What the system must hear about after files changed."""
        folders = {n.partition('/')[0] for n in names}
        if self.who == USER:
            if self.root == Path('/') and folders & {'user-units', 'user-libexec'}:
                run('systemctl', '--user', 'daemon-reload')
                run('systemctl', '--user', 'try-restart', 'omnix-controller-reconnect.service')
            return
        for unit in disable:
            run('systemctl', 'disable', unit)
        if names and self.root == Path('/'):
            run('restorecon', '-F', *(str(self.path(n)) for n in names if self.path(n).exists()))
        if 'root-units' in folders or enable or disable:
            run('systemctl', 'daemon-reload')
        for unit in enable:
            code, text = run('systemctl', 'enable', unit)
            if code:
                raise Problem(f'{unit}: {text[-120:]}')
        if 'root-udev' in folders:
            run('udevadm', 'control', '--reload')
            run('udevadm', 'trigger', '--action=bind', '--subsystem-match=usb')

    def back(self, run_id=None):
        """Put back what the last run replaced. run_id: only if it was that one."""
        journal = load(self.dir / 'journal.json', None)
        if not journal or (run_id and journal['run'] != run_id):
            return False
        if journal['made'] and not self.console.is_symlink():
            self.link_launcher(journal['link'])
        for name, old in journal['files'].items():
            if journal['made'] and name.startswith('console/'):
                continue
            if old:
                write(self.path(name), (self.dir / 'before' / old[0]).read_bytes(), old[1])
            else:
                self.path(name).unlink(missing_ok=True)
        serial = self.state['serial']
        self.state = {**journal['before'], 'serial': serial}
        self.note()
        (self.dir / 'journal.json').unlink()
        self.after([*journal['files']], disable=journal['enabled'])
        return True

    def recover(self):
        """After a power cut in the middle of an update."""
        return load(self.dir / 'journal.json', {}).get('state') == 'changing' and self.back()

    def settle(self):
        """The image caught up: drop our copies of what it now has itself, or they would hide its newer files."""
        n = self.included
        if not n or n <= self.state.get('settled', 0):
            return False
        files = self.state['files']
        old = {name for name, f in files.items() if f['id'] <= n}
        if self.who == USER:
            to = self.console
            if self.state.get('made') and to.is_dir() and not to.is_symlink():
                keep = {name: self.path(name) for name in files if name not in old and name.startswith('console/') and self.path(name).is_file()}
                fresh = to.with_name(to.name + '.fresh')
                shutil.rmtree(fresh, ignore_errors=True)
                if keep:
                    shutil.copytree(self.at(IMAGE + '/launcher/console'), fresh)
                    for name, path in keep.items():
                        shutil.copy2(path, fresh / path.name)
                if keep:
                    past = to.with_name(to.name + '.past')
                    shutil.rmtree(past, ignore_errors=True)
                    to.rename(past)
                    fresh.rename(to)
                    shutil.rmtree(past, ignore_errors=True)
                else:
                    self.link_launcher(self.state.get('link'))
                    self.state['made'] = False
            for name in old:
                image = self.shipped(name)
                if not name.startswith('console/') and self.path(name).is_file() and sha(self.path(name).read_bytes()) == files[name]['sha']:
                    if image is not None:
                        write(self.path(name), image, self.mode(name))
                    elif name.startswith('user-'):
                        self.path(name).unlink()
        else:
            for name in old:
                if not name.startswith('root-udev/') and self.path(name).is_file() and sha(self.path(name).read_bytes()) == files[name]['sha']:
                    self.path(name).unlink()  # the profile keeps the rules in /etc
        self.after(old)
        self.state['files'] = {k: v for k, v in files.items() if k not in old}
        self.state['have'] = [i for i in self.state['have'] if i > n]
        self.state['settled'] = n
        self.state.pop('staged', None)
        (self.dir / 'journal.json').unlink(missing_ok=True)  # what it kept belongs to the older image
        self.note()
        return True


# ----- the whole machine, as the user sees it -----
class Updates:
    def __init__(self, home=None, root='/', fetch=download, trust=signed, helper=None, playing=None):
        self.half = Half(USER, home, root, fetch, trust)
        self.prefs_file = self.half.home / '.config/omnix/updates.json'
        self.prefs = load(self.prefs_file, {})
        self.helper = helper or self.pkexec
        self.playing = playing or (lambda: run('pgrep', '-f', r'controller_runtime\.py')[0] == 0)

    # ----- what was chosen -----
    @property
    def tracks(self):
        mine = self.prefs.get('tracks', {})
        return {key for key, _, on, _ in TRACKS if mine.get(key, on)}

    def set_track(self, key, on):
        if key not in {t[0] for t in TRACKS}:
            raise Problem(f'There is no track "{key}"')
        self.prefs.setdefault('tracks', {})[key] = bool(on)
        save(self.prefs_file, self.prefs)

    @property
    def look(self):
        return self.prefs.get('look') if self.prefs.get('look') in LOOKS else 'Every day'

    def set_look(self, value):
        self.prefs['look'] = value
        save(self.prefs_file, self.prefs)

    @property
    def by_itself(self):
        """Updates that need no restart are installed without asking."""
        return self.prefs.get('by_itself', True) is True

    def set_by_itself(self, on):
        self.prefs['by_itself'] = bool(on)
        save(self.prefs_file, self.prefs)

    @property
    def due(self):
        every = LOOKS[self.look]
        return bool(every) and not 0 <= time.time() - self.half.state.get('looked', 0) < every

    # ----- what there is -----
    def able(self, u):
        if u.get('image'):
            return self.half.included > 0
        if u.get('hardware') == 'bc250':
            try:
                return self.half.at('/sys/class/dmi/id/board_name').read_text().strip() == 'AMD BC-250'
            except OSError:
                return False
        return True

    def waiting(self, index=None):
        index = index or self.half.list(new=False)
        staged = self.half.state.get('staged')
        return [u for u in choose(index, self.tracks, self.half.have(), self.able) if u['id'] != staged]

    def check(self):
        index = self.half.list()
        self.half.state['looked'] = int(time.time())
        self.half.note()
        return self.waiting(index)

    def status(self):
        index, half = self.half.list(new=False), self.half
        waiting, have = self.waiting(index), half.have()
        journal = load(half.dir / 'journal.json', {})
        short = lambda u: {k: u.get(k) for k in ('id', 'track', 'title', 'notes', 'date')}
        return {'tracks': [{'name': k, 'title': t, 'on': k in self.tracks, 'about': about,
                            'waiting': sum(u['track'] == k for u in waiting)} for k, t, _, about in TRACKS],
                'waiting': [{**short(u), 'asked': u['track'] in self.tracks, 'live': live(u)} for u in waiting], 'by_itself': self.by_itself,
                'installed': [short(u) for u in reversed(index['updates']) if u['id'] in have],
                'looked': half.state.get('looked', 0), 'look': self.look, 'staged': bool(half.state.get('staged')),
                'undo': len(set(half.state['have']) - set(journal['before']['have'])) if journal.get('state') == 'done' else 0,
                'taken_back': half.state.get('taken_back', '')}

    # ----- do it -----
    def pkexec(self, *args):
        program = next((h for h in HELPERS if Path(h).exists()), None)
        if not program:
            raise Problem('The part of the updater that belongs to the system is missing. Run install-updater.sh once')
        code, text = run('pkexec', '--disable-internal-agent', program, *args, timeout=1800)
        if code in (126, 127):
            raise Problem('The system did not allow the update')
        last = text.splitlines()[-1] if text else 'The system part of the update failed'
        if code and last.startswith(ByHand.SAYS):
            raise ByHand([last.removeprefix(ByHand.SAYS)])
        if code:
            raise Problem(last)

    def install(self, replace=False):
        """Returns the installed updates. The launcher must be started again afterwards."""
        if self.playing():
            raise Problem('Close the game first')
        half = self.half
        with half.lock():
            half.recover()
            index = half.list()
            chosen = self.waiting(index)
            if not chosen:
                return []
            image = [u for u in chosen if u.get('image')]
            chosen = [u for u in chosen if not u.get('image')]
            files = result(index, chosen, half.have(), USER)
            hand = half.by_hand(index, files)
            if hand and not replace:
                raise ByHand(hand)  # before root changes anything
            run_id = str(time.time_ns())
            ids = [str(u['id']) for u in chosen]
            deep = any(PLACES[n.partition('/')[0]][0] == ROOT for u in chosen for n in u['files']) or any(u.get('enable') for u in chosen)
            if deep:
                self.helper('root-install', run_id, *(['--replace'] if replace else []), *ids)
            if chosen:
                try:
                    here = half.path('console/updates.py')
                    if here.is_file():  # start asks this copy when the new launcher does not come up
                        write(half.dir / 'rescue.py', here.read_bytes(), 0o755)
                    half.apply(index, chosen, run_id, replace)
                except Exception:
                    if deep:
                        self.helper('root-undo', run_id)
                    raise
                half.state['fresh'] = {'run': run_id, 'starts': 0}
                half.state['deep'] = deep
                half.state.pop('taken_back', None)
                half.note()
            if image:
                self.helper('root-image', str(image[-1]['id']))
                half.state['staged'] = image[-1]['id']
                half.note()
            return chosen + image

    def undo(self):
        if self.playing():
            raise Problem('Close the game first')
        with self.half.lock():
            return self.take_back()

    def take_back(self):
        journal = load(self.half.dir / 'journal.json', None)
        if not journal:
            raise Problem('There is nothing to go back to')
        deep = self.half.state.get('deep', False)
        self.half.back()
        for key in ('fresh', 'staged'):
            self.half.state.pop(key, None)
        self.half.note()
        if deep:
            self.helper('root-undo', journal['run'])
        return True

    # ----- does the new launcher come up? -----
    def starting(self):
        """Called by start, before the launcher. True if the last update was taken back."""
        with self.half.lock():
            self.half.recover()
            if self.half.settle():
                try:
                    self.helper('root-settle')
                except Problem as e:
                    print(e, file=sys.stderr)
            fresh = self.half.state.get('fresh')
            if not fresh:
                return False
            fresh['starts'] += 1
            self.half.note()
            if fresh['starts'] <= TRIES:
                return False
            try:
                self.take_back()
            except Problem as e:
                print(e, file=sys.stderr)
            self.half.state['taken_back'] = 'The last update did not start and was taken back'
            self.half.note()
            return True

    def good(self):
        """The launcher is up."""
        if self.half.state.pop('fresh', None):
            self.half.note()


def experiment(name):
    """Whether a feature that is still on the experimental track may show itself. Its files can be here for other reasons."""
    return 'experimental' in Updates().tracks


# ----- as root -----
def as_root(args, half=None, booted=None):
    half = half or Half(ROOT)
    with half.lock():
        half.recover()
        if args.cmd == 'root-undo':
            half.back(args.run)
            return
        if args.cmd == 'root-settle':
            half.settle()
            return
        index = half.list()
        by = {u['id']: u for u in index['updates']}
        if args.cmd == 'root-image':
            u = by.get(args.id)
            if not u or not u.get('image') or not half.included:
                raise Problem('This is not an update of the image')
            code, text = run('bootc', 'switch', f'ghcr.io/{REPO}@{u["image"]}', timeout=1700)
            if code:
                raise Problem(text.splitlines()[-1] if text else 'The image could not be prepared')
            return
        if not set(args.ids) <= set(by):
            raise Problem('Unknown update')
        half.apply(index, [by[i] for i in sorted(set(args.ids))], args.run, args.replace)


def main(argv=None):
    ap = argparse.ArgumentParser(prog='omnix-update', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--json', action='store_true')
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in ('status', 'check', 'undo', 'starting', 'good', 'root-settle'):
        sub.add_parser(name)
    x = sub.add_parser('tracks')
    x.add_argument('name', nargs='?')
    x.add_argument('to', nargs='?', choices=('on', 'off'))
    sub.add_parser('install').add_argument('--replace', action='store_true', help='also replace files that were changed by hand')
    x = sub.add_parser('root-install')
    x.add_argument('run')
    x.add_argument('--replace', action='store_true')
    x.add_argument('ids', type=int, nargs='+')
    sub.add_parser('root-undo').add_argument('run')
    sub.add_parser('root-image').add_argument('id', type=int)
    args = ap.parse_args(argv)
    try:
        if args.cmd.startswith('root-'):
            if os.geteuid():
                raise Problem('Only for root')
            as_root(args)
            return 0
        if not os.geteuid():
            raise Problem('Run this as the user who plays, not as root')
        u = Updates()
        if args.cmd == 'starting':
            u.starting()
        elif args.cmd == 'good':
            u.good()
        elif args.cmd == 'undo':
            u.undo()
            print('Back to before the last update. Restart Omnix')
        elif args.cmd == 'install':
            done = u.install(args.replace)
            print('\n'.join(f"Installed {x['title']}" for x in done) + '\nRestart Omnix' if done else 'Nothing to install')
        else:
            if args.cmd == 'check':
                u.check()
            if args.cmd == 'tracks' and args.name:
                if not args.to:
                    raise Problem('Say on or off')
                u.set_track(args.name, args.to == 'on')
            s = u.status()
            if args.json:
                print(json.dumps(s, ensure_ascii=False))
                return 0
            for t in s['tracks']:
                print(f"{'on ' if t['on'] else 'off'} {t['name']:13} {t['about']}" + (f"  ({t['waiting']} new)" if t['waiting'] else ''))
            if args.cmd != 'tracks':
                for w in s['waiting']:
                    print(f"new {w['title']} [{w['track']}]" + ('' if w['asked'] else ', needed by another update'))
                if not s['waiting']:
                    print('Up to date' if s['looked'] else 'Not checked yet: omnix-update check')
        return 0
    except Problem as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
