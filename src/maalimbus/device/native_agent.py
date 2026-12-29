"""Private, writable native socket scratch space; no system permission changes."""
from contextlib import contextmanager
import os
from pathlib import Path
import tempfile

from ..common.workspace import live_writes, reserve_output


def scratch_bases(application_root):
    """Where the scratch folder may lie: in the application, else in the user's own data."""
    app=Path(application_root).resolve()
    workspace=app.parent.parent if app.parent.name=='dist' else app
    yield workspace/'build/native-agent-tmp'
    yield Path(os.environ.get('LOCALAPPDATA') or Path.home()/'AppData/Local')/'MaaLimbus/t'


def writable_scratch(application_root):
    """A new folder proven to exist and to be writable: libzmq ends the process without one.

    Its length does not matter: Agent and client met with TEMP of up to 246 bytes, Chinese
    names included (2026-12-20). Until then a limit of 80 refused ordinary folders.
    """
    refused=None
    for base in scratch_bases(application_root):
        try:
            for parent in (base,*base.parents):
                if parent.is_symlink() or getattr(parent,'is_junction',lambda:False)():
                    raise ValueError('Native scratch directory cannot use linked paths')
            # Starting the Agent is a live task: like the evidence it writes while running, its
            # socket scratch is checked against free disk space, not against the project-folder
            # warning line. A folder 4 MB over that line once refused the start outright and
            # left the GUI on "Starting" (2026-11-22); the run itself already only warns.
            with live_writes():
                reserve_output(base,1_000_000,application_root=application_root)
            base.mkdir(parents=True,exist_ok=True)
            scratch=tempfile.TemporaryDirectory(prefix='n-',dir=base,ignore_cleanup_errors=True)
            probe=Path(scratch.name)/'write-probe'
            probe.write_bytes(b'owned native socket scratch');probe.unlink()
            return scratch
        except (OSError,ValueError) as error:
            refused=refused or error
    raise refused


@contextmanager
def native_temp(application_root):
    """Keep one per-process directory alive for the native process session.

    Maa/ZeroMQ uses TEMP internally even with its supported loopback TCP mode.
    Never change system/user environment settings or reuse another session's
    socket directory. The caller must keep this context alive through shutdown.
    """
    previous={key:os.environ.get(key) for key in ('TEMP','TMP')}
    with writable_scratch(application_root) as directory:
        directory=Path(directory)
        try:
            for key in previous:os.environ[key]=str(directory)
            yield directory
        finally:
            for key,value in previous.items():
                if value is None:os.environ.pop(key,None)
                else:os.environ[key]=value


def tcp_compatibility(settings):
    """One explicit app-setting repair, preserving every other configuration."""
    import copy
    if not isinstance(settings,dict) or not isinstance(settings.get('settings'),dict):
        raise ValueError('Existing MXU settings object required')
    result=copy.deepcopy(settings)
    result['settings']['tcpCompatMode']=True
    return result
