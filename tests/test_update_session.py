"""An update exchanges the program's own files and nothing else, or puts the old ones back."""
import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from maalimbus.common import workspace
from maalimbus.release import update_session as module
from maalimbus.release.update_session import UpdateSession
from maalimbus.release.update_stage import StageError

PLAYERS = {'config/teams.json': b'my teams', 'evidence/runtime/pi-1/events.jsonl': b'rows',
           'assets/resource/base/image/gifts/mine.png': b'picture', 'my-notes.txt': b'notes',
           'docs/old/scribble.txt': b'beside an old file'}
OLD = {'MaaLimbus.exe': b'old client', 'agent/MaaLimbusAgent.exe': b'old agent', 'agent/gone.dll': b'only in the old one',
       'docs/old/page.md': b'old page', 'assets/resource/base/image/shipped.png': b'old shipped picture'}
NEW = {'MaaLimbus.exe': b'new client', 'agent/MaaLimbusAgent.exe': b'new agent', 'agent/added.dll': b'only in the new one',
       'runner/MaaLimbusRunner.exe': b'r', 'launcher/MaaLimbusLauncher.exe': b'l', 'LICENSE': b'l', 'build-info.json': b'{}',
       'maafw/MaaAgentBinary/maatouch/universal/maatouch': b'm',
       'assets/resource/base/image/shipped.png': b'new shipped picture'}


class Lease:
    def __init__(self, path): pass
    def close(self): pass


class PowerCut(BaseException):
    """Not an `Exception`: nothing of the installer may run after it."""


def package(files, version):
    files = dict(files, **{'interface.json': json.dumps(dict(
        name='MaaLimbus', interface_version=2, version=version, github='https://github.com/sairaisaika/MaaLCB')).encode()})
    files['package-manifest.json'] = json.dumps(
        {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}).encode()
    return files


def files_of(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob('*') if p.is_file()}


@pytest.fixture
def world(tmp_path):
    app = tmp_path/'边狱 公司'/'MaaLCB'
    old = package(OLD, 'v0.1.0')
    for name, data in {**old, **PLAYERS}.items():
        (app/name).parent.mkdir(parents=True, exist_ok=True)
        (app/name).write_bytes(data)

    def session(**kw):
        kw.setdefault('process_check', lambda app: None)
        kw.setdefault('validator', lambda app: dict(agent_self_test=True))
        return UpdateSession(app, app.parent/'.maalimbus-startup', lease_factory=Lease,
                             launcher=app.parent/'.maalimbus-launcher-x/MaaLimbusLauncher.exe', **kw)
    return app, session


def fetch(session, calls=None):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as archive:
        for name, data in package(NEW, 'v0.2.0').items():
            archive.writestr(name, data)
    name = 'MaaLCB-win-x64-v0.2.0.zip'
    payloads = {name: out.getvalue(), 'SHA256SUMS': (hashlib.sha256(out.getvalue()).hexdigest()+'  '+name).encode()}
    release = dict(tag_name='v0.2.0', assets=[dict(name=n, size=len(b), browser_download_url=(
        'https://github.com/sairaisaika/MaaLCB/releases/download/v0.2.0/'+n)) for n, b in payloads.items()])

    def transport(url, path, *rest):
        if calls is not None:
            calls.append(url)
        Path(path).write_bytes(payloads[url.rsplit('/', 1)[1]])
    return session.stage(release, transport=transport)


def test_the_new_version_is_complete_and_everything_of_the_player_stays(world):
    app, session = world
    updating = session()
    result = updating.install(fetch(updating)['stage'], app)
    assert result['status'] == 'installed' and result['installed'] and 'before' not in result
    assert files_of(app) == {**package(NEW, 'v0.2.0'), **PLAYERS}
    assert files_of(updating.backup) == package(OLD, 'v0.1.0')
    assert not (updating.root/'stages').exists()
    # A later start does not bring the old version back.
    assert session().recover()['status'] == 'installed' and (app/'MaaLimbus.exe').read_bytes() == b'new client'


def test_a_data_folder_of_any_size_does_not_stop_an_update(world, monkeypatch):
    app, session = world
    monkeypatch.setattr(workspace, 'size', lambda path: 31_000_000_000)
    updating = session()
    assert updating.install(fetch(updating)['stage'], app)['installed']


def test_too_little_disk_is_seen_before_anything_is_downloaded(world, monkeypatch):
    app, session = world
    calls = []
    monkeypatch.setattr(workspace.shutil, 'disk_usage', lambda path: type('U', (), dict(free=1000)))
    with pytest.raises(ValueError, match='free'):
        fetch(session(), calls)
    assert calls == [] and (app/'MaaLimbus.exe').read_bytes() == b'old client'


