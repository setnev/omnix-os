"""Every time that a person notices, in one table: how long something is held, waited for or shown.

Each one has a row in the Control Center: Input Timing, Timeouts, Appearance or In-Game (a time that can vary has a setting). What was
changed is in the preference 'timing'. Read a time when it is needed, as timing.now['view'], never once at the start.
Seconds, apart from 'message' and 'speed', which are factors."""

# key: (label, what can be chosen, as usual)
PARTS = (
    ('Input Timing', {
        'view': ('Exit Full Screen', (1, 1.5, 2, 3, 4, 5, 6, 8, 10), 5),
        'alone': ('Exit Full Screen (Single Joy-Con)', (1, 1.5, 2, 3, 4, 5), 2),
        'game': ('Exit Game', (1, 1.2, 1.5, 2, 3, 4, 5), 1.2),
        'home': ('Home Shortcut', (.4, .5, .65, .8, 1, 1.5, 2), .65),
        'joycons': ('Joy-Con Pairing', (.4, .6, .8, 1, 1.5, 2, 3), .6),
        'mute': ('PS5 Mute Hold', (.5, .8, 1, 1.5, 2, 3), 1),
        'repeat': ('Repeat Delay', (.2, .25, .34, .5, .75, 1), .34),
        'speed': ('Repeat Rate', (2, 1.5, 1, .75, .5), 1),
        'typing': ('Keyboard Repeat Delay', (.3, .4, .5, .75, 1, 1.5), .5)}),
    ('Timeouts', {
        'display': ('Display Confirmation', (10, 15, 20, 30, 45, 60), 15),
        'network': ('Network Confirmation', (10, 15, 20, 30, 45, 60), 20),
        'search': ('Bluetooth Search', (30, 45, 60, 90, 120, 180), 60),
        'find': ('Controller Search', (30, 45, 60, 90, 120), 45),
        'cable': ('Wi-Fi Fallback Delay', (3, 5, 10, 20, 30, 60), 5),
        'rejoin': ('8BitDo Reconnect Interval', (10, 20, 30, 60, 120), 30),
        'cover': ('Update Screen Limit', (30, 60, 90, 120, 180), 90),
        'unused': ('Automatic Update Delay', (60, 120, 300, 600, 1200, 1800), 300),
        'stuck': ('Stuck Vibration Cutoff', (3, 5, 10, 15, 20, 30), 10)}),
    ('Appearance', {
        'message': ('Notification Duration', (.5, 1, 1.5, 2, 3), 1),
        'overlay': ('Button Overlay Duration', (1, 2, 3, 5, 8, 10), 3)}),
    ('In-Game', {
        'slow': ('Loading Timeout', (5, 10, 15, 20, 30, 60), 15),
        'close': ('Closing Timeout', (3, 6, 10, 15, 20, 30), 6),
        'nopad': ('Controller Lost Timeout', (3, 6, 10, 15, 30), 6)}),
    ('Developer', {
        'developer': ('Activation Window', (5, 8, 10, 15, 20, 30), 10)}))
HELP = {'developer': 'Time for the 12 presses that turn Developer Mode on or off.',
        'view': 'Hold time to leave the full-screen controller view.', 'game': 'Hold time to leave a game.',
        'home': 'Hold time of the Apps button.', 'joycons': 'Hold time to combine or separate Joy-Cons.',
        'mute': 'Hold time to mute all sound.',
        'display': 'Unconfirmed display settings revert.', 'network': 'Unconfirmed network settings revert.',
        'cable': 'Delay before Wi-Fi returns without the cable.', 'rejoin': 'During a game.',
        'cover': 'Longest time the update screen is shown.', 'unused': 'Idle time before an automatic restart.', 'stuck': 'Stops a vibration that does not change.',
        'overlay': 'After the last button press.', 'slow': 'Time before a slow start can be canceled.',
        'close': 'Time before Force Close is offered.', 'nopad': 'Time before the game is interrupted.'}
ALL = {key: entry for _, part in PARTS for key, entry in part.items()}
USUAL = {key: usual for key, (_, _, usual) in ALL.items()}
WORDS = {'unused': {60: '1 minute', 120: '2 minutes', 300: '5 minutes', 600: '10 minutes', 1200: '20 minutes', 1800: '30 minutes'},
         'message': {.5: '50 %', 1: '100 %', 1.5: '150 %', 2: '200 %', 3: '300 %'},
         'speed': {2: 'Slowest', 1.5: 'Slow', 1: 'Default', .75: 'Fast', .5: 'Fastest'}}
now = dict(USUAL)


def use(prefs):
    """Take the times from the preferences. Anything that cannot be chosen counts as not set."""
    kept = prefs.get('timing')
    kept = kept if isinstance(kept, dict) else {}
    for key, (_, choices, usual) in ALL.items():
        value = kept.get(key)
        now[key] = value if value in choices and not isinstance(value, bool) else usual


def words(key, value=None):
    value = now[key] if value is None else value
    return WORDS[key][value] if key in WORDS else f'{value:g} second' + ('' if value == 1 else 's')


def step(prefs, key, by):
    """One step further in what can be chosen; after the last comes the first."""
    choices = ALL[key][1]
    keep(prefs, key, choices[(choices.index(now[key]) + by) % len(choices)])


def keep(prefs, key, value):
    kept = dict(prefs['timing']) if isinstance(prefs.get('timing'), dict) else {}
    kept[key] = value
    if value == USUAL[key]:
        del kept[key]
    if kept:
        prefs['timing'] = kept
    else:
        prefs.pop('timing', None)
    use(prefs)
