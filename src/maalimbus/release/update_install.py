"""What has to hold before and after an update is installed: identity, closed app, valid stage."""
import base64
import json
import os

from ..common import versions
from pathlib import Path
import subprocess

from ..common.storage import INTERFACE_LIMIT
from .update_stage import StageError, file_digest, verify_package


#: What a run writes; no package may contain it (`verify_package`).
PRIVATE = ('config', 'evidence', 'logs', 'build')


def plain_path(path):
    path = Path(os.path.abspath(path))
    for item in (path, *path.parents):
        if item.exists() and (item.is_symlink() or
                getattr(item.stat(follow_symlinks=False), 'st_file_attributes', 0) & 0x400):
            raise StageError('Linked update path rejected')
    return path


def plain_tree(root):
    plain_path(root)
    for item in root.rglob('*'):
        plain_path(item)


def metadata(app, version=None):
    path = app/'interface.json'
    if not path.is_file() or path.stat().st_size > INTERFACE_LIMIT:
        raise StageError('Invalid application metadata')
    info = json.loads(path.read_text(encoding='utf-8'))
    if (info.get('name') != 'MaaLimbus' or info.get('interface_version') != 2 or
            not versions.valid(info.get('version')) or
            info.get('github', '').rstrip('/') != 'https://github.com/sairaisaika/MaaLCB' or
            (version is not None and info.get('version') != version)):
        raise StageError('Application identity/version mismatch')
    return info


def closed_app(app, *, external_launcher_pid=None):
    """Read CIM identity locally; never print command lines or terminate processes."""
    if os.name != 'nt':
        raise StageError('Windows process verification required')
    # Base64, because PowerShell prints in the console's code page: read in another one, a
    # folder name with Chinese letters no longer matches and a running app looks closed.
    script = ('$p = Get-CimInstance Win32_Process | Select-Object ProcessId,Name,ExecutablePath,CommandLine '
              '| ConvertTo-Json -Compress; '
              '[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($p))')
    result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script],
                            capture_output=True, timeout=20)
    if result.returncode or not result.stdout.strip():
        raise StageError('Process identity unavailable')
    records = json.loads(base64.b64decode(result.stdout))
    if isinstance(records, dict):
        records = [records]
    prefix = str(app).casefold().rstrip('\\/')+'\\'
    for record in records:
        executable = (record.get('ExecutablePath') or '').replace('/', '\\').casefold()
        command = (record.get('CommandLine') or '').replace('/', '\\').casefold()
        # The copied launcher lives outside the installation, but its --app argument
        # names it. Only this process may be excluded; no app/Agent is ignored.
        if external_launcher_pid is not None and record.get('ProcessId') == external_launcher_pid:
            if (external_launcher_pid != os.getpid() or not executable or
                    executable.startswith(prefix)):
                raise StageError('Updater must execute outside the installation')
            continue
        name = (record.get('Name') or '').casefold()
        if name in ('maalimbus.exe', 'maalimbusagent.exe', 'maalimbusrunner.exe') and not executable:
            raise StageError('Application process identity unavailable')
        # Only the installation's own executable, or a copy of one that names the
        # installation with its own ``--app`` argument, is the application.  Matching
        # the path anywhere in a command line made every process that merely mentions
        # the folder look like the app: the 2026-10-15 21:41 freeze of dist/MaaLimbus
        # refused because the harness that started it carries the path in its own
        # command line, and no app process existed at all.
        names_app = (name in ('maalimbus.exe', 'maalimbusagent.exe', 'maalimbusrunner.exe')
                     and '--app' in command and prefix in command)
        if executable.startswith(prefix) or names_app:
            raise StageError('Application is still running')


def self_test(app):
    result = subprocess.run([str(app/'agent/MaaLimbusAgent.exe'), '--self-test'], cwd=app,
                            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60)
    if result.returncode:
        raise StageError('Installed Agent self-test failed')
    proof = json.loads(result.stdout.strip())
    if (proof.get('passed') is not True or proof.get('device_controller') is not False or
            Path(proof.get('application_root', '')).resolve() != app.resolve()):
        raise StageError('Installed resource root mismatch')
    return {'agent_self_test': True, 'application_root': str(app)}


def private_hashes(app):
    return {p.relative_to(app).as_posix(): file_digest(p)
            for name in PRIVATE if (app/name).exists()
            for p in (app/name).rglob('*') if p.is_file()}


def validate_install(stage, install, controller_lock):
    """Read-only checks of the stage, the installation and where the lock lies."""
    stage, install, controller_lock = map(plain_path, (stage, install, controller_lock))
    if (install == Path(install.anchor) or install == Path.home() or
            not install.is_dir() or (install/'.git').exists() or
            install in stage.parents or stage in install.parents or install == stage or
            install in controller_lock.parents):
        raise StageError('Unsafe installation/stage/lock location')
    plain_tree(stage)
    plain_tree(install)
    record = json.loads((stage/'stage-result.json').read_text(encoding='utf-8'))
    package = stage/'package'
    if (record.get('status') != 'staged' or record.get('installed') is not False or
            not versions.valid(record.get('version')) or
            Path(record.get('package', '')).resolve() != package.resolve()):
        raise StageError('Not a validated update stage')
    verify_package(package)
    new = metadata(package, record.get('version'))
    old = metadata(install)
    if versions.key(new['version']) < versions.key(old['version']):
        raise StageError('Update downgrade rejected')
    return stage, install, controller_lock, package, record
