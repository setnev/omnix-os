"""The 40-unit loader on a made-up system: which driver it loads, and when it falls back."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


class Loader(unittest.TestCase):
    def run_loader(self, mode='on', module='image', unconfirmed=False, insmod=0):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        kernel = os.uname().release
        for d in ('etc/bc250-40cu/modules', f'usr/lib/modules/{kernel}/omnix', 'run', 'bin', 'sys/module'):
            (root / d).mkdir(parents=True)
        (root / 'etc/bc250-40cu/mode').write_text(mode + '\n')
        if module == 'image':
            (root / f'usr/lib/modules/{kernel}/omnix/amdgpu-40cu.ko.ox01').write_text('x')
        elif module == 'own':
            (root / f'etc/bc250-40cu/modules/{kernel}.ko').write_text('x')
        if unconfirmed:
            (root / 'etc/bc250-40cu/unconfirmed').touch()
        log = root / 'log'
        # modinfo behaves like the real one: only names that end in .ko
        for name, body in {'modprobe': '', 'insmod': f'exit {insmod}', 'chcon': '',
                           'modinfo': '[[ ${!#} == *.ko ]] || exit 1; echo ttm,drm_exec'}.items():
            (root / 'bin' / name).write_text(f'#!/bin/bash\necho "{name} $*" >> {log}\n{body}\n')
            (root / 'bin' / name).chmod(0o755)
        text = (REPO / 'system_files/usr/libexec/omnix/load-bc250-amdgpu').read_text()
        for a in ('/usr/sbin/',):
            text = text.replace(a, f'{root}/bin/')
        for a in ('/etc/bc250', '/usr/lib/modules', '/run/', '/sys/module'):
            text = text.replace(a, str(root) + a)
        script = root / 'loader'
        script.write_text(text)
        subprocess.run(['bash', str(script)], check=True, capture_output=True,
                       env={'PATH': f'{root}/bin:' + os.environ['PATH']})
        return log.read_text(), root

    def test_image_module(self):
        log, _ = self.run_loader()
        self.assertIn('modprobe -a ttm drm_exec', log)
        self.assertIn('insmod', log)
        self.assertIn('bc250_cc_write_mode=3', log)
        self.assertNotIn('modprobe amdgpu', log)

    def test_own_build(self):
        self.assertIn('insmod', self.run_loader(module='own')[0])

    def test_fallbacks(self):
        for case in ({'mode': 'off'}, {'module': None}, {'unconfirmed': True}, {'insmod': 1}):
            with self.subTest(case):
                self.assertIn('modprobe amdgpu', self.run_loader(**case)[0])

    def test_once(self):
        log, root = self.run_loader(mode='once')
        self.assertIn('insmod', log)
        self.assertEqual((root / 'etc/bc250-40cu/mode').read_text(), 'off\n')


if __name__ == '__main__':
    unittest.main()
