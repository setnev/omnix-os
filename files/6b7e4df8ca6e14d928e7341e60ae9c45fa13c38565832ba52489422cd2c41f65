"""Index the local game collection without requiring a running frontend or Steam."""
import json
import os
import re
import shlex
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass
import drives
from console_preferences import folder_path, load_preferences
from storage import Mounts, external_origin
from pathlib import Path

HOME = Path.home()
DATA = HOME / '.local/share'
ES = DATA / 'omnix-emulators/library/ES-DE'
TOOLS = DATA / 'omnix-library/bin'
CACHE = HOME / '.cache/omnix-console'
INDEX = CACHE / 'games.json'
ROMS = HOME / 'Emulation/roms'
CATALOG = DATA / 'omnix-emulators/catalog.tsv'
SKIP = {'images', 'media', 'videos', 'manuals', 'screenshots', 'covers', 'marquees', 'fanart',
        'miximages', 'downloaded_images', 'downloaded_media', 'downloaded_videos', 'artwork',
        'bios', 'patches', 'cheats', 'saves', 'system volume information', 'lost+found'}
# Foreign handheld port packages contain their own support executables and shell scripts.
# Native PC games are indexed from their installed desktop entries.
BIOS = set('cpzn1 cpzn2 decocass konamigx megaplay megatech neogeo nss pgm playch10 skns stvbios taitotz tps awbios naomi'.split())
EXTERNAL = {'emulators', 'ports', 'steam', 'windows', 'linux'}
NAMES = {'psx':'PlayStation', 'ps2':'PlayStation 2', 'ps3':'PlayStation 3', 'ps4':'PlayStation 4',
         'ps5':'PlayStation 5', 'psp':'PlayStation Portable', 'psvita':'PlayStation Vita',
         'gc':'Nintendo GameCube','n64':'Nintendo 64','nes':'Nintendo Entertainment System',
         'snes':'Super Nintendo','gb':'Game Boy','gbc':'Game Boy Color','gba':'Game Boy Advance',
         'nds':'Nintendo DS','n3ds':'Nintendo 3DS','genesis':'Sega Genesis','xbox':'Xbox',
         'xbox360':'Xbox 360','switch':'Nintendo Switch','wii':'Wii','wiiu':'Wii U'}
PACK = {'.ps3dir', '.ps3', '.ps4', '.ps5', '.wua'}
BUNDLE_FILES = {'ps3': 'PS3_GAME/USRDIR/EBOOT.BIN', 'ps4':'eboot.bin','ps5':'eboot.bin'}
GENESIS_PLUS_TITLES = {
    'college slam (usa)',
    'exodus - journey to the promised land (usa) (unl)',
    'joshua & the battle of jericho (usa) (unl)',
    'virtua racing (usa)',
}

def compatible_backend(system, path, backend):
    if system == 'atari5200' and backend == 'atari800':
        if Path(path).suffix.lower() in {'.a52', '.bin', '.zip', '.7z'}:
            return 'retrodeck-core-a5200'
    if system == 'genesis' and backend == 'blastem' and Path(path).stem.casefold() in GENESIS_PLUS_TITLES:
        return 'retrodeck-core-genesis_plus_gx'
    return backend


def clean(stem):
    stem = re.sub(r'\s*\((?:USA|Europe|Japan|World|En,|Rev |Unl\b)[^)]*\)', '', stem, flags=re.I)
    return stem.replace('_',' ').strip() or stem

def system_files(base, exts, system):
    stack = [base]
    seen = set()
    while stack:
        folder = stack.pop()
        try:
            ident = folder.stat()
            key = (ident.st_dev, ident.st_ino)
            if key in seen: continue
            seen.add(key)
            with os.scandir(folder) as entries:
                for e in entries:
                    if e.name.startswith('.') or e.name.casefold() in SKIP: continue
                    path = Path(e.path)
                    if e.is_dir():
                        if path.suffix.lower() in PACK or (system in BUNDLE_FILES and (path/BUNDLE_FILES[system]).is_file()):
                            yield path
                        else: stack.append(path)
                    elif path.suffix.lower() in exts and e.is_file():
                        yield path
        except OSError:
            continue

def metadata(system):
    file = ES/'gamelists'/system/'gamelist.xml'
    if not file.exists(): return {}
    try:
        return {str(Path(e.findtext('path'))): {k:e.findtext(k,'') for k in ('name','desc','genre','releasedate','hidden')}
                for e in ET.parse(file).findall('game') if e.findtext('path')}
    except (OSError, ET.ParseError): return {}

