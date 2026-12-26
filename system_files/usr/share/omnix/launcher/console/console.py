#!/usr/bin/python3
import re
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
import gi
gi.require_version('Gtk','3.0')
from gi.repository import Gtk, Gdk, Gio, GLib
import people
import drives
import fits
from controller_adapters import TAKES
import memory
from shell_data import OFFLINE
from library import CACHE, INDEX, TOOLS, compatible_backend, console_definitions, refresh
from prepare import prepare, FORMATS, requires_extraction
from gamepad import listen, PROFILES, PADDLE_ACTIONS, PADDLE_DEFAULTS, PS5_ACTIONS
from os_controls import OSControls
from screen import Screen
from storage import LibraryStorage, human_size, title_id
from transfers import Transfers
from consoles import ConsoleDownloads, ConsoleStore
from cards import EDIT_FIELDS, CardDownloads, CardStore, PLATFORMS
from game_process import exited, force, identity, owns_window, request_close, stop
import timing
from guide import Guide
from guide_input import VARIABLE as PAD_GATE, new_gate
from controller_menu import ControllerMenu
from controller_adapters import adapter_for
from controller_runtime import recover_orphaned_settings
import nintendo
from console_preferences import console_preferences, effective_bindings, load_preferences, title_bindings
from console_settings import ConsoleSettings
from emulator_preferences import graphics_values
from media_validation import validate_image
from library_prefs import Favorites, LAYOUTS, LaunchPrefs, MODES, SORTS, MODE_ORDER, ago, mode_label
from library_screens import VISIBLE, favorite_bar, favorite_rows, row_of, scroll
from shell import BASE_PAGES, PAGES, Shell, row
from feel import Feel
from splash import Splash, STEAM_LIMIT

def state_file():
    """Where a person left off."""
    return CACHE/'selection.json' if people.folder()==people.ROOT else people.folder()/'selection.json'
SHORTCUTS=('volume-up','volume-down','mute-toggle','screenshot','overlay-toggle')

