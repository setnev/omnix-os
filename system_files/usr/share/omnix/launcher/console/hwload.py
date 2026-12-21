"""Work with a known answer, for the hardware test. A process of its own, without rights:

    python3 hwload.py [KIND] [SECONDS]      prints a line of JSON after every round: {"round", "errors", "rate"}

KIND: check   whole numbers and small fractions, compared with what the processor worked out before; finds wrong answers
      heavy   as much heat as the graphics can make: calculation in all units while 128 MB of memory is read, compared and
              written again; for the cooling
      draw    triangles on a picture that nobody sees, every dot compared; games draw, and drawing takes other parts of the chip
      cpu     every processor thread, for the most heat from the other half of the chip
      play    a quarter of the threads, about what a demanding game keeps busy
A part that is run too fast, with too little voltage or that is broken gives another answer. Which graphics units take part can
be limited with AMD_CU_MASK, see units.py."""
import ctypes as C
import hashlib
import json
import os
import sys
import threading
import time

LOOPS = 1500
GROUPS = 128, 96
STEP = '''
    v^=v<<13;v^=v>>17;v^=v<<5;v=v*1664525u+1013904223u;
    f=f*5.0+float(v&255u);f=f-4096.0*floor(f/4096.0);'''
CHECK = '''#version 310 es
layout(local_size_x=64) in;
layout(std430,binding=0) readonly buffer Want{uvec2 want[64];};
layout(std430,binding=1) buffer Found{uint errors;uint first;};
void main(){
  uint i=gl_LocalInvocationIndex,v=i*2654435761u+1u;float f=float(i);
  for(int n=0;n<LOOPS;n++){STEP}
  if(v!=want[i].x||uint(f)!=want[i].y){atomicAdd(errors,1u);}
}'''
WORDS, HEAVY_GROUPS = 1 << 25, (128, 64)   # 2^19 invocations with 64 words each
HEAVY = '''#version 310 es
layout(local_size_x=64) in;
layout(std430,binding=0) buffer Same{uvec4 same[64];};
layout(std430,binding=1) buffer Found{uint errors;uint first;};
layout(std430,binding=2) buffer Big{uint big[];};
uniform uint before,after,begin;
void main(){
  uint l=gl_LocalInvocationIndex,id=(gl_WorkGroupID.y*128u+gl_WorkGroupID.x)*64u+l,wrong=0u;
  vec4 a=vec4(l,l+1u,l+2u,l+3u)*.01,b=a.yzwx+.5,c=a.zwxy+.25,d=a.wxyz+.125;
  for(uint n=0u;n<64u;n++){
    uint at=id+n*524288u,w=at*2654435761u;
    if(begin==0u)wrong|=big[at]^(w^before);
    big[at]=w^after;
    for(int m=0;m<DENSE;m++){
      a=a*.9993+b*.0007;b=b*.9991+c*.0009;c=c*.9989+d*.0011;d=d*.9987+a*.0013;
    }
  }
  uvec4 r=floatBitsToUint(a+b+c+d);
  if(begin==1u){if(gl_WorkGroupID.x+gl_WorkGroupID.y==0u)same[l]=r;}
  else if(wrong!=0u||r!=same[l])atomicAdd(errors,1u);
}'''
DENSE = 24
SIZE, LAYERS, DOT_LOOPS = (1920, 1080), 12, 48
VERTEX = '''#version 310 es
void main(){
  int q=gl_VertexID/6,k=gl_VertexID%6;ivec2 c=ivec2(q%160,q/160)+ivec2(k==1||k==2||k==4?1:0,k==2||k==4||k==5?1:0);
  gl_Position=vec4(vec2(c)/vec2(80.0,45.0)-1.0,0,1);
}'''
DOT = '''#version 310 es
precision highp float;precision highp int;
layout(location=0) out uvec2 o;
void main(){
  uvec2 p=uvec2(gl_FragCoord.xy)&7u;uint i=p.y*8u+p.x,v=i*2654435761u+1u;float f=float(i);
  for(int n=0;n<LOOPS;n++){STEP}
  o=uvec2(v,uint(f));
}'''
SEEN = '''#version 310 es
precision highp usampler2D;
layout(local_size_x=8,local_size_y=8) in;
layout(std430,binding=0) readonly buffer Want{uvec2 want[64];};
layout(std430,binding=1) buffer Found{uint errors;uint first;};
uniform usampler2D picture;
void main(){if(texelFetch(picture,ivec2(gl_GlobalInvocationID.xy),0).xy!=want[gl_LocalInvocationIndex])atomicAdd(errors,1u);}'''


