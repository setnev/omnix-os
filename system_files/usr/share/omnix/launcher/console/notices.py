"""Linux's own pop-up notifications (KDE's): kept off the screen, unless they are wanted.

KDE's Do Not Disturb without an end. It lets urgent ones and some programs through by itself, so those are told too.
KDE still lists them all under its bell. This holds when Omnix is not running as well."""
from pathlib import Path

NAME = 'plasmanotifyrc'
QUIET = ((('DoNotDisturb',), 'Until', '2099,1,1,0,0,0'),
         (('Notifications',), 'CriticalInDndMode', 'false'),
         (('Applications', 'org.kde.powerdevil'), 'ShowPopupsInDndMode', 'false'),
         (('Applications', 'org.kde.spectacle'), 'ShowPopupsInDndMode', 'false'))


def read(path=None):
    """{(groups, key): value} of the person's own file."""
    out, group = {}, ()
    try:
        lines = (path or Path.home()/'.config'/NAME).read_text().splitlines()
    except OSError:
        return out
    for line in map(str.strip, lines):
        if line.startswith('[') and line.endswith(']'):
            group = tuple(line[1:-1].split(']['))
        elif '=' in line and not line.startswith('#'):
            key, value = line.split('=', 1)
            out[group, key] = value
    return out


def changes(shown, now):
    """The commands that are still needed. Shown again: only what was written here is taken out."""
    out = []
    for groups, key, value in QUIET:
        has = now.get((groups, key))
        if (has == value) != shown:
            continue
        where = [part for group in groups for part in ('--group', group)]
        out.append(['kwriteconfig6', '--notify', '--file', NAME, *where, '--key', key, *(['--delete'] if shown else [value])])
    return out


def apply(shown, run):
    for command in changes(shown, read()):
        code, out = run(command)
        if code:
            raise RuntimeError(out or 'KDE did not take the change')
