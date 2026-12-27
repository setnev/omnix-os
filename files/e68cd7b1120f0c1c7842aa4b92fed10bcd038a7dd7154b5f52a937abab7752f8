"""Control Center: Security levels and button permissions. Pages of Shell; pages.py has their places."""
import time

import guard
from pages import BUTTONS, BUTTON_GROUPS, CATEGORIES, CHANGE, LATER, NORMAL, SHEET_CHANGES, SHEET_NAMES, SUBPAGES, row


class SecurityPages:
    # ----- security: levels, buttons and the PIN -----
    def rows_security(self):
        me = self.people.me
        kind = {'pin': 'PIN', 'sequence': 'Button sequence', None: 'None'}
        locks = [row(('Administrator Lock' if len(self.people.admins()) == 1 else 'Administrator Lock · ' + p['name']),
                     kind[self.people.lock(p['id']).kind], act=lambda p=p: self.choose_lock(p), id='people.admin.lock')
                 for p in ([me] if me['admin'] else []) + [p for p in self.people.admins() if p is not me]]
        changed = len(self.guard.buttons)
        return locks + [row('Security Levels', str(len(self.guard.levels)), act=lambda: self.open_sub('levels')),
                        row('Button Permissions', f'{changed} changed' if changed else 'Default', act=lambda: self.open_sub('buttons'))]

    def rows_levels(self):
        g = self.guard

        def step(d):
            names = list(guard.HALOS)
            g.halos = names[(names.index(g.halos) + d) % len(names)]
            g.save()
        rows = []
        for key, level in g.levels.items():
            r = row(level['name'], guard.span(level['secs']) if level['secs'] else 'No hold', detail=level['about'], act=lambda key=key: self.open_level(key))
            r['dot'] = g.color(key)
            rows.append(r)
        return rows + [row('Add Security Level', do='Add', hold=CHANGE, act=lambda: self.keyboard(
                           'Name of the new Security Level', '', on_done=self.add_level)),
                       row('Color Halos', guard.HALOS[g.halos], 'cycle', adjust=step, detail='The colored ring that shows the level of a button.')]

    def rows_buttons(self):
        g = self.guard
        rows = []
        if g.buttons:
            rows = [row('Changed Buttons', str(len(g.buttons)), act=lambda: self.open_group(None)),
                    row('Reset All Buttons', do='Reset', hold=CHANGE, act=lambda: self.change_guard(lambda n: n.buttons.clear(), 'All buttons reset.')),
                    row('All Buttons', '', 'header')]
        for group, buttons in self.all_buttons().items():
            changed = sum(b[0] in g.buttons for b in buttons)
            rows.append(row(group, f'{len(buttons)}' + (f' · {changed} changed' if changed else ''), act=lambda group=group: self.open_group(group),
                            detail='Options on any button in the menus opens its permissions directly.' if group == 'Apps and power' else ''))
        return rows

    def all_buttons(self):
        """{group: [button]}: every button that can be listed. Others are reached with + on the button itself."""
        g = self.guard
        if time.monotonic() - self.button_cache[0] > 60 or not self.button_cache[1]:
            groups = {name: list(buttons) for name, buttons in BUTTON_GROUPS.items()}
            seen = set(BUTTONS)
            groups['Games'] += [(i, SHEET_NAMES[i], CHANGE if i in SHEET_CHANGES else NORMAL) for i in SHEET_NAMES]
            for key, label in CATEGORIES:
                found = []
                if key not in ('security', 'me'):
                    try:
                        found = [self.row_button(r, key, title) for title, page in ((None, key), *SUBPAGES.get(key, ()))
                                 if page not in ('downloads', 'mappings', 'tools') for r in getattr(self, 'rows_' + page)() if r['kind'] in ('toggle', 'choice', 'slider', 'cycle') or r['kind'] == 'action' and r['do']]
                    except (KeyError, TypeError, ValueError, OSError, AttributeError) as error:
                        print('Buttons of a page could not be listed:', key, error)
                found = [b for b in dict.fromkeys([*found, *LATER.get(key, ())]) if b[0] not in seen]
                seen.update(b[0] for b in found)
                if found:
                    groups[label] = groups.get(label, []) + found
            self.button_cache = (time.monotonic(), groups)
        groups = self.button_cache[1]
        listed = {b[0] for buttons in groups.values() for b in buttons}
        other = [(i, b['name'], b['default']) for i, b in g.buttons.items() if i not in listed]
        return {**groups, 'Other': other} if other else groups

    def open_group(self, group):
        """The buttons of a group; None: the ones that were changed."""
        g = self.guard

        def rows():
            groups = self.all_buttons()
            buttons = groups.get(group, []) if group else [b for x in groups.values() for b in x if b[0] in g.buttons]
            out = []
            for b in buttons:
                level = g.level(b)
                r = row(b[1], g.levels[level]['name'] + ' · ' + guard.span(g.seconds(b)) + (' · Changed' if b[0] in g.buttons else ''),
                        act=lambda b=b: self.open_button(b))
                r['dot'] = g.color(level)
                out.append(r)
            return out or [row('No changed buttons', '', 'info')]
        self.push(group or 'Changed Buttons', rows)

    def open_options(self, b):
        """The Options button on a button: what else can be done with it, and its own controls."""
        page, r = self.ui.overlay, self.focused_row() if self.ui.overlay == 'sysset' else None
        items = self.menu_items() if page == 'center' else []
        more, name = [], 'button options'
        if items and items[min(self.ui.cursor, len(items) - 1)][1] == 'app':
            more, name = [('Move this icon', '', 'move', self.start_moving)], 'icon'
        elif r and self.live() == 'mapping' and r.get('target'):
            more, name = [('Clear this button', '', 'clear', r.get('clear') or (
                lambda: self.ui.console_settings.change_binding(r['target'], None)))], 'mapping'
        elif r and r.get('toggle'):
            more, name = [('Unselect' if r['mark'] else 'Select', 'To remove several at once', 'mark', r['toggle'])], 'select'
        if not more:
            return self.open_button(b)
        if self.mini:
            return self.pick(b[1], [o[:3] for o in more], None, lambda v: more[0][3](), secs={'clear': CHANGE}, id=name)
        go = {value: act for _, _, value, act in more} | {'button': lambda: self.open_button(b)}
        self.pick(b[1], [o[:3] for o in more] + [('Button controls', 'Its Security Level and hold time', 'button')], None, lambda v: go[v](),
                  secs={'move': CHANGE, 'clear': CHANGE}, id=name)

    def twins(self, name):
        """The back buttons that do the same as the button called `name`, on the controller in use."""
        from gamepad import PADDLE_DEFAULTS
        c = self.ui.controllers
        path = self.ui.active_pad or next((pad.path for pad in c.connected), None)
        if not c.has_back_buttons(path):
            return []
        now = c.options(c.key_for(path))
        return [side for side in PADDLE_DEFAULTS if now[side] == name]

    def open_button(self, b):
        """One button's own controls."""
        g = self.guard
        page, ui = self.ui.overlay, self.ui
        back = None
        if page == 'pick':
            page = self.pick_parent
        if page == 'sysset':  # on top of the page it is on, so that Back leads there
            ui.overlay = 'sysset'
        else:
            back = {'center': lambda: ui.menu('center'), 'quick': self.open_quick}.get(page)
            self.go('sysset')
            self.cat = self.category('security')
            self.load_category()

        def set_level(level):
            own = g.buttons.get(b[0]) or {}
            self.change_guard(lambda n: n.set_button(b, level, own.get('secs')), f"{b[1]}: {g.levels[level]['name']}")

        def set_secs(secs):
            own = g.buttons.get(b[0]) or {}
            self.change_guard(lambda n: n.set_button(b, own.get('level'), None if secs == 'level' else secs), b[1] + ' changed.')

        def rows():
            own, level = g.buttons.get(b[0]) or {}, g.level(b)
            own_secs = own.get('secs')
            usual = g.seconds((b[0], b[1], b[2])) if own_secs is None else None
            choices = [('Follow the level', '', 'level')] + [(guard.span(x), '', x) for x in guard.steps(level)]
            r = row('Security Level', g.levels[level]['name'], act=lambda: self.pick(
                'Security Level', [(v['name'], guard.span(v['secs']), k) for k, v in g.levels.items()], level, set_level,
                detail=b[1], id='guard.level'), id='guard.open level')
            r['dot'] = g.color(level)
            return [r, row('Hold Time', guard.span(own_secs) if usual is None else f'{guard.span(usual)} · Follows the level',
                           act=lambda: self.pick('Hold time', choices, 'level' if own_secs is None else own_secs,
                                                                  set_secs, detail=b[1], id='guard.time'), id='guard.open time'),
                    row('Reset to Default', g.levels[b[2]]['name'], do='Reset', hold=CHANGE, id='guard.restore',
                        act=lambda: self.change_guard(lambda n: n.set_button(b), b[1] + ' is back to its default.'))
                    if own else row('Default', g.levels[b[2]]['name'] + ' · In use', 'info')]
        self.push(b[1], rows)
        self.stack[-1]['return'] = back

    def open_level(self, key):
        g = self.guard

        def edit(field, value):
            self.change_guard(lambda n: n.levels[key].update({field: value}), '')

        def rename(text):
            if text.strip():
                edit('name', text.strip()[:guard.NAME])
                self.stack[-1]['title'] = g.levels[key]['name']

        def reset():
            self.change_guard(lambda n: n.reset_level(key), 'Back to the default.')
            self.stack[-1]['title'] = g.levels[key]['name']

        def delete():
            self.pop()
            self.change_guard(lambda n: n.delete_level(key), 'Level deleted. Its buttons are back to their defaults.')

        def rows():
            level = g.levels.get(key)
            if not level:
                return []
            groups = self.all_buttons()
            every = [b for x in groups.values() for b in x]
            out = [row('Name', level['name'], act=lambda: self.keyboard('Name of the Security Level', level['name'], on_done=rename)),
                   row('Description', level['about'] or 'None', act=lambda: self.keyboard(
                       'Description of the Security Level', level['about'], hint='Leave empty for none',
                       on_done=lambda t: edit('about', ' '.join(t.split())[:guard.ABOUT])))]
            colour = row('Halo Color', level['color'], act=lambda: self.pick(
                'Halo Color', [(c, '', c) for c in guard.COLORS], level['color'], lambda c: edit('color', c)))
            colour['dot'] = g.color(key)
            same = 'Same as the halo'
            chaser = row('Chaser Color', level['chaser'] or same, detail='The line that runs around a button while it is held.',
                         act=lambda: self.pick('Chaser Color', [(same, '', None)] + [(c, '', c) for c in guard.COLORS],
                                               level['chaser'], lambda c: edit('chaser', c)))
            chaser['dot'] = g.chaser(key)
            out += [row('Hold Time', guard.span(level['secs']), detail='Less than 2 seconds needs an administrator.' if key == 'critical' else '', act=lambda: self.pick(
                        'Hold time', [(guard.span(x), '', x) for x in guard.steps(key)], level['secs'],
                        lambda x: edit('secs', x), detail=level['name'], id='level time')), colour, chaser,
                    row('Assigned Buttons', str(sum(g.level(b) == key for b in every)),
                        act=lambda: self.open_assign(key))]
            if key in guard.BUILT_IN:
                out.append(row('Reset to Default', do='Reset', hold=CHANGE, act=reset)
                           if level != guard.BUILT_IN[key] else row('Settings', 'Default', 'info'))
            else:
                out.append(row('Delete Security Level', do='Delete', hold=CHANGE, detail='Its buttons return to their defaults.',
                               act=delete))
            return out
        self.push(g.levels[key]['name'], rows)

    def open_assign(self, key):
        """Every button, with the ones on this level marked; choosing one puts it on the level or takes it off."""
        g = self.guard

        def toggle(b):
            own = g.buttons.get(b[0]) or {}
            if g.level(b) == key and b[2] == key:
                return self.ui.message('This is its own level. Open the button to choose another one.', 4)
            level = None if g.level(b) == key else key
            self.change_guard(lambda n: n.set_button(b, level, own.get('secs') if level else None), '')

        def rows():
            out = []
            for group, buttons in self.all_buttons().items():
                out.append(row(group, '', 'header'))
                for b in buttons:
                    r = row(b[1], '', 'toggle', act=lambda b=b: toggle(b), on=g.level(b) == key,
                            detail='Now ' + g.levels[g.level(b)]['name'])
                    r['dot'] = g.color(g.level(b))
                    out.append(r)
            return out
        self.push(g.levels[key]['name'] + ' · Buttons', rows)

    def add_level(self, name):
        if name.strip():
            made = []
            self.guard.apply(lambda n: made.append(n.add_level(name.strip()[:guard.NAME])))
            self.open_level(made[0])

    def change_guard(self, change, done):
        """Make a change to the levels or buttons; one that weakens a Critical button needs an administrator's lock."""
        def apply():
            self.guard.apply(change)
            if done:
                self.ui.message(done, 3)
        if self.guard.preview(change)[1]:
            self.prove_admin('Change the Security Level', apply)
        else:
            apply()
