"""The updater with a made-up console: no network, no root, nothing outside a temporary folder."""
import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

TOP = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, TOP / path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


U = module('omnix_updates_test', 'system_files/usr/share/omnix/launcher/console/updates.py')
sha = lambda b: hashlib.sha256(b).hexdigest()


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.home = Path(tmp.name) / 'root', Path(tmp.name) / 'home'
        self.root.mkdir()
        self.home.mkdir()
        self.web, self.us, self.serial, self.ran, self.genuine, self.fail = {}, [], 1, [], True, None
        self.is_playing = False
        old = U.run
        U.run = self.run_command
        self.addCleanup(lambda: setattr(U, 'run', old))
        self.board('AMD BC-250')

    def run_command(self, *argv, **_):
        self.ran.append(argv)
        return (1, 'refused') if self.fail and self.fail in ' '.join(argv) else (0, 'disabled' if 'is-enabled' in argv else '')

    def board(self, name):
        f = self.root / 'sys/class/dmi/id/board_name'
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(name + '\n')

    def image(self, upto, **files):
        c = self.root / 'usr/share/omnix/launcher/console'
        c.mkdir(parents=True, exist_ok=True)
        for f in c.iterdir():
            f.unlink()
        for name, text in {'start': 'image', **files}.items():
            (c / name.replace('_py', '.py')).write_text(text)
        (self.root / 'usr/share/omnix/release.json').write_text(json.dumps({'updates': upto}))

    def update(self, track, files, needs=(), **more):
        for text in files.values():
            if text is not None:
                self.web['files/' + sha(text.encode())] = text.encode()
        self.us.append({'id': len(self.us) + 1, 'track': track, 'title': f'{track} {len(self.us) + 1}', 'notes': ['x'], 'date': '2026-12-26',
                        'needs': list(needs), 'files': {n: t if t is None else sha(t.encode()) for n, t in files.items()}, **more})
        self.serial += 1

    def fetch(self, address):
        name = address.removeprefix(U.URL)
        if name in ('index.json', 'preview.json'):
            us = [u for u in self.us if name == 'preview.json' or not u.get('preview')]
            return json.dumps({'index': json.dumps({'format': 1, 'serial': self.serial, 'updates': us}), 'signature': {}}).encode()
        if name not in self.web:
            raise U.Problem('gone')
        return self.web[name]

    def half(self, who):
        return U.Half(who, self.home, self.root, self.fetch, lambda text, b: self.genuine)

    def helper(self, *args):
        class A:
            cmd, run, replace, preview = args[0], args[1] if len(args) > 1 else '', '--replace' in args, '--preview' in args
            ids = [int(a) for a in args[2:] if not a.startswith('--')]
            id = int(args[1]) if args[0] == 'root-image' else 0
        U.as_root(A, self.half(U.ROOT))

    def console(self):
        return U.Updates(self.home, self.root, self.fetch, lambda text, b: self.genuine, self.helper, lambda: self.is_playing)

    def read(self, name):
        return (self.home / '.local/share/omnix-console' / name).read_text()

    def etc(self, name):
        return self.root / 'etc' / name

    def three(self):
        self.update('patches', {'console/start': 's1', 'console/a.py': 'a1', 'console/b.py': 'b1'})
        self.update('features', {'console/a.py': 'a2'}, [1])
        self.update('controllers', {'console/b.py': 'b3', 'root-udev/80-bc250-x.rules': 'rule', 'root-units/omnix-x.service': 'unit'}, [1],
                    enable=['omnix-x.service'], hardware='bc250')


