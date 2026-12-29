"""Storage tidies itself: the evidence archive and the build's rollback copies.

2026-11-29: the archive beside the install had reached 44 GB, because frames left the
installation and were never trimmed, and rollback copies and build leftovers were only
ever cleaned by hand. The user: "不要每次都是说手动删".
"""
import json
import os
import sys
import time
from pathlib import Path

from maalimbus.evidence import capture_retention as cr
import pytest


@pytest.fixture(autouse=True)
def _developer_mode_on(monkeypatch):
    """These tests describe the developer-mode tidy; the default (off) is tested in
    test_developer_mode.py."""
    from maalimbus.evidence import capture_retention as _retention
    monkeypatch.setattr(_retention, 'developer_mode', lambda application_root: True)

ROOT = Path(__file__).resolve().parents[1]


def run(archive, name, days_old, size=1000):
    folder = archive / 'dist/MaaLimbus/evidence/runtime' / name
    folder.mkdir(parents=True)
    frame = folder / 'frame-0001.png'
    frame.write_bytes(b'x' * size)
    stamp = time.time() - days_old * 86400
    os.utime(frame, (stamp, stamp))
    return folder


def test_old_runs_leave_the_archive_and_the_newest_two_stay(tmp_path):
    archive = tmp_path / 'project-evidence-archive'
    old = [run(archive, 'pi-old-%d' % i, 10 + i) for i in range(3)]
    new = [run(archive, 'pi-new-%d' % i, 1 - i * .1) for i in range(2)]
    (archive / 'moved-from-project.json').write_text('[]', encoding='utf-8')
    folders, freed = cr.trim_archive(archive, 3, 10_000_000)
    assert folders == 3 and freed == 3000
    assert all(not p.exists() for p in old) and all(p.exists() for p in new)
    assert (archive / 'moved-from-project.json').exists()
    record = json.loads((archive / 'deletions.jsonl').read_text(encoding='utf-8').splitlines()[0])
    assert len(record['deleted']) == 3 and record['days'] == 3


def test_the_size_limit_deletes_oldest_first_but_never_the_newest_two(tmp_path):
    archive = tmp_path / 'a'
    runs = [run(archive, 'pi-%d' % i, 2 - i * .5, size=4000) for i in range(4)]   # all younger than 3 days
    cr.trim_archive(archive, 3, 9000)
    assert [p.exists() for p in runs] == [False, False, True, True]


def test_the_setting_chooses_the_policy(tmp_path):
    assert cr.archive_policy(tmp_path) == cr.ARCHIVE_POLICIES['3d']
    (tmp_path / 'config').mkdir()
    (tmp_path / 'config/mxu-MaaLimbus.json').write_text(json.dumps({'globalOptionValues': {
        'evidence_archive_keep': {'type': 'select', 'caseName': 'keep'}}}), encoding='utf-8')
    assert cr.archive_policy(tmp_path) == cr.DEVELOPER_ARCHIVE_CAP


def test_the_build_keeps_two_rollback_copies_and_clears_its_leftovers(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / 'tools'))
    import make_local_app
    project = tmp_path / 'proj'
    (project / 'dist/MaaLimbus').mkdir(parents=True)
    (project / 'build/launcher-x').mkdir(parents=True)
    (project / 'build/local-app-20261129000000').mkdir()            # left by an earlier build
    (project / 'build/notes').mkdir()                                # not this tool's
    monkeypatch.setattr(make_local_app, 'ROOT', project)
    for i in range(4):
        path = project / 'dist' / ('MaaLimbus.backup-%032x' % i)
        path.mkdir()
        os.utime(path, (1000 + i, 1000 + i))
    (project / 'dist' / ('MaaLimbus.staging-%032x' % 9)).mkdir()
    done = make_local_app.tidy_after_build(project / 'dist/MaaLimbus', [project / 'build/launcher-x'])
    rollback = tmp_path / 'proj-rollback'
    assert sorted(p.name for p in rollback.iterdir()) == ['MaaLimbus.backup-%032x' % 2, 'MaaLimbus.backup-%032x' % 3]
    assert not (project / 'build/launcher-x').exists() and len(done['leftovers']) == 1
    assert not (project / 'build/local-app-20261129000000').exists() and (project / 'build/notes').exists()
    assert sorted(p.name for p in (project / 'dist').iterdir()) == ['MaaLimbus']
