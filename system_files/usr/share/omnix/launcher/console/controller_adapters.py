"""Translate player slots to the emulator's own input configuration."""

from copy import deepcopy
import json
import os
from pathlib import Path
import re
import tomllib
import uuid
from xml.etree import ElementTree

from controller_config import section_content, sections, set_keys
from controller_slots import RETROARCH_SYSTEMS
from motion import PORT as MOTION_PORT

MOTION_NAME = 'Omnix'
CEMU_MOTION = ('<controller><api>DSUController</api><uuid>{slot}</uuid><display_name>Controller {slot}</display_name>'
               '<motion>true</motion>' + ''.join(f'<{part}><deadzone>0.25</deadzone><range>1</range></{part}>'
                                                for part in ('axis', 'rotation', 'trigger'))
               + f'<ip>127.0.0.1</ip><port>{MOTION_PORT}</port><mappings /></controller>')

HOME = Path.home()
RETRODECK = HOME / '.var/app/net.retrodeck.retrodeck/config'
# Flathub renamed Ryujinx to app.ryujinx.Ryujinx (Dec 2026) and left the old folder as a link; the old name for older installs
RYUJINX = next((p for p in (HOME / '.var/app/app.ryujinx.Ryujinx/config/Ryujinx', HOME / '.var/app/io.github.ryubing.Ryujinx/config/Ryujinx')
                if p.exists()), HOME / '.var/app/app.ryujinx.Ryujinx/config/Ryujinx')
SUPER_MARIO_PARTY_ID = '010036b0034e4000'

SWITCH_LEFT = {
    'button_minus': 'Back', 'button_l': 'LeftShoulder', 'button_zl': 'LeftTrigger',
    'button_sl': 'LeftShoulder', 'button_sr': 'RightShoulder',
    'dpad_up': 'DpadUp', 'dpad_down': 'DpadDown', 'dpad_left': 'DpadLeft', 'dpad_right': 'DpadRight',
}
SWITCH_RIGHT = {
    'button_plus': 'Start', 'button_r': 'RightShoulder', 'button_zr': 'RightTrigger',
    'button_sl': 'LeftShoulder', 'button_sr': 'RightShoulder',
    'button_a': 'B', 'button_b': 'A', 'button_x': 'Y', 'button_y': 'X',
}


def switch_stick(side):
    return {
        'joystick': side, 'stick_button': side + 'Stick', 'invert_stick_x': False,
        'invert_stick_y': False, 'rotate90_cw': False,
    }


def switch_default():
    return {
        'version': 1, 'backend': 'GamepadSDL2', 'controller_type': 'ProController',
        'left_joycon': SWITCH_LEFT.copy(), 'right_joycon': SWITCH_RIGHT.copy(),
        'left_joycon_stick': switch_stick('Left'), 'right_joycon_stick': switch_stick('Right'),
        'deadzone_left': .1, 'deadzone_right': .1, 'range_left': 1, 'range_right': 1,
        'trigger_threshold': .5,
        'motion': {'motion_backend': 'GamepadDriver', 'enable_motion': False,
                   'sensitivity': 100, 'gyro_deadzone': 1},
        'rumble': {'enable_rumble': False, 'strong_rumble': 1, 'weak_rumble': 1},
    }


# What a Switch controller is in Ryujinx: the same as in the player's hands
SWITCH_TYPES = {'pair': 'JoyconPair', 'left': 'JoyconLeft', 'right': 'JoyconRight', 'pro': 'ProController',
                'retro': 'ProController'}
TAKES = 'OMNIX_SWITCH_TAKES'  # the types that the game accepts, as far as it is known (fits.Styles)
# A whole controller in a game for single Joy-Cons: a Joy-Con (R) held sideways, its buttons where they lie on that
SOLO = {'right_joycon': {'button_plus': 'Start', 'button_r': 'LeftTrigger', 'button_zr': 'RightTrigger',
                         'button_sl': 'LeftShoulder', 'button_sr': 'RightShoulder',
                         'button_a': 'A', 'button_b': 'X', 'button_x': 'B', 'button_y': 'Y'},
        'right_joycon_stick': switch_stick('Left')}


def play_as(kind, takes):
    """What a controller is in a Switch game that accepts these types (empty: not known), or None when it cannot be played
    with it. kind: that of nintendo.py; everything else is a whole controller, which can stand in for the others."""
    ways = {'left': ('JoyconLeft',), 'right': ('JoyconRight',), 'pair': ('JoyconPair', 'ProController')}.get(
        kind, ('ProController', 'JoyconPair', 'JoyconRight'))
    return next((way for way in ways if way in takes), None) if takes else ways[0]


