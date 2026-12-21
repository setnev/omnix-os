"""Gamepad pointer and keyboard for native KDE settings and administrator dialogs."""
import shutil
import subprocess
import os
import time
import threading
from pathlib import Path
from evdev import UInput, ecodes as E
import gi
gi.require_version('Gtk','3.0')
from gi.repository import Gtk,Gdk,GLib

PANELS=[
 ('All OS settings','Every installed KDE settings category',['systemsettings']),
 ('Controllers & Bluetooth','Pair a controller or another device',['systemsettings','kcm_bluetooth']),
 ('Game controllers','Test connected controllers',['systemsettings','kcm_gamecontroller']),
 ('Display','Resolution, layout and refresh rate',['systemsettings','kcm_kscreen']),
 ('Sound','Outputs, inputs and volume',['systemsettings','kcm_pulseaudio']),
 ('Network','Connections, Wi-Fi and VPN',['systemsettings','kcm_networkmanagement']),
 ('Software updates','Bazzite system updater',['bazzite-updater']),
 ('Firewall','Network zones and services',['firewall-config']),
 ('Terminal','OS administration with the on-screen keyboard',['konsole','--separate']),
 ('Disks','Drives, partitions, mounts and SMART data',['gnome-disks'])]
COVERED=('Controllers & Bluetooth','Display','Sound','Network','Software updates')  # the Control Center has its own pages
FLATPAKS=[
 ('App permissions','Control Flatpak access to devices, files and the network','com.github.tchx84.Flatseal'),
 ('Installed apps','Manage Flatpak applications and their data','io.github.flattool.Warehouse')]
BASE=[list('1234567890-='),list('qwertyuiop[]'),list("asdfghjkl;'\\"),[*'zxcvbnm,./','↑','↓'],['Shift','Symbols','Ctrl','Alt','Space','Backspace','Tab','Enter','Esc','Done','←','→']]
SYMBOLS=[list('!@#$%^&*()_+'),list('{}|:"<>?~`'),['F'+str(i) for i in range(1,13)],['Home','End','PgUp','PgDn','Insert','Delete','←','↑','↓','→'],['Letters','Ctrl','Alt','Space','Backspace','Tab','Enter','Esc','Done']]
SPECIAL={'Space':'SPACE','Backspace':'BACKSPACE','Tab':'TAB','Enter':'ENTER','Esc':'ESC','Home':'HOME','End':'END',
         'PgUp':'PAGEUP','PgDn':'PAGEDOWN','Insert':'INSERT','Delete':'DELETE','←':'LEFT','↑':'UP','↓':'DOWN','→':'RIGHT'}
PUNCT=dict(zip("-=[];'\\,./`",['MINUS','EQUAL','LEFTBRACE','RIGHTBRACE','SEMICOLON','APOSTROPHE','BACKSLASH','COMMA','DOT','SLASH','GRAVE']))
SHIFT=dict(zip('!@#$%^&*()_+{}|:"<>?~','1234567890-=[]\\;\',./`'))

