"""Durable per-title media on the console. All source I/O happens on worker threads."""
import configparser
import fcntl
import hashlib
import errno
import json
import os
import re
import shlex
import shutil
import stat
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import unquote, urlsplit

from prepare import preflight, prepare, requires_extraction

ROOT = Path.home() / 'Emulation' / 'Omnix'
ROMS = Path.home() / 'Emulation/roms'
NETWORK = {'cifs','smb3','nfs','nfs4','9p','ceph','afs','davfs','autofs','coda','glusterfs'}
CUE = re.compile(r'^(\s*FILE\s+)(?:"([^"]+)"|(\S+))(.*)$',re.I)
GDI = re.compile(r'^(\s*\d+\s+\d+\s+\d+\s+\d+\s+)(?:"([^"]+)"|(\S+))(\s+\d+\s*)$')
DESCRIPTORS = {'.m3u','.m3u8','.cue','.gdi'}
SIDECARS = {'.sbi','.sub','.ccd','.mds','.mdf','.ppf','.bps','.ips','.ups','.lsd'}
MIB = 1024**2

def title_id(system, game):
    return hashlib.sha256((system+'\0'+game['path']).encode()).hexdigest()[:32]

def human_size(n):
    for unit in ('B','KiB','MiB','GiB','TiB'):
        if n < 1024 or unit=='TiB': return f'{n:.0f} {unit}' if unit=='B' else f'{n:.1f} {unit}'
        n /= 1024

def link_or_copy(source,dest):
    try: os.link(source,dest)
    except OSError as exc:
        if exc.errno!=errno.EXDEV: raise
        shutil.copy2(source,dest)

class Mounts:
    def __init__(self):
        self.points = {}
        self.parents = {}
        for line in Path('/proc/self/mountinfo').read_text().splitlines():
            left,right=line.split(' - ',1)
            cols=left.split(); fs=right.split()[0]
            mount=Path(re.sub(r'\\([0-7]{3})',lambda m: chr(int(m[1],8)),cols[4]))
            external=fs in NETWORK or fs.startswith('fuse.') or str(mount).startswith(('/run/media/','/media/','/run/user/')) 
            device=Path('/sys/dev/block')/cols[2]
            if device.exists():
                resolved=device.resolve()
                external |= '/usb' in str(resolved) or any(
                    (p/'removable').is_file() and (p/'removable').read_text().strip()=='1'
                    for p in (resolved,*resolved.parents))
            self.points[mount]=external
    def external(self,path):
        path=Path(path)
        if path.parent not in self.parents: self.parents[path.parent]=path.parent.resolve()
        real=path.resolve() if path.is_symlink() else self.parents[path.parent]/path.name
        return next((self.points[p] for p in (real,*real.parents) if p in self.points),False)

def source_path(game):
    spec=game.get('spec',{})
    return Path(spec.get('install_root') or spec.get('command') or spec.get('desktop') or game['path'])

def desktop_layout(spec):
    # Standalone menu applications may live entirely on an external game drive.
    from gi.repository import GLib
    cfg=configparser.ConfigParser(interpolation=None,strict=False)
    cfg.read(spec['desktop']); app=cfg['Desktop Entry']
    _,args=GLib.shell_parse_argv(app['Exec'])
    wd=Path(app['Path']) if app.get('Path') else None
    exe=Path(args[0])
    if not exe.is_absolute() and wd and (wd/exe).is_file(): exe=wd/exe
    return exe,wd,args

def external_origin(game,mounts):
    spec=game.get('spec',{})
    if 'desktop' in spec:
        exe,wd,args=desktop_layout(spec)
        return any(mounts.external(p) for p in [exe,wd,*map(Path,args[1:])] if p and p.is_absolute())
    if 'steam' in spec and not spec.get('install_root'): return False
    return mounts.external(source_path(game))

def safe_entry(root,name):
    relative=Path(name)
    if relative.is_absolute() or '..' in relative.parts: raise ValueError('Invalid local title entry.')
    return root/relative