class Tracks(Case):
    def test_only_what_was_chosen(self):
        self.three()
        c = self.console()
        c.set_track('features', False)
        self.assertEqual([u['id'] for u in c.check()], [1, 3])
        c.install()
        self.assertEqual((self.read('a.py'), self.read('b.py')), ('a1', 'b3'))
        self.assertEqual(self.etc('udev/rules.d/80-bc250-x.rules').read_text(), 'rule')
        self.assertIn(('systemctl', 'enable', 'omnix-x.service'), self.ran)
        self.assertEqual(self.console().check(), [])
        self.console().set_track('features', True)
        self.console().install()
        self.assertEqual((self.read('a.py'), self.read('b.py')), ('a2', 'b3'))

    def test_what_it_is_built_on_comes_along(self):
        self.three()
        self.update('security', {'console/a.py': 'a4'}, [2])
        c = self.console()
        for t in U.TRACKS:
            c.set_track(t[0], t[0] == 'security')
        self.assertEqual([(w['id'], w['asked']) for w in (c.check(), c.status())[1]['waiting']], [(1, False), (2, False), (4, True)])
        c.install()
        self.assertEqual((self.read('a.py'), self.read('b.py')), ('a4', 'b1'))

    def test_an_older_change_never_goes_over_a_newer_one(self):
        self.update('patches', {'console/start': 's', 'console/a.py': 'a1'})
        self.update('features', {'console/a.py': 'a2'}, [1])
        self.update('patches', {'console/a.py': 'a3'}, [2])
        self.console().install()
        self.update('controllers', {'console/c.py': 'c'}, [1])
        self.console().install()
        self.assertEqual(self.read('a.py'), 'a3')

    def test_experimental_is_off_and_other_boards_get_no_hardware_parts(self):
        self.three()
        self.update('experimental', {'console/z.py': 'z'}, [1])
        self.board('Other')
        self.assertEqual([u['id'] for u in self.console().check()], [1, 2])

    def test_withdrawn(self):
        self.three()
        self.us[1]['withdrawn'] = True
        self.assertEqual([u['id'] for u in self.console().check()], [1, 3])


class Trust(Case):
    def refuse(self, words):
        with self.assertRaisesRegex(U.Problem, words):
            self.console().install()
        self.assertFalse((self.home / '.local/share/omnix-console').exists())
        self.assertFalse(self.etc('udev').exists())

    def test_not_signed(self):
        self.three()
        self.genuine = False
        self.refuse('not signed')

    def test_an_older_list(self):
        self.three()
        self.console().check()
        self.serial = 1
        self.refuse('older list')

    def test_a_file_that_was_exchanged(self):
        self.three()
        self.web['files/' + sha(b'a2')] = b'evil'
        with self.assertRaisesRegex(U.Problem, 'did not arrive'):
            self.console().install()
        self.assertFalse((self.home / '.local/share/omnix-console').exists())
        self.assertFalse(self.etc('udev/rules.d/80-bc250-x.rules').exists())  # root's half was taken back too

    def test_places_that_are_not_ours(self):
        for name in ('root-units/sshd.service', 'console/../x', 'root-udev/99-other.rules', 'etc/passwd', 'console/a/b', '/etc/x', 'console/.hidden'):
            self.us, self.web = [], {}
            self.update('patches', {name: 'x'})
            self.refuse('may not touch')
        self.us = []
        self.update('patches', {'console/start': 'x'}, enable=['sshd.service'])
        self.refuse('not ours')

    def test_root_checks_for_itself(self):
        self.three()
        self.genuine = False
        with self.assertRaisesRegex(U.Problem, 'not signed'):
            self.helper('root-install', '1', '3')
        self.genuine = True
        with self.assertRaisesRegex(U.Problem, 'Unknown'):
            self.helper('root-install', '1', '9')

    def test_a_newer_format(self):
        with self.assertRaisesRegex(U.Problem, 'newer Omnix'):
            U.check_list({'format': 2, 'serial': 1, 'updates': []})

    def test_only_secure_addresses(self):
        with self.assertRaises(U.Problem):
            U.download('http://example.org/')


