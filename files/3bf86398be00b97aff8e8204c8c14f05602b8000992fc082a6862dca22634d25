#!/usr/bin/python3 -I
"""Omnix updates: small, signed updates on tracks, so that everybody takes only the kinds they want.

omnix-update status | check | tracks [NAME on|off] | install [--replace] [ID...] | rollback ID | undo     (--json for programs)

One program in two places: with the launcher, where it works as the user, and as a copy that belongs to root, started
through pkexec for the few files outside the home folder. Each of them reads the list from GitHub itself and checks its
signature itself; nothing else is ever installed. The list can only be signed by the workflow publish-updates.yml in the
main branch of the repository (sigstore; there is no key that could get lost).

What it never does: install while a game runs, replace a file that somebody changed by hand (unless told to), go back to
an older list, or leave half an update behind. Everything replaced is kept, and "undo" brings it back.

"rollback" takes out one update and whatever is built on it. The files of every published version stay on the server, so
any earlier state can be put together again. What was rolled back stays away until somebody installs it from the catalog."""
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
ENGINE = 2  # what this updater can do; an update can ask for more with "engine"
BASE = 1  # the update everything else is built on
LARGEST = 32 * 1024 * 1024
TRACKS = (  # name, title, on by default, what it brings
    ('security', 'Security', True, 'Closes security holes. Best left on.'),
    ('patches', 'Patches', True, 'Repairs.'),
    ('controllers', 'Controllers', True, 'Controller support, feel and connection.'),
    ('drivers', 'Drivers', True, 'Graphics, clocks, wake and other hardware.'),
    ('features', 'Features', True, 'New and changed parts of Omnix.'),
    ('emulators', 'Emulators', True, 'Game launching, emulator settings and the library.'),
    ('system', 'System Image', True, 'A new Bazzite under Omnix. Only on the OMNIX OS image.'),
    ('experimental', 'Experimental', False, 'Unfinished features. They can break.'))
LOOKS = {'Every day': 86400, 'Every week': 7 * 86400, 'Every month': 30 * 86400, 'Never': 0}
AUTO = ('Always', 'Notify Only', 'Never')  # what happens with an update that was found
KINDS = (('patch', 'Patches'), ('upgrade', 'Upgrades'), ('feature', 'Features'))
MODULES = (  # name, the files that belong to it; the first that fits. Whatever fits none is the launcher
    ('Updater', r'console/(updates|update_pages|inflight|handover|cover)\.py|root-libexec/omnix-update'),
    ('Controllers', r'console/(controller_|gamepad|dualsense|nintendo|bitdo|bluetooth|pad|motion|sensitivity|vibration|virtual_dualsense|touch_controls|'
                    r'presses|fits|feel|firmware_page|settings_controllers).*|.*-libexec/omnix-(controller|bluetooth).*|.*-units/omnix-(controller|bluetooth).*|root-udev/.*'),
    ('Emulation', r'console/(emulator_preferences|console_|consoles|settings_consoles|media_validation|game_|saves).*|emulators/.*|library-bin/.*'),
    ('Library', r'console/(cards|library|ratings|steam|transfers|hwsearch|settings_library|storage|drive).*|console/steam-entry|.*/omnix-drives'),
    ('Graphics & Power', r'console/(profiles|units|memory|hwload|hwtest|idle|display_wake|settings_performance|settings_display).*'),
    ('Security', r'console/(guard|parental|people|settings_security).*'),
    ('Launcher', r'.*'))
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
            if not all(isinstance(line, str) for key, _ in KINDS for line in u.get(key, ())):
                raise Problem('The list of updates cannot be read')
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


def module(name):
    return next(title for title, fits in MODULES if re.fullmatch(fits, name))


def modules(u):
    """The parts of Omnix an update changes, in the order of MODULES, the launcher first."""
    if u.get('image'):
        return ['System Image']
    there = {module(name) for name in u['files'] if not name.endswith('README.md')}
    return [m for m, _ in reversed(MODULES) if m in there]


