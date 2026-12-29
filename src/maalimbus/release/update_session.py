"""Install one verified release into a closed installation, or leave the old one.

Only the program's own files are exchanged: those the old package or the new package names
in its manifest. Each old one moves to a backup beside the installation and the new one
moves into its place, on the same disk, so nothing is copied. Everything else in the folder
(settings, evidence, downloaded pictures, a player's own files) is never touched.

What is about to move is written down first, so an interruption can be undone at the next
start of the launcher. Until then a small repair file in the folder starts exactly that.
The caller holds the launcher lease.
"""
import hashlib
import os
import shutil
import time
from pathlib import Path

from ..common.controller_lease import ControllerLease
from ..common.storage import read_json, write_json
from ..common.workspace import require_disk_space
from .archives import safe_name
from .update_install import closed_app, metadata, plain_path, plain_tree, self_test, validate_install
from .update_stage import StageError, file_digest, package_name, stage_release

HEADROOM = 64 * 1024 * 1024
#: The package, its unpacked files and room to spare, as a multiple of the download.
ROOM = 4
#: A slow line may take this long; a line that stops answering fails after seconds.
DOWNLOAD_SECONDS = 3600
#: How long the same version is left alone after it could not be fetched or installed.
FETCH_AGAIN, INSTALL_AGAIN = 3600, 24 * 3600
#: A virus scanner may hold a file it has just seen for a moment.
MOVE_TRIES, MOVE_PAUSE = 20, .25
REPAIR = '更新没有完成-双击修复.cmd'
TERMINAL = {'installed', 'rolled_back', 'failed'}
STATES = TERMINAL | {'staging', 'replacing', 'rollback_failed'}


def manifest(folder):
    """The files a package says it consists of, each a plain relative path."""
    names = read_json(folder/'package-manifest.json', limit=4*1024*1024)
    if not isinstance(names, dict) or not names or any(safe_name(name) != name for name in names):
        raise StageError('Package manifest missing or invalid')
    return [*names, 'package-manifest.json']


