"""The menu sounds: sets that are made here, note by note, and people's own files.

A set is a folder of WAV files in ~/.cache/omnix/sounds, made when it is first used. An own set is a folder in
~/Music/Omnix Sounds with files named after EVENTS (move.wav, select.ogg, …); what is missing there stays silent."""
import array
import math
import random
import sys
import wave
from pathlib import Path

RATE, VERSION = 48000, 'v2'
CACHE = Path.home() / '.cache/omnix/sounds' / VERSION
OWN = Path.home() / 'Music/Omnix Sounds'
TYPES = ('.wav', '.ogg', '.oga', '.flac', '.mp3')
STANDARD = 'Soft'
# event: (what people call it, how loud it is at most: what is heard all the time is the quietest)
EVENTS = {'move': ('Moving', .22), 'select': ('Selecting', .42), 'back': ('Going back', .36), 'toggle': ('Opening a menu', .34),
          'edge': ('End of a list', .26), 'launch': ('Starting a game', .6), 'hello': ('Controller connected', .5),
          'capture': ('Screenshot', .42), 'error': ('Something went wrong', .5)}
# kind of voice: [(multiple of the pitch, loudness, how much faster it fades)], attack in ms
VOICES = {'sine': ([(1, 1, 1)], 4), 'wood': ([(1, 1, 1), (3.93, .35, 3.2), (9.2, .12, 7)], 1.5),
          'glass': ([(1, 1, 1), (2.76, .45, 1.7), (5.4, .22, 2.8), (8.93, .08, 4)], 1), 'warm': ([(1, 1, 1), (2, .3, 1.6), (3, .1, 2.4)], 9),
          'bell': ([(1, 1, 1), (2, .5, 1.3), (3.01, .28, 1.8), (4.2, .16, 2.6)], 2),
          'air': ([(.997, .5, 1), (1.003, .5, 1), (2, .16, 1.4)], 34)}
