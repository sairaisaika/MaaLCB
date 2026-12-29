import hashlib
import json

from agent.recognition import Journal


def sample(journal, pixels, *, released=True, owner='mirror_loader'):
    journal.begin_step()
    journal.index += 1
    name = f'frame-{journal.index:04d}'
    path = journal.directory / name
    path.with_suffix('.png').write_bytes(pixels)
    path.with_suffix('.json').write_text(json.dumps({
        'scene': 'LOADING', 'image_sha256': hashlib.sha256(pixels).hexdigest(),
    }))
    if released:
        journal.finish_diagnostic_sample((owner, 'LOADING', name, hashlib.sha256(pixels).hexdigest()))
    return path


def test_declared_wait_releases_middle_png_and_preserves_metadata(tmp_path):
    journal = Journal(tmp_path)
    first = sample(journal, b'first')
    middle = sample(journal, b'middle')
    last = sample(journal, b'last')
    assert first.with_suffix('.png').read_bytes() == b'first'
    assert not middle.with_suffix('.png').exists()
    assert middle.with_suffix('.json').is_file()
    assert last.with_suffix('.png').read_bytes() == b'last'
    rows = [json.loads(line) for line in (tmp_path / 'events.jsonl').read_text().splitlines()]
    assert [row['event'] for row in rows] == [
        'diagnostic_sample_release_intent', 'diagnostic_sample_released',
    ]
    assert rows[-1]['owner'] == 'mirror_loader'
    assert rows[-1]['record_sha256'] == hashlib.sha256(middle.with_suffix('.json').read_bytes()).hexdigest()
    assert rows[-1]['bytes'] == len(b'middle')


def test_wait_retains_bracketed_visual_change(tmp_path):
    journal = Journal(tmp_path)
    sample(journal, b'first')
    middle = sample(journal, b'middle')
    sample(journal, b'first')
    assert middle.with_suffix('.png').read_bytes() == b'middle'


def test_action_or_incomplete_step_breaks_diagnostic_series(tmp_path):
    journal = Journal(tmp_path)
    first = sample(journal, b'first')
    other = sample(journal, b'uncertainty', released=False)
    sample(journal, b'restart')
    sample(journal, b'latest')
    assert first.with_suffix('.png').is_file()
    assert other.with_suffix('.png').read_bytes() == b'uncertainty'


def test_new_wait_owner_does_not_release_previous_owner_frame(tmp_path):
    journal = Journal(tmp_path)
    sample(journal, b'first')
    middle = sample(journal, b'middle')
    sample(journal, b'new-diagnostic-series', owner='cold_start_loader')
    assert middle.with_suffix('.png').read_bytes() == b'middle'


def test_current_transaction_pin_wins_over_a_diagnostic_release(tmp_path, monkeypatch):
    from agent import recognition
    monkeypatch.setattr(recognition, 'ROOT', tmp_path)
    journal = Journal(tmp_path / 'evidence/runtime/current')
    sample(journal, b'first')
    middle = sample(journal, b'middle')
    config = tmp_path / 'config'
    config.mkdir()
    (config / 'user-transaction.json').write_text(json.dumps({
        'pending': {'before': str(middle.with_suffix('.json'))},
    }))
    sample(journal, b'last')
    assert middle.with_suffix('.png').read_bytes() == b'middle'


def animation_step(journal, *pictures, scene='UNKNOWN'):
    """One waiting step of a battle animation: one read, or a read and its immediate re-read."""
    journal.begin_step()
    names = []
    for pixels in pictures:
        journal.index += 1
        name = f'frame-{journal.index:04d}'
        path = journal.directory / name
        path.with_suffix('.png').write_bytes(pixels)
        path.with_suffix('.json').write_text(json.dumps({
            'scene': scene, 'image_sha256': hashlib.sha256(pixels).hexdigest()}))
        names.append(name)
    journal.finish_diagnostic_sample(
        ('battle_animation', 'UNKNOWN', names[0], hashlib.sha256(pictures[0]).hexdigest()))
    return names


def test_a_step_that_read_twice_puts_both_frames_in_the_wait(tmp_path):
    # live pi-20261130-173854: 282 battle-animation steps each read, named no page and
    # read again at once. A rule that knew only one-frame steps released none of the
    # 760 animation frames of that run; they stayed until the tidy after it.
    journal = Journal(tmp_path)
    animation_step(journal, b'1', b'2')
    animation_step(journal, b'3', b'4')
    animation_step(journal, b'5')
    assert sorted(p.name for p in tmp_path.glob('frame-*.png')) == ['frame-0001.png', 'frame-0005.png']
    assert len(list(tmp_path.glob('frame-*.json'))) == 5
    rows = [json.loads(line) for line in (tmp_path / 'events.jsonl').read_text().splitlines()]
    released = [row for row in rows if row['event'] == 'diagnostic_sample_released']
    assert [row['frame'] for row in released] == ['frame-0002', 'frame-0003', 'frame-0004']
    assert all(row['owner'] == 'battle_animation' and row['bytes'] == 1 and row['input_sent'] is False
               for row in released)
    intents = [row['frame'] for row in rows if row['event'] == 'diagnostic_sample_release_intent']
    assert intents == ['frame-0002', 'frame-0003', 'frame-0004']


