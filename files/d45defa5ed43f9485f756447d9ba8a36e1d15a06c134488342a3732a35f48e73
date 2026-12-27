"""Game configs: settings for one game, on a version of it, with a patch, with a kind of controller. '' stands for any.

A config is {'id', 'key', 'serial', 'system', 'name', 'version', 'patch', 'controller', 'on', 'settings'}. All that fit are used together:
the one that says most about the game wins, setting by setting. They count above the settings of the console and change neither those nor
any file: the launcher hands them to the emulator's start (controller_runtime.py, OMNIX_GAME_CONFIG)."""
import copy
import json
import re

from console_preferences import COMMON_OPTIONS
from emulator_preferences import option_rows

VARIABLE = 'OMNIX_GAME_CONFIG'
WHEN = ('controller', 'patch', 'version')  # from the weakest to the strongest
NO_PATCH = 'None'  # a config for the game as it is, without patches
NAME = re.compile(r'(KYTY|RADV|MESA)_[A-Z0-9_]{1,60}')  # variables of the emulator and the graphics driver; none that load programs


def options(backend, kind):
    return {**COMMON_OPTIONS, **option_rows(backend, kind)}


def same_game(config, key, facts):
    """By its serial where both have one, so that a config also fits the same game on another console."""
    if config.get('key') and config['key'] == key:
        return True
    return bool(config.get('serial')) and config['serial'] == facts.get('serial') and config.get('system') == facts.get('system')


def fits(config, key, facts, controller):
    now = {'version': facts.get('version') or '', 'patch': facts.get('patch') or NO_PATCH, 'controller': controller}
    return bool(config.get('on')) and same_game(config, key, facts) and all(not config.get(w) or config[w] == now[w] for w in WHEN)


def weight(config):
    return sum(2 ** i for i, w in enumerate(WHEN) if config.get(w)), config.get('id') or 0


def settle(configs, key, facts, controller):
    """({setting: value}, [id of each config that is used])"""
    out, used = {}, []
    for config in sorted((c for c in configs if fits(c, key, facts, controller)), key=weight):
        settings = config.get('settings') or {}
        env = {**out.get('env', {}), **(settings.get('env') or {})}
        out.update(settings)
        if env:
            out['env'] = env
        used.append(config['id'])
    return out, used


def clean(settings, backend, kind):
    """Only what this emulator has and knows: a config may come from another time, or another emulator."""
    known = options(backend, kind)
    out = {k: v for k, v in settings.items() if k in known and any(v == choice and type(v) is type(choice) for choice, _ in known[k][1])}
    env = settings.get('env')
    env = {k: str(v)[:200] for k, v in env.items() if NAME.fullmatch(k)} if isinstance(env, dict) else {}
    return {**out, **({'env': env} if env else {})}


def merge(preferences, settings, backend, kind):
    """The settings of the console with those of the game above them. None: the emulator's own."""
    out = copy.deepcopy(preferences)
    for key, value in clean(settings, backend, kind).items():
        if key == 'env':
            continue
        place = out if key in COMMON_OPTIONS else out.setdefault('emulator', {}).setdefault(backend, {})
        if value is None or value == 'default':
            place.pop(key, None)
        else:
            place[key] = value
    return out


def from_environment(environ):
    try:
        got = json.loads(environ.get(VARIABLE) or '{}')
    except ValueError:
        return {}
    return got if isinstance(got, dict) else {}