class Safe(Case):
    def test_undo_brings_everything_back(self):
        self.update('patches', {'console/start': 's1', 'console/a.py': 'a1', 'root-udev/80-bc250-x.rules': 'old'})
        self.console().install()
        self.update('controllers', {'console/a.py': None, 'console/n.py': 'new', 'root-udev/80-bc250-x.rules': 'rule'}, [1], enable=['omnix-x.service'])
        self.console().install()
        self.assertFalse((self.home / '.local/share/omnix-console/a.py').exists())
        self.assertEqual(self.console().status()['undo'], 1)
        self.console().undo()
        self.assertEqual(self.read('a.py'), 'a1')
        self.assertFalse((self.home / '.local/share/omnix-console/n.py').exists())
        self.assertEqual(self.etc('udev/rules.d/80-bc250-x.rules').read_text(), 'old')
        self.assertIn(('systemctl', 'disable', 'omnix-x.service'), self.ran)
        self.assertEqual([u['id'] for u in self.console().check()], [2])
        with self.assertRaisesRegex(U.Problem, 'nothing to go back'):
            self.console().undo()

    def test_undo_without_a_system_part_leaves_root_alone(self):
        self.update('patches', {'console/start': 's1', 'root-udev/80-bc250-x.rules': 'rule'})
        self.console().install()
        self.update('patches', {'console/a.py': 'a'}, [1])
        self.console().install()
        self.console().undo()
        self.assertTrue(self.etc('udev/rules.d/80-bc250-x.rules').exists())

    def test_changed_by_hand(self):
        self.three()
        mine = self.home / '.local/share/omnix-console/a.py'
        mine.parent.mkdir(parents=True)
        mine.write_text('mine')
        with self.assertRaises(U.ByHand):
            self.console().install()
        self.assertEqual(mine.read_text(), 'mine')
        self.assertFalse(self.etc('udev').exists())
        self.console().install(replace=True)
        self.assertEqual(mine.read_text(), 'a2')
        self.console().undo()
        self.assertEqual(mine.read_text(), 'mine')

    def test_a_version_from_before_updates_is_not_by_hand(self):
        self.update('patches', {'console/a.py': 'a1'}, was={'console/a.py': [sha(b'before')]})
        mine = self.home / '.local/share/omnix-console/a.py'
        mine.parent.mkdir(parents=True)
        mine.write_text('before')
        self.console().install()
        self.assertEqual(mine.read_text(), 'a1')

    def test_power_cut(self):
        self.update('patches', {'console/start': 's1', 'console/a.py': 'a1', 'console/b.py': 'b1'})
        self.console().install()
        self.update('patches', {'console/a.py': 'a2', 'console/b.py': 'b2'}, [1])
        real, n = U.write, []

        def cut(path, data, mode=0o644):
            if path.name == 'b.py':
                raise KeyboardInterrupt  # nothing after this line runs, as if the power went
            real(path, data, mode)
        U.write = cut
        try:
            with self.assertRaises(KeyboardInterrupt):
                self.console().install()
        finally:
            U.write = real
        self.assertEqual(self.read('a.py'), 'a2')
        self.console().starting()
        self.assertEqual((self.read('a.py'), self.read('b.py')), ('a1', 'b1'))
        self.assertEqual([u['id'] for u in self.console().check()], [2])

    def test_a_service_that_cannot_be_enabled(self):
        self.three()
        self.fail = 'enable omnix-x'
        with self.assertRaisesRegex(U.Problem, 'put back'):
            self.console().install()
        self.assertFalse(self.etc('systemd/system/omnix-x.service').exists())
        self.assertFalse((self.home / '.local/share/omnix-console').exists())

    def test_not_during_a_game(self):
        self.three()
        self.is_playing = True
        with self.assertRaisesRegex(U.Problem, 'Close the game'):
            self.console().install()

    def test_a_launcher_that_does_not_come_up(self):
        self.update('patches', {'console/start': 's1', 'console/a.py': 'a1'})
        self.console().install()
        self.console().good()
        self.update('patches', {'console/a.py': 'broken'}, [1])
        self.console().install()
        for _ in range(U.TRIES):
            self.assertFalse(self.console().starting())
        self.assertEqual(self.read('a.py'), 'broken')
        self.assertTrue(self.console().starting())
        self.assertEqual(self.read('a.py'), 'a1')
        self.assertIn('rolled back', self.console().status()['taken_back'])

    def test_one_that_does(self):
        self.update('patches', {'console/start': 's1'})
        self.console().install()
        for _ in range(9):
            self.console().starting()
            self.console().good()
        self.assertEqual(self.read('start'), 's1')


