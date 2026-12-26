"""Labels for the standard physical button positions used by the emulator adapters."""

FACE_BUTTONS = ('south', 'east', 'west', 'north')
NINTENDO_FACE = ('B', 'A', 'Y', 'X')
XBOX_FACE = ('A', 'B', 'X', 'Y')
PLAYSTATION_FACE = ('Cross', 'Circle', 'Square', 'Triangle')

HOST_LABELS = {
    'Xbox': dict(zip((*FACE_BUTTONS, 'lb', 'rb', 'lt', 'rt', 'select', 'start', 'r3'),
                     ('A', 'B', 'X', 'Y', 'LB', 'RB', 'LT', 'RT', 'Back / View', 'Start / Menu', 'RS press'))),
    '8BitDo': dict(zip((*FACE_BUTTONS, 'lb', 'rb', 'lt', 'rt', 'select', 'start', 'r3'),
                       ('A', 'B', 'X', 'Y', 'LB', 'RB', 'LT', 'RT', '−', '+', 'RS press'))),
    'Nintendo': dict(zip((*FACE_BUTTONS, 'lb', 'rb', 'lt', 'rt', 'select', 'start', 'r3'),
                         ('B', 'A', 'Y', 'X', 'L', 'R', 'ZL', 'ZR', '−', '+', 'Right stick press'))),
    **{f'Joy-Con ({side})': dict(zip((*FACE_BUTTONS, 'lb', 'rb', 'lt', 'rt', 'select', 'start', 'r3'),
                                     ('Bottom button', 'Right button', 'Left button', 'Top button', 'SL', 'SR', *['Not on this Joy-Con'] * 2,
                                      side, start, 'Not on this Joy-Con'))) for side, start in (('L', '−'), ('R', '+'))},
    'PlayStation': dict(zip((*FACE_BUTTONS, 'lb', 'rb', 'lt', 'rt', 'select', 'start', 'r3'),
                            ('Cross', 'Circle', 'Square', 'Triangle', 'L1', 'R1', 'L2', 'R2', 'Share / Create', 'Options', 'R3'))),
}
COMMON_LABELS = {'dpad': 'D-pad', 'left': 'Left stick', 'right': 'Right stick', 'touch_move': 'Hold L3 + right stick'}
ARROWS = ('↑', '↓', '←', '→')
DIRECTIONS = ('up', 'down', 'left', 'right')
STICK_DIRECTIONS = (('ly-', 'ly+', 'lx-', 'lx+'), ('ry-', 'ry+', 'rx-', 'rx+'))
SYMBOLS = {'Cross': '×', 'Circle': '○', 'Square': '□', 'Triangle': '△'}


def faces(*names):
    return dict(zip(FACE_BUTTONS, names))


DIGITAL = {'dpad': 'D-pad', 'select': 'Select', 'start': 'Start'}
SHOULDERS = {'lb': 'L', 'rb': 'R'}
STICKS = {'left': 'Left stick', 'right': 'Right stick'}
NINTENDO = {**faces(*NINTENDO_FACE), **DIGITAL, **SHOULDERS}
XBOX = {**faces(*XBOX_FACE), **DIGITAL, 'lb': 'LB', 'rb': 'RB', 'lt': 'LT', 'rt': 'RT', **STICKS}
SONY = {**faces(*PLAYSTATION_FACE), **DIGITAL, 'lb': 'L1', 'rb': 'R1', 'lt': 'L2', 'rt': 'R2', **STICKS}
WIIMOTE = {**faces('A', 'B', '1', '2'), 'dpad': 'Wii Remote D-pad', 'select': '−', 'start': '+',
           'left': 'Nunchuk stick', 'right': 'Wii pointer', 'rb': 'Nunchuk C', 'lt': 'Nunchuk Z', 'rt': 'Nunchuk Z'}
SWITCH = {**NINTENDO, 'select': '−', 'start': '+', 'lt': 'ZL', 'rt': 'ZR', **STICKS}

LAYOUTS = {
    'nestopia': {**faces('B', 'A', 'Turbo B', 'Turbo A'), **DIGITAL, 'left': 'D-pad'},
    'snes9x': {**NINTENDO, 'left': 'D-pad'},
    'blastem': {**faces(*XBOX_FACE), 'rb': 'C', 'lb': 'Z', 'select': 'Mode', 'start': 'Start', 'dpad': 'D-pad', 'left': 'D-pad'},
    'rmg': {**faces('A', '', 'B'), 'left': 'Control stick', 'right': 'C buttons', 'dpad': 'D-pad',
            'lb': 'L', 'rb': 'R', 'lt': 'Z', 'start': 'Start'},
    'dolphin': {**faces(*XBOX_FACE), 'lt': 'L', 'rt': 'R', 'rb': 'Z', 'start': 'Start', 'dpad': 'D-pad',
                'left': 'Control stick', 'right': 'C-stick'},
    'primehack': WIIMOTE,
    'cemu': {**NINTENDO, 'select': '−', 'start': '+', 'lt': 'ZL', 'rt': 'ZR', **STICKS},
    'ryujinx': SWITCH,
    'duckstation': SONY, 'pcsx2': SONY, 'rpcs3': SONY,
    'shadps4': {**SONY, 'select': 'Share', 'start': 'Options'},
    'kyty': {**SONY, 'select': 'Create', 'start': 'Options'},
    'xemu': {**XBOX, 'lb': 'White', 'rb': 'Black', 'select': 'Back'},
    'xenia': {**XBOX, 'select': 'Back'},
    'flycast': {**faces(*XBOX_FACE), 'dpad': 'D-pad', 'left': 'Analog stick', 'lt': 'L trigger', 'rt': 'R trigger', 'start': 'Start'},
    'sameboy': {**faces('B', 'A'), **DIGITAL, 'left': 'D-pad'},
    'mgba': {**faces('B', 'A'), **DIGITAL, **SHOULDERS, 'left': 'D-pad'},
    'melonds': {**NINTENDO, 'left': 'D-pad', 'right': 'Touch pointer', 'r3': 'Touch screen'},
    'azahar': {**NINTENDO, 'lt': 'ZL', 'rt': 'ZR', 'left': 'Circle Pad', 'right': 'C-stick',
               'touch_move': 'Touch pointer', 'r3': 'Touch screen'},
    'ppsspp': {**faces(*PLAYSTATION_FACE), **DIGITAL, **SHOULDERS, 'left': 'Analog nub'},
    'vita3k': {**faces(*PLAYSTATION_FACE), **DIGITAL, **SHOULDERS, **STICKS},
    'retroarch': {**NINTENDO, 'lt': 'L2', 'rt': 'R2', **STICKS},
}