class Console(Gtk.Application):
    def __init__(self):
        super().__init__(application_id='net.omnix.Console')
        self.splash=Splash(self)
        self.window=None;self.hud=self.hud_area=None;self.hud_on=False;self.groups={};self.keys=[];self.system='psx';self.pos=0;self.overlay=None;self.cursor=0
        self.working=False;self.rescan_pending=False;self.notice='';self.notice_id=0;self.external=None
        self.storage=LibraryStorage();self.transfers=Transfers(self.storage,self.job_done)
        self.cards=CardStore()
        self.card_downloads=CardDownloads(self.cards,GLib.idle_add,self.cards_changed,self.cards_finished)
        self.consoles=ConsoleStore()
        self.console_downloads=ConsoleDownloads(self.consoles,GLib.idle_add,self.console_art_changed,self.console_art_done)
        self.card_scope='current'
        self.card_update=False
        self.card_matches=[]
        self.card_parent='properties'
        self.drive_watch=0;self.drive_notice=False;self.drives_gone=None;self.drives_checked=0;self.drives_checking=False;self.drives_told=False;self.drives_why=None;self.last_action=0
        self.running=None;self.auto_key=None;self.raw_groups={};self.property_game=None
        self.os_controls=OSControls(self);self.profile='8BitDo';self.controller_name='Controller'
        self.active_pad=None
        self.controllers=ControllerMenu(self)
        self.definitions=console_definitions()
        self.console_preferences=load_preferences()
        self.console_settings=ConsoleSettings(self)
        self.center_from_game=False
        self.needs=memory.Needs();self.styles=fits.Styles();self.launch=LaunchPrefs();self.favorites=Favorites();self.game_index={};self.known_games=set();self.offline_games=set();self.back_games=set();self.back_at=-9
        self.fav_cursor=0;self.fav_top=0
        self.fav_focus='grid';self.fav_bar=0;self.fav_moving=False  # Favorites: the games or the choices above them
        self.disk_marked=set();self.disk_sort='size'
        self.launch_subject=None;self.launch_from_play=False;self.pending_mode=None;self.properties_parent=None
        self.seen_steam=False;self.misses=0;self.last_input=0;self.save_id=0
        self.load_state()
        self.shell=Shell(self);self.shell.watch_updates();self.guide=Guide(self);self.hud_note=False;self.runs=0;self.overlay='home';self.feel=Feel(self.shell.sys.prefs);self.pad_state=(frozenset(),(0,)*6)
        self.padview_hold=0;self.padview_parent=None;self.hold=None;self.hold_bypass=False
        self.key_down=None;self.pressed={};self.pressed_at={}  # event path -> buttons down now, and when the last one was

    def load_state(self):
        self.autoplay=people.read(people.folder()/'titles.json')
        state=people.read(state_file());self.system=state.get('system',self.system);self.positions=state.get('positions') or {}

    def reload_person(self):
        """Somebody else signed in: what is theirs, read again."""
        self.launch=LaunchPrefs();self.favorites=Favorites();self.console_preferences=load_preferences()
        self.fav_cursor=self.fav_top=self.pos=0;self.property_game=self.launch_subject=None
        self.system='psx';self.load_state()

    def do_activate(self):
        if self.window:
            if self.external=='steam': self.leave_steam()
            else: self.restore()
            return
        self.window=Gtk.ApplicationWindow(application=self,title='Omnix')
        self.window.connect('delete-event',lambda *_: self.shell.firmware_busy)
        self.feel.strength=self.controllers.strength
        self.area=self.main_area=Gtk.DrawingArea();self.window.add(self.area)
        self.screen=Screen(self)
        self.area.connect('draw',self.screen.paint)
        self.area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK|Gdk.EventMask.BUTTON_RELEASE_MASK|Gdk.EventMask.SCROLL_MASK)
        self.area.connect('button-press-event',self.click)
        self.area.connect('button-release-event',self.unclick)
        self.area.connect('scroll-event',self.scroll)
        self.window.connect('notify::is-active',self.splash.activated)
        self.window.connect('key-press-event',self.key)
        self.window.connect('key-release-event',self.key_release)
        self.window.fullscreen();self.window.show_all();self.window.present()
        if INDEX.exists():
            try: self.set_groups(json.loads(INDEX.read_text()))
            except (ValueError,OSError): pass
        self.shell.start_people()
        self.scan()
        GLib.timeout_add_seconds(3,self.restage_tiles)
        self.reopen_pads=threading.Event()
        try:
            self.login_bus=Gio.bus_get_sync(Gio.BusType.SYSTEM,None)
            self.login_bus.signal_subscribe('org.freedesktop.login1','org.freedesktop.login1.Manager',
                                            'PrepareForSleep','/org/freedesktop/login1',None,
                                            Gio.DBusSignalFlags.NONE,self.sleep_changed)
        except GLib.Error as error:
            print('Controller resume notifications unavailable:',error.message,file=sys.stderr,flush=True)
        threading.Thread(target=listen,args=(self.pad,self.input_mode,self.reopen_pads,self.hud_active,self.menus_in_front,self.guide.lease),
                         name='gamepad-reader',daemon=True).start()
        GLib.timeout_add_seconds(2,self.tick);GLib.timeout_add_seconds(1,self.controllers.sync_ps5);GLib.timeout_add_seconds(5,self.controllers.look_after);GLib.timeout_add(400,lambda: self.controllers.look_after() and False)

    def sleep_changed(self,bus,sender,path,interface,signal,parameters):
        if not parameters.unpack()[0]:
            self.reopen_pads.set()
            if not self.external and not self.running and self.shell.people.lock(self.shell.people.current).is_set:
                self.shell.open_signin(first=True)  # whoever wakes the console may be somebody else
            print('Resumed: refreshing controller connections',flush=True)

    def group(self): return self.groups.get(self.system,{})
    def current(self):
        games=self.group().get('games',[])
        return games[self.pos] if games else {}
    def remember(self):
        if self.current(): self.positions[self.system]=self.current()['path']
        CACHE.mkdir(parents=True,exist_ok=True)
        people.write(state_file(),{'system':self.system,'positions':self.positions})
    def save_later(self):
        if self.save_id: GLib.source_remove(self.save_id)
        def save():
            self.remember();self.save_id=0;return False
        self.save_id=GLib.timeout_add(450,save)
    def select(self,k):
        self.system=k;games=self.group().get('games',[])
        self.pos=next((i for i,g in enumerate(games) if g['path']==self.positions.get(k)),0)
    def set_groups(self,groups):
        self.raw_groups=groups
        self.working=False
        self.watch_drives()
        self.update_groups()
        self.shell.ratings.update(groups,self.cards.records)  # only what is new
        if self.rescan_pending:
            self.rescan_pending=False
            self.scan()

    def watch_drives(self,now=False):
        """While games wait for a drive: look now and then whether it is back, and read the library again."""
        waiting=any(game.get('offline') for group in self.raw_groups.values() for game in group['games'])
        if waiting and not self.drive_notice: self.message('A network drive is not connected. Its games stay listed.',8)
        self.drive_notice=waiting
        if not waiting or self.drive_watch and not now: return
        if self.drive_watch: GLib.source_remove(self.drive_watch)
        self.drive_watch=GLib.timeout_add_seconds(1 if now else 30,self.look_for_drives)

    def retry_drives(self,system,game):
        """Somebody wants it now, and to hear how it went."""
        if self.drives_told: return
        self.drives_told=(system,game);self.area.queue_draw();self.check_drives(True)

    def drives_answer(self):
        if not self.drives_told: return
        wanted,self.drives_told=self.drives_told,False
        why,self.drives_why=self.drives_why,None
        if self.running or self.external: return
        if why:  # a game that did not start
            if self.shell.availability(*wanted)[0]=='gone':
                self.feel('error');self.message(wanted[1]['name']+' could not start: the network share is not connected.',8)
            else: self.message(why)
            self.area.queue_draw();return
        if self.shell.availability(*wanted)[0]=='gone':
            self.feel('error');self.message('The network share is still not connected. See Control Center › Storage › Network drives.',8)
        else: self.message('The network share is connected again.',4)
        self.area.queue_draw()

    def check_drives(self,asked=False):
        """While somebody is choosing: now and then, whether the network drives still answer. Nobody there, no questions,
        so that a server can sleep. Games of a drive that is gone are marked at once, without reading the library again."""
        now=time.monotonic()
        if self.drives_checking: return  # its answer is for whoever asks now, too
        if not asked and (now-self.drives_checked<20 or self.working or self.external or self.running): return
        self.drives_checking=True;self.drives_checked=now
        raw,before=self.raw_groups,self.drives_gone
        def work():
            gone=away=None
            try:
                gone=drives.broken()
                if gone!=before or asked:
                    places={d['where'] for d in drives.configured() if d['on']};folders={}
                    def drive(path):
                        folder=str(Path(path).parent)
                        if folder not in folders: folders[folder]=drives.drive_of(folder,places)
                        return folders[folder]
                    away={(k,g['path']) for k,group in raw.items() for g in group['games'] if gone and drive(g['path']) in gone}
            except (OSError,ValueError) as error: print('Network drives could not be checked:',error,file=sys.stderr,flush=True)
            GLib.idle_add(found,gone,away)
        def found(gone,away):
            self.drives_checking=False
            if gone is not None and raw is not self.raw_groups:  # the library was read meanwhile: once more, for the new list
                self.drives_gone=None;self.check_drives(True);return False
            if gone is None: self.drives_answer();return False
            self.drives_gone=gone
            if away is None: self.drives_answer();return False
            changed=back=False;spot=self.sheet_spot()
            for k,group in raw.items():
                for game in group['games']:
                    lost=(k,game['path']) in away
                    if bool(game.get('offline'))!=lost:
                        changed=True
                        if lost: game['offline']=True
                        else: game.pop('offline');back=True
            if changed:
                self.update_groups(spot);self.watch_drives();self.area.queue_draw()
                if back:  # there may be new games on it
                    if self.drive_watch: GLib.source_remove(self.drive_watch);self.drive_watch=0
                    self.scan()
            self.drives_answer()
            return False
        threading.Thread(target=work,name='drive-check',daemon=True).start()

    def look_for_drives(self):
        self.drive_watch=0
        def found(back):
            if back and not self.working: self.scan()
            else: self.watch_drives()
            return False
        before=self.drives_gone
        def work():
            gone=drives.broken();self.drives_gone=gone
            GLib.idle_add(found,not gone or before is not None and bool(before-gone))
        threading.Thread(target=work,name='drive-watch',daemon=True).start()
        return False

    def hiding(self):
        me=self.shell.people.me
        return me['hide'] and self.shell.limited(me)

    def sheet_spot(self):
        """What the focus is on in a game's options, so that it stays there when rows come or go."""
        if self.overlay!='properties': return None
        rows=self.choices();return rows[self.cursor][2] if self.cursor<len(rows) else None

    def just_back(self,system,game):
        return (system,game.get('path')) in self.back_games and time.monotonic()-self.back_at<.8

    def drive_back(self):
        """Retry connection has just turned into Play: a press that was meant for Retry must not start the game."""
        offline={key for key,g in self.game_index.items() if g.get('offline')}
        back=self.offline_games-offline;self.offline_games=offline
        if not back: return
        self.back_games,self.back_at=back,time.monotonic()
        GLib.timeout_add(830,lambda: self.area.queue_draw() and False)  # 'Connected' becomes Play
        if self.hold and self.hold['action']=='play' and (self.shell.button() or ('',))[0] in ('game.play','sheet.launch'): self.release_hold()

    def update_groups(self,spot=None):
        spot=spot or self.sheet_spot()
        if self.current(): self.positions[self.system]=self.current()['path']
        groups=self.cards.merge(self.storage.merge(self.raw_groups))
        self.known_games={(k,g['path']) for k,v in groups.items() for g in v['games']}
        if self.hiding():
            groups={k:{**v,'games':[g for g in v['games'] if not self.shell.blocked(k,g)]} for k,v in groups.items()}
            groups={k:v for k,v in groups.items() if v['games']}
        self.groups=groups;self.keys=list(groups)
        self.game_index={(k,g['path']):g for k,v in groups.items() for g in v.get('games',[])}
        self.select(self.system if self.system in groups else ('psx' if 'psx' in groups else next(iter(groups),'')))
        self.shell.groups_changed()
        if spot: self.cursor=next((i for i,c in enumerate(self.choices()) if c[2]==spot),0)
        self.drive_back()
        if self.overlay and self.overlay!='console-keyboard' and self.overlay not in PAGES:
            self.cursor=min(self.cursor,max(0,len(self.choices())-1))
        self.area.queue_draw()

    def console_art_changed(self,key=None,found=None):
        """After each console, or each picture found: back on the main thread."""
        if found is not None: self.shell.tiles_found(key,found)
        self.shell.data_changed()
        return False

    def restage_tiles(self):
        """Once after the update: the consoles' photos get their generated pictures, those with games first."""
        first={k for k,g in self.groups.items() if g.get('games')}
        redraw=lambda: GLib.idle_add(lambda: self.area.queue_draw() and False)
        threading.Thread(target=self.consoles.restage,args=(first,redraw),name='console-tiles',daemon=True).start()
        return False

    def console_art_done(self,job,result):
        self.shell.console_job_done(job,result)
        self.shell.data_changed();self.message(job.status,5)

    def card_subject(self):
        system,game=self.subject()
        return system,self.cards.game(system,game)

    def cards_changed(self,records):
        self.cards.records.update(records)
        self.update_groups()
        self.shell.ratings.update(self.raw_groups,self.cards.records,only=set(records))
        return False

    def cards_finished(self,job,matches):
        if self.overlay=='card-details':
            system,game=self.subject()
            if job.key==title_id(system,game) and matches:
                self.card_matches=matches
                self.menu('card-matches')
        self.message(job.status,8)

    def download_card(self,*,choose=False,match_id=None,query=None):
        system,game=self.card_subject()
        if not self.card_downloads.start([(system,game)],game['name'],
                                         update=True,choose=choose,match_id=match_id,query=query):
            self.message('A game card download is already in progress.')
        elif match_id:
            self.menu('card-details')
        self.area.queue_draw()

    def card_console(self):
        """The console the card download is set to, or None for all of them."""
        key=self.system if self.card_scope=='current' else self.card_scope
        return key if key in PLATFORMS and key in self.groups else None

    def download_cards(self):
        scope=self.card_console()
        targets=[(system,game) for system in ([scope] if scope else self.keys) if system in PLATFORMS
                 for game in self.groups[system]['games']
                 if self.card_update or not game.get('description') or not game.get('art',{}).get('covers')]
        if not targets:
            self.message('Every game card here already has its info and cover art.')
            return
        name=self.console_name(scope) if scope else 'All consoles'
        self.card_downloads.start(targets,name,update=self.card_update,bulk=True)
        self.area.queue_draw()
    def scan(self):
        if self.working:
            self.rescan_pending=True
            return
        self.working=True
        def work():
            try: GLib.idle_add(self.set_groups,refresh())
            except Exception as ex: GLib.idle_add(self.scan_error,str(ex))
        threading.Thread(target=work,daemon=True).start()
    def scan_error(self,msg):
        self.working=False;self.message('Library refresh failed: '+msg)
        if self.rescan_pending:
            self.rescan_pending=False
            self.scan()
    def message(self,msg,seconds=6):
        self.notice=msg;self.notice_id+=1;generation=self.notice_id
        def clear():
            if self.notice_id==generation: self.notice='';self.area.queue_draw()
            return False
        if seconds: GLib.timeout_add(int(seconds*1000*timing.now['message']),clear)
        self.area.queue_draw()
    # ----- the menus over a running game -----
    # A see-through window that the window manager leaves alone (so it is always on top) and that never takes the
    # focus: the game stays on screen, keeps running and does not notice. While it is up, gamepad.Holder keeps the
    # pad to ourselves. Choosing something that needs a full page brings the launcher forward as before.
    HUD_PAGES=('quick','center','finder','guide')

    def hud_active(self):
        """True while a menu over the game takes the input (not while it slides away)."""
        return self.hud_on and self.overlay is not None

    def show_hud(self):
        if self.hud_on: return
        if not self.hud:
            self.hud=Gtk.Window(type=Gtk.WindowType.POPUP,title='Omnix menu')
            visual=self.hud.get_screen().get_rgba_visual()
            if visual: self.hud.set_visual(visual)
            self.hud.set_app_paintable(True);self.hud.set_accept_focus(False)
            self.hud_area=Gtk.DrawingArea();self.hud.add(self.hud_area)
            self.hud_area.connect('draw',self.screen.paint)
            self.hud_area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK|Gdk.EventMask.BUTTON_RELEASE_MASK)
            self.hud_area.connect('button-press-event',self.click)
            self.hud_area.connect('button-release-event',self.unclick)
        display=Gdk.Display.get_default();monitor=display.get_primary_monitor() or display.get_monitor(0)
        if monitor:
            a=monitor.get_geometry();self.hud.set_default_size(a.width,a.height)
            self.hud.resize(a.width,a.height);self.hud.move(a.x,a.y)
        self.hud_on=True;self.area=self.hud_area;self.shell.reset_drawers();self.notice=''
        self.hud.show_all();self.area.queue_draw()

    def hide_hud(self):
        if not self.hud_on: return False
        self.hud_on=False;self.hud.hide();self.area=self.main_area;self.shell.reset_drawers()
        return False

    def hud_gone(self):
        """The drawers have slid away (called once painting has finished)."""
        if self.hud_on and self.overlay is None and not self.hud_note: self.hide_hud()
        return False

    def toast(self,text,seconds=2.5):
        """A few words over the game. The controllers stay the game's."""
        self.hud_note=True;self.show_hud();self.message(text,0);mine=self.notice_id
        def gone():
            if self.notice_id==mine: self.hud_note=False;self.notice='';self.area.queue_draw()
            return False
        GLib.timeout_add(int(seconds*1000),gone)

    def usual_menu(self,which):
        """The menus over a game that were there before the Guide: 'center' or 'quick'."""
        self.show_hud()
        if which=='quick': self.shell.open_quick(from_game=True);self.area.queue_draw()
        else: self.center_from_game=True;self.menu('center')

    def hud_check(self):
        """After every input: leave the game's screen only if a full page was chosen, and see to whom the controllers belong."""
        self.hud_leave();self.guide.settle()

    def hud_leave(self):
        if not self.hud_on or self.overlay is None and self.external=='game': return
        if self.external!='game' or not self.running: self.hide_hud()
        elif self.overlay not in self.HUD_PAGES and not (self.overlay in ('pick','textentry','lock') and self.shell.over_page() in self.HUD_PAGES):
            self.center_from_game=False;self.capture_game();self.restore()

    def restore(self):
        self.hide_hud()
        if self.external: self.shell.drawers.clear()  # the window was hidden: drawers slide in afresh
        if self.external=='game' and self.running:
            self.capture_game()
            if self.running['window']: subprocess.run(['xdotool','windowminimize',self.running['window']],check=False)
        elif self.external=='steam':
            for row in self.window_list():
                if 'steam big picture mode' in row.lower(): subprocess.run(['xdotool','windowminimize',row.split()[0]],check=False)
        self.external=None;self.seen_steam=False;self.misses=0;self.splash.close()
        self.controllers.sync_ps5(again=True)  # a game or Steam may have changed the lights and triggers
        self.window.show_all();self.window.deiconify();self.window.fullscreen();self.window.present()
        self.area.queue_draw()
        def focus():
            if self.external is None and self.window.get_visible():
                subprocess.run(['wmctrl','-ia',str(self.window.get_window().get_xid())],check=False)
            return False
        GLib.timeout_add(150,focus)
    def window_list(self):
        p=subprocess.run(['wmctrl','-lx'],capture_output=True,text=True)
        return p.stdout.splitlines()
    def tick(self):
        self.shell.profiles.sync()
        if self.running and self.running.get('memory'): self.running['memory'].look()
        if time.monotonic()-self.last_action<120: self.check_drives()  # somebody is looking at a game
        self.shell.sys.keep_awake(self.active_transfers(),self.external in ('game','steam'))
        self.shell.sys.watch_cable(bool(self.running or self.external in ('game','steam')))
        if self.external=='settings': self.os_controls.watch()
        if self.external=='steam':
            wins=self.window_list()
            big=next((s.split()[0] for s in wins if 'steam big picture mode' in s.lower()),None)
            if big and not self.seen_steam:
                subprocess.run(['wmctrl','-ia',big],check=False)
            if big: self.seen_steam=True;self.misses=0
            elif self.seen_steam: self.misses+=1
            if self.misses>=2 or (not big and time.monotonic()-self.started>110 and not self.seen_steam):
                self.restore()
        if not self.external or self.hud_on and self.overlay!='guide': self.area.queue_draw()  # the Guide knows itself when it has something new
        self.guide.settle()
        return True
    def release_steam(self):
        for marker in (Path(os.environ['XDG_RUNTIME_DIR'])/'omnix-console-steam').glob('[0-9]*'):
            marker.unlink(missing_ok=True)

    def steam(self,appid=None,storage=False,ok=False):
        if not ok and not self.shell.may_open('Steam',lambda: self.steam(appid,storage,True)): return
        self.auto_key=None
        self.release_steam()
        self.remember();self.overlay=None;self.external='steam'
        self.splash.open('Steam',self.steam_window)
        self.started=time.monotonic();self.seen_steam=False;self.misses=0
        memory.last_to_go()
        subprocess.Popen(['systemd-run','--user','--collect','--quiet','-p',f'OOMScoreAdjust={memory.FIRST}','/usr/bin/steam','-gamepadui','steam://open/bigpicture'])
        for wanted in (['steam://rungameid/'+str(int(appid))] if appid else [])+(['steam://open/settings/storage'] if storage else []):
            memory.first_to_go(subprocess.Popen(['/usr/bin/steam',wanted],start_new_session=True).pid)

    def steam_window(self):
        """Big Picture; if it does not come, whatever else Steam shows (an update, a login)."""
        rows=[row for row in self.window_list() if 'steam' in (row.split(None,3)+['']*3)[2].lower() or 'steam big picture' in row.lower()]
        big=next((row.split()[0] for row in rows if 'steam big picture mode' in row.lower()),None)
        return big or (rows[0].split()[0] if rows and time.monotonic()-self.started>STEAM_LIMIT else None)

    def game_window(self):
        self.capture_game()
        return self.running and self.running['window']

    def desktop(self):
        try: self.os_controls.devices()
        except OSError as exc: self.message(str(exc));return
        self.auto_key=None;self.release_steam()
        self.remember();self.overlay=None;self.external='desktop';self.window.hide()

    def leave_steam(self):
        self.restore()

    def subject(self):
        system,game=self.property_game or (self.system,self.current())
        return system,self.game_index.get((system,game.get('path')),game)

    def storage_status(self,system,game):
        if not game: return ''
        key=title_id(system,game);job=self.transfers.active(key);saved=self.storage.get(key)
        if job: return job.label()
        if saved:
            kind,rec=saved
            return OFFLINE+(' · Temporary copy' if kind=='Cache' else '')+' · '+human_size(rec['bytes'])
        if self.storage.download(key).is_file():
            return 'Archive in Cached Games · Needs preparation'
        if 'steam' in game.get('spec',{}): return 'Steam-managed installation'
        return self.shell.availability(system,game)[1]

    def is_remote(self,system,game):
        """A game only on the network share: Play offers the launch modes."""
        return (bool(game.get('external')) and not game.get('spec') and not game.get('missing') and not game.get('offline')
                and not self.storage.local(title_id(system,game)))

    def launch_with(self,system,game,mode):
        """Start a share game: from the share, after copying it to Cached Games, or from the share while copying."""
        key=title_id(system,game);path=Path(game['path'])
        if self.running:
            self.shell.open_quick();self.message('Close the current game to play a different title.');return
        if not self.shell.may_play(system,game,lambda: self.launch_with(system,game,mode)): return
        if mode in ('share','stream') and (requires_extraction(system,path) or (system=='ps3' and path.suffix.lower()=='.iso')):
            self.message('This game has to be unpacked before it runs, so it is copied to Cached Games first.',6)
            mode='copy'
        self.overlay=None
        if system in self.groups:
            self.select(system);self.pos=next((i for i,g in enumerate(self.group()['games']) if g['path']==game['path']),self.pos)
        stored=dict(game,group_name=self.groups.get(system,{}).get('name',system))
        if mode=='copy':
            self.auto_key=key
            self.transfers.start(system,stored,'play')
            self.message('Copying '+game['name']+' to Cached Games. You can keep browsing.',3)
            return
        if mode=='stream' and not self.transfers.active(key):
            self.transfers.start(system,stored,'cache')
        self.start_game(system,game,path)

    def resolve_favorite(self,system,path):
        game=self.game_index.get((system,path))
        if game: return game
        saved=self.storage.get(title_id(system,{'path':path}))
        if saved: return dict(saved[1]['game'],external=False)
        at=self.favorites.index(system,path)  # its file is gone: the title and the pictures it had are still known
        name=at is not None and self.favorites.items[at].get('name') or Path(path).stem
        return self.cards.game(system,{'name':name,'path':path,'art':{},'missing':True})

    def favorite_items(self):
        items=self.favorites.ordered(self.resolve_favorite,self.console_name)
        return [i for i in items if not self.shell.blocked(*i)] if self.hiding() else items

    def disk_space(self):
        try:
            usage=shutil.disk_usage(self.storage.root)
            return usage.total,usage.free
        except OSError: return 0,0

    def disk_rows(self):
        with self.storage.mutex: entries=dict(self.storage.entries)
        rows=[]
        for key,(kind,rec) in entries.items():
            system=rec['system'];game=self.game_index.get((system,rec['game']['path'])) or rec['game']
            last=(self.favorites.history.get(key) or {}).get('last',0)
            rows.append(dict(key=key,system=system,game=game,name=game.get('name',''),console=self.console_name(system),
                             kind='Temporary' if kind=='Cache' else 'Permanent',stored=kind,bytes=rec.get('bytes',0),
                             last=last,played=ago(last)))
        for key,path,size in self.storage.archives():
            if key not in entries:
                rows.append(dict(key=key,system=None,game={'name':'Downloaded archive','path':str(path)},name='Downloaded archive',
                                 console='Needs preparation',kind='Archive',stored='Archive',bytes=size,last=0,played=''))
        if self.hiding(): rows=[r for r in rows if not r['system'] or not self.shell.blocked(r['system'],r['game'])]
        order={'size':lambda r:(-r['bytes'],r['name'].casefold()),'name':lambda r:(r['name'].casefold(),),
               'console':lambda r:(r['console'].casefold(),r['name'].casefold()),'recent':lambda r:(-r['last'],r['name'].casefold())}
        return sorted(rows,key=order[self.disk_sort])

    def disk_summary(self):
        with self.storage.mutex: count=len(self.storage.entries)
        total,free=self.disk_space()
        return f'{count} game'+('' if count==1 else 's')+f' · {human_size(free)} free'

    def remove_from_disk(self,keys):
        rows={r['key']:r for r in self.disk_rows()};count=0
        for key in keys:
            row=rows.get(key)
            if not row: continue
            if self.running and self.running['key']==key:
                self.message('Close '+row['name']+' before removing it from Cached Games.');continue
            if row['system'] is None: self.storage.download(key).unlink(missing_ok=True)
            else: self.transfers.start(row['system'],row['game'],'remove')
            count+=1
        self.disk_marked-=set(keys)
        if count: self.message(f'Removing {count} game'+('' if count==1 else 's')+' from Cached Games.',4)

    def open_properties(self,system=None,game=None,parent=None):
        game=game or self.current()
        if not game: return
        self.property_game=(system or self.system,game);self.properties_parent=parent
        self.menu('properties')

    def request_play(self,system=None,game=None):
        game=game or self.current();system=system or self.system
        if not game: return
        game=self.game_index.get((system,game.get('path')),game)
        key=title_id(system,game)
        if self.running:
            if self.running['closing']: self.message('The current game is closing.')
            elif key==self.running['key']: self.resume_game()
            else: self.shell.open_quick();self.message('Close the current game to play a different title.')
            return
        state=self.shell.availability(system,game)[0]
        if state!='gone' and self.just_back(system,game): return
        if state=='missing': self.feel('error');self.message('The file of '+game['name']+' was not found.');return
        if state=='gone': self.retry_drives(system,game);return  # the menu it was chosen in stays
        if self.overlay not in BASE_PAGES: self.overlay=None
        if not self.shell.may_play(system,game,lambda: self.request_play(system,game)): return
        if 'steam' in game.get('spec',{}): self.steam(game['spec']['steam'],ok=True);return
        if job:=self.transfers.active(key):
            if job.action=='cache' and game.get('external'):
                self.start_game(system,game,Path(game['path']));return
            self.auto_key=key if self.autoplay.get(key,True) else None
            self.message(job.label(),3);return
        ready=self.storage.local(key)
        if ready and not requires_extraction(system,ready):
            self.start_game(system,game,ready);return
        if self.is_remote(system,game):
            mode=self.launch.mode_for(key)
            if mode is None:
                self.launch_subject=(system,game);self.launch_from_play=True;self.menu('launch-mode');return
            self.launch_with(system,game,mode);return
        self.auto_key=key
        self.transfers.start(system,dict(game,group_name=self.groups.get(system,{}).get('name',system)),'play')
        self.message('Getting '+game['name']+' ready. You can keep browsing.',3)

    def job_done(self,key,job,path):
        self.update_groups()
        should_play=(self.auto_key==key and not self.running and not self.external and
                     self.overlay in (None,'home','library','details'))
        if self.auto_key==key: self.auto_key=None
        if job.error: self.message(job.game['name']+' · '+job.error,9)
        elif should_play and path and (self.autoplay.get(key,True) or not job.game.get('external')):
            self.start_game(job.system,job.game,path)
        else: self.message(job.game['name']+' · '+job.label(),4)
        if self.overlay and self.overlay not in PAGES: self.cursor=min(self.cursor,max(0,len(self.choices())-1))
        self.shell.home_cache=None
        self.area.queue_draw()

    def start_game(self,system,game,path,checked=False,without=None):
        """without: the keys of controllers that stay out of it, once that is decided."""
        if not self.shell.may_play(system,game,lambda: self.start_game(system,game,path,checked,without)): return
        if without is None:
            without=self.shell.pad_gate(system,game,lambda out: self.start_game(system,game,path,checked,out))
            if without is None: return
        if not checked and self.shell.memory_gate(system,game,title_id(system,game),lambda ok: self.start_game(system,game,path,ok and 'memory',without)): return
        if checked is not True and self.shell.profile_gate(system,game,lambda: self.start_game(system,game,path,True,without)): return
        self.feel('launch')
        source=path
        key=title_id(system,game);saved=self.storage.get(key);spec=game.get('spec',{})
        try:
            working=None
            adapter=None
            options_env={}
            if saved and saved[1].get('native'):
                kind,rec=saved;root=self.storage.root/kind/key;native=rec['native']
                def resolve(s): return str(root/'files'/s[7:]) if s.startswith('@files/') else s
                cmd=[]
                for s in native['argv']:
                    if s in ('%f','%F','%u','%U'): continue
                    if s=='%i':
                        if native.get('icon'): cmd.extend(['--icon',native['icon']])
                    else: cmd.append(resolve(s).replace('%c',native.get('name','')).replace('%k',str(root/'app.desktop')).replace('%%','%'))
                working=resolve(native['cwd'])
            elif 'command' in spec: cmd=[spec['command']]
            elif 'desktop' in spec: cmd=[str(TOOLS/'play'),str(path)]
            else:
                validate_image(system,path)
                if system=='nes': path=prepare(system,path)
                if system=='ps3' and path.is_dir() and (path/'PS3_GAME/USRDIR/EBOOT.BIN').is_file(): path=path/'PS3_GAME/USRDIR/EBOOT.BIN'
                backend=compatible_backend(system,game['path'],game['backend'])
                cmd=[str(TOOLS/'play'),backend,str(path)]
                adapter=adapter_for(system,backend)
                values=console_preferences(system)
                definition=self.definitions.get(system)
                kind='core' if backend.startswith('retrodeck-core-') else definition.kind if definition else ''
                tuning=(effective_bindings(values,key) or title_bindings(values,key) is not None
                        or values.get('deadzone') or values.get('stick_dpad') is not None)
                if tuning and not adapter and kind=='core':
                    adapter='retroarch'
                if adapter or tuning or values.get('display') or values.get('volume') is not None or graphics_values(values,backend,kind):
                    runner=Path(__file__).with_name('controller_runtime.py')
                    cmd=[sys.executable,str(runner),system,adapter or 'generic',*cmd]
                    options_env.update(OMNIX_EMULATOR=backend,OMNIX_EMULATOR_KIND=kind)
                if game.get('rom_folder'):
                    options_env['OMNIX_ROM_FOLDER']=game['rom_folder']
            baseline={row.split()[0] for row in self.window_list()}
            cwd=working or str(Path(cmd[0]).parent)
            prefix,overlay_env=self.shell.sys.game_wrapper()
            cmd=prefix+cmd;options_env.update(overlay_env);options_env.update(self.shell.profiles.game_env())
            self.remember();self.notice=''
            if self.shell.page!='details': self.shell.details_parent=self.shell.page
            self.shell.subject=(system,game);self.shell.page='details';self.shell.detail_button=0;self.overlay='details'
            env={**os.environ,**options_env,'OMNIX_OWNS_GAME':'1','OMNIX_TITLE_ID':key}
            if self.active_pad: env['OMNIX_ACTIVE_PAD']=self.active_pad
            env.pop(fits.LEAVE_OUT,None)
            if without: env[fits.LEAVE_OUT]=' '.join(without)
            env[TAKES]=','.join(sorted(self.styles.of(key,game['name']) or ())) if system=='switch' else ''
            self.runs+=1;gate=new_gate(self.runs)
            if gate: env[PAD_GATE]=gate.base
            memory.last_to_go();watch=memory.Watch()
            proc=subprocess.Popen(cmd,cwd=cwd,env=env,start_new_session=True)
            if 'OMNIX_EMULATOR' not in options_env: memory.first_to_go(proc.pid)  # controller_runtime does it for its emulator, and stays to put the settings back
            run=dict(units=self.shell.profiles.values(self.shell.profiles.current)['units'],key=key,system=system,path=source,game=game,process=proc,baseline=baseline,window=None,closing=False,started=time.monotonic(),bridge=any(str(c).endswith('controller_runtime.py') for c in cmd))
            run.update(id=self.runs,gate=gate if run['bridge'] else None,wrapped=bool(prefix),identity=identity(proc.pid))
            run.update(memory=watch,without=tuple(without),began=time.time())
            try: self.favorites.played(key)
            except OSError as error: print('Could not record play history:',error,file=sys.stderr,flush=True)
            self.running=run;self.external='game';self.splash.open(game['name'],self.game_window,system,game,note=self.shell.pad_note);self.shell.pad_note=''
            def wait():
                start=time.monotonic();code=proc.wait()
                error='Could not apply the controller assignments.' if code==78 and adapter else None
                if error is None and code not in (0,143,-15) and time.monotonic()-start<10:
                    error='The game exited before it finished opening.'
                if code not in (0,143,-15) and watch.ran_out():
                    run['short']=True;error='The console ran out of memory, so '+game['name']+' was closed.'
                GLib.idle_add(self.game_ended,run,error)
            threading.Thread(target=wait,daemon=True).start()
        except (OSError,ValueError) as e: self.message(str(e))

    def game_ended(self,run,error):
        if self.running is not run: return
        self.running=None;self.drives_checked=0  # it may have ended because its drive went
        try:
            if run.get('memory'): self.needs.learn(run['key'],run['memory'],run.get('short'))
        except OSError as failed: print('Could not record what the game took:',failed,file=sys.stderr,flush=True)
        if run['system']=='switch': threading.Thread(target=self.styles.learn,args=(run['key'],run.get('began',time.time())),daemon=True).start()
        try: self.favorites.add_time(run['key'],time.monotonic()-run['started'])
        except OSError as failed: print('Could not record play time:',failed,file=sys.stderr,flush=True)
        self.shell.home_cache=None
        if self.overlay=='pick' and self.shell.picker['id'].startswith('choose.end.'): self.overlay=self.shell.pick_parent  # it ended by itself
        if self.hud_on: self.overlay=self.shell.page
        self.hud_note=False;self.guide.ended(run)
        if self.external=='game': self.restore()
        self.guide.settle()
        if run.get('restart'):
            def again():
                if not self.running and not self.external: self.start_game(run['system'],run['game'],run['path'],True,run.get('without',()))
                return False
            GLib.timeout_add(700,again)  # let the old copy release the display, sound and saves
        else: self.shell.play_ok=None
        if run.get('restart'): pass
        elif run['closing'] or run.get('asked'):
            self.message('Closed '+run['game']['name']+'.',3)
        elif error and not run.get('short') and run['game'].get('external') and not self.storage.local(run['key']):  # was it its drive?
            if self.drives_told: self.message(error)
            else: self.drives_why=error;self.retry_drives(run['system'],run['game'])
        elif error: self.message(error)
        self.area.queue_draw()

    def capture_game(self):
        run=self.running
        if not run: return
        windows=self.window_list()
        if any(row.split()[0]==run['window'] for row in windows) and owns_window(run['process'],run['window']):
            return
        run['window']=None
        for row in reversed(windows):
            wid=row.split()[0]
            if wid in run['baseline'] or any(s in row.lower() for s in ('zenity','polkit','contentdialogoverlaywindow')):
                continue
            if owns_window(run['process'],wid):
                run['window']=wid
                break

    def resume_game(self):
        if not self.running: return
        if self.running['closing']: self.message('The current game is closing.');return
        if self.hud_on:  # it never left the screen
            self.overlay=None;self.center_from_game=False;self.area.queue_draw();return
        self.capture_game()
        wid=self.running['window']
        if wid:
            self.overlay=None;self.external='game'
            self.splash.open(self.running['game']['name'],self.game_window,self.running['system'],self.running['game'],ready=True)
        else: self.message('The game is still opening.')

    def restart_game(self):
        """Close the running game, then start the same one afresh (see game_ended)."""
        run=self.running
        if not run or run['closing']: return
        run['restart']=True
        self.close_game()
        self.message('Restarting '+run['game']['name']+'…',0)

    def close_game(self):
        run=self.running
        if not run or run['closing']: return
        self.capture_game()
        window=run['window']
        run['closing']=True
        if self.external=='game': self.restore()
        self.overlay=None
        self.message('Closing '+run['game']['name']+'…',0)

        def work():
            try:
                closed=stop(run['process'],window)
            except OSError as error:
                print('Could not close game:',error,file=sys.stderr,flush=True)
                closed=False
            if not closed:
                GLib.idle_add(self.close_failed,run)
        threading.Thread(target=work,name='game-shutdown',daemon=True).start()

    # The Guide's own way to end a game: ask first, and force only what somebody chose to force.
    def ask_to_close(self,run,restart=False):
        """What the game's own close button does. It may ask something, or not answer at all: see Guide.not_closed."""
        if self.running is not run or run['closing']: return
        self.capture_game();run['asked']=time.monotonic()
        self.wait_for_close(run,restart,run['window'])

    def wait_for_close(self,run,restart=False,window=None):
        """window: the one to ask; None when it was asked already."""
        if self.running is not run or run['closing']: return
        run['closing']=True;run['refused']=False
        if restart: run['restart']=True
        self.area.queue_draw()
        def work():
            asked=window is None or request_close(run['process'],run['identity'],window)
            if not (asked and exited(run['process'],timing.now['close'])): GLib.idle_add(self.guide.not_closed,run,restart)
        threading.Thread(target=work,name='game-close',daemon=True).start()

    def force_close(self,run,restart=False):
        """Chosen in a question of its own."""
        if self.running is not run or run['closing']: return
        run['closing']=True
        if restart: run['restart']=True
        self.area.queue_draw()
        def work():
            if not force(run['process'],run['identity']): GLib.idle_add(self.guide.not_closed,run,restart,True)
        threading.Thread(target=work,name='game-force',daemon=True).start()

    def close_failed(self,run):
        if self.running is run:
            run['closing']=False;again=run.pop('restart',False)
            self.message('The game is still running. Try '+('Restart game' if again else 'Close game')+' again.')
        return False

    def center(self):
        if self.overlay=='center' and self.running: self.resume_game();return
        if self.external=='game' and self.running:
            self.show_hud();self.menu('center');return
        if self.external=='steam': self.leave_steam()
        if self.external=='game': self.capture_game()
        if self.external: self.restore()
        if self.overlay=='center': self.back()
        else: self.menu('center')

    def choices(self):
        if self.overlay=='properties':
            system,game=self.subject();key=title_id(system,game);saved=self.storage.get(key)
            job=self.transfers.active(key)
            remote=not job and self.is_remote(system,game)
            mode=self.launch.mode_for(key)
            state,words=self.shell.availability(system,game)
            detail=(words if state in ('gone','missing') else '') if not remote else (
                'Uses '+MODES[mode][0] if mode else 'Asks how to play')
            choices=[({'gone':self.shell.play_label(system,game),'missing':'Not available'}.get(state,'Connected' if self.just_back(system,game) else 'Play'),detail,'launch')]
            if remote:
                choices+=[(MODES[m][0],MODES[m][1],'mode-'+m) for m in MODE_ORDER]
                choices.append(('Default launch',self.launch.title_label(key),'launch-default-title'))
            if job:
                choices.append(('View transfer',job.label(),'activity'))
                if job.action not in ('clear','remove'): choices.append(('Cancel transfer','Keep the original game files','cancel'))
            elif 'steam' in game.get('spec',{}):
                choices.append(('Manage in Steam','Open Steam storage settings','steam-storage'))
            else:
                busy=self.running and self.running['key']==key
                if not busy and saved and saved[0]=='Cache':
                    choices.append(('Keep permanently','Mark its Cached Games copy as permanent','install'))
                elif not busy and not saved and game.get('external') is not False and not game.get('missing') and not game.get('offline'):
                    choices.append(('Copy to Cached Games','Makes it available offline','install'))
                if not busy and saved and saved[0]=='Installed':
                    choices.append(('Make temporary','Mark its Cached Games copy as temporary','make-temporary'))
                if not busy and (saved or self.storage.download(key).is_file()):
                    choices.append(('Remove from Cached Games','The original stays on the network share','remove-cached'))
                choices.append(('After copying','Play if still selected' if self.autoplay.get(key,True) else 'Wait in the library','autoplay'))
            if game and not game.get('spec',{}).get('steam'):
                fav=self.favorites.has(system,game)
                choices.append(('Remove from favorites' if fav else 'Add to favorites','Show it on the Favorites screen','favorite'))
            if self.properties_parent=='home': choices.append(('Home rows','Order, shown or hidden','home-rows'))
            if self.properties_parent=='favorites' and self.favorites.sort=='manual':
                choices.append(('Move in the list','','fav-move'))
            if self.favorites.recent(key):  # right below Play when that is the list it was opened from
                at=1 if self.properties_parent=='home' and self.shell.on_recent() else len(choices)
                choices.insert(at,('Remove from Recently played','Its play time stays','forget-recent'))
            if system in PLATFORMS and not game.get('spec'):
                choices.append(('Game info','View or update the game card','card-details'))
            if game and any(not p['admin'] for p in self.shell.people.list):
                choices.append(('Parental controls',self.shell.ratings.label(key),'parental'))
            if system in self.definitions and game.get('backend'):
                own=title_bindings(self.console_preferences.get(system,{}),key) is not None
                choices.append(('Button mapping','Its own layout' if own else 'Follows the console','pad-map'))
            return choices
        if self.overlay=='launch-mode':
            return [(MODES[m][0],MODES[m][1],'mode-'+m) for m in MODE_ORDER]
        if self.overlay=='launch-default':
            m=self.pending_mode;name=self.launch_subject[1]['name']
            return [('Just this time','Ask again next time','remember-none'),
                    ('Always for this game',MODES[m][0]+' whenever you play '+name,'remember-title'),
                    ('Always for all share games',MODES[m][0]+' for every game on the network share','remember-all')]
        if self.overlay=='launch-default-title':
            system,game=self.subject();value=self.launch.title_setting(title_id(system,game))
            rows=[('Console default',mode_label(self.launch.default),'title-mode-default',value is None),
                  ('Ask each time','Choose when you press Play','title-mode-ask',value=='ask')]
            rows+=[(MODES[m][0],MODES[m][1],'title-mode-'+m,value==m) for m in MODE_ORDER]
            self.sheet_on={action for *_,action,on in rows if on}
            return [r[:3] for r in rows]
        if self.overlay=='card-details':
            system,game=self.subject()
            saved=self.cards.records.get(title_id(system,game))
            return [('Update card' if saved else 'Download card','LaunchBox Games Database','download-card'),
                    ('Choose match','Suggestions for this name','choose-card'),
                    ('Search the catalog','Type a name to look up','search-card'),
                    ('Edit details','Name, year, genre and more','edit-meta')]
        if self.overlay=='edit-meta':
            system,game=self.card_subject();key=title_id(system,game);mine=self.cards.edits.get(key,{})
            rows=[(label+('  ·  edited' if field in mine else ''),' '.join(str(game.get(field) or 'Not set').split())[:90],'edit-'+field)
                  for field,label in EDIT_FIELDS]
            if mine: rows.append(('Undo my edits','Go back to the downloaded details','reset-edits'))
            return rows
        if self.overlay=='card-matches':
            return [(row['name'],' · '.join(filter(None,(row['year'],row['platform'],row['developer']))),
                     'card-match-'+str(row['id'])) for row in self.card_matches]
        return []

    # What a choice on a game's sheet does: opens something (an arrow), or acts (a button with that word).
    OPENS=('home-rows','fav-move','parental','launch-default-title','activity','card-details','edit-meta','choose-card','search-card','pad-map','steam-storage')
    VERBS={'launch':'Play','install':'Copy','cancel':'Cancel','make-temporary':'Change','remove-cached':'Remove','autoplay':'Change',
           'favorite':'Change','forget-recent':'Remove','download-card':'Download','reset-edits':'Undo','remember-none':'Play','remember-title':'Play',
           'remember-all':'Play'}
    CHANGES=('make-temporary','remove-cached','autoplay','reset-edits','remember-title','remember-all')

    def sheet_rows(self):
        """The choices of the open sheet as Settings rows, so both look and hold alike."""
        rows=[]
        for name,detail,action in self.choices():
            if action.startswith('title-mode-'):
                rows.append(row(name,kind='choice',on=action in self.sheet_on,detail=detail,id='sheet.title-mode'));continue
            if action.startswith('mode-'): do='' if self.overlay=='launch-mode' and self.launch_from_play else 'Play'
            elif action.startswith('card-match-'): do='Use'
            else: do='' if action in self.OPENS or action.startswith('edit-') else self.VERBS.get(action,'Select')
            if action=='install' and name.startswith('Keep'): do='Keep'
            if action=='launch' and name!='Play': do='Retry' if name in ('Retry connection','Checking…') else ''
            rows.append(row(name,act=True,detail=detail,do=do,hold='risky' if action in self.CHANGES else 'normal',
                            id='sheet.'+re.sub(r'^(title-mode|mode|card-match|edit)-.*',r'\1',action)))
        return rows

    def console_name(self, key):
        if own:=self.consoles.name(key): return own
        return self.usual_name(key)

    def usual_name(self, key):
        if key in self.definitions:
            return self.definitions[key].name
        return self.groups.get(key,{}).get('name',key)

    def console_keys(self):
        return sorted(set(self.definitions)|set(self.groups),key=lambda key:(self.console_name(key).casefold(),key))

    def menu(self,name):
        if name=='settings': name='sysset'
        if name in BASE_PAGES: self.shell.go(name);return
        if name in self.shell.PLACES: self.shell.open_place(name);return
        previous=self.overlay
        if name=='favorites':
            self.fav_cursor=min(self.fav_cursor,max(0,len(self.favorites.items)-1))
        if name=='card-details' and previous not in ('card-details','card-matches','edit-meta','textentry','pick'):
            self.card_parent=previous if previous in ('properties','details','home','library') else 'properties'
        self.overlay=name;self.cursor=0
        if name=='center': self.shell.menu_moving=False
        self.area.queue_draw()

    def active_transfers(self):
        cards=self.card_downloads.job
        return sum(not j.done for j in self.transfers.jobs.values())+bool(cards and not cards.done)

    def back(self):
        old=self.overlay
        if old=='card-details':
            parent=self.card_parent or 'properties'
            if parent!='properties': self.property_game=None;self.properties_parent=None
            self.menu(parent)
        elif old in ('edit-meta','card-matches'): self.menu('card-details')
        elif old=='launch-default': self.menu('launch-mode')
        elif old=='launch-default-title': self.menu('properties')
        elif old=='properties' and self.properties_parent:
            parent=self.properties_parent;self.properties_parent=None;self.property_game=None
            if callable(parent): parent()
            else: self.menu(parent)
        elif old=='center' and self.guide.apps_back(): pass
        elif old=='center' and self.running and self.center_from_game:
            self.center_from_game=False;self.resume_game()
        else: self.overlay=self.shell.page
        self.area.queue_draw()

    def power_now(self,choice):
        """Sleep, restart or shut down straight away: the button was held to get here."""
        self.feel('select');subprocess.Popen(['systemctl',choice])

    def choose(self,choice):
        old=self.overlay
        if old=='launch-mode':
            system,game=self.launch_subject;mode=choice.removeprefix('mode-')
            if self.launch_from_play and mode in MODES:
                self.pending_mode=mode;self.menu('launch-default')
            elif mode in MODES: self.launch_with(system,game,mode)
        elif old=='launch-default':
            system,game=self.launch_subject;key=title_id(system,game);mode=self.pending_mode
            if choice=='remember-title': self.launch.set_title(key,mode)
            elif choice=='remember-all':
                self.launch.set_default(mode)
                if self.launch.title_setting(key)=='ask': self.launch.set_title(key,None)
            self.launch_from_play=False
            self.launch_with(system,game,mode)
        elif old=='launch-default-title':
            system,game=self.subject();key=title_id(system,game);value=choice.removeprefix('title-mode-')
            self.launch.set_title(key,None if value=='default' else value)
            self.menu('properties');self.message('Play now uses: '+self.launch.title_label(key),4)
        elif old=='properties':
            system,game=self.subject();key=title_id(system,game)
            if choice.startswith('mode-') and choice[5:] in MODES:
                self.properties_parent=None;self.launch_with(system,game,choice[5:])
            elif choice=='launch-default-title': self.menu(choice)
            elif choice=='favorite':
                added=self.favorites.toggle(system,game)
                self.message(game['name']+(' added to favorites.' if added else ' removed from favorites.'),3)
            elif choice=='fav-move': self.back();self.fav_moving=True;self.fav_focus='grid'
            elif choice=='forget-recent':
                self.favorites.forget_recent(key);self.shell.home_cache=None
                self.back();self.message(game['name']+' removed from Recently played.',3)
            elif choice=='make-temporary':
                self.storage.make_temporary(key);self.update_groups()
            elif choice=='launch':
                if system in self.groups:
                    self.select(system);self.pos=next((i for i,g in enumerate(self.group()['games']) if g['path']==game['path']),self.pos)
                self.request_play(system,game)
            elif choice=='install':
                self.transfers.start(system,dict(game,group_name=self.groups.get(system,{}).get('name',system)),'install');self.cursor=0;self.message('Copy queued. You can keep browsing.')
            elif choice=='cancel':
                job=self.transfers.active(key)
                if job: job.stop.set()
                self.cursor=0
            elif choice=='remove-cached':
                if self.running and self.running['key']==key: self.message('Close this game before removing it from Cached Games.')
                else: self.transfers.start(system,game,'remove')
            elif choice=='pad-map': self.shell.game_mapping(system,game)
            elif choice=='parental': self.shell.open_title_rules(system,game)
            elif choice=='autoplay':
                self.autoplay[key]=not self.autoplay.get(key,True);self.save_settings()
            elif choice=='steam-storage': self.steam(storage=True)
            elif choice=='activity': self.menu('activity')
            elif choice=='card-details': self.menu(choice)
            elif choice=='home-rows': self.shell.arrange_home()
        elif old=='card-details':
            if choice=='edit-meta': self.menu('edit-meta')
            elif choice=='search-card':
                system,game=self.card_subject()
                self.shell.keyboard('Search the game catalog',game.get('name',''),
                                    on_done=lambda text:text.strip() and self.download_card(query=text.strip()),
                                    hint='Type part of the title, like “gran turismo 5”',
                                    words=self.shell.words('games'))
            else: self.download_card(choose=choice=='choose-card')
        elif old=='edit-meta':
            system,game=self.card_subject();key=title_id(system,game)
            if choice=='reset-edits':
                self.cards.reset_edits(key);self.update_groups();self.message('Your edits were removed.',3)
            elif choice.startswith('edit-'):
                field=choice[5:];label=dict(EDIT_FIELDS)[field]
                def save(text,field=field,label=label):
                    self.cards.edit(key,field,' '.join(text.split()))
                    self.update_groups();self.message(label+' saved.',3)
                self.shell.keyboard(label+' · '+game.get('name',''),str(game.get(field) or ''),on_done=save,hold='risky',
                                    hint='Leave empty to use the downloaded value',
                                    words=self.shell.words('field-'+field,[str(g.get(field) or '') for _,g in self.shell.catalog.by_key.values()]))
        elif old=='card-matches':
            self.download_card(match_id=int(choice.removeprefix('card-match-')))

    def save_settings(self):
        people.write(people.folder()/'titles.json',self.autoplay)

    def input_mode(self):
        if self.overlay=='padview': return 'padview'
        if self.external in ('settings','desktop'): return 'keyboard' if self.os_controls.panel else 'settings'
        live=self.shell.live() if self.overlay=='sysset' else None
        if live=='order': return 'assignment'
        if live in ('scope','test'): return {'scope':'trying','test':'testing'}[live]+('-value' if self.shell.set_adjust else '')
        if live=='mapping':
            return 'mapping-input' if self.console_settings.capture or self.console_settings.testing else 'mapping'
        return 'library'

    def pad(self,action):
        done=self.handle_pad(action)
        self.hud_check()
        return done

    # A game's own menus, drawn as a sheet over the page; every other old menu is a page of Settings now.
    SHEETS=('properties','launch-mode','launch-default','launch-default-title','card-details','card-matches','edit-meta')
    def buttons(self,path,down):
        """Any pad, any button: what the button overlay shows."""
        now=time.monotonic();self.pressed[path]=down;self.pressed_at[path]=now;self.controllers.used_at[path]=now
        self.shell.pad_pressed(path,down)
        if self.hud_active() or not self.external:
            self.area.queue_draw()
            GLib.timeout_add(int(timing.now['overlay']*1000)+50,lambda: self.area.queue_draw() and False)

    def handle_pad(self,action):
        # Keep hotplug and controller identity live while the firmware page owns navigation.
        if self.shell.firmware_busy and (not isinstance(action,tuple) or action[0] not in ('profile','controller-removed','controller-state')):
            return False
        if isinstance(action,tuple) and action[0]=='buttons':
            self.buttons(*action[1:]);return False
        if isinstance(action,tuple) and action[0]=='controller-join':
            self.controllers.join(action[1]);return False
        if isinstance(action,tuple) and action[0]=='joycon':
            return self.controllers.joycon(*action[1:])
        if isinstance(action,tuple) and action[0]=='profile':
            previous=self.active_pad;self.release_hold()  # the release would come from the other pad
            _,self.profile,self.controller_name,self.active_pad=action
            self.guide.pad_changed()
            if self.active_pad and self.active_pad!=previous:
                self.controllers.refresh()  # learn a new pad, and use the name it was given
            self.controller_name=self.controllers.label_for_path(self.active_pad,self.controller_name)
            self.feel.bind(self.active_pad);self.controllers.sync_ps5()
            if self.active_pad and self.active_pad!=previous and previous is None:
                self.feel('hello');self.message(self.controller_name+' connected',4)
            self.area.queue_draw();return False
        if isinstance(action,tuple) and action[0]=='joycon-asleep':
            self.message('Some Joy-Con buttons may be off. Press its SYNC button once, then any other button.',12)
            self.area.queue_draw();return False
        if isinstance(action,tuple) and action[0]=='controller-removed':
            if self.active_pad: self.message('Controller disconnected',5)
            self.feel.close();self.release_hold();self.pressed.clear();self.pressed_at.clear();self.shell.seen_down.clear()
            self.active_pad=None
            self.console_settings.device=None
            self.console_settings.held.clear()
            self.area.queue_draw();return False
        if isinstance(action,tuple) and action[0]=='controller-state':
            self.pad_state=(action[4],action[5])
            if self.overlay=='padview':
                face=bool({7,8}&set(action[4]))  # a stick pressed in: a Switch controller points at the screen now
                if face and not self.padview_face and self.controllers.is_switch(self.active_pad): nintendo.face(self.active_pad)
                self.padview_face=face
            if self.shell.live() in ('scope','test'): self.area.queue_draw()
            if self.shell.live()=='mapping' and not self.external:
                self.console_settings.input_state(*action[1:])
            return False
        if isinstance(action,tuple) and action[0]=='paddle':
            options=self.controllers.options(self.controllers.key_for(self.active_pad))
            if self.external=='game' and not self.hud_on and self.running and self.running.get('bridge') and options['game_'+action[1]]!='Shortcut': return False  # the game has it
            chosen=PADDLE_ACTIONS.get(options[action[1]])
            return self.pad(chosen) if chosen else False
        if isinstance(action,tuple) and action[0]=='ps5-button':
            return self.ps5_button(*action[1:])
        if action in ('play-up','back-up','steam-up','consoles-up'):
            if self.hold and action==self.hold['action']+'-up': self.too_short();self.release_hold()
            return False
        if isinstance(action,str) and (self.overlay=='lock' or self.shell.linking or self.shell.is_quiet()
                                       or self.shell.locked_out() and action in ('quick-access','center','activity','guide-home','return')
                                       and not (action=='activity' and self.overlay=='textentry')):
            return False
        if action in ('quick-access','center') and self.guide.take('quick' if action=='quick-access' else 'session'): return False
        if action=='quick-access' and (not self.external or self.running):
            from_game=self.external=='game'
            if from_game: self.show_hud()
            elif self.external: self.restore()
            if self.overlay=='quick': self.shell.close_quick()
            else: self.shell.open_quick(from_game=from_game)
            self.area.queue_draw();return False
        if action in SHORTCUTS:
            self.shortcut(action);return False
        if self.external in ('settings','desktop'):
            self.os_controls.action(action);return False
        if isinstance(action,tuple): return False
        if action=='guide-home':
            if self.external=='game': self.capture_game()
            self.restore();self.shell.go('home');return False
        if action=='center' and (not self.external or self.running or self.external=='desktop'):
            self.center_from_game=self.external=='game' or (self.overlay in ('center','finder') and self.center_from_game) or (
                self.overlay=='quick' and self.shell.quick_from_game and bool(self.running))
            self.center();return False
        if action=='return':
            if self.external=='game' and self.running:
                self.close_game()
            elif self.external=='steam': self.leave_steam()
            elif self.external=='desktop': self.restore()
            return False
        if self.hud_active() or not self.external and self.window.get_visible():
            if time.monotonic()-self.last_input>20:
                subprocess.Popen(['qdbus-qt6','org.freedesktop.ScreenSaver','/ScreenSaver',
                                  'org.freedesktop.ScreenSaver.SimulateUserActivity'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                self.last_input=time.monotonic()
            if self.hold and action!=self.hold['action']: self.release_hold()
            if self.start_hold(action): return False
            before=self.focus_signature()
            self.action(action)
            self.feedback(action,before)
        return False

    mute_at=None
    def mute_press(self,path,up):
        """As on a PS5: a press turns the microphone off or on; held for timing.now['mute'], all sound goes off too."""
        if not up:
            self.mute_at=mine=time.monotonic()
            def long():
                if self.mute_at==mine:
                    self.mute_at=None;self.said_voice(self.shell.sys.mute_button(True))
                return False
            GLib.timeout_add(int(timing.now['mute']*1000),long)
        elif self.mute_at is not None:
            self.mute_at=None;self.said_voice(self.shell.sys.mute_button(False))
        return False
    def said_voice(self,voice):
        self.controllers.sync_ps5(again=True)
        self.message({'on':'Microphone on','mic':'Microphone off','all':'All sound off. Press the mute button to turn it back on.'}[voice],4)
    def ps5_button(self,path,button):
        """The touchpad, mute and Fn buttons of a PS5 controller do what its page says."""
        name,_,up=button.partition('-')
        chosen=PS5_ACTIONS[name].get(self.controllers.ps5(self.controllers.key_for(path))[name])
        if name=='mute': GLib.timeout_add(150,lambda: self.controllers.sync_ps5(again=True) and False)  # its light is ours
        if name=='mute' and self.controllers.ps5(self.controllers.key_for(path))[name]=='Microphone':
            return self.mute_press(path,bool(up))
        if chosen=='play':
            if path!=self.active_pad: return False
            if up: return self.pad('play-up')
            return self.pad('play') if self.menus_in_front() else False
        return self.pad(chosen) if chosen and not up else False

    def menus_in_front(self): return self.hud_active() or not self.external

    def focus_signature(self):
        sh=self.shell
        typing=lambda e: (e.cursor,e.caret,e.choice,e.shift)
        return (self.overlay,self.cursor,sh.finder and (sh.finder['focus'],sh.finder['cursor'],sh.finder['tile'],sh.finder['filters'].kind,*typing(sh.finder['entry'])),sh.shelf,sh.focus,sh.hero_col,sh.coll_cursor,tuple(sorted(sh.cols.items())),sh.lib_cursor,sh.lib_focus,sh.lib_bar,
                sh.top_on,sh.top,sh.overview,sh.over_at,sh.cat,sh.set_row,sh.set_focus,sh.set_adjust,len(sh.stack),sh.quick_item,sh.quick_adjust,sh.profile_col,sh.tile_col,sh.menu_moving,
                sh.detail_button,sh.picker and sh.picker['cursor'],sh.entry and typing(sh.entry),sh.saves_cursor,
                sh.saves_console,getattr(self,'fav_cursor',0),self.fav_focus,self.fav_bar,self.fav_moving,sh.con_key,sh.query.console,
                sh.color and (sh.color['row'],sh.color['swatch']),sh.timeedit and sh.timeedit['field'],self.guide.mark())

    def feedback(self,action,before):
        """A tick for every move, a bump at the edge, a tap on select and back."""
        if self.shell.firmware_busy: return
        moves=('up','down','left','right','previous','next','pageup','pagedown')
        if action in moves:
            adjusting=self.shell.set_adjust or self.shell.quick_adjust or self.guide.adjust or self.overlay in ('color','timeedit')
            moved=adjusting or self.focus_signature()!=before;heard=moved and self.shell.sound_here()
            self.feel('move' if moved else 'edge',sound=not heard)
            if heard: self.feel.demo(*heard)
        elif action=='play': self.feel('select')
        elif action in ('back','mapping-back'): self.feel('back')
        elif action in ('center','activity','properties','quick-access'): self.feel('toggle')

    def shortcut(self,action):
        """Guide + button shortcuts: work in menus and inside games."""
        sysset=self.shell.sys
        if action in ('volume-up','volume-down'):
            step='5%+' if action=='volume-up' else '5%-'
            subprocess.Popen(['wpctl','set-volume','-l','1.5','@DEFAULT_AUDIO_SINK@',step])
            GLib.timeout_add(120,lambda: sysset.load_audio() and False)
            self.feel('move',sound=not self.external)
        elif action=='mute-toggle':
            sysset.toggle_mute();self.feel('toggle',sound=False)
            if not self.external: self.message('Sound muted' if sysset.audio['muted'] else 'Sound on',2)
        elif action=='screenshot':
            if self.guide.showing() and self.hud_on: self.guide.shoot();return  # a picture of the game, not of the Guide
            if not self.capture_screen(): return
            if not self.external: self.message('Screenshot saved to Pictures › Screenshots',3)
        elif action=='overlay-toggle':
            level=sysset.prefs.get('overlay',0)
            if level: sysset.prefs['overlay_last']=level
            sysset.set_perf('overlay',0 if level else sysset.prefs.get('overlay_last',2))
            self.feel('toggle',sound=not self.external)
        self.area.queue_draw()

    def capture_screen(self,done=None):
        """A picture of the whole screen; done(its path, or None) when it was taken. False: not now."""
        # One capture at a time, at most every 1.5 s, in its own memory-capped scope: a burst of
        # requests once grew a single Spectacle to 11 GB and the OOM kill took the launcher with it.
        busy=getattr(self,'shot_proc',None)
        if (busy and busy.poll() is None) or time.monotonic()-getattr(self,'shot_at',0)<1.5: return False
        self.shot_at=time.monotonic()
        folder=Path.home()/'Pictures/Screenshots'
        name=folder/time.strftime('Omnix %Y-%m-%d %H.%M.%S.png')
        try:
            folder.mkdir(parents=True,exist_ok=True)
            proc=self.shot_proc=subprocess.Popen(['systemd-run','--user','--scope','-q','-p','MemoryMax=1500M',
                                                  'spectacle','-b','-n','-f','-o',str(name)],
                                                 stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        except OSError as error:
            if not done: raise
            print('Could not take a screenshot:',error,file=sys.stderr,flush=True);return False
        self.feel('capture')
        if done:
            def wait():
                if not exited(proc,15): proc.kill();proc.wait()
                GLib.idle_add(lambda: done(str(name) if name.is_file() and name.stat().st_size else None) and False)
            threading.Thread(target=wait,name='screenshot',daemon=True).start()
        return True

    # ----- hold to confirm -----
    # Every button has a security level (guard.py) that says how long it is held. Shell.button says which button the
    # focus is on; every way to press one comes through here.
    def hold_for(self,action,pad=True):
        if self.hold_bypass: return 0
        if not pad and self.shell.is_normal(action): return 0  # that delay is there for stray presses on a controller
        return self.shell.hold_for(action)

    def too_short(self):
        """After a few taps that were let go too early: say why nothing happens."""
        if self.hold['secs']>=1: return
        now=time.monotonic();self.taps=[t for t in getattr(self,'taps',[]) if now-t<4]+[now]
        if len(self.taps)>=3:
            self.taps=[];self.message(f"Hold the button a little longer ({self.hold['secs']:g} s). Change this in Control Center › Security.",5)

    def needs_hold(self,action='play'): return bool(self.hold_for(action))

    def start_hold(self,action='play',pad=True):
        """True when the button has to be held: the count has started, or was already running."""
        seconds=self.hold_for(action,pad)
        if not seconds: return False
        if not self.hold:
            self.hold={'action':action,'start':time.monotonic(),'secs':seconds,'beat':0,'where':self.focus_signature()}
            if seconds>=1: self.feel('move')
            GLib.timeout_add(16,self.hold_tick);self.area.queue_draw()
        return True

    def hold_tick(self):
        hold=self.hold
        if not hold: return False
        if hold['where']!=self.focus_signature(): self.release_hold();return False  # something else came up meanwhile
        progress=(time.monotonic()-hold['start'])/hold['secs']
        if progress>=1:
            self.hold=None;self.hold_bypass=True;before=self.focus_signature()
            try: self.action(hold['action'])
            finally: self.hold_bypass=False
            self.hud_check()
            self.feedback(hold['action'],before);self.area.queue_draw();return False
        beat=int((time.monotonic()-hold['start'])*2)  # felt twice a second
        if beat>hold['beat']: hold['beat']=beat;self.feel('move',sound=False)
        self.area.queue_draw();return True

    def release_hold(self):
        if self.hold: self.hold=None;self.area.queue_draw()

    def press(self,action='play'):
        """A press from the mouse or the keyboard, under the same rule as the pad."""
        if not self.start_hold(action,pad=False): self.action(action)

    def unclick(self,widget,event):
        self.release_hold();return False

    SEQUENCE_KEYS={'play':0,'back':1,'steam':2,'consoles':3,'previous':9,'next':10,'up':11,'down':12,'left':13,'right':14,
                   'pageup':17,'pagedown':18,'properties':6,'center':4,'quick-access':5}
    ONCE=('Return','KP_Enter','Tab','slash','Escape')  # keys that press a button: a held one counts once
    def key_release(self,widget,event):
        if Gdk.keyval_name(event.keyval) in self.ONCE: self.key_down=None;self.release_hold()
        return False

    def open_padview(self):
        """Full-screen controller view: input is only shown; holding − and + for five seconds leaves (a Joy-Con alone: two)."""
        if self.overlay=='padview': return
        self.padview_parent=self.overlay;self.overlay='padview';self.padview_hold=0;self.padview_face=False
        if self.controllers.is_switch(self.active_pad): nintendo.face(self.active_pad)
        self.shell.anim['trail']={'l':[],'r':[]}
        self.feel('toggle');GLib.timeout_add(40,self.padview_tick);self.area.queue_draw()

    def close_padview(self):
        if self.overlay!='padview': return
        self.overlay=self.padview_parent or 'sysset';self.padview_hold=0;self.screen.glow=None
        self.feel('back');self.area.queue_draw()

    def padview_tick(self):
        if self.overlay!='padview': return False
        from gamepad import leave_combo
        from shell_paint import exit_seconds
        now=time.monotonic()
        if leave_combo(self.profile)<=set(self.pad_state[0]):
            if not self.padview_hold: self.padview_hold=now;self.padview_beat=0
            held=now-self.padview_hold
            if held>=exit_seconds(self):
                self.close_padview();return False
            if int(held)>self.padview_beat:  # a pulse each second, so the countdown can be felt
                self.padview_beat=int(held);self.feel('move',sound=False)
        else:
            self.padview_hold=0
        self.area.queue_draw()
        return True

    def action(self,action):
        if self.shell.firmware_busy: return
        if self.overlay=='padview':
            if action=='back': self.close_padview()  # keyboard Escape; the pad itself only exits by the hold
            return
        if action not in ('play','stick','right-stick'): self.auto_key=None
        self.last_action=time.monotonic();self.check_drives()
        if self.shell.gate(action): self.area.queue_draw();return
        if self.overlay is None: self.overlay=self.shell.page
        if self.overlay in PAGES or action=='quick-access':
            if action=='home': self.shell.go('home')
            else: self.shell.action(action)
            self.area.queue_draw();return
        if self.overlay=='favorites':
            self.favorites_action(action);self.area.queue_draw();return
        if action=='center': self.center()
        elif action=='activity': self.shell.open_quick()
        elif action=='home': self.shell.go('home')
        else:
            items=self.choices();steps={'up':-1,'down':1,'pageup':-5,'pagedown':5}
            if action in steps: self.cursor=max(0,min(len(items)-1,self.cursor+steps[action]))
            elif action=='back': self.back()
            elif action=='play' and items: self.choose(items[min(self.cursor,len(items)-1)][2])
        self.area.queue_draw()

    def favorites_action(self,action):
        if action=='home': self.fav_moving=False;self.overlay=self.shell.page;return
        if action=='center': self.fav_moving=False;self.center();return
        if action=='activity': self.shell.open_quick();return
        items=self.favorite_items();fav=self.favorites
        if self.fav_moving: self.move_favorite(action,items);return
        if action=='back': self.fav_focus='grid';self.overlay=self.shell.page;return
        if action in ('previous','next'):
            self.shell.top_choose(1 if action=='previous' else 3);return
        if self.fav_focus=='bar':
            names=[name for name,_,_ in favorite_bar(fav)]
            if action in ('left','right'): self.fav_bar=max(0,min(len(names)-1,self.fav_bar+(1 if action=='right' else -1)))
            elif action=='up': self.fav_focus='grid';self.shell.go('collections');self.shell.focus_top('collections')
            elif action=='down' and items: self.fav_focus='grid'
            elif action=='play': self.choose_favorites(names[self.fav_bar])
            return
        cur=min(self.fav_cursor,max(0,len(items)-1))
        chosen=items[cur] if items else None
        if not items or action=='up' and row_of(favorite_rows(fav.layout,[s for s,_ in items]),cur)==0:
            if action=='up': self.fav_focus='bar'
            return
        elif action in ('left','right'): cur=max(0,min(len(items)-1,cur+(1 if action=='right' else -1)))
        elif action in ('up','down','pageup','pagedown'):
            rows=favorite_rows(fav.layout,[s for s,_ in items]);r=row_of(rows,cur)
            step={'up':-1,'down':1,'pageup':-VISIBLE[fav.layout],'pagedown':VISIBLE[fav.layout]}[action]
            target=max(0,min(len(rows)-1,r+step));cur=rows[target][min(rows[r].index(cur),len(rows[target])-1)]
        elif action=='play':
            system,game=chosen
            self.request_play(system,game);return
        elif action=='properties': self.open_properties(chosen[0],chosen[1],parent='favorites');return
        self.show_favorite(cur,items)

    def show_favorite(self,cur,items):
        self.fav_cursor=cur
        if items:
            layout=self.favorites.layout
            self.fav_top=scroll(self.fav_top,row_of(favorite_rows(layout,[s for s,_ in items]),cur),VISIBLE[layout])

    def choose_favorites(self,name):
        """Pick the layout or the order; the cursor stays on its game."""
        fav=self.favorites;items=self.favorite_items()
        chosen=items[min(self.fav_cursor,len(items)-1)] if items else None
        def use(value):
            setattr(fav,name,value);fav.save();now=self.favorite_items();self.fav_top=0
            self.show_favorite(next((i for i,(s,g) in enumerate(now) if chosen and s==chosen[0] and g['path']==chosen[1]['path']),0),now)
        self.shell.pick({'layout':'Layout','sort':'Sort by'}[name],[(v,'',k) for k,v in {'layout':LAYOUTS,'sort':SORTS}[name].items()],getattr(fav,name),use,id='favorites '+name)

    def move_favorite(self,action,items):
        """In manual order: the arrows carry the game along; Select or Back puts it down."""
        step={'left':-1,'up':-1,'right':1,'down':1}.get(action)
        if step and items:
            system,game=items[min(self.fav_cursor,len(items)-1)]
            self.favorites.move(system,game['path'],step);items=self.favorite_items()
            self.show_favorite(next((i for i,(s,g) in enumerate(items) if s==system and g['path']==game['path']),0),items)
        elif action in ('play','back'): self.fav_moving=False


    def key(self,widget,event):
        if self.shell.firmware_busy: return True
        k=Gdk.keyval_name(event.keyval)
        if self.behind() and k not in ('F1','F3'): return True
        if k in self.ONCE:
            if k==self.key_down: return True  # auto-repeat of a key that is being held
            self.key_down=k
        edits={'Home':'start','End':'end','Delete':'delete','Tab':'next','ISO_Left_Tab':'previous'}
        if self.overlay in ('textentry','finder') and k in edits:
            self.shell.type_key(edits[k]);self.area.queue_draw();return True
        if self.overlay=='textentry':
            if k=='BackSpace': self.shell.type_key('\b');self.area.queue_draw();return True
            if k in ('Return','KP_Enter'):
                self.action('activity')  # goes to Done; Done itself when it needs no hold
                if self.overlay=='textentry' and self.shell.entry_long(): self.press()
                return True
            glyph=Gdk.keyval_to_unicode(event.keyval)
            if glyph and chr(glyph).isprintable() and not event.state&Gdk.ModifierType.CONTROL_MASK:
                self.shell.type_key(chr(glyph));self.area.queue_draw();return True
        if self.overlay=='finder':
            finder=self.shell.finder
            if k in ('Return','KP_Enter'): finder['focus']='list';self.press();self.area.queue_draw();return True
            glyph=Gdk.keyval_to_unicode(event.keyval)
            if k=='BackSpace' or glyph and chr(glyph).isprintable() and not event.state&Gdk.ModifierType.CONTROL_MASK:
                self.shell.type_key('\b' if k=='BackSpace' else chr(glyph));finder['focus']='list'
                self.area.queue_draw();return True
        acts={'Left':'left','Right':'right','Up':'up','Down':'down','Return':'play','KP_Enter':'play','Escape':'back','BackSpace':'back','Tab':'next','Menu':'properties','F1':'center','F2':'properties','Page_Up':'pageup','Page_Down':'pagedown','bracketleft':'previous','bracketright':'next','F3':'quick-access','slash':'search'}
        if self.overlay=='lock':
            button=self.SEQUENCE_KEYS.get(acts.get(k))
            if button is not None: self.shell.lock_press(button,'keyboard')
            return True
        if self.shell.linking:
            if k in ('Escape','BackSpace'): self.shell.pop();return True
        if k in acts:
            if self.hold and acts[k]!=self.hold['action']: self.release_hold()
            self.press(acts[k]);return True
        return False
    def click(self,widget,event):
        if self.shell.firmware_busy: return True
        if event.button!=1 or self.behind(): return False
        x=(event.x-self.screen.origin[0])/self.screen.scale;y=(event.y-self.screen.origin[1])/self.screen.scale
        for l,t,w,h,action in self.screen.hits:
            if l<=x<=l+w and t<=y<=t+h:
                kind=action[0]
                if kind=='shell': self.shell.click(action[1]);self.hud_check();return True
                if kind=='fav': self.fav_cursor=action[1];self.fav_focus='grid';kind='play'
                if kind=='favbar': self.fav_bar=action[1];self.fav_focus='bar';kind='play'
                self.press(kind);return True
        return False
    def behind(self):
        """A game or Steam is open or opening: the launcher's own window takes no input."""
        return self.external in ('game','steam') and not self.hud_active()
    def scroll(self,widget,event):
        if self.behind(): return True
        if self.overlay=='sysset' and (event.x-self.screen.origin[0])/self.screen.scale<345:  # over the list of categories
            return True
        self.action('pageup' if event.direction==Gdk.ScrollDirection.UP else 'pagedown')
        return True

if __name__=='__main__':
    GLib.set_prgname('omnix')
    GLib.set_application_name('Omnix')
    recover_orphaned_settings()
    sys.exit(Console().run(sys.argv))
