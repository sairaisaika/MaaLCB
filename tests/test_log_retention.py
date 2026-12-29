"""Old tasks' run logs leave for the archive, by the Storage setting.

Measured on the live installation on 2026-12-02: 307 task folders, 301 with no
screenshot left, 625 MB of records and journals that nothing ever moved.
"""
import json
import os
import time
from pathlib import Path

from maalimbus.evidence import capture_retention as cr, log_retention as lr
import pytest


@pytest.fixture(autouse=True)
def _developer_mode_on(monkeypatch):
    """These tests describe the developer-mode tidy; the default (off) is tested in
    test_developer_mode.py."""
    from maalimbus.evidence import capture_retention as _retention
    monkeypatch.setattr(_retention, 'developer_mode', lambda application_root: True)

NOW = 2_000_000_000.0
DAY = 86400


def task(root, name, age_days, *, closed=True, scope=None, png=False):
    folder = root / 'evidence/runtime' / name
    folder.mkdir(parents=True)
    rows = [dict(event='mirror_loop_start', run_scope=scope)] if scope else [dict(event='preflight_passed')]
    if closed:
        rows.append(dict(event='main_task_stopped', passed=True))
    (folder / 'events.jsonl').write_text('\n'.join(json.dumps(r) for r in rows), encoding='utf-8')
    (folder / 'frame-0001.json').write_text(json.dumps(dict(frame='frame-0001', scene='HOME')), encoding='utf-8')
    (folder / 'run.log').write_text('one line', encoding='utf-8')
    if png:
        (folder / 'frame-0001.png').write_bytes(b'png')
    stamp = NOW - age_days * DAY
    for path in folder.iterdir():
        os.utime(path, (stamp, stamp))
    return folder


def project(tmp_path, monkeypatch):
    root = tmp_path / 'project'
    (root / 'config').mkdir(parents=True)
    monkeypatch.setattr(lr.capture_retention, '_reference_keep', lambda root, state=True: set())
    return root


def setting(root, **values):
    (root / 'config/mxu-MaaLimbus.json').write_text(json.dumps({'globalOptionValues': values}), encoding='utf-8')


def test_old_finished_folders_without_screenshots_are_moved_whole(tmp_path, monkeypatch):
    root = project(tmp_path, monkeypatch)
    old = task(root, 'pi-old', 20)
    recent = task(root, 'pi-recent', 5)
    pictures = task(root, 'pi-pictures', 30, png=True)
    open_task = task(root, 'pi-open', 0.1, closed=False)
    newest = [task(root, 'pi-new-%d' % i, 0.01 * i) for i in range(1, 6)]
    summary = lr.tidy(root, now=NOW)
    assert summary['days'] == 14 and summary['moved'] == 1 and summary['files'] == 3 and summary['left'] == 0
    archive = tmp_path / 'project-evidence-archive/evidence/runtime/pi-old'
    assert not old.exists() and sorted(p.name for p in archive.iterdir()) == ['events.jsonl', 'frame-0001.json', 'run.log']
    assert all(p.exists() for p in (recent, pictures, open_task, *newest))
    line = json.loads((tmp_path / 'project-evidence-archive/log-moves.jsonl').read_text(encoding='utf-8'))
    assert line['path'] == 'evidence/runtime/pi-old' and line['files'] == 3 and line['days'] == 14
    # Done for today: the stamp is written and the next task's end does nothing.
    assert not lr.due(root, now=time.time())


def test_the_switch_moves_them_after_three_days(tmp_path, monkeypatch):
    root = project(tmp_path, monkeypatch)
    setting(root, evidence_logs_eager={'type': 'switch', 'value': True})
    five_days = task(root, 'pi-five', 5)
    two_days = task(root, 'pi-two', 2)
    for i in range(1, 6):
        task(root, 'pi-new-%d' % i, 0.01 * i)
    summary = lr.tidy(root, now=NOW)
    assert summary['days'] == 3 and summary['moved'] == 1 and not five_days.exists() and two_days.exists()


def test_the_run_in_progress_and_cited_folders_stay(tmp_path, monkeypatch):
    root = project(tmp_path, monkeypatch)
    (root / 'config/user-run-ledger.json').write_text(json.dumps(dict(active=dict(id='run-a'))), encoding='utf-8')
    of_the_run = task(root, 'pi-run', 20, scope='run-a')
    cited = task(root, 'pi-cited', 20)
    plain = task(root, 'pi-plain', 20, scope='run-finished')
    for i in range(1, 6):
        task(root, 'pi-new-%d' % i, 0.01 * i)
    monkeypatch.setattr(lr.capture_retention, '_reference_keep',
                        lambda root, state=True: {cited / 'frame-0001.json'})
    summary = lr.tidy(root, now=NOW)
    assert summary['moved'] == 1 and not plain.exists() and of_the_run.exists() and cited.exists()


