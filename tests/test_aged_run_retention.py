"""Older finished runs leave for the archive whole; program state no longer pins their images.

Live 2026-11-28: 7.1 GB of frames in 134 run folders, over a 3 GB warning line, and each
task's reclaim moved almost nothing ("still referenced, not moved"), because only a few
kinds of frame of a run that ended `passed` could move and nearly every task ends on a
stop. The data folder the install is bound to was never read for references either.
"""
import json
import os
import time

from maalimbus.evidence import capture_retention as retention
from maalimbus.common import workspace
from maalimbus.common.storage import write_json
from test_capture_retention import run
import pytest


@pytest.fixture(autouse=True)
def _developer_mode_on(monkeypatch):
    """These tests describe the developer-mode tidy; the default (off) is tested in
    test_developer_mode.py."""
    from maalimbus.evidence import capture_retention as _retention
    monkeypatch.setattr(_retention, 'developer_mode', lambda application_root: True)


def runs(root, count):
    folders = []
    for index in range(count):
        folder = run(root, 'pi-%02d' % index, closed=True)
        stamp = time.time() - 1000 + index
        os.utime(folder / 'events.jsonl', (stamp, stamp))
        folders.append(folder)
    return folders


def test_older_finished_runs_move_whole_and_the_newest_five_keep_their_structure(tmp_path, monkeypatch):
    root = tmp_path / 'project'
    folders = runs(root, 7)
    current = run(root, 'pi-99')
    groups = retention.diagnostic_groups(root, current)
    moving = {png for members in groups for png, record, data in members}
    for folder in folders[:2]:
        assert {p for p in folder.glob('frame-*.png')} <= moving
    for folder in folders[2:]:
        # The five newest keep their first frame and their tail as before.
        assert folder / 'frame-0001.png' not in moving and folder / 'frame-0014.png' not in moving
    # The run in progress is never aged (its intermediate frames follow the old rules).
    assert not any(png.parent == current and data.get('_retention') for members in groups
                   for png, record, data in members)


def test_program_state_does_not_hold_an_aged_runs_images_but_the_run_in_progress_keeps_them(tmp_path, monkeypatch):
    """2026-11-29: ledgers and transactions pinned 1,200 of 1,224 old frames for ever.

    Only the image leaves; the frame's record stays, so what the state cites is readable.
    A folder of the run still in progress is never aged, whatever its age.
    """
    root = tmp_path / 'project'
    folders = runs(root, 7)
    data = tmp_path / 'private'
    data.mkdir()
    (root / 'config').mkdir()
    write_json(root / 'config/user-data-root.json', dict(version=1, directory=str(data)))
    pinned = folders[0] / 'frame-0005.json'
    write_json(data / 'user-shop-run.json', dict(proof=dict(path=str(pinned))))
    assert pinned in workspace.protected_evidence(root)
    assert pinned not in workspace.protected_evidence(root, state=False)
    groups = retention.diagnostic_groups(root, run(root, 'pi-99'))
    moving = {png for members in groups for png, record, data_ in members}
    assert folders[0] / 'frame-0005.png' in moving and pinned.exists()
    # The same folder written by the run in progress keeps what its state names.
    with (folders[0] / 'events.jsonl').open('a', encoding='utf-8') as handle:
        handle.write(json.dumps(dict(event='page_checkpoint', run_scope='a' * 32)) + chr(10))
    stamp = time.time() - 1000
    os.utime(folders[0] / 'events.jsonl', (stamp, stamp))
    write_json(data / 'user-run-ledger.json', dict(active=dict(id='a' * 32, team=2)))
    groups = retention.diagnostic_groups(root, run(root, 'pi-98'))
    moving = {png for members in groups for png, record, data_ in members}
    assert folders[0] / 'frame-0005.png' not in moving
    # A binding that is not one is ignored, not trusted.
    write_json(root / 'config/user-data-root.json', dict(version=2, directory=str(data)))
    assert workspace.bound_data_directories(root) == []


def test_an_unfinished_old_run_is_not_aged(tmp_path, monkeypatch):
    root = tmp_path / 'project'
    folders = runs(root, 6)
    open_run = run(root, 'pi-00-open')
    # Quiet for less than ABANDONED_FOLDER_SECONDS: possibly still being written.
    stamp = time.time() - 600
    os.utime(open_run / 'events.jsonl', (stamp, stamp))
    groups = retention.diagnostic_groups(root, run(root, 'pi-99'))
    moving = {png for members in groups for png, record, data in members}
    assert not any(png.parent == open_run and data.get('_retention') for members in groups
                   for png, record, data in members)
    assert folders[0] / 'frame-0001.png' in moving


def test_a_run_killed_long_ago_ages_like_a_finished_one(tmp_path, monkeypatch):
    # 64 of 141 live folders had no closing event (the app quit, a Stop, a crash).
    root = tmp_path / 'project'
    folders = runs(root, 6)
    killed = run(root, 'pi-00-killed')
    stamp = time.time() - retention.STALE_RUN_SECONDS - 60
    os.utime(killed / 'events.jsonl', (stamp, stamp))
    groups = retention.diagnostic_groups(root, run(root, 'pi-99'))
    assert any(png.parent == killed and data.get('_retention') for members in groups
               for png, record, data in members)


