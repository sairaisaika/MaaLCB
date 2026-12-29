"""Copy the updater outside the app, update while closed, then open native MXU."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

if not getattr(sys, 'frozen', False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from maalimbus.common.controller_lease import ControllerLease
from maalimbus.release.startup_update import startup_update, check_project_update
from maalimbus.release.update_install import closed_app, plain_path, plain_tree, metadata
from maalimbus.release.update_session import UpdateSession


def wait_until_closed(app, *, check=None, sleep=None, limit=7*24*3600, interval=30):
    """Return once no process of `app` runs; give up after `limit` seconds."""
    import subprocess
    import time
    from maalimbus.release.update_stage import StageError
    check = check or (lambda target: closed_app(target, external_launcher_pid=os.getpid()))
    sleep = sleep or time.sleep
    waited = 0
    while True:
        try:
            check(app)
            return waited
        except (StageError, subprocess.TimeoutExpired):
            if waited >= limit:
                raise
        sleep(interval)
        waited += interval


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', type=Path)
    parser.add_argument('--parent', type=int)
    parser.add_argument('--check-only', action='store_true')
    parser.add_argument('--after-exit', action='store_true',
        help='Wait until every MaaLCB process has exited, update, and reopen only if installed')
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument('--rotation-status', action='store_true')
    actions.add_argument('--skip-team', metavar='REQUEST_ID')
    actions.add_argument('--resource-diagnostics', action='store_true',
        help='Print one read-only CPU/RAM/GPU snapshot as JSON and exit')
    actions.add_argument('--prepare-only',action='store_true',
        help='Validate/reuse the external launcher bundle without updating or opening the GUI')
    actions.add_argument('--update-only',action='store_true',
        help='Run normal closed-app startup update handling and exit before opening the GUI')
    parser.add_argument('--expected-rotation', type=int)
    parser.add_argument('--interval-ms', type=int,
        help='Sampling window for --resource-diagnostics; 100 = one fully busy core')
    args = parser.parse_args()
    if args.prepare_only and (args.app is not None or args.parent or args.check_only
                              or not getattr(sys,'frozen',False)):
        parser.error('Prepare-only requires the installed frozen launcher without other actions')
    if args.update_only and (args.app is None or args.parent or args.check_only):
        parser.error('Update-only requires an explicit closed --app target')
    if args.after_exit and (args.check_only or args.update_only or args.prepare_only):
        parser.error('After-exit cannot be combined with another update action')
    executable = plain_path(sys.executable)
    if args.resource_diagnostics:
        # Read-only and independent: this path never opens the controller lease,
        # never writes state and never launches the client or an update.
        if args.check_only or args.parent:
            parser.error('Resource diagnostics cannot run an update or launch')
        from maalimbus.report.resource_diagnostics import (DEFAULT_INTERVAL_MS, NvidiaSmiProvider,
                                                    sample)
        interval = DEFAULT_INTERVAL_MS if args.interval_ms is None else args.interval_ms
        print(json.dumps(sample(interval, gpu_provider=NvidiaSmiProvider())))
        return
    if args.rotation_status or args.skip_team is not None:
        if args.check_only or args.parent:
            parser.error('Rotation management cannot run an update or launch')
        if args.app is None and not getattr(sys, 'frozen', False):
            parser.error('Source rotation management requires --app')
        from maalimbus.common.runtime_paths import data_directory
        from maalimbus.common.storage import RunStore, read_json
        from maalimbus.settings.task_preferences import TaskPreferences
        app = plain_path(args.app or executable.parents[1])
        config = data_directory(app)
        # Direct constructor: never reuse a cached lease owned by gameplay.
        lease = ControllerLease(config/'controller.lock')
        try:
            preferences = TaskPreferences(config)
            value = preferences.lux_defaults()['mirror']
            store = RunStore(config/'user-run-ledger.json',
                [p for slot in value['teams'] for p in preferences.profiles.load() if p.slot == slot])
            claim = config/'user-reward-claim-transaction.json'
            tx = read_json(claim) if claim.exists() else {}
            payout_pending = bool(tx and (not tx.get('completed') or tx.get('pending')))
            if args.skip_team is not None:
                if value['team_mode'] != 'rotation' or payout_pending:
                    raise ValueError('Rotation mode with completed payout state is required')
                result = store.skip_current(args.skip_team, expected_rotation=args.expected_rotation)
            else:
                result = dict(rotation=store.data['rotation'], team=store.team_slot,
                              mode=value['team_mode'], active=store.data['active'] is not None,
                              payout_pending=payout_pending)
            print(json.dumps(result))
        finally:
            lease.close()
        return
    if args.check_only:
        if args.app is None and not getattr(sys,'frozen',False):
            parser.error('Source check requires --app')
        app=plain_path(args.app or executable.parents[1])
        check_project_update(app)
        return
    if args.app is None:
        if not getattr(sys, 'frozen', False):
            parser.error('Source launcher requires --app')
        app = executable.parents[1]
        metadata(app)
        plain_tree(executable.parent)
        from maalimbus.release.launcher_cache import stage_launcher
        copied = stage_launcher(executable.parent,app)
        if args.prepare_only:
            print(json.dumps(dict(prepared=True,directory=str(copied),gui_launched=False,
                                  update_requested=False,game_input=False)))
            return
        subprocess.Popen([str(copied/executable.name), '--app', str(app), '--parent', str(os.getpid())]
                         + (['--after-exit'] if args.after_exit else []),
                         cwd=copied, creationflags=0x08000000)
        return
    app = plain_path(args.app)
    if app == executable.parent or app in executable.parents:
        raise ValueError('Launcher must run outside the app being updated')
    # Only observe our known bootstrap parent until it exits. Never kill/restart it.
    if args.parent:
        import ctypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = kernel.OpenProcess(0x100000, False, args.parent)
        if handle:
            kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            kernel.CloseHandle.argtypes = [ctypes.c_void_p]
            try:
                if kernel.WaitForSingleObject(handle, 20000) != 0:
                    raise ValueError('Bootstrap still active')
            finally:
                kernel.CloseHandle(handle)
    if args.after_exit:
        # Armed by the Agent while a task list ran (software_update.py): nothing is
        # replaced until the client and every Agent of this installation are gone.
        # One waiter is enough: every list arms one, and the client may stay open for days.
        from maalimbus.common.controller_lease import LeaseUnavailable
        try:
            waiter = ControllerLease(app.parent/'.maalimbus-startup/waiter.lock')
        except LeaseUnavailable:
            return
        try:
            wait_until_closed(app)
        finally:
            waiter.close()
    # The player's disk is the limit here, not this project's own folder budget.
    from maalimbus.common.workspace import live_writes
    with live_writes():
        update_and_open(app, args)


def update_and_open(app, args):
    """Undo an interrupted update, install a newer version, then open the client."""
    work = app.parent/'.maalimbus-startup'
    lease = ControllerLease(work/'launcher.lock')
    try:
        process_check = lambda target: closed_app(target, external_launcher_pid=os.getpid())
        process_check(app)
        session = UpdateSession(app, work, process_check=process_check, launcher=sys.executable)
        session.recover()
        metadata(app)
        update_result=startup_update(app, work, stage=session.stage, install=session.install)
        process_check(app)
        if args.update_only:
            print(json.dumps(update_result))
            return
        if args.after_exit and not update_result.get('installed'):
            # The user closed the app; it is opened again only for a new version.
            return
        # Official unmodified MXU owns any standard Windows UAC prompt.
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        from maalimbus.device.native_agent import native_temp
        with native_temp(app):
            client=subprocess.Popen([str(app/'MaaLimbus.exe')], cwd=app, startupinfo=startup,
                                    env=dict(os.environ))
            # Native socket scratch must outlive the GUI and its Agent children.
            # The launcher lease is separate from the system gameplay lease.
            lease.close()
            client.wait()
    finally:
        lease.close()


if __name__ == '__main__':
    main()