class Engine(Case):
    def all_three(self):
        self.three()
        u = self.console()
        u.install()
        return u

    def ids(self, us):
        return [u['id'] for u in us]

    def test_one_goes_and_the_others_stay(self):
        u = self.all_three()
        self.assertEqual(self.ids(u.rollback(2)), [2])
        self.assertEqual((self.read('a.py'), self.read('b.py')), ('a1', 'b3'))
        self.assertEqual(u.half.have(), {1, 3})
        self.assertEqual(self.ids(self.console().check()), [], 'it stays away')
        s = self.console().status()
        self.assertEqual((s['held'], [c['state'] for c in s['catalog']]), (1, ['Installed', 'Rolled Back', 'Installed']))
        self.console().install(only=[2])
        self.assertEqual((self.read('a.py'), self.console().status()['held']), ('a2', 0))

    def test_what_is_built_on_it_goes_too(self):
        self.all_three()
        self.update('features', {'console/a.py': 'a4', 'console/new.py': 'n'}, [1, 2])
        self.console().install()
        s = {x['id']: x for x in self.console().status()['installed']}
        self.assertEqual((s[2]['with'], s[4]['with'], s[1]['stays']), ([4], [], 'The base of Omnix'))
        self.assertEqual(self.ids(self.console().rollback(2)), [4, 2])
        self.assertEqual(self.read('a.py'), 'a1')
        self.assertFalse((self.home / '.local/share/omnix-console/new.py').exists())
        self.update('patches', {'console/a.py': 'a5'}, [1, 2, 4])
        self.assertEqual(self.console().check(), [], 'one that is built on it would bring it back')
        self.assertEqual(self.console().status()['held'], 3)

    def test_the_system_part_goes_back(self):
        u = self.all_three()
        self.assertTrue(self.etc('udev/rules.d/80-bc250-x.rules').exists())
        self.ran.clear()
        u.rollback(3)
        self.assertFalse(self.etc('udev/rules.d/80-bc250-x.rules').exists() or self.etc('systemd/system/omnix-x.service').exists())
        self.assertIn(('systemctl', 'disable', '--now', 'omnix-x.service'), self.ran)
        self.assertEqual((self.read('b.py'), self.half(U.ROOT).have()), ('b1', {1, 2}))

    def test_a_failure_puts_both_parts_back(self):
        u = self.all_three()
        real, U.Half.without = U.Half.without, None
        def broken(half, index, ids):
            out = real(half, index, ids)
            if half.who == U.USER:
                out['console/b.py'] = ('f' * 64, 1)
            return out
        U.Half.without = broken
        self.addCleanup(setattr, U.Half, 'without', real)
        with self.assertRaises(U.Problem):
            u.rollback(3)
        self.assertTrue(self.etc('udev/rules.d/80-bc250-x.rules').exists())
        self.assertEqual((self.read('b.py'), self.console().half.have(), self.half(U.ROOT).have()), ('b3', {1, 2, 3}, {1, 2, 3}))

    def test_the_base_stays_and_so_does_what_was_there_before(self):
        self.all_three()
        with self.assertRaises(U.Problem):
            self.console().rollback(1)
        self.us[1]['was'] = {'console/late.py': ['e' * 64]}
        self.us[1]['files']['console/late.py'] = self.us[1]['files']['console/a.py']
        self.serial += 1
        with self.assertRaisesRegex(U.Problem, 'before there were updates'):
            self.console().rollback(2)

    def test_not_during_a_game_and_not_over_my_change(self):
        u = self.all_three()
        self.is_playing = True
        with self.assertRaises(U.Problem):
            u.rollback(2)
        self.is_playing = False
        (self.home / '.local/share/omnix-console/a.py').write_text('mine')
        with self.assertRaises(U.ByHand):
            u.rollback(2)
        self.assertEqual(self.read('a.py'), 'mine')
        u.rollback(2, replace=True)
        self.assertEqual(self.read('a.py'), 'a1')

    def test_a_rollback_that_does_not_start_is_undone(self):
        self.all_three().rollback(2)
        for _ in range(U.TRIES + 1):
            back = self.console().starting()
        self.assertTrue(back)
        self.assertEqual((self.read('a.py'), self.console().half.have()), ('a2', {1, 2, 3}))

    def test_one_that_failed_waits_for_a_newer_one(self):
        self.three()
        u = self.console()
        u.set_track('controllers', False)
        u.install(only=[1])
        u.install()
        u.undo(failed=True)
        self.assertEqual((self.ids(self.console().waiting()), self.console().status()['held']), ([], 1))
        self.update('patches', {'console/a.py': 'a4'}, [1, 2])
        self.assertEqual(self.ids(self.console().check()), [2, 4])

    def test_the_catalog_brings_what_it_needs_from_any_track(self):
        self.three()
        self.update('experimental', {'console/x.py': 'x'}, [2])
        u = self.console()
        self.assertEqual(self.ids(u.install(only=[4])), [1, 2, 4])
        self.board('Other')
        with self.assertRaisesRegex(U.Problem, 'Only for the BC-250'):
            self.console().install(only=[3])
        with self.assertRaises(U.Problem):
            self.console().install(only=[9])

    def test_previews_only_on_the_preview_channel(self):
        self.three()
        self.update('features', {'console/p.py': 'p', 'root-libexec/omnix-p': 'r'}, [1], preview=True)
        self.assertEqual(self.ids(self.console().check()), [1, 2, 3])
        u = self.console()
        u.set_preview(True)
        self.assertEqual(self.ids(u.check()), [1, 2, 3, 4])
        u.install()
        self.assertEqual(self.read('p.py'), 'p')
        u.set_preview(False)
        self.console().check()
        self.assertEqual(self.console().status()['waiting'], [])

    def test_an_update_for_a_newer_updater(self):
        self.three()
        self.update('features', {'console/q.py': 'q'}, [1], engine=U.ENGINE + 1)
        self.assertNotIn(4, self.ids(self.console().check()))
        self.assertEqual(self.console().status()['catalog'][0]['state'], 'Needs a newer updater')

    def test_dates_modules_and_versions(self):
        self.all_three()
        s = self.console().status()
        self.assertTrue(all(x['at'] for x in s['installed']))
        self.assertEqual((s['version'], dict(s['modules'])['Controllers'], dict(s['modules'])['Security']), ('1.3', '1.3', '1.1'))
        self.assertEqual(U.words({'track': 'patches', 'notes': ['a']}), {'patch': ['a']})
        self.assertEqual(U.words({'track': 'patches', 'notes': ['a'], 'feature': ['b']}), {'feature': ['b']})

    def test_on_the_image_the_older_file_comes_from_there(self):
        self.image(1, a_py='a1')
        self.three()
        self.web.pop('files/' + sha(b'a1'))
        u = self.console()
        u.install()
        self.assertEqual(self.read('a.py'), 'a2')
        self.assertEqual(self.console().status()['installed'][-1]['stays'], 'Part of the system image')
        u.rollback(2)
        self.assertEqual(self.read('a.py'), 'a1')


