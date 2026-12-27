"""Who is playing: signing in, locks, the Control Center page for profiles, and what needs an administrator.

Pages of Shell; people.py keeps the data and people_paint.py draws. An administrator's approval is asked in one place,
Shell.action: needs_admin() says for which buttons."""
import time
from pathlib import Path

from gi.repository import GLib

import people
from controller_slots import load_assignments
from gamepad import SWAPPED
from people import LONGEST, MOST, NAME, SHORTEST, Lock
from shell_data import Query

PICTURES = Path.home() / 'Pictures/Avatars'
SYMBOLS = ('Initial', 'Star', 'Heart', 'Bolt', 'Moon', 'Sun', 'Flame', 'Leaf', 'Crown', 'Diamond', 'Rocket', 'Planet',
           'Ghost', 'Cat', 'Controller')
AVATAR_COLORS = {'Cyan': (0, .72, .90), 'Blue': (.26, .46, .96), 'Purple': (.52, .34, .90), 'Pink': (.88, .30, .60),
                 'Red': (.84, .24, .24), 'Orange': (.90, .48, .14), 'Yellow': (.80, .62, .08), 'Green': (.18, .62, .34),
                 'Teal': (.10, .58, .56), 'Slate': (.36, .42, .52)}
# Control Center pages where every change is for an administrator. Elsewhere only Critical buttons are.
ADMIN_PAGES = ('network', 'security', 'system')
ADMIN_BUTTONS = ('people.admin.', 'guard.', 'sheet.parental', 'power.desktop', 'wifi', 'controllers.forget', 'drives.')
# Not for an administrator although they are Critical or on one of those pages, unless an administrator says otherwise
FOR_ALL = ('power.sleep', 'power.restart', 'power.shutdown')
START, AGAIN, CANCEL = 6, 4, 5  # the buttons that end a sequence, start it again and leave
DIALOGS = ('pick', 'textentry', 'timeedit', 'color')


