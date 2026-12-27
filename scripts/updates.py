#!/usr/bin/env python3
"""Make and check the updates that consoles install. See docs/UPDATES.md.

scripts/updates.py changed                       what differs from the newest published update
scripts/updates.py new TRACK "Title" [-n "What it does"]... [-f FILE]... [--needs ID]... [--hardware bc250] [--enable UNIT]...
scripts/updates.py check                         the files, the order, and every choice of tracks
scripts/updates.py build FOLDER                  what the workflow signs and publishes (from the git history)"""
import argparse
import ast
import builtins
import datetime
import hashlib
import importlib.util
import itertools
import json
import subprocess
import sys
import time
from pathlib import Path

TOP = Path(__file__).resolve().parent.parent
SHARE = 'system_files/usr/share/omnix/launcher/'
LIB = 'system_files/usr/libexec/omnix/'
spec = importlib.util.spec_from_file_location('omnix_updates', TOP / SHARE / 'console/updates.py')
updates = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True
spec.loader.exec_module(updates)
TRACKS = {t[0] for t in updates.TRACKS}
# Files outside the launcher that updates can bring: name in the list -> file here
PARTS = {'root-libexec/omnix-update': SHARE + 'console/updates.py', 'root-libexec/omnix-drives': LIB + 'omnix-drives',
         'root-libexec/omnix-bluetooth-wake': LIB + 'omnix-bluetooth-wake',
         'root-units/omnix-bluetooth-wake.service': 'system_files/usr/lib/systemd/system/omnix-bluetooth-wake.service',
         'root-udev/80-bc250-input-wake.rules': 'system_files/usr/lib/omnix/profiles/bc250/80-bc250-input-wake.rules',
         'root-udev/70-omnix-switch.rules': 'system_files/usr/lib/udev/rules.d/70-omnix-switch.rules',
         'user-libexec/omnix-controller-reconnect': LIB + 'omnix-controller-reconnect',
         'user-units/omnix-controller-reconnect.service': 'system_files/usr/lib/systemd/user/omnix-controller-reconnect.service'}


class Bad(Exception):
    pass


def git(*args):
    p = subprocess.run(['git', '-C', str(TOP), *args], capture_output=True)
    if p.returncode:
        raise Bad(f"git {' '.join(args)}: {p.stderr.decode().strip()}")
    return p.stdout


def source(name):
    return PARTS.get(name) or SHARE + name


def ready(name, data):
    """As it lies on a console: programs from updates are not in /usr/libexec, which belongs to the image."""
    if name.startswith('root-units/'):
        return data.replace(b'/usr/libexec/omnix/', b'/usr/local/libexec/omnix/')
    if name.startswith('user-units/'):
        return data.replace(b'/usr/libexec/omnix/', b'%h/.local/libexec/omnix/')
    return data


def sha(data):
    return hashlib.sha256(data).hexdigest()


def now():
    """{name: checksum} of every file in this working tree that updates can bring."""
    out = {}
    for folder, only in (('console', None), ('emulators', ('launch',)), ('library-bin', None)):
        for f in sorted((TOP / SHARE / folder).iterdir()):
            if f.is_file() and (only is None or f.name in only):
                out[f'{folder}/{f.name}'] = sha(f.read_bytes())
    for name, path in PARTS.items():
        out[name] = sha(ready(name, (TOP / path).read_bytes()))
    return out


def files():
    return sorted((TOP / 'updates').glob('[0-9]*.json'))


def listed():
    out = []
    for i, f in enumerate(files(), 1):
        u = json.loads(f.read_text())
        if u.get('id') != i or not f.name.startswith(f'{i:04d}-'):
            raise Bad(f'{f.name}: updates are numbered without gaps, this should be {i}')
        if u['track'] not in TRACKS:
            raise Bad(f"{f.name}: there is no track {u['track']}")
        if not (u['title'] and u['notes'] and u['date']):
            raise Bad(f'{f.name}: title, notes and date are needed')
        before = {name: old['id'] for old in out for name in old['files']}
        missing = {before[n] for n in u['files'] if n in before} - set(u['needs'])
        if missing:
            raise Bad(f'{f.name}: it changes files of update {sorted(missing)} and must need them')
        out.append(u)
    updates.check_list({'format': updates.FORMAT, 'serial': 1, 'updates': out})
    return out