class Media:
    """Record a closure of disc descriptors, sidecars or a complete game folder."""
    def __init__(self, entry, system, bundle=None, rom_folder=None):
        self.entry=entry.absolute()
        self.files={};self.lines={};self.dirs=set()
        self.system=system
        source = Path(rom_folder) if rom_folder else ROMS/system
        root=bundle or self.entry
        if bundle is None and self.entry.name.lower() in ('default.xex','eboot.bin') and not self.entry.is_dir():
            root=self.entry.parent
            if self.entry.parent.name.lower()=='usrdir' and self.entry.parent.parent.name.lower()=='ps3_game':
                root=self.entry.parents[2]
        if self.entry.suffix.lower() in {'.scummvm', '.svm'}:
            root=self.entry.parent
        if (bundle is None and system in {'dos', 'pc'}
                and self.entry.suffix.lower() in {'.bat', '.com', '.conf', '.exe'}
                and self.entry.parent.resolve() != source.resolve()):
            root=self.entry.parent
        if root.is_dir():
            if root.resolve()==source.resolve(): raise ValueError('This unpacked game needs its own title folder.')
            self.tree(root,set())
        else: self.add(self.entry)
        self.base=Path(os.path.commonpath([self.entry.parent,*[p.parent for p in self.files],*self.dirs]))
        self.total=sum(st.st_size for st in self.files.values())

    def tree(self,path,ancestors):
        info=path.stat();key=(info.st_dev,info.st_ino)
        if key in ancestors: raise ValueError(f'Circular directory in {path.name}')
        if path in self.dirs: return
        self.dirs.add(path)
        for sub in path.iterdir():
            if sub.is_dir(): self.tree(sub,ancestors|{key})
            else: self.add(sub)

    def referenced(self,path,name):
        name=name.strip().replace('\\','/')
        if name.startswith('file://'):
            uri=urlsplit(name)
            if uri.netloc not in ('','localhost'): raise ValueError(f'Unsupported media reference: {name}')
            name=unquote(uri.path)
        elif '://' in name: raise ValueError(f'The game refers to an unmounted URL: {name}')
        target=Path(os.path.abspath(path.parent/name))
        if not target.exists() and target.parent.is_dir():
            matches=[p for p in target.parent.iterdir() if p.name.casefold()==target.name.casefold()]
            if len(matches)==1: target=matches[0]
        if not target.is_file(): raise ValueError(f'{path.name} needs the missing file {name}')
        self.add(target)
        return target

    def add(self,path):
        if path in self.files: return
        st=path.stat()
        if not stat.S_ISREG(st.st_mode): raise ValueError(f'Unsupported game file: {path.name}')
        self.files[path]=st
        ext=path.suffix.lower()
        if ext in DESCRIPTORS:
            raw=path.read_bytes()
            try: text=raw.decode('utf-8-sig')
            except UnicodeDecodeError: text=raw.decode('cp1252')
            lines=[]
            for line in text.splitlines():
                if ext.startswith('.m3u') and line.strip() and not line.lstrip().startswith('#'):
                    lines.append(('',self.referenced(path,line.strip().strip('"')),''))
                elif ext in ('.cue','.gdi') and (match:=(CUE if ext=='.cue' else GDI).match(line)):
                    lines.append((match[1]+'"',self.referenced(path,match[2] or match[3]),'"'+match[4]))
                else: lines.append(line)
            self.lines[path]=lines
        if ext in DESCRIPTORS|{'.img','.chd','.iso','.bin','.ccd','.mds','.mdf','.pbp','.sfc','.gb','.nes','.gba','.gbc'}:
            if ext=='.ccd': self.referenced(path,path.with_suffix('.img').name)
            if ext=='.mds': self.referenced(path,path.with_suffix('.mdf').name)
            # A shared ROM directory can contain thousands of unrelated titles.
            for suffix in SIDECARS:
                for other in (path.with_suffix(suffix),path.with_suffix(suffix.upper())):
                    if other!=path and other.is_file(): self.add(other)

    def copy(self,destination,progress,cancel):
        for path in self.dirs: (destination/path.relative_to(self.base)).mkdir(parents=True,exist_ok=True)
        done=0
        for path,st in self.files.items():
            if cancel.is_set(): raise InterruptedError('Transfer cancelled.')
            out=destination/path.relative_to(self.base)
            out.parent.mkdir(parents=True,exist_ok=True)
            if path in self.lines:
                lines=[line if isinstance(line,str) else line[0]+os.path.relpath(line[1],path.parent)+line[2] for line in self.lines[path]]
                out.write_text('\n'.join(lines)+'\n',encoding='utf-8')
                done+=st.st_size
            else:
                with path.open('rb') as src,out.open('xb') as dst:
                    while block:=src.read(2*MIB):
                        if cancel.is_set(): raise InterruptedError('Transfer cancelled.')
                        dst.write(block);done+=len(block);progress('Copying',done,self.total)
                if out.stat().st_size!=st.st_size: raise OSError(f'Incomplete copy of {path.name}')
            after=path.stat()
            if (after.st_size,after.st_mtime_ns)!=(st.st_size,st.st_mtime_ns): raise OSError(f'{path.name} changed during the transfer. Try again.')
            shutil.copystat(path,out)
            if self.system in {'dos', 'pc'}:
                out.chmod(stat.S_IMODE(st.st_mode) | stat.S_IWUSR)
        progress('Copied',done,self.total)
        return destination/self.entry.relative_to(self.base)

