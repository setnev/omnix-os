"""Launch-time graphics preferences backed by the installed emulators' configs."""

import game_display
from controller_config import sections, set_keys

DEFAULT = (None, 'Emulator Default')
TOGGLE = (DEFAULT, (True, 'On'), (False, 'Off'))
SCALE = (DEFAULT, *((scale, f'{scale}×') for scale in range(1, 5)))
CORE_OPTIONS = {
    'vsync': ('Vertical Sync', TOGGLE),
    'smoothing': ('Texture Smoothing', TOGGLE),
    'integer_scale': ('Integer Scaling', TOGGLE),
}
RD = game_display.RETRODECK
NATIVE_FIELDS = {
    'dolphin': (RD/'dolphin-emu/GFX.ini', {
        'render_scale': ('Settings', 'InternalResolution'),
        'vsync': ('Hardware', 'VSync', 'True', 'False'),
    }),
    'primehack': (RD/'primehack/GFX.ini', {
        'render_scale': ('Settings', 'InternalResolution'),
        'vsync': ('Hardware', 'VSync', 'True', 'False'),
    }),
    'duckstation': (RD/'duckstation/settings.ini', {
        'render_scale': ('GPU', 'ResolutionScale'),
        'vsync': ('Display', 'VSync', 'true', 'false'),
        'smoothing': ('Display', 'LinearFiltering', 'true', 'false'),
    }),
    'pcsx2': (RD/'PCSX2/inis/PCSX2.ini', {
        'render_scale': ('EmuCore/GS', 'upscale_multiplier'),
    }),
    'ppsspp': (RD/'ppsspp/PSP/SYSTEM/ppsspp.ini', {
        'render_scale': ('Graphics', 'InternalResolution'),
        'vsync': ('Graphics', 'VSync', 'True', 'False'),
        'integer_scale': ('Graphics', 'DisplayIntegerScale', 'True', 'False'),
    }),
    'xemu': (RD/'xemu/xemu.toml', {
        'render_scale': ('display.quality', 'surface_scale'),
    }),
}
NATIVE_OPTIONS = {'render_scale': ('Internal Resolution', SCALE), **CORE_OPTIONS}
SWITCH_FIELDS = {'render_scale': 'res_scale', 'vsync': 'enable_vsync'}


def option_rows(backend, kind):
    if kind == 'core' or backend == 'retroarch':
        return CORE_OPTIONS
    fields = SWITCH_FIELDS if backend == 'ryujinx' else NATIVE_FIELDS.get(backend, (None, {}))[1]
    return {key: NATIVE_OPTIONS[key] for key in fields}


def graphics_values(preferences, backend, kind):
    stored = preferences.get('emulator', {}).get(backend, {})
    return {key: stored[key] for key, (_, choices) in option_rows(backend, kind).items()
            if key in stored and stored[key] is not None and stored[key] in dict(choices)}


def apply_graphics(lease, backend, kind, values):
    if not values:
        return {}
    if kind == 'core' or backend == 'retroarch':
        names = {'vsync': 'video_vsync', 'smoothing': 'video_smooth', 'integer_scale': 'video_scale_integer'}
        profile = lease.journal.with_name('retroarch-display.cfg')
        fields = {names[key]: str(value).lower() for key, value in values.items()}
        fields['config_save_on_exit'] = 'false'
        lease.replace(profile, ''.join(f'{key} = "{value}"\n' for key, value in fields.items()))
        return {'OMNIX_RETROARCH_DISPLAY': str(profile)}
    if backend == 'ryujinx':
        root = game_display.RYUJINX
        settings = {SWITCH_FIELDS[key]: value for key, value in values.items()}
        # A title with a dedicated graphics config otherwise bypasses the global one.
        for path in (root/'Config.json', *(root/'games').glob('*/Config.json')):
            lease.change(path, 'json', settings)
        return {}
    path, definitions = NATIVE_FIELDS[backend]
    document = sections(path.read_text())
    updates = {}
    for option, value in values.items():
        section, key, *states = definitions[option]
        formatted = states[0 if value else 1] if states else str(value)
        updates.setdefault(section, {})[key] = formatted
    lease.change(path, 'sections', {section: set_keys(document.get(section, ''), fields)
                                     for section, fields in updates.items()})
    return {}
