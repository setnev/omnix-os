"""Main-thread job registry with bounded I/O workers and coalesced progress."""
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from gi.repository import GLib
from storage import human_size, title_id

@dataclass
class Job:
    system:str
    game:dict
    action:str
    stop:threading.Event=field(default_factory=threading.Event)
    progress:tuple=('Queued',0,0)
    done:bool=False
    error:str=''

    def label(self):
        phase,amount,total=self.progress
        if self.error: return self.error
        if not total: return phase
        return f'{phase} · {amount*100//total}% · {human_size(amount)} / {human_size(total)}'

class Transfers:
    def __init__(self,storage,on_complete):
        self.storage=storage;self.on_complete=on_complete;self.jobs={}
        self.workers=ThreadPoolExecutor(max_workers=2,thread_name_prefix='game-storage')
        self.local=ThreadPoolExecutor(max_workers=1,thread_name_prefix='local-launch')

    def start(self,system,game,action):
        key=title_id(system,game);old=self.jobs.get(key)
        if old and not old.done: return old
        job=Job(system,game,action)
        self.jobs.pop(key,None);self.jobs[key]=job
        for k in list(self.jobs):
            if len(self.jobs)<=24: break
            if self.jobs[k].done: del self.jobs[k]
        def work():
            try:
                def progress(phase,n,total): job.progress=(phase,n,total)
                if job.stop.is_set(): raise InterruptedError('Cancelled')
                if action=='clear':
                    progress('Removing from Cached Games',0,0);self.storage.clear(key);path=None
                elif action=='remove':
                    progress('Removing from Cached Games',0,0);self.storage.remove(key);path=None
                else:
                    progress('Checking game files',0,0)
                    path=self.storage.acquire(system,game,action=='install',progress,job.stop)
                GLib.idle_add(self.finish,key,job,path,'')
            except Exception as ex: GLib.idle_add(self.finish,key,job,None,str(ex) or 'Transfer failed')
        pool=self.local if action=='play' and game.get('external') is False else self.workers
        pool.submit(work)
        return job

    def finish(self,key,job,path,error):
        job.error=error;job.done=True
        job.progress=({'install':'Kept in Cached Games','clear':'Removed from Cached Games','remove':'Removed from Cached Games',
                       'cache':'Copied to Cached Games'}.get(job.action,'Ready to play'),0,0)
        self.on_complete(key,job,path)

    def active(self,key):
        job=self.jobs.get(key)
        return job if job and not job.done else None
