"""Materialize archived games for emulators that require files or a disc folder."""
import fcntl
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from media_validation import check_3ds, validate_image

FORMATS={'ps3':('.iso',),'xbox':('.iso',),'gc':('.rvz','.gcz','.iso','.ciso','.gcm'),
         'n3ds':('.cci','.3ds','.cxi','.3dsx'),'nds':('.nds','.dsi'),'psp':('.iso','.cso','.chd'),
         'ps2':('.iso','.chd','.cso'),'gb':('.gb',),'gbc':('.gbc','.gb'),'n64':('.n64','.z64','.v64')}
PS3_BOOT=Path('PS3_GAME/USRDIR/EBOOT.BIN')
# These five cartridge payloads match Nestopia's database byte for byte.
# The values are the PRG and CHR lengths in the units expected by iNES.
NES_HEADER_REPAIRS = {
    'adfe24b8cfb6411ddea238058d027ec0458fa3c4': (2, 4),  # Adventures of Lolo
    '4f6f7340b707eb50f1bd989157a201fc98a29fed': (16, 8),  # Bases Loaded
    'a856db911542dc835db7ce67dad3e159bd7a637f': (2, 4),  # Boulder Dash
    '16682a20548d3be269f50b954b5a4f3c6e0dc05b': (8, 16),  # Caveman Games
    '4e48695ed4ef4db19fbb3806d25397c371a479cd': (8, 4),  # Yoshi
}


def entries(listing):
    for block in listing.split('\n\n'):
        fields=dict(line.split(' = ',1) for line in block.splitlines() if ' = ' in line)
        if fields.get('Path'): yield fields


def requires_extraction(system, path):
    return system in FORMATS and path.suffix.lower() in {'.7z', '.zip'}


def archive_member(system, path):
    result=subprocess.run(['7z','l','-slt','-ba','--',str(path)],capture_output=True,text=True,errors='replace')
    if result.returncode:
        raise ValueError('The game archive could not be read. Check the source file.')
    candidates=[(int(record['Size']),record['Path']) for record in entries(result.stdout)
                if record.get('Size','').isdigit() and record['Path'].lower().endswith(FORMATS[system])]
    if not candidates:
        raise ValueError('This archive contains no supported game image.')
    return max(candidates)