# set: (one line about it, {event: [(voice, pitch from, pitch to, ms, loudness, starts at ms)]})
SETS = {
    'Soft': ('Warm wooden taps', {
        'move': [('wood', 523, 523, 70, 1, 0)], 'select': [('wood', 659, 659, 150, .8, 0), ('wood', 988, 988, 200, 1, 55)],
        'back': [('wood', 659, 659, 120, .8, 0), ('wood', 440, 440, 190, 1, 55)], 'toggle': [('wood', 784, 784, 150, 1, 0)],
        'edge': [('wood', 175, 165, 110, 1, 0)],
        'launch': [('wood', n, n, 420, .8, i * 85) for i, n in enumerate((392, 523, 659, 988))] + [('warm', 262, 262, 900, .45, 250)],
        'hello': [('wood', 587, 587, 220, .9, 0), ('wood', 880, 880, 380, 1, 110)],
        'capture': [('wood', 1175, 1175, 70, 1, 0), ('wood', 880, 880, 130, .9, 60)],
        'error': [('wood', 247, 247, 200, 1, 0), ('wood', 208, 208, 320, 1, 130)]}),
    'Glass': ('Clear and bright', {
        'move': [('glass', 1319, 1319, 110, 1, 0)], 'select': [('glass', 1047, 1047, 260, .7, 0), ('glass', 1568, 1568, 380, 1, 50)],
        'back': [('glass', 1319, 1319, 200, .8, 0), ('glass', 880, 880, 320, 1, 60)], 'toggle': [('glass', 1760, 1760, 240, 1, 0)],
        'edge': [('glass', 392, 392, 160, 1, 0)], 'launch': [('glass', n, n, 900, .8, i * 95) for i, n in enumerate((523, 784, 1047, 1568))],
        'hello': [('glass', 1175, 1175, 350, .9, 0), ('glass', 1760, 1760, 600, 1, 120)],
        'capture': [('glass', 2093, 2093, 110, 1, 0), ('glass', 1568, 1568, 220, .9, 70)],
        'error': [('glass', 466, 466, 260, 1, 0), ('glass', 415, 415, 420, 1, 140)]}),
    'Deep': ('Low and quiet thumps', {
        'move': [('sine', 190, 110, 60, 1, 0)], 'select': [('sine', 260, 130, 120, 1, 0), ('warm', 392, 392, 160, .35, 20)],
        'back': [('sine', 200, 85, 150, 1, 0)], 'toggle': [('sine', 150, 240, 110, 1, 0)], 'edge': [('sine', 105, 70, 120, 1, 0)],
        'launch': [('sine', 130, 55, 650, 1, 0), ('warm', 196, 196, 900, .5, 120), ('warm', 294, 294, 800, .4, 240)],
        'hello': [('sine', 196, 196, 180, 1, 0), ('sine', 294, 294, 300, 1, 120)],
        'capture': [('sine', 330, 160, 70, 1, 0), ('sine', 260, 120, 110, .9, 90)],
        'error': [('sine', 140, 95, 170, 1, 0), ('sine', 125, 75, 260, 1, 170)]}),
    'Clicks': ('Like real switches', {
        'move': [('noise', 5200, 0, 9, 1, 0)], 'select': [('noise', 4200, 0, 12, 1, 0), ('sine', 320, 190, 32, .7, 0), ('noise', 6500, 0, 8, .6, 62)],
        'back': [('noise', 2300, 0, 14, 1, 0), ('sine', 240, 150, 36, .7, 0)], 'toggle': [('noise', 3600, 0, 10, 1, 0), ('noise', 5600, 0, 9, .8, 38)],
        'edge': [('noise', 900, 0, 26, 1, 0), ('sine', 130, 90, 45, .8, 0)],
        'launch': [('noise', 3000, 0, 16, 1, 0), ('sine', 220, 70, 260, .9, 0), ('noise', 5200, 0, 12, .7, 120), ('noise', 6800, 0, 10, .6, 200)],
        'hello': [('noise', 4200, 0, 12, 1, 0), ('noise', 5600, 0, 12, 1, 110), ('sine', 420, 420, 110, .6, 110)],
        'capture': [('noise', 6800, 0, 20, 1, 0), ('noise', 3200, 0, 34, .9, 85)],
        'error': [('noise', 1100, 0, 34, 1, 0), ('noise', 900, 0, 44, 1, 130)]}),
    'Air': ('Soft swells without an attack', {
        'move': [('air', 440, 440, 120, 1, 0)], 'select': [('air', 523, 523, 280, .8, 0), ('air', 784, 784, 320, 1, 50)],
        'back': [('air', 587, 587, 220, .8, 0), ('air', 392, 392, 320, 1, 50)], 'toggle': [('air', 523, 659, 260, 1, 0)],
        'edge': [('air', 196, 196, 190, 1, 0)], 'launch': [('air', n, n, 1200, .7, i * 130) for i, n in enumerate((262, 392, 523, 784))],
        'hello': [('air', 523, 523, 380, .9, 0), ('air', 784, 784, 560, 1, 140)], 'capture': [('air', 880, 660, 220, 1, 0)],
        'error': [('air', 277, 262, 280, 1, 0), ('air', 233, 220, 420, 1, 160)]}),
    'Arcade': ('8-bit beeps', {
        'move': [('square', 660, 660, 32, 1, 0)], 'select': [('square', 988, 988, 60, 1, 0), ('square', 1319, 1319, 150, 1, 60)],
        'back': [('square', 784, 784, 55, 1, 0), ('square', 523, 523, 110, 1, 55)], 'toggle': [('square', 523, 1047, 95, 1, 0)],
        'edge': [('square', 165, 110, 80, 1, 0)], 'launch': [('square', n, n, 90 if i < 5 else 320, 1, i * 75) for i, n in enumerate((523, 659, 784, 1047, 1319, 1568))],
        'hello': [('square', 784, 784, 70, 1, 0), ('square', 1047, 1047, 70, 1, 75), ('square', 1568, 1568, 190, 1, 150)],
        'capture': [('square', 2093, 1047, 110, 1, 0)], 'error': [('square', 220, 208, 130, 1, 0), ('square', 156, 147, 260, 1, 140)]}),
    'Bells': ('Small and musical', {
        'move': [('bell', 1047, 1047, 90, 1, 0)], 'select': [('bell', 784, 784, 260, .8, 0), ('bell', 1175, 1175, 380, 1, 70)],
        'back': [('bell', 1175, 1175, 200, .8, 0), ('bell', 784, 784, 340, 1, 70)], 'toggle': [('bell', 1319, 1319, 240, 1, 0)],
        'edge': [('bell', 330, 330, 170, 1, 0)], 'launch': [('bell', n, n, 1000, .75, i * 110) for i, n in enumerate((587, 740, 880, 1175))],
        'hello': [('bell', 880, 880, 320, .9, 0), ('bell', 1319, 1319, 560, 1, 130)],
        'capture': [('bell', 1568, 1568, 100, 1, 0), ('bell', 1175, 1175, 240, .9, 80)],
        'error': [('bell', 415, 415, 260, 1, 0), ('bell', 349, 349, 440, 1, 150)]}),
    'Classic': ('The sounds until now', {
        'move': [('sine', 1900, 1750, 28, 1, 0)], 'select': [('sine', 880, 880, 45, 1, 0), ('sine', 1320, 1320, 70, 1, 45)],
        'back': [('sine', 1100, 1100, 40, 1, 0), ('sine', 740, 740, 60, 1, 40)], 'toggle': [('sine', 1400, 1600, 40, 1, 0)],
        'edge': [('sine', 260, 180, 70, 1, 0)], 'launch': [('sine', n, n, 90 if i < 3 else 260, 1, i * 90) for i, n in enumerate((523, 659, 784, 1047))],
        'hello': [('sine', 660, 990, 120, 1, 0), ('sine', 1320, 1320, 160, 1, 120)],
        'capture': [('sine', 2400, 1800, 30, 1, 0), ('sine', 1600, 1200, 60, 1, 30)],
        'error': [('sine', 330, 300, 90, 1, 0), ('sine', 250, 230, 120, 1, 90)]})}