def answers(loops=LOOPS):
    """What each of the 64 has to find. The numbers with a fraction stay whole and below 2^24, so they are exact."""
    out = []
    for i in range(64):
        v, f = (i * 2654435761 + 1) & 0xffffffff, i
        for _ in range(loops):
            v ^= v << 13 & 0xffffffff
            v ^= v >> 17
            v ^= v << 5 & 0xffffffff
            v = (v * 1664525 + 1013904223) & 0xffffffff
            f = (f * 5 + (v & 255)) % 4096
        out.append((v, f))
    return out


class Graphics:
    """OpenGL ES without a window, with only what is needed here."""
    def __init__(self):
        E, G = C.CDLL('libEGL.so.1'), C.CDLL('libGLESv2.so.2')
        self.G = G
        E.eglGetPlatformDisplay.restype = E.eglCreateContext.restype = C.c_void_p
        E.eglGetPlatformDisplay.argtypes = [C.c_uint, C.c_void_p, C.c_void_p]
        E.eglInitialize.argtypes = [C.c_void_p] * 3
        E.eglCreateContext.argtypes = E.eglMakeCurrent.argtypes = [C.c_void_p] * 4
        G.glGetString.restype = C.c_char_p
        G.glMapBufferRange.restype = C.c_void_p
        G.glMapBufferRange.argtypes = [C.c_uint, C.c_ssize_t, C.c_ssize_t, C.c_uint]
        G.glBufferData.argtypes = [C.c_uint, C.c_ssize_t, C.c_void_p, C.c_uint]
        screen = E.eglGetPlatformDisplay(0x31DD, None, None)  # surfaceless
        if not screen or not E.eglInitialize(screen, None, None) or not E.eglBindAPI(0x30A0):
            raise RuntimeError('no graphics')
        ctx = E.eglCreateContext(screen, None, None, (C.c_int * 5)(0x3098, 3, 0x30FB, 1, 0x3038))
        if not ctx or not E.eglMakeCurrent(screen, None, None, ctx):
            raise RuntimeError('no OpenGL ES 3.1')
        self.name = (G.glGetString(0x1F01) or b'').decode(errors='replace')
        self.buffer(1, 8, (C.c_uint32 * 2)())

    def program(self, **parts):
        G, ok = self.G, C.c_int()
        p = G.glCreateProgram()
        for kind, text in parts.items():
            s = G.glCreateShader({'compute': 0x91B9, 'vertex': 0x8B31, 'fragment': 0x8B30}[kind])
            G.glShaderSource(s, 1, C.byref(C.c_char_p(text.replace('STEP', STEP).encode())), None)
            G.glCompileShader(s)
            G.glAttachShader(p, s)
        G.glLinkProgram(p)
        G.glGetProgramiv(p, 0x8B82, C.byref(ok))
        if not ok.value:
            raise RuntimeError('the program was refused')
        return p

    def buffer(self, place, size, content=None):
        b = C.c_uint()
        self.G.glGenBuffers(1, C.byref(b))
        self.G.glBindBufferBase(0x90D2, place, b)
        self.G.glBufferData(0x90D2, size, content, 0x88EA)
        if self.G.glGetError():
            raise RuntimeError('not enough memory')
        if place == 1:
            self.found = b

    def want(self, loops):
        self.buffer(0, 512, (C.c_uint32 * 128)(*(n for pair in answers(loops) for n in pair)))

    def dispatch(self, x, y):
        self.G.glDispatchCompute(x, y, 1)
        self.G.glMemoryBarrier(0xFFFFFFFF)

    def errors(self):
        self.G.glBindBuffer(0x90D2, self.found)
        at = self.G.glMapBufferRange(0x90D2, 0, 8, 1)
        if not at:
            raise RuntimeError('the graphics were lost')
        n = C.cast(at, C.POINTER(C.c_uint32))[0]
        self.G.glUnmapBuffer(0x90D2)
        if self.G.glGetError():
            raise RuntimeError('the graphics were lost')
        return n


def check(g):
    g.want(LOOPS)
    g.G.glUseProgram(g.program(compute=CHECK.replace('LOOPS', str(LOOPS))))
    return lambda: g.dispatch(*GROUPS)


