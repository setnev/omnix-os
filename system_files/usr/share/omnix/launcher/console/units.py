"""The BC-250's 40 compute units: they need a graphics driver that is built for exactly one Linux version. This tells
whether the running system has it, and whether the system that starts next will."""
import os
from pathlib import Path

CONF = Path('/etc/bc250-40cu')
LOADED = Path('/sys/module/amdgpu/parameters/bc250_cc_write_mode')
CHOICES = (24, 32, 40)  # how many a performance profile can give to games
DEPLOY = '/ostree/deploy/{osname}/deploy/{checksum}.{serial}/usr/lib/modules'


def wanted(conf=CONF):
    """Whether the 40-unit setup is on."""
    try:
        return (conf / 'mode').read_text().strip() in ('on', 'once')
    except OSError:
        return False


def built_for(conf, kernel, modules=None):
    """Whether there is a 40-unit driver for that Linux version. modules: where its system keeps its own modules."""
    return (conf / 'modules' / (kernel + '.ko')).is_file() or any(
        Path(root).joinpath(kernel, 'omnix/amdgpu-40cu.ko.ox01').is_file() for root in (modules, '/usr/lib/modules') if root)


def limit(count, loaded=LOADED):
    """What a game needs in its environment to use only that many of the 40 units: Mesa reads it when the game starts. The
    chip has four groups of ten; the units of a group work in pairs. Nothing with the standard driver, which has only 24."""
    if count not in CHOICES or count == CHOICES[-1] or not loaded.exists():
        return {}
    return {'AMD_CU_MASK': hex((1 << count // 4) - 1)}


def short(kernel):
    return kernel.split('-')[0]


def check(deployments, conf=CONF, loaded=LOADED, deploy=DEPLOY):
    """deployments: from "rpm-ostree status". None without a 40-unit setup, else {'on', 'kernel', 'next', 'lost'}.
    on: it runs now; next: the Linux version of another system that starts next; lost: that one has no driver for it."""
    if not wanted(conf):
        return None
    out = {'on': loaded.exists(), 'kernel': os.uname().release, 'next': '', 'lost': False}
    first = deployments[0] if deployments else None
    if first and not first.get('booted'):
        root = deploy.format(osname=first.get('osname'), checksum=first.get('checksum'), serial=first.get('serial'))
        try:
            kernels = sorted(p.name for p in Path(root).iterdir())
        except OSError:
            kernels = []
        if kernels:
            out['next'] = kernels[-1]
            out['lost'] = not built_for(conf, kernels[-1], root)
    return out