EVEN = {'Arcade': .36, 'Air': .75, 'Glass': 1.15, 'Clicks': 1.3}  # so that the sets sound equally loud


def render(notes, peak):
    """Samples from -1 to 1, as loud as `peak`."""
    out = [0.0] * int(RATE * max(ms + at for _, _, _, ms, _, at in notes) / 1000 + RATE * .006)
    for voice, f0, f1, ms, gain, at in notes:
        start, n = int(RATE * at / 1000), int(RATE * ms / 1000)
        if voice == 'noise':  # a click: noise around one pitch, gone at once
            rnd, low, band = random.Random(int(f0)), 0.0, 0.0
            k = 2 * math.sin(math.pi * f0 / RATE)
            for i in range(n):
                high = rnd.uniform(-1, 1) - low - .6 * band
                band += k * high
                low += k * band
                out[start + i] += band * gain * (1 - i / n) ** 3
            continue
        parts, attack = VOICES.get(voice, ([], 2))
        if voice == 'square':  # without the overtones that the sampling rate cannot hold
            parts = [(h, 1 / h, 1) for h in (1, 3, 5, 7, 9) if h * max(f0, f1) < RATE / 2.2]
        attack = max(1, RATE * attack / 1000)
        for multiple, loud, fade in parts:
            phase, step = 0.0, 2 * math.pi * multiple / RATE
            if voice == 'square':
                shape = lambda t: min(1, (1 - t) * 5)
            else:
                shape = lambda t, fade=fade: (1 - t) * math.exp(-4.2 * fade * t)
            for i in range(n):
                t = i / n
                phase += step * (f0 + (f1 - f0) * t)
                out[start + i] += math.sin(phase) * loud * gain * shape(t) * min(1, i / attack)
    top = max(map(abs, out)) or 1
    tail = min(len(out), int(RATE * .004))
    for i in range(tail):  # never ends with a crack
        out[-1 - i] *= i / tail
    return [v * peak / top for v in out]


def write(path, samples):
    data = array.array('h', (int(v * 32767) for v in samples))
    if sys.byteorder == 'big':
        data.byteswap()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    with wave.open(str(tmp), 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data.tobytes())
    tmp.replace(path)


def own_sets():
    """The folders with sounds of one's own."""
    try:
        return sorted((d.name for d in OWN.iterdir() if d.is_dir() and not d.name.startswith('.') and d.name not in SETS
                       and any(own_file(d.name, e) for e in EVENTS)), key=str.casefold)
    except OSError:
        return []


def own_file(name, event):
    return next((f for t in TYPES if (f := OWN / name / (event + t)).is_file()), None)


def file(name, event):
    """The file of a sound, made if need be; None: there is none."""
    if name not in SETS:
        return own_file(name, event)
    path = CACHE / name / (event + '.wav')
    if not path.exists():
        write(path, render(SETS[name][1][event], EVENTS[event][1] * EVEN.get(name, 1)))
    return path


def about(name):
    if name in SETS:
        return SETS[name][0]
    return f'{sum(bool(own_file(name, e)) for e in EVENTS)} of {len(EVENTS)} sounds · Music/Omnix Sounds'