@pytest.mark.parametrize('answer', [RuntimeError('secret'), dict(agent_self_test=False)])
def test_a_version_that_fails_its_self_test_is_taken_back(world, answer):
    app, session = world
    before = files_of(app)

    def validator(app):
        if isinstance(answer, Exception):
            raise answer
        return answer
    updating = session(validator=validator)
    result = updating.install(fetch(updating)['stage'], app)
    assert result['status'] == 'rolled_back' and files_of(app) == before
    assert 'secret' not in updating.report.read_text(encoding='utf-8')
    assert not updating.backup.exists() and not (updating.root/'stages').exists()


def test_power_lost_at_any_move_is_undone_by_the_next_start(world, monkeypatch):
    app, session = world
    before, moves = files_of(app), 0
    whole = len(package(OLD, 'v0.1.0'))+len(package(NEW, 'v0.2.0'))
    real = module.move
    for stop_after in range(whole+1):
        updating = session(clock=lambda: 1e9*(stop_after+1))
        staged, moves = fetch(updating), 0

        def move(source, target):
            nonlocal moves
            if moves == stop_after:
                raise PowerCut()
            moves += 1
            real(source, target)
        with monkeypatch.context() as patched:
            patched.setattr(module, 'move', move)
            if stop_after == whole:
                patched.setattr(updating, 'validator', lambda app: (_ for _ in ()).throw(PowerCut()))
            with pytest.raises(PowerCut):
                updating.install(staged['stage'], app)
        if 0 < stop_after < whole:
            assert not (app/'MaaLimbus.exe').exists()       # nobody can start half a version by accident
        repair = (app/module.REPAIR).read_bytes()
        assert b'..\\.maalimbus-launcher-x\\MaaLimbusLauncher.exe" --app "%~dp0."' in repair
        assert session().recover()['status'] == 'rolled_back'
        assert files_of(app) == before


def test_power_lost_while_undoing_is_undone_too(world, monkeypatch):
    app, session = world
    before = files_of(app)
    updating = session(validator=lambda app: dict(agent_self_test=False))
    staged, real, calls = fetch(updating), module.move, []

    def move(source, target):
        if Path(source).is_relative_to(updating.backup):
            calls.append(target)
            if len(calls) == 3:
                raise PowerCut()
        real(source, target)
    with monkeypatch.context() as patched:
        patched.setattr(module, 'move', move)
        with pytest.raises(PowerCut):
            updating.install(staged['stage'], app)
    assert session().recover()['status'] == 'rolled_back' and files_of(app) == before


def test_a_damaged_backup_changes_nothing(world, monkeypatch):
    app, session = world
    updating = session(validator=lambda app: (_ for _ in ()).throw(PowerCut()))
    with pytest.raises(PowerCut):
        updating.install(fetch(updating)['stage'], app)
    (updating.backup/'MaaLimbus.exe').write_bytes(b'damaged')
    now = files_of(app)
    with pytest.raises(StageError, match='inspection'):
        session().recover()
    assert files_of(app) == now and session()._owned()['status'] == 'rollback_failed'
    with pytest.raises(StageError, match='recovery'):
        fetch(session())


def test_a_running_app_is_not_touched(world):
    app, session = world
    before = files_of(app)

    def busy(app):
        raise StageError('Application is still running')
    updating = session(process_check=busy)
    result = updating.install(fetch(updating)['stage'], app)
    assert result['status'] == 'failed' and result['local_app_preserved'] and files_of(app) == before


def test_a_version_that_failed_is_not_downloaded_again_the_same_day(world):
    app, session = world
    now, calls = [1_000_000.0], []
    updating = session(clock=lambda: now[0], validator=lambda app: dict(agent_self_test=False))
    assert updating.install(fetch(updating, calls)['stage'], app)['status'] == 'rolled_back'
    downloads = len(calls)
    now[0] += 3600
    assert fetch(session(clock=lambda: now[0]), calls)['status'] == 'deferred' and len(calls) == downloads
    now[0] += 24*3600
    assert fetch(session(clock=lambda: now[0]), calls)['status'] == 'staged' and len(calls) == 2*downloads


def test_a_file_held_for_a_moment_is_waited_for(tmp_path, monkeypatch):
    (tmp_path/'a').write_bytes(b'x')
    real, tries = module.os.replace, []

    def replace(source, target):
        tries.append(1)
        if len(tries) < 3:
            raise PermissionError('scanner')
        real(source, target)
    monkeypatch.setattr(module.os, 'replace', replace)
    monkeypatch.setattr(module.time, 'sleep', lambda seconds: None)
    module.move(tmp_path/'a', tmp_path/'b/c')
    assert (tmp_path/'b/c').read_bytes() == b'x' and len(tries) == 3


def test_a_folder_that_is_not_the_updaters_is_never_cleaned(world):
    app, session = world
    updating = session()
    updating.root.mkdir(parents=True)
    (updating.root/'keep').write_bytes(b'not ours')
    with pytest.raises(StageError, match='Unowned'):
        fetch(updating)
    assert (updating.root/'keep').read_bytes() == b'not ours'