def preflight(system, path):
    if system == 'n3ds' and path.suffix.lower() in {'.zip', '.7z'}:
        _, member = archive_member(system, path)
        if member.lower().endswith(('.3ds', '.cci', '.cxi')):
            with subprocess.Popen(['7z','x','-so','-spd','--',str(path),member],
                                  stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as unpack:
                try:
                    check_3ds(unpack.stdout)
                finally:
                    unpack.stdout.close()
                    if unpack.poll() is None:
                        unpack.terminate()
    else:
        validate_image(system, path)


def prepare_nes(path, destination=None):
    if path.suffix.lower() != '.nes':
        return path
    with path.open('rb') as stream:
        header = stream.read(16)
        if header.startswith(b'UNIF'):
            return path
        if header.startswith(b'NES\x1a') and len(header)==16:
            if header[7] & 12 == 8:
                return path  # NES 2.0 encodes sizes differently.
            if 16 + (512 if header[6]&4 else 0) + header[4]*16384 + header[5]*8192 <= path.stat().st_size:
                return path
            data = stream.read()
        else:
            data = header + stream.read()
    sha = hashlib.sha1(data).hexdigest()
    if sha not in NES_HEADER_REPAIRS:
        raise ValueError('This NES cartridge has an incomplete or unrecognized header.')
    prg, chr_rom = NES_HEADER_REPAIRS[sha]
    fixed = b'NES\x1a' + bytes((prg, chr_rom, 0x10)) + bytes(9) + data  # Mapper 1 (MMC1).
    root = (destination or Path.home()/'Emulation/Omnix/.prepared/nes') / sha
    root.mkdir(parents=True, exist_ok=True)
    output = root / path.name
    if output.is_file() and output.read_bytes()==fixed:
        return output
    with tempfile.NamedTemporaryFile(dir=root,delete=False) as stream:
        temp=Path(stream.name)
        try:
            stream.write(fixed)
            stream.close()
            os.replace(temp, output)
        finally:
            temp.unlink(missing_ok=True)
    return output


def disc_layout(image):
    # PS3 bridge discs can have a valid ISO 9660 tree alongside a damaged UDF header.
    # Prefer UDF when valid so long filenames and large files keep their original layout.
    for fmt in ('Udf','Iso'):
        listing=subprocess.run(['7z','l','-slt','-ba','-t'+fmt,'--',str(image)],capture_output=True,text=True,errors='replace')
        if listing.returncode: continue
        files={}
        for record in entries(listing.stdout):
            name=Path(record['Path'])
            if name.parts[:1]!=('PS3_GAME',) and name!=Path('PS3_DISC.SFB'): continue
            if name.is_absolute() or '..' in name.parts or record.get('Symbolic Link') or record.get('Hard Link'):
                raise ValueError('The PS3 disc contains an invalid file path.')
            if record.get('Folder')!='+' and record.get('Size','').isdigit():
                files[name]=int(record['Size'])
        if files.get(PS3_BOOT,0)>0 and files.get(Path('PS3_GAME/PARAM.SFO'),0)>0:
            return fmt,files
    raise ValueError('Neither disc filesystem contains a readable PS3 game. Check the disc image.')


def run_extraction(args,output,cancel,progress,phase,total):
    if cancel is not None and cancel.is_set(): raise InterruptedError('Transfer cancelled.')
    with tempfile.TemporaryFile() as log:
        with subprocess.Popen(args,stdout=output if output is not None else log,stderr=log) as proc:
            try:
                while proc.poll() is None:
                    if progress:
                        if output is not None:
                            amount=os.fstat(output.fileno()).st_size
                        else:
                            try:
                                counters=dict(line.split(': ',1) for line in Path(f'/proc/{proc.pid}/io').read_text().splitlines())
                                amount=int(counters['wchar'])
                            except (OSError,KeyError,ValueError): amount=0
                        progress(phase,min(amount,max(0,total-1)),total)
                    if cancel is None: time.sleep(.3)
                    elif cancel.wait(.3): raise InterruptedError('Transfer cancelled.')
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try: proc.wait(3)
                    except subprocess.TimeoutExpired: proc.kill();proc.wait()
            if proc.returncode:
                log.seek(0);detail=log.read(16384).decode(errors='replace')
                reason=next((s for s in ('CRC Failed','Data Error','Unexpected end of archive','Headers Error','No space left on device') if s.lower() in detail.lower()),None)
                raise ValueError(phase+' failed'+(' — '+reason if reason else f' (7-Zip code {proc.returncode})')+'.')
            if progress: progress(phase,total,total)


def prepare(system,path,destination=None,cancel=None,progress=None):
    if system == 'nes':
        return prepare_nes(path,destination)
    validate_image(system,path)
    archived=requires_extraction(system,path)
    disc_image=system=='ps3' and path.suffix.lower()=='.iso'
    if not (archived or disc_image): return path
    st=path.stat()
    cache=destination if destination is not None else Path.home()/'Emulation/prepared'/system
    cache.mkdir(parents=True,exist_ok=True)
    key=hashlib.sha256(f'{path}:{st.st_size}:{st.st_mtime_ns}'.encode()).hexdigest()[:20]
    target=cache/key
    with (cache/(key+'.lock')).open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if (target/'entry').exists():
            local=target/(target/'entry').read_text()
            if local.is_file(): return local
            raise ValueError('The prepared game is incomplete. Remove it from Cached Games and try again.')
        size=st.st_size
        if archived:
            size,member=archive_member(system,path)
        needed=size*(2 if archived and system=='ps3' else 1)+512*1024*1024
        if shutil.disk_usage(cache).free<needed: raise ValueError(f'This title needs {needed/2**30:.1f} GiB of free space.')
        with tempfile.TemporaryDirectory(dir=cache) as temp:
            stage=Path(temp)/'game';stage.mkdir()
            image=path
            if archived:
                suffix=Path(member).suffix.lower()
                name = Path(member).name
                if system=='n3ds' and suffix=='.3ds':
                    name = str(Path(name).with_suffix('.cci'))
                image=stage/name
                with image.open('wb') as dest:
                    run_extraction(['7z','x','-so','-spd','--',str(path),member],dest,cancel,progress,'Unpacking image',size)
                if image.stat().st_size!=size: raise ValueError('The game image is incomplete.')
                validate_image(system,image)
            if system=='ps3':
                if progress: progress('Reading PS3 disc',0,0)
                fmt,files=disc_layout(image)
                args=['7z','x','-y','-t'+fmt,'-o'+str(stage),'--',str(image),'PS3_GAME/*','PS3_DISC.SFB']
                run_extraction(args,None,cancel,progress,'Extracting PS3 files',sum(files.values()))
                for name,length in files.items():
                    extracted=stage/name
                    if not extracted.is_file() or extracted.stat().st_size!=length:
                        raise ValueError(f'Incomplete PS3 disc file: {name.name}')
                entry=PS3_BOOT
                if archived: image.unlink()
            else: entry=Path(image.name)
            if cancel is not None and cancel.is_set(): raise InterruptedError('Transfer cancelled.')
            (stage/'entry').write_text(str(entry))
            os.rename(stage,target)
        return target/entry
