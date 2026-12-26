"""Game-only fullscreen settings for emulators without a usable launch flag."""

import os
import json
from pathlib import Path
import re
import subprocess
import tomllib

from controller_config import sections, set_keys
from game_process import window_pid

HOME = Path.home()
FLATPAK = HOME / '.var/app'
RETRODECK = FLATPAK / 'net.retrodeck.retrodeck/config'
# Flathub renamed Ryujinx to app.ryujinx.Ryujinx (Dec 2026) and left the old folder as a link; the old name for older installs
RYUJINX = next((p for p in (FLATPAK / 'app.ryujinx.Ryujinx/config/Ryujinx', FLATPAK / 'io.github.ryubing.Ryujinx/config/Ryujinx')
                if p.exists()), FLATPAK / 'app.ryujinx.Ryujinx/config/Ryujinx')

DISPLAY_SETTINGS = {
    'nestopia': (FLATPAK / 'ca._0ldsk00l.Nestopia/config/nestopia/nestopia.conf',
                 'frontend', {'v_fullscreen': '1'}),
    'snes9x': (FLATPAK / 'com.snes9x.Snes9x/config/snes9x/snes9x.conf',
               'Display', {'FullscreenOnOpen': 'true', 'ChangeDisplayResolution': 'false'}),
    'dolphin': (RETRODECK / 'dolphin-emu/Dolphin.ini', 'Display', {'Fullscreen': 'True'}),
    'primehack': (RETRODECK / 'primehack/Dolphin.ini', 'Display', {'Fullscreen': 'True'}),
    'xemu': (RETRODECK / 'xemu/xemu.toml', 'display.window', {'fullscreen_on_startup': 'true'}),
    'xenia': (HOME / '.local/share/Xenia/xenia-canary.config.toml', 'Display', {'fullscreen': 'true'}),
    'flycast': (FLATPAK / 'org.flycast.Flycast/config/flycast/emu.cfg', 'window', {'fullscreen': 'yes'}),
    'ppsspp': (RETRODECK / 'ppsspp/PSP/SYSTEM/ppsspp.ini', 'Graphics', {'GraphicsBackend': '0 (OPENGL)'}),
    'azahar': (RETRODECK / 'azahar-emu/qt-config.ini', 'UI', {'fullscreen': 'true', 'fullscreen\\default': 'false'}),
}


def fullscreen(lease, backend, windowed=False):
    if backend == 'ryujinx':
        # Avalonia's native fullscreen request can race the embedded render surface
        # on KWin/XWayland. Promote the loaded game window through KWin instead.
        presentation = {'start_fullscreen': False, 'start_no_ui': True}
        lease.change(RYUJINX / 'Config.json', 'json', presentation)
        for path in (RYUJINX / 'games').glob('*/Config.json'):
            lease.change(path, 'json', presentation)
        return
    if backend == 'melonds':
        path = RETRODECK / 'melonDS/melonDS.toml'
        text = path.read_text()
        settings = tomllib.loads(text)
        emu = settings.get('Emu', {})
        ds = settings.get('DS', {})
        if emu.get('ConsoleType', 0) == 0 and emu.get('ExternalBIOSEnable'):
            # A missing external BIOS leaves melonDS at an empty library window.
            # DS mode includes a replacement BIOS and can boot a cartridge directly.
            paths = [Path(ds.get(key, '')) for key in ('BIOS7Path', 'BIOS9Path', 'FirmwarePath')]
            if not all(p.is_file() and p.stat().st_size for p in paths):
                fields = {'ExternalBIOSEnable': 'false', 'DirectBoot': 'true'}
                lease.change(path, 'sections', {'Emu': set_keys(sections(text).get('Emu', ''), fields)})
        return
    if backend in DISPLAY_SETTINGS:
        path, section, fields = DISPLAY_SETTINGS[backend]
        document = sections(path.read_text())
        if windowed:
            opposite = {'1': '0', 'true': 'false', 'True': 'False', 'yes': 'no'}
            fields = {key: opposite[value] if 'fullscreen' in key.lower() and key != 'fullscreen\\default' else value
                      for key, value in fields.items()}
        lease.change(path, 'sections', {section: set_keys(document.get(section, ''), fields)})


RYUJINX_GAME = re.compile(r'\bRyujinx\b.* - .+\([0-9A-Fa-f]{16}\)')


def ensure_ryujinx_window_fullscreen():
    """Apply KWin fullscreen to the loaded title window when Avalonia omits it."""
    try:
        listing = subprocess.run(['wmctrl', '-lx'], capture_output=True, text=True, timeout=.8)
        for line in listing.stdout.splitlines():
            if not RYUJINX_GAME.search(line):
                continue
            window = line.split()[0]
            pid = window_pid(window)
            if not pid or os.getsid(pid) != os.getsid(0):
                continue
            state = subprocess.run(['xprop', '-id', window, '_NET_WM_STATE'],
                                   capture_output=True, text=True, timeout=.8).stdout
            if '_NET_WM_STATE_FULLSCREEN' in state:
                return True
            subprocess.run(['wmctrl', '-ir', window, '-b', 'add,fullscreen'],
                           capture_output=True, timeout=.8)
            return False
    except (OSError, subprocess.TimeoutExpired):
        pass
    return False


def game_windows(session, backend):
    listing = subprocess.run(['wmctrl', '-lxG'], capture_output=True, text=True, timeout=.8)
    for line in listing.stdout.splitlines():
        record = line.split(None, 8)
        if len(record) < 8 or backend == 'ryujinx' and (len(record) < 9 or not RYUJINX_GAME.search(record[-1])):
            continue
        window = record[0]
        pid = window_pid(window)
        if pid and os.getsid(pid) == session and int(record[4]) >= 480 and int(record[5]) >= 270:
            yield window


def apply_window_mode(session, backend, mode):
    try:
        for window in game_windows(session, backend):
            state = subprocess.run(['xprop', '-id', window, '_NET_WM_WINDOW_TYPE', '_NET_WM_STATE'],
                                   capture_output=True, text=True, timeout=.8).stdout
            if '_NET_WM_WINDOW_TYPE_DIALOG' in state or '_NET_WM_WINDOW_TYPE_UTILITY' in state:
                continue
            fullscreen = '_NET_WM_STATE_FULLSCREEN' in state
            if fullscreen != (mode == 'fullscreen'):
                change = 'remove,fullscreen' if mode == 'windowed' else 'add,fullscreen'
                subprocess.run(['wmctrl', '-ir', window, '-b', change], capture_output=True, timeout=.8, check=True)
            if mode == 'windowed' and '_NET_WM_STATE_MAXIMIZED_' in state:
                subprocess.run(['wmctrl', '-ir', window, '-b', 'remove,maximized_vert,maximized_horz'],
                               capture_output=True, timeout=.8)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass


def apply_volume(session, volume, configured):
    try:
        listing = subprocess.run(['pactl', '-f', 'json', 'list', 'sink-inputs'],
                                 capture_output=True, text=True, timeout=1, check=True)
        for stream in json.loads(listing.stdout):
            index = stream['index']
            properties = stream.get('properties', {})
            if index in configured:
                continue
            owned = properties.get('omnix.session') == str(session)
            if not owned:
                try:
                    owned = os.getsid(int(properties.get('application.process.id', '0'))) == session
                except (OSError, ValueError):
                    continue
            if owned:
                subprocess.run(['pactl', 'set-sink-input-volume', str(index), f'{volume}%'],
                               timeout=.8, capture_output=True, check=True)
                configured.add(index)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        pass