class PeoplePages:
    def init_people(self):
        self.people = people.People()
        self.people.adopt_pin()
        self.signin = None       # {'cursor', 'moved', 'first'} while the profiles are shown
        self.lock = None         # a button sequence being pressed
        self.linking = None      # (person, when it started, continue with)
        self.approved = False    # an administrator said yes to what is being done
        self.granted = False     # the very next action is the approved one
        self.stay = set()        # controllers whose owner was not switched to
        self.seen_down = {}      # event path -> buttons down
        self.hush_until = self.quiet_until = 0  # presses that already did something are not used twice

    def quiet(self, seconds=.5):
        self.quiet_until = time.monotonic() + seconds
        self.ui.release_hold()

    def hush(self):
        """Until every button is up again: some of them only act when they are let go."""
        self.hush_until = time.monotonic() + 5
        self.quiet()

    def is_quiet(self):
        now = time.monotonic()
        return now < self.quiet_until or now < self.hush_until

    # ----- signing in -----
    def start_people(self):
        """When the launcher starts."""
        if self.people.needs_sign_in():
            self.open_signin(first=True)

    def open_signin(self, first=False):
        ui = self.ui
        if not first and (ui.running or ui.external):
            ui.message('Close the game before changing to another profile.', 5)
            return
        everyone = self.people.list
        self.signin = {'cursor': everyone.index(self.people.me), 'moved': False, 'first': first}
        ui.overlay = 'signin'
        ui.controllers.refresh()
        ui.area.queue_draw()

    def new_person(self):
        """Forget what was on screen for somebody else."""
        self.query = Query()
        self.finder = self.subject = self.saves = None
        self.word_lists, self.button_cache = {}, (0, [])
        self.lib_cursor = self.menu_cursor = 0
        self.lib_focus = 'grid'
        self.lib_cache = self.lib_keep = self.mini = self.collecting = None
        self.shelf, self.cols, self.coll_cursor, self.lib_parent, self.lib_group = 0, {}, 0, 'home', ''
        self.drawers.clear()
        self.ui.update_groups()

    def locked_out(self):
        """Nobody has signed in yet, so nothing else may open."""
        return bool(self.signin and self.signin['first'])

    def signin_action(self, action):
        ui, s = self.ui, self.signin
        n = len(self.people.list)
        if action in ('left', 'right', 'up', 'down'):
            s['moved'] = True
            step = {'left': -1, 'right': 1, 'up': -6, 'down': 6}[action]
            if 0 <= s['cursor'] + step < n:
                s['cursor'] += step
        elif action == 'back' and not s['first']:
            self.leave_signin()
        elif action in ('play', 'properties', 'steam', 'consoles', 'back'):
            # a linked controller is its owner's way in, unless somebody was chosen with it
            person = None if s['moved'] else self.people.owner(ui.controllers.key_for(ui.active_pad))
            if person:
                s['cursor'] = self.people.list.index(person)
            elif action != 'play':
                return
            self.enter(person or self.people.list[s['cursor']])

    def leave_signin(self):
        """Nobody else after all: the page that was open, as it was."""
        self.signin, self.ui.overlay = None, self.page
        self.ui.area.queue_draw()

    def enter(self, person):
        """Sign somebody in, after their lock if they have one."""
        if not (self.signin and self.signin['first']) and person['id'] == self.people.current:
            self.leave_signin()
            return
        self.unlock(person, 'Sign in', lambda: self.switch_to(person['id']))

    def switch_to(self, ident):
        """Change to another person: everything that is their own is read again."""
        ui, s = self.ui, self.sys
        if ui.running or ui.external:
            ui.message('Close the game before changing to another profile.', 5)
            return
        first, self.signin = self.locked_out(), None
        person = self.people.get(ident)
        if ident != self.people.current:
            if ui.save_id:
                GLib.source_remove(ui.save_id)
                ui.save_id = 0
            ui.remember()
            self.people.current = ident
            self.people.save()
            s.reload_prefs()
            self.theme.load()
            ui.reload_person()
            ui.controllers.assignments = load_assignments()
            ui.controllers.refresh()
            ui.controllers.sync_ps5(again=True)
            self.new_person()
        self.stay.clear()
        self.play_ok = None
        self.quiet()
        self.clear_stack()
        start = self.theme['start']
        self.shelf, self.cols = 0, {}
        if start == 'library':
            self.top_library()
        elif start == 'favorites':
            self.go('favorites')
        else:
            self.go('home')
        if not first or len(self.people.list) > 1:
            ui.message('Hello, ' + person['name'] + '.', 3)

    def pad_pressed(self, path, down):
        """Every change of every controller's buttons. True when the press is used up here."""
        new = down - self.seen_down.get(path, frozenset())
        self.seen_down[path] = down
        ui = self.ui
        if self.hush_until and not any(self.seen_down.values()):
            self.hush_until = 0
            self.quiet(.25)
        if not new:
            return
        if self.lock and ui.overlay == 'lock':
            for button in sorted(new):
                self.lock_press(button, path)
            return
        if self.linking:
            self.link_press(path, new)
            return
        if self.signin or ui.external or ui.running or self.people.switch == 'off' or self.is_quiet():
            return
        key = ui.controllers.key_for(path)
        owner = self.people.owner(key)
        if not owner or owner['id'] == self.people.current or key in self.stay or ui.overlay in (*DIALOGS, 'display-confirm', 'lock') \
                or self.live() in ('order', 'mapping', 'scope', 'test') or ui.overlay == 'padview':
            return
        self.hush()

        def answer(value):
            if value == 'switch':
                self.unlock(owner, 'Sign in', lambda: self.switch_to(owner['id']))
            else:
                self.stay.add(key)
        if self.people.switch == 'auto':
            self.stay.add(key)  # asked once for a lock, not at every press
            return answer('switch')
        self.pick(f"Switch to {owner['name']}?", [('Switch', '', 'switch'), (f"Stay with {self.people.me['name']}", '', 'stay')], None,
                  answer, detail=f"This controller belongs to {owner['name']}.", secs='normal', id='switch profile')

    # ----- locks -----
    def unlock(self, person, title, go, parent=None, why=''):
        """Continue with `go` once the person's PIN or sequence is right. why: what it is asked for."""
        ui, lock = self.ui, self.people.lock(person['id'])
        if not lock.is_set:
            go()
            return
        parent = parent or ui.overlay
        if lock.wait():
            ui.message(f'Too many wrong tries. Try again in {lock.wait()} seconds.', 5)
            return

        def check(text):
            if lock.check(text):
                go()
            elif lock.wait():
                ui.message(f'Too many wrong tries. Try again in {lock.wait()} seconds.', 5)
            else:
                self.ui.feel('error')
                ask('Wrong PIN. Try again.' if lock.kind == 'pin' else 'That was not right. Try again.')

        def ask(hint=''):
            ui.overlay = parent
            if lock.kind == 'pin':
                self.keyboard(f"{title} · {person['name']}", '', on_done=check, secret=True, hint=hint or (why + ' ' if why else '') + 'Enter the PIN',
                              hold='normal', digits=True)
            else:
                self.open_lock(title, person, check, hint or why or 'Press your button sequence')
        ask()

    def open_lock(self, title, person, done, text, show=False, parent=None):
        self.lock = {'title': title, 'person': person, 'done': done, 'text': text, 'show': show, 'pressed': [], 'path': None,
                     'parent': parent or self.ui.overlay}
        self.ui.overlay = 'lock'
        self.ui.release_hold()
        self.ui.area.queue_draw()

    def lock_press(self, button, path=None):
        lock = self.lock
        if self.is_quiet() or lock['path'] not in (None, path):
            return
        if button == CANCEL:
            self.close_lock()
        elif button == AGAIN:
            lock['pressed'].clear()
            lock['path'] = None
        elif button == START:
            if lock['pressed']:
                self.close_lock()
                lock['done'](Lock.text(lock['pressed']))
        elif button in people.KEYS and len(lock['pressed']) < LONGEST:
            lock['pressed'].append(button)
            lock['path'] = path
        self.ui.area.queue_draw()

    def close_lock(self):
        path = self.lock['path']
        self.ui.overlay, self.lock = self.lock['parent'], None
        self.quiet(.2) if path == 'keyboard' else self.hush()

    def prove_admin(self, what, go):
        """For what makes a Critical button easier to press: an administrator's own PIN or sequence, also when signed in."""
        me, crowd = self.people.me, self.people
        locked = [p for p in crowd.admins() if crowd.lock(p['id']).is_set]
        if locked and self.approved and not me['admin']:
            return go()  # has just been given
        if not locked:
            if not me['admin']:
                return self.ui.message('An administrator has to set up a sign-in lock first.', 5)
            return self.pick('This needs your sign-in lock', [('Set up a lock', '', 'new'), ('Cancel', '', None)], '',
                             lambda v: v and self.choose_lock(me, then=go), secs='normal', id='needs a lock',
                             detail=f"A {self.guard.levels['critical']['name']} button is only made easier with it.")
        if me in locked:
            return self.unlock(me, what, go)
        if len(locked) == 1:
            return self.unlock(locked[0], what, go)
        self.pick('Which administrator?', [(p['name'], '', p['id']) for p in locked] + [('Cancel', '', None)], '',
                  lambda ident: ident and self.unlock(self.people.get(ident), what, go), detail=what, secs='normal', id='approve')

    def choose_lock(self, person, then=None):
        """None, PIN or button sequence. Whoever changes their own proves that it is them."""
        lock = self.people.lock(person['id'])
        mine = person['id'] == self.people.current

        def chosen(kind):
            if kind == 'none':
                lock.clear()
                self.ui.message(f"{person['name']} signs in without a PIN or sequence.", 4)
            elif kind == 'pin':
                self.new_lock_pin(person, then)
            elif kind == 'sequence':
                self.new_sequence(person, then)

        def ask():
            self.pick('Sign-In Lock', [('PIN', '4 to 8 digits', 'pin'),
                                       ('Button sequence', f'{SHORTEST} to {LONGEST} buttons', 'sequence'),
                                       ('No lock' if then is None else 'Not now', '', 'none' if then is None else 'later')],
                      lock.kind or 'none', chosen, detail=person['name'], secs='normal', id='sign in lock')
        if mine and lock.is_set:
            self.unlock(person, 'Change the lock', ask)
        else:
            ask()

    def save_lock(self, person, kind, text, then):
        self.people.lock(person['id']).put(kind, text)
        self.ui.message({'pin': 'The PIN', 'sequence': 'The button sequence'}[kind] + f" of {person['name']} is set.", 4)
        if callable(then):
            then()

    def new_lock_pin(self, person, then=None, hint=''):
        def again(first):
            if not Lock.valid(first):
                return self.new_lock_pin(person, then, 'Use 4 to 8 digits.')
            self.keyboard('Enter the new PIN again', '', secret=True, hint='To make sure', hold='normal', digits=True,
                          on_done=lambda second: self.save_lock(person, 'pin', first, then) if second == first else
                          self.new_lock_pin(person, then, 'The two did not match. Start again.'))
        self.keyboard('Choose a PIN', '', on_done=again, secret=True, hint=hint or '4 to 8 digits', hold='normal', digits=True)

    def new_sequence(self, person, then=None, hint=''):
        def again(first):
            if not Lock.good([int(b) for b in first.split()]):
                return self.new_sequence(person, then, f'Use {SHORTEST} to {LONGEST} buttons, and not just one of them.')
            self.open_lock('Press the sequence again', person, lambda second: self.save_lock(person, 'sequence', first, then)
                           if second == first else self.new_sequence(person, then, 'The two did not match. Start again.'),
                           'To make sure')
        self.open_lock('Choose a button sequence', person, again, hint or f'{SHORTEST} to {LONGEST} buttons', show=True)

    # ----- what needs an administrator -----
    def over_page(self):
        """The page under the dialogs that are open."""
        page = self.ui.overlay
        for _ in range(4):
            page = {'pick': self.pick_parent, 'textentry': self.entry_parent, 'lock': self.lock and self.lock['parent']}.get(page, page)
        return page

    def settings_category(self):
        """The Control Center page that the focus is on, also from a dialog that it opened."""
        page = self.ui.overlay
        for _ in range(3):
            page = {'pick': self.pick_parent, 'textentry': self.entry_parent,
                    'timeedit': (self.timeedit or {}).get('parent', 'sysset'), 'color': 'sysset'}.get(page, page)
        from shell import CATEGORIES
        return CATEGORIES[self.cat][0] if page == 'sysset' and not self.overview else None

    def needs_admin(self, button, category=None):
        """For somebody who is not an administrator: does this button need one? An administrator decides by its
        security level: Critical needs approval, any other level chosen for it does not."""
        if not button or self.people.me['admin']:
            return False
        ident = button[0]
        if ident.startswith(ADMIN_BUTTONS):
            return True
        own = (self.guard.buttons.get(ident) or {}).get('level')
        if own:
            return own == 'critical'
        if ident in FOR_ALL or category in ('personalize', 'homescreen'):
            return False
        if ident == 'sheet.card-match' and self.limited(self.people.me):
            return True  # another card has another rating
        level = self.guard.level(button)
        return level == 'critical' or category in ADMIN_PAGES and level != 'normal'

    def gate(self, action):
        """True when the action has to wait for an administrator."""
        page = self.ui.overlay
        if self.granted:
            self.granted, self.approved = False, True
            return False
        if page not in DIALOGS:
            self.approved = False
        if self.approved or self.people.me['admin'] or self.signin or page == 'lock':
            return False
        if action == 'properties' and page == 'textentry' and not self.entry_long():
            action = 'play'  # there + is Done as well
            button = self.entry_button()
        elif action == 'play':
            button = self.button()
        else:
            return False
        if not self.needs_admin(button, self.settings_category()):
            return False
        self.ask_admin(button[1], lambda: self.ui.action('play'))
        return True

    def ask_admin(self, what, go, why=''):
        """An administrator approves one action, with their own PIN or sequence. why: said to whoever asked."""
        ui = self.ui
        what = what.removeprefix('Choose: ').removeprefix('Done: ')
        before = (ui.overlay, self.entry, self.entry_parent, self.picker, self.pick_parent, self.set_adjust)
        base = self.over_page()
        if base in ('timeedit', 'color'):
            base = 'sysset'

        def approved():
            ui.overlay, self.entry, self.entry_parent, self.picker, self.pick_parent, self.set_adjust = before
            self.quiet()
            ui.notice = ''
            if before[0] == 'textentry':
                self.approved = True
                self.finish_entry()
            else:
                self.granted = True
                go()
                self.granted = False
            ui.area.queue_draw()

        locked = [p for p in self.people.admins() if self.people.lock(p['id']).is_set]
        ui.overlay = base

        def chosen(ident):
            if ident:
                self.unlock(self.people.get(ident), 'Approve ' + what, approved, parent=base, why=why)
        if len(locked) == 1:
            ui.message(why or 'An administrator has to approve this.', 6)
            chosen(locked[0]['id'])
            return
        # With no lock there is nothing to check: it is a reminder and no protection, and says so.
        self.pick('An administrator has to approve this',
                  [(p['name'], '' if locked else 'No lock', p['id']) for p in locked or self.people.admins()] + [('Cancel', '', None)],
                  '', chosen, detail=why or what, secs='normal', id='approve')

    # ----- Control Center › Profiles -----
    def rows_people(self):
        from shell import row
        crowd = self.people
        rows = [self.person_row(p) for p in crowd.list]
        if len(crowd.list) < MOST:
            rows.append(row('Add Profile', act=self.add_person, do='Add', hold='risky', id='people.admin.add'))
        rows += [row('Sign-In', 'Ask at startup' if crowd.ask else 'Automatic', act=lambda: self.open_sub('signins'))]
        if len(crowd.list) > 1 and (open_ := [p['name'] for p in crowd.admins() if not crowd.lock(p['id']).is_set]):
            rows.append(row('No Sign-In Lock', ', '.join(open_), detail='Anyone can sign in to this administrator profile and approve changes.',
                            act=lambda: self.choose_lock(next(p for p in crowd.admins() if not crowd.lock(p['id']).is_set)), id='people.admin.lock'))
        return rows

    def rows_signins(self):
        from shell import row
        crowd = self.people
        return [row('Profile Select at Startup', 'On' if crowd.ask else 'Off', 'toggle', act=self.flip_ask, on=crowd.ask, id='people.admin.ask',
                    detail='Profiles with a PIN or button sequence always ask for it, also when this is off.'),
                row('Unrecognized Controller', people.SWITCH[crowd.switch], 'cycle', adjust=self.step_switch, id='people.admin.switch',
                    detail='What happens when a controller that is linked to another profile is used.'),
                row('Controller IDs', f'{len(self.ui.controllers.connected)} connected', act=self.open_ids)]

    def rows_me(self):
        """The signed-in profile's own page."""
        from shell import row
        rows = self.person_rows(self.people.current, short=True)
        return rows + [row('Switch Profile', act=self.open_signin, do='Switch', id='people.switch')]

    def person_row(self, p):
        from shell import row
        crowd = self.people
        facts = ['Administrator' if p['admin'] else 'Standard', {'pin': 'PIN', 'sequence': 'Button sequence', None: ''}[crowd.lock(p['id']).kind],
                 'Signed in' if p['id'] == crowd.current else '']
        r = row(p['name'], ' · '.join(f for f in facts if f), act=lambda: self.open_person(p['id']), id='people.open.' + p['id'])
        r['person'] = p
        return r

    def flip_ask(self):
        self.people.ask = not self.people.ask
        self.people.save()

    def step_switch(self, d):
        keys = list(people.SWITCH)
        self.people.switch = keys[(keys.index(self.people.switch) + d) % len(keys)]
        self.people.save()

    def add_person(self):
        def done(text):
            color = list(AVATAR_COLORS)[len(self.people.list) % len(AVATAR_COLORS)]
            person = self.people.add(text, {'symbol': 'Initial', 'color': color})
            if not person:
                self.ui.message('Choose a name that is not in use yet.', 4)
                return
            self.open_person(person['id'])
            me = self.people.me
            if me['admin'] and not any(self.people.lock(p['id']).is_set for p in self.people.admins()):
                self.choose_lock(me, then=lambda: None)
                self.picker['title'] = 'Protect your own profile?'
                self.picker['detail'] = 'So that only you can approve what others change.'
        self.keyboard('Name of the new profile', '', on_done=done, hint=f'Up to {NAME} characters')

    def person_rows(self, ident, short=False):
        """short: as My Profile, without what only an administrator decides."""
        from shell import row
        crowd = self.people
        p = crowd.get(ident)
        if not p:
            return []
        mine = ident == crowd.current
        pre = 'people.mine.' if mine else 'people.admin.'
        lock = crowd.lock(ident)
        out = [row('Name', p['name'], act=lambda: self.rename_person(ident), id=pre + 'name'),
               row('Avatar', self.avatar_label(p), act=lambda: self.open_avatar(ident), id=pre + 'avatar'),
               row('Sign-In Lock', {'pin': 'PIN', 'sequence': 'Button sequence', None: 'None'}[lock.kind],
                   act=lambda: self.choose_lock(p), id=pre + 'lock')]
        if not mine:
            out.append(row('Sign in', act=lambda: self.enter(p), do='Sign in', id='people.enter'))
        if not short:
            out.append(row('Administrator', 'On' if p['admin'] else 'Off', 'toggle', act=lambda: self.flip_admin(ident), on=p['admin'],
                       hold='critical', id='people.admin.role'))
        if not p['admin'] and not short:
            out.append(row('Parental Controls', self.parental_label(p), act=lambda: self.open_parental(ident), id='people.admin.parental'))
        out.append(row('Linked Controllers', '', 'header'))
        present = {pad.key for pad in self.ui.controllers.connected}
        names = self.ui.controllers.names()
        for r in p['pads']:
            out.append(row(names.get(r['key'], {}).get('name') or r['name'], '' if r['key'] in present else 'Not connected', do='Unlink',
                           act=lambda k=r['key']: crowd.unlink(ident, k), id=pre + 'unlink', hold='risky'))
        out.append(row('Link Controller', act=lambda: self.start_link(ident), do='Link', id=pre + 'link', hold='risky'))
        if crowd.can_delete(ident) and not short:
            out += [row('', '', 'header'), row('Delete Profile', act=lambda: self.delete_person(ident), do='Delete', hold='critical',
                                               id='people.admin.delete')]
        return out

    def open_person(self, ident):
        """Somebody's own page. Of others, everything needs an administrator."""
        def rows():
            return self.person_rows(ident)
        self.push(self.people.get(ident)['name'], rows, paint='person', height=128)
        self.stack[-1]['person'] = ident

    def rename_person(self, ident):
        def done(text):
            name = self.people.free_name(text, ident)
            if not name:
                self.ui.message('Choose a name that is not in use yet.', 4)
                return
            self.people.get(ident)['name'] = name
            self.people.save()
            if self.stack:
                self.stack[-1]['title'] = name
        self.keyboard('Name of this profile', self.people.get(ident)['name'], on_done=done, hint=f'Up to {NAME} characters')
        if ident == self.people.current:
            self.entry.hold = 'normal'

    def flip_admin(self, ident):
        p = self.people.get(ident)
        if not self.people.set_admin(ident, not p['admin']):
            self.ui.message('One administrator has to stay.', 4)
        elif p['admin'] and not self.people.lock(ident).is_set:
            self.ui.message(f"{p['name']} is an administrator now. Set a PIN or button sequence as well.", 6)

    def delete_person(self, ident):
        name = self.people.get(ident)['name']
        self.pick(f'Delete {name}?', [('Keep', '', 'no'), ('Delete', 'Favorites, themes and settings', 'yes')], None,
                  lambda v: v == 'yes' and self.people.delete(ident) and (self.pop(), self.ui.message(f'{name} was deleted.', 4)),
                  hold=('yes',), id='delete profile')

    # avatars
    @staticmethod
    def avatar_label(p):
        a = p['avatar']
        return Path(a['picture']).stem if a.get('picture') else f"{a.get('symbol', 'Initial')} · {a.get('color', 'Cyan')}"

    def open_avatar(self, ident):
        from shell import row
        person = self.people.get(ident)

        def change(**values):
            person['avatar'] = {k: v for k, v in {**person['avatar'], **values}.items() if v}
            self.people.save()

        def pictures():
            try:
                files = sorted(f for f in PICTURES.iterdir() if f.suffix.lower() in ('.png', '.jpg', '.jpeg', '.webp'))
            except OSError:
                files = []
            if not files:
                self.ui.message('Put PNG, JPEG or WebP pictures in Pictures › Avatars first.', 6)
                return
            self.pick('Picture', [('No picture', '', '')] + [(f.stem, '', str(f)) for f in files[:200]],
                      person['avatar'].get('picture', ''), lambda v: change(picture=v), secs='normal', id='avatar picture')

        def rows():
            a, pre = person['avatar'], 'people.mine.' if ident == self.people.current else 'people.admin.'

            def step(key, names, default):
                names = list(names)
                now = a.get(key) if a.get(key) in names else default
                return lambda d: change(**{key: names[(names.index(now) + d) % len(names)], 'picture': ''})
            return [row('Symbol', a.get('symbol', 'Initial'), 'cycle', adjust=step('symbol', SYMBOLS, 'Initial'), id=pre + 'symbol', hold='normal'),
                    row('Color', a.get('color', 'Cyan'), 'cycle', adjust=step('color', AVATAR_COLORS, 'Cyan'), id=pre + 'colour', hold='normal'),
                    row('Picture', Path(a['picture']).stem if a.get('picture') else 'None', act=pictures, id=pre + 'picture')]
        self.push('Avatar', rows, paint='person', height=128)
        self.stack[-1]['person'] = ident

    # linking a controller
    def owner_row(self, key):
        """On a controller's own page: who it signs in."""
        from shell import row
        crowd, me = self.people, self.people.me
        owner = crowd.owner(key)
        ours = me['admin'] or owner in (None, me)

        def done(ident):
            if ident:
                crowd.link(ident, key, self.ui.controllers.names().get(key, {}).get('name', 'Controller'))
                self.stay.discard(key)
            elif owner:
                crowd.unlink(owner['id'], key)
        who = crowd.list if me['admin'] or not ours else [me]
        return row('Linked Profile', owner['name'] if owner else 'Nobody', id='people.mine.pad' if ours else 'people.admin.pad', act=lambda: self.pick(
            'Signs in', [(p['name'], '', p['id']) for p in who] + [('Nobody', '', None)], owner and owner['id'], done, id='people.pad', secs='risky'))

    def start_link(self, ident):
        from shell import row
        person = self.people.get(ident)

        def rows():
            return [row('Press any button on the controller', '', 'info'), row('B cancels', '', 'info')]

        def leave():
            self.linking = None
        self.push('Link a controller to ' + person['name'], rows, leave=leave)
        self.linking = (ident, time.monotonic() + .6)

    def link_press(self, path, new):
        ident, after = self.linking
        if time.monotonic() < after:
            return
        ui = self.ui
        self.hush()
        back = 0 if ui.profile in SWAPPED else 1
        key = ui.controllers.key_for(path)
        if key is None:
            ui.controllers.refresh()
            key = ui.controllers.key_for(path)
        self.pop()
        if back in new:
            return
        if key is None:
            ui.message('This controller has no ID to remember it by.', 5)
            return
        owner, person = self.people.owner(key), self.people.get(ident)
        name = ui.controllers.names().get(key, {}).get('name', 'Controller')
        if owner and owner['id'] != ident and not self.people.me['admin']:
            ui.message(f"{name} belongs to {owner['name']}.", 5)
            return
        self.people.link(ident, key, name)
        self.stay.discard(key)
        ui.message(f"{name} signs in {person['name']} now.", 4)

    # ----- which controller is which -----
    def open_ids(self):
        """What every controller is known by, to see whether it stays the same over USB, a receiver and Bluetooth."""
        from shell import row
        ui = self.ui
        ui.controllers.refresh()

        def rows():
            from feel import link
            out = []
            for pad in ui.controllers.connected:
                owner = self.people.owner(pad.key)
                pressed = bool(ui.pressed.get(pad.path))
                out += [row(pad.name, 'Pressed' if pressed else '', 'header'),
                        row('ID', pad.key[:12], 'info'),
                        row('Known by', ('USB port' if pad.port else 'Own address'), 'info'),
                        row('Port' if pad.port else 'Address', pad.address[-46:], 'info'),
                        row('Connection', link(pad.path)['link'], 'info'),
                        row('Linked Profile', owner['name'] if owner else 'Nobody', 'info')]
            return (out or [row('No controllers connected.', '', 'info')]) + [
                row('', '', 'header'), row('Refresh', act=ui.controllers.refresh, do='Refresh')]
        self.push('Controller IDs', rows)
