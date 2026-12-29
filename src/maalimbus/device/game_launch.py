"""Native Maa launch with durable intent and independent foreground confirmation."""
import subprocess
import time
from .adb_preflight import PACKAGE, foreground_any, controller_foreground
from ..mirror.session_flow import LAUNCH_INTENT
from ..common.jobs import dispatch, wait_job
from ..common.storage import read_json, write_json


#: How long one start may take to bring the game to the front. 15 s until 2026-12-20: an
#: emulator that had just booted needed longer, twice in a row (pi-20261220-005640).
FOREGROUND_SECONDS = 40


def open_game(controller, directory, journal, *, check_any=foreground_any,
              check_game=controller_foreground, rounds=80, interval=.5, pause=None, recover=True,
              seconds=FOREGROUND_SECONDS, stop=None):
    """Start the game unless it is already in front, and prove the foreground independently.

    A start whose foreground never shows is repaired once, the way MaaEnd's start-game
    task does it: stop the app, start it again, observe again.  The repair is recorded in
    the transaction before it is sent, so it is used at most once per call.

    A call that ends unproven binds nobody: the next one starts the game again. Until
    2026-12-20 it refused every later start ("refuse a second start") until the player
    had opened the game by hand, although starting an app twice changes nothing.

    `stop` is a callable that answers true once the player pressed Stop; the wait ends
    within one look. An unproven result names the window that was in front instead.
    """
    if type(rounds) is not int or not 1<=rounds<=120 or not 0<=interval<=1:
        raise ValueError('Invalid bounded launch observation policy')
    info=controller.info
    if info.get('type')!='adb' or not info.get('adb_path') or not info.get('adb_serial'):
        raise ValueError('Cold launch needs a Maa Android controller; connect the Windows game first')
    current=check_any(info['adb_path'],info['adb_serial'])
    path=directory/'user-open-game-transaction.json'
    tx=read_json(path) if path.exists() else None
    if tx is not None and (tx.get('version')!=1 or tx.get('serial')!=info['adb_serial']):
        raise ValueError('Unresolved launch belongs to another controller')
    # An existing foreground game is already open. Never replay its title/menu.
    if current and PACKAGE+'/' in current:
        proof=check_game(info)
        if tx is not None:
            tx.update(completed=True,foreground=proof);write_json(path,tx)
        journal.record('game_open_observed',foreground=proof,input_sent=False)
        return dict(passed=True,reason='game_already_foreground',input_sent=False,foreground=proof)
    def stopped():
        return stop is not None and stop()
    def observed():
        until=time.monotonic()+seconds
        for attempt in range(rounds):
            try:
                return check_game(info)
            except (RuntimeError,OSError,subprocess.SubprocessError):
                remaining=until-time.monotonic()
                if remaining<=0 or stopped():break
                if attempt+1<rounds:(pause or time.sleep)(min(interval,remaining))
        return None
    def unproven(**extra):
        try:front=check_any(info['adb_path'],info['adb_serial'])
        except (RuntimeError,OSError,subprocess.SubprocessError):front=None
        reason='stop_requested' if stopped() else 'launch_foreground_not_proven'
        journal.record('game_launch_unproven',reason=reason,front=front)
        return dict(passed=False,reason=reason,input_sent=True,pending=True,front=front,**extra)
    # An unproven start that was not repaired yet goes straight to the repair; one whose
    # repair did not help either is simply started again.
    resumed=bool(recover and tx is not None and not tx.get('completed') and not tx.get('recovered'))
    if not resumed:
        tx=dict(version=1,serial=info['adb_serial'],intent=LAUNCH_INTENT,
                before_foreground=current,start_sent=True,completed=False,recovered=False)
        write_json(path,tx)
        journal.record('game_launch_intent',intent=LAUNCH_INTENT,serial=info['adb_serial'])
        dispatch(controller, controller.post_start_app(LAUNCH_INTENT),timeout=30)
        proof=observed()
        if proof is not None:
            tx.update(completed=True,foreground=proof);write_json(path,tx)
            return dict(passed=True,reason='game_foreground_after_native_launch',
                        input_sent=True,foreground=proof)
        if not recover or stopped():
            return unproven()
    # The start did not bring the game to the front. Close it and start it once more.
    tx.update(recovered=True);write_json(path,tx)
    journal.record('game_launch_recovery',intent=LAUNCH_INTENT,serial=info['adb_serial'],
                   resumed_pending_launch=resumed)
    dispatch(controller, controller.post_stop_app(PACKAGE),timeout=30)
    dispatch(controller, controller.post_start_app(LAUNCH_INTENT),timeout=30)
    proof=observed()
    if proof is not None:
        tx.update(completed=True,foreground=proof);write_json(path,tx)
        return dict(passed=True,reason='game_foreground_after_recovery',
                    input_sent=True,recovered=True,foreground=proof)
    return unproven(recovered=True)