def move(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    for left in reversed(range(MOVE_TRIES)):
        try:
            return os.replace(source, target)
        except PermissionError:
            if not left:
                raise
            time.sleep(MOVE_PAUSE)


class UpdateSession:
    def __init__(self, app, work, *, temporary_root=None, process_check=closed_app, validator=self_test,
                 lease_factory=ControllerLease, launcher=None, clock=time.time):
        self.app, self.work = map(plain_path, (app, work))
        if (self.app == Path(self.app.anchor) or self.app == Path.home() or (self.app/'.git').exists()
                or self.work == self.app or self.work.is_relative_to(self.app)):
            raise StageError('Unsafe installation or transaction work location')
        key = hashlib.sha256(str(self.app).casefold().encode('utf8')).hexdigest()[:24]
        # Beside the installation: the same disk, and the same place at every start.
        self.root = plain_path(Path(temporary_root or self.app.parent)/('MaaLimbus-update-'+key))
        if self.root.is_relative_to(self.app) or self.app.is_relative_to(self.root):
            raise StageError('Update session must be outside the installation')
        self.report, self.backup = self.root/'transaction.json', self.root/'backup'
        self.process_check, self.validator, self.lease_factory = process_check, validator, lease_factory
        self.launcher, self.clock = launcher, clock
        self.result = None

    # -- the record -----------------------------------------------------------------------

    def _owned(self):
        plain_tree(self.root)
        if not self.report.is_file():
            raise StageError('Unowned update directory; nothing removed')
        data = read_json(self.report, limit=16*1024*1024)
        if (not isinstance(data, dict) or data.get('schema') != 2 or data.get('install') != str(self.app)
                or data.get('status') not in STATES):
            raise StageError('Invalid update session ownership or state')
        return data

    def _save(self, **changes):
        self.result.update(changes, at=self.clock())
        write_json(self.report, self.result)

    def _proof(self):
        """The record without its file lists, which are long and only matter to a recovery."""
        return {key: value for key, value in self.result.items() if key not in ('before', 'added')}

    def _discard(self, *names):
        for name in names:
            path = plain_path(self.root/name)
            if path.is_dir():
                plain_tree(path)
                shutil.rmtree(path)

    def _reserve(self, additional):
        require_disk_space(self.app.parent, additional+HEADROOM)

    # -- fetch ----------------------------------------------------------------------------

    def _left_alone(self, version):
        """Whether this version failed so recently that it is not fetched again yet."""
        old = self._owned() if self.root.exists() else {}
        if old.get('version') != version or old.get('status') not in ('failed', 'rolled_back'):
            return False
        wait = FETCH_AGAIN if old.get('reason') == 'fetch' else INSTALL_AGAIN
        return 0 <= self.clock()-old.get('at', 0) < wait

    def stage(self, release, unused_root=None, **kwargs):
        """Download and verify the release; the installation is not touched."""
        version = release.get('tag_name')
        if self._left_alone(version):
            return dict(status='deferred', reason='failed_recently', installed=False)
        if self.root.exists():
            if self._owned()['status'] in ('replacing', 'rollback_failed'):
                raise StageError('Unresolved update requires recovery before another download')
            self._discard('stages', 'backup')
        self.result = dict(schema=2, install=str(self.app), version=version, installed=False,
                           rolled_back=False, game_input_sent=False)
        self._save(status='staging')
        try:
            self._reserve(ROOM*sum(asset['size'] for asset in release.get('assets') or ()
                                   if asset.get('name') == package_name(version)))
            staged = stage_release(release, self.root/'stages', reserve=self._reserve, discard_archive=True,
                                   **dict(kwargs, timeout=DOWNLOAD_SECONDS))
        except Exception:
            self._save(status='failed', reason='fetch')
            self._discard('stages')
            raise
        if staged['status'] != 'staged':
            self._save(status='failed', reason='fetch')
            self._discard('stages')
        return staged

    # -- exchange -------------------------------------------------------------------------

    def _plan(self, package):
        """The old files that leave (with their hashes) and the new names nothing stands at."""
        old, new = manifest(self.app), manifest(package)
        leaving = {}
        for name in (*old, *new):
            if name.casefold() not in leaving and (self.app/name).is_file():
                leaving[name.casefold()] = name
        before = {name: file_digest(self.app/name) for name in leaving.values()}
        return before, [name for name in new if name.casefold() not in leaving], new

    def _repair_file(self):
        """A way back a player can find while the program itself is incomplete."""
        launcher = Path(self.launcher) if self.launcher else None
        if launcher and launcher.parent.parent == self.app.parent:
            # Relative and in ASCII, so that no console code page can break the path.
            (self.app/REPAIR).write_bytes(('@echo off\r\nstart "" "%%~dp0..\\%s\\%s" --app "%%~dp0."\r\n' % (
                launcher.parent.name, launcher.name)).encode('ascii'))

    def _drop_empty_folders(self, names):
        for folder in sorted({parent for name in names for parent in Path(name).parents if parent.parts},
                             key=lambda path: len(path.parts), reverse=True):
            try:
                (self.app/folder).rmdir()
            except OSError:
                pass        # not empty: something of the player's, or of the new version, is in it

    def _exchange(self, package, before, new):
        # The program's own start file goes first and comes last, so a half exchanged
        # installation cannot be started by accident.
        last = lambda name: name == 'MaaLimbus.exe'
        for name in sorted(before, key=last, reverse=True):
            move(self.app/name, self.backup/name)
        self._drop_empty_folders(before)
        for name in sorted(new, key=last):
            move(package/name, self.app/name)

    def _restore(self):
        """Put every old file back. Nothing is changed unless all of them are proven to exist."""
        before, added = self.result.get('before'), self.result.get('added')
        if (not isinstance(before, dict) or not before or not isinstance(added, list)
                or any(safe_name(name) != name for name in (*before, *added))):
            raise StageError('Update record incomplete; nothing changed')
        self.process_check(self.app)
        waiting = []
        for name, digest in before.items():
            if (self.backup/name).is_file():
                waiting.append(name)
            here = self.backup/name if name in waiting else self.app/name
            if not here.is_file() or file_digest(here) != digest:
                raise StageError('An old program file is not proven; nothing changed')
        for name in added:
            (self.app/name).unlink(missing_ok=True)
        self._drop_empty_folders(added)
        for name in sorted(waiting, key=lambda name: name == 'MaaLimbus.exe'):
            move(self.backup/name, self.app/name)
        (self.app/REPAIR).unlink(missing_ok=True)
        self._save(status='rolled_back', installed=False, rolled_back=True)
        self._discard('stages', 'backup')

    def recover(self):
        """Undo an interrupted exchange. Call it before reading anything of the installation."""
        if not self.root.exists():
            return None
        self.result = self._owned()
        if self.result['status'] in ('replacing', 'rollback_failed'):
            lease = self.lease_factory(self.work/'controller.lock')
            try:
                self._restore()
            except Exception:
                self._save(status='rollback_failed')
                raise StageError('Update recovery requires retained backup inspection') from None
            finally:
                lease.close()
        elif self.result['status'] == 'staging':
            self._save(status='failed', reason='fetch')
            self._discard('stages')
        return self._proof()

    def install(self, stage, target):
        if plain_path(target) != self.app:
            raise StageError('Update target differs from session owner')
        stage = plain_path(stage)
        if not stage.is_relative_to(self.root/'stages'):
            raise StageError('Stage outside this update session')
        self.result = self._owned()
        if self.result['status'] != 'staging':
            raise StageError('Session is not ready to install')
        lease = None
        try:
            _, _, lock, package, record = validate_install(stage, self.app, self.work/'controller.lock')
            lease = self.lease_factory(lock)
            self.process_check(self.app)
            before, added, new = self._plan(package)
            self._save(status='replacing', version=record['version'], before=before, added=added,
                       backup=str(self.backup))
            self._repair_file()
            self._exchange(package, before, new)
            self._verify(record['version'])
            (self.app/REPAIR).unlink(missing_ok=True)
            self._save(status='installed', installed=True)
        except Exception as error:
            self._undo(type(error).__name__)
        finally:
            if lease is not None:
                lease.close()
        if self.result['status'] == 'installed':
            self._discard('stages')
        return self._proof()

    def _verify(self, version):
        metadata(self.app, version)
        for name, digest in read_json(self.app/'package-manifest.json', limit=4*1024*1024).items():
            if file_digest(self.app/name) != digest.lower():
                raise StageError('Installed file mismatch')
        proof = self.validator(self.app)
        if not isinstance(proof, dict) or proof.get('agent_self_test') is not True:
            raise StageError('Installed verification missing')
        self.result['verification'] = proof

    def _undo(self, error_type):
        self.result['error_type'] = error_type
        if self.result['status'] != 'replacing':
            self._save(status='failed', reason='install', local_app_preserved=True, replacement_started=False)
            self._discard('stages')
            return
        try:
            self._restore()
        except Exception:
            self._save(status='rollback_failed', installed=False)