# A Joy-Con alone comes upright from the bridge (nintendo.alone_upright): SL and SR sit on the other side's buttons
ALONE = {
    'left': {'left_joycon': {**SWITCH_LEFT, 'button_sl': 'RightShoulder', 'button_sr': 'RightTrigger'}},
    'right': {'right_joycon': {**SWITCH_RIGHT, 'button_sl': 'LeftShoulder', 'button_sr': 'LeftTrigger'}},
    'pair': {'left_joycon': {**SWITCH_LEFT, 'button_sl': 'Unbound', 'button_sr': 'Unbound'},
             'right_joycon': {**SWITCH_RIGHT, 'button_sl': 'Unbound', 'button_sr': 'Unbound'}},
}


def switch_controller(value, pad):
    """A Switch controller as itself: its own type, its own buttons, and the motion of each Joy-Con."""
    value['controller_type'] = SWITCH_TYPES[pad.kind]
    for part, buttons in ALONE.get(pad.kind, {}).items():
        value[part] = dict(buttons)
    value['left_joycon_stick'] = switch_stick('Left')
    value['right_joycon_stick'] = switch_stick('Right')
    if pad.slot is not None:
        pair = pad.kind == 'pair'
        value['motion'] = {'motion_backend': 'CemuHook', 'slot': pad.alt_slot if pair and pad.alt_slot is not None else pad.slot,
                           'alt_slot': pad.slot, 'mirror_input': pair and pad.alt_slot is None,
                           'dsu_server_host': '127.0.0.1', 'dsu_server_port': MOTION_PORT, 'sensitivity': 100,
                           'gyro_deadzone': 1, 'enable_motion': True}
    return value


def ryujinx_id(guid):
    # Ryujinx removes SDL's mapping CRC and formats the remaining bytes as a .NET Guid.
    raw = bytearray.fromhex(guid)
    raw[2:4] = b'\0\0'
    return '0-' + str(uuid.UUID(bytes_le=bytes(raw)))


def left_over(entry):
    """An entry that Omnix wrote for a Joy-Con and that stayed there: it must not decide what the next controller is."""
    return bool(entry) and str(entry.get('name', '')).startswith('Omnix Player') and entry.get('controller_type') != 'ProController'


def switch_inputs(existing, players, game_profile=False, takes=()):
    indexed = {x.get('player_index'): x for x in existing if isinstance(x, dict)}
    indexed = {port: entry for port, entry in indexed.items() if not left_over(entry)}
    primary = indexed.get('Player1', {})
    shared_joycon = primary if (game_profile and primary.get('controller_type') in
                                {'JoyconLeft', 'JoyconRight'}) else None
    result = []
    for port, pad in sorted(players.items()):
        player = f'Player{port}'
        template = indexed.get(player) or shared_joycon
        if template and template.get('backend') == 'GamepadSDL2':
            value = deepcopy(template)
        else:
            value = switch_default()
        value.update(id=ryujinx_id(pad.guid), name=f'{pad.name} (0)', player_index=player)
        if pad.rumble:
            value['rumble'] = {'strong_rumble': 1, 'weak_rumble': 1, **(value.get('rumble') or {}), 'enable_rumble': True}
        kind = getattr(pad, 'kind', '')
        if kind in SWITCH_TYPES:
            value = switch_controller(value, pad)
        elif pad.motion is not None:
            value['motion'] = {'motion_backend': 'CemuHook', 'slot': port - 1, 'alt_slot': port - 1, 'mirror_input': False,
                               'dsu_server_host': '127.0.0.1', 'dsu_server_port': MOTION_PORT, 'sensitivity': 100,
                               'gyro_deadzone': 1, 'enable_motion': True}
        way = play_as(kind, takes)
        if takes and way and kind not in ('left', 'right') and value['controller_type'] not in takes:
            value['controller_type'] = way
            if way == 'JoyconRight':
                value.update(deepcopy(SOLO))
        result.append(value)
    return result


def ryujinx(settings, players, system):
    profiles = [RYUJINX / 'Config.json', *sorted((RYUJINX / 'games').glob('*/Config.json'))]
    if not profiles[0].is_file():
        raise OSError('Ryujinx has to be opened once before assigning controllers.')
    takes = tuple(filter(None, os.environ.get(TAKES, '').split(',')))
    for path in profiles:
        original = json.loads(path.read_text())
        prior = original.get('input_config', [])
        if path != profiles[0] and original.get('use_input_global_config'):
            # This game's settings already inherit its controller layout.
            continue
        inputs = switch_inputs(prior, players, game_profile=path != profiles[0], takes=takes)
        if path.parent.name.casefold() == SUPER_MARIO_PARTY_ID:
            for profile in inputs:
                buttons = profile.get('right_joycon', {})
                face_order = tuple(buttons.get(f'button_{label}') for label in 'abxy')
                if (profile.get('controller_type') == 'JoyconRight'
                        and face_order in {('Y', 'A', 'B', 'X'), ('X', 'A', 'B', 'Y')}):
                    # A sits at the bottom and B sits on the left with the SL/SR edge on top.
                    buttons.update(button_a='A', button_b='X', button_y='Y')
        settings.change(path, 'json', {'input_config': inputs})
    return []


