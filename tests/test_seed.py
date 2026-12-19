"""The per-user setup: never overwrites, can be interrupted, works for several users. Run: python3 -m unittest discover tests"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SEED = REPO / 'system_files/usr/libexec/omnix/seed-user'


class Seed(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.share = Path(self.tmp.name) / 'share'
        subprocess.run(['cp', '-a', str(REPO / 'system_files/usr/share/omnix'), str(self.share)], check=True)
        (self.share / 'brand').mkdir()
        (self.share / 'brand/omnix_startup.webm').write_bytes(b'movie')
        self.home = Path(self.tmp.name) / 'home'
        (self.home / '.local/share/Steam').mkdir(parents=True)
        (self.home / '.steam').mkdir()
        (self.home / '.steam/root').symlink_to(self.home / '.local/share/Steam')

    def run_seed(self, *args, home=None):
        r = subprocess.run([sys.executable, '-I', str(SEED), *args], capture_output=True, text=True,
                           env={'PATH': os.environ['PATH'], 'HOME': str(home or self.home), 'OMNIX_SHARE': str(self.share)})
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def tree(self, home=None):
        home = home or self.home
        return {str(p.relative_to(home)): (p.readlink() if p.is_symlink() else p.read_bytes(), p.lstat().st_mtime_ns)
                for p in home.rglob('*') if (p.is_symlink() or p.is_file()) and p.name != 'seed.json'}

    def test_new_user_then_nothing_to_do(self):
        self.run_seed()
        first = self.tree()
        self.assertIn('.local/share/omnix-emulators/launch', first)
        self.assertIn('.local/share/Steam/config/uioverrides/movies/omnix_startup.webm', first)
        self.assertNotIn(b'@HOME@', b''.join(v for v, _ in first.values() if isinstance(v, bytes)))
        self.assertIn('nothing to do', self.run_seed())
        self.assertEqual(self.tree(), first)

    def test_second_user(self):
        self.run_seed()
        other = Path(self.tmp.name) / 'other'
        other.mkdir()
        self.run_seed(home=other)
        self.assertIn(str(other).encode(), (other / '.local/share/omnix-emulators/library/ES-DE/custom_systems/es_systems.xml').read_bytes())

    def test_what_was_there_stays(self):
        mine = {'.local/share/omnix-console/console.py': 'my launcher', '.local/share/omnix-emulators/launch': 'my launch',
                '.config/autostart/steam.desktop': 'my steam'}
        for name, text in mine.items():
            (self.home / name).parent.mkdir(parents=True, exist_ok=True)
            (self.home / name).write_text(text)
        self.run_seed()
        self.run_seed('--repair')
        for name, text in mine.items():
            self.assertEqual((self.home / name).read_text(), text)

    def test_update_changed_and_deleted(self):
        self.run_seed()
        base = self.home / '.local/share/omnix-library/bin'
        (base / 'play').write_text('changed by the user')
        (base / 'steam-handoff').unlink()
        for name in ('play', 'steam-handoff', 'sync-titles'):
            (self.share / 'launcher/library-bin' / name).write_text('new version')
        self.run_seed()
        self.assertEqual((base / 'play').read_text(), 'changed by the user')
        self.assertFalse((base / 'steam-handoff').exists())
        self.assertEqual((base / 'sync-titles').read_text(), 'new version')
        self.run_seed('--repair')
        self.assertEqual((base / 'steam-handoff').read_text(), 'new version')
        self.assertEqual((base / 'play').read_text(), 'changed by the user')

    def test_damaged_notes(self):
        self.run_seed()
        before = self.tree()
        for text in ('', '{', '[]', '{"files": 3}'):
            (self.home / '.local/state/omnix/seed.json').write_text(text)
            self.run_seed()
            self.assertEqual(self.tree(), before)
            json.loads((self.home / '.local/state/omnix/seed.json').read_text())


if __name__ == '__main__':
    unittest.main()