def newest(us):
    return {name: want for u in us for name, want in u['files'].items()}


def changed(us):
    old, new = newest(us), now()
    return {n: new.get(n) for n in sorted(old.keys() | new.keys()) if old.get(n) != new.get(n)}


def closed(us, tracks):
    return frozenset(u['id'] for u in updates.choose({'updates': us}, tracks, set()))


def names_in(tree):
    """What a module offers at its top level, or None if that cannot be told."""
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and any(a.name == '*' for a in node.names):
            return None
    def take(body):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
                out.add(node.name)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                out.update((a.asname or a.name).partition('.')[0] for a in node.names)
            elif isinstance(node, (ast.If, ast.Try, ast.With, ast.For, ast.While)):
                for part in ('body', 'orelse', 'finalbody'):
                    take(getattr(node, part, []))
                for h in getattr(node, 'handlers', []):
                    take(h.body)
            for x in ast.walk(node) if not isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)) else ():
                if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store):
                    out.add(x.id)
    take(tree.body)
    for node in ast.walk(tree):  # "global x" in a function
        if isinstance(node, ast.Global):
            out.update(node.names)
    return out


def undefined(tree):
    """Names that are used but that nothing in the file makes: a forgotten import, a typing error."""
    made, used = {*dir(builtins), '__file__', '__path__', '__class__'}, set()
    for x in ast.walk(tree):
        if isinstance(x, ast.Name):
            (used if isinstance(x.ctx, ast.Load) else made).add(x.id)
        elif isinstance(x, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
            made.add(x.name)
        elif isinstance(x, ast.arg):
            made.add(x.arg)
        elif isinstance(x, (ast.Import, ast.ImportFrom)):
            made.update((a.asname or a.name).partition('.')[0] for a in x.names)
        elif isinstance(x, ast.ExceptHandler) and x.name:
            made.add(x.name)
        elif isinstance(x, (ast.MatchAs, ast.MatchStar)) and x.name:
            made.add(x.name)
        elif isinstance(x, ast.MatchMapping) and x.rest:
            made.add(x.rest)
    return used - made


def fits_together(modules):
    """modules: {'name': source}. Whatever one launcher file takes from another must be there."""
    trees = {n: ast.parse(text, n) for n, text in modules.items()}
    offers, bad = {n: names_in(t) for n, t in trees.items()}, []
    for name, tree in trees.items():
        if offers[name] is not None:
            bad += [f'{name} uses {x}, which nothing defines' for x in undefined(tree)]
        called = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                called.update({(a.asname or a.name): a.name for a in node.names if a.name in trees})
            elif isinstance(node, ast.ImportFrom) and node.module in trees and offers[node.module] is not None:
                bad += [f'{name} wants {node.module}.{a.name}' for a in node.names if a.name not in offers[node.module] and a.name not in trees]
        own = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} | {
            a.arg for a in ast.walk(tree) if isinstance(a, ast.arg)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in called and node.value.id not in own:
                there = offers[called[node.value.id]]
                if there is not None and node.attr not in there and not node.attr.startswith('__'):
                    bad.append(f'{name} wants {called[node.value.id]}.{node.attr}')
    return sorted(set(bad))


def contents(us):
    """{checksum: bytes}, each file as it was in the commit that brought its update (or here, before that commit)."""
    out, tree = {}, {}
    for u, f in zip(us, files()):
        commit = git('log', '--diff-filter=A', '--format=%H', '--', str(f.relative_to(TOP))).decode().split()
        for name, want in u['files'].items():
            if want is None or want in out:
                continue
            path = source(name)
            data = git('show', f'{commit[-1]}:{path}') if commit else (TOP / path).read_bytes()
            data = ready(name, data)
            if sha(data) != want:
                raise Bad(f"{f.name}: {name} is not the file in {commit[-1][:7] if commit else 'this folder'}. Commit an update together with its files")
            out[want] = data
    return out


def check():
    us = listed()
    if not us:
        raise Bad('There is no update yet')
    left = changed(us)
    have = contents(us)
    seen = {}
    for n in range(len(TRACKS) + 1):
        for some in itertools.combinations(sorted(TRACKS), n):
            seen.setdefault(closed(us, set(some)), some)
    for ids, some in seen.items():
        tree = newest([u for u in us if u['id'] in ids])
        modules = {n[8:-3]: have[w].decode() for n, w in tree.items() if n.startswith('console/') and n.endswith('.py') and w}
        bad = fits_together(modules)
        if bad:
            raise Bad(f"With only {', '.join(some)}: " + '; '.join(bad[:5]) + '. Add the update that brings it with --needs')
    print(f'{len(us)} updates, {len(have)} files; all {2 ** len(TRACKS)} choices of tracks fit together ({len(seen)} different results)')
    if left:
        print('Not in any update yet: ' + ', '.join(left))
    return us, have


def new(args):
    us, left = listed(), None
    left = changed(us)
    if args.file:
        unknown = [f for f in args.file if f not in left]
        if unknown:
            raise Bad('Not changed: ' + ', '.join(unknown))
        left = {f: left[f] for f in args.file}
    if not left and not args.image:
        raise Bad('Nothing changed since the newest update')
    i, last = len(us) + 1, {name: u['id'] for u in us for name in u['files']}
    needs = sorted({last[f] for f in left if f in last} | set(args.needs) | ({1} if us else set()))
    u = {'id': i, 'track': args.track, 'title': args.title, 'notes': args.note or [args.title], 'date': datetime.date.today().isoformat(),
         'needs': needs, 'files': left}
    stops = [f for f in left if not updates.can_be_live(f)]
    u['live'] = not (args.restart or stops or args.image or args.enable)
    for key in ('hardware', 'enable', 'image'):
        if getattr(args, key):
            u[key] = getattr(args, key)
    slug = ''.join(c if c.isalnum() else '-' for c in args.title.lower()).strip('-')
    while '--' in slug:
        slug = slug.replace('--', '-')
    to = TOP / 'updates' / f'{i:04d}-{slug[:40].strip("-")}.json'
    to.write_text(json.dumps(u, indent=1, ensure_ascii=False) + '\n')
    try:
        check()
    except (Bad, updates.Problem):
        to.unlink()
        raise
    print(f'{to.relative_to(TOP)}: {len(left)} files, needs {needs or "nothing"}. Commit it together with its files.')
    print('Consoles take it over while Omnix is shown, and only say so afterwards.' if u['live'] else
          'Omnix restarts behind the page "Updating"' + (': ' + ', '.join(stops) if stops else '') + '.')


def build(folder):
    us, have = check()
    (folder / 'files').mkdir(parents=True)
    for name, data in have.items():
        (folder / 'files' / name).write_bytes(data)
    (folder / 'list.json').write_text(json.dumps({'format': updates.FORMAT, 'serial': int(time.time()), 'updates': us}, ensure_ascii=False, sort_keys=True))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('changed')
    sub.add_parser('check')
    sub.add_parser('build').add_argument('folder', type=Path)
    x = sub.add_parser('new')
    x.add_argument('track', choices=sorted(TRACKS))
    x.add_argument('title')
    x.add_argument('-n', '--note', action='append')
    x.add_argument('-f', '--file', action='append')
    x.add_argument('--needs', type=int, action='append', default=[])
    x.add_argument('--hardware', choices=['bc250'])
    x.add_argument('--enable', action='append')
    x.add_argument('--restart', action='store_true', help='needs a restart of the launcher although its files alone would not')
    x.add_argument('--image', help='digest of a published image: sha256:...')
    args = ap.parse_args()
    try:
        if args.cmd == 'changed':
            print('\n'.join(changed(listed())) or 'Nothing')
        elif args.cmd == 'check':
            check()
        elif args.cmd == 'build':
            build(args.folder)
        else:
            new(args)
    except (Bad, updates.Problem, KeyError) as e:
        sys.exit(f'{type(e).__name__}: {e}')


if __name__ == '__main__':
    main()
