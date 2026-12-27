"""Every time that a person notices, in one table: how long something is held, waited for or shown.

Each one has a row on Control Center › Controllers › Timing (the user's rule: a time that can vary has a setting). What was
changed is in the preference 'timing'. Read a time when it is needed, as timing.now['view'], never once at the start.
Seconds, apart from 'message' and 'speed', which are factors."""

# key: (label, what can be chosen, as usual)
PARTS = (
    ('How long to hold', {
        'view': ('Leave the full-screen view', (1, 1.5, 2, 3, 4, 5, 6, 8, 10), 5),
        'alone': ('Leave it with one Joy-Con', (1, 1.5, 2, 3, 4, 5), 2),
        'game': ('Leave a game', (1, 1.2, 1.5, 2, 3, 4, 5), 1.2),
        'home': ('Go to Home with the Apps button', (.4, .5, .65, .8, 1, 1.5, 2), .65),
        'joycons': ('Put Joy-Cons together or apart', (.4, .6, .8, 1, 1.5, 2, 3), .6),
        'mute': ('Mute all sound with the PS5 mute button', (.5, .8, 1, 1.5, 2, 3), 1)}),
    ('Holding a direction or a key', {
        'repeat': ('Before it repeats', (.2, .25, .34, .5, .75, 1), .34),
        'speed': ('How fast it repeats', (2, 1.5, 1, .75, .5), 1),
        'typing': ('Before a held key repeats, while typing', (.3, .4, .5, .75, 1, 1.5), .5)}),
    ('On the screen', {
        'message': ('Messages stay', (.5, 1, 1.5, 2, 3), 1),
        'overlay': ('A controller stays on the button overlay', (1, 2, 3, 5, 8, 10), 3),
        'display': ('To keep a new picture setting', (10, 15, 20, 30, 45, 60), 15),
        'network': ('To keep new network settings', (10, 15, 20, 30, 45, 60), 20)}),
    ('Waiting for something', {
        'search': ('Bluetooth search', (30, 45, 60, 90, 120, 180), 60),
        'find': ('Search for one controller', (30, 45, 60, 90, 120), 45),
        'close': ('For a game to close, before asking', (3, 6, 10, 15, 20, 30), 6),
        'slow': ('For a game to open, before “Still loading”', (5, 10, 15, 20, 30, 60), 15),
        'nopad': ('When no controller is left in a game', (3, 6, 10, 15, 30), 6),
        'cable': ('Before Wi-Fi comes back without the cable', (3, 5, 10, 20, 30, 60), 5),
        'rejoin': ('During a game, look for an 8BitDo that wakes up, every', (10, 20, 30, 60, 120), 30),
        'cover': ('Longest “Updating” page while Omnix restarts', (30, 60, 90, 120, 180), 90),
        'stuck': ('Before an unchanged vibration is stopped', (3, 5, 10, 15, 20, 30), 10)}))
ALL = {key: entry for _, part in PARTS for key, entry in part.items()}
USUAL = {key: usual for key, (_, _, usual) in ALL.items()}
WORDS = {'message': {.5: 'Half as long', 1: 'As usual', 1.5: '1.5 times as long', 2: 'Twice as long', 3: 'Three times as long'},
         'speed': {2: 'Half as fast', 1.5: 'Slower', 1: 'As usual', .75: 'Faster', .5: 'Twice as fast'}}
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