class Image(Case):
    def setUp(self):
        super().setUp()
        self.update('patches', {'console/start': 'image', 'console/a.py': 'a1'})
        self.image(1, a_py='a1')
        self.link = self.home / '.local/share/omnix-console'
        self.link.parent.mkdir(parents=True)
        self.link.symlink_to(self.root / 'usr/share/omnix/launcher/console')

    def test_the_first_update_makes_a_copy_and_undo_the_link_again(self):
        self.assertEqual(self.console().check(), [])
        self.update('features', {'console/b.py': 'b2'}, [1])
        self.console().install()
        self.assertFalse(self.link.is_symlink())
        self.assertEqual((self.read('a.py'), self.read('b.py')), ('a1', 'b2'))
        self.assertFalse((self.root / 'usr/share/omnix/launcher/console/b.py').exists())
        self.console().undo()
        self.assertTrue(self.link.is_symlink())

    def test_the_image_catches_up(self):
        self.update('features', {'console/b.py': 'b2', 'root-units/omnix-x.service': 'u'}, [1])
        self.console().install()
        self.image(2, a_py='a1', b_py='b2')
        self.console().starting()
        self.assertTrue(self.link.is_symlink())
        self.assertFalse(self.etc('systemd/system/omnix-x.service').exists())
        self.assertEqual(self.console().check(), [])

    def test_the_image_catches_up_with_a_part(self):
        self.update('features', {'console/b.py': 'b2'}, [1])
        self.update('experimental', {'console/z.py': 'z'}, [1])
        self.console().set_track('experimental', True)
        self.console().install()
        self.image(2, a_py='a1', b_py='b2', new_py='only in the image')
        self.console().starting()
        self.assertFalse(self.link.is_symlink())
        self.assertEqual((self.read('z.py'), self.read('new.py')), ('z', 'only in the image'))

    def test_a_new_image(self):
        self.update('system', {}, [1], image='sha256:' + 'a' * 64)
        self.assertEqual([u['id'] for u in self.console().check()], [2])
        self.console().install()
        self.assertIn(('bootc', 'switch', 'ghcr.io/setnev/omnix-os@sha256:' + 'a' * 64), self.ran)
        self.assertTrue(self.console().status()['staged'])
        self.assertEqual(self.console().check(), [])
        self.image(2, a_py='a1')
        self.console().starting()
        self.assertFalse(self.console().status()['staged'])

    def test_plain_bazzite_is_never_switched(self):
        self.image(0)
        self.update('system', {}, [1], image='sha256:' + 'a' * 64)
        self.assertNotIn(2, [u['id'] for u in self.console().check()])


