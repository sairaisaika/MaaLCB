"""Native Maa launch with durable intent and independent foreground confirmation."""
from types import SimpleNamespace
import subprocess
import time
from datetime import datetime, timezone
from .adb_preflight import PACKAGE, foreground_any, controller_foreground
from ..mirror.session_flow import LAUNCH_INTENT
from ..common.jobs import dispatch
from ..common.storage import read_json, write_json


#: How long one start may take to bring the game to the front. 15 s until 2026-12-20: an
#: emulator that had just booted needed longer, twice in a row (pi-20261220-005640).
FOREGROUND_SECONDS = 40
#: Looks at the window in front before anything is sent. One `dumpsys` of an emulator that
#: is still booting can time out, and that says nothing about which app is in front.
FIRST_LOOKS = 3
#: Unproven launches kept in the launch record, newest last, for whoever asks later why
#: the game did not come to the front.
KEEP_UNPROVEN = 5
#: A look that failed: the game is not in front (RuntimeError), or adb did not answer.
MISSED_LOOK = (RuntimeError, OSError, subprocess.SubprocessError)
#: What a start may still raise: a controller that is not Android, or a device that did not
#: take the order. The callers turn it into a result with `refused`.
ERRORS = (ValueError,) + MISSED_LOOK
#: How a start may end without the game, each with its sentence in event_log.GLOSSARY.
NOT_STARTED = ('launch_foreground_not_proven', 'launch_foreground_not_readable', 'open_game_refused')


def refused(error):
    """The named result of a start that raised, for a caller whose task list goes on."""
    return dict(passed=False, reason='open_game_refused', input_sent=not isinstance(error, ValueError),
                error_type=type(error).__name__, error=str(error)[:200])


def _saved(path):
    """The saved launch record, or None. It describes a start; it never forbids one."""
    try:
        tx=read_json(path)
    except (OSError,ValueError):
        return None
    return tx if isinstance(tx,dict) and tx.get('version')==1 else None


def _unproven(tx, serial):
    """The kept list once `tx` gives way to a new record: an unfinished launch joins it."""
    kept=list((tx or {}).get('unproven') or [])
    if tx is not None and not tx.get('completed'):
        kept.append(dict({k:v for k,v in tx.items() if k not in ('version','intent','unproven')},
                         superseded=tx.get('serial')!=serial))
    return kept[-KEEP_UNPROVEN:]


def _first_start(start):
    """Start the game once, or go on with a start that was never proven."""
    # An unproven start that was not repaired yet goes straight to the repair; one whose
    # repair did not help either is simply started again.
    start.resumed=bool(start.recover and start.elsewhere(start.front) and start.tx is not None and start.tx.get('serial')==start.serial
                 and not start.tx.get('completed') and not start.tx.get('recovered'))
    if not start.resumed:
        start.tx=dict(version=1,serial=start.serial,intent=LAUNCH_INTENT,
                started=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                before_foreground=start.front,start_sent=True,completed=False,recovered=False,
                unproven=_unproven(start.tx,start.serial))
        write_json(start.path,start.tx)
        start.journal.record('game_launch_intent',intent=LAUNCH_INTENT,serial=start.serial)
        dispatch(start.controller, start.controller.post_start_app(LAUNCH_INTENT),timeout=30)
        start.front,proof=start.observed()
        if proof is not None:
            return start.proven('game_foreground_after_native_launch',proof)
        if not start.recover or start.stopped() or not start.elsewhere(start.front):
            return start.unproven(start.front)
    return None


