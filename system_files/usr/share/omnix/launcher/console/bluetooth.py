"""Bluetooth through BlueZ's D-Bus interface: what is there, searching, pairing and removing, all of it live.

Nothing here waits: every call is asynchronous on the main loop and every change of a device arrives as a signal. Pairing is
one `job` with steps that the pages show. BlueZ forgets a device that is not paired about 30 seconds after a search, so a
job starts with finding the device again when it is not being heard right now."""
import os
import re
import secrets
import time
from gi.repository import Gio, GLib
import timing

BLUEZ, ADAPTER, DEVICE, BATTERY = 'org.bluez', 'org.bluez.Adapter1', 'org.bluez.Device1', 'org.bluez.Battery1'
MANAGER, PROPERTIES = 'org.freedesktop.DBus.ObjectManager', 'org.freedesktop.DBus.Properties'
AGENT = '/net/omnix/BluetoothAgent'
PS5 = re.compile(r'DualSense|PS5|^Wireless Controller$')
SWITCH = re.compile(r'^Joy-Con \((L|R)\)$|^Pro Controller$|^(SNES|N64|NES|Genesis|SEGA) Controller$')
PADS = re.compile(r'8bitdo|controller|gamepad|joy-?con|dualsense|dualshock|xbox|stadia|joystick', re.I)
KINDS = {'input-gaming': 'Controller', 'input-keyboard': 'Keyboard', 'input-mouse': 'Mouse', 'input-tablet': 'Tablet',
         'audio-headset': 'Headset', 'audio-headphones': 'Headphones', 'audio-card': 'Speaker', 'phone': 'Phone',
         'computer': 'Computer', 'video-display': 'Screen'}
STEPS = (('find', 'Find it'), ('pair', 'Pair'), ('connect', 'Connect'))
AGENT_XML = """<node><interface name='org.bluez.Agent1'>
<method name='Release'/><method name='Cancel'/>
<method name='RequestPinCode'><arg type='o' direction='in'/><arg type='s' direction='out'/></method>
<method name='DisplayPinCode'><arg type='o' direction='in'/><arg type='s' direction='in'/></method>
<method name='RequestPasskey'><arg type='o' direction='in'/><arg type='u' direction='out'/></method>
<method name='DisplayPasskey'><arg type='o' direction='in'/><arg type='u' direction='in'/><arg type='q' direction='in'/></method>
<method name='RequestConfirmation'><arg type='o' direction='in'/><arg type='u' direction='in'/></method>
<method name='RequestAuthorization'><arg type='o' direction='in'/></method>
<method name='AuthorizeService'><arg type='o' direction='in'/><arg type='s' direction='in'/></method>
</interface></node>"""


def device(path, props, battery=None):
    """What the pages need to know about one device."""
    name = props.get('Name', '')
    alias = props.get('Alias', '')
    mac = props.get('Address', path[-17:].replace('_', ':'))
    if alias and alias.replace('-', ':').upper() != mac:
        name = alias
    kind = KINDS.get(props.get('Icon', ''), '')
    if not kind and PADS.search(name):
        kind = 'Controller'
    paired = bool(props.get('Paired'))
    return {'mac': mac, 'path': path, 'name': name or mac, 'named': bool(name), 'kind': kind, 'paired': paired,
            'connected': bool(props.get('Connected')), 'rssi': props.get('RSSI'), 'battery': battery,
            'saved': paired or bool(props.get('Trusted') or props.get('Bonded'))}


def signal(rssi):
    return '' if rssi is None else 'Strong signal' if rssi >= -60 else 'Good signal' if rssi >= -75 else 'Weak signal'


