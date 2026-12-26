"""Hotplug SDL-mapped gamepads, with an evdev fallback for unlisted Linux pads."""
import ctypes as C
import ctypes.util
import logging
import time
from pathlib import Path
from evdev import InputDevice, ecodes as E, list_devices
from gi.repository import GLib
import dualsense
import nintendo
import timing
from controller_slots import is_player_pad,is_virtual,scan_controllers
from guide_input import GIVE,neutral
from presses import HATS,Steps,held

# The same over Bluetooth, where some pads (8BitDo, many Android ones) have the right stick on Z/RZ and the triggers on gas/brake
BT_AXES=(E.ABS_X,E.ABS_Y,E.ABS_Z,E.ABS_RZ,E.ABS_BRAKE,E.ABS_GAS)
def axes_of(codes): return BT_AXES if E.ABS_GAS in codes and E.ABS_BRAKE in codes and E.ABS_RX not in codes else AXES
def back_buttons(vendor,active):
    """L4 and R4 of an 8BitDo pad over Bluetooth, which the kernel calls Z and C."""
    return {i for i,code in ((L4,E.BTN_Z),(R4,E.BTN_C)) if code in active} if vendor==0x2dc8 else set()

PROFILES={
 'Xbox':dict(accept='A',back='B',more='Menu',guide='Xbox',alt='X',consoles='Y',shoulder='LB / RB',page='LT / RT',view='View'),
 'PlayStation':dict(accept='×',back='○',more='Options',guide='PS',alt='□',consoles='△',shoulder='L1 / R1',page='L2 / R2',view='Create'),
 'Nintendo':dict(accept='A',back='B',more='+',guide='Home',alt='Y',consoles='X',shoulder='L / R',page='ZL / ZR',view='−'),
 # 8BitDo Ultimate 2C: reports as an Xbox pad but is printed − / + / a heart
 '8BitDo':dict(accept='A',back='B',more='+',guide='Heart',alt='X',consoles='Y',shoulder='LB / RB',page='LT / RT',view='−'),
 'Gamepad':dict(accept='South',back='East',more='Start',guide='Guide',alt='West',consoles='North',shoulder='L / R',page='LT / RT',view='Select'),
 # One Joy-Con, held sideways: what is printed on its four buttons is on its side (and arrows on the left one), so they go by
 # their place, as on the Switch itself. Only what it has: no page buttons, and Options on its L or R.
 'Joy-Con (L)':dict(accept='East',back='South',more='−',guide='Capture',alt='West',consoles='North',shoulder='SL / SR',page='',view='L'),
 'Joy-Con (R)':dict(accept='East',back='South',more='+',guide='Home',alt='West',consoles='North',shoulder='SL / SR',page='',view='R')}
ALONE=('Joy-Con (L)','Joy-Con (R)')
SWAPPED=('Nintendo',*ALONE)  # select is the button at the right, back the one at the bottom
def leave_combo(profile):
    """The two buttons that leave a game or the full-screen view when held: − and +. A Joy-Con alone: − and Capture, or + and
    Home; never L and −, which after 3 s starts the Joy-Con's own vibration test, where most of its buttons are off."""
    return frozenset({5,6} if profile in ALONE else {4,6})
def leave_names(profile):
    p=PROFILES[profile]
    return (p['more'],p['guide']) if profile in ALONE else (p['view'],p['more'])
RAW=[E.BTN_SOUTH,E.BTN_EAST,E.BTN_NORTH,E.BTN_WEST,E.BTN_SELECT,E.BTN_MODE,E.BTN_START,E.BTN_THUMBL,E.BTN_THUMBR,E.BTN_TL,E.BTN_TR,E.BTN_DPAD_UP,E.BTN_DPAD_DOWN,E.BTN_DPAD_LEFT,E.BTN_DPAD_RIGHT]
AXES=(E.ABS_X,E.ABS_Y,E.ABS_RX,E.ABS_RY,E.ABS_Z,E.ABS_RZ)

# Pads whose driver hides the back buttons (8BitDo 2C in XInput mode) can have L4/R4
# programmed on the pad to an otherwise unusable combo: both sticks + View (L4) or
# both sticks + Menu (R4). Those combos decode into virtual buttons 15 and 16.
L4,R4=15,16
PADDLE_COMBOS=((frozenset({7,8,4}),L4),(frozenset({7,8,6}),R4))