def rpcs3_input(existing, prototype, players):
    changes = {}
    for port in range(1, 8):
        key = f'Player {port} Input'
        if port not in players:
            changes[key] = {'Handler': 'Null', 'Device': ''}
            continue
        saved = existing.get(key, {})
        config = deepcopy(saved if isinstance(saved, dict) and saved.get('Handler') == 'SDL' else prototype)
        config.update({'Handler': 'SDL', 'Device': f'{players[port].name} 1', 'Buddy Device': ''})
        changes[key] = config
    return changes


def rpcs3(settings, players, system):
    import yaml

    root = RETRODECK / 'rpcs3/input_configs'
    default = root / 'global/Default.yml'
    if not default.is_file():
        raise OSError('RPCS3 has to be opened once before assigning controllers.')
    baseline = yaml.safe_load(default.read_text())
    prototype = next((value for value in baseline.values()
                      if isinstance(value, dict) and value.get('Handler') == 'SDL'),
                     {'Handler': 'SDL'})
    for path in sorted(root.glob('*/*.yml')):
        current = yaml.safe_load(path.read_text())
        if not isinstance(current, dict) or not any(key.startswith('Player ') for key in current):
            continue
        settings.change(path, 'yaml', rpcs3_input(current, prototype, players))
    return []


def dolphin(settings, players, system):
    root = RETRODECK / ('primehack' if system == 'primehack' else 'dolphin-emu')
    if system == 'gc':
        path = root / 'GCPadNew.ini'
        core = root / 'Dolphin.ini'
        section = sections(core.read_text()).get('Core', '')
        devices = {f'SIDevice{port - 1}': '6' if port in players else '0' for port in range(1, 5)}
        settings.change(core, 'sections', {'Core': set_keys(section, devices)})
        prefix = 'GCPad'
    else:
        path = root / 'WiimoteNew.ini'
        prefix = 'Wiimote'
        if any(pad.motion is not None for pad in players.values()):
            server = root / 'DSUClient.ini'
            body = sections(server.read_text()).get('Server', '') if server.is_file() else ''
            settings.change(server, 'sections', {'Server': set_keys(body, {
                'Enabled': 'True', 'Entries': f'{MOTION_NAME}:127.0.0.1:{MOTION_PORT};'})})
    document = sections(path.read_text())
    changes = {}
    for port in range(1, 5):
        pad = players.get(port)
        section = f'{prefix}{port}'
        fields = {'Device': f'evdev/0/{pad.name}' if pad else ''}
        body = document.get(section, '')
        if prefix == 'Wiimote':
            fields['Source'] = '1' if pad else '0'
            if pad:
                # Standard gamepads use the right stick for the emulated pointer.
                body = document['Wiimote1']
                fields.update({'IR/Up': '`Axis 4-`', 'IR/Down': '`Axis 4+`',
                               'IR/Left': '`Axis 3-`', 'IR/Right': '`Axis 3+`'})
                if pad.rumble:
                    fields['Rumble/Motor'] = 'Strong'
                if pad.motion is not None:
                    # Tilting, twisting and swinging the controller; the pointer stays on the right stick.
                    device = f'DSUClient/{pad.motion}/{MOTION_NAME}'
                    fields['IMUIR/Enabled'] = 'False'
                    for group, names in (('IMUAccelerometer', ('Up', 'Down', 'Left', 'Right', 'Forward', 'Backward')),
                                         ('IMUGyroscope', ('Pitch Up', 'Pitch Down', 'Roll Left', 'Roll Right', 'Yaw Left',
                                                           'Yaw Right'))):
                        sensor = 'Accel' if group == 'IMUAccelerometer' else 'Gyro'
                        fields.update({f'{group}/{name}': f'`{device}:{sensor} {name}`' for name in names})
            if pad and getattr(pad, 'kind', ''):
                fields.update(wii_remote(pad))
        elif pad and 'Buttons/A' not in body:
            body = document['GCPad1']
        changes[section] = set_keys(body, fields)
    settings.change(path, 'sections', changes)


# The player pad's buttons as Dolphin names them. evdev calls the button on the left NORTH and the one on top WEST.
SOUTH, EAST, LEFT, TOP = '`SOUTH`', '`EAST`', '`NORTH`', '`WEST`'
ZL, ZR = '`Full Axis 2+`', '`Full Axis 5+`'
IMU = (('IMUAccelerometer', 'Accel', ('Up', 'Down', 'Left', 'Right', 'Forward', 'Backward')),
       ('IMUGyroscope', 'Gyro', ('Pitch Up', 'Pitch Down', 'Roll Left', 'Roll Right', 'Yaw Left', 'Yaw Right')))