def layout_for(system, backend, title=''):
    layout = LAYOUTS.get(backend, {})
    standard = 'Default controls'
    if system == 'wii':
        layout = WIIMOTE
        standard = 'Wii Remote + Nunchuk'
    elif system == 'switch' and title.casefold().strip() == 'super mario party':
        layout = {**faces('A', 'X', 'B', 'Y'), 'left': 'Joy-Con stick', 'start': '+',
                  'lb': 'SL', 'rb': 'SR', 'lt': 'R', 'rt': 'ZR'}
        standard = 'Super Mario Party · Right Joy-Con'
    elif backend == 'retroarch':
        standard = 'RetroPad · Actions depend on the core and title'
        if system in {'famicom', 'fds'}:
            layout = {**faces('B', 'A'), **DIGITAL}
        elif system in {'satellaview', 'sufami'}:
            layout = NINTENDO
        elif system == 'genesis':
            layout = LAYOUTS['blastem']
            standard = 'Default controls'
    return standard, layout


def host_label(control, family):
    labels = HOST_LABELS.get(family, HOST_LABELS['Xbox'])
    if control in DIRECTIONS:
        return 'D-pad ' + ARROWS[DIRECTIONS.index(control)]
    for index, directions in enumerate(STICK_DIRECTIONS):
        if control in directions:
            return ('Left stick ' if index == 0 else 'Right stick ') + ARROWS[directions.index(control)]
    if control == 'l3':
        return {'Nintendo': 'Left stick press', 'PlayStation': 'L3', 'Joy-Con (L)': 'Stick press', 'Joy-Con (R)': 'Stick press'}.get(family, 'LS press')
    if control == 'guide':
        return {'Xbox': 'Xbox', 'PlayStation': 'PS', 'Nintendo': 'Home', '8BitDo': 'Heart', 'Joy-Con (L)': 'Capture',
                'Joy-Con (R)': 'Home'}.get(family, 'Guide')
    return labels.get(control, control.upper())


def control_labels(system, backend, kind='', title=''):
    adapter = 'retroarch' if kind == 'core' or backend.startswith('retrodeck-core-') else backend
    _, layout = layout_for(system, adapter, title)
    if not layout:
        layout = {
            'stella': {**faces('Fire', ''), **DIGITAL},
            'atari800': {**faces('Fire', ''), **DIGITAL},
            'mame': {**faces('Button 1', 'Button 2', 'Button 3', 'Button 4'), **DIGITAL, **SHOULDERS},
            'xroar': {**faces('Fire', 'Fire 2'), 'dpad': 'D-pad', 'left': 'Joystick'},
            'xroar-coco': {**faces('Fire', 'Fire 2'), 'dpad': 'D-pad', 'left': 'Joystick'},
        }.get(backend, XBOX)
    if system in {'gb','gbc','gba','nes','famicom','fds','gamegear','mastersystem','pcengine','pcenginecd','tg16','tg-cd'}:
        # Digital handhelds use a D-pad, even when the launcher also routes stick motion to it.
        layout = {key: label for key, label in layout.items() if key not in {'left','right'}}
    result = {key: layout[key] for key in (*FACE_BUTTONS,'lb','rb','lt','rt','select','start') if layout.get(key)}
    if layout.get('dpad'):
        result.update({key: f'{layout["dpad"]} {arrow}' for key, arrow in zip(DIRECTIONS, ARROWS)})
    for stick, directions in zip(('left','right'), STICK_DIRECTIONS):
        if label := layout.get(stick):
            result.update({control: f'{label} {arrow}' for control, arrow in zip(directions, ARROWS)})
    for key, label in (('l3','Left stick press'), ('r3','Right stick press')):
        if layout.get(key) or adapter in {'duckstation','pcsx2','rpcs3','shadps4','kyty','xemu','xenia','ryujinx','cemu'}:
            result[key] = layout.get(key) or label
    return result


def controller_layout(system, backend, family, title='', bindings=None):
    standard, layout = layout_for(system, backend, title)
    order = (*FACE_BUTTONS, 'dpad', 'left', 'right', 'touch_move', 'r3', 'lb', 'rb', 'lt', 'rt', 'select', 'start')
    bindings = bindings or {}
    return standard, [(host_label(bindings.get(key, key), family) if key not in COMMON_LABELS and bindings.get(key, key)
                       else COMMON_LABELS.get(key, 'Unassigned'), layout[key]) for key in order if layout.get(key)]
