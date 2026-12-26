"""One DualSense's firmware screen. Keep the selection even when another pad drives the menu."""
import threading

from gi.repository import GLib

import dualsense as ds
import dualsense_firmware as fw


def firmware_row(shell, key):
    from shell import row
    return row('Controller firmware', 'Check for updates', act=lambda: FirmwarePage(shell, key).open())


def message(error):
    if isinstance(error, fw.UpdateError):
        return str(error)
    if isinstance(error, PermissionError):
        return 'USB access denied. Reconnect the controller in the active session.'
    if isinstance(error, BlockingIOError):
        return 'Controller busy. Close other controller tools and check again.'
    if isinstance(error, OSError):
        return 'Controller unavailable. Reconnect by USB and check again.'
    return 'Could not check the controller. Reconnect by USB and try again.'


class FirmwarePage:
    def __init__(self, shell, key):
        self.shell = shell
        self.ui = shell.ui
        controllers = self.ui.controllers
        selected = next((p for p in controllers.connected if p.key == key), None)
        self.name = selected.name if selected else 'DualSense'
        self.address = selected.address.upper() if selected else ''
        self.plan = None
        self.stage, self.fraction = '', 0
        self.error = ''
        self.updated = False
        self.active = True

    def open(self):
        self.shell.push('Controller firmware', self.rows, leave=self.leave)
        self.check()

    def leave(self):
        self.active = False

    def check(self):
        if not self.active or self.stage or self.shell.firmware_busy:
            return
        self.plan, self.updated, self.error = None, False, ''
        self.stage = 'Checking for updates…'
        self.shell.set_row = 1
        self.run(lambda: fw.check(self.address), False)

    def rows(self):
        from shell import row
        items = [row(self.name, '', 'header')]
        if self.shell.firmware_busy:
            if self.stage == 'Writing firmware':
                items.append(row(self.stage, f'{self.fraction:.0%}', 'meter', on=self.fraction))
            else:
                items.append(dict(row(self.stage, '', 'info'), note=True))
            items.append(dict(row('Keep the USB cable connected and the console on.', '', 'info'), note=True))
            return items
        if self.stage:
            return items + [row(self.stage, '', 'info')]
        if self.error:
            items.append(dict(row(self.error, '', 'info'), note=True))
        if self.plan:
            pad = self.plan.pad
            reason = self.plan.blocked()
            if self.updated:
                reason = 'Update complete. Installed version verified.'
            if not reason and (self.ui.running or self.ui.external):
                reason = 'Close the game or Steam before updating.'
            if reason:
                items.append(dict(row(reason, '', 'info'), note=True))
            else:
                items.append(row('Update controller', detail='Keep the USB cable connected throughout the update.',
                                 act=self.confirm))
            items += [row('Installed version', f'{pad.version:04X}', 'info'),
                      row('Latest from Sony', f'{self.plan.latest:04X}' if self.plan.latest else 'Unavailable', 'info'),
                      row('Model and series', f'{ds.MODELS[pad.pid]} · {pad.series:04X}', 'info')]
            link = 'USB' if pad.bus == ds.USB else 'Bluetooth'
            if self.plan.battery is not None:
                link += f' · {self.plan.battery} % battery'
            items.append(row('Connection', link, 'info'))
        items.append(row('Check for updates', act=self.check, do='Check'))
        return items

    def confirm(self):
        from shell import NORMAL
        plan = self.plan
        if not plan or plan.blocked() or self.ui.running or self.ui.external or self.shell.firmware_busy:
            return
        self.shell.pick('Update controller firmware?',
                        [('Cancel', '', 'no'), ('Update controller', f'{plan.pad.version:04X} → {plan.latest:04X}', 'yes')],
                        None, lambda answer: self.start(plan) if answer == 'yes' else None,
                        detail=f'{self.name} · Unofficial USB updater. This takes several minutes. '
                               'Disconnecting the cable or turning off the console can leave the controller unusable.',
                        secs=NORMAL, hold=('yes',), id='controller firmware')

    def start(self, plan):
        if (not self.active or self.plan is not plan or plan.blocked() or self.stage
                or self.ui.running or self.ui.external or self.shell.firmware_busy):
            return
        self.shell.firmware_busy = True
        self.shell.set_row = 1
        self.stage = 'Preparing update'
        self.shell.sys.keep_awake(False, False)
        self.run(lambda: fw.install(plan, self.progress), True)

    def progress(self, stage, fraction):
        GLib.idle_add(self.show_progress, stage, fraction)

    def show_progress(self, stage, fraction):
        self.stage, self.fraction = stage, fraction
        self.ui.area.queue_draw()
        return False

    def run(self, job, installing):
        def worker():
            try:
                result = job()
            except Exception as error:
                result = error
            GLib.idle_add(self.finished, result, installing)

        # Leaving the page may discard a check. A confirmed update must run to completion.
        try:
            threading.Thread(target=worker, name='controller-firmware', daemon=not installing).start()
        except RuntimeError as error:
            self.finished(error, installing)

    def finished(self, result, installing):
        if installing:
            self.shell.firmware_busy = False
            self.shell.sys.keep_awake(self.ui.active_transfers(), False)
        if not self.active:
            return False
        self.stage, self.fraction = '', 0
        if isinstance(result, Exception):
            self.error, self.plan = message(result), None
            if installing and not isinstance(result, (fw.UpdateError, OSError)):
                self.error = 'Update unconfirmed. Reconnect by USB and check the version.'
        elif installing:
            self.updated = True
            self.plan = fw.Check(result, self.plan.latest, None)
        else:
            self.plan = result
        # Avoid moving focus on a different page, even if another check completed late.
        if self.shell.stack and self.shell.stack[-1]['rows'] == self.rows:
            items = self.rows()
            self.shell.set_row = next(i for i, r in enumerate(items) if r['act'])
        self.ui.area.queue_draw()
        return False