# One name for each button, on every page and every make of controller
NAMES={'accept':'Select','back':'Back','view':'Options','more':'Quick Menu','guide':'Apps','shoulder':'Tabs','move':'Move'}
# What the back buttons do, chosen in Control Center › Controllers. At first they double the Apps and Quick Menu buttons.
PADDLE_ACTIONS={'Apps':'center','Quick Menu':'quick-access','Options':'properties','Screenshot':'screenshot',
                'Mute / unmute':'mute-toggle','Performance overlay':'overlay-toggle','Volume up':'volume-up',
                'Volume down':'volume-down','Nothing':None}
PADDLE_DEFAULTS={'L4':'Apps','R4':'Quick Menu'}
def action_name(name):
    """A stored choice, which may be from before the menus got these names."""
    return {'Quick Access':'Quick Menu','Main menu':'Apps','Start':'Apps'}.get(name,name)
# The PS5 controller's own buttons, with what they can do besides
PS5_BUTTONS={dualsense.TOUCH:'press',dualsense.MUTE:'mute',dualsense.FN1:'fn1',dualsense.FN2:'fn2'}
PS5_ACTIONS={'press':{'Select':'play',**PADDLE_ACTIONS},'mute':{'Microphone':None,**PADDLE_ACTIONS},
             'fn1':PADDLE_ACTIONS,'fn2':PADDLE_ACTIONS}

# The pages that show a controller as it is used: 'trying' is its own page, 'testing' its Sensitivity page, '-value' while a value
# on it is being changed. Trying the controller out must not lead away from there: shoulder buttons, triggers and pressed sticks
# only show. The stick still goes up and down on the first page. On the second it is what is being tested: there the D-pad moves the
# menu, or SL and SR of a Joy-Con alone, which has none.
TRYING=('trying','trying-value','testing','testing-value')
ONLY_SHOWN={7,8,9,10}
def pushes(mode):
    """The ways in which a push of the stick, or a swipe, moves the menu."""
    return {'trying':('up','down'),'testing':(),'testing-value':(),'settings':()}.get(mode,('up','down','left','right'))
def has_dpad(profile,path):
    if profile in ALONE: return False
    import fits  # which needs this module
    there=fits.has(path) if path else None
    return there is None or set(fits.DIRECTIONS)<=there

def decode_paddles(pressed):
    for combo,virtual in PADDLE_COMBOS:
        if combo<=pressed: pressed=(pressed-combo)|{virtual}
    return pressed

def family(name,kind=0,vendor=0):
    n=name.casefold()
    if vendor==0x2dc8 or (kind in (0,1,2) and '8bitdo' in n): return '8BitDo'
    if kind in (3,4,7) or vendor==0x054c or any(s in n for s in ('playstation','dualshock','dualsense','ps4 controller','ps5 controller')): return 'PlayStation'
    if kind in (5,11,12,13) or vendor==0x057e or 'nintendo' in n or 'joy-con' in n: return 'Nintendo'
    if kind in (1,2) or vendor in (0x045e,0x20d6) or 'xbox' in n or 'x-box' in n: return 'Xbox'
    return 'Gamepad'

def event_path(path,hidraw=Path('/sys/class/hidraw')):
    """The event device of a pad that SDL opened as /dev/hidrawN. Without this it would be read a second time, as an unknown
    one, and every press would count twice."""
    if not path.startswith('/dev/hidraw'): return path
    for event in sorted((hidraw/Path(path).name/'device/input').glob('input*/event*')):
        if (event/'device/capabilities/abs').is_file() and (event/'device/capabilities/abs').read_text().strip()!='0': return '/dev/input/'+event.name
    return path

MAPPINGS={}  # event path -> SDL's description of the controller there: which buttons and sticks it has

class ButtonEvent(C.Structure):  # SDL_ControllerButtonEvent, as large as any SDL_Event
    _fields_=[('type',C.c_uint32),('time',C.c_uint32),('which',C.c_int32),('button',C.c_uint8),('state',C.c_uint8),('rest',C.c_uint8*42)]
BUTTON_DOWN,BUTTON_UP=0x651,0x652