def wii_remote(pad):
    """A Switch controller as the Wii's own: two Joy-Cons or a Pro Controller are a Wii Remote and Nunchuk, pointing with
    the right Joy-Con's (or the Pro Controller's) gyroscope; one Joy-Con alone is a Wii Remote held sideways."""
    dpad = {'D-Pad/Up': '`Axis 7-`', 'D-Pad/Down': '`Axis 7+`', 'D-Pad/Left': '`Axis 6-`', 'D-Pad/Right': '`Axis 6+`'}
    moving = pad.motion is not None
    if pad.kind in ('left', 'right'):
        fields = {'Extension': 'None', 'Options/Sideways Wiimote': 'True', 'Options/Upright Wiimote': 'False',
                  'Buttons/1': SOUTH, 'Buttons/2': EAST, 'Buttons/A': TOP, 'Buttons/B': f'{LEFT} | `TR`',
                  'Buttons/-': '`TL`', 'Buttons/+': '`START`', 'Buttons/Home': '`THUMBL`',
                  'D-Pad/Up': '`Axis 1-` | `Axis 7-`', 'D-Pad/Down': '`Axis 1+` | `Axis 7+`',
                  'D-Pad/Left': '`Axis 0-` | `Axis 6-`', 'D-Pad/Right': '`Axis 0+` | `Axis 6+`',
                  'IMUIR/Enabled': 'False', 'Shake/X': '', 'Shake/Y': '', 'Shake/Z': '',
                  **{f'Tilt/{side}': '' for side in ('Forward', 'Backward', 'Left', 'Right')}}
    else:
        fields = {'Extension': 'Nunchuk', 'Options/Sideways Wiimote': 'False', 'Options/Upright Wiimote': 'False',
                  'Buttons/A': EAST, 'Buttons/B': f'{ZR} | {SOUTH}', 'Buttons/1': LEFT, 'Buttons/2': TOP,
                  'Buttons/-': '`SELECT`', 'Buttons/+': '`START`', 'Buttons/Home': '`THUMBR`', **dpad,
                  'Shake/X': '`TR`', 'Shake/Y': '`TR`', 'Shake/Z': '`TR`',
                  'Nunchuk/Buttons/C': '`TL`', 'Nunchuk/Buttons/Z': ZL,
                  'Nunchuk/Stick/Up': '`Axis 1-`', 'Nunchuk/Stick/Down': '`Axis 1+`',
                  'Nunchuk/Stick/Left': '`Axis 0-`', 'Nunchuk/Stick/Right': '`Axis 0+`',
                  'Nunchuk/Shake/X': '`THUMBL`', 'Nunchuk/Shake/Y': '`THUMBL`', 'Nunchuk/Shake/Z': '`THUMBL`',
                  **{f'Tilt/{side}': '' for side in ('Forward', 'Backward', 'Left', 'Right')}}
        if moving:
            # point with the gyroscope; Left stick in recentres it
            fields.update({'IMUIR/Enabled': 'True', 'IMUIR/Recenter': '`THUMBL`', 'Nunchuk/Shake/X': '',
                           'Nunchuk/Shake/Y': '', 'Nunchuk/Shake/Z': '',
                           **{f'IR/{side}': '' for side in ('Up', 'Down', 'Left', 'Right')}})
        if pad.alt_motion is not None:
            device = f'DSUClient/{pad.alt_motion}/{MOTION_NAME}'
            fields.update({f'Nunchuk/IMUAccelerometer/{name}': f'`{device}:Accel {name}`'
                           for name in IMU[0][2]})
    if moving:
        device = f'DSUClient/{pad.motion}/{MOTION_NAME}'
        for group, sensor, names in IMU:
            fields.update({f'{group}/{name}': f'`{device}:{sensor} {name}`' for name in names})
    return fields


def sony_pads(settings, players, system):
    ps2 = system == 'ps2'
    path = RETRODECK / ('PCSX2/inis/PCSX2.ini' if ps2 else 'duckstation/settings.ini')
    document = sections(path.read_text())
    changes = {'InputSources': set_keys(document.get('InputSources', ''), {'SDL': 'true'})}
    multitap = max(players) > 2
    if multitap:
        # Both emulators keep the two original ports at Pad1 and Pad2.
        pad_sections = (1, 3, 4, 5)
    else:
        pad_sections = (1, 2)
    if ps2:
        changes['Pad'] = set_keys(document.get('Pad', ''), {
            'MultitapPort1': str(multitap).lower(), 'MultitapPort2': 'false',
        })
    else:
        changes['ControllerPorts'] = set_keys(document.get('ControllerPorts', ''), {
            'MultitapMode': 'Port1Only' if multitap else 'Disabled',
        })
    indices = {port: index for index, port in enumerate(players)}
    used = {}
    for port, section_number in enumerate(pad_sections, 1):
        if port not in players:
            continue
        section = f'Pad{section_number}'
        source = document.get(section, '')
        if 'SDL-' not in source:
            source = document['Pad1']
        used[section] = re.sub(r'SDL-\d+/', f'SDL-{indices[port]}/', source)
        if players[port].rumble and 'LargeMotor' not in source:
            used[section] = set_keys(used[section], {f'{motor}Motor': f'SDL-{indices[port]}/{motor}Motor'
                                                     for motor in ('Large', 'Small')})
    changes.update({f'Pad{i}': used.get(f'Pad{i}', '\nType = None\n\n') for i in range(1, 9)})
    settings.change(path, 'sections', changes)