def open_game(controller, directory, journal, *, check_any=foreground_any,
              check_game=controller_foreground, rounds=80, interval=.5, pause=None, recover=True,
              seconds=FOREGROUND_SECONDS, stop=None):
    """Start the game unless it is already in front, and prove the foreground independently.

    A start whose foreground never shows is repaired once, the way MaaEnd's start-game
    task does it: stop the app, start it again, observe again.  The repair is recorded in
    the transaction before it is sent, so it is used at most once per call, and it closes
    the game only after a look that saw another window in front.

    A call that ends unproven binds nobody: the next one starts the game again. Until
    2026-12-20 it refused every later start ("refuse a second start") until the player
    had opened the game by hand, although starting an app twice changes nothing. A record
    left by another address (the emulator's port moved) binds nobody either.

    `stop` is a callable that answers true once the player pressed Stop; the wait ends
    within one look. An unproven result names the window that was in front instead.
    """
    start = SimpleNamespace(controller=controller, journal=journal, recover=recover)
    if type(rounds) is not int or not 1<=rounds<=120 or not 0<=interval<=1:
        raise ValueError('Invalid bounded launch observation policy')
    info=start.controller.info
    if info.get('type')!='adb' or not info.get('adb_path') or not info.get('adb_serial'):
        raise ValueError('Cold launch needs a Maa Android controller; connect the Windows game first')
    start.serial=info['adb_serial']
    start.path=directory/'user-open-game-transaction.json'
    reads=0
    def stopped():
        return stop is not None and stop()
    start.stopped = stopped
    def look():
        """The window in front and the proof that it is the game; None for what was not read."""
        nonlocal reads
        reads+=1
        front=None
        try:
            front=check_any(info['adb_path'],start.serial)
            return front,(check_game(info) if front and PACKAGE+'/' in front else None)
        except MISSED_LOOK:
            return front,None
    for attempt in range(FIRST_LOOKS):
        start.front,proof=look()
        if start.front is not None or start.stopped():break
        if attempt+1<FIRST_LOOKS:(pause or time.sleep)(interval)
    start.tx=_saved(start.path)
    # An existing foreground game is already open. Never replay its title/menu.
    if proof is not None:
        if start.tx is not None:
            if start.tx.get('serial')!=start.serial:
                start.tx=dict(version=1,serial=start.serial,intent=LAUNCH_INTENT,start_sent=False,unproven=_unproven(start.tx,start.serial))
            start.tx.update(completed=True,foreground=proof);write_json(start.path,start.tx)
        start.journal.record('game_open_observed',foreground=proof,input_sent=False)
        return dict(passed=True,reason='game_already_foreground',input_sent=False,foreground=proof)
    if start.stopped():
        return dict(passed=False,reason='stop_requested',input_sent=False,front=start.front)
    def elsewhere(front):
        """Whether the look saw another window; only then may the repair close the game."""
        return front is not None and PACKAGE+'/' not in front
    start.elsewhere = elsewhere
    def observed():
        nonlocal reads
        until=time.monotonic()+seconds
        for attempt in range(rounds):
            try:
                reads+=1
                proof=check_game(info)
                return proof,proof
            except MISSED_LOOK:
                remaining=until-time.monotonic()
                if remaining<=0 or start.stopped():break
                if attempt+1<rounds:(pause or time.sleep)(min(interval,remaining))
        return look()
    start.observed = observed
    def proven(reason,proof,**extra):
        start.tx.update(completed=True,foreground=proof);write_json(start.path,start.tx)
        return dict(passed=True,reason=reason,input_sent=True,foreground=proof,**extra)
    start.proven = proven
    def unproven(front,**extra):
        reason=('stop_requested' if start.stopped() else 'launch_foreground_not_readable' if front is None
                else 'launch_foreground_not_proven')
        start.tx.update(front=front,reads=reads);write_json(start.path,start.tx)
        start.journal.record('game_launch_unproven',reason=reason,front=front,reads=reads)
        return dict(passed=False,reason=reason,input_sent=True,pending=True,front=front,reads=reads,**extra)
    start.unproven = unproven
    decided = _first_start(start)
    if decided is not None:
        return decided
    # The start did not bring the game to the front. Close it and start it once more.
    start.tx.update(recovered=True);write_json(start.path,start.tx)
    start.journal.record('game_launch_recovery',intent=LAUNCH_INTENT,serial=start.serial,
                   resumed_pending_launch=start.resumed,front=start.front)
    dispatch(start.controller, start.controller.post_stop_app(PACKAGE),timeout=30)
    dispatch(start.controller, start.controller.post_start_app(LAUNCH_INTENT),timeout=30)
    start.front,proof=start.observed()
    if proof is not None:
        return start.proven('game_foreground_after_recovery',proof,recovered=True)
    return start.unproven(start.front,recovered=True)
