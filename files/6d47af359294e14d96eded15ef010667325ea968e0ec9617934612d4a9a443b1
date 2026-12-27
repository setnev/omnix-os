#!/usr/bin/env python3
"""inflight: replace a running program without closing what it has open.

    inflight.py run NAME -- PROGRAM ARGS...            start a program under a keeper
    inflight.py patch NAME FILE NEW [--sha256 SUM]     swap FILE for NEW while NAME is running
    inflight.py swap NAME                              start NAME again from its files, the old one stays until it is ready
    inflight.py status NAME

What a patch does: the program stops at a safe point and writes its state to a memory image; the image is sealed by the
kernel, so nobody can change it; the keeper holds the image and the open files; the program ends; its file is replaced;
the new version starts, gets the same open files and reads the image. If it does not report that it is ready, the old
file comes back and the old version goes on from the same image.

The state is data in a format both versions know, not raw memory: addresses in a memory dump mean nothing to a program
that was built differently. So a program has to take part (class Program below). Others are left alone."""
import argparse
import array
import fcntl
import hashlib
import json
import os
import selectors
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ENV = 'INFLIGHT_FD'
SEALS = fcntl.F_SEAL_SEAL | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_GROW | fcntl.F_SEAL_WRITE
MOST_FILES = 250          # the kernel passes at most 253 at a time
MOST_STATE = 256 * 2**20
FREEZE, READY, STOP, SETTLE = 15, 20, 5, 1.5   # seconds: for the state, for the new version, to end by itself, to prove itself


class PatchError(Exception):
    pass


class Refused(PatchError):
    """Not now: nothing happened, and later it may work."""


def send(sock, message, fds=()):
    extra = [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array('i', fds))] if fds else []
    sock.sendmsg([json.dumps(message).encode()], extra)


def receive(sock, seconds=None):
    """(message, descriptors); (None, []) when the other side is gone."""
    sock.settimeout(seconds)
    size = socket.CMSG_SPACE((MOST_FILES + 1) * array.array('i').itemsize)
    data, extra, flags, _ = sock.recvmsg(65536, size, socket.MSG_CMSG_CLOEXEC)
    fds = array.array('i')
    for level, kind, part in extra:
        if level == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS:
            fds.frombytes(part[:len(part) - len(part) % fds.itemsize])
    try:
        if flags & (socket.MSG_TRUNC | socket.MSG_CTRUNC):
            raise ValueError('cut off')
        message = json.loads(data) if data else None
        if message is not None and not isinstance(message, dict):
            raise ValueError('not a message')
    except ValueError as error:
        close(fds)
        raise PatchError(f'unreadable message: {error}') from None
    return message, list(fds)


def close(fds):
    for fd in fds:
        try:
            os.close(fd)
        except OSError:
            pass