def cemu(settings, players, system):
    root = RETRODECK / 'Cemu/controllerProfiles'
    for port in range(1, 9):
        path = root / f'controller{port - 1}.xml'
        pad = players.get(port)
        if not pad:
            if path.is_file():
                settings.replace(path, '<?xml version="1.0" encoding="UTF-8"?>\n<emulated_controller/>\n')
            continue
        profile = root / ('SteamInput-P1.xml' if port == 1 else f'SteamInput-P{port}.xml')
        tree = ElementTree.parse(path if path.is_file() else profile).getroot()
        controllers = tree.findall('controller')
        if not controllers or controllers[0].findtext('api') != 'SDLController':
            tree = ElementTree.parse(profile).getroot()
            controllers = tree.findall('controller')
        profile_marker = tree.find('profile')
        if profile_marker is not None:
            tree.remove(profile_marker)
        controller, *others = controllers
        for extra in others:
            tree.remove(extra)
        controller.find('uuid').text = f'0_{pad.guid}'
        controller.find('display_name').text = pad.name
        if pad.rumble:
            rumble = controller.find('rumble')
            if rumble is None:
                rumble = ElementTree.SubElement(controller, 'rumble')
            rumble.text = '1'
        if pad.motion is not None:
            tree.insert(list(tree).index(controller), ElementTree.fromstring(CEMU_MOTION.format(slot=port - 1)))
        ElementTree.indent(tree)
        settings.replace(path, ElementTree.tostring(tree, encoding='unicode', xml_declaration=True))


def xemu(settings, players, system):
    path = RETRODECK / 'xemu/xemu.toml'
    document = sections(path.read_text())
    bindings = {}
    for port in range(1, 5):
        pad = players.get(port)
        bindings[f'port{port}'] = repr(pad.guid if pad else '')
        bindings[f'port{port}_driver'] = repr('usb-xbox-gamepad' if pad else '')
    changes = {
        'input': set_keys(document.get('input', ''), {'auto_bind': 'false'}),
        'input.bindings': set_keys(document.get('input.bindings', ''), bindings),
    }
    tomllib.loads(section_content({**document, **changes}))
    settings.change(path, 'sections', changes)


def xenia(settings, players, system):
    path = HOME / '.local/share/Xenia/xenia-canary.config.toml'
    section = 'HID'
    document = sections(path.read_text())
    settings.change(path, 'sections', {section: set_keys(document.get(section, ''), {
        'hid': '"sdl"', 'keyboard_mode': '0',
    })})


def shadps4(settings, players, system):
    # shadPS4 associates the ordered SDL devices with its local users.
    path = HOME / '.var/app/net.shadps4.shadPS4/data/shadPS4/users.json'
    profiles = json.loads(path.read_text())['Users']['user']
    indices = {profile['player_index'] for profile in profiles}
    if not set(range(1, max(players) + 1)).issubset(indices):
        raise ValueError('shadPS4 needs a local user profile for each player in the order.')


def vita3k(settings, players, system):
    """Use Vita3K's standard SDL bindings on the virtual Player 1 controller."""


def kyty(settings, players, system):
    path = HOME / '.config/Kyty/Kyty.ini'
    document = sections(path.read_text())
    global_settings = 'GlobalConfiguration'
    fields = {'controller_keyboard_player': '0'}
    changes = {global_settings: set_keys(document.get(global_settings, ''), fields)}
    games = document.get('GameConfigurations', '')
    if games:
        by_title = {key: '0' for key in re.findall(r'^([^=\s]+\\controller_keyboard_player)\s*=', games, re.M)}
        if by_title:
            changes['GameConfigurations'] = set_keys(games, by_title)
    settings.change(path, 'sections', changes)


