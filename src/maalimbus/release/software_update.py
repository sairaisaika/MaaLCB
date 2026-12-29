"""Check for a new MaaLCB release while a task list runs; install it after the app closes.

The updater (`startup_update`, staged and installed by `UpdateSession`) used to run only
from `launcher/MaaLimbusLauncher.exe`, which nobody is told to start: the README opens
`MaaLimbus.exe`. So no update was ever checked (audit 2026-11-23). Since 2026-11-29 the
Agent checks once per task list, on the channel the user chose under Settings -> Software
update, and writes what it found to the task log. With automatic updates on, it starts the
launcher in `--after-exit` mode: a separate process that waits until every MaaLCB process
has exited (the user closed it, or the list's "end process" task did), then downloads,
verifies and installs the release with the existing rollback, and opens MaaLCB again.
Nothing is replaced while the app or a game task runs.

A local development build (`build-info.json` with `packaged_app: false`) only checks and
reports; it is never replaced by a release package.
"""
import json
import os
import subprocess
from pathlib import Path

from .startup_update import check_project_update, update_channel, update_enabled

CHANNEL_NAMES = {'stable': '正式版', 'beta': '公测版'}
#: DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
DETACHED = 0x00000008 | 0x00000200 | 0x08000000
#: The client may run its Agent inside a job that is closed with it.
BREAKAWAY = 0x01000000


def development_build(app):
    path = Path(app)/'build-info.json'
    try:
        info = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return False
    return info.get('packaged_app') is False


def start_after_exit_installer(app, *, spawn=subprocess.Popen):
    launcher = Path(app)/'launcher/MaaLimbusLauncher.exe'
    if not launcher.is_file():
        return 'launcher_missing'
    command = [str(launcher), '--after-exit']
    try:
        spawn(command, cwd=str(launcher.parent), creationflags=DETACHED | BREAKAWAY,
              close_fds=True)
    except OSError:
        # A job that forbids breakaway: start it inside the job; it may then end with the
        # client, and the next list arms it again.
        spawn(command, cwd=str(launcher.parent), creationflags=DETACHED, close_fds=True)
    return 'install_after_exit_armed'


def check_and_arm(app, *, check=check_project_update, start=start_after_exit_installer):
    """One check for this task list; returns the record and the line for the task log."""
    app = Path(app)
    if not update_enabled(app):
        return dict(status='disabled'), None
    channel = update_channel(app)
    result = dict(check(app, channel=channel))
    result['channel'] = channel
    if not result.get('newer_available'):
        return result, None
    name = '%s（%s）' % (result.get('available_version'), CHANNEL_NAMES[channel])
    if development_build(app):
        result['install'] = 'development_build_not_replaced'
        return result, '发现新版本 %s。这是本地开发版，不会自动安装。' % name
    result['install'] = start(app)
    if result['install'] != 'install_after_exit_armed':
        return result, '发现新版本 %s，但找不到更新程序，没有安排安装。' % name
    return result, ('发现新版本 %s。MaaLCB 关闭后会自动下载、校验并安装，然后重新打开；'
                    '运行中不会替换任何文件。' % name)


_LIST = {'checked': False}


def once_per_list(app, *, write=None, thread=True, installed=None):
    """Run `check_and_arm` once per Agent process (one per task list), off the task's path.

    Only the installed (frozen) Agent checks: a source checkout or a test run never asks
    GitHub anything.
    """
    import sys
    if not (getattr(sys, 'frozen', False) if installed is None else installed):
        return False
    if _LIST['checked']:
        return False
    _LIST['checked'] = True

    def work():
        try:
            record, line = check_and_arm(app)
        except Exception as error:   # an update check never fails a game task
            record, line = dict(status='check_failed', error=type(error).__name__), None
        try:
            (Path(app)/'build').mkdir(exist_ok=True)
            (Path(app)/'build/software-update-check.json').write_text(
                json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
        except OSError:
            pass
        if line:
            try:
                (write or (lambda text: print(text, flush=True)))('MaaLimbus ' + line)
            except (OSError, UnicodeError):
                pass

    if thread:
        import threading
        threading.Thread(target=work, name='software-update-check', daemon=True).start()
    else:
        work()
    return True