def seal(data):
    """The protected memory: after this no process can write, grow or shrink it, this one included."""
    fd = os.memfd_create('inflight', os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
    with os.fdopen(os.dup(fd), 'wb') as file:
        file.write(data)
    fcntl.fcntl(fd, fcntl.F_ADD_SEALS, SEALS)
    return fd


def unseal(fd):
    if fcntl.fcntl(fd, fcntl.F_GET_SEALS) & SEALS != SEALS:
        raise PatchError('the memory image is not sealed')
    size = os.fstat(fd).st_size
    if size > MOST_STATE:
        raise PatchError('the memory image is too large')
    data = b''
    while len(data) < size:
        part = os.pread(fd, size - len(data), len(data))
        if not part:
            raise PatchError('the memory image is cut off')
        data += part
    return data


class Program:
    """For the program that wants to be patched.

        link = Program()
        state, files = link.resume()     # ({}, {}) on a first start; else what the last version saved
        ...open what is missing, then:
        link.ready()
        ...in the main loop, at a point where nothing is half done:
        if link.asked():
            link.hand_over({'format': 1, ...}, {'listener': sock, 'log': file})    # does not return

    Without a keeper everything works as usual and asked() is always False."""
    def __init__(self):
        fd = os.environ.pop(ENV, '')
        self.sock = socket.socket(fileno=int(fd)) if fd.isdecimal() else None
        if self.sock:
            self.sock.set_inheritable(False)

    def fileno(self):
        """For select/poll: readable when a patch is waiting."""
        return self.sock.fileno() if self.sock else -1

    def resume(self):
        if not self.sock:
            return {}, {}
        message, fds = receive(self.sock, READY)
        if not message or message.get('do') != 'start':
            raise PatchError('the keeper did not say how to start')
        if not message.get('resume'):
            return {}, {}
        state = json.loads(unseal(fds[0]))
        os.close(fds[0])
        return state, dict(zip(message['names'], fds[1:], strict=True))

    def ready(self):
        if self.sock:
            send(self.sock, {'is': 'ready'})

    def asked(self):
        if not self.sock:
            return False
        selector = selectors.DefaultSelector()
        selector.register(self.sock, selectors.EVENT_READ)
        waiting = selector.select(0)
        selector.close()
        if not waiting:
            return False
        message, fds = receive(self.sock, 1)
        close(fds)
        if message is None:  # the keeper is gone: go on alone
            self.sock.close()
            self.sock = None
            return False
        return message.get('do') == 'freeze'

    def word(self):
        """For programs that stay while the new version loads (Keeper.swap): 'freeze', 'go on', 'leave' or None."""
        try:
            message, fds = receive(self.sock, 1)
        except (OSError, PatchError):
            return None
        close(fds)
        if message is None:  # the keeper is gone: go on alone
            self.sock.close()
            self.sock = None
            return 'go on'
        return message.get('do')

    def lend(self, state, files=None):
        """Like hand_over, but returns: change nothing until word() says 'go on' or 'leave'."""
        image = seal(json.dumps(state).encode())
        try:
            send(self.sock, {'is': 'frozen', 'stays': True, 'names': list(files or {})}, [image, *(files or {}).values()])
        finally:
            os.close(image)

    def refuse(self, why):
        """Not now: nothing changes, and this version goes on."""
        send(self.sock, {'is': 'refused', 'why': str(why)[:300]})

    def hand_over(self, state, files):
        files = {name: file if isinstance(file, int) else file.fileno() for name, file in files.items()}
        if len(files) > MOST_FILES:
            return self.refuse(f'more than {MOST_FILES} open files')
        image = seal(json.dumps(state).encode())
        send(self.sock, {'is': 'frozen', 'names': list(files)}, [image, *files.values()])
        while True:  # frozen: touch nothing any more, the keeper ends this process
            signal.pause()


class Keeper:
    """Starts the program, holds its state and open files during a patch, and puts the old version back if need be."""
    def __init__(self, command):
        self.command = command
        self.process = self.sock = None
        self.patches = 0

    def start(self, image=None, names=(), fds=(), patient=False):
        """patient: a first start may take as long as it needs."""
        ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        with theirs:
            try:
                self.process = subprocess.Popen(self.command, pass_fds=[theirs.fileno()],
                                                env={**os.environ, ENV: str(theirs.fileno())})
            except OSError as error:
                ours.close()
                raise PatchError(f'could not start: {error}') from None
        self.sock = ours
        try:
            send(ours, {'do': 'start', 'resume': image is not None, 'names': list(names)}, [image, *fds] if image is not None else [])
            message, extra = receive(ours, None if patient else READY)
            close(extra)
        except TimeoutError:
            raise PatchError(f'not ready after {READY} seconds') from None
        except OSError as error:
            raise PatchError(f'ended while starting ({error})') from None
        if not message or message.get('is') != 'ready':
            raise PatchError('ended before it was ready')

    def end(self):
        """End the program this keeper started, and nothing else."""
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(STOP)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        if self.sock:
            self.sock.close()
            self.sock = None

    def freeze(self):
        try:
            send(self.sock, {'do': 'freeze'})
            message, fds = receive(self.sock, FREEZE)
        except TimeoutError:
            # It may still answer later, and would then wait forever: that answer is taken as a "no" by thaw().
            raise PatchError('the program did not reach a safe point in time') from None
        except OSError as error:
            raise PatchError(f'the program does not answer ({error})') from None
        if not message or message.get('is') != 'frozen':
            close(fds)
            raise Refused('the program refused: ' + str((message or {}).get('why', 'it ended')))
        return message['names'], fds

    def swap(self):
        """Start the program again from the files that are there now, while the old one stays, frozen. It ends when the new
        one is ready and has lived for a moment; else it goes on as if nothing had been."""
        names, fds = self.freeze()
        old, sock, began = self.process, self.sock, time.monotonic()
        try:
            unseal(fds[0])
            self.start(fds[0], names, fds[1:])
            took = time.monotonic() - began
            try:
                raise PatchError(f'it ended right away ({self.process.wait(SETTLE)})')
            except subprocess.TimeoutExpired:
                pass
        except (PatchError, OSError) as error:
            if self.process is not old:
                self.end()
            self.process, self.sock = old, sock
            send(sock, {'do': 'go on'})
            raise PatchError(f'the new version failed ({error}); the old one goes on') from None
        finally:
            close(fds)
        try:
            send(sock, {'do': 'leave'})
            old.wait(STOP)
        except (OSError, subprocess.TimeoutExpired):
            old.terminate()
            try:
                old.wait(STOP)
            except subprocess.TimeoutExpired:
                old.kill()
                old.wait()
        sock.close()
        self.patches += 1
        return f'the new version took over after {took:.2f} s'

    def patch(self, target, new, sha256=None):
        """Swap target for new. Returns a line about it; raises PatchError when the old version is still, or again, running."""
        target, new = Path(target).resolve(), Path(new).resolve()
        # everything that can be checked is checked while the program still runs
        if not target.is_file() or not new.is_file():
            raise PatchError('both must be files that exist')
        data = new.read_bytes()
        if sha256 and hashlib.sha256(data).hexdigest() != sha256.lower():
            raise PatchError('the new file is not the one expected (SHA-256)')
        if self.process.poll() is not None:
            raise PatchError('the program is not running')
        old = self.copy(target, target.read_bytes(), '.old')
        staged = None
        try:
            staged = self.copy(target, data, '.new')
            names, fds = self.freeze()
            began = time.monotonic()
            try:
                unseal(fds[0])  # whole and protected, before the only other copy goes away
            except (PatchError, OSError) as error:
                self.end()
                self.start()
                raise PatchError(f'{error}; the program was started again without its state') from None
            try:
                self.end()
                os.replace(staged, target)
                self.sync(target)
                try:
                    self.start(fds[0], names, fds[1:])
                except PatchError as error:
                    self.end()
                    os.replace(old, target)
                    self.sync(target)
                    self.start(fds[0], names, fds[1:])
                    raise PatchError(f'the new version failed ({error}); the old one is back with its state') from None
            finally:
                close(fds)
            self.patches += 1
            return f'patched {target.name}: {len(names)} open files kept, {time.monotonic() - began:.2f} s'
        finally:
            for file in (staged, old):
                if file:
                    file.unlink(missing_ok=True)

    @staticmethod
    def copy(target, data, end):
        """In the same folder, so that the swap is one step: there is always a whole file under the name."""
        fd, name = tempfile.mkstemp(dir=target.parent, prefix='.' + target.name, suffix=end)
        with os.fdopen(fd, 'wb') as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        shutil.copystat(target, name)
        return Path(name)

    @staticmethod
    def sync(target):
        folder = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)

    def thaw(self):
        """An answer that came too late: the program froze itself, so it is started again from that state."""
        try:
            message, fds = receive(self.sock, 0.01)
        except (OSError, PatchError):
            return
        if message and message.get('is') == 'frozen' and message.get('stays'):
            close(fds)
            send(self.sock, {'do': 'go on'})
        elif message and message.get('is') == 'frozen':
            self.end()
            try:
                self.start(fds[0], message['names'], fds[1:])
            finally:
                close(fds)


