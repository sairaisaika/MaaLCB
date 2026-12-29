"""Old tasks' run logs leave the installation for the archive beside it.

Every task leaves a folder under ``evidence/runtime``: its journal, its result, and one
small record per screenshot. The screenshots are tidied by `capture_retention`; the
records never were. Measured on the live installation on 2026-12-02: 307 task folders,
301 of them with no screenshot left, 48,000 record files and journals, 625 MB, half of
it older than three days, and growing with every task.

A folder is moved, whole, when it holds no screenshot any more, its task has ended, it
is not one of the newest few, it is older than the setting allows, it is not part of
the Mirror run in progress and nothing outside the program's own state cites it. It is
moved to the same path inside the archive (`<project>-evidence-archive`), where the
archive's own setting deletes old runs; nothing is deleted here. One line per moved
folder is appended to ``log-moves.jsonl`` in the archive.

The setting (Settings -> Storage -> "tidy run logs more often") chooses the age: 14
days without it, 3 days with it.
"""
import json
import os
import time
from pathlib import Path

from . import capture_retention
from ..common import workspace

DAYS = 14
EAGER_DAYS = 3
#: Outside developer mode (capture_retention.DEVELOPER_SWITCH) run logs leave after a day.
LEAN_DAYS = 1
#: The newest task folders of each runtime folder always stay.
KEEP_RECENT = 5
#: The pass runs at the end of a task, at most this often, and for at most this long.
EVERY_SECONDS = 20 * 3600
SECONDS = 45.0
STAMP = '.log-tidy'
SWITCH = 'evidence_logs_eager'


def days(application_root):
    """How old a task folder must be before its logs leave, by the player's setting."""
    if not capture_retention.developer_mode(application_root):
        return LEAN_DAYS
    return EAGER_DAYS if capture_retention.storage_switch(application_root, SWITCH) else DAYS


def _mode(application_root):
    return 'developer' if capture_retention.developer_mode(application_root) else 'lean'


def _stamp(application_root):
    return capture_retention.roots(application_root)[1][-1] / STAMP


def due(application_root, now=None):
    """Whether the last complete pass is older than `EVERY_SECONDS`, or ran in the other mode.

    Turning developer mode off makes the next task's end clean what it kept, rather
    than up to a day later.
    """
    now = time.time() if now is None else now
    try:
        stamp = _stamp(application_root)
        if stamp.read_text(encoding='utf-8').split()[1:] != [_mode(application_root)]:
            return True
        return now - stamp.stat().st_mtime >= EVERY_SECONDS
    except (OSError, UnicodeError):
        return True


def _written(folder):
    try:
        return (folder / 'events.jsonl').stat().st_mtime
    except OSError:
        return folder.stat().st_mtime


def candidates(application_root, current=None, *, age_days=None, now=None):
    """The task folders whose logs may leave, oldest first: ``[(folder, age_days)]``."""
    root, runtimes = capture_retention.roots(application_root)
    now = time.time() if now is None else now
    limit = (days(application_root) if age_days is None else age_days) * 86400
    current = None if current is None else Path(current).resolve()
    found = []
    for runtime in runtimes:
        if not runtime.is_dir() or workspace._linked(runtime):
            continue
        folders = [p for p in runtime.iterdir() if p.is_dir() and not workspace._linked(p)]
        newest = set(sorted(folders, key=_written)[-KEEP_RECENT:])
        for folder in folders:
            if folder in newest or folder.resolve() == current:
                continue
            age = now - _written(folder)
            if age < limit or any(folder.glob('frame-*.png')):
                continue
            found.append((folder, age / 86400))
    if not found:
        return []
    pinned = {path.parent for path in capture_retention._reference_keep(root, state=False)}
    active = None
    kept = []
    for folder, age in sorted(found, key=lambda pair: -pair[1]):
        if folder.resolve() in pinned or folder in pinned:
            continue
        rows = []
        try:
            for line in (folder / 'events.jsonl').read_text(encoding='utf-8').splitlines():
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    rows.append(row)
        except OSError:
            pass
        if not capture_retention._finished(folder, rows):
            continue
        scopes = capture_retention._scopes(rows)
        if scopes:
            if active is None:
                active = capture_retention._active_scopes(folder)
            if scopes & active:
                continue
        kept.append((folder, age))
    return kept


