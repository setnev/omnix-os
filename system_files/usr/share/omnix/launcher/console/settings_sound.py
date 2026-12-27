"""Control Center: Sound, menu sounds and vibration. Pages of Shell; pages.py has their places."""
import shutil

import sounds
from feel import LEVELS
from pages import NORMAL, row


class SoundPages:
    def sound_rows(self):
        s = self.sys
        a = s.audio
        vol = a['volume']
        return [row('Output', s.sink_label(), 'action', act=lambda: self.pick(
                    'Sound output', [(x['label'], '', x['name']) for x in a['sinks']], a['default'], s.set_sink)),
                row('Volume', f'{vol} %' if vol is not None else '…', 'slider',
                    adjust=lambda d: a['volume'] is not None and s.set_volume(a['volume'] + 5 * d), on=vol, hold=NORMAL,
                    id='sound.volume'),
                row('Mute', 'On' if a['muted'] else 'Off', 'toggle', s.toggle_mute, on=a['muted'], hold=NORMAL, id='sound.mute'),
                row('Test Sound', act=s.test_sound, do='Play')]

    def rows_feel(self):
        feel = self.ui.feel
        return [row('Menu Sounds', feel.chosen('move') or 'Custom' if feel.sounds_on else 'Off', act=lambda: self.open_sub('menu_sounds')),
                self.level_row('Menu Vibration', 'haptics', LEVELS, 'Medium'),
                self.level_row('Game Vibration', 'game_haptics', LEVELS, 'Medium')]

    # ----- menu sounds -----
    def rows_menu_sounds(self):
        feel, prefs = self.ui.feel, self.sys.prefs
        name = prefs.get('sound_set', sounds.STANDARD)

        def put(key, value):
            prefs[key] = value
            self.sys.save_prefs()

        def volume(d):
            put('sound_volume', max(0, min(100, feel.volume + 5 * d)))

        def event_row(event):
            one = (prefs.get('sound_events') or {}).get(event)

            def done(value):
                events = {k: v for k, v in (prefs.get('sound_events') or {}).items() if k != event}
                put('sound_events', {**events, event: value} if value else events)
            return row(sounds.EVENTS[event][0], one or 'Default', id='sound.event', act=lambda: self.pick(
                sounds.EVENTS[event][0], [(f'Default ({name})', '', ''), ('Off', '', 'Off')] + [
                    (n, '', n) for n in (*sounds.SETS, *sounds.own_sets())], one or '', done, secs=NORMAL, id='sound',
                sound=lambda value: None if value == 'Off' else (value or name, (event,))))
        rows = [row('Menu Sounds', '', 'toggle', lambda: put('sounds', 'Off' if feel.sounds_on else 'On'), on=feel.sounds_on,
                    hold=NORMAL, id='sound.menu')]
        if not feel.sounds_on:
            return rows
        rows += [row('Sound Set', name, act=lambda: self.pick(
                     'Sound set', [(n, sounds.about(n), n) for n in (*sounds.SETS, *sounds.own_sets())], name,
                     lambda v: (put('sound_set', v), feel.prepare(v)), secs=NORMAL, id='sound',
                     sound=lambda value: (value,))),
                 row('Volume', f'{feel.volume} %', 'slider', adjust=volume, on=feel.volume, hold=NORMAL, id='sound.menu volume'),
                 row('Sounds', '', 'header')]
        rows += [event_row(event) for event in sounds.EVENTS]
        rows += [row('Create Custom Set', act=self.make_sounds, do='Create',
                     detail=f'Copies {name} to Music/Omnix Sounds. Replace the files with your own: WAV, OGG, FLAC or MP3.')]
        return rows

    def make_sounds(self):
        """A folder with copies, so that the names of the files explain themselves."""
        name = self.sys.prefs.get('sound_set', sounds.STANDARD)
        new, number = 'My sounds', 2
        while (sounds.OWN / new).exists():
            new, number = f'My sounds {number}', number + 1

        def make():
            files = [f for e in sounds.EVENTS if (f := sounds.file(name, e))]
            (sounds.OWN / new).mkdir(parents=True)
            for f in files:
                shutil.copyfile(f, sounds.OWN / new / f.name)
        self.sys.work('own-sounds', make, lambda _: self.ui.message(f'Made “{new}” in Music/Omnix Sounds. It is now one of the sound sets.', 8))

    def sound_here(self):
        """What to play for the choice under the focus, where sounds are chosen: (set, events)."""
        if self.ui.overlay == 'pick' and self.picker and self.picker.get('sound'):
            return self.picker['sound'](self.picker['options'][self.picker['cursor']][2])
        return None

    def level_row(self, label, key, names, default):
        """A step of a preference that counts for every controller."""
        names, prefs = list(names), self.sys.prefs
        at = names.index(prefs.get(key)) if prefs.get(key) in names else names.index(default)

        def step(d):
            prefs[key] = names[(at + d) % len(names)]
            self.sys.save_prefs()
            self.ui.feel('select' if key == 'haptics' else 'move')
        return row(label, names[at], 'cycle', adjust=step)

    def rows_sound(self):
        return self.sound_rows()