def explain(error, step):
    """BlueZ's error in words that say what to do."""
    text = error.lower()
    if 'canceled' in text or 'cancelled' in text:
        return 'The device stopped the pairing. Put it in pairing mode again.'
    if 'rejected' in text or 'authenticationfailed' in text:
        return 'The device refused. Put it in pairing mode again; a device paired elsewhere may need that first.'
    if 'notready' in text:
        return 'Bluetooth is off.'
    if 'doesnotexist' in text or 'unknownobject' in text or 'unknownmethod' in text:
        return 'The device is out of reach or no longer in pairing mode.'
    if 'timeout' in text or 'timed out' in text or 'noreply' in text:
        return 'The device did not answer in time. Hold it closer and try again.'
    if 'key-missing' in text or 'key missing' in text:
        return 'The device has forgotten this console. Choose Pair again.'
    if 'attemptfailed' in text or 'abort' in text or 'connection' in text or 'host is down' in text:
        return 'No connection. ' + ('Turn the device on and hold it closer.' if step == 'connect' else
                                    'Hold it closer, in pairing mode.')
    return 'It did not work: ' + re.sub(r'^GDBus\.Error:[\w.]+: ', '', error)[:90]


class Bluetooth:
    def __init__(self, state, around, say, joined, redraw):
        """state: the dictionary that the pages read. around(change): runs a change of the list and keeps the focus where it
        was. say(text): a short message. joined(device): a pairing succeeded."""
        self.state, self.around, self.say, self.joined, self.redraw = state, around, say, joined, redraw
        self.failed = lambda: None
        self.bus = None
        self.adapter = ''
        self.objects = {}  # path: Device1 properties
        self.battery = {}
        self.found = []  # addresses heard in this search, in the order in which they got a name
        self.all = False  # also list what has no name
        self.until = 0  # when the search ends
        self.job = None
        self.agent = 0
        self.clock = 0

    # ----- plumbing -----
    def start(self):
        if self.bus:
            return True
        kind = Gio.BusType.SESSION if os.environ.get('OMNIX_BLUEZ') == 'session' else Gio.BusType.SYSTEM  # tests
        try:
            self.bus = Gio.bus_get_sync(kind)
        except GLib.Error:
            self.state.update(present=False, powered=False, devices=[])
            return False
        none = Gio.DBusSignalFlags.NONE
        for interface, name in ((MANAGER, 'InterfacesAdded'), (MANAGER, 'InterfacesRemoved'), (PROPERTIES, 'PropertiesChanged')):
            self.bus.signal_subscribe(BLUEZ, interface, name, None, None, none, self.heard)
        self.bus.signal_subscribe('org.freedesktop.DBus', 'org.freedesktop.DBus', 'NameOwnerChanged', None, BLUEZ, none,
                                  lambda *a: self.load())
        return True

    def call(self, path, interface, method, args=None, done=None, timeout=15):
        """done(result, error): error is '' when it worked."""
        def finish(bus, task):
            try:
                result, error = bus.call_finish(task).unpack(), ''
            except GLib.Error as e:
                result, error = (), e.message
            if done:
                done(result, error)
        self.bus.call(BLUEZ, path, interface, method, args, None, Gio.DBusCallFlags.NONE, timeout * 1000, None, finish)

    def put(self, path, interface, name, value, done=None):
        self.call(path, PROPERTIES, 'Set', GLib.Variant('(ssv)', (interface, name, value)), done)

    def load(self):
        if self.start():
            self.call('/', MANAGER, 'GetManagedObjects', None, self.loaded, 8)

    def loaded(self, result, error):
        objects = result[0] if result else {}

        def change():
            adapters = {p: i[ADAPTER] for p, i in objects.items() if ADAPTER in i}
            self.adapter = next((p for p, a in adapters.items() if a.get('Powered')), next(iter(adapters), ''))
            self.state['present'] = bool(self.adapter)
            self.state['powered'] = bool(adapters.get(self.adapter, {}).get('Powered'))
            self.objects = {p: dict(i[DEVICE]) for p, i in objects.items() if DEVICE in i and p.startswith(self.adapter)}
            self.battery = {p: i[BATTERY].get('Percentage') for p, i in objects.items() if BATTERY in i}
        self.change(change)
        self.step()

    def change(self, what):
        def both():
            what()
            rows = [device(p, d, self.battery.get(p)) for p, d in self.objects.items()]
            for d in rows:
                if d['rssi'] is not None and d['named'] and d['mac'] not in self.found:
                    self.found.append(d['mac'])
            self.state['devices'] = sorted(rows, key=lambda d: (not d['connected'], not d['saved'], d['name'].casefold()))
        self.around(both)
        self.redraw()

    def heard(self, bus, sender, path, interface, name, args):
        args = args.unpack()
        if name == 'InterfacesAdded':
            path, found = args
            if ADAPTER in found and not self.adapter:
                return self.load()
            if DEVICE not in found and BATTERY not in found:
                return

            def change():
                if DEVICE in found and path.startswith(self.adapter or '-'):
                    self.objects[path] = dict(found[DEVICE])
                if BATTERY in found:
                    self.battery[path] = found[BATTERY].get('Percentage')
        elif name == 'InterfacesRemoved':
            path, gone = args
            if path == self.adapter:
                self.halt('The Bluetooth adapter was unplugged.')
                return self.load()
            if DEVICE not in gone and BATTERY not in gone:
                return

            def change():
                self.battery.pop(path, None)
                if DEVICE in gone:
                    self.objects.pop(path, None)
        else:
            which, changed, dropped = args
            if which == ADAPTER and path == self.adapter:
                def change():
                    if 'Powered' in changed:
                        self.state['powered'] = changed['Powered']
                    if changed.get('Discovering') is False and self.until and time.monotonic() > self.until:
                        self.until = 0
            elif which == DEVICE and path in self.objects:
                before = self.objects[path].get('Connected')

                def change():
                    self.objects[path].update(changed)
                    for key in dropped:
                        self.objects[path].pop(key, None)
                d = device(path, {**self.objects[path], **changed})
                if 'Connected' in changed and changed['Connected'] != before and d['paired'] and not (
                        self.job and self.job['mac'] == d['mac']):
                    self.say(f"{d['name']} {'connected' if d['connected'] else 'disconnected'}.")
            elif which == BATTERY and 'Percentage' in changed:
                def change():
                    self.battery[path] = changed['Percentage']
            else:
                return
        self.change(change)
        self.step()

    def get(self, mac):
        return next((d for d in self.state['devices'] if d['mac'] == mac), None)

    def power(self, on):
        def done(_, error):
            if error:
                self.say('Bluetooth could not be turned ' + ('on. ' if on else 'off. ') + explain(error, ''))
            self.load()
        if not on:
            self.stop_search()
        if self.start() and self.adapter:
            self.put(self.adapter, ADAPTER, 'Powered', GLib.Variant('b', on), done)
        self.state['powered'] = on

    def tick(self):
        """Moves the spinner and the seconds while there is something to wait for."""
        job = self.job
        if self.until and time.monotonic() > self.until:
            self.stop_search()
        if job and job['step'] == 'find' and time.monotonic() > job['until']:
            self.fail('Not found. Put the device in pairing mode and hold it close.')
        self.redraw()
        if not self.until and not self.working():
            self.clock = 0
            return False
        return True

    def run_clock(self):
        if not self.clock:
            self.clock = GLib.timeout_add(120, self.tick)

    # ----- search -----
    @property
    def searching(self):
        return bool(self.until)

    def search(self, seconds=None, fresh=True):
        seconds = seconds or timing.now['search']
        if not self.start() or not self.adapter:
            return
        already = self.searching
        self.until = max(self.until, time.monotonic() + seconds)
        self.run_clock()
        if already:
            return
        if fresh:
            self.found = []

        def started(_, error):
            if error and 'InProgress' not in error:
                self.until = 0
                if self.working():
                    self.fail(explain(error, 'find'))
                else:
                    self.say('The search did not start. ' + explain(error, ''))
            elif not self.until:  # stopped before it had begun
                self.call(self.adapter, ADAPTER, 'StopDiscovery')
        # Both kinds of Bluetooth, and every report: without duplicates a device that was heard once is not heard again.
        # The empty Pattern matters: while any other search has a name Pattern (the 8BitDo reconnect service has one),
        # BlueZ lists no new device that does not match it, unless some search has an empty Pattern, which matches all.
        rules = {'Transport': GLib.Variant('s', 'auto'), 'DuplicateData': GLib.Variant('b', True),
                 'Pattern': GLib.Variant('s', '')}
        self.call(self.adapter, ADAPTER, 'SetDiscoveryFilter', GLib.Variant('(a{sv})', (rules,)),
                  lambda *a: self.call(self.adapter, ADAPTER, 'StartDiscovery', None, started))

    def stop_search(self, then=None):
        if not self.until:
            return then and then()
        self.until = 0
        self.call(self.adapter, ADAPTER, 'StopDiscovery', None, lambda *a: then and then())
        self.redraw()

    # ----- pairing -----
    def working(self):
        return bool(self.job and self.job['step'] in ('find', 'pair', 'connect'))

    def begin(self, mac='', name='', match=None, again=False):
        """Pair and connect a device; match: the first one with such a name that is in pairing mode. again: a device that is
        paired already is removed first."""
        if self.working() or not self.start():
            return
        d = self.get(mac)
        pairing = not (d and d['paired']) or again
        now, first = time.monotonic(), 'find' if pairing else 'connect'
        self.job = {'mac': mac, 'name': name, 'match': match, 'step': first, 'at': first, 'code': '', 'text': '', 'tries': 0,
                    'since': now, 'until': now + timing.now['find'], 'pairing': pairing}
        if again and d:
            self.enter('find')
            self.job['until'] = time.monotonic() + timing.now['find']
            self.call(self.adapter, ADAPTER, 'RemoveDevice', GLib.Variant('(o)', (d['path'],)), lambda *a: self.find())
        elif self.job['pairing']:
            self.find()
        else:
            self.connect()

    def enter(self, step):
        self.around(lambda: self.job.update(step=step, since=time.monotonic(), at=step if step in dict(STEPS) else self.job['at']))
        if self.working():
            self.run_clock()
        self.redraw()

    def find(self):
        if not self.job:
            return
        self.enter('find')
        self.job['until'] = time.monotonic() + timing.now['find']
        self.step()
        if self.job and self.job['step'] == 'find':
            self.search(timing.now['find'] + 2, fresh=False)

    def step(self):
        """Something is known about a device: go on if it is the one that is looked for."""
        job = self.job
        if not job or job['step'] != 'find':
            return
        for d in self.state['devices']:
            if d['rssi'] is None or not (d['mac'] == job['mac'] or job['match'] and not job['mac'] and job['match'].search(d['name'])):
                continue
            if job['match'] and d['connected']:
                continue
            if d['paired'] and job['match']:  # in pairing mode again, so it has forgotten us
                self.call(self.adapter, ADAPTER, 'RemoveDevice', GLib.Variant('(o)', (d['path'],)))
                continue
            job.update(mac=d['mac'], name=d['name'])
            self.enter('pair')
            return self.stop_search(lambda: self.pair(job))

    def pair(self, job):
        d = self.get(job['mac'])
        if job is not self.job:
            return
        if not d:
            return self.find()

        def done(_, error):
            if job is not self.job or job['step'] != 'pair':
                return
            if not error or 'AlreadyExists' in error:
                self.put(d['path'], DEVICE, 'Trusted', GLib.Variant('b', True))  # so that it may come back by itself
                return self.connect()
            job['tries'] += 1
            soft = re.search(r'AttemptFailed|abort|page.timeout|DoesNotExist|UnknownObject|UnknownMethod|host is down', error, re.I)
            if soft and job['tries'] < 3:  # common at the first try
                return GLib.timeout_add(700, lambda: job is self.job and self.find() and False)
            self.fail(explain(error, 'pair'))
        self.ask_us('DisplayOnly' if d['kind'] == 'Keyboard' else 'NoInputNoOutput',
                    lambda: self.call(d['path'], DEVICE, 'Pair', None, done, 60))

    def connect(self):
        job, d = self.job, self.get(self.job['mac'])
        if not d:
            return self.fail('The device is gone. Try again.')
        self.enter('connect')

        def done(_, error):
            if job is not self.job or job['step'] != 'connect':
                return
            now = self.get(job['mac'])
            if not error or now and now['connected']:
                return self.finish(now or d)
            job['tries'] += 1
            if job['tries'] < 3 and 'InProgress' in error:
                return GLib.timeout_add(1500, lambda: job is self.job and self.connect() and False)
            if d['kind'] == 'Controller' and not re.search('key', error, re.I):
                return self.fail(('It is paired. ' if job['pairing'] else '') + 'Turn the controller on: it connects by itself.')
            self.fail(explain(error, 'connect'))
        self.call(d['path'], DEVICE, 'Connect', None, done, 40)

    def finish(self, d):
        self.enter('done')
        self.say(d['name'] + ' connected.')
        self.joined(d)

    def fail(self, text):
        if self.job:
            self.job['text'] = text
            self.enter('failed')
            self.failed()
            self.stop_search()

    def halt(self, text):
        self.until = 0
        if self.working():
            self.fail(text)

    def cancel(self):
        """Stop what is going on, or put away what came of it."""
        job, self.job = self.job, None
        if job and job['step'] in ('find', 'pair', 'connect'):
            self.stop_search()
            d = self.get(job['mac'])
            if d and job['step'] == 'pair':
                self.call(d['path'], DEVICE, 'CancelPairing')
            elif d and job['step'] == 'connect':
                self.call(d['path'], DEVICE, 'Disconnect')
        self.redraw()

    def progress(self):
        """[(label, 'done' | 'work' | 'failed' | 'wait', seconds)] of the job."""
        job, out = self.job, []
        steps = [s for s in STEPS if job['pairing'] or s[0] == 'connect']
        at = next((i for i, s in enumerate(steps) if s[0] == job['at']), 0)
        for i, (_, label) in enumerate(steps):
            how = 'done' if job['step'] == 'done' or i < at else 'wait' if i > at else 'failed' if job['step'] == 'failed' else 'work'
            out.append((label, how, int(time.monotonic() - job['since'])))
        return out

    # ----- the rest -----
    def disconnect(self, mac):
        d = self.get(mac)
        if d:
            self.call(d['path'], DEVICE, 'Disconnect', None, lambda _, error: error and self.say(explain(error, '')))

    def remove(self, mac, quiet=False):
        """Forget a device, in whatever state it is."""
        d = self.get(mac)
        if not d:
            return
        if self.job and self.job['mac'] == mac:
            self.cancel()

        def done(_, error):
            gone = not error or 'DoesNotExist' in error
            if gone:
                self.change(lambda: (self.objects.pop(d['path'], None), mac in self.found and self.found.remove(mac)))
            if not quiet or not gone:
                self.say(f"Removed {d['name']}." if gone else f"{d['name']} could not be removed. " + explain(error, ''))
        self.call(self.adapter, ADAPTER, 'RemoveDevice', GLib.Variant('(o)', (d['path'],)), done)

    # ----- BlueZ's questions while pairing -----
    def ask_us(self, able, then):
        """Register as the one who answers. Only for our own pairing: the desktop's agent stays the default."""
        if not self.agent:
            info = Gio.DBusNodeInfo.new_for_xml(AGENT_XML).interfaces[0]
            self.agent = self.bus.register_object(AGENT, info, self.asked, None, None)
        path = GLib.Variant('(o)', (AGENT,))
        self.call('/org/bluez', 'org.bluez.AgentManager1', 'UnregisterAgent', path, lambda *a: self.call(
            '/org/bluez', 'org.bluez.AgentManager1', 'RegisterAgent', GLib.Variant('(os)', (AGENT, able)), lambda *a: then()))

    def asked(self, bus, sender, path, interface, method, args, reply):
        args, job = args.unpack(), self.job
        ours = job and args and (d := self.get(job['mac'])) and d['path'] == args[0]
        if method in ('Release', 'Cancel'):
            return reply.return_value(None)
        if not ours or method in ('RequestPasskey', 'RequestConfirmation'):
            return reply.return_dbus_error('org.bluez.Error.Rejected', 'Not expected')
        if method == 'RequestPinCode':  # devices from before 2007: a keyboard types it, the others have a fixed one
            code = f'{secrets.randbelow(900000) + 100000}' if d['kind'] == 'Keyboard' else '0000'
            if d['kind'] == 'Keyboard':
                job['code'] = code
            return reply.return_value(GLib.Variant('(s)', (code,)))
        if method in ('DisplayPinCode', 'DisplayPasskey'):
            self.around(lambda: job.update(code=f'{args[1]:06d}' if isinstance(args[1], int) else args[1]))
        self.redraw()
        reply.return_value(None)