def heavy(g):
    g.buffer(0, 1024)
    g.buffer(2, WORDS * 4)
    p = g.program(compute=HEAVY.replace('DENSE', str(DENSE)))
    g.G.glUseProgram(p)
    place = {n: g.G.glGetUniformLocation(p, n.encode()) for n in ('before', 'after', 'begin')}
    state = [0, 0x5a5a5a5a]

    def work(begin=0):
        g.G.glUniform1ui(place['begin'], begin)
        g.G.glUniform1ui(place['before'], state[0])
        g.G.glUniform1ui(place['after'], state[1])
        g.dispatch(*HEAVY_GROUPS)
        state.reverse()
    work(1)
    return work


def draw(g):
    G, thing = g.G, C.c_uint()
    g.want(DOT_LOOPS)
    paint = g.program(vertex=VERTEX, fragment=DOT.replace('LOOPS', str(DOT_LOOPS)))
    look = g.program(compute=SEEN)
    G.glGenTextures(1, C.byref(thing))
    G.glBindTexture(0x0DE1, thing)
    G.glTexStorage2D(0x0DE1, 1, 0x823C, *SIZE)  # RG32UI
    for name in (0x2800, 0x2801):
        G.glTexParameteri(0x0DE1, name, 0x2600)
    G.glGenFramebuffers(1, C.byref(frame := C.c_uint()))
    G.glBindFramebuffer(0x8D40, frame)
    G.glFramebufferTexture2D(0x8D40, 0x8CE0, 0x0DE1, thing, 0)
    if G.glCheckFramebufferStatus(0x8D40) != 0x8CD5:
        raise RuntimeError('no picture to draw on')
    G.glGenVertexArrays(1, C.byref(array := C.c_uint()))
    G.glBindVertexArray(array)
    G.glViewport(0, 0, *SIZE)

    def work():
        G.glClearBufferuiv(0x1800, 0, (C.c_uint32 * 4)())
        G.glUseProgram(paint)
        G.glDrawArraysInstanced(4, 0, 160 * 90 * 6, LAYERS)
        G.glMemoryBarrier(0xFFFFFFFF)
        G.glUseProgram(look)
        g.dispatch(SIZE[0] // 8, SIZE[1] // 8)
    return work


DIGEST = '4656153f1921ea9f09001428d189084d3db94509dd71990a8a971cfa02998087'  # SHA-256 of 4 MB of 0x5a


def cpu(seconds, threads):
    """hashlib works outside of Python's lock, so that threads are enough."""
    block, count, wrong, end = b'\x5a' * (4 << 20), [0], [0], time.monotonic() + seconds

    def work():
        while time.monotonic() < end:
            if hashlib.sha256(block).hexdigest() != DIGEST:
                wrong[0] += 1
            count[0] += 1
    for _ in range(threads):
        threading.Thread(target=work, daemon=True).start()
    n = 0
    while time.monotonic() < end:
        before, began = count[0], time.monotonic()
        time.sleep(.5)
        n += 1
        print(json.dumps({'round': n, 'errors': wrong[0], 'rate': round((count[0] - before) / (time.monotonic() - began), 2)}), flush=True)


def main(kind, seconds):
    if kind in ('cpu', 'play'):
        some = os.cpu_count() or 1
        return cpu(seconds, some if kind == 'cpu' else max(1, some // 4))
    g = Graphics()
    work = {'check': check, 'heavy': heavy, 'draw': draw}[kind](g)
    print(json.dumps({'name': g.name}), flush=True)
    end = time.monotonic() + seconds
    n = 0
    while time.monotonic() < end:
        began, some = time.monotonic(), 0
        while time.monotonic() - began < .5:
            work()
            g.G.glFinish()
            some += 1
        n += 1
        print(json.dumps({'round': n, 'errors': g.errors(), 'rate': round(some / (time.monotonic() - began), 2)}), flush=True)


if __name__ == '__main__':
    words = sys.argv[1:]
    kinds = [w for w in words if w in ('check', 'heavy', 'draw', 'cpu', 'play')]
    try:
        main(kinds[0] if kinds else 'check', next((float(w) for w in words if w not in kinds), 3600))
    except BrokenPipeError:  # nobody listens any more
        os._exit(0)
    except (RuntimeError, OSError) as error:
        print(json.dumps({'lost': str(error)}), flush=True)
        sys.exit(1)