def rmg(settings, players, system):
    path = HOME / '.var/app/com.github.Rosalie241.RMG/config/RMG/mupen64plus.cfg'
    document = sections(path.read_text())
    changes = {}
    base = "Rosalie's Mupen GUI - Input Plugin Profile "
    buttons = {'A': 0, 'B': 2, 'Start': 6, 'DpadUp': 11, 'DpadDown': 12,
               'DpadLeft': 13, 'DpadRight': 14, 'LeftShoulder': 9, 'RightShoulder': 10}
    axes = {'CButtonUp': (3, 0), 'CButtonDown': (3, 1), 'CButtonLeft': (2, 0), 'CButtonRight': (2, 1),
            'AnalogStickUp': (1, 0), 'AnalogStickDown': (1, 1),
            'AnalogStickLeft': (0, 0), 'AnalogStickRight': (0, 1), 'ZTrigger': (4, 1)}
    bindings = {}
    for name, (kind, code, direction) in {
        **{name: (0, code, 0) for name, code in buttons.items()},
        **{name: (1, code, pos) for name, (code, pos) in axes.items()},
    }.items():
        bindings.update({f'{name}_Name': json.dumps(name), f'{name}_InputType': json.dumps(str(kind)),
                         f'{name}_Data': json.dumps(str(code)), f'{name}_ExtraData': json.dumps(str(direction))})
    for port in range(1, 5):
        pad = players.get(port)
        section = f'{base}{port - 1}'
        fields = {'PluggedIn': 'True' if pad else 'False', 'UseProfile': '""'}
        if pad:
            fields.update({'DeviceType': '4', 'DeviceName': json.dumps(pad.name),
                           'DeviceGuid': json.dumps(f'{pad.guid}/0'), 'DevicePath': json.dumps(pad.pad.device.path),
                           'DeviceSerial': '""'})
        profiles = [section, *(key for key in document if key.startswith(section + ' Game '))]
        for key in profiles:
            current = document.get(key, '')
            defaults = {} if pad is None or 'A_InputType' in current else {
                **bindings, 'Deadzone': '15', 'Sensitivity': '100', 'Pak': '0',
            }
            changes[key] = set_keys(current, {**defaults, **fields})
    settings.change(path, 'sections', changes)


def flycast(settings, players, system):
    path = HOME / '.var/app/org.flycast.Flycast/config/flycast/emu.cfg'
    document = sections(path.read_text())
    # Flycast's SDL joystick IDs start at zero and follow launch-time enumeration.
    fields = {f'maple_sdl_joystick_{i}': str(port - 1) for i, port in enumerate(players)}
    if system == 'dreamcast':
        fields.update({f'device{port}': '0' if port in players else '10' for port in range(1, 5)})
    settings.change(path, 'sections', {'input': set_keys(document.get('input', ''), fields)})


def snes9x(settings, players, system):
    path = HOME / '.var/app/com.snes9x.Snes9x/config/snes9x/snes9x.conf'
    document = sections(path.read_text())
    changes = {'Input': set_keys(document.get('Input', ''), {
        'ControllerPort0': 'joypad' if 1 in players else 'none',
        'ControllerPort1': 'multitap' if max(players) > 2 else 'joypad' if 2 in players else 'none',
    })}
    faces = {'A': 1, 'B': 0, 'X': 3, 'Y': 2, 'L': 4, 'R': 5, 'Select': 6, 'Start': 7}
    directions = {'Up': '6 +', 'Down': '6 -', 'Left': '7 -', 'Right': '7 +'}
    indices = {port: index for index, port in enumerate(players, 1)}
    for port in range(1, 6):
        section = f'Joypad {port - 1}'
        index = indices.get(port)
        fields = {key: f'Joystick {index} Button {value}' if index else 'Unset' for key, value in faces.items()}
        fields.update({key: f'Joystick {index} Axis {value} 40' if index else 'Unset'
                       for key, value in directions.items()})
        changes[section] = set_keys(document.get(section, ''), fields)
    settings.change(path, 'sections', changes)


def nestopia(settings, players, system):
    path = HOME / '.var/app/ca._0ldsk00l.Nestopia/config/nestopia/input.conf'
    document = sections(path.read_text())
    changes = {}
    bindings = {'up': 'h0', 'down': 'h1', 'left': 'h2', 'right': 'h3',
                'select': 'b6', 'start': 'b7', 'a': 'b1', 'b': 'b0', 'turboa': 'b3', 'turbob': 'b2'}
    indices = {port: index for index, port in enumerate(players)}
    for port in range(1, 5):
        section = f'nespad{port}j'
        changes[section] = set_keys(document.get(section, ''), {
            key: f'j{indices[port]}{value}' if port in indices else '' for key, value in bindings.items()
        })
    settings.change(path, 'sections', changes)


def blastem(settings, players, system):
    """BlastEm's default pad profile follows the ordered SDL device list."""


def sameboy(settings, players, system):
    path = HOME / '.var/app/io.github.sameboy.SameBoy/data/SameBoy/prefs.bin'
    # SameBoy 1.0.3 for x86_64 stores its SDL button array after the 32 keyboard bindings.
    if path.stat().st_size != 4460:
        raise ValueError('The installed SameBoy preferences use an unfamiliar format.')
    # D-pad directions come from SDL hat events. A, B, Select and Start are raw buttons.
    settings.change_bytes(path, 224, bytes((255, 255, 255, 255, 1, 0, 6, 7)))
    settings.change_bytes(path, 256, bytes((0, 1)))


def mgba(settings, players, system):
    path = HOME / '.var/app/io.mgba.mGBA/config/mgba/config.ini'
    document = sections(path.read_text())
    section = 'gba.input.SDLB'
    fields = {'keyA': '1', 'keyB': '0', 'keyL': '4', 'keyR': '5', 'keyStart': '7', 'keySelect': '6',
              'hat0Up': '6', 'hat0Down': '7', 'hat0Left': '5', 'hat0Right': '4'}
    settings.change(path, 'sections', {section: set_keys(document.get(section, ''), fields)})