class SDL:
    def __init__(self):
        self.lib=C.CDLL(ctypes.util.find_library('SDL2-2.0') or 'libSDL2-2.0.so.0')
        defs={'SDL_InitSubSystem':(C.c_int,C.c_uint32),'SDL_NumJoysticks':(C.c_int,),
              'SDL_PumpEvents':(None,),'SDL_GameControllerUpdate':(None,),
              'SDL_IsGameController':(C.c_int,C.c_int),'SDL_JoystickGetDeviceInstanceID':(C.c_int32,C.c_int),
              'SDL_GameControllerOpen':(C.c_void_p,C.c_int),'SDL_GameControllerClose':(None,C.c_void_p),
              'SDL_GameControllerGetAttached':(C.c_int,C.c_void_p),'SDL_QuitSubSystem':(None,C.c_uint32),
              'SDL_GameControllerName':(C.c_char_p,C.c_void_p),'SDL_GameControllerGetType':(C.c_int,C.c_void_p),
              'SDL_GameControllerGetVendor':(C.c_uint16,C.c_void_p),'SDL_GameControllerPath':(C.c_char_p,C.c_void_p),
              'SDL_GameControllerGetProduct':(C.c_uint16,C.c_void_p),
              'SDL_GameControllerGetButton':(C.c_uint8,C.c_void_p,C.c_int),'SDL_GameControllerGetAxis':(C.c_int16,C.c_void_p,C.c_int),
              'SDL_GameControllerMapping':(C.c_void_p,C.c_void_p),'SDL_free':(None,C.c_void_p),
              'SDL_SetHint':(C.c_int,C.c_char_p,C.c_char_p),'SDL_EventState':(C.c_uint8,C.c_uint32,C.c_int),
              'SDL_PeepEvents':(C.c_int,C.c_void_p,C.c_int,C.c_int,C.c_uint32,C.c_uint32),'SDL_FlushEvents':(None,C.c_uint32,C.c_uint32)}
        for name,(result,*args) in defs.items():
            fn=getattr(self.lib,name);fn.restype=result;fn.argtypes=args
        self.lib.SDL_SetHint(b'SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS',b'1')
        # PlayStation pads through the kernel's driver: SDL's own would name them /dev/hidrawN, which vibration, names and
        # players do not know, and would fight dualsense.py over the lights.
        # The same goes for the others, like 8BitDo over Bluetooth. Only the GameCube adapter has no driver in the kernel.
        for hint,value in ((b'SDL_JOYSTICK_HIDAPI',b'0'),(b'SDL_JOYSTICK_HIDAPI_PS4',b'0'),(b'SDL_JOYSTICK_HIDAPI_PS5',b'0'),
                           (b'SDL_JOYSTICK_HIDAPI_8BITDO',b'0'),(b'SDL_JOYSTICK_HIDAPI_GAMECUBE',b'1')): self.lib.SDL_SetHint(hint,value)
        self.lib.SDL_SetHint(b'SDL_NO_SIGNAL_HANDLERS',b'1')
        self.lib.SDL_SetHint(b'SDL_GAMECONTROLLER_USE_BUTTON_LABELS',b'0')
        if self.lib.SDL_InitSubSystem(0x2000): raise OSError('SDL gamepad initialization failed')
        # Sticks and triggers are asked for, which keeps SDL's queue of events short. Of the buttons every step counts; SDL makes
        # those of a controller from the ones of its joystick: buttons, hats, and axes for a D-pad or trigger that is one.
        for event in range(0x600,0x660): self.lib.SDL_EventState(event,int(event in (0x600,0x602,0x603,0x604,BUTTON_DOWN,BUTTON_UP)))
        self.handles={};self.steps={};self.events=(ButtonEvent*32)()

    def update(self):
        self.lib.SDL_PumpEvents();self.lib.SDL_GameControllerUpdate();now=time.monotonic()
        while (n:=self.lib.SDL_PeepEvents(self.events,32,2,BUTTON_DOWN,BUTTON_UP))>0:  # 2: take them out of the queue
            for e in self.events[:n]:
                if handle:=self.handles.get(e.which): self.steps.setdefault(handle,Steps()).heard(e.button,e.type==BUTTON_DOWN,now)
            if n<32: break
        self.lib.SDL_FlushEvents(0x600,0x65f)
    def devices(self):
        lib=self.lib; found={}
        for i in range(lib.SDL_NumJoysticks()):
            if not lib.SDL_IsGameController(i): continue
            ident=lib.SDL_JoystickGetDeviceInstanceID(i)
            if ident < 0: continue
            if ident in self.handles and not lib.SDL_GameControllerGetAttached(self.handles[ident]):
                lib.SDL_GameControllerClose(self.handles.pop(ident))
            h=self.handles.get(ident) or lib.SDL_GameControllerOpen(i)
            if not h: continue
            new=self.handles.get(ident)!=h;self.handles[ident]=h
            name=(lib.SDL_GameControllerName(h) or b'Controller').decode(errors='replace')
            path=event_path((lib.SDL_GameControllerPath(h) or b'').decode())
            vendor=lib.SDL_GameControllerGetVendor(h)
            if new and (text:=lib.SDL_GameControllerMapping(h)): MAPPINGS[path]=C.string_at(text).decode(errors='replace');lib.SDL_free(text)
            found[ident]=(name,family(name,lib.SDL_GameControllerGetType(h),vendor),vendor,path,h)
        for ident in set(self.handles)-set(found): lib.SDL_GameControllerClose(self.handles.pop(ident))
        for handle in set(self.steps)-set(self.handles.values()): del self.steps[handle]
        for path in set(MAPPINGS)-{d[3] for d in found.values()}: MAPPINGS.pop(path,None)
        return found
    def close(self):
        for handle in self.handles.values(): self.lib.SDL_GameControllerClose(handle)
        self.handles.clear()
        self.lib.SDL_QuitSubSystem(0x2000)
    def sample(self,h):
        raw=self.steps.setdefault(h,Steps()).look({i for i in range(20) if self.lib.SDL_GameControllerGetButton(h,i)},time.monotonic())
        buttons={i for i in raw if i<15}
        # Real back paddles (Elite, DualSense Edge, 8BitDo over Bluetooth): SDL 17 = upper left, 16 = upper right
        if 17 in raw: buttons.add(L4)
        if 16 in raw: buttons.add(R4)
        axes=[self.lib.SDL_GameControllerGetAxis(h,i)/32767 for i in range(6)]
        return buttons,axes

