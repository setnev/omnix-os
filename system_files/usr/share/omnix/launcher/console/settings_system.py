"""Control Center: System, updates, date and time, Linux subsystem, power, about. Pages of Shell; pages.py has their places."""

import brand
import guard
import units
from pages import BUTTONS, MAJOR, POWER_ACTIONS, row


class SystemPages:
    def rows_tools(self):
        """The few desktop programs that do what nothing here does. All OS settings has the rest."""
        tools = self.ui.os_controls.useful()
        shown = bool(self.sys.prefs.get('linux_notices'))
        return [row('Suppress Linux Notifications', 'Off' if shown else 'On', 'toggle', self.sys.toggle_notices, on=not shown),
                row('Bazzite Version', self.sys.update['version'] or '…', 'info'),
                row('Switch to Desktop', act=self.ui.desktop, do='Switch', hold=MAJOR, id='power.desktop'),
                row('Desktop Tools', '', 'header')] + [
            row(name, detail=detail, act=lambda key=key: self.open_panel(key), do='Open', hold=MAJOR) for key, (name, detail, _) in tools]

    def rows_time(self):
        s, t = self.sys, self.sys.time
        th = self.theme
        rows = [row('Time Zone', t.get('zone', '…'), act=self.pick_region),
                row('Set Automatically', 'On' if t.get('ntp') else 'Off', 'toggle',
                    act=lambda: s.set_ntp(not t.get('ntp')), on=t.get('ntp')),
                row('Clock Format', '24-hour' if th['clock24'] else '12-hour', 'cycle', adjust=lambda d: th.set('clock24', not th['clock24']))]
        if t.get('ntp'):
            rows.append(row('Date & Time', 'Synced' if t.get('synced') else 'Waiting for the network',
                            'info'))
            rows.append(row('Sync Now', act=s.sync_time, do='Sync'))
        else:
            rows.append(row('Date & Time', self.clock('%a %b %-d %Y  %H:%M'), act=self.open_timeedit))
        return rows

    def install_updates(self):
        """An update usually brings a newer Linux, and the 40-unit driver fits exactly one."""
        if not units.wanted():
            return self.sys.install_updates()
        self.pick('Update the system?', [('Cancel', '', None), ('Update anyway', '', 'go')], '', lambda v: v and self.sys.install_updates(),
                  detail='With a newer Linux, ' + self.UNITS_LOST, secs='normal', id='update units')

    def units_row(self):
        """For the BC-250 with all 40 units switched on: whether they really run."""
        u = self.sys.update['units']
        if not u:
            return []
        use = self.profiles.values(self.profiles.current)['units']
        game = self.ui.running and self.ui.running.get('units')
        now = f"This game uses {game} of 40" + (f', the next one {use}' if use != game else '') if game else f'Games use {use} of 40'
        rows = [row('Graphics units', now if u['on'] else f"24 of 40 · No driver for Linux {units.short(u['kernel'])}", 'info')]
        if u['next']:
            rows.append(row('After a restart', f"Linux {units.short(u['next'])} · " + ('24 of 40 graphics units' if u['lost'] else
                                                                                           '40 of 40 graphics units'), 'info'))
        return rows

    def rows_power(self):
        ui = self.ui
        g = self.guard
        times = {g.seconds(BUTTONS['power.' + name]) for name in POWER_ACTIONS}
        big = lambda icon, col, r: {**r, 'big': (icon, col)}  # side by side, as large buttons
        return [big('moon', (.48, .46, .95, 1), row('Sleep', act=lambda: self.power('suspend'), do='Sleep', hold=MAJOR, id='power.sleep')),
                big('refresh', (.98, .62, .16, 1), row('Restart', act=lambda: self.power('reboot'), do='Restart', hold=MAJOR, id='power.restart')),
                big('power', (.95, .31, .30, 1), row('Shut Down', act=lambda: self.power('poweroff'), do='Shut Down', hold=MAJOR, id='power.shutdown')),
                row('Hold Time', guard.span(times.pop()) if len(times) == 1 else 'Different for each',
                    act=lambda: self.open_group('Apps and power'), detail='How long Sleep, Restart and Shut Down are held.'),
                row('Idle Timers', self.overview_state('power'), act=lambda: self.open_sub('idle'))]

    def rows_updates(self):
        ui, s = self.ui, self.sys
        u = s.update
        rows = self.rows_omnix_updates(row, MAJOR) + [row('Bazzite, the system under Omnix', '', 'header')]
        rows += [row('Installed Version', u['version'] or '…', 'info')]
        if u['staged']:
            rows.append(row('Ready to install', f"{u['staged']} · Restart to finish", 'info'))
            rows.append(row('Restart now', act=lambda: self.power('reboot'), do='Restart', hold=MAJOR, id='power.restart'))
        rows.append(row('Check for updates', u['check'] or ('Checking…' if 'update-check' in s.busy else ''),
                        act=s.check_updates, do='Check'))
        rows.append(row('Update everything now', 'Updating…' if u['running'] else 'System, apps and drivers',
                        act=self.install_updates, do='Update', hold=MAJOR, id='updates.install'))
        return rows

    def rows_system(self):
        name = self.sys.hostname()
        rows = [row('System Name', name, act=lambda: self.keyboard('System name', name, on_done=self.sys.set_hostname,
                                                                   hint='Letters, numbers and hyphens'))]
        u = self.sys.update
        return rows + [row('Updates', f"{u['staged']} is ready" if u['staged'] else self.update_words()[0] if self.news else u['version'], act=lambda: self.open_sub('updates')),
                       row('Date & Time', self.clock('%a %b %-d  %H:%M'), act=lambda: self.open_sub('time')),
                       row('Linux Subsystem', act=lambda: self.open_sub('tools')),
                       row('About Omnix', f'OMNIX {brand.MODEL}', act=self.open_about)]

    def open_about(self):
        def rows():
            return [row('Model', f'OMNIX {brand.MODEL}', 'info'), row('System Name', self.sys.hostname(), 'info')] + [
                row(a, b, 'info') for a, b in self.sys.info] + [
                row('Built on', 'Bazzite and Fedora Linux, by Universal Blue and the Fedora Project', 'info')]
        self.push('About Omnix', rows, paint='about', height=190)