def test_a_step_with_another_page_in_it_or_three_reads_starts_the_wait_over(tmp_path):
    journal = Journal(tmp_path)
    animation_step(journal, b'1')
    animation_step(journal, b'2')
    # The re-read named a page: this step is not a poll of the animation.
    journal.begin_step()
    for pixels, scene in ((b'3', 'UNKNOWN'), (b'4', 'BATTLE_HUD')):
        journal.index += 1
        path = journal.directory / f'frame-{journal.index:04d}'
        path.with_suffix('.png').write_bytes(pixels)
        path.with_suffix('.json').write_text(json.dumps({
            'scene': scene, 'image_sha256': hashlib.sha256(pixels).hexdigest()}))
    journal.finish_diagnostic_sample(('battle_animation', 'UNKNOWN', 'frame-0003', hashlib.sha256(b'3').hexdigest()))
    animation_step(journal, b'5', b'6', b'7')
    animation_step(journal, b'8')
    assert len(list(tmp_path.glob('frame-*.png'))) == 8


def test_what_state_pins_is_read_once_per_wait_not_once_per_frame(tmp_path, monkeypatch):
    # The read costs 0.45 s on the live installation (2026-12-01) and a battle
    # animation releases a frame at nearly every poll.
    from agent import recognition
    from maalimbus.common import workspace
    monkeypatch.setattr(recognition, 'ROOT', tmp_path)
    journal = Journal(tmp_path / 'evidence/runtime/current')
    reads = []
    real = workspace.protected_evidence
    monkeypatch.setattr(workspace, 'protected_evidence', lambda root, **kw: (reads.append(1), real(root, **kw))[1])
    for number in range(6):
        animation_step(journal, bytes([number]), bytes([100 + number]))
    assert len(list(journal.directory.glob('frame-*.png'))) == 2 and len(reads) == 1
    # Inside the installation a released frame is moved to the archive beside the
    # project, never deleted (the user's rule of 2026-11-22), and the row says where.
    archive = tmp_path.parent / (tmp_path.name + '-evidence-archive') / 'evidence/runtime/current'
    assert len(list(archive.glob('frame-*.png'))) == 10
    assert (archive / 'frame-0002.png').read_bytes() == bytes([100])
    rows = [json.loads(line) for line in (journal.directory / 'events.jsonl').read_text().splitlines()]
    moved = [row['archived'] for row in rows if row['event'] == 'diagnostic_sample_released']
    assert moved[0] == 'evidence/runtime/current/frame-0002.png' and len(moved) == 10
    # A new wait reads again, and so does one that has lasted past the trust window.
    journal.before_input = None
    journal._diagnostic_samples.clear()
    for number in range(3):
        animation_step(journal, bytes([50 + number]))
    assert len(reads) == 2
    # Below zero, not zero: two reads of a coarse clock can return the same instant
    # (the public CI's Windows runner did, 2026-12-01).
    monkeypatch.setattr(Journal, 'SAMPLE_PIN_SECONDS', -1.0)
    animation_step(journal, b'later')
    assert len(reads) == 3


def test_the_task_end_says_how_many_frames_were_released_while_it_ran(tmp_path, monkeypatch, capsys):
    # The user asked on 2026-11-30 whether used screenshots are reclaimed and whether it is logged.
    from agent import recognition
    monkeypatch.setattr(recognition, 'ROOT', tmp_path)
    monkeypatch.setattr(recognition, 'settle_evidence', lambda directory: None)
    monkeypatch.setattr(recognition, 'record_history', lambda directory, task, storage: None)
    folder = tmp_path / 'evidence/runtime/current'
    journal = Journal(folder)
    for number in range(4):
        animation_step(journal, bytes([number]) * 500_000)
    assert recognition.released_in_run(folder) == (2, 1_000_000)
    recognition.finish_task(folder, 'mirror')
    assert '随用随收等待画面截图 2 张（1 MB），移到了归档。' in capsys.readouterr().out
    quiet = tmp_path / 'evidence/runtime/quiet'
    Journal(quiet).record('main_task_stopped')
    recognition.finish_task(quiet, 'mail')
    assert '随用随收' not in capsys.readouterr().out


def test_a_screenshot_is_written_fast_and_without_loss(tmp_path, monkeypatch):
    # Measured 2026-12-02: PNG level 6 cost 277 ms a frame inside every page read, level 1
    # costs 65 ms. Both are lossless: what is read back is the picture that was taken.
    import cv2
    import numpy as np
    from agent import recognition
    monkeypatch.setattr(recognition, 'ROOT', tmp_path / 'elsewhere')
    assert recognition.FRAME_PNG_LEVEL == 1
    journal = Journal(tmp_path / 'run')
    picture = np.random.default_rng(7).integers(0, 256, (360, 640, 3), dtype=np.uint8)
    name = journal.frame(picture, [], 'MAP')
    stored = (journal.directory / (name + '.png')).read_bytes()
    assert np.array_equal(cv2.imdecode(np.frombuffer(stored, np.uint8), cv2.IMREAD_COLOR), picture)
    record = json.loads((journal.directory / (name + '.json')).read_text(encoding='utf-8'))
    assert record['image_sha256'] == hashlib.sha256(stored).hexdigest()