class Router:
    def __init__(self,callback):
        self.callback=callback;self.profile=None;self.state={}
    def send(self,a):
        # Default priority, not idle: a page that redraws every frame keeps the loop busy, and idle
        # callbacks would starve (the full-screen pad view once ignored every press this way).
        GLib.idle_add(self.callback,a,priority=GLib.PRIORITY_DEFAULT)
    def announce(self,ident,name,profile,path=None):
        if self.profile!=(ident,name,profile):
            self.profile=(ident,name,profile);self.send(('profile',profile,name,path))
    def mute(self,ident,pressed,axes):
        """A pad that nobody listens to now: remember what is down, so that it does not count as a press later."""
        state=self.state.setdefault(ident,{'pressed':set(),'repeat':{},'chord':None,'used':False,'guide':0})
        state.update(pressed=decode_paddles(pressed),axes=axes,chord=None,used=True,guide=0);state['repeat'].clear()
    def sample(self,ident,name,profile,pressed,axes,mode,now,path=None,extra=()):
        pressed=decode_paddles(pressed)
        state=self.state.setdefault(ident,{'pressed':set(),'repeat':{},'chord':None,'used':False,'guide':0})
        before=state['pressed'];down=pressed-before;up=before-pressed;state['pressed']=pressed
        # what the button overlay lights up, from every pad and not just the one in charge
        shown=frozenset(pressed)|{i for i,v in ((17,axes[4]),(18,axes[5])) if v>.3}|{
            i for i,v in ((13,-axes[0]),(14,axes[0]),(11,-axes[1]),(12,axes[1])) if v>.53}
        if path and shown!=state.get('shown',frozenset()):
            state['shown']=shown;self.send(('buttons',path,shown))
        if profile in ALONE:  # after 3 s of these two a Joy-Con stops telling about most of its buttons
            if {4,6}<=before and not {4,6}&pressed and 2.8<=now-state.get('both',now)<=3.4:
                self.send(('joycon-asleep','L and −' if profile=='Joy-Con (L)' else 'R and +'))
            if not {4,6}<=pressed: state.pop('both',None)
            else: state.setdefault('both',now)
        trying=mode in TRYING
        actions={0:'play',1:'back',2:'steam',3:'consoles',7:'stick',8:'right-stick',9:'previous',10:'next',11:'up',12:'down',13:'left',14:'right'}
        if profile in SWAPPED: actions.update({0:'back',1:'play'})
        previous_axes=state.get('axes',axes)
        state['axes']=axes
        if mode not in ('assignment','mapping-input','padview'):
            for i,side in ((L4,'L4'),(R4,'R4')):
                if i in down: self.send(('paddle',side))
            for i,button in PS5_BUTTONS.items():
                if i in down: self.send(('ps5-button',path,button))
                if i in up: self.send(('ps5-button',path,button+'-up'))
        if {L4,R4}&pressed: state['used']=True  # a View/Menu seen a frame early must not fire on release
        if mode=='assignment' and path and {9,10}<=pressed and {9,10}&down:
            self.send(('controller-join',path))
            return
        if down or any(abs(v)>.45 and abs(v-prev)>.12 for v,prev in zip(axes,previous_axes)):
            self.announce(ident,name,profile,path)
        if self.profile and self.profile[0]!=ident:
            state['repeat'].clear()
            return
        if trying or mode in ('mapping','mapping-input','padview'):
            snapshot = (frozenset(pressed), *(round(value * 12) for value in axes), extra)
            if snapshot != state.get('mapping-snapshot') or mode != state.get('mode'):
                self.send(('controller-state',name,profile,path,
                           frozenset(i for i in pressed if i<17) if mode=='mapping-input' else frozenset(pressed),tuple(axes)))
                state['mapping-snapshot'] = snapshot
        previous_mode = state.get('mode')
        state['mode'] = mode
        # What is still pushed or pulled when a page for trying out opens or closes was meant for the page before: it moves the menu
        # again once it was let go.
        if previous_mode not in (None,mode) and (trying or 'padview' in (previous_mode,mode) or previous_mode in TRYING):
            state['held-over']={'stick','triggers','sides'}
        over=state.setdefault('held-over',set())
        if over: over-={what for what,rest in (('stick',max(map(abs,axes[:2]))<.45),('triggers',max(axes[4:])<.45),('sides',not {9,10}&pressed)) if rest}
        if mode.startswith('testing') and previous_mode!=mode: state['dpad']=has_dpad(profile,path)
        leave=leave_combo(profile)
        if previous_mode=='padview'!=mode and leave<=pressed: state['chord']=float('inf')  # the hold that left the view is used up
        if mode=='padview':  # full-screen controller view: show everything, act on nothing
            state['repeat'].clear();state['guide']=0;state['chord']=None;state['used']=True
            return
        if mode=='mapping-input':
            state['repeat'].clear()
            if 5 in down: state['guide'] = now
            if 5 not in pressed:
                state['guide'] = 0
            elif state['guide'] and now-state['guide'] >= timing.now['home']:
                state['guide'] = 0
                self.send('mapping-back')
            if leave <= pressed:
                since = state.setdefault('mapping-exit', now)
                if now-since >= timing.now['home']:
                    state['mapping-exit'] = float('inf')
                    self.send('mapping-back')
            else:
                state.pop('mapping-exit', None)
            return
        if previous_mode=='mapping-input':
            state['used'] = bool({4,6} & pressed or {4,6} & up)
            state['guide'] = 0
        if leave<=pressed and state['chord'] is None: state['chord']=now;state['used']=True
        if state['chord'] is not None and leave<=pressed and now-state['chord']>=timing.now['game']:
            self.send('return');state['chord']=float('inf')
        if 5 in down: state['guide']=now;state['chorded']=False
        if 5 in leave and state['chord'] is not None: state['guide']=0  # it is held to leave, not to open Apps
        if 5 in pressed and (state['guide'] or state.get('chorded')):
            # Guide + button shortcuts work everywhere, including inside games
            for button,name in ((0,'quick-access'),(11,'volume-up'),(12,'volume-down'),(2,'screenshot'),
                                (3,'overlay-toggle'),(1,'mute-toggle')):
                if button in down:
                    self.send(name);state['guide']=0;state['chorded']=True;down=down-{button}
            if state.get('chorded'):
                pressed=pressed-{0,1,2,3,11,12}
        if 5 not in pressed: state['chorded']=False
        if 5 in up and state['guide']:
            self.send('center' if now-state['guide']<timing.now['home'] else 'guide-home');state['guide']=0
        if not state['used']:
            if 6 in up: self.send('activity')    # + : the Quick Menu
            if 4 in up: self.send('properties')  # − : options
        if not (({4,6}|leave)&pressed): state['chord']=None;state['used']=False
        for i in down:
            if i in actions and i<11 and not (trying and i in ONLY_SHOWN): self.send(actions[i])
        for i in up:
            if actions.get(i) in ('play','back','steam','consoles'): self.send(actions[i]+'-up')  # ends a hold
        holds={actions[i] for i in pressed if 11<=i<=14}
        for v,neg,pos in ((axes[0],'left','right'),(axes[1],'up','down')):
            if abs(v)>.53 and 'stick' not in over and (pos if v>0 else neg) in pushes(mode): holds.add(pos if v>0 else neg)
        if mode.startswith('testing') and not state['dpad'] and 'sides' not in over:
            holds|={way for i,way in ({9:'left',10:'right'} if mode=='testing-value' else {9:'up',10:'down'}).items() if i in pressed}
        if mode=='settings' and max(abs(v) for v in axes[:4])>.18:
            self.send(('motion',*axes[:4]))
        for v,a in zip(axes[4:],('pageup','pagedown')):
            if v>.56 and 'triggers' not in over and not trying: holds.add(a)
        since=state.setdefault('since',{})
        deep=max(abs(axes[0]),abs(axes[1]))>.92
        for a in holds:
            if mode=='settings' and a in ('pageup','pagedown') and a in state['repeat']: continue
            if now>=state['repeat'].get(a,0):
                self.send(a)
                if a not in state['repeat']:
                    since[a]=now;gap=timing.now['repeat']
                else:
                    held=now-since.get(a,now)  # accelerate the longer a direction is held
                    gap=(.13 if held<.9 else .085 if held<2 else .055)*timing.now['speed']
                    if deep and a in ('up','down','left','right'): gap*=.8
                state['repeat'][a]=now+gap
        for a in set(state['repeat'])-holds:
            del state['repeat'][a];since.pop(a,None)

