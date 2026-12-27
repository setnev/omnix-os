"""The Control Center's page tree, and what every settings page is made of."""
import profiles

BASE_PAGES = ('home', 'favorites', 'consoles', 'collections', 'library', 'details', 'sysset', 'saves')
# The page tree: (group, its title, icon, ((category, title), …)). Sidebar, Overview, search and Button Permissions read it.
# User Settings belong to the profile that is signed in (people.OWN), Global Settings to the console.
GROUPS = (
    ('user', 'User Settings', 'people', (
        ('me', 'My Profile'), ('personalize', 'Appearance'), ('homescreen', 'Home Screen'), ('feel', 'Sounds & Vibration'),
        ('controls', 'Controls'), ('ingame', 'In-Game'))),
    ('global', 'Global Settings', 'consoles', (
        ('people', 'Profiles'), ('controllers', 'Controllers'), ('consoles', 'Consoles'), ('library', 'Library'), ('storage', 'Storage'),
        ('display', 'Display'), ('sound', 'Sound'), ('network', 'Network'), ('bluetooth', 'Bluetooth'), ('performance', 'Performance'),
        ('security', 'Security'), ('power', 'Power'), ('system', 'System'))))
CATEGORIES = [c for _, _, _, some in GROUPS for c in some]
ICONS = {'me': 'people', 'homescreen': 'home', 'feel': 'notes', 'controls': 'controllers', 'ingame': 'resume'}  # others: their own name
# The pages inside a category that hold settings of their own: search and the list of buttons know them too.
SUBPAGES = {
    'personalize': (('Theme', 'theme'), ('Colors', 'colours'), ('Saved Themes', 'themes')),
    'homescreen': (('Rows', 'shelves'),),
    'feel': (('Menu Sounds', 'menu_sounds'),),
    'controls': (('Button Mapping', 'mappings'), ('Input Timing', 'timing'), ('Timeouts', 'timeouts')),
    'people': (('Sign-In', 'signins'),),
    'library': (('Artwork & Metadata', 'artwork'),),
    'storage': (('Downloads', 'downloads'), ('Network Drives', 'drives')),
    'performance': (('Edit Profiles', 'profiles'),),
    'security': (('Security Levels', 'levels'), ('Button Permissions', 'buttons')),
    'power': (('Idle Timers', 'idle'),),
    'system': (('Updates', 'updates'), ('Update Preferences', 'update_prefs'), ('Update Types', 'update_types'), ('Installed Updates', 'installed'),
               ('Update Catalog', 'catalog'), ('Date & Time', 'time'), ('Linux Subsystem', 'tools'))}
LOADS = {'display': 'display', 'idle': 'display', 'sound': 'audio', 'network': 'network', 'bluetooth': 'bluetooth', 'updates': 'updates',
         'system': 'info', 'time': 'time', 'storage': 'storage'}


def group_of(category):
    """0 or 1: which of GROUPS a category is in."""
    return next(i for i, g in enumerate(GROUPS) if any(key == category for key, _ in g[3]))


CHANGE, MAJOR, NORMAL = 'risky', 'critical', 'normal'  # security levels: see guard.py
ADJUSTABLE = ('slider', 'cycle')
POWER_ACTIONS = {'sleep': 'suspend', 'restart': 'reboot', 'shutdown': 'poweroff'}
# Buttons with a name of their own, the same wherever they show up: id -> (id, name, default level).
BUTTON_GROUPS = {
    'Apps and power': [
        ('power.sleep', 'Sleep', MAJOR), ('power.restart', 'Restart', MAJOR), ('power.shutdown', 'Shut Down', MAJOR),
        ('power.desktop', 'Desktop', MAJOR), ('menu.home', 'Home', NORMAL), ('menu.library', 'Library', NORMAL),
        ('menu.favorites', 'Favorites', NORMAL), ('menu.activity', 'Downloads', NORMAL), ('menu.steam', 'Steam', NORMAL),
        ('menu.sysset', 'Control Center', NORMAL), ('menu.search', 'Search', NORMAL), ('menu.switch', 'Switch User', NORMAL),
        ('choose.icon.move', 'Move Icon', CHANGE)],
    'Quick Menu': [
        *(('profile.' + i, profiles.NAMES[i] + ' Profile', CHANGE) for i in profiles.IDS),
        ('wifi', 'Wi-Fi', CHANGE), ('bluetooth.off', 'Turn Off Bluetooth', MAJOR), ('bluetooth.on', 'Turn On Bluetooth', CHANGE),
        ('overlay', 'Performance Overlay', CHANGE), ('fps', 'Frame Rate Limit', CHANGE), ('sound.volume', 'Volume', NORMAL),
        ('sound.mute', 'Mute', NORMAL), ('sound.output', 'Sound Output', NORMAL), ('game.resume', 'Resume Game', NORMAL),
        ('game.restart', 'Restart Game', CHANGE), ('game.close', 'Close Game', CHANGE)],
    'Games': [
        ('game.play', 'Play', NORMAL), ('game.stream', 'Play While Installing', NORMAL), ('game.share', 'Play Without Installing', NORMAL),
        ('game.ways', 'Install Options', NORMAL), ('game.open', 'Open Title or Console', NORMAL), ('game.favorite', 'Favorite', NORMAL),
        ('game.properties', 'Options', NORMAL), ('game.info', 'Game Info', NORMAL)],
    'Every page': [
        ('press.select', 'Other Buttons', NORMAL), ('press.back', 'Back', NORMAL), ('press.type', 'Keyboard Typing', NORMAL),
        ('choose.mapping.clear', 'Clear Button Mapping', CHANGE), ('saves.backup', 'Back Up All Saves', NORMAL)]}