class OSControls:
    def __init__(self,ui):
        self.ui=ui;self.pointer=None;self.keyboard=None;self.panel=None;self.grid=None
        self.row=0;self.col=0;self.shift=False;self.symbols=False;self.ctrl=False;self.alt=False
        self.last_scroll=0;self.started=0;self.seen=False;self.proc=None;self.baseline=set();self.dragging=False
        self.tools={str(i):p for i,p in enumerate(PANELS) if shutil.which(p[2][0])}
        exports=(Path.home()/'.local/share/flatpak/exports',Path('/var/lib/flatpak/exports'))
        for name,detail,app in FLATPAKS:
            if any((folder/'share/applications'/(app+'.desktop')).is_file() for folder in exports):
                self.tools[app]=(name,detail,['flatpak','run','--env=GDK_BACKEND=x11',app])
        self.modules={};self.loading=False
        self.target_window=None;self.target_class='';self.app=False;self.patience=10

    def useful(self):
        """The desktop programs for what the Control Center does not do itself: [(key, (name, detail, command))]."""
        return sorted(((k,p) for k,p in self.tools.items() if p[0] not in COVERED),key=lambda kp:kp[1][0].casefold())

    def panels(self):
        """All of them, also every KDE panel, once per name: for the search."""
        seen={}
        for key,panel in [*self.useful(),*self.tools.items(),*self.modules.items()]: seen.setdefault(panel[0].casefold(),(key,panel))
        return list(seen.values())

    def discover(self):
        if self.modules or self.loading: return
        self.loading=True
        def read():
            panels={}
            try:
                result=subprocess.run(['kcmshell6','--list'],capture_output=True,text=True,timeout=10)
                for line in result.stdout.splitlines():
                    name,sep,description=line.partition(' - ')
                    module=name.strip()
                    if sep and module.startswith('kcm_') and description.strip():
                        entry=GLib.KeyFile()
                        try:
                            entry.load_from_data_dirs('applications/'+module+'.desktop',GLib.KeyFileFlags.NONE)
                            title=entry.get_locale_string('Desktop Entry','Name',None)
                        except GLib.Error: title=description.strip()
                        panels[module]=(title,description.strip(),['kcmshell6',module])
            except (OSError,subprocess.TimeoutExpired): pass
            GLib.idle_add(self.discovered,panels)
        threading.Thread(target=read,daemon=True).start()

    def discovered(self,panels):
        self.loading=False
        self.modules=dict(sorted(panels.items(),key=lambda item:item[1][0].casefold()))
        self.ui.area.queue_draw()

    def shortcuts(self):
        rows=[]
        for key,(name,detail,command) in self.tools.items():
            if 'kcm_bluetooth' in command and not any(Path('/sys/class/bluetooth').glob('hci[0-9]*')):
                detail='No Bluetooth adapter detected'
            rows.append((name,detail,'os-'+key))
        return rows

    def devices(self):
        if self.keyboard is None:
            keys={v for k,v in E.ecodes.items() if k.startswith('KEY_') and isinstance(v,int) and 0<v<256}
            self.keyboard=UInput({E.EV_KEY:sorted(keys)},name='Omnix OS keyboard',phys='omnix/keyboard')
        if self.pointer is None:
            self.pointer=UInput({E.EV_KEY:[E.BTN_LEFT,E.BTN_RIGHT,E.BTN_MIDDLE],E.EV_REL:[E.REL_X,E.REL_Y,E.REL_WHEEL,E.REL_HWHEEL]},
                               name='Omnix OS pointer',phys='omnix/pointer')

    def open_app(self,name,argv,wm_class='',ok=False):
        """Start an installed program; the pad drives it like a settings window, and Guide comes back."""
        if not ok and not self.ui.shell.may_open(name,lambda: self.open_app(name,argv,wm_class,True)): return
        command=[w for w in argv if not w.startswith('-')]
        guess=wm_class or (command[-1].rsplit('.',1)[-1] if 'flatpak' in argv[0] or argv[0].endswith('/launch') else Path(argv[0]).name)
        # its own scope: the launcher must not take the program along when it restarts
        self.open(None,(name,'',['systemd-run','--user','--scope','--quiet','--collect',*argv]),guess)

    def open(self,key,program=None,wm_class=''):
        self.app=bool(program);self.patience=30 if program else 10
        try:
            self.devices();self.baseline={row.split()[0] for row in self.ui.window_list()}
            self.started=time.monotonic();self.seen=False
            env=dict(os.environ,QT_QPA_PLATFORM='xcb',GDK_BACKEND='x11')
            if program: env.update(ELECTRON_OZONE_PLATFORM_HINT='x11',MOZ_ENABLE_WAYLAND='0')
            panel=program or self.tools.get(key) or self.modules[key]
            self.target_window=None
            self.target_class=wm_class.casefold() if program else (panel[2][-1].rsplit('.',1)[-1] if panel[2][0]=='flatpak' else panel[2][0]).casefold()
            self.proc=subprocess.Popen(panel[2],env=env,start_new_session=True)
        except OSError as ex: self.ui.message('Could not open settings: '+str(ex));return
        self.ui.auto_key=None;self.ui.overlay=None;self.ui.external='settings';self.ui.window.hide()
    def watch(self):
        if self.panel: return
        wins=[s for s in self.ui.window_list() if 'omnix.' not in s.casefold()]
        visible={s.split()[0] for s in wins}
        if self.target_window in visible: return
        matching=[s.split()[0] for s in wins if self.target_class in s.split()[2].casefold()]
        fresh=[s.split()[0] for s in wins if s.split()[0] not in self.baseline]
        if matching or fresh:
            self.seen=True;self.target_window=(matching or fresh)[-1]
            if matching:
                subprocess.run(['wmctrl','-ir',self.target_window,'-b','add,maximized_vert,maximized_horz'],check=False)
        elif self.seen or (time.monotonic()-self.started>self.patience and self.proc.poll() is not None): self.leave()
    def leave(self):
        if self.dragging: self.drag()
        desktop=self.ui.external=='desktop'
        if not desktop and self.target_window and self.target_window in {s.split()[0] for s in self.ui.window_list()}:
            subprocess.run(['xdotool','windowminimize',self.target_window],check=False)
        self.hide_keyboard();self.ui.restore()
        if desktop: self.ui.menu('center')
        elif self.app: self.ui.shell.go(self.ui.shell.page)
        else: self.ui.shell.open_place('expert')

    def press(self,code,mods=()):
        for key in mods: self.keyboard.write(E.EV_KEY,key,1)
        self.keyboard.write(E.EV_KEY,code,1);self.keyboard.syn();self.keyboard.write(E.EV_KEY,code,0)
        for key in reversed(mods): self.keyboard.write(E.EV_KEY,key,0)
        self.keyboard.syn()
    def click(self,which):
        self.pointer.write(E.EV_KEY,which,1);self.pointer.syn();self.pointer.write(E.EV_KEY,which,0);self.pointer.syn()
    def drag(self):
        self.dragging=not self.dragging
        self.pointer.write(E.EV_KEY,E.BTN_LEFT,int(self.dragging));self.pointer.syn()
    def motion(self,axes):
        def speed(v):
            return 0 if abs(v)<.18 else (1 if v>0 else -1)*max(1,round((abs(v)-.18)**1.7*47))
        x,y,rx,ry=axes
        for code,delta in [(E.REL_X,speed(x)),(E.REL_Y,speed(y))]:
            if delta: self.pointer.write(E.EV_REL,code,delta)
        if max(abs(rx),abs(ry))>.48 and time.monotonic()>self.last_scroll+.11:
            if abs(ry)>=abs(rx): self.pointer.write(E.EV_REL,E.REL_WHEEL,-1 if ry>0 else 1)
            else: self.pointer.write(E.EV_REL,E.REL_HWHEEL,1 if rx>0 else -1)
            self.last_scroll=time.monotonic()
        self.pointer.syn()

    def hide_keyboard(self):
        if self.panel: self.panel.destroy();self.panel=None
        self.shift=self.ctrl=self.alt=False
    def layout(self):
        return SYMBOLS if self.symbols else BASE
    def display_key(self,k):
        if self.shift and len(k)==1:
            if k.isalpha(): return k.upper()
            return next((s for s,normal in SHIFT.items() if normal==k),k)
        return k
    def show_keyboard(self):
        self.row=self.col=0;self.symbols=False
        win=Gtk.Window(type=Gtk.WindowType.TOPLEVEL);self.panel=win;win.set_title('Omnix keyboard')
        win.set_decorated(False);win.set_accept_focus(False);win.set_focus_on_map(False);win.set_keep_above(True)
        win.set_skip_taskbar_hint(True);win.set_skip_pager_hint(True);win.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        frame=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=7);frame.set_border_width(14);win.add(frame)
        frame.pack_start(Gtk.Label(label='On-screen keyboard'),False,False,0)
        self.grid=Gtk.Grid(column_spacing=5,row_spacing=4,column_homogeneous=True);frame.pack_start(self.grid,True,True,0)
        self.render_keyboard()
        win.show_all()
        monitor=Gdk.Display.get_default().get_primary_monitor() or Gdk.Display.get_default().get_monitor(0)
        a=monitor.get_geometry();w,h=win.get_size();win.move(a.x+(a.width-w)//2,a.y+a.height-h-20)
    def render_keyboard(self):
        for b in self.grid.get_children(): self.grid.remove(b)
        for i,row in enumerate(self.layout()):
            for j,key in enumerate(row):
                label=self.display_key(key);selected=(i,j)==(self.row,self.col)
                b=Gtk.Button(label=label);b.set_can_focus(False);b.set_focus_on_click(False)
                if selected: b.get_style_context().add_class('suggested-action')
                if (key=='Shift' and self.shift) or (key=='Ctrl' and self.ctrl) or (key=='Alt' and self.alt): b.set_label('• '+label)
                b.set_size_request(72,38);b.connect('clicked',lambda _,k=key:self.type_key(k));self.grid.attach(b,j,i,1,1)
        self.grid.show_all()
    def type_key(self,k):
        if k=='Done': self.hide_keyboard();return
        if k in ('Letters','Symbols'): self.symbols=k=='Symbols';self.row=self.col=0
        elif k=='Shift': self.shift=not self.shift
        elif k=='Ctrl': self.ctrl=not self.ctrl
        elif k=='Alt': self.alt=not self.alt
        else:
            glyph=self.display_key(k);base=SHIFT.get(glyph,glyph)
            name=SPECIAL.get(base) or PUNCT.get(base) or base.upper()
            mods=([E.KEY_LEFTSHIFT] if glyph in SHIFT or (len(glyph)==1 and glyph.isupper()) else [])
            if self.shift and base in ('←','↑','↓','→','Home','End','PgUp','PgDn'): mods.append(E.KEY_LEFTSHIFT)  # selects
            if self.ctrl: mods.append(E.KEY_LEFTCTRL)
            if self.alt: mods.append(E.KEY_LEFTALT)
            self.press(getattr(E,'KEY_'+name),mods)
            self.ctrl=self.alt=False
        self.render_keyboard()
    def action(self,a):
        if a in ('center','guide-home','return'): self.leave();return
        if self.panel:
            if a in ('back','steam'): self.hide_keyboard();return
            if a=='play': self.type_key(self.layout()[self.row][self.col]);return
            if a in ('left','right'): self.col=(self.col+(1 if a=='right' else -1))%len(self.layout()[self.row])
            elif a in ('up','down'):
                self.row=(self.row+(1 if a=='down' else -1))%len(self.layout());self.col=min(self.col,len(self.layout()[self.row])-1)
            elif a=='previous': self.type_key('Backspace');return
            elif a=='next': self.type_key('Space');return
            elif a in ('pageup','pagedown'): self.type_key('←' if a=='pageup' else '→');return
            elif a=='stick': self.type_key('Shift');return
            self.render_keyboard();return
        if isinstance(a,tuple) and a[0]=='motion': self.motion(a[1:]);return
        if a=='steam': self.show_keyboard()
        elif a=='stick': self.drag()
        elif a=='right-stick': self.click(E.BTN_MIDDLE)
        elif a in ('play','pagedown'): self.click(E.BTN_LEFT)
        elif a=='pageup': self.click(E.BTN_RIGHT)
        elif a in ('back','properties','consoles','previous','next','left','right','up','down','activity'):
            code={'back':E.KEY_ESC,'properties':E.KEY_TAB,'consoles':E.KEY_ENTER,'previous':E.KEY_TAB,'next':E.KEY_TAB,
                  'left':E.KEY_LEFT,'right':E.KEY_RIGHT,'up':E.KEY_UP,'down':E.KEY_DOWN,'activity':E.KEY_ENTER}[a]
            self.press(code,[E.KEY_LEFTSHIFT] if a=='previous' else [])