def raw_sample(dev):
    # asked for one by one: what capabilities() says about them is from the moment the pad was opened
    values={axis:dev.absinfo(axis) for axis in dev.capabilities(absinfo=False).get(E.EV_ABS,[]) if axis in (*AXES,*BT_AXES,*HATS)}
    active,hats=held(dev,{a:values[a].value for a in HATS if a in values})
    pressed={i for i,code in enumerate(RAW) if code in active}
    pressed|=back_buttons(dev.info.vendor,active)
    axes=[]
    for idx,a in enumerate(axes_of(values)):
        info=values.get(a)
        n=(info.value-info.min)/max(1,info.max-info.min) if info else (.5 if idx<4 else 0)
        axes.append(n*2-1 if idx<4 else n)
    for a,lo,hi in ((E.ABS_HAT0X,13,14),(E.ABS_HAT0Y,11,12)):
        if way:=hats.get(a): pressed.add(lo if way<0 else hi)
    return pressed,axes

class Holder:
    """Exclusive use of the pads while a menu lies over a running game.

    Once grabbed, the kernel stops sending the pad's events to everyone else, the game included. Grabbing and letting
    go both wait for a moment with nothing pressed, so the game never sees a button that stays down."""
    def __init__(self): self.devs={}
    @staticmethod
    def read(dev,profile):
        there=dev.capabilities(absinfo=False).get(E.EV_ABS,[])
        active,hats=held(dev,{a:dev.absinfo(a).value for a in HATS if a in there})
        pressed={i for i,code in enumerate(RAW) if code in active}
        if profile in ('PlayStation','Nintendo'):  # these drivers name the left and top buttons the other way round
            pressed={{2:3,3:2}.get(i,i) for i in pressed}
        pressed|=back_buttons(dev.info.vendor,active)
        axes=[]
        for idx,a in enumerate(axes_of(there)):
            try: info=dev.absinfo(a)
            except OSError: axes.append(0);continue
            n=(info.value-info.min)/max(1,info.max-info.min)
            axes.append(n*2-1 if idx<4 else n)
        for a,lo,hi in ((E.ABS_HAT0X,13,14),(E.ABS_HAT0Y,11,12)):
            if way:=hats.get(a): pressed.add(lo if way<0 else hi)
        return pressed,axes
    def sample(self,wanted,path,profile,fallback,strict=False):
        """strict (with the Guide switched on): look again after taking a pad, and give it back only with its sticks and
        triggers at rest as well."""
        if nintendo.kind(path): return self.sample_switch(wanted,path,fallback,strict)
        dev=self.devs.get(path)
        if not dev:
            buttons,axes=fallback()
            if wanted and not buttons and max(map(abs,axes))<.3 and path.startswith('/dev/input/event'):
                try:
                    dev=InputDevice(path);dev.grab()
                    if strict and not neutral(*self.read(dev,profile)): dev.close()  # pressed in this very moment: the game heard it, so it has to hear the end too
                    else: self.devs[path]=dev
                except (OSError,SystemError):
                    if dev: dev.close()
            return buttons,axes
        try: buttons,axes=self.read(dev,profile)
        except (OSError,SystemError):
            self.drop(path);return fallback()
        if not wanted and (neutral(buttons,axes,GIVE) if strict else not buttons): self.drop(path)
        return buttons,axes
    def sample_switch(self,wanted,path,fallback,strict):
        """A Switch controller is grabbed half by half. Its state can still be asked for while it is grabbed, so it is always
        read the same way."""
        buttons,axes=fallback()
        grab=self.devs.get(path)
        if wanted and not grab and not buttons and max(map(abs,axes))<.3:
            grab=Grab(nintendo.halves(path))
            if grab.ok and (not strict or neutral(*fallback())): self.devs[path]=grab
            else: grab.close()
        elif not wanted and grab and (neutral(buttons,axes,GIVE) if strict else not buttons): self.drop(path)
        return buttons,axes
    def drop(self,path):
        dev=self.devs.pop(path,None)
        if dev: dev.close()  # closing ends the grab
    def close(self):
        for path in list(self.devs): self.drop(path)