def media(system):
    result = {}
    for kind in ('covers','fanart','screenshots','miximages','marquees'):
        folders = (Path(__file__).parent/'artwork'/system/kind,ES/'downloaded_media'/system/kind)
        for folder in folders:
            for root, _, files in os.walk(folder):
                for name in files:
                    path = Path(root)/name
                    if path.suffix.lower() not in {'.jpg','.jpeg','.png','.webp'}: continue
                    result.setdefault(str(path.relative_to(folder).with_suffix('')), {})[kind] = str(path)
    return result

def related_tracks(paths):
    hidden = set()
    parents = {}
    for p in paths:
        if p.suffix.lower() not in {'.cue','.m3u'}: continue
        try:
            body = p.read_text(encoding='utf-8-sig',errors='replace')
            tracks = (re.findall(r'^\s*FILE\s+(?:"([^"]+)"|([^\s]+))',body,re.I|re.M) if p.suffix.lower()=='.cue'
                      else [(line.strip(),'') for line in body.splitlines() if line.strip() and not line.lstrip().startswith('#')])
            members = [p.parent / (a or b).replace('\\','/') for a,b in tracks]
            if members and all(m.is_file() for m in members):
                hidden.update(members)
                parents[p]=members[0]
        except OSError: pass
    return hidden, parents

@dataclass(frozen=True)
class ConsoleDefinition:
    name: str
    folder: Path
    backend: str
    emulator: str
    extensions: frozenset
    kind: str = ''


def console_definitions():
    kinds = {}
    if CATALOG.is_file():
        for line in CATALOG.read_text().splitlines():
            if line and not line.startswith('#'):
                key, _, _, _, kind, *_ = line.split('|')
                kinds[key] = kind
    result = {}
    for node in ET.parse(ES/'custom_systems/es_systems.xml').findall('system'):
        key = node.findtext('name')
        command = node.find('command')
        folder = node.findtext('path')
        if key in EXTERNAL or command is None or not folder:
            continue
        args = shlex.split(command.text or '')
        if len(args) != 3 or args[-1] != '%ROM%' or Path(args[0]) != TOOLS/'play':
            continue
        backend = args[1]
        extensions = set(node.findtext('extension','').lower().split())
        if key in {'ps3','xbox'}:
            extensions.update({'.7z','.zip'})
        result[key] = ConsoleDefinition(
            NAMES.get(key, node.findtext('fullname', key)),
            Path(folder.replace('%ROMPATH%', str(ROMS))),
            backend, command.get('label', backend), frozenset(extensions),
            'core' if backend.startswith('retrodeck-core-') else kinds.get(backend, ''),
        )
    return result


