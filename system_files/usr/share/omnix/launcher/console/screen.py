"""Draw the ten-foot interface in logical coordinates, scaled to the display."""
from pathlib import Path
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import math
import cairo
import gi
gi.require_version('Gtk','3.0')
gi.require_version('PangoCairo','1.0')
from gi.repository import Gdk, GdkPixbuf, GLib, Pango, PangoCairo
from library_screens import paint_favorites
import shell_paint
from shell import PAGES as SHELL_PAGES

class Screen:
    def __init__(self, owner):
        self.ui = owner
        self.pics = OrderedDict()
        self.pending = set()
        self.sized = {}  # pictures at the size they are drawn
        self.work = ThreadPoolExecutor(max_workers=4,thread_name_prefix='art')
        self.hits = []
        self.live_hints = True    # the prompts being painted belong to what has the focus
        self.tagged = False       # the controllers are already on this frame's button overlay
        self.font = 'Cantarell'
        self.tscale = self.radius = 1.0
        self.theme_version = None
        self.scene = None  # (key, surface, hits) while a drawer slides
        self.glow = None  # (key, surface): the background of the full-screen controller view
        self.icons = Path.home()/'.local/share/omnix-emulators/library/ES-DE/themes/ps5-menu-es-de/_inc/system/icons'

    SIZED_MOST=40<<20  # bytes

    def pic(self,path,large):
        if not path: return None
        key = (path,large)
        if key in self.pics:
            self.pics.move_to_end(key)
            return self.pics[key]
        if key not in self.pending:
            self.pending.add(key)
            def load():
                try:
                    value = GdkPixbuf.Pixbuf.new_from_file_at_scale(path,1440 if large else 360,900 if large else 360,True)
                except (GLib.Error,OSError): value=None
                GLib.idle_add(self.loaded,key,value)
            self.work.submit(load)
        return None

    def loaded(self,key,value):
        self.pending.discard(key);self.scene=None
        self.pics[key]=value
        while len(self.pics)>60 or sum(k[1] for k in self.pics)>5:
            _,gone=self.pics.popitem(last=False)
            for k in [k for k,v in self.sized.items() if v[0] is gone]: del self.sized[k]
        self.ui.area.queue_draw()
        return False

    def source(self,col): self.c.set_source_rgba(*col)

    def box(self,x,y,w,h,r,col,stroke=0):
        c=self.c
        r=max(0,min(r*self.radius,w/2,h/2))
        c.new_path()
        if r<.5:
            c.rectangle(x,y,w,h)
            if col:
                self.source(col)
                if stroke: c.set_line_width(stroke); c.stroke()
                else: c.fill()
            return
        for a,b,t in ((x+w-r,y+r,-90),(x+w-r,y+h-r,0),(x+r,y+h-r,90),(x+r,y+r,180)):
            c.arc(a,b,r,math.radians(t),math.radians(t+90))
        c.close_path()
        if col:
            self.source(col)
            if stroke: c.set_line_width(stroke); c.stroke()
            else: c.fill()

    def text(self,s,x,y,w,size,bold=False,col=None,lines=1):
        layout=PangoCairo.create_layout(self.c)
        font=Pango.FontDescription.from_string(self.font+(' Bold' if bold else ''))
        font.set_absolute_size(size*self.tscale*Pango.SCALE)
        layout.set_font_description(font)
        layout.set_width(round(w*Pango.SCALE))
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_ellipsize(Pango.EllipsizeMode.END)
        layout.set_height(-lines)
        layout.set_text(s or '',-1)
        self.source(col or shell_paint.WHITE)
        self.c.move_to(x,y);PangoCairo.show_layout(self.c,layout)

    def image(self,p,x,y,w,h,r=0,contain=False,rise=.5):
        """rise: which part of a picture that is too tall is kept, 0 the top, 1 the bottom."""
        if not p or w<=0 or h<=0: return
        c=self.c;c.save()
        self.box(x,y,w,h,r,None);c.clip()
        pw,ph=p.get_width(),p.get_height()
        ratio=(min if contain else max)(w/pw,h/ph)
        if contain: x,y,w,h=x+(w-pw*ratio)/2,y+(h-ph*ratio)*rise,pw*ratio,ph*ratio
        scale=c.get_matrix().xx  # to the pixels of the screen
        picture=self.at_size(p,max(1,round(w*scale)),max(1,round(h*scale)),contain,rise)
        left,top=c.user_to_device(x,y);c.identity_matrix()
        c.set_source_surface(picture,round(left),round(top));c.paint();c.restore()

    def at_size(self,p,w,h,contain,rise):
        """The picture at the size it has on the screen. Scaling takes most of the time of a frame, so the results are kept."""
        key=(id(p),w,h,contain,rise);kept=self.sized.pop(key,None)
        if not kept or kept[0] is not p:
            surface=cairo.ImageSurface(cairo.FORMAT_ARGB32,w,h);c=cairo.Context(surface)
            pw,ph=p.get_width(),p.get_height();sx,sy=w/pw,h/ph
            if not contain: sx=sy=max(sx,sy)
            c.translate((w-pw*sx)/2,(h-ph*sy)*rise);c.scale(sx,sy)
            Gdk.cairo_set_source_pixbuf(c,p,0,0);c.get_source().set_extend(cairo.Extend.PAD);c.paint()
            kept=(p,surface)
        self.sized[key]=kept  # the last one used goes last
        total=sum(a[2]*a[1]*4 for a in self.sized)
        while total>self.SIZED_MOST and len(self.sized)>1:
            old=next(iter(self.sized));total-=old[1]*old[2]*4;del self.sized[old]
        return kept[1]

    def gradient(self,x0,y0,x1,y1,stops):
        g=cairo.LinearGradient(x0,y0,x1,y1)
        for t,color in stops: g.add_color_stop_rgba(t,*color)
        self.c.set_source(g);self.c.paint()

    def shade(self,x,y,w,h):
        self.c.save();self.c.rectangle(x,y,w,h);self.c.clip()
        self.gradient(x,y,x,y+h,[(0,(.03,.05,.10,0)),(1,(.015,.025,.048,1))]);self.c.restore()

    def hit(self,x,y,w,h,action): self.hits.append((x,y,w,h,action))

    def glyph(self,kind,x,y,size,col=(.91,.95,.99,1)):
        c=self.c;c.save();c.new_path();c.translate(x,y);c.scale(size/24,size/24)
        self.source(col);c.set_line_width(1.8);c.set_line_join(cairo.LINE_JOIN_ROUND);c.set_line_cap(cairo.LINE_CAP_ROUND)
        def line(points):
            c.move_to(*points[0])
            for point in points[1:]: c.line_to(*point)
            c.stroke()
        if kind=='home':
            line([(2,11),(12,3),(22,11)]);line([(5,10),(5,21),(10,21),(10,15),(14,15),(14,21),(19,21),(19,10)])
        elif kind=='activity':
            line([(12,2),(12,16)]);line([(6,11),(12,17),(18,11)]);line([(3,17),(3,21),(21,21),(21,17)])
        elif kind=='settings':
            for i in range(8):
                c.save();c.translate(12,12);c.rotate(i*math.pi/4);line([(0,-10),(0,-7)]);c.restore()
            for r in (7.5,2.8): c.arc(12,12,r,0,2*math.pi);c.stroke()
        elif kind=='power':
            c.arc(12,13,8,-.32*math.pi,1.32*math.pi);c.stroke();line([(12,2),(12,13)])
        elif kind=='switcher':
            self.box(2,4,16,13,2,col,1.7);line([(6,21),(22,21),(22,8)])
        elif kind=='desktop':
            self.box(2,3,20,14,2,col,1.7);line([(12,17),(12,21)]);line([(7,21),(17,21)])
        elif kind in ('refresh','game-cards'):
            c.arc(12,12,8,.2,5.5);c.stroke();line([(18,3),(18,8),(13,8)])
        elif kind=='steam':
            c.arc(16,8,5,0,2*math.pi);c.stroke();c.arc(7,17,3,0,2*math.pi);c.stroke();line([(1,13),(6,15)]);line([(10,17),(17,13)]);line([(7,14),(12,7)])
        elif kind=='local-disk':
            self.box(2,6,20,12,3,col,1.7);c.arc(17,12,1.6,0,2*math.pi);c.fill();line([(5,12),(12,12)])
        elif kind=='star':
            c.move_to(12,1.5)
            for i in range(1,10):
                r=10.5 if i%2==0 else 4.4;a=-math.pi/2+i*math.pi/5
                c.line_to(12+r*math.cos(a),12.5+r*math.sin(a))
            c.close_path();c.fill()
        else:
            for i in range(3): c.arc(4+i*8,12,1.6,0,2*math.pi);c.fill()
        c.restore()

    def paint(self,widget,c):
        self.c=c;self.hits=[];a=widget.get_allocation()
        self.scale=min(a.width/1280,a.height/720);self.origin=((a.width-1280*self.scale)/2,(a.height-720*self.scale)/2)
        ui=self.ui;t=ui.shell.theme
        if self.theme_version!=(id(t.data),t.version):
            self.theme_version=(id(t.data),t.version)
            self.font=t['font'];self.tscale=t['text_scale'];self.radius=t['radius']
            shell_paint.apply_theme(t)
        self.live_hints=True;self.tagged=False
        hud=ui.hud_on and widget is ui.hud_area
        backdrop=widget is ui.main_area and ui.splash.now  # below a game: painting it must not open a page over the game
        if not hud and not backdrop and ui.overlay is None: ui.overlay=ui.shell.page
        ui.shell.step_drawers()
        if hud:  # over a running game: only the drawers, on a see-through window
            self.scene=None
            c.save();c.set_operator(cairo.OPERATOR_CLEAR);c.paint();c.restore()
            c.translate(*self.origin);c.scale(self.scale,self.scale)
            if ui.overlay is None and not ui.shell.drawers_moving: GLib.idle_add(ui.hud_gone)
        elif backdrop:
            self.scene=None
            c.set_source_rgb(*t['bg_bottom']);c.paint();c.translate(*self.origin);c.scale(self.scale,self.scale)
            shell_paint.paint_splash(self,ui.splash);return False
        elif ui.shell.drawers_moving or ui.hold and ui.overlay in ('center','quick','guide'): self.paint_still(c,a)
        else:
            self.scene=None;self.paint_under(c)
        shell_paint.paint_top(self)
        if ui.notice and ui.overlay!='textentry':
            w=min(700,shell_paint.measure(self,ui.notice,16,True)+40)
            # left when a panel is open on the right, so that it never covers its controls
            x=52 if ui.overlay in ('quick','guide','pick','properties','launch-mode','launch-default','launch-default-title','card-details','card-matches','edit-meta','activity') else 1228-w
            self.box(x,612,w,48,16,shell_paint.PANEL);self.box(x,612,5,48,2,shell_paint.ACCENT)
            self.text(ui.notice,x+20,626,w-30,16,True,shell_paint.WHITE)
        return False

    def paint_under(self,c):
        """Everything below the drawers: the page, or a classic screen over it."""
        ui=self.ui;t=ui.shell.theme
        self.c=c;c.set_source_rgb(*t['bg_bottom']);c.paint();c.translate(*self.origin);c.scale(self.scale,self.scale)
        if ui.overlay in SHELL_PAGES: shell_paint.paint(self)
        else:
            if ui.overlay in ui.SHEETS: shell_paint.paint_base(self)
            self.overlay()

    def paint_still(self,c,a):
        """The same from a snapshot, so that a sliding drawer keeps the full frame rate over heavy artwork."""
        key=(self.ui.focus_signature(),self.theme_version,a.width,a.height)
        if not self.scene or self.scene[0]!=key:
            surface=c.get_target().create_similar(cairo.CONTENT_COLOR,a.width,a.height)
            self.paint_under(cairo.Context(surface))
            self.scene=(key,surface,self.hits)
        c.set_source_surface(self.scene[1],0,0);c.paint()
        self.hits=list(self.scene[2])
        if self.ui.shell.anim_id: self.scene=None  # the page itself is moving too
        self.c=c;c.translate(*self.origin);c.scale(self.scale,self.scale)

    def overlay(self):
        """What is neither a shell page nor a drawer: Favorites and a game's sheets."""
        ui=self.ui;kind=ui.overlay
        if kind=='favorites':
            self.hits=[];paint_favorites(self)
        else: shell_paint.paint_sheet(self)