class Grab:
    """Both halves of a pair of Joy-Cons, taken from everyone else together."""
    def __init__(self,paths):
        self.devs=[];self.ok=True
        for p in paths:
            try:
                d=InputDevice(p);d.grab();self.devs.append(d)
            except (OSError,SystemError):
                self.ok=False
        if not self.ok: self.close()
    def close(self):
        for d in self.devs:
            try: d.close()
            except OSError: pass
        self.devs=[]

def switch_extras(path,mode):
    """How a Switch controller is held, for the pictures that show it, only while a page shows it live."""
    if mode not in ('padview','mapping','trying','trying-value'): return ()
    return tuple(round(v*200) for q in nintendo.state(path)['turned'] if q for v in q)

def ps5_extras(router,ident,path,profile,buttons,mode,front):
    """What the standard mapping leaves out of a PS5 pad: (buttons with its extra ones, a snapshot of touch and motion).
    A swipe on the touchpad moves around while a menu is in front."""
    pad=dualsense.get(path) if profile=='PlayStation' else None
    if not pad: return buttons,()
    menus=front()
    pad.hold_touchpad(menus)
    state=pad.read()
    if not state: return buttons,()
    steps=pad.swipe.feed(state['touches'])
    if steps and pad.swipes and menus and mode in ('library','mapping',*TRYING) and router.profile and router.profile[0]==ident:
        for step in steps:
            if step in pushes(mode): router.send(step)
    extra=tuple((round(x*60),round(y*34)) for _,x,y in state['touches'])+tuple(round(v*30) for v in dualsense.tilt(state['accel']))
    return buttons|{i for i in state['pressed'] if i>=15},extra