def test_a_tidy_with_nothing_new_skips_the_full_plan(tmp_path, monkeypatch):
    monkeypatch.setattr(retention, '_SETTLE_STATE', {})
    root = tmp_path / 'project'
    folders = runs(root, 7)
    pinned = folders[0] / 'frame-0005.json'
    (root / 'config').mkdir()
    data = tmp_path / 'private'
    data.mkdir()
    write_json(root / 'config/user-data-root.json', dict(version=1, directory=str(data)))
    write_json(data / 'user-shop.json', dict(proof=str(pinned)))
    monkeypatch.setattr(workspace, 'BUDGET_BYTES', 50_000)
    monkeypatch.setattr(retention, 'SETTLE_HEADROOM', 1_000)
    current = run(root, 'pi-90', closed=True)
    first = retention.settle(root, current)
    assert not first.get('skipped') and first['moved'] > 0
    assert retention._SETTLE_STATE[str(root.resolve())]['fruitless'] is False
    planned = []
    real = retention._plan
    monkeypatch.setattr(retention, '_plan', lambda *a, **k: planned.append(1) or real(*a, **k))
    # A plan that moved something runs again; this one finds only the pinned frame.
    second = retention.settle(root, current)
    assert not second.get('skipped') and second['moved'] == 0 and planned == [1]
    # Nothing aged since that fruitless plan: the next tidy answers without one.
    third = retention.settle(root, current)
    assert third['skipped'] == 'nothing_new_to_reclaim' and planned == [1]
    # A newer finished run ages one more folder: the plan runs again.
    fourth = retention.settle(root, run(root, 'pi-91', closed=True))
    assert not fourth.get('skipped') and planned == [1, 1]


def test_a_run_folder_with_no_image_left_is_not_opened_again(tmp_path, monkeypatch):
    # Profiled on the live installation on 2026-12-02: 314 run folders, 301 of them
    # with no image left, and every tidy still opened their 50,000 frame records (250
    # of the plan's 400 seconds) only to drop them: a frame whose image is gone cannot
    # be moved again.
    root = tmp_path / 'project'
    folders = runs(root, 8)
    current = run(root, 'pi-99')
    for png in list(folders[0].glob('frame-*.png')):
        png.unlink()
    kept = folders[1] / 'frame-0005.png'
    for png in list(folders[1].glob('frame-*.png')):
        if png != kept:
            png.unlink()
    opened = []
    rows = retention._run_rows
    monkeypatch.setattr(retention, '_run_rows',
                        lambda folder, *a, **k: opened.append(folder) or rows(folder, *a, **k))
    groups = retention.diagnostic_groups(root, current)
    moving = {png for members in groups for png, record, data in members}
    assert folders[0] not in opened and folders[1] in opened and folders[2] in opened
    assert {png for png in moving if png.parent == folders[1]} == {kept}
    assert not any(png.parent == folders[0] for png in moving)
    assert {png for png in folders[2].glob('frame-*.png')} <= moving
    # A caller that asks about records as well (`raw_only=False`) still gets every one.
    cold = retention.diagnostic_groups(root, current, raw_only=False)
    assert len({png for members in cold for png, record, data in members if png.parent == folders[0]}) == 14


def test_a_folder_left_by_a_closed_client_is_tidied_while_its_run_goes_on(tmp_path, monkeypatch):
    """Live 2026-12-10: a shop loop was ended by closing the client; its folder held
    6,265 frames (6.9 GB), had no ending, and belonged to the Mirror run that went on in a
    later folder, so no tidy would touch it. Quiet past ABANDONED_FOLDER_SECONDS, its
    images leave; what the program's state still names stays.
    """
    root = tmp_path / 'project'
    runs(root, 6)
    data = tmp_path / 'private'
    data.mkdir()
    (root / 'config').mkdir()
    write_json(root / 'config/user-data-root.json', dict(version=1, directory=str(data)))
    left = run(root, 'pi-50-left')
    with (left / 'events.jsonl').open('a', encoding='utf-8') as handle:
        handle.write(json.dumps(dict(event='page_checkpoint', run_scope='b' * 32)) + chr(10))
    stamp = time.time() - retention.ABANDONED_FOLDER_SECONDS - 60
    os.utime(left / 'events.jsonl', (stamp, stamp))
    write_json(data / 'user-run-ledger.json', dict(active=dict(id='b' * 32, team=1)))
    pinned = left / 'frame-0007.json'
    write_json(data / 'user-shop-run.json', dict(pending=dict(before=dict(path=str(pinned)))))
    groups = retention.diagnostic_groups(root, run(root, 'pi-99'))
    moving = {png: data_ for members in groups for png, record, data_ in members}
    from_left = {png for png in moving if png.parent == left}
    assert left / 'frame-0001.png' in from_left and left / 'frame-0014.png' in from_left
    assert moving[left / 'frame-0001.png']['_retention'] == 'abandoned_task_folder'
    # The frame a pending transaction still names stays where it is.
    assert left / 'frame-0007.png' not in from_left