def native_media(spec,mounts):
    if 'desktop' in spec:
        exe,wd,args=desktop_layout(spec)
        roots=[p for p in [wd,exe.parent if exe.is_absolute() else None] if p and mounts.external(p)]
        if not roots:
            assets=[Path(arg) for arg in args[1:] if os.path.isabs(arg) and mounts.external(Path(arg))]
            roots=[p if p.is_dir() else p.parent for p in assets]
        if not roots: raise ValueError('This application manages its own installation.')
        folder=Path(os.path.commonpath(roots))
        entry=exe if exe.is_absolute() and exe.is_relative_to(folder) else folder
        return entry,folder,{'argv':args,'cwd':str(wd or folder),'desktop':spec['desktop'],'name':Path(spec['desktop']).stem}
    entry=Path(spec['command'])
    return entry,entry.parent,{'argv':[str(entry)],'cwd':str(entry.parent)}

class LibraryStorage:
    def __init__(self,root=ROOT):
        self.root=Path(root);self.entries={};self.mutex=threading.Lock()
        self.reload()

    def reload(self):
        """Re-read every title stored in Cached Games (also those another process stored)."""
        entries={}
        for kind in ('Cache','Installed'):
            for path in (self.root/kind).glob('*/title.json'):
                try:
                    rec=json.loads(path.read_text())
                    safe_entry(path.parent,rec['entry'])
                    if path.parent.name==title_id(rec['system'],rec['game']):
                        entries[path.parent.name]=(kind,rec)
                except (OSError,KeyError,TypeError,ValueError): continue
        with self.mutex: self.entries=entries

    def get(self,key):
        with self.mutex:
            current=self.entries.get(key)
            if current:
                kind,rec=current
                if not (self.root/kind/key/'title.json').is_file():
                    self.entries.pop(key,None)
                    return None
            return current
    def saved(self):
        with self.mutex: return [rec for _,rec in self.entries.values()]
    def download(self,key):
        return self.root/'Downloads'/key
    def local(self,key):
        record=self.get(key)
        if record:
            kind,rec=record
            path=safe_entry(self.root/kind/key,rec['entry'])
            return path if path.exists() else None
        return None
    @contextmanager
    def lock(self,key):
        locks=self.root/'.locks'; locks.mkdir(parents=True,exist_ok=True)
        with (locks/key).open('a') as out:
            fcntl.flock(out,fcntl.LOCK_EX)
            self.download(key).with_suffix('.tmp').unlink(missing_ok=True)
            for stale in (self.root/'Cache'/('.partial-'+key),self.root/'Installed'/('.partial-'+key),
                          self.root/'Cache'/('.clearing-'+key),self.root/'Installed'/('.clearing-'+key)):
                if stale.exists(): shutil.rmtree(stale)
            yield

    def acquire(self,system,game,install,progress,cancel):
        key=title_id(system,game)
        with self.lock(key):
            current=None
            for kind in ('Installed','Cache'):
                root=self.root/kind/key
                if not (root/'title.json').is_file(): continue
                rec=json.loads((root/'title.json').read_text())
                if rec['system']!=system or rec['game']['path']!=game['path']: raise ValueError('Local title metadata needs repair.')
                path=safe_entry(root,rec['entry'])
                if path.exists():
                    current=(kind,rec)
                    with self.mutex: self.entries[key]=current
                    break
                if kind=='Cache': raise ValueError('The Cached Games copy is incomplete. Remove it from Cached Games and try again.')
                raise ValueError('Game files are missing from the permanent installation in '+str(root))
            if current:
                if not rec.get('native') and requires_extraction(system,path):
                    progress('Preparing',0,0)
                    path=prepare(system,path,destination=root/'prepared',cancel=cancel,progress=progress)
                    metadata=root/'title.json.tmp'
                    metadata.unlink(missing_ok=True)
                    rec={**rec,'entry':str(path.relative_to(root)),
                         'bytes':sum(p.stat().st_size for p in root.rglob('*') if p.is_file())}
                    try:
                        metadata.write_text(json.dumps(rec,ensure_ascii=False))
                        metadata.replace(root/'title.json')
                    finally: metadata.unlink(missing_ok=True)
                    current=(kind,rec)
                    with self.mutex: self.entries[key]=current
                if install and current[0]=='Cache':
                    dst=self.root/'Installed'/key;dst.parent.mkdir(parents=True,exist_ok=True)
                    (self.root/'Cache'/key).rename(dst)
                    with self.mutex: self.entries[key]=('Installed',current[1])
                return self.local(key)
            spec=game.get('spec',{});mounts=Mounts()
            if 'steam' in spec: raise ValueError('Use Steam Storage to move this managed installation.')
            entry=Path(game['path']);bundle=None;native=None
            remote=external_origin(game,mounts)
            download=self.download(key)
            keep_archive=system=='ps3' and not spec and entry.suffix.lower() in ('.zip','.7z') and (remote or download.is_file())
            reuse=False
            if keep_archive and download.is_file():
                cached=download.stat()
                try: original=entry.stat()
                except OSError: reuse=True  # The completed download is available offline.
                else: reuse=(cached.st_size,cached.st_mtime_ns)==(original.st_size,original.st_mtime_ns)
            if spec:
                if not remote: return entry
                entry,bundle,native=native_media(spec,mounts)
            if not reuse and not spec:
                preflight(system,entry)
            if not reuse and not remote and not install and entry.suffix.lower() not in DESCRIPTORS and not entry.is_dir():
                return prepare(system,entry,cancel=cancel,progress=progress)
            plan=None if reuse else Media(entry,system,bundle,game.get('rom_folder'))
            if plan and not remote and not any(mounts.external(p) for p in plan.files):
                return prepare(system,entry,cancel=cancel,progress=progress)
            kind='Installed' if install else 'Cache'
            out=self.root/kind;out.mkdir(parents=True,exist_ok=True)
            if plan and shutil.disk_usage(out).free < plan.total+64*MIB: raise ValueError(f'This title needs {human_size(plan.total)} of free space in Cached Games.')
            # The temporary and final directories share a filesystem. Interrupted
            # transfers never publish a partial title, and retries reclaim their stage.
            stage=out/('.partial-'+key)
            if stage.exists(): shutil.rmtree(stage)
            stage.mkdir();dst=out/key
            try:
                if reuse:
                    (stage/'files').mkdir()
                    copied=stage/'files'/entry.name
                    link_or_copy(download,copied)
                else:
                    copied=plan.copy(stage/'files',progress,cancel)
                    if keep_archive:
                        download.parent.mkdir(exist_ok=True)
                        tmp=download.with_suffix('.tmp')
                        try:
                            tmp.unlink(missing_ok=True)
                            link_or_copy(copied,tmp)
                            tmp.replace(download)
                        finally: tmp.unlink(missing_ok=True)
                progress('Preparing',0,0)
                if native:
                    def relocate(s):
                        p=Path(s)
                        return '@files/'+str(p.relative_to(plan.base)) if p.is_absolute() and p.is_relative_to(bundle) else s
                    native['argv']=[relocate(s) for s in native['argv']];native['cwd']=relocate(native['cwd'])
                    desktop=native.get('desktop')
                    if desktop:
                        from configparser import ConfigParser
                        config=ConfigParser(interpolation=None,strict=False);config.read(desktop)
                        native['name']=config['Desktop Entry'].get('Name',game['name'])
                        native['icon']=config['Desktop Entry'].get('Icon','')
                        (stage/'app.desktop').write_bytes(Path(desktop).read_bytes())
                else: copied=prepare(system,copied,destination=stage/'prepared',cancel=cancel,progress=progress)
                if system=='ps3' and copied.is_dir() and (copied/'PS3_GAME/USRDIR/EBOOT.BIN').is_file(): copied=copied/'PS3_GAME/USRDIR/EBOOT.BIN'
                if cancel.is_set(): raise InterruptedError('Transfer cancelled.')
                snapshot=dict(game);snapshot['art']=dict(game.get('art',{}))
                for role,src in snapshot['art'].copy().items():
                    art=Path(src)
                    try:
                        if art.stat().st_size>12*MIB: continue
                        target=stage/'art'/(role+art.suffix)
                        target.parent.mkdir(exist_ok=True);shutil.copyfile(art,target)
                        snapshot['art'][role]='@art/'+target.name
                    except OSError: pass
                size=sum(p.stat().st_size for p in stage.rglob('*') if p.is_file())
                rec={'system':system,'group_name':game.get('group_name',system),'game':snapshot,
                     'entry':str(copied.relative_to(stage)),'bytes':size,'native':native}
                (stage/'title.json').write_text(json.dumps(rec,ensure_ascii=False))
                stage.rename(dst)
                with self.mutex: self.entries[key]=(kind,rec)
                if keep_archive: download.unlink(missing_ok=True)
                return self.local(key)
            finally:
                if stage.exists(): shutil.rmtree(stage)

    def clear(self,key):
        with self.lock(key):
            self.download(key).unlink(missing_ok=True)
            current=self.get(key)
            if not current or current[0]!='Cache': return
            target=self.root/'Cache'/key
            clearing=target.with_name('.clearing-'+key)
            target.rename(clearing)
            with self.mutex: self.entries.pop(key,None)
            shutil.rmtree(clearing)

    def remove(self,key):
        """Delete a title's Cached Games copy, temporary or permanent, and any downloaded archive."""
        with self.lock(key):
            self.download(key).unlink(missing_ok=True)
            current=self.get(key)
            if not current: return
            kind=current[0]
            target=self.root/kind/key
            clearing=target.with_name('.clearing-'+key)
            target.rename(clearing)
            with self.mutex: self.entries.pop(key,None)
            shutil.rmtree(clearing)

    def make_temporary(self,key):
        """Move a permanent Cached Games copy back to temporary storage (same filesystem: a rename)."""
        with self.lock(key):
            current=self.get(key)
            if not current or current[0]!='Installed': return
            dst=self.root/'Cache'/key;dst.parent.mkdir(parents=True,exist_ok=True)
            (self.root/'Installed'/key).rename(dst)
            with self.mutex: self.entries[key]=('Cache',current[1])

    def archives(self):
        """Downloaded archives that still need preparation: (key, path, bytes)."""
        folder=self.root/'Downloads'
        try: files=[p for p in folder.iterdir() if p.is_file() and not p.suffix]
        except OSError: return []
        return [(p.name,p,p.stat().st_size) for p in files]

    def merge(self,groups):
        groups={k:{**v,'games':list(v['games'])} for k,v in groups.items()}
        with self.mutex: entries=dict(self.entries)
        indices={k:{g['path']:i for i,g in enumerate(v['games'])} for k,v in groups.items()}
        for key,(kind,rec) in entries.items():
            k=rec['system'];game=dict(rec['game'])
            game['art']={role:(str(self.root/kind/key/'art'/p[5:]) if p.startswith('@art/') else p)
                         for role,p in game.get('art',{}).items()}
            if k not in groups: groups[k]={'name':rec.get('group_name',k),'games':[]};indices[k]={}
            items=groups[k]['games'];idx=indices[k].get(game['path'])
            if idx is None: items.append(game)
            else: items[idx]={**items[idx],'art':{**items[idx].get('art',{}),**game['art']}}
        for v in groups.values(): v['games'].sort(key=lambda g:(g['name'].casefold(),g['path']))
        return dict(sorted(groups.items(),key=lambda item:item[1]['name'].casefold()))
