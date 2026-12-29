"""A theme page whose packs are still sliding in is read again before it is refused.

Live 2026-12-11 00:23: a resumed run read the floor-3 header while the cards were still
fading in, no pack name was read, and the Mirror task stopped on its first look with
``theme_candidates_profile_or_floor_not_proven``.
"""

import json
from types import SimpleNamespace

import numpy as np

import maalimbus.mirror.runner as runner
import maalimbus.mirror.theme_vision as theme_vision
from maalimbus.common.storage import ProfileStore
from maalimbus.common.policies import Team
from patching import patch_loop


class _Journal:
    def __init__(self, path):
        self.path = path

    def record(self, event, **fields):
        row = {'event': event}
        row.update(fields)
        with self.path.open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(row) + '\n')


class _Catalog:
    def __init__(self, *args, **kwargs):
        pass

    def matches(self, *args, **kwargs):
        return []


class _ThemePage:
    def __init__(self, directory):
        self.directory = directory
        self.reads = 0

    def observe(self, deadline=None):
        self.reads += 1
        return {'scene': 'THEME_PACKS', 'image_sha256': 'theme-%d' % self.reads,
                'size': [1920, 1080], 'frame': None,
                'ocr': [{'text': 'SELECT FLOOR 3 THEME PACK', 'box': [764, 154, 390, 42], 'score': 0.99}]}


def _rows(tmp_path, monkeypatch):
    monkeypatch.setattr(runner.time, 'sleep', lambda *a, **k: None)
    patch_loop(monkeypatch, 'latest_frame', lambda directory: (np.zeros((1080, 1920, 3), np.uint8), None))
    # The pack bitmaps are local game assets, absent from a public checkout.
    import maalimbus.battle.battle_vision  # noqa: F401  (it subclasses the real catalog first)
    monkeypatch.setattr(theme_vision, 'ThemeCatalog', _Catalog)
    monkeypatch.setattr(theme_vision, 'theme_page', lambda *a, **k: 'hard')
    monkeypatch.setattr(theme_vision, 'pack_candidates', lambda *a, **k: [])
    monkeypatch.setattr(theme_vision, 'recommend_pack', lambda *a, **k: (None, []))
    ProfileStore(tmp_path / 'user-team-profiles.json').save([Team(2, frozenset({'Charge'}))])
    events = tmp_path / 'events.jsonl'
    loop = runner.MirrorRunner(runner.FakeDevice(), settings={'rounds': 1, 'interval': 0},
                               directory=tmp_path, journal=_Journal(events))
    loop.observer = _ThemePage(tmp_path)
    loop.store = SimpleNamespace(path=tmp_path / 'user-run-ledger.json', team_slot=2, data={})
    loop.theme_transaction = SimpleNamespace(data={}, unrecorded_taken=lambda *a: 0, current_floor=lambda *a: 3)
    loop.run(steps=12, interval=0, round_limit=40)
    return [json.loads(line) for line in events.read_text(encoding='utf-8').splitlines() if line.strip()]


def test_a_theme_page_without_named_packs_is_read_again_then_refused(tmp_path, monkeypatch):
    rows = _rows(tmp_path, monkeypatch)
    rereads = [row for row in rows if row['event'] == 'mismatch_reread'
               and row.get('reason') == 'theme_candidates_profile_or_floor_not_proven']
    assert len(rereads) == runner.MISMATCH_REREADS + 1
    assert [row for row in rows if row.get('reason') == 'theme_candidates_profile_or_floor_not_proven'
            and row['event'] != 'mismatch_reread']
