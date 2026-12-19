"""Detection, the profile's conditions, its undo and the redaction, all on made-up machines. Run: python3 -m unittest discover tests"""
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
loader = importlib.machinery.SourceFileLoader('omnixctl', str(REPO / 'system_files/usr/bin/omnixctl'))
O = importlib.util.module_from_spec(importlib.util.spec_from_loader('omnixctl', loader))
loader.exec_module(O)


class Box:
    """A fake machine: a folder as root and a record of the commands."""
    def __init__(self, board=('ASRock', 'AMD BC-250'), gpus=(('0x1002', '0x13fe', 'amdgpu', 'card0'),), virt=(1, 'none'), fail=None, vram=512):
        self.root = Path(tempfile.mkdtemp())
        self.calls, self.virt, self.fail = [], virt, fail
        self.put('/sys/class/dmi/id/board_vendor', board[0])
        self.put('/sys/class/dmi/id/board_name', board[1])
        self.put('/sys/class/dmi/id/bios_version', 'P3.00')
        self.put('/proc/cmdline', 'rhgb quiet')
        if vram:
            self.put('/sys/class/drm/card0/device/mem_info_vram_total', str(vram * 1048576))
        for i, (vendor, device, driver, card) in enumerate(gpus):
            d = f'/sys/bus/pci/devices/0000:0{i + 1}:00.0'
            self.put(d + '/class', '0x030000')
            self.put(d + '/vendor', vendor)
            self.put(d + '/device', device)
            if driver:
                (self.root / d[1:] / 'driver').symlink_to('../../drivers/' + driver)
            (self.root / d[1:] / 'drm' / card).mkdir(parents=True)
        shutil.copytree(REPO / 'system_files/usr/lib/omnix', self.root / 'usr/lib/omnix')
        self.m = O.Machine(self.root, self.run)

    def put(self, path, text):
        p = self.root / path.lstrip('/')
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text + '\n')

    def run(self, *argv, timeout=0):
        if argv[0] == 'systemd-detect-virt':
            return self.virt
        self.calls.append(argv)
        if self.fail and self.fail in ' '.join(argv):
            return 1, 'made to fail'
        return (1, 'disabled') if argv[1:2] == ('is-enabled',) else (0, '')

    def tree(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in (self.root / 'etc').rglob('*') if p.is_file()} if (self.root / 'etc').exists() else {}

    def ctl(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = O.main(list(args), self.m)
        return code, out.getvalue() + err.getvalue()

    def changed(self):
        return [c for c in self.calls if c[0] == 'rpm-ostree' or c[:2] in (('systemctl', 'enable'), ('systemctl', 'disable'))]


class Detection(unittest.TestCase):
    def test_board(self):
        self.assertTrue(Box().m.detect()['supported'])

    def test_card_number_does_not_matter(self):
        self.assertTrue(Box(gpus=(('0x1002', '0x13fe', 'amdgpu', 'card7'),)).m.detect()['supported'])

    def test_driver_not_loaded_yet(self):
        self.assertTrue(Box(gpus=(('0x1002', '0x13fe', '', 'card0'),)).m.detect()['supported'])

    def test_everything_else_is_refused(self):
        bad = {
            'other AMD card': Box(gpus=(('0x1002', '0x73bf', 'amdgpu', 'card0'),)),
            'other board': Box(board=('ASRock', 'B550M')),
            'board unknown': Box(board=('', '')),
            'damaged name': Box(board=('ASRock', 'AMD BC-250\x00\x01')),
            'two cards': Box(gpus=(('0x1002', '0x13fe', 'amdgpu', 'card1'), ('0x1002', '0x73bf', 'amdgpu', 'card0'))),
            'two boards': Box(gpus=(('0x1002', '0x13fe', 'amdgpu', 'card1'), ('0x1002', '0x13fe', 'amdgpu', 'card0'))),
            'no card': Box(gpus=()),
            'passed through to a VM': Box(virt=(0, 'kvm')),
            'VM check missing': Box(virt=(127, '')),
            'other driver': Box(gpus=(('0x1002', '0x13fe', 'vfio-pci', 'card0'),)),
        }
        for name, box in bad.items():
            with self.subTest(name):
                self.assertFalse(box.m.detect()['supported'])
                code, text = box.ctl('profile', 'apply', 'ox-01', '--confirm-board')
                self.assertEqual(code, O.UNSUPPORTED, text)
                self.assertEqual((box.tree(), box.changed()), ({}, []))


class Profile(unittest.TestCase):
    def test_safe_is_the_default(self):
        box = Box()
        self.assertIn('* safe', box.ctl('profile', 'list')[1])
        self.assertEqual(json.loads(box.ctl('status', '--json')[1])['profile'], 'safe')

    def test_plan_changes_nothing(self):
        box = Box()
        self.assertEqual(box.ctl('profile', 'plan', 'ox-01')[0], O.OK)
        self.assertEqual((box.tree(), box.changed()), ({}, []))

    def test_needs_confirmation(self):
        box = Box()
        self.assertEqual(box.ctl('profile', 'apply', 'ox-01')[0], O.GATE)
        self.assertEqual((box.tree(), box.changed()), ({}, []))

    def test_bc250_keeps_the_stock_driver(self):
        box = Box()
        self.assertEqual(box.ctl('profile', 'apply', 'bc250', '--confirm-board')[0], O.REBOOT)
        done = ' '.join(' '.join(c) for c in box.changed())
        self.assertNotIn('blacklist', done)
        self.assertNotIn('bc250-amdgpu', done)
        self.assertFalse((box.root / 'etc/bc250-40cu').exists())
        self.assertEqual(box.ctl('profile', 'apply', 'ox-01', '--confirm-board')[0], O.GATE)

    def test_profiles_share_the_limits(self):
        load = O.Profiles(Box().m).load
        self.assertEqual(load('bc250')['limits']['points_mv'], load('ox-01')['limits']['points_mv'])
        self.assertEqual(load('bc250')['limits']['max_mhz'], 1700)

    def test_memory_split(self):
        """14 GiB of shared graphics memory only where the BIOS leaves the memory to the system."""
        for vram, expected in ((512, True), (1024, True), (4096, False), (8192, False), (None, False)):
            for name in ('bc250', 'ox-01'):
                with self.subTest(vram=vram, profile=name):
                    box = Box(vram=vram)
                    text = box.ctl('profile', 'apply', name, '--confirm-board')[1]
                    self.assertEqual(any('ttm.pages_limit' in a for c in box.changed() for a in c), expected)
                    self.assertEqual('left out' in text, not expected)

    def test_wrong_names(self):
        for name in ('lab', '../ox-01', 'ox-01;reboot', ''):
            self.assertEqual(Box().ctl('profile', 'apply', name, '--confirm-board')[0], O.USAGE, name)

    def test_apply_and_revert(self):
        box = Box()
        box.put('/etc/cyan-skillfish-governor-smu/config.toml', '# mine')
        before = box.tree()
        self.assertEqual(box.ctl('profile', 'apply', 'ox-01', '--confirm-board')[0], O.REBOOT)
        self.assertEqual((box.root / 'etc/bc250-40cu/mode').read_text(), 'on\n')
        self.assertIn('max = 1700', (box.root / 'etc/cyan-skillfish-governor-smu/config.toml').read_text())
        self.assertEqual(json.loads(box.ctl('status', '--json')[1])['profile'], 'ox-01')
        self.assertEqual(box.ctl('profile', 'revert')[0], O.REBOOT)
        self.assertEqual(box.tree(), before)
        self.assertTrue(any('--delete-if-present=modprobe.blacklist=amdgpu' in c for c in box.changed()))
        self.assertEqual(box.ctl('profile', 'revert')[0], O.OK)

    def test_revert_leaves_what_was_there(self):
        """Kernel options and services that were in place before are not ours to remove (the pilot console)."""
        box = Box()
        box.put('/proc/cmdline', 'quiet modprobe.blacklist=amdgpu amdgpu.gpu_recovery=0')
        box.ctl('profile', 'apply', 'ox-01', '--confirm-board')
        box.ctl('profile', 'revert')
        gone = ' '.join(box.changed()[-2])
        self.assertIn('ttm.pages_limit', gone)
        self.assertNotIn('blacklist', gone)
        self.assertNotIn('gpu_recovery', gone)

    def test_failures_are_undone(self):
        for step in ('systemctl enable', 'rpm-ostree kargs --append'):
            with self.subTest(step):
                box = Box(fail=step)
                code, text = box.ctl('profile', 'apply', 'ox-01', '--confirm-board')
                self.assertEqual(code, O.ERROR, text)
                self.assertEqual(box.tree(), {})
                self.assertFalse((box.root / 'var/lib/omnix/active.json').exists())

    def test_power_loss(self):
        """The power goes in the middle: the note is there, so doctor says so and revert restores the old state."""
        box = Box()
        box.put('/etc/bc250-40cu/mode', 'off')
        before = box.tree()

        class PowerLoss(BaseException):
            pass

        def cut(*argv, timeout=0):
            if argv[:2] == ('systemctl', 'enable'):
                raise PowerLoss
            return Box.run(box, *argv)
        box.m.run = cut
        with self.assertRaises(PowerLoss):
            O.Profiles(box.m).apply('ox-01', True)
        box.m.run = box.run
        self.assertIn('profile revert', box.ctl('doctor')[1])
        self.assertEqual(box.ctl('profile', 'apply', 'ox-01', '--confirm-board')[0], O.GATE)
        self.assertEqual(box.ctl('profile', 'revert')[0], O.REBOOT)
        self.assertEqual(box.tree(), before)

    def test_clock_limits(self):
        conf = (REPO / 'system_files/usr/lib/omnix/profiles/ox-01/governor.toml').read_text()
        for name, text in {'higher clock': conf.replace('max = 1700', 'max = 1850'), 'higher voltage': conf.replace('voltage = 920', 'voltage = 990'),
                           'lower voltage': conf.replace('voltage = 920', 'voltage = 850'), 'extra point': conf + '\n[[safe-points]]\nfrequency = 1850\nvoltage = 930\n',
                           'no heat limit': conf.replace('throttling = 76', ''), 'later heat limit': conf.replace('throttling = 76', 'throttling = 95'),
                           'broken': 'x = ['}.items():
            with self.subTest(name):
                self.assertNotEqual(text, conf)
                box = Box()
                (box.root / 'usr/lib/omnix/profiles/ox-01/governor.toml').write_text(text)
                self.assertEqual(box.ctl('profile', 'apply', 'ox-01', '--confirm-board')[0], O.GATE)
                self.assertEqual((box.tree(), box.changed()), ({}, []))

    def test_locked(self):
        box = Box()
        with O.Profiles(box.m).lock():
            self.assertEqual(box.ctl('profile', 'apply', 'ox-01', '--confirm-board')[0], O.ERROR)

    def test_root_needed(self):
        if os.geteuid() == 0:
            self.skipTest('running as root')
        box = Box()
        box.m.real = True
        self.assertEqual(box.ctl('profile', 'apply', 'ox-01', '--confirm-board')[0], O.ROOT_NEEDED)


class Report(unittest.TestCase):
    def test_redaction(self):
        text = ('robin on livingroom 192.0.2.16 02:00:5e:10:00:3f fe80::5eff:fe10:3f /home/robin/Documents /var/home/robin/x '
                '0123456789abcdef0123456789abcdef 01234567-89ab-4cde-8f01-23456789abcd me@example.com at 12:30:45 amdgpu 0000:01:00.0')
        out = O.redact(text, ['robin', 'livingroom'])
        for secret in ('robin', 'livingroom', '192.0.2', '02:00', 'fe80', '0123456789', '01234567-', 'example.com'):
            self.assertNotIn(secret, out)
        self.assertIn('12:30:45 amdgpu 0000:01:00.0', out)

    def test_unknown_is_said(self):
        self.assertIn('no sensor', Box().ctl('doctor')[1])

    def test_does_not_overwrite(self):
        with tempfile.NamedTemporaryFile() as f:
            self.assertEqual(Box().ctl('diagnostics', 'export', f.name)[0], O.USAGE)


if __name__ == '__main__':
    unittest.main()
