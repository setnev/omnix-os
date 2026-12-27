"""Keep the selected controllers and temporary emulator settings alive for one game."""

import argparse
from contextlib import nullcontext
import fcntl
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

from controller_adapters import ADAPTERS
import gameconfig
from console_preferences import console_preferences, effective_bindings, title_bindings
from controller_bridge import ControllerBridge, short_turns
from controller_config import ConfigLease
from controller_slots import automatic_limit, default_assignments, load_assignments, player_limit, scan_controllers
from emulator_preferences import apply_graphics, graphics_values
import fits
from game_display import apply_volume, apply_window_mode, ensure_ryujinx_window_fullscreen, fullscreen
from guide_input import VARIABLE
import memory
from touch_controls import TouchControls

STATE = Path.home() / '.local/state/omnix/controllers'
BACKENDS = (*ADAPTERS, 'generic')


def recover_orphaned_settings():
    if not STATE.is_dir():
        return
    try:
        with (STATE / 'launch.lock').open('a') as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            for backend in BACKENDS:
                ConfigLease(STATE / (backend + '.json')).recover()
    except BlockingIOError:
        # A running game still owns its controller settings.
        return
    except (OSError, ValueError, KeyError) as error:
        print(f'Could not restore emulator input settings: {error}', file=sys.stderr, flush=True)


def emulator_processes():
    session = os.getpid()
    if os.getsid(0) != session:
        return []
    processes = []
    for path in Path('/proc').iterdir():
        if not path.name.isdecimal() or int(path.name) == session:
            continue
        pid = int(path.name)
        try:
            if os.getsid(pid) == session and (path / 'stat').read_text().rsplit(')', 1)[1].split()[0] != 'Z':
                processes.append(pid)
        except (OSError, IndexError):
            pass
    return processes


def finish_child(child):
    # Flatpak can leave a bubblewrap child in a separate process group in our session.
    for sig in (signal.SIGTERM, signal.SIGKILL):
        processes = set(emulator_processes())
        if child.poll() is None:
            processes.add(child.pid)
        for pid in processes:
            try:
                os.kill(pid, sig)
            except ProcessLookupError:
                pass
        deadline = time.monotonic() + 1.5
        while (child.poll() is None or emulator_processes()) and time.monotonic() < deadline:
            time.sleep(.05)
    return child.wait()


def monitor_emulator(child, finished, session, backend, display, volume):
    find_switch_window = backend == 'ryujinx' and display == 'default'
    window_scan_until = time.monotonic() + 45
    streams = set()
    while child.poll() is None and not finished.is_set():
        scanning = time.monotonic() < window_scan_until
        if find_switch_window:
            find_switch_window = not ensure_ryujinx_window_fullscreen()
        elif display in ('fullscreen', 'windowed') and scanning:
            apply_window_mode(session, backend, display)
        if volume is not None:
            apply_volume(session, volume, streams)
        elif not (find_switch_window or scanning and display in ('fullscreen', 'windowed')):
            return
        finished.wait(1.2 if scanning else 3)


def run_emulator(command, done, backend, bridge=None, overrides=None, display='default', volume=None):
    env = {**os.environ, 'OMNIX_CONTROLLER_BACKEND': backend,
           **(bridge.environment() if bridge else {}), **(overrides or {})}
    session = os.getsid(0)
    if type(volume) is int and volume in (0, 25, 50, 75, 100):
        env['PULSE_PROP'] = (env.get('PULSE_PROP', '') + f' omnix.session={session}').strip()
    else:
        volume = None
    child = subprocess.Popen(command, env=env)
    memory.first_to_go(child.pid)
    monitor = None
    finished = threading.Event()
    try:
        if backend == 'ryujinx' or volume is not None or display != 'default':
            monitor = threading.Thread(target=monitor_emulator,
                                       args=(child, finished, session, backend, display, volume),
                                       name='game-presentation', daemon=True)
            monitor.start()
        if bridge:
            short_turns()
            bridge.keep_in_memory()  # after the game has started: what it starts is never kept
        with (TouchControls() if bridge and bridge.touch else nullcontext()) as touch:
            while child.poll() is None and not done.wait(.01 if bridge else .1):
                if bridge:
                    bridge.update()
                if touch:
                    touch.update(*bridge.touch_input)
    finally:
        finished.set()
        if monitor:
            monitor.join(2)
        code = finish_child(child)
    return code