def poll_pads(router,mode,reopen,raw,sdl,holder,hold,front,lease=None,switch=None):
    """lease: guide_input.Lease, the Guide's way to the pads. Without it, or while it is not asked for anything, all is as before.
    switch: {path: nintendo.Source}, the Switch controllers, read here without SDL; two Joy-Cons together are one of them."""
    devices={};scan=0;switch={} if switch is None else switch;names={};gestures=nintendo.Gestures()
    taking=lambda: hold() or lease is not None and lease.wanted()
    while not reopen.is_set():
        now=time.monotonic()
        if sdl: sdl.update()
        if now>=scan+(.3 if lease and lease.busy() else 0):  # looking for new pads takes a while: not while they change hands
            found=sdl.devices() if sdl else {}
            matched={d[3] for d in found.values()}
            devices={i:d for i,d in found.items()
                     if not is_virtual(d[2],sdl.lib.SDL_GameControllerGetProduct(d[-1])) and not is_player_pad(d[3]) and not nintendo.kind(d[3])}
            available=set(list_devices())-matched
            for p in set(raw)-available:
                raw.pop(p).close()
                router.state.pop(p,None)
            for p in available-set(raw):
                if is_player_pad(p) or nintendo.kind(p): continue  # never to be opened while its game may be shaking it
                d=None
                try:
                    d=InputDevice(p)
                    if E.BTN_SOUTH in d.capabilities().get(E.EV_KEY,[]) and not is_virtual(d.info.vendor,d.info.product): raw[p]=d
                except (OSError,SystemError):
                    pass
                finally:
                    if d is not None and p not in raw: d.close()
            try: now_switch={c.path:c for c in scan_controllers() if nintendo.kind(c.path)}
            except OSError: now_switch={}
            for p in set(switch)-set(now_switch):
                switch.pop(p).close();router.state.pop(p,None)
            for p,c in now_switch.items():
                names[p]=c.name
                if p not in switch:
                    try: switch[p]=nintendo.Source(p)
                    except (OSError,SystemError): continue
            nintendo.keep(switch)
            present=set(devices)|set(raw)|set(switch)
            dualsense.keep({d[3] for d in devices.values()}|set(raw))
            for old in set(router.state)-present: del router.state[old]
            if not present and router.profile is not None:
                router.profile=None
                router.send(('controller-removed',))
            scan=now+1
        physical=any(d[2]!=0x28de for d in devices.values()) or any(d.info.vendor!=0x28de for d in raw.values())
        for ident,(name,profile,vendor,path,h) in devices.items():
            if physical and vendor==0x28de: continue
            if router.profile is None or router.profile[0] not in (set(devices)|set(raw)|set(switch)): router.announce(ident,name,profile,path)
            buttons,axes=holder.sample(taking(),path,profile,lambda: sdl.sample(h),bool(lease and lease.strict))
            if lease and lease.muted(path): router.mute(ident,buttons,axes);continue
            buttons,extra=ps5_extras(router,ident,path,profile,buttons,mode(),front)
            router.sample(ident,name,profile,buttons,axes,mode(),now,path,extra)
        for p,d in list(raw.items()):
            if physical and d.info.vendor==0x28de: continue
            try:
                profile=family(d.name,vendor=d.info.vendor)
                buttons,axes=holder.sample(taking(),p,profile,lambda: raw_sample(d),bool(lease and lease.strict))
            except (OSError,SystemError):
                # Some python-evdev ioctls raise SystemError when a pad vanishes.
                raw.pop(p).close()
                router.state.pop(p,None)
                continue
            if lease and lease.muted(p): router.mute(p,buttons,axes);continue
            if router.profile is None or router.profile[0] not in (set(devices)|set(raw)|set(switch)): router.announce(p,d.name,profile,p)
            buttons,extra=ps5_extras(router,p,p,profile,buttons,mode(),front)
            router.sample(p,d.name,profile,buttons,axes,mode(),now,p,extra)
        for p,src in list(switch.items()):
            try: buttons,axes=holder.sample(taking(),p,'Nintendo',src.sample,bool(lease and lease.strict))
            except (OSError,SystemError):
                switch.pop(p).close();router.state.pop(p,None);holder.drop(p)
                continue
            if lease and lease.muted(p): router.mute(p,buttons,axes);continue
            if router.profile is None or router.profile[0] not in (set(devices)|set(raw)|set(switch)): router.announce(p,names.get(p,'Switch controller'),nintendo.layout(p),p)
            router.sample(p,names.get(p,'Switch controller'),nintendo.layout(p),buttons,axes,mode(),now,p,switch_extras(p,mode()))
        for event in gestures.feed(switch,now): router.send(('joycon',*event))
        if lease: lease.report(holder.devs,{d[3] for d in devices.values()}|set(raw)|set(switch))
        reopen.wait(.008 if lease and lease.busy() else .027)

def listen(callback,mode,reopen,hold=lambda: False,front=lambda: True,lease=None):
    while True:
        reopen.clear()
        raw={};sdl=None;holder=Holder();switch={}
        try:
            try: sdl=SDL()
            except (AttributeError,OSError): pass
            poll_pads(Router(callback),mode,reopen,raw,sdl,holder,hold,front,lease,switch)
        except Exception:
            logging.exception('Controller reader failed; reopening input devices')
            reopen.wait(1)
        finally:
            holder.close();dualsense.keep(());nintendo.keep(())
            for pad in raw.values(): pad.close()
            for pad in switch.values(): pad.close()
            if sdl: sdl.close()