def test_a_pass_out_of_time_leaves_no_stamp_and_a_stop_ends_it(tmp_path, monkeypatch):
    root = project(tmp_path, monkeypatch)
    for i in range(3):
        task(root, 'pi-old-%d' % i, 20 + i)
    for i in range(1, 6):
        task(root, 'pi-new-%d' % i, 0.01 * i)
    stopped = lr.tidy(root, now=NOW, stop=lambda: True)
    assert stopped['moved'] == 0 and stopped['left'] == 3 and lr.due(root, now=time.time())
    done = lr.tidy(root, now=NOW)
    assert done['moved'] == 3 and done['left'] == 0


def test_stop_is_answered_while_the_folders_are_still_being_chosen(tmp_path, monkeypatch):
    """Live 2026-12-20: the choice took 151 s beside the emulator and no press of Stop was heard."""
    import threading
    root = project(tmp_path, monkeypatch)
    task(root, 'pi-old', 20)
    for i in range(1, 6):
        task(root, 'pi-new-%d' % i, 0.01 * i)
    release = threading.Event()
    monkeypatch.setattr(lr, 'candidates', lambda *a, **k: release.wait(20) and [])
    began = time.monotonic()
    try:
        result = lr.tidy(root, now=NOW, stop=lambda: True)
    finally:
        release.set()
    assert result['interrupted'] and result['moved'] == 0 and time.monotonic() - began < 5
    assert lr.due(root, now=time.time()), 'an interrupted pass goes on at the next task'


def test_the_screenshot_switch_shortens_the_archive_and_keep_still_keeps(tmp_path):
    (tmp_path / 'config').mkdir()
    setting(tmp_path, evidence_capture_eager={'type': 'switch', 'value': True})
    assert cr.archive_policy(tmp_path) == (1, 2_000_000_000)
    setting(tmp_path, evidence_capture_eager={'type': 'switch', 'value': True},
            evidence_archive_keep={'type': 'select', 'caseName': 'keep'})
    assert cr.archive_policy(tmp_path) == cr.DEVELOPER_ARCHIVE_CAP
    setting(tmp_path, evidence_capture_eager={'type': 'switch', 'value': False})
    assert cr.archive_policy(tmp_path) == cr.ARCHIVE_POLICIES['3d'] and not cr.storage_switch(tmp_path, 'evidence_capture_eager')


def test_a_moved_log_folder_is_a_run_the_archive_can_trim(tmp_path):
    archive = tmp_path / 'a'
    old = archive / 'evidence/runtime/pi-logs-only'
    old.mkdir(parents=True)
    (old / 'events.jsonl').write_text('{}', encoding='utf-8')
    stamp = time.time() - 10 * DAY
    os.utime(old / 'events.jsonl', (stamp, stamp))
    for name in ('pi-a', 'pi-b'):
        (archive / 'evidence/runtime' / name).mkdir(parents=True)
        (archive / 'evidence/runtime' / name / 'events.jsonl').write_text('{}', encoding='utf-8')
    assert cr.trim_archive(archive, 3, 5_000_000_000)[0] == 1 and not old.exists()


def test_both_switches_are_in_the_storage_settings():
    from pathlib import Path
    data = json.loads((Path(__file__).resolve().parents[1] / 'assets/interface.json').read_text(encoding='utf-8'))
    storage = next(s for s in data['setting'] if s['name'] == 'storage')
    assert storage['option'] == ['developer_mode', 'evidence_archive_keep', 'evidence_capture_eager', 'evidence_logs_eager']
    for name in ('developer_mode', 'evidence_capture_eager', 'evidence_logs_eager'):
        assert data['option'][name]['type'] == 'switch' and data['option'][name]['default_case'] == 'No'
        assert name in data['global_option']


def test_an_open_file_holds_only_its_own_folder_and_the_next_pass_finishes_it(tmp_path, monkeypatch):
    root = project(tmp_path, monkeypatch)
    real, real_replace, held = os.rename, os.replace, [True]
    monkeypatch.setattr(lr, 'KEEP_RECENT', 1)
    first, second = task(root, 'pi-1', 30), task(root, 'pi-2', 29)
    task(root, 'pi-9', 1)
    (first / 'zz-open.log').write_text('x', encoding='utf-8')

    def rename(source, target):
        if held[0] and Path(source) == first:
            raise PermissionError('open')
        real(source, target)

    def replace(source, target):
        if held[0] and Path(source).name == 'zz-open.log':
            raise PermissionError('open')
        real_replace(source, target)
    monkeypatch.setattr(lr.os, 'rename', rename)
    monkeypatch.setattr(lr.os, 'replace', replace)
    summary = lr.tidy(root, now=NOW)
    assert summary['held'] == summary['left'] == 1 and not second.exists()
    assert (first / 'events.jsonl').exists()
    held[0] = False
    assert lr.tidy(root, now=NOW)['moved'] == 1 and not first.exists()
