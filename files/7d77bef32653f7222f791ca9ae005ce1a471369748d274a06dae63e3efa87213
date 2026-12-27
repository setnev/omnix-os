"""The on-screen keyboard: its layouts, the text being edited, and the suggestions above the keys.

TextEntry knows nothing about drawing or controllers; shell.py drives it and shell_paint.py draws it."""
import os
import re
import threading
from collections import Counter
from pathlib import Path

from finder import norm

# Every layer is twelve keys wide, so that moving up and down stays in one column.
LAYERS = {
    'letters': ['1234567890-=', 'qwertyuiop[]', "asdfghjkl;'\\", ['Shift', *'zxcvbnm,./', 'Shift']],
    'symbols': ['!@#$%^&*()_+', '`~{}|:"<>?€£', '¥¢§°±×÷…–—•¿', ['Shift', *'¡«»“”‘’©®™', 'Shift']],
    'accents': ['àáâäãåæçčćđð', 'èéêëęėìíîïįß', 'ñńòóôöõøœřšś', ['Shift', *'ùúûüůýÿžźż', 'Shift']]}
NEXT_LAYER = {'letters': ('symbols', '#+='), 'symbols': ('accents', 'áéñ'), 'accents': ('letters', 'abc')}
KEY_ACTIONS = ['Symbols', 'Start', '◀', 'Space', '▶', 'End', '⌫', 'Done']
WIDTHS = {'Symbols': 1.5, 'Space': 3.5, '⌫': 1.5, 'Done': 1.5}  # in keys; everything else is 1
SHIFTED = dict(zip("1234567890-=[];'\\,./", '!@#$%^&*()_+{}:"|<>?'))
PAD = ['123', '456', '789', ['⌫', '0', 'Done']]
FIRST = 12   # the Q
LIMIT = 256
OFFERS = 6   # suggestions at a time