# ----- the command line -----
def place(name):
    if not name.replace('-', '').replace('_', '').isalnum():
        raise SystemExit('A name has letters, digits, - and _ only.')
    folder = Path(os.environ.get('XDG_RUNTIME_DIR') or sys.exit('XDG_RUNTIME_DIR is not set.')) / 'inflight'
    folder.mkdir(mode=0o700, exist_ok=True)
    return folder / name


def run(name, command):
    path = place(name)
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as probe:
        if path.exists() and probe.connect_ex(str(path)) == 0:
            raise SystemExit(f'{name} is already running.')
    path.unlink(missing_ok=True)
    keeper = Keeper(command)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as door:
        door.bind(str(path))
        path.chmod(0o600)  # only this user
        door.listen(4)
        door.settimeout(.5)
        try:
            keeper.start(patient=True)
            while keeper.process.poll() is None:
                try:
                    client, _ = door.accept()
                except TimeoutError:
                    keeper.thaw()
                    continue
                with client:
                    try:
                        ask, fds = receive(client, 5)
                        close(fds)
                        ask = ask or {}
                        if ask.get('do') == 'patch':
                            answer = {'ok': True, 'text': keeper.patch(ask['target'], ask['new'], ask.get('sha256'))}
                        elif ask.get('do') == 'swap':
                            answer = {'ok': True, 'text': keeper.swap()}
                        else:
                            answer = {'ok': True, 'text': f'{name}: running as {keeper.process.pid}, patched {keeper.patches} times'}
                    except (PatchError, OSError, KeyError) as error:
                        answer = {'ok': False, 'text': str(error), 'later': isinstance(error, Refused)}
                    try:
                        send(client, answer)
                    except OSError:
                        pass
            return keeper.process.returncode
        except PatchError as error:
            raise SystemExit(str(error)) from None
        finally:
            keeper.end()
            path.unlink(missing_ok=True)


def tell(name, message):
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as sock:
        try:
            sock.connect(str(place(name)))
        except OSError:
            raise SystemExit(f'{name} is not running under inflight.') from None
        send(sock, message)
        answer, _ = receive(sock, FREEZE + 2 * (READY + STOP) + 10)
    print(answer['text'] if answer else 'No answer.')
    return 0 if answer and answer['ok'] else 3 if answer and answer.get('later') else 1


def main():
    parser = argparse.ArgumentParser(description='Replace a running program without closing what it has open.')
    sub = parser.add_subparsers(dest='do', required=True)
    one = sub.add_parser('run')
    one.add_argument('name')
    one.add_argument('command', nargs=argparse.REMAINDER)
    one = sub.add_parser('patch')
    for word in ('name', 'target', 'new'):
        one.add_argument(word)
    one.add_argument('--sha256')
    sub.add_parser('swap').add_argument('name')
    sub.add_parser('status').add_argument('name')
    args = parser.parse_args()
    if args.do == 'run':
        command = args.command[1:] if args.command[:1] == ['--'] else args.command
        return run(args.name, command) if command else parser.error('which program?')
    if args.do == 'patch':
        return tell(args.name, {'do': 'patch', 'target': str(Path(args.target).resolve()), 'new': str(Path(args.new).resolve()),
                                'sha256': args.sha256})
    return tell(args.name, {'do': args.do})


if __name__ == '__main__':
    sys.exit(main())