BUTTONS = {b[0]: b for group in BUTTON_GROUPS.values() for b in group}
QUICK_IDS = {'mute': 'sound.mute', 'volume': 'sound.volume', 'output': 'sound.output', 'resume': 'game.resume',
             'restart': 'game.restart', 'close': 'game.close'}
SHEET_NAMES = {'sheet.launch': 'Play from the options', 'sheet.mode': 'Install or play in a chosen way',
               'sheet.install': 'Install a game', 'sheet.remove-cached': 'Uninstall a game', 'sheet.autoplay': 'Start when it is ready',
               'sheet.favorite': 'Change a favorite', 'sheet.collect': 'Change the collections of a game',
               'sheet.forget-recent': 'Remove from Recently Played', 'sheet.download-card': 'Download a game card',
               'sheet.reset-edits': 'Undo card edits', 'sheet.card-match': 'Use a game card', 'sheet.parental': 'Parental controls', 'sheet.edit': 'Edit a detail'}
SHEET_CHANGES = ('sheet.remove-cached', 'sheet.autoplay', 'sheet.reset-edits')
# Choices and keyboards that open from a page, so that they can be listed before they have been opened.
LATER = {'display': [('choose.resolution', 'Choose: Resolution', MAJOR), ('choose.interface scale', 'Choose: Interface Scale', MAJOR)],
         'power': [('choose.dim', 'Choose: Dim', CHANGE), ('choose.screen off', 'Choose: Screen Off', CHANGE),
                   ('choose.sleep', 'Choose: Sleep', CHANGE)],
         'network': [('choose.wi fi network', 'Connect, disconnect or forget a network', CHANGE),
                     ('enter.password', 'Done: Wi-Fi password', CHANGE)],
         'bluetooth': [('choose.bluetooth device', 'Connect, disconnect or remove a device', CHANGE),
                       ('bluetooth.pair', 'Pair a device', CHANGE), ('bluetooth.search', 'Search for devices', NORMAL)],
         'controllers': [('choose.player', 'Choose: player', CHANGE),
                         ('choose.controller firmware.yes', 'Update controller firmware', MAJOR)],
         'storage': [('choose.delete save.yes', 'Delete a save', MAJOR),
                     ('choose.replace the current save.yes', 'Restore a save', MAJOR)],
         'performance': [('choose.profile for a game.change', 'Change the profile and play', CHANGE)],
         'personalize': [('choose.theme', 'Choose: Theme', CHANGE), ('choose.font', 'Choose: Font', CHANGE),
                         ('choose.color', 'Keep a color', CHANGE)],
         'security': [('guard.level', 'Choose: Security Level', NORMAL), ('guard.time', 'Choose: Hold time', NORMAL)],
         'system': [('enter.system name', 'Done: System name', CHANGE), ('choose.timeedit', 'Set the date and time', CHANGE),
                    ('choose.time zone', 'Choose: Time zone', CHANGE)]}
def row(label, value='', kind='action', act=None, adjust=None, on=None, detail='', hold=None, do='', id=None):
    """One line of a settings page.

    do='Verb': A acts right here, shown as a button with that word. Without it an 'action' row opens something else
    and shows an arrow.
    hold: the default security level, which says how long A is held. The rule: CHANGE for anything that changes a setting
    (the default for toggles, choices, sliders and cycles, where it unlocks the adjusting), MAJOR for what can leave or
    break the interface or the console, NORMAL for what changes nothing. id: names the button for its own controls;
    without one it is known by its page and label."""
    if not hold:
        hold = CHANGE if hold is None and kind in ('toggle', 'choice', 'slider', 'cycle') else NORMAL
    return {'label': label, 'value': value, 'kind': kind, 'act': act, 'adjust': adjust, 'on': on, 'detail': detail,
            'hold': hold, 'do': do, 'id': id}