class TextEntry:
    def __init__(self, title, text='', on_change=None, on_done=None, secret=False, hint='', hold='normal', digits=False,
                 words=None):
        self.hold = hold  # security level of Done
        self.digits = digits  # a number pad, for the PIN
        self.title, self.secret, self.hint = title, secret, hint
        self.on_change, self.on_done = on_change, on_done
        self.words = None if secret or digits else words  # words(text, caret) -> [(label, text, caret)]
        self.text = text
        self.cursor = 4 if digits else FIRST
        self.column = None    # kept while moving up and down
        self.shift = 0        # 1: the next character, 2: locked
        self.layer = 'letters'
        self.reveal = False
        self.offer = None     # the suggestion that has the focus, instead of a key

    # ----- the text -----
    @property
    def text(self):
        return self._text

    @text.setter
    def text(self, text):
        self._text = text
        self.caret = len(text)
        self.settle()

    def settle(self):
        """Keep what is there: the next suggestions start from it."""
        self.choice, self.base, self.offers = -1, None, None

    def edit(self, text, caret):
        self._text, self.caret = text, caret
        self.settle()
        if self.on_change:
            self.on_change(text)

    def type(self, s):
        if self.digits and not (s in '0123456789' and len(self.text) < 8):
            return
        if len(self.text) + len(s) <= LIMIT:
            self.edit(self.text[:self.caret] + s + self.text[self.caret:], self.caret + len(s))

    def backspace(self):
        if self.caret:
            self.edit(self.text[:self.caret - 1] + self.text[self.caret:], self.caret - 1)

    def delete(self):
        if self.caret < len(self.text):
            self.edit(self.text[:self.caret] + self.text[self.caret + 1:], self.caret)

    def go(self, place):
        """Move the text cursor: -1, 1, 'start' or 'end'."""
        new = {'start': 0, 'end': len(self.text)}.get(place)
        if new is None:
            new = max(0, min(len(self.text), self.caret + place))
        if new != self.caret:
            self.caret = new
            self.settle()

    # ----- suggestions -----
    def suggestions(self):
        if self.words is None:
            return []
        if self.offers is None:
            found = self.words(self.text, self.caret)
            if found is None:  # still being collected
                return []
            self.offers = found
        if self.offer is not None:
            self.offer = min(self.offer, len(self.offers) - 1) if self.offers else None
        return self.offers

    def cycle(self, step):
        """Put the next or previous suggestion in the text. Past either end comes back what was typed."""
        offers = self.suggestions()
        if not offers:
            return False
        self.choose((self.choice + 1 + step) % (len(offers) + 1) - 1)
        return True

    def choose(self, i):
        if self.base is None:
            self.base = (self.text, self.caret)
        self.choice = i
        self._text, self.caret = self.base if i < 0 else self.offers[i][1:]
        if self.on_change:
            self.on_change(self._text)

    def on_offers(self):
        """Whether the focus is on the suggestions. It goes back to the keys by itself when there are none left."""
        if self.offer is not None and not self.suggestions() and self.offers is not None:
            self.offer = None
        return self.offer is not None

    def to_offers(self):
        """From the top row of keys to the suggestion above it. False when there is none."""
        offers = self.suggestions()
        if not offers:
            return False
        if self.column is None:
            r, c = self.where()
            self.column = self.centers(r)[c]
        self.offer = max(0, self.choice) if self.choice >= 0 else min(len(offers) - 1, int(self.column * len(offers) / FIRST))
        return True

    def take(self):
        """Select on a suggestion: it is the text now, and what is offered next goes on from it."""
        self.choose(self.offer)
        self.settle()
        self.offer = 0
        self.on_offers()

    # ----- the keys -----
    def rows(self):
        return PAD if self.digits else [*LAYERS[self.layer], KEY_ACTIONS]

    def label(self, key):
        if key == 'Symbols':
            return NEXT_LAYER[self.layer][1]
        if key == 'Start':  # of the line; Start is a button of the controller
            return 'Home'
        if key == 'Shift':
            return 'LOCK' if self.shift == 2 else 'Shift'
        if len(key) == 1 and self.shift:
            if key in SHIFTED and self.layer == 'letters':
                return SHIFTED[key] if self.shift == 1 else key
            if len(key.upper()) == 1:
                return key.upper()
        return key

    def width(self, key):
        return 1 if self.digits else WIDTHS.get(key, 1)

    def where(self):
        n = 0
        for r, keys in enumerate(self.rows()):
            if self.cursor < n + len(keys):
                return r, self.cursor - n
            n += len(keys)
        return len(self.rows()) - 1, 0

    def key(self):
        r, c = self.where()
        return self.rows()[r][c]

    def centers(self, r):
        x, out = 0, []
        for key in self.rows()[r]:
            out.append(x + self.width(key) / 2)
            x += self.width(key)
        return out

    def move(self, action, outside=False):
        """outside: what is above the suggestions belongs to the page (True is returned then), not to the bottom row."""
        rows = self.rows()
        if self.on_offers():
            offers = self.suggestions()
            if not offers:  # still being collected
                self.offer = None
            elif action in ('left', 'right'):
                self.offer = (self.offer + (1 if action == 'right' else -1)) % len(offers)
                self.column = None
                return False
            else:
                if self.column is None:
                    self.column = (self.offer + .5) * FIRST / len(offers)
                self.offer = None
                if action == 'up' and outside:
                    return True
                r = 0 if action == 'down' else len(rows) - 1
                centers = self.centers(r)
                self.cursor = sum(map(len, rows[:r])) + min(range(len(centers)), key=lambda i: abs(centers[i] - self.column))
                return False
        if action == 'up' and self.where()[0] == 0 and self.to_offers():
            return False
        r, c = self.where()
        if action in ('left', 'right'):
            c = (c + (1 if action == 'right' else -1)) % len(rows[r])
            self.column = None
        else:
            if self.column is None:
                self.column = self.centers(r)[c]
            r = (r + (1 if action == 'down' else -1)) % len(rows)
            centers = self.centers(r)
            c = min(range(len(centers)), key=lambda i: abs(centers[i] - self.column))
        self.cursor = sum(len(k) for k in rows[:r]) + c

    def on_key_done(self):
        return self.offer is None and self.key() == 'Done'

    def repeats(self):
        """Whether the key goes on while it is held. Not the numbers of a PIN: one too many cannot be seen."""
        key = self.key()
        return self.offer is None and (key in ('⌫', 'Space', '◀', '▶') or len(key) == 1 and not self.digits)

    def to_done(self):
        self.offer = None
        self.cursor = sum(map(len, self.rows())) - 1

    def press(self, key=None):
        if key is None and self.on_offers():
            self.take()
            return None
        key = key or self.key()
        if key == 'Shift':
            self.shift = (self.shift + 1) % 3
        elif key == 'Symbols':
            self.layer = NEXT_LAYER[self.layer][0]
        elif key in ('◀', '▶', 'Start', 'End'):
            self.go({'◀': -1, '▶': 1, 'Start': 'start', 'End': 'end'}[key])
        elif key == 'Space':
            self.type(' ')
        elif key == '⌫':
            self.backspace()
        elif key == 'Done':
            return 'done'
        else:
            self.type(self.label(key))
            if self.shift == 1:
                self.shift = 0
        return None