class Published(unittest.TestCase):
    """The updates in this repository."""
    def test_they_are_in_order_and_fit_together(self):
        tool = module('updates_tool', 'scripts/updates.py')
        us, have = tool.check()
        self.assertEqual(tool.changed(us), {}, 'Changed files belong into an update: scripts/updates.py new')

    def test_what_needs_no_restart(self):
        up = module('updates_live', 'system_files/usr/share/omnix/launcher/console/updates.py')
        u = {'live': True, 'files': {'console/shell.py': '0'}}
        self.assertTrue(up.live(u))
        self.assertFalse(up.live({'files': u['files']}), 'nobody said so')
        self.assertFalse(up.live({**u, 'image': 'sha256:0'}) or up.live({**u, 'enable': ['x']}))
        for name in ('console/start', 'console/inflight.py', 'root-libexec/omnix-update', 'user-units/x.service'):
            self.assertFalse(up.live({**u, 'files': {**u['files'], name: '0'}}), name)

    def test_the_check_finds_a_missing_part(self):
        tool = module('updates_tool', 'scripts/updates.py')
        self.assertEqual(tool.fits_together({'a': 'import b\nb.x()\nb.y', 'b': 'def x(): pass'}), ['a wants b.y'])
        self.assertEqual(tool.fits_together({'a': 'from b import z', 'b': 'z = 1'}), [])
        self.assertEqual(tool.fits_together({'a': 'class A(B): pass'}), ['a uses B, which nothing defines'])


if __name__ == '__main__':
    unittest.main()