def launch(system, backend, command):
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / 'launch.lock').open('a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        config = ConfigLease(STATE / (backend + '.json'))
        config.recover()
        done = threading.Event()
        signal.signal(signal.SIGTERM, lambda *_: done.set())
        signal.signal(signal.SIGINT, lambda *_: done.set())
        saved = load_assignments().get(system, {})
        emulator = os.environ.get('OMNIX_EMULATOR', backend)
        kind = os.environ.get('OMNIX_EMULATOR_KIND', '')
        preferences = gameconfig.merge(console_preferences(system), gameconfig.from_environment(os.environ), emulator, kind)
        display = preferences.get('display')
        if display not in ('fullscreen','windowed'):
            display = 'default'
        volume = preferences.get('volume')
        graphics = graphics_values(preferences, emulator, kind)
        key = os.environ.get('OMNIX_TITLE_ID')
        game_override = title_bindings(preferences, key) is not None
        bindings = effective_bindings(preferences, key)
        deadzone = preferences.get('deadzone')
        if deadzone not in (5, 10, 15, 20, 25):
            deadzone = None
        stick_dpad = preferences.get('stick_dpad', backend in {'nestopia', 'snes9x', 'melonds'})

        def run(bridge=None, overrides=None):
            fullscreen(config, backend, windowed=display == 'windowed')
            graphics_env = apply_graphics(config, emulator, kind, graphics)
            launch_env = {**(overrides or {}), **graphics_env, 'OMNIX_DISPLAY': display}
            return run_emulator(command, done, backend, bridge, launch_env, display, volume)

        try:
            if saved.get('_native') and not game_override:
                return run()
            if backend == 'generic' and not (game_override or bindings or deadzone or stick_dpad):
                return run()
            limit = player_limit(system, backend) or 2
            without = os.environ.get(fits.LEAVE_OUT, '').split()  # they have too few buttons for this console
            assignments = {port: record for port, record in saved.items() if port.isdecimal() and int(port) <= limit
                           and record['key'] not in without}
            automatic = not assignments
            if automatic:
                assignments = default_assignments([pad for pad in scan_controllers() if pad.key not in without], automatic_limit(system, backend) or limit,
                                                   os.environ.get('OMNIX_ACTIVE_PAD', ''))
                if not assignments:
                    assignments = {'1': {'key': None}}
            with ControllerBridge(assignments, contiguous=backend in {'xenia', 'shadps4', 'kyty', 'blastem'},
                                  automatic=automatic, stick_dpad=stick_dpad,
                                  touch=backend if backend in {'melonds', 'azahar'} else None,
                                  bindings=bindings, deadzone=deadzone,
                                  gate=os.environ.get(VARIABLE), backend=backend, digital=fits.digital(system, backend)) as bridge:
                try:
                    overrides = ADAPTERS[backend](config, bridge.players, system) if backend in ADAPTERS else {}
                except (OSError, ValueError, KeyError) as error:
                    if not automatic or bindings or game_override:
                        raise
                    print(f'Automatic controller mapping unavailable for {backend}: {error}', file=sys.stderr, flush=True)
                    config.recover()
                else:
                    return run(bridge, overrides)
            return run()
        finally:
            config.recover()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('system')
    parser.add_argument('backend', choices=BACKENDS)
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not args.command:
        parser.error('a game command is required')
    try:
        code = launch(args.system, args.backend, args.command)
        return code if code >= 0 else 128 - code
    except (OSError, ValueError, KeyError) as error:
        print(f'Controller assignment failed: {error}', file=sys.stderr, flush=True)
        return 78


if __name__ == '__main__':
    sys.exit(main())