def melonds(settings, players, system):
    path = RETRODECK / 'melonDS/melonDS.toml'
    document = sections(path.read_text())
    fields = {'A': '1', 'B': '0', 'X': '3', 'Y': '2', 'Start': '7', 'Select': '6', 'L': '4', 'R': '5',
              'Up': '257', 'Right': '258', 'Down': '260', 'Left': '264'}
    settings.change(path, 'sections', {
        'Instance0': set_keys(document.get('Instance0', ''), {'JoystickID': '0'}),
        'Instance0.Joystick': set_keys(document.get('Instance0.Joystick', ''), fields),
    })


def azahar(settings, players, system):
    path = RETRODECK / 'azahar-emu/qt-config.ini'
    body = sections(path.read_text()).get('Controls', '')
    guid = players[1].guid
    bindings = {f'button_{key}': f'button:{value}' for key, value in
                {'a': 1, 'b': 0, 'x': 3, 'y': 2, 'l': 4, 'r': 5, 'start': 7, 'select': 6}.items()}
    bindings.update({f'button_{key}': f'direction:{key},hat:0' for key in ('up', 'down', 'left', 'right')})
    bindings.update({
        'circle_pad': 'axis_x:0,axis_y:1,deadzone:0.1', 'c_stick': 'axis_x:3,axis_y:4,deadzone:0.1',
        'button_zl': 'axis:2,direction:+,threshold:0.5', 'button_zr': 'axis:5,direction:+,threshold:0.5',
    })
    profiles = {int(i) for i in re.findall(r'^profiles\\(\d+)\\', body, re.M)} or {1}
    fields = {}
    for profile in profiles:
        if players[1].motion is not None:
            for name, value in (('motion_device', 'engine:cemuhookudp'), ('udp_input_address', '127.0.0.1'),
                                ('udp_input_port', MOTION_PORT), ('udp_pad_index', 0)):
                fields[f'profiles\\{profile}\\{name}'] = value
                fields[f'profiles\\{profile}\\{name}\\default'] = 'false'
        for name, binding in bindings.items():
            key = f'profiles\\{profile}\\{name}'
            fields[key] = f'"{binding},engine:sdl,guid:{guid},port:0"'
            fields[key+'\\default'] = 'false'
    settings.change(path, 'sections', {'Controls': set_keys(body, fields)})


def ppsspp(settings, players, system):
    path = RETRODECK / 'ppsspp/PSP/SYSTEM/controls.ini'
    body = sections(path.read_text()).get('ControlMapping', '')
    controls = {'Up': 19, 'Down': 20, 'Left': 21, 'Right': 22, 'Circle': 190, 'Cross': 189,
                'Square': 191, 'Triangle': 188, 'Start': 197, 'Select': 196, 'L': 193, 'R': 192,
                'An.Up': 4003, 'An.Down': 4002, 'An.Left': 4001, 'An.Right': 4000}
    existing = dict(re.findall(r'^([^=\n]+?)\s*=\s*(.*?)\s*$', body, re.M))
    fields = {key: ','.join([*(bind for bind in existing.get(key, '').split(',') if bind.startswith('1-')),
                            f'10-{value}']) for key, value in controls.items()}
    settings.change(path, 'sections', {'ControlMapping': set_keys(body, fields)})


def retroarch(settings, players, system):
    path = settings.journal.with_name('retroarch-input.cfg')
    indices = {port: index for index, port in enumerate(players)}
    fields = {'input_joypad_driver': 'sdl2', 'config_save_on_exit': 'false'}
    # RetroArch's SDL2 driver reads mapped game-controller indices.
    buttons = {'a': '1', 'b': '0', 'x': '3', 'y': '2', 'select': '4', 'start': '6',
               'l': '9', 'r': '10', 'l3': '7', 'r3': '8', 'up': '11', 'down': '12',
               'left': '13', 'right': '14'}
    if system == 'genesis':
        # Genesis Plus GX maps RetroPad Y, B, A, L, X, R to Genesis A, B, C, X, Y, Z.
        buttons.update({'y': '0', 'b': '1', 'a': '10', 'l': '2', 'x': '3', 'r': '9'})
    axes = {'l2': '+4', 'r2': '+5', 'l_x_minus': '-0', 'l_x_plus': '+0', 'l_y_minus': '-1',
            'l_y_plus': '+1', 'r_x_minus': '-2', 'r_x_plus': '+2', 'r_y_minus': '-3', 'r_y_plus': '+3'}
    for port in range(1, 9):
        prefix = f'input_player{port}_'
        fields[prefix+'joypad_index'] = str(indices.get(port, 15))
        if system == 'genesis' and port in players:
            fields[prefix+'analog_dpad_mode'] = '1'
        for suffix, bindings in (('_btn', buttons), ('_axis', axes)):
            fields.update({prefix+key+suffix: value if port in players else 'nul' for key, value in bindings.items()})
    settings.replace(path, ''.join(f'{key} = "{value}"\n' for key, value in fields.items()))
    return {'OMNIX_RETROARCH_CONTROLLERS': str(path)}


