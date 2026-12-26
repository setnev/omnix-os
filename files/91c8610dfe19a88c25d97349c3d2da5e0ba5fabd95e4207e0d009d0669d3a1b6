"""Settings shared by the library index, console menus and game launches."""

import json
import os
from pathlib import Path

import people
from controller_config import replace_file

PREFERENCES = Path.home() / '.config/omnix/consoles.json'

# SDL's digital button order, followed by triggers and individual stick directions.
INPUT_NAMES = (
    'south', 'east', 'west', 'north', 'select', 'guide', 'start', 'l3', 'r3',
    'lb', 'rb', 'up', 'down', 'left', 'right', 'lt', 'rt',
    'lx-', 'lx+', 'ly-', 'ly+', 'rx-', 'rx+', 'ry-', 'ry+',
    'l4', 'r4',  # back buttons: virtual 15/16 from gamepad.decode_paddles or SDL paddles
)
INPUT_INDEX = {name: index for index, name in enumerate(INPUT_NAMES)}
BINDABLE = frozenset(INPUT_NAMES) - {'guide'}
SOURCE_ONLY = frozenset({'l4', 'r4'})  # extra buttons can drive a control but are never a console control

COMMON_OPTIONS = {
    'display': ('Start games', (('default', 'Emulator default'), ('fullscreen', 'Fullscreen'), ('windowed', 'Windowed'))),
    'volume': ('Game volume', ((None, 'System volume'), *((value, f'{value}%') for value in (100, 75, 50, 25, 0)))),
    'deadzone': ('Stick dead zone', ((None, 'Emulator default'), *((value, f'{value}%') for value in (5, 10, 15, 20, 25)))),
    'stick_dpad': ('Left stick also works as D-pad', ((None, 'Emulator default'), (True, 'On'), (False, 'Off'))),
}


def load_preferences(path=None):
    """Without a path: with the button mappings of the person signed in."""
    return read_preferences(path) if path else people.merge_consoles(read_preferences(PREFERENCES))


def read_preferences(path):
    try:
        document = json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    if not isinstance(document, dict):
        return {}
    return {system: values for system, values in document.items() if isinstance(values, dict)}


def save_preferences(system, values, path=None):
    document = read_preferences(path or PREFERENCES)
    if path is None:
        path, values = PREFERENCES, people.split_consoles(system, values, document)
    if values:
        document[system] = values
    else:
        document.pop(system, None)
    replace_file(path, json.dumps(document, ensure_ascii=False, indent=2) + '\n')


def console_preferences(system):
    values = load_preferences().get(system)
    return values if isinstance(values, dict) else {}


def folder_path(value):
    path = Path(value.strip()).expanduser()
    if not path.is_absolute():
        raise ValueError('Enter an absolute folder path, starting with / or ~.')
    return Path(os.path.abspath(path))


def check_folder(value):
    path = folder_path(value)
    # Opening the folder also checks that the launcher can list its contents.
    with os.scandir(path) as entries:
        next(entries, None)
    return path


def clean_bindings(bindings):
    """Control → source pairs, plus 'l4'/'r4' → the one control each back button also presses."""
    if not isinstance(bindings, dict):
        return {}
    controls = BINDABLE - SOURCE_ONLY
    return {target: source for target, source in bindings.items()
            if (target in controls and (source is None or isinstance(source, str) and source in BINDABLE)
                or target in SOURCE_ONLY and source in controls)
            and target != source}


def title_bindings(values, key):
    """Return None for inherited controls, allowing an empty title-specific layout."""
    games = values.get('game_bindings')
    record = games.get(key) if key and isinstance(games, dict) else None
    return clean_bindings(record) if isinstance(record, dict) else None


def effective_bindings(values, key=None):
    game = title_bindings(values, key)
    return clean_bindings(values.get('bindings')) if game is None else game


def save_mapping(system, bindings, key=None):
    values = console_preferences(system)
    if key is None:
        if bindings:
            values['bindings'] = clean_bindings(bindings)
        else:
            values.pop('bindings', None)
    else:
        stored = values.get('game_bindings')
        games = stored.copy() if isinstance(stored, dict) else {}
        if bindings is None:
            games.pop(key, None)
        else:
            games[key] = clean_bindings(bindings)
        if games:
            values['game_bindings'] = games
        else:
            values.pop('game_bindings', None)
    save_preferences(system, values)
    return values


def assign_binding(bindings, target, source):
    """Exchange an existing source assignment so each control stays available.

    A back button (L4/R4) is additive: it becomes a second way to press the control, so the control's
    own button keeps working, and each back button drives one control at a time."""
    current = clean_bindings(bindings)
    if target not in BINDABLE - SOURCE_ONLY or source not in BINDABLE | {None}:
        raise ValueError('This control cannot be reassigned.')
    if source in SOURCE_ONLY:
        current[source] = target
        return clean_bindings(current)
    if source is not None:
        owner = next((key for key in INPUT_NAMES if key in BINDABLE - SOURCE_ONLY and current.get(key, key) == source), None)
        if owner and owner != target:
            current[owner] = current.get(target, target)
    current[target] = source
    return clean_bindings(current)


def extra_buttons(bindings, target):
    """The back buttons that also press this control."""
    return [name for name in sorted(SOURCE_ONLY) if clean_bindings(bindings).get(name) == target]


def input_values(buttons, axes):
    values = [float(index in buttons) for index in range(15)]
    values.extend(max(0, min(1, amount)) for amount in axes[4:6])
    for amount in axes[:4]:
        values.extend((max(0, -amount), max(0, amount)))
    values.extend((float(15 in buttons), float(16 in buttons)))
    return values


def digital_controls(values, threshold=.61):
    return {name for name, value in zip(INPUT_NAMES, values) if value >= threshold}


def transform_inputs(buttons, axes, bindings, deadzone=None):
    if not bindings and not deadzone:
        return buttons, axes
    values = input_values(buttons, axes)
    mapped = list(values)
    for target, source in bindings.items():
        if target not in SOURCE_ONLY:
            mapped[INPUT_INDEX[target]] = values[INPUT_INDEX[source]] if source is not None else 0.
    for paddle in SOURCE_ONLY & bindings.keys():
        index = INPUT_INDEX[bindings[paddle]]
        mapped[index] = max(mapped[index], values[INPUT_INDEX[paddle]])
    threshold = (deadzone or 0) / 100
    sticks = tuple(mapped[index+1] - mapped[index] for index in range(17, 25, 2))
    if threshold:
        sticks = tuple((1 if value >= 0 else -1) * max(0, abs(value)-threshold) / (1-threshold)
                       for value in sticks)
    return {index for index, value in enumerate(mapped[:15]) if value >= .55}, (*sticks, *mapped[15:17])