def collection(definitions=None, preferences=None, skip=lambda folder: False):
    subprocess.run([TOOLS/'sync-titles'], check=True,timeout=90)
    definitions = console_definitions() if definitions is None else definitions
    preferences = load_preferences() if preferences is None else preferences
    result = {}
    for k, definition in definitions.items():
        values = preferences.get(k) or {}
        override = values.get('rom_folder') if isinstance(values, dict) else None
        base = folder_path(override) if isinstance(override, str) and override else definition.folder
        if skip(base): continue
        paths = list(system_files(base,definition.extensions,k))
        if not paths: continue
        hidden, parents = related_tracks(paths)
        meta, art = metadata(k), media(k)
        games = []
        for path in paths:
            rel = path.relative_to(base)
            info = meta.get(str(rel),{})
            if k in {'mame','fbneo','atomiswave','neogeo','naomi'} and path.stem.lower() in BIOS: continue
            if k=='doom' and path.name.lower()=='prboom.wad': continue
            if k=='switch' and re.search(r'\b(?:update|DLC)\b',path.stem,re.I): continue
            if path in hidden or info.get('hidden','').lower()=='true': continue
            if k in ('ps4','ps5') and path.suffix.lower()=='.bin' and path.name.lower()!='eboot.bin': continue
            fallback = parents.get(path,path).relative_to(base)
            source = meta.get(str(fallback),{})
            info = {field: info.get(field) or source.get(field,'') for field in ('name','desc','genre','releasedate')}
            name = info.get('name') or clean(path.stem)
            if path.name.lower() in {'eboot.bin','default.xex'}: name = path.parent.name
            if k=='n3ds':
                name=re.sub(r'^3DS[0-9]+ - |\.3ds$','',name,flags=re.I)
            if k=='switch': name=re.sub(r'\s+Base$','',name,flags=re.I)
            images = art.get(str(rel.with_suffix(''))) or art.get(str(fallback.with_suffix(''))) or {}
            backend = compatible_backend(k,path,definition.backend)
            games.append(dict(name=name,path=str(path),backend=backend,genre=info.get('genre',''),
                              year=info.get('releasedate','')[:4],description=info.get('desc',''),art=images))
            if override:
                games[-1]['rom_folder'] = str(base)
        unique = {}
        for game in games:
            path=Path(game['path'])
            key=path.stem.casefold()
            if path.name.lower() in {'eboot.bin','default.xex'}: key=str(path.parent)
            prior=unique.get(key)
            if prior:
                prefer_new=Path(prior['path']).suffix.lower() in {'.zip','.7z'} and path.suffix.lower() not in {'.zip','.7z'}
                if prefer_new: prior,game=game,prior
                if game['art'] and not prior['art']:
                    prior.update({field:game[field] for field in ('art','name','description','year','genre')})
                unique[key]=prior
            else: unique[key]=game
        games=list(unique.values())
        if games: result[k] = {'name':definition.name,'games':games}
    titles = DATA/'omnix-library/titles'
    for k,name in [('linux','Linux Games'),('windows','Windows Games'),('steam','Steam Games')]:
        games = []
        art = media(k)
        for entry in (titles/k).glob('*.omnixgame'):
            spec = json.loads(entry.read_text())
            if spec.get('steam') == 'library': continue
            # BeamNG has a standalone TDF installation as well as its Steam shortcut.
            if k=='windows' and entry.stem=='BeamNG.drive' and (HOME/'Games/BeamNG.drive-TDF/runtime/run.sh').is_file():
                spec = {'command':str(HOME/'Games/BeamNG.drive-TDF/runtime/run.sh')}
            games.append(dict(name=entry.stem,path=str(entry),spec=spec,art=art.get(entry.stem,{})))
        if games: result[k]={'name':name,'games':games}
    mounts=Mounts()
    for group in result.values():
        for game in group['games']:
            try: game['external']=external_origin(game,mounts)
            except (OSError,ValueError,KeyError): pass
        group['games'].sort(key=lambda game:(game['name'].casefold(),game['path']))
    return dict(sorted(result.items(),key=lambda entry:entry[1]['name'].casefold()))

def keep_offline(result, old, gone, places, definitions, preferences):
    """The games of drives that are not there now, from the list of the last time, so that they do not disappear."""
    for key, group in old.items():
        if key not in definitions: continue
        folder = (preferences.get(key) or {}).get('rom_folder')
        folder = str(folder_path(folder)) if isinstance(folder, str) and folder else None
        have = {game['path'] for game in result.get(key, {}).get('games', [])}
        lost = []
        for game in group['games']:
            if game['path'] in have or game.get('rom_folder') != folder: continue
            if drives.drive_of(Path(game['path']).parent, places) in gone:
                lost.append({**game, 'offline': True, 'external': True})
        if lost:
            into = result.setdefault(key, {'name': group['name'], 'games': []})
            into['games'] = sorted(into['games'] + lost, key=lambda game: (game['name'].casefold(), game['path']))
    return dict(sorted(result.items(), key=lambda entry: entry[1]['name'].casefold()))


def refresh():
    CACHE.mkdir(parents=True,exist_ok=True)
    definitions = console_definitions()
    preferences = load_preferences()
    try: old = json.loads(INDEX.read_text())
    except (OSError, ValueError): old = {}
    places = {d['where'] for d in drives.configured() if d['on']}
    gone = drives.broken()
    result = collection(definitions, preferences, lambda folder: drives.drive_of(folder, places) in gone)
    if places: gone |= drives.broken()  # one may have gone while its folders were being read
    if gone: result = keep_offline(result, old, gone, places, definitions, preferences)
    tmp = INDEX.with_suffix('.'+str(os.getpid())+'.tmp')
    tmp.write_text(json.dumps(result,ensure_ascii=False)); tmp.replace(INDEX)
    return result

if __name__=='__main__':
    for k,v in refresh().items(): print(k,len(v['games']))
