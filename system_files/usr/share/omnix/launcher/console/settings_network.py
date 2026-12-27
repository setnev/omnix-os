"""Control Center: Network, IP settings, Bluetooth and pairing. Pages of Shell; pages.py has their places."""

from gi.repository import GLib

import cable
import timing
from pages import CATEGORIES, CHANGE, MAJOR, row


class NetworkPages:
    def rows_network(self):
        s = self.sys
        n = s.network
        rows = [row('Wi-Fi', '', 'header')]
        if n['wifi_device']:
            rules, now = list(cable.RULES), cable.rule(s.prefs)
            rows.append(row('Wi-Fi Mode', cable.RULES[now], 'cycle',
                            adjust=lambda d: s.choose_wifi(rules[(rules.index(now) + d) % len(rules)]),
                            detail='Wi-Fi shares its radio with Bluetooth controllers. Automatic turns it off while a cable is connected.'))
            if n['wifi_on']:
                active = next((x for x in n['networks'] if x['active']), None)
                rows.append(row('Network', active['ssid'] if active else
                                ('Searching…' if 'network' in s.busy else 'Choose a network'),
                                act=self.wifi_picker))
                wifi = n.get('wifi') or {}
                if wifi.get('connection'):
                    rows.append(row('IP Address', wifi.get('live_address') or '…', 'info'))
        else:
            rows.append(row('Wi-Fi', 'No Wi-Fi adapter found', 'info'))
        for w in n['wired']:
            rows.append(row('Wired · ' + w['device'], '', 'header'))
            state = w['state'].replace('(externally)', '').strip().capitalize()
            rows.append(row('Status', state + (f" · {w['speed']}" if w.get('speed') else ''), 'info'))
            if w.get('live_address'):
                rows.append(row('IP Address', w['live_address'], 'info'))
            if w.get('live_gateway'):
                rows.append(row('Router', w['live_gateway'], 'info'))
            if w.get('live_dns'):
                rows.append(row('DNS Servers', ', '.join(w['live_dns']), 'info'))
            if w.get('mac'):
                rows.append(row('MAC Address', w['mac'], 'info'))
        lines = ([('Wi-Fi', n['wifi'])] if (n.get('wifi') or {}).get('connection') else []) + [
            ('Wired · ' + w['device'], w) for w in n['wired'] if w.get('connection') not in (None, '', '--')]
        rows.append(row('Advanced', '', 'header'))
        for title, line in lines:
            rows.append(row('IP Settings · ' + title, 'Manual (static)' if line.get('method') == 'manual' else
                            'Automatic (DHCP)', act=lambda title=title, line=line: self.open_ip(line, title)))
        rows.append(row('Refresh', 'Working…' if 'network' in s.busy else '', act=s.load_network, do='Refresh'))
        return rows

    def wifi_picker(self):
        s = self.sys
        n = s.network
        options = []
        for net in n['networks']:
            detail = ('Connected' if net['active'] else 'Saved' if net['ssid'] in n['saved'] else
                      'Secured' if net['secure'] else 'Open') + f" · {net['signal']} %"
            options.append((net['ssid'], detail, net['ssid']))
        options.append(('Search again', 'Scan for networks nearby', '__rescan'))
        active = next((x['ssid'] for x in n['networks'] if x['active']), None)

        def done(value):
            if value == '__rescan':
                s.rescan_wifi()
                self.ui.message('Searching for Wi-Fi networks…', 3)
                return
            net = next((x for x in n['networks'] if x['ssid'] == value), None)
            if net:
                self.network_choose(net)
        self.pick('Wi-Fi networks', options, active, done,
                  secs=0, detail=f"{len(n['networks'])} networks found" if n['networks'] else 'No networks found yet')

    # IPv4 editor
    def open_ip(self, info, title):
        live = info.get('live_address') or ''
        address, _, prefix = (info.get('address') or live).partition('/')
        self.ipdraft = {'connection': info['connection'], 'method': info.get('method') or 'auto',
                        'address': address, 'prefix': int(prefix or 24),
                        'gateway': info.get('gateway') or info.get('live_gateway') or '',
                        'dns': ', '.join(info.get('dns') or []),
                        'live_dns': ', '.join(info.get('live_dns') or [])}
        self.push('IP settings · ' + title, self.rows_ip)

    def rows_ip(self):
        d = self.ipdraft
        manual = d['method'] == 'manual'
        rows = [row('Configure IPv4', 'Manual (static)' if manual else 'Automatic (DHCP)', 'cycle', hold=0,
                    adjust=lambda _: d.update(method='auto' if manual else 'manual',
                                              dns=d['dns'] or ('' if manual else d['live_dns'])))]

        def edit(key, title, hint):
            return lambda: self.keyboard(title, d[key], on_done=lambda text: d.__setitem__(key, text.strip()),
                                         hint=hint, hold=0, words=None)
        if manual:
            masks = [8, 16, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30]
            i = masks.index(d['prefix']) if d['prefix'] in masks else masks.index(24)
            import ipaddress
            mask = str(ipaddress.IPv4Network(f"0.0.0.0/{d['prefix']}").netmask)
            rows += [row('IP Address', d['address'] or 'Not set', act=edit('address', 'IP address', 'For example 192.168.1.50')),
                     row('Subnet Mask', f"{mask}  (/{d['prefix']})", 'cycle', hold=0,
                         adjust=lambda step: d.__setitem__('prefix', masks[(i + step) % len(masks)])),
                     row('Router', d['gateway'] or 'Not set',
                         act=edit('gateway', 'Router address', 'For example 192.168.1.1')),
                     row('DNS Servers', d['dns'] or 'Not set',
                         act=edit('dns', 'DNS servers', 'Separate with commas, for example 1.1.1.1, 9.9.9.9'))]
        else:
            rows.append(row('DNS Servers', d['dns'] or 'Automatic' + (f" ({d['live_dns']})" if d['live_dns'] else ''),
                            act=edit('dns', 'DNS servers (leave empty for automatic)',
                                     'Separate with commas, for example 1.1.1.1, 9.9.9.9')))
        rows += [row('', '', 'header'),
                 row('Apply Settings', act=self.apply_ip, do='Apply', hold=MAJOR,
                     detail=f'The previous settings come back after {timing.words("network")} unless you keep the new ones.')]
        return rows

    def apply_ip(self):
        import ipaddress
        d = self.ipdraft
        dns = [x.strip() for x in d['dns'].replace(' ', ',').split(',') if x.strip()]
        try:
            for x in dns:
                ipaddress.IPv4Address(x)
        except ValueError:
            self.ui.message('A DNS server address is not valid.', 4)
            return
        if d['method'] == 'manual':
            try:
                iface = ipaddress.IPv4Interface(f"{d['address']}/{d['prefix']}")
                gateway = ipaddress.IPv4Address(d['gateway'])
            except ValueError:
                self.ui.message('Check the IP address and router address.', 4)
                return
            if iface.ip in (iface.network.network_address, iface.network.broadcast_address):
                self.ui.message('That address cannot be used on this network.', 4)
                return
            if gateway not in iface.network:
                self.ui.message('The router must be on the same network as the IP address.', 4)
                return
            self.sys.set_ipv4(d['connection'], 'manual', str(iface), str(gateway), dns)
        else:
            self.sys.set_ipv4(d['connection'], 'auto', dns=dns)

    def rows_bluetooth(self):
        s = self.sys
        b = s.bluetooth
        if b['present'] is None:
            return [row('Looking for Bluetooth…', '', 'info')]
        if not b['present']:
            return [row('Bluetooth', 'No adapter', 'info')]
        rows = [row('Bluetooth', 'On' if b['powered'] else 'Off', 'toggle', s.toggle_bluetooth, on=b['powered'],
                    hold=MAJOR if b['powered'] else CHANGE, id='bluetooth.off' if b['powered'] else 'bluetooth.on')]
        if b['powered']:
            rows.append(row('Add Device', act=lambda: self.open_pair(False)))
            saved = [d for d in b['devices'] if d['saved']]
            if saved:
                rows.append(row('Devices', '', 'header'))
            for d in saved:
                state = 'Connected' if d['connected'] else 'Not connected' if d['paired'] else 'Pairing was not finished'
                name = self.given_name(d)
                facts = [state, f"{d['battery']} %" if d['battery'] else ''] + ([d['name']] if name != d['name'] else [])
                r = row(name, ' · '.join(x for x in ([d['kind']] if name == d['name'] else []) + facts if x),
                        act=lambda mac=d['mac']: self.bluetooth_choose(mac))
                rows.append({**r, 'mac': d['mac']})
        return rows

    def keep_focus(self, change):
        """Devices come and go by themselves: the focus stays on the row that it was on."""
        page = self.stack[-1] if self.stack else None
        here = self.ui.overlay == 'sysset' and self.set_focus == 'rows' and (
            page.get('blue') if page else CATEGORIES[self.cat][0] == 'bluetooth')
        if not here:
            return change()
        name = lambda r: r.get('mac') or r['label']
        rows = self.settings_rows()
        was = name(rows[self.set_row]) if self.set_row < len(rows) else None
        change()
        rows = self.settings_rows()
        live = [i for i, r in enumerate(rows) if r['kind'] not in ('header', 'info')]
        same = [i for i in live if name(rows[i]) == was]
        self.set_row = same[0] if same else min(live, key=lambda i: abs(i - self.set_row), default=0)

    def device_joined(self, d):
        self.ui.feel('hello')
        if d['kind'] == 'Controller':  # its event device takes a moment
            GLib.timeout_add(1500, lambda: self.ui.controllers.refresh() and False)

    def pair_device(self, d, again=False):
        """Pair or connect, step by step on a page of its own."""
        blue = self.sys.blue
        blue.cancel()
        blue.begin(d['mac'], d['name'], again=again)
        self.push(d['name'], lambda: self.pairing_rows(lambda again: blue.begin(d['mac'], d['name'], again=again), self.pop),
                  leave=blue.cancel)
        self.stack[-1]['blue'] = True
        self.keep_focus(lambda: None)

    def pairing_rows(self, retry, close):
        blue = self.sys.blue
        job = blue.job
        if not job:
            return []
        words = {'done': 'Done', 'work': '', 'failed': 'Failed', 'wait': ''}
        rows = [{**row(label, words[how] or (f'{secs} s' if how == 'work' else ''), 'info'), 'step': how}
                for label, how, secs in blue.progress()]
        if job['step'] == 'done':
            c = self.ui.controllers
            mac = (job['mac'] or '').upper()
            key = next((p.key for p in c.connected if c.names().get(p.key, {}).get('address') == mac), None)
            return rows + [row('Connected', act=close, do='Done')] + (
                [row('Set up this controller', act=lambda: (close(), self.open_pad(key)))] if key else [])
        if job['step'] == 'failed':
            rows += [{**row(job['text'], '', 'info'), 'note': True}, row('Try again', act=lambda: retry(False), do='Try')]
            if not job['pairing']:
                rows.append(row('Pair again', 'Put it in pairing mode first', act=lambda: retry(True), do='Pair', hold=CHANGE,
                                id='bluetooth.pair'))
            return rows
        note = f"Type {job['code']} on it, then press Enter" if job['code'] else {
            'find': 'Keep it close and in pairing mode', 'pair': 'Keep it close', 'connect': 'Almost there'}[job['step']]
        return rows + [{**row(note, '', 'info'), 'note': True}, row('Stop pairing' if job['pairing'] else 'Stop connecting', act=close, do='Stop')]

    def network_choose(self, net):
        s = self.sys
        ssid = net['ssid']
        if net['active']:
            self.pick(ssid, [('Disconnect', '', 'off'), ('Forget this network', '', 'forget')], None,
                      lambda v: s.disconnect_wifi() if v == 'off' else s.forget_wifi(ssid), id='wi fi network')
        elif ssid in s.network['saved']:
            self.pick(ssid, [('Connect', '', 'on'), ('Forget this network', '', 'forget')], None,
                      lambda v: s.connect_wifi(ssid) if v == 'on' else s.forget_wifi(ssid), id='wi fi network')
        elif net['secure']:
            self.keyboard('Password for ' + ssid, '', on_done=lambda text: s.connect_wifi(ssid, text), secret=True,
                          hint='The password is used only to join this network.')
        else:
            s.connect_wifi(ssid)

    def bluetooth_choose(self, mac):
        blue = self.sys.blue
        d = blue.get(mac)
        if not d:
            return
        first = [('Disconnect', '', 'off')] if d['connected'] else [('Connect', '', 'on')] if d['paired'] else [('Pair', '', 'on')]

        def chosen(what):
            if what == 'off':
                blue.disconnect(mac)
            elif what == 'remove':
                blue.remove(mac)
            else:
                self.pair_device(d, what == 'again')
        self.pick(self.given_name(d), first + ([('Pair again', '', 'again')] if d['paired'] and not d['connected'] else []) +
                  [('Remove this device', '', 'remove')], None, chosen, id='bluetooth device')
