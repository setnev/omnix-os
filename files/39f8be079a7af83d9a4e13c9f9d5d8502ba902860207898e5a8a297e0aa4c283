"""Control Center: Library, game cards, storage, downloads and installed games. Pages of Shell; pages.py has their places."""

import saves as save_data
from cards import PLATFORMS
from library_screens import DISK_SORTS
from pages import CHANGE, row
from storage import human_size


class LibraryPages:
    def transfers_label(self):
        ui = self.ui
        running = sum(not j.done for j in ui.transfers.jobs.values()) + bool(ui.card_downloads.job and not ui.card_downloads.job.done)
        return f'{running} running' if running else 'Nothing running'

    def rows_library(self):
        ui = self.ui
        return [row('Scan for Games', 'Scanning…' if ui.working else '', act=ui.look_for_games, do='Scan'),
                row('Artwork & Metadata', act=lambda: self.open_sub('artwork')), self.ratings_row()]

    def rows_artwork(self):
        return self.card_rows() + self.rows_console_tiles()

    def card_rows(self):
        """Downloading descriptions and artwork. The rows keep their places while a download runs."""
        ui = self.ui
        job = ui.card_downloads.job
        busy = job and not job.done
        scope = ui.card_console()
        scopes = [None, *(k for k in ui.keys if k in PLATFORMS)]  # what to download: no setting, so no hold

        def step_scope(by):
            ui.card_scope = scopes[(scopes.index(scope) + by) % len(scopes)] or 'all'

        def step_filter(by):
            ui.card_update = not ui.card_update

        kind = 'info' if busy else 'cycle'
        rows = [row('Game Cards', '', 'header'),
                row('Console', job.name if busy else ui.console_name(scope) if scope else 'All', kind,
                    adjust=step_scope, hold=0)]
        if busy and job.key:  # one game's card, started from its own page
            rows[-1] = row('Game', job.name, 'info')
        rows.append(row('Scope', 'All Games' if ui.card_update else 'Incomplete Only', kind,
                        adjust=step_filter, hold=0))
        on = self.sys.prefs.get('steam_cards', True) is True

        def switch_steam():
            self.sys.prefs['steam_cards'] = not on
            self.sys.save_prefs()

        rows.append(row('Steam Source', 'On' if on else 'Off', 'toggle', act=switch_steam, on=on,
                        detail='Looks on Steam when LaunchBox has no match. Game titles are sent to Steam.'))
        if busy:
            return rows + [row('Downloading', job.status, 'meter', on=job.at / max(1, job.total)),
                           row('Cancel Download', 'Canceling…' if job.stop.is_set() else '',
                               act=job.stop.set, do='Cancel')]
        return rows + [row('Download Game Cards', job.status if job else '',
                           act=ui.download_cards, do='Download')]

    def rows_downloads(self):
        ui = self.ui
        rows = []
        if ui.working:
            rows.append(row('Library Scan', 'Scanning…', 'info'))
        job = ui.card_downloads.job
        if job and not job.done:
            rows += [row('Game Cards · ' + job.name, job.status, 'meter', on=job.at / max(1, job.total)),
                     row('Cancel Game Cards', act=job.stop.set, do='Cancel')]
        elif job:
            rows.append(row('Game Cards · ' + job.name, job.status, act=lambda: self.open_place('game-cards')))
        for job in reversed(list(ui.transfers.jobs.values())):
            name = job.game['name']
            if job.done:
                rows.append(row(name, job.label(), act=lambda job=job: ui.open_properties(job.system, job.game,
                                                                                         parent='activity')))
                continue
            _, amount, total = job.progress
            rows.append(row(name, job.label(), 'meter', on=amount / total if total else 0))
            if job.action not in ('clear', 'remove'):
                rows.append(row('Cancel ' + name, act=job.stop.set, do='Cancel'))
        return rows or [row('No downloads', '', 'info')]

    def open_cached(self):
        self.ui.storage.reload()
        self.push('Installed Games', self.rows_cached)

    def rows_cached(self):
        ui = self.ui
        games = ui.disk_rows()
        ui.disk_marked &= {g['key'] for g in games}
        if not games:
            return [row('No installed games', '', 'info')]
        sorts = list(DISK_SORTS)

        def step(d):
            ui.disk_sort = sorts[(sorts.index(ui.disk_sort) + d) % len(sorts)]
        used = sum(g['bytes'] for g in games)
        rows = [row('Sort By', DISK_SORTS[ui.disk_sort], 'cycle', adjust=step, hold=0)]
        marked = [g for g in games if g['key'] in ui.disk_marked]
        if marked:
            rows.append(row(f'Uninstall {len(marked)} selected', human_size(sum(g['bytes'] for g in marked)), do='Uninstall',
                            act=lambda: ui.remove_from_disk([g['key'] for g in marked]), hold=CHANGE))
        rows.append(row(f'{len(games)} game' + ('' if len(games) == 1 else 's'), human_size(used), 'header'))
        for g in games:
            r = row(g['name'], ' · '.join(filter(None, (g['console'], g['kind'] if g['stored'] == 'Archive' else '', human_size(g['bytes'])))),
                    act=lambda g=g: self.open_cached_game(g))
            r['mark'] = g['key'] in ui.disk_marked
            r['toggle'] = lambda g=g: ui.disk_marked.symmetric_difference_update({g['key']})
            if marked:  # selecting several: A goes on with it
                r['act'], r['do'] = r['toggle'], 'Unselect' if r['mark'] else 'Select'
            rows.append(r)
        return rows

    def open_cached_game(self, g):
        ui = self.ui

        def then(act):
            return lambda: (act(), self.pop())

        def rows():
            out = []
            if g['system']:
                out.append(row('Play', 'Installed', act=lambda: ui.request_play(g['system'], g['game']), do='Play'))
            out.append(row('Uninstall', detail='The original stays on the network drive.', do='Uninstall', hold=CHANGE,
                           act=then(lambda: ui.remove_from_disk([g['key']]))))
            if g['system']:
                out.append(row('Game Options', act=lambda: ui.open_properties(g['system'], g['game'],
                                                                              parent='local-disk')))
            return out + [row('', '', 'header'), row('Console', g['console'], 'info'),
                          row('Size', human_size(g['bytes']), 'info'), row('Last Played', g['played'] or '—', 'info')]
        self.push(g['name'], rows)

    def rows_storage(self):
        ui, s = self.ui, self.sys
        st = s.storage
        rows = []
        rows.append(row('Network Drives', self.drives_label(), act=lambda: self.open_sub('drives')))
        rows.append(row('Downloads', self.transfers_label(), act=lambda: self.open_sub('downloads')))
        rows.append(row('Installed Games', ui.disk_summary(), act=self.open_cached))
        if self.saves is None:
            label = 'Reading…'
        else:
            label = f"{len(self.saves)} save{'' if len(self.saves) == 1 else 's'} · {human_size(sum(x['size'] for x in self.saves))}"
        rows.append(row('Save Data', label, act=lambda: self.go('saves')))
        count, size = save_data.total_backups()
        rows.append(row('Back Up All Saves', f'{count} backups · {human_size(size)}' if count else '', act=self.back_up_all, do='Back Up', id='saves.backup'))
        return rows
