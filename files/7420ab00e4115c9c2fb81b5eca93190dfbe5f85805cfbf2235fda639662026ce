"""Game Data: every session of every game, with how it ended and what the game printed. Kept in one SQLite file on this console.

Nothing about how a game starts is changed for it. What a game prints is in the journal of the launcher's unit already; its last lines
are read from there once the game has ended. All work on the file is done in one thread of its own, never in the one that draws."""
import json
import os
import sqlite3
import subprocess
import sys
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

FILE = Path.home() / '.local/share/omnix/gamedata.sqlite3'
UNIT = 'app-net.omnix.Console@autostart.service'
# What the launcher and its children print. A game in a Flatpak is in a unit of its own, but writes to the pipe it got from the launcher,
# which the journal files under the name of the unit's program.
OURS = (f'_SYSTEMD_USER_UNIT={UNIT}', '+', 'SYSLOG_IDENTIFIER=start', '_TRANSPORT=stdout')
LINES, BYTES = 2000, 300_000  # the most that is kept of one session
KEEP = {30: '30 Days', 90: '90 Days', 365: '1 Year', 0: 'Always'}
USUAL_KEEP = 90
OPEN, NORMAL, CLOSED, CRASHED, MEMORY, LOST = 'Running', 'Completed', 'Closed', 'Crashed', 'Out of Memory', 'Interrupted'
BAD = (CRASHED, MEMORY)
COLUMNS = ('key', 'system', 'name', 'version', 'patch', 'emulator', 'controller', 'profile', 'omnix', 'began')
TABLES = """
CREATE TABLE IF NOT EXISTS sessions (id INTEGER PRIMARY KEY, key TEXT NOT NULL, system TEXT, name TEXT, version TEXT DEFAULT '',
  patch TEXT DEFAULT '', emulator TEXT DEFAULT '', controller TEXT DEFAULT '', profile TEXT DEFAULT '', omnix TEXT DEFAULT '',
  began REAL NOT NULL, seconds REAL, result TEXT NOT NULL, code INTEGER, detail TEXT DEFAULT '', log BLOB);
CREATE INDEX IF NOT EXISTS by_game ON sessions (key, began);
CREATE INDEX IF NOT EXISTS by_time ON sessions (began);
"""


def result(code, asked, short):
    """How a session ended, from the exit code, whether somebody closed it, and whether the memory ran out."""
    if short:
        return MEMORY
    if asked:
        return CLOSED
    return NORMAL if code in (0, 143, -15) else CRASHED


def journal(since, until):
    """What was printed in that time, the last lines of it."""
    try:
        done = subprocess.run(['journalctl', '--user', '-q', '--no-pager', '-o', 'short-iso', '-n', str(LINES), f'--since=@{since:.0f}',
                               f'--until=@{until + 1:.0f}', *OURS], capture_output=True, timeout=20)
        return done.stdout[-BYTES:].decode(errors='replace')
    except (OSError, subprocess.TimeoutExpired) as error:
        return f'Log not readable: {error}'


class GameData:
    def __init__(self, file=FILE, read=journal, owner=False):
        """owner: the launcher itself, whose sessions that never ended were interrupted."""
        self.file, self.read, self.owner, self.db = Path(file), read, owner, None
        self.worker = ThreadPoolExecutor(1, thread_name_prefix='game data')

    def do(self, work, done=None):
        """work(db) in the thread of the file; done(answer) is called there too, with None after a failure."""
        def job():
            try:
                answer = work(self.open())
            except (sqlite3.Error, OSError) as error:
                print('Game Data:', error, file=sys.stderr, flush=True)
                answer = None
            if done:
                done(answer)
            return answer
        return self.worker.submit(job)

    def open(self):
        if self.db is None:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            os.close(os.open(self.file, os.O_CREAT | os.O_RDWR, 0o600))
            db = sqlite3.connect(self.file, timeout=5, check_same_thread=False)
            db.row_factory = sqlite3.Row
            db.executescript(TABLES)
            if self.owner:
                db.execute('UPDATE sessions SET result=? WHERE result=?', (LOST, OPEN))  # the console went off, or the launcher did
            db.commit()
            self.db = db
        return self.db

    # ----- recording -----
    def begin(self, run, **facts):
        """A game has started. Its session is written at once, so that it is there even after a power failure."""
        row = {**facts, 'began': run.get('began') or time.time()}

        def fact(value):
            """A function is asked here, in this thread: it may take a moment."""
            try:
                return str((value() if callable(value) else value) or '')
            except Exception as error:
                print('Game Data:', repr(error), file=sys.stderr, flush=True)
                return ''

        def work(db):
            values = [fact(row.get(c)) if c != 'began' else row[c] for c in COLUMNS]
            with db:
                run['session'] = db.execute(f"INSERT INTO sessions ({','.join(COLUMNS)},result) VALUES ({','.join('?' * len(COLUMNS))},?)",
                                            (*values, OPEN)).lastrowid
        self.do(work)

    def end(self, run, seconds, error=''):
        how = result(run.get('code'), run.get('closing') or run.get('asked') or run.get('restart'), run.get('short'))
        until = time.time()

        def work(db):
            if run.get('session'):
                time.sleep(.5)  # the journal is a moment behind
                log = zlib.compress(self.read(run.get('began') or until - seconds, until).encode())
                with db:
                    db.execute('UPDATE sessions SET seconds=?,result=?,code=?,detail=?,log=? WHERE id=?',
                               (seconds, how, run.get('code'), error or '', log, run['session']))
        self.do(work)

    # ----- reading -----
    def games(self, done):
        """One row for each game that was played: key, system, name, sessions, crashes, seconds, last."""
        self.do(lambda db: [dict(r) for r in db.execute(
            'SELECT key,system,name,COUNT(*) AS sessions,SUM(result IN (?,?)) AS crashes,COALESCE(SUM(seconds),0) AS seconds,MAX(began) AS last '
            'FROM sessions GROUP BY key ORDER BY last DESC', BAD)], done)

    def sessions(self, done, key=None, most=200):
        some = f"id,{','.join(COLUMNS)},seconds,result,code,detail"
        self.do(lambda db: [dict(r) for r in db.execute(
            f"SELECT {some} FROM sessions {'WHERE key=?' if key else ''} ORDER BY began DESC LIMIT ?", (key, most) if key else (most,))], done)

    def log(self, ident, done):
        def work(db):
            found = db.execute('SELECT log FROM sessions WHERE id=?', (ident,)).fetchone()
            return zlib.decompress(found['log']).decode(errors='replace') if found and found['log'] else ''
        self.do(work, done)

    # ----- keeping it small -----
    def tidy(self, days):
        """Sessions stay; only logs older than this go. 0: nothing goes."""
        def work(db):
            if days:
                with db:
                    db.execute('UPDATE sessions SET log=NULL WHERE began<?', (time.time() - days * 86400,))
        self.do(work)

    def delete_logs(self, done=None):
        def work(db):
            with db:
                n = db.execute('UPDATE sessions SET log=NULL WHERE log IS NOT NULL').rowcount
            db.execute('VACUUM')
            return n
        self.do(work, done)


if __name__ == '__main__':  # gamedata.py: the last sessions, as JSON
    data = GameData()
    print(json.dumps(data.do(lambda db: [dict(r) for r in db.execute(
        'SELECT id,name,began,seconds,result,code,detail FROM sessions ORDER BY began DESC LIMIT 20')]).result(), indent=1))
