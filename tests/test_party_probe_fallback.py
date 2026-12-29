"""A second reading of the same frame may stand in for a null party field (D287)."""
import pathlib
from maalimbus.mirror.whole_source import whole_file

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = whole_file(ROOT / 'src' / 'maalimbus' / 'mirror' / 'runner.py')


def test_the_second_reading_happens_before_the_candidates_are_asked_for():
    probe = SOURCE.index('probe = party_probe(directory, record)')
    candidates = SOURCE.index('frame, candidates = candidates_of(directory, record')
    assert probe < candidates, 'a party filled after the candidates were asked for is not used'


def test_the_second_reading_is_journalled_and_names_its_source():
    # The anchor event names where the anchor came from; the probe is the source only when
    # there is no anchor of the run's own to name (D312).
    assert "note('map_party_from_probe'" in SOURCE
    assert "source=(party_anchor_source(record) if record.get('map_party')" in SOURCE
    assert "'probe' if probe_party is not None else 'none'" in SOURCE


def test_the_second_reading_is_handed_on_as_the_fallback_party():
    assert "fallback_party=fallback or probe_party" in SOURCE
    assert "party=record.get('map_party') or probe_party" in SOURCE


def test_the_second_reading_is_only_tried_when_the_field_is_null():
    probe = SOURCE.index('probe = party_probe(directory, record)')
    # 判空与探针之间还夹着 D294 的读数诊断，窗口按实际距离放宽（不是放宽契约）。
    window = SOURCE[probe - 1200:probe + 200]
    # 实现的可读写法变过（条件可能带 and 子句），判据是“先问 record 里有没有 party”，
    # 不是某一种拼法。
    assert "record.get('map_party') is None" in window


def test_the_probe_never_raises_and_never_sends_input():
    probe = SOURCE.index('def party_probe(directory, record):')
    body = SOURCE[probe:probe + 900]
    assert 'except Exception' in body
    assert 'click' not in body and 'swipe' not in body


def _step(tmp_path, monkeypatch, scene):
    """One step over one stored page; which party readers ran and which rows were written."""
    import json
    from maalimbus.mirror_map import map_vision
    from maalimbus.mirror import runner
    (tmp_path / 'frame-0001.json').write_text(
        json.dumps({'image_sha256': 'a' * 64, 'scene': scene}), encoding='utf-8')
    asked = []
    monkeypatch.setattr(map_vision, 'party_readings',
                        lambda image: asked.append('party_readings') or {'chosen': None})
    monkeypatch.setattr(runner, 'party_probe',
                        lambda directory, record: asked.append('party_probe')
                        or {'read': True, 'point': [960, 540], 'size': [1920, 1080], 'channels': 3})
    monkeypatch.setattr(runner, 'candidates_of', lambda directory, record, **kw: (None, None))
    monkeypatch.setattr(runner, 'observe', lambda observer, deadline=None: {
        'scene': scene, 'image_sha256': 'a' * 64, 'size': [1920, 1080], 'ocr': [], 'frame': 'frame-0001'})
    monkeypatch.setattr(runner.time, 'sleep', lambda *_a, **_k: None)

    class Journal:
        rows = []

        def record(self, event, **fields):
            self.rows.append(event)

    loop = runner.MirrorRunner(runner.FakeDevice(), directory=tmp_path, journal=Journal(), settings={
        'rounds': 1, 'interval': 0, 'steps': 1, 'stall_seconds': 0, 'progress_seconds': 0})
    Journal.rows = []
    loop.step()
    return asked, [name for name in Journal.rows if name.startswith('map_party')]


def test_a_page_that_is_not_the_map_is_never_searched_for_a_party(tmp_path, monkeypatch):
    # `candidates_of` uses the party on MAP frames only; on every other page the two
    # readings cost about 0.3 s a step and left a "failed reading" row behind.
    for scene in ('SHOP', 'UNKNOWN', 'LOADING'):
        place = tmp_path / scene
        place.mkdir()
        assert _step(place, monkeypatch, scene) == ([], []), scene


def test_the_map_page_still_gets_both_readings_and_its_rows(tmp_path, monkeypatch):
    asked, rows = _step(tmp_path, monkeypatch, 'MAP')
    assert asked[:2] == ['party_readings', 'party_probe']
    assert {'map_party_from_probe', 'map_party_anchor', 'map_party_unread'} <= set(rows)