ARES_PADS = {'Gamepad', 'Rumble.Gamepad', 'Control.Pad', 'Fighting.Pad', 'MD.Control.Pad',
             'Digital.Gamepad', 'DualShock', 'Controls'}
ARES_DIRECTIONS = {'Up': '1/Lo', 'Down': '1/Hi', 'Left': '0/Lo', 'Right': '0/Hi'}
ARES_BUTTONS = {'A': '3/1', 'B': '3/0', 'X': '3/3', 'Y': '3/2', '1': '3/0', '2': '3/1',
                'L': '3/4', 'R': '3/5', 'Select': '3/6', 'Start': '3/7', 'Pause': '3/7',
                'Cross': '3/0', 'Circle': '3/1', 'Square': '3/2', 'Triangle': '3/3',
                'L1': '3/4', 'R1': '3/5', 'L2': '0/2/Hi', 'R2': '0/5/Hi',
                'L3': '3/9', 'R3': '3/10', 'Mode': '3/6'}
ARES_SEGA_BUTTONS = {'A': '3/0', 'B': '3/1', 'C': '3/5', 'X': '3/2', 'Y': '3/3', 'Z': '3/4'}
ARES_N64_BUTTONS = {'A': '3/0', 'B': '3/2', 'Z': '0/2/Hi'}


def ares_profile(content, players):
    # ares uses the SDL joystick GUID followed by its slot, input group, and input number.
    # A normalized player has a unique GUID, so it always occupies slot zero.
    parents = []
    output = []
    for line in content.splitlines(keepends=True):
        node, sep, _ = line.strip().partition(':')
        depth = (len(line) - len(line.lstrip(' '))) // 2
        path = parents[:depth]
        if node and not node.startswith('#'):
            parents = path + [node]
        output.append(line)
        if not sep or len(path) != 4:
            continue
        system, section, port_name, device = path
        if section != 'Input' or device not in ARES_PADS:
            continue
        port = port_name.removeprefix('Controller.Port.')
        player = players.get(int(port) if port.isdecimal() else 1)
        if not player:
            continue
        buttons = ARES_BUTTONS
        if device in {'Control.Pad', 'Fighting.Pad', 'MD.Control.Pad'}:
            buttons = {**buttons, **ARES_SEGA_BUTTONS}
        n64 = system in {'Nintendo64', 'Nintendo64DD'}
        if n64:
            buttons = {**buttons, **ARES_N64_BUTTONS}
        direction = node.removeprefix('L-').removeprefix('R-').removeprefix('C-')
        if direction in ARES_DIRECTIONS:
            axis, sign = ARES_DIRECTIONS[direction].split('/')
            if node.startswith(('C-', 'R-')):
                bindings = [f'0/{int(axis) + 3}/{sign}']
            elif node.startswith('L-'):
                bindings = [f'0/{axis}/{sign}']
            else:
                bindings = [f'1/{axis}/{sign}']
                if not n64 and device != 'DualShock':
                    bindings.append(f'0/{axis}/{sign}')
        elif node in buttons:
            bindings = [buttons[node]]
        else:
            continue
        values = [f'{player.guid}/0/{binding}' for binding in bindings]
        output[-1] = ' ' * (depth * 2) + f'{node}: ' + ';'.join([*values, *([''] * (3 - len(values)))]) + '\n'
    return ''.join(output)


def ares(settings, players, system):
    source = HOME / '.var/app/dev.ares.ares/data/ares/settings.bml'
    target = settings.journal.with_name('ares-input.bml')
    settings.replace(target, ares_profile(source.read_text(), players))
    return {'OMNIX_ARES_CONTROLLERS': str(target)}


ADAPTERS = {
    'ryujinx': ryujinx, 'rpcs3': rpcs3, 'dolphin': dolphin, 'primehack': dolphin,
    'pcsx2': sony_pads, 'duckstation': sony_pads, 'cemu': cemu, 'xemu': xemu,
    'xenia': xenia, 'shadps4': shadps4, 'kyty': kyty, 'rmg': rmg, 'flycast': flycast,
    'snes9x': snes9x, 'nestopia': nestopia, 'blastem': blastem, 'retroarch': retroarch,
    'sameboy': sameboy, 'mgba': mgba, 'melonds': melonds, 'azahar': azahar, 'ppsspp': ppsspp,
    'vita3k': vita3k, 'ares': ares,
}


def adapter_for(system, backend):
    if backend in ADAPTERS:
        return backend
    if backend and system in RETROARCH_SYSTEMS:
        if backend.startswith('retrodeck-core-') or backend in {'opera', 'fbneo', 'beetlepce', 'saturn', 'genplus', 'picodrive'}:
            return 'retroarch'
    return None