# ----- where suggestions come from -----
NAMES = """Living room;Bedroom;Kitchen;Basement;Office;Game room;Guest room;Upstairs;Downstairs;Garage;Den
Player one;Player two;Player three;Player four;First player;Second player;Guest controller;Spare controller
Mint controller;Black controller;White controller;Red controller;Blue controller;Green controller;Purple controller
Pink controller;Yellow controller;Orange controller;Gray controller;Silver controller;Gold controller;My controller
Main controller;Wireless controller;Wired controller;Left controller;Right controller;Arcade stick;Racing wheel
Dark theme;Light theme;Night theme;Summer theme;Winter theme;Autumn theme;Spring theme;Halloween theme;Holiday theme
Dark blue;Dark green;Dark red;Dark purple;Light blue;Light green;Light gray;Bright;Soft;Warm;Cool;High contrast
Game console;Home console;Gaming console;Family console;Media center;Desktop computer;Console;Machine;Computer
Kids;Adults;Parents;Family;Friends;Everyone;Careful;Very careful;Instant;Quick;Short hold;Long hold;Needs the PIN
For the kids;For guests;For everyone;Favorite;Default;Custom;Test;Backup;New;Old""".replace('\n', ';').split(';')
WORD = re.compile(r"\w(?:[\w'’.&-]*\w)?")


class Words:
    """Suggestions out of a list of names: the rest of the word, the word after it, and whole names."""
    def __init__(self, names, ready=None):
        self.ready = False
        self.done = ready
        self.names = list(names)
        threading.Thread(target=self.collect, name='words', daemon=True).start()

    def collect(self):
        count, forms, after = Counter(), {}, {}
        seen = {}
        for name in self.names:
            last = None
            for word in WORD.findall(name):
                key = seen.get(word)
                if key is None:
                    key = seen[word] = norm(word).replace(' ', '')
                if key:
                    count[key] += 1
                    forms.setdefault(key, Counter())[word] += 1
                    if last:
                        after.setdefault(last, Counter())[key] += 1
                    last = key
        self.count, self.after = count, after
        self.forms = {key: c.most_common(1)[0][0] for key, c in forms.items()}
        self.whole = sorted({(norm(n), n) for n in self.names if n}, key=lambda t: (len(t[0]), t[0]))
        self.ready = True
        if self.done:
            self.done()

    def __call__(self, text, caret):
        if not self.ready:
            return None
        start = max((i + 1 for i, c in enumerate(text[:caret]) if c.isspace()), default=0)
        end = next((i for i in range(caret, len(text)) if text[i].isspace()), len(text))
        first = start
        while start < caret and text[start] in '-"(“':  # a search for -word or "words"
            start += 1
        typed = text[start:caret]
        if ':' in typed:
            return []
        key = norm(typed).replace(' ', '')
        if typed and not key:
            return []
        before = norm(text[:start]).split()
        follow = self.after.get(before[-1], {}) if before else {}
        if key:
            found = [k for k in self.count if k.startswith(key) and k != key]
            found.sort(key=lambda k: (-follow.get(k, 0), -self.count[k], len(k), k))
        else:
            found = sorted(follow, key=lambda k: (-follow[k], k))
        out, known = [], {text.casefold()}

        def add(label, new, at):
            if new.casefold() not in known and len(new) <= LIMIT:
                known.add(new.casefold())
                out.append((label, new, at))
        whole = []
        everything = norm(text)
        if len(everything) >= 2 and start == first and not text[caret:].strip():
            whole = [name for k, name in self.whole if k.startswith(everything) and k != everything][:OFFERS]
        if key in self.count:  # a word is complete: more likely a name that goes on from it
            for name in [n for n in whole if norm(n).startswith(everything + ' ')][:OFFERS - 2]:
                add(name, name, len(name))
        for k in found[:OFFERS - min(2, len(whole))]:
            if len(out) >= OFFERS:
                break
            word = self.forms[k]
            add(word, text[:start] + word + text[end:], start + len(word))
        for name in whole:
            if len(out) >= OFFERS:
                break
            add(name, name, len(name))
        return out


class Folders:
    """Suggestions for a folder path. Reads in the background: a network share can take its time."""
    def __init__(self, ready=None):
        self.done, self.seen = ready, {}

    def read(self, folder):
        try:
            with os.scandir(folder) as entries:
                names = sorted((e.name for e in entries if e.is_dir()), key=str.casefold)
        except OSError:
            names = []
        self.seen[folder] = names
        if self.done:
            self.done()

    def __call__(self, text, caret):
        if caret < len(text):
            return []
        if not text:
            return [(p, p, len(p)) for p in ('~/', '/')]
        if '/' not in text or text[0] not in '/~':
            return []
        head, _, typed = text.rpartition('/')
        folder = str(Path(head + '/').expanduser()) if head != '~' else str(Path.home())
        if folder not in self.seen:
            self.seen[folder] = None
            threading.Thread(target=self.read, args=(folder,), name='folders', daemon=True).start()
        if self.seen[folder] is None:
            return None
        names = [n for n in self.seen[folder] if n.casefold().startswith(typed.casefold()) and (typed or n[0] != '.')]
        return [(n, f'{head}/{n}/', len(head) + len(n) + 2) for n in names[:OFFERS]]