def words(u):
    """{'patch' | 'upgrade' | 'feature': lines} about an update. Older ones have only notes: their track says what they are."""
    out = {key: list(u[key]) for key, _ in KINDS if u.get(key)}
    usual = {'security': 'patch', 'patches': 'patch', 'features': 'feature', 'experimental': 'feature'}
    return out or {usual.get(u['track'], 'upgrade'): list(u['notes'])}


def version(number):
    return f'1.{number}'


def built_on(index, ids):
    """These updates and everything they need."""
    by, out, todo = {u['id']: u for u in index['updates']}, set(), list(ids)
    while todo:
        i = todo.pop()
        if i not in out:
            out.add(i)
            todo += by[i]['needs']
    return out


def goes_with(index, number, have):
    """An update and every installed one that is built on it, newest first."""
    out = {number}
    for u in index['updates']:  # older ones come first in the list
        if u['id'] in have and out & set(u['needs']):
            out.add(u['id'])
    return sorted(out, reverse=True)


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

    def list(self, new=True, name='index.json'):
        """The signed list: fetched, or the last one that was checked. preview.json has what is still being tried, too."""
        keep = self.dir / 'list.json'
        if not new:
            return check_list(load(keep, {'format': FORMAT, 'serial': 0, 'updates': []}))
        try:
            outer = json.loads(self.fetch(URL + name))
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

    def without(self, index, ids):
        """{file: (checksum or None, id or None)}: how the files of these updates are when the updates were never installed."""
        ids, have, out = set(ids), self.have(), {}
        for u in index['updates']:
            if u['id'] in ids:
                for name in u['files']:
                    if PLACES[name.partition('/')[0]][0] == self.who:
                        out[name] = None, None
        for u in index['updates']:
            if u['id'] in have - ids:
                out.update({name: (want, u['id']) for name, want in u['files'].items() if name in out})
        for name, (want, i) in out.items():
            if i is None and (image := self.shipped(name)) is not None:
                out[name] = sha(image), None
        return out

    def apply(self, index, chosen, run_id, replace=False):
        units = [x for u in chosen for x in u.get('enable', ())] if self.who == ROOT else []
        units = [u for u in dict.fromkeys(units) if run('systemctl', 'is-enabled', u)[1].splitlines()[:1] != ['enabled']]
        return self.change(index, result(index, chosen, self.have(), self.who), run_id, replace, have=set(self.state['have']) | {u['id'] for u in chosen},
                           enable=units)

    def remove(self, index, ids, run_id, replace=False):
        """Take these updates out again. Whoever asks has checked that nothing that stays is built on them."""
        ids = set(ids)
        stay = {x for u in index['updates'] if u['id'] in self.have() - ids for x in u.get('enable', ())}
        units = [x for u in index['updates'] if u['id'] in ids for x in u.get('enable', ()) if x not in stay] if self.who == ROOT else []
        return self.change(index, self.without(index, ids), run_id, replace, have=set(self.state['have']) - ids, disable=list(dict.fromkeys(units)))

    def change(self, index, files, run_id, replace, have, enable=(), disable=()):
        """files: {name: (checksum or None, id or None)}. All of it or nothing."""
        hand = self.by_hand(index, files)
        if hand and not replace:
            raise ByHand(hand)
        new = {}
        for name, (want, _) in files.items():
            old = self.path(name)
            if want is None or (old.is_file() and sha(old.read_bytes()) == want):
                continue
            image = self.shipped(name)
            new[name] = image if image is not None and sha(image) == want else self.fetch(URL + 'files/' + want)
            if sha(new[name]) != want:
                raise Problem(f'{name} did not arrive complete. Nothing was changed')
        change = sorted([*new, *(n for n, (w, _) in files.items() if w is None and self.path(n).exists())])
        kept = self.dir / 'before'
        shutil.rmtree(kept, ignore_errors=True)
        kept.mkdir(parents=True)
        journal = {'run': run_id, 'state': 'changing', 'made': False, 'files': {}, 'enabled': list(enable), 'disabled': list(disable), 'before': json.loads(json.dumps(self.state))}
        for i, name in enumerate(change):
            old = self.path(name)
            journal['files'][name] = None
            if old.is_file():
                (kept / str(i)).write_bytes(old.read_bytes())
                journal['files'][name] = [str(i), old.stat().st_mode & 0o777]
        journal['made'] = self.who == USER and any(n.startswith('console/') for n in change) and self.from_image()
        journal['link'] = os.readlink(self.console) if journal['made'] and self.console.is_symlink() else None
        save(self.dir / 'journal.json', journal)
        try:
            if journal['made']:
                self.whole_launcher()
            for unit in disable:  # while its file is still there
                run('systemctl', 'disable', '--now', unit)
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
            if i is None:
                self.state['files'].pop(name, None)
            else:
                self.state['files'][name] = {'sha': want, 'id': i}
        self.state['have'] = sorted(have)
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
        self.after([*journal['files']], enable=journal.get('disabled', ()), disable=journal['enabled'])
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
    def auto(self):
        """What happens with an update that was found: installed, only said, or nothing."""
        return self.prefs.get('auto') if self.prefs.get('auto') in AUTO else 'Notify Only'

    def set_auto(self, value):
        self.prefs['auto'] = value
        save(self.prefs_file, self.prefs)

    @property
    def preview(self):
        """Also updates that are still being tried."""
        return self.prefs.get('preview') is True

    def set_preview(self, on):
        self.prefs['preview'] = bool(on)
        save(self.prefs_file, self.prefs)

    @property
    def source(self):
        return ('--preview',) if self.preview else ()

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
    def list(self, new=True):
        return self.half.list(new, 'preview.json' if self.preview else 'index.json')

    def why_not(self, u):
        """Why an update cannot be installed here, or ''."""
        if u.get('engine', 1) > ENGINE:
            return 'Needs a newer updater'
        if u.get('image') and not self.half.included:
            return 'Only for OMNIX OS'
        if u.get('hardware') == 'bc250':
            try:
                board = self.half.at('/sys/class/dmi/id/board_name').read_text().strip()
            except OSError:
                board = ''
            if board != 'AMD BC-250':
                return 'Only for the BC-250'
        if u.get('preview') and not self.preview:
            return 'Preview'
        return 'Withdrawn' if u.get('withdrawn') else ''

    def able(self, u):
        return not self.why_not(u)

    def kept_out(self, key):
        return set(self.half.state.get(key, ()))

    def waiting(self, index=None):
        """What this console should have and does not. What was rolled back stays away, with everything built on it. One that
        failed is not tried again by itself, but comes along when a newer one needs it."""
        index = index or self.half.list(new=False)
        have, removed, failed = self.half.have(), self.kept_out('removed'), self.kept_out('failed')

        def wanted(u):
            return u['id'] not in failed and self.able(u) and not (built_on(index, [u['id']]) - have) & removed
        return [u for u in choose(index, self.tracks, have, wanted) if u['id'] != self.half.state.get('staged')]

    def held(self, index):
        """Updates that would be installed if nothing had been rolled back or had failed."""
        there = {u['id'] for u in self.waiting(index)}
        return [u for u in choose(index, self.tracks, self.half.have(), self.able) if u['id'] not in there and u['id'] != self.half.state.get('staged')]

    def can_go(self, index, number):
        """(updates that go together, why they cannot)."""
        have, dates = self.half.have(), {u['id']: u for u in index['updates']}
        ids = goes_with(index, number, have)
        first = {}
        for u in index['updates']:
            for name in u['files']:
                first.setdefault(name, u)
        if number not in self.half.state['have']:
            return ids, 'Part of the system image'
        if BASE in ids:
            return ids, 'The base of Omnix'
        if any(dates[i].get('image') for i in ids):
            return ids, 'A system image goes back in the boot menu'
        if any(u.get('was', {}).get(name) for name, u in first.items() if u['id'] in ids):
            return ids, 'It replaced files from before there were updates'
        return ids, ''

    def check(self):
        index = self.list()
        self.half.state['looked'] = int(time.time())
        self.half.note()
        return self.waiting(index)

    def status(self):
        index, half = self.half.list(new=False), self.half
        waiting, have = self.waiting(index), half.have()
        journal = load(half.dir / 'journal.json', {})
        dates, removed, failed = half.state.get('dates', {}), self.kept_out('removed'), self.kept_out('failed')
        waits, titles = {u['id'] for u in waiting}, {t[0]: t[1] for t in TRACKS}

        def short(u):
            i = u['id']
            state = ('Installed' if i in have else 'Restart to Finish' if i == half.state.get('staged') else self.why_not(u) or
                     ('Rolled Back' if i in removed else 'Did Not Start' if i in failed else 'Available'))
            return {**{k: u.get(k) for k in ('id', 'track', 'title', 'notes', 'date', 'size')}, 'kind': titles.get(u['track'], u['track']),
                    'modules': modules(u), 'words': words(u), 'live': live(u), 'preview': bool(u.get('preview')), 'state': state,
                    'needs': sorted(built_on(index, [i]) - have - {i}), 'at': dates.get(str(i), 0), 'waiting': i in waits,
                    'asked': u['track'] in self.tracks}
        installed = [short(u) for u in index['updates'] if u['id'] in have]
        for u in installed:
            ids, u['stays'] = self.can_go(index, u['id'])
            u['with'] = [i for i in ids if i != u['id']]
        installed.sort(key=lambda u: (u['at'], u['id']), reverse=True)
        newest = {}
        for u in index['updates']:
            if u['id'] in have:
                newest.update({m: u['id'] for m in modules(u)})
        return {'tracks': [{'name': k, 'title': t, 'on': k in self.tracks, 'about': about,
                            'waiting': sum(u['track'] == k for u in waiting)} for k, t, _, about in TRACKS],
                'waiting': [short(u) for u in waiting], 'by_itself': self.by_itself, 'auto': self.auto, 'preview': self.preview,
                'installed': installed, 'catalog': [short(u) for u in reversed(index['updates'])], 'held': len(self.held(index)),
                'version': version(max(have, default=0)),
                'modules': [(m, version(newest.get(m, BASE)) if have else '') for m in ('Launcher', 'Library', 'Emulation', 'Controllers', 'Graphics & Power', 'Security', 'Updater')],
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

    def rescue(self):
        """start asks this copy when the new launcher does not come up."""
        here = self.half.path('console/updates.py')
        if here.is_file():
            write(self.half.dir / 'rescue.py', here.read_bytes(), 0o755)

    def install(self, replace=False, only=None):
        """Returns the installed updates. The launcher must be started again afterwards, unless all of them are live().
        only: just these numbers and what they need, also from tracks that are off (the catalog)."""
        if self.playing():
            raise Problem('Close the game first')
        half = self.half
        with half.lock():
            half.recover()
            index = self.list()
            if only is None:
                chosen = self.waiting(index)
            else:
                by = {u['id']: u for u in index['updates']}
                if not set(only) <= set(by):
                    raise Problem('This update is no longer in the catalog')
                chosen = [by[i] for i in sorted(built_on(index, only) - half.have())]
                for u in chosen:
                    if why := self.why_not(u):
                        raise Problem(f"{u['title']}: {why}")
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
                self.helper('root-install', run_id, *(['--replace'] if replace else []), *self.source, *ids)
            if chosen:
                try:
                    self.rescue()
                    half.apply(index, chosen, run_id, replace)
                except Exception:
                    if deep:
                        self.helper('root-undo', run_id)
                    raise
                half.state['fresh'] = {'run': run_id, 'starts': 0}
                half.state['deep'] = deep
                half.state.pop('taken_back', None)
                self.marked([u['id'] for u in chosen], True)
                half.note()
            if image:
                self.helper('root-image', str(image[-1]['id']), *self.source)
                half.state['staged'] = image[-1]['id']
                half.note()
            return chosen + image

    def marked(self, ids, here):
        """Remember when these came, or that they were sent away."""
        state = self.half.state
        dates, removed = dict(state.get('dates', {})), self.kept_out('removed')
        for i in ids:
            dates.pop(str(i), None)
            if here:
                dates[str(i)] = int(time.time())
        state.update(dates=dates, removed=sorted(removed - set(ids) if here else removed | set(ids)), failed=sorted(self.kept_out('failed') - set(ids)))

    def rollback(self, number, replace=False):
        """Take out one update and everything built on it. Returns them, newest first."""
        if self.playing():
            raise Problem('Close the game first')
        half = self.half
        with half.lock():
            half.recover()
            index = self.list()
            by = {u['id']: u for u in index['updates']}
            if number not in by or number not in half.have():
                raise Problem('This update is not installed')
            ids, why = self.can_go(index, number)
            if why:
                raise Problem(f'This update stays: {why}')
            gone = [by[i] for i in ids]
            hand = half.by_hand(index, half.without(index, ids))
            if hand and not replace:
                raise ByHand(hand)
            run_id = str(time.time_ns())
            deep = any(PLACES[n.partition('/')[0]][0] == ROOT for u in gone for n in u['files']) or any(u.get('enable') for u in gone)
            if deep:
                self.helper('root-rollback', run_id, *(['--replace'] if replace else []), *self.source, *map(str, ids))
            try:
                self.rescue()
                half.remove(index, ids, run_id, replace)
            except Exception:
                if deep:
                    self.helper('root-undo', run_id)
                raise
            half.state['fresh'] = {'run': run_id, 'starts': 0}
            half.state['deep'] = deep
            half.state.pop('taken_back', None)
            self.marked(ids, False)
            half.note()
            if 'ENGINE' not in (half.path('console/updates.py').read_text() if half.path('console/updates.py').is_file() else 'ENGINE'):
                self.set_by_itself(False)  # that older updater knows nothing of updates that were sent away
            return gone

    def undo(self, failed=False):
        if self.playing():
            raise Problem('Close the game first')
        with self.half.lock():
            return self.take_back(failed)

    def take_back(self, failed=False):
        journal = load(self.half.dir / 'journal.json', None)
        if not journal:
            raise Problem('There is nothing to go back to')
        deep, had = self.half.state.get('deep', False), set(self.half.state['have'])
        self.half.back()
        if failed:  # not tried again until somebody asks for it
            self.half.state['failed'] = sorted(self.kept_out('failed') | (had - set(self.half.state['have'])))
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
                self.take_back(failed=True)
            except Problem as e:
                print(e, file=sys.stderr)
            self.half.state['taken_back'] = 'Last update rolled back: it did not start'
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
        index = half.list(name='preview.json' if getattr(args, 'preview', False) else 'index.json')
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
        if args.cmd == 'root-rollback':
            if BASE in args.ids or any(set(args.ids) & set(u['needs']) for u in index['updates'] if u['id'] in half.have() - set(args.ids)):
                raise Problem('Other updates are built on this one')
            half.remove(index, args.ids, args.run, args.replace)
            return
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
    x = sub.add_parser('install')
    x.add_argument('--replace', action='store_true', help='also replace files that were changed by hand')
    x.add_argument('ids', type=int, nargs='*')
    x = sub.add_parser('rollback')
    x.add_argument('--replace', action='store_true')
    x.add_argument('id', type=int)
    for name in ('root-install', 'root-rollback'):
        x = sub.add_parser(name)
        x.add_argument('run')
        x.add_argument('--replace', action='store_true')
        x.add_argument('--preview', action='store_true')
        x.add_argument('ids', type=int, nargs='+')
    sub.add_parser('root-undo').add_argument('run')
    x = sub.add_parser('root-image')
    x.add_argument('id', type=int)
    x.add_argument('--preview', action='store_true')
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
        elif args.cmd == 'rollback':
            print('\n'.join(f"Rolled back {x['title']}" for x in u.rollback(args.id, args.replace)) + '\nRestart Omnix')
        elif args.cmd == 'install':
            done = u.install(args.replace, args.ids or None)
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