def _move_folder(folder, root):
    """Move every file of `folder` to the same path in the archive; ``(files, bytes)``."""
    target = root.parent / (root.name + capture_retention.ARCHIVE_SUFFIX) / folder.relative_to(root)
    files = size = 0
    if not target.exists():
        # The archive has nothing of this task yet: the folder moves in one rename. A long
        # Mirror run's folder holds thousands of records, and one rename each took seconds.
        for path in folder.rglob('*'):
            if path.is_file():
                files += 1
                size += path.stat().st_size
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.rename(folder, target)
            return files, size
        except OSError:
            files = size = 0            # a file is open somewhere: move what can be moved
    # The journal last: without it an interrupted folder would never be chosen again.
    for path in sorted((p for p in folder.rglob('*') if p.is_file()), key=lambda p: (p.name == 'events.jsonl', p)):
        place = target / path.relative_to(folder)
        place.parent.mkdir(parents=True, exist_ok=True)
        amount = path.stat().st_size
        if place.exists():
            # The archive already holds a file of this name (a screenshot's record moved
            # earlier, or an interrupted pass). The same bytes need no second copy; other
            # bytes are kept beside it rather than written over.
            if capture_retention.digest(place) == capture_retention.digest(path):
                path.unlink()
                files += 1
                size += amount
                continue
            place = place.with_name(place.name + '.from-installation')
        os.replace(path, place)
        files += 1
        size += amount
    for directory in sorted((p for p in folder.rglob('*') if p.is_dir()), reverse=True):
        try:
            directory.rmdir()
        except OSError:
            pass
    try:
        folder.rmdir()
    except OSError:
        pass
    return files, size


def tidy(application_root, current=None, *, now=None, stop=None, seconds=SECONDS):
    """Move what `candidates` allows, within `seconds`; returns a summary.

    A pass that did not reach every folder leaves no stamp and goes on at the end of the
    next task. `stop` is a callable that answers true once the user pressed Stop.
    """
    started = time.monotonic()
    root, _ = capture_retention.roots(application_root)
    age = days(application_root)
    summary = dict(kind='log_retention', days=age, moved=0, files=0, moved_bytes=0, left=0)
    chosen = capture_retention.unless_stopped(stop, candidates, application_root, current, age_days=age, now=now)
    if chosen is None:
        # Stop was pressed while the folders were being chosen; nothing was moved.
        return dict(summary, interrupted=True, seconds=round(time.monotonic() - started, 1))
    archive = root.parent / (root.name + capture_retention.ARCHIVE_SUFFIX)
    for index, (folder, old) in enumerate(chosen):
        if (stop is not None and stop()) or time.monotonic() - started > seconds:
            summary['left'] = len(chosen) - index
            break
        try:
            files, size = _move_folder(folder, root)
        except OSError:
            summary['held'] = summary.get('held', 0) + 1    # a file is open; the next pass goes on
            continue
        archive.mkdir(parents=True, exist_ok=True)
        with (archive / 'log-moves.jsonl').open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(dict(utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                                         path=folder.relative_to(root).as_posix(), files=files, bytes=size,
                                         age_days=round(old, 1), days=age), ensure_ascii=False) + '\n')
        summary['moved'] += 1
        summary['files'] += files
        summary['moved_bytes'] += size
    summary['left'] += summary.get('held', 0)
    if not summary['left']:
        stamp = _stamp(application_root)
        try:
            stamp.parent.mkdir(parents=True, exist_ok=True)
            stamp.write_text(time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()) + ' ' + _mode(application_root),
                             encoding='utf-8')
        except OSError:
            pass
        # A host that only runs short tasks never reaches the screenshot tidy, which is
        # where the archive is trimmed; trim it here as well, by the same setting.
        policy = capture_retention.archive_policy(application_root)
        if policy is not None and (summary['moved'] or not capture_retention.developer_mode(application_root)):
            trimmed, trimmed_bytes = capture_retention.trim_archive(
                archive, *policy, keep_runs=capture_retention.archive_keep_runs(application_root))
            summary.update(archive_trimmed=trimmed, archive_trimmed_bytes=trimmed_bytes)
    summary['seconds'] = round(time.monotonic() - started, 1)
    return summary
