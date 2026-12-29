"""The saved Normal -> Hard press is settled by the page, not left pending for ever.

The press is written to ``user-difficulty-transaction.json`` before it is sent. Until
2026-12-20 only the look right after it could close that record, so a switch that landed
late stopped every later run that met Normal on floor 1.
"""
import json
from types import SimpleNamespace

import numpy as np
import pytest

import maalimbus.mirror.runner as runner
import maalimbus.mirror.theme_vision as theme_vision
from maalimbus.common.policies import Team
from maalimbus.common.storage import ProfileStore, write_json
from patching import patch_loop

HARD_BUTTON = [1320, 33, 40, 24]


class _Journal:
    def __init__(self):
        self.rows = []

    def record(self, event, **fields):
        self.rows.append({'event': event, **fields})

    def named(self, event):
        return [row for row in self.rows if row['event'] == event]


class _Screen:
    """The floor-1 pack page in the mode `shows(look, presses)` names; None is a fade."""

    def __init__(self, directory, device, shows):
        self.directory, self.device, self.shows, self.looks, self.mode = directory, device, shows, 0, None

    def observe(self, deadline=None):
        self.looks += 1
        self.mode = self.shows(self.looks, len(self.device.clicks))
        stem = 'frame-%04d' % self.looks
        rows = [('SELECT FLOOR 1 THEME PACK', [764, 154, 390, 42]), ('Pack Search', [220, 30, 150, 34]),
                ('Refresh', [1560, 40, 120, 40])]
        if self.mode:
            rows.append((self.mode.upper(), [1240, 30, 110, 34]))
        record = {'scene': 'THEME_PACKS', 'image_sha256': stem, 'size': [1920, 1080], 'frame': stem,
                  'ocr': [{'text': t, 'box': b, 'score': .99} for t, b in rows]}
        write_json(self.directory / (stem + '.json'), record)
        return record


@pytest.fixture
def started(tmp_path, monkeypatch):
    def start(shows, saved=None):
        monkeypatch.setattr(runner.time, 'sleep', lambda *a, **k: None)
        patch_loop(monkeypatch, 'latest_frame', lambda directory: (np.zeros((1080, 1920, 3), np.uint8), None))
        device = runner.FakeDevice()
        screen = _Screen(tmp_path, device, shows)

        class Catalog:
            """The mode glyph of the page on screen; the bitmaps are not in a public checkout."""

            def __init__(self, *args):
                pass

            def matches(self, image, name, band):
                return [(1210, 20, 90, 40)] if name == '%s_mode' % screen.mode else []
        import maalimbus.battle.battle_vision  # noqa: F401  (it subclasses the real catalog first)
        monkeypatch.setattr(theme_vision, 'ThemeCatalog', Catalog)
        monkeypatch.setattr(theme_vision, 'pack_candidates', lambda *a, **k: [])
        monkeypatch.setattr(theme_vision, 'recommend_pack', lambda *a, **k: (None, []))
        ProfileStore(tmp_path / 'user-team-profiles.json').save([Team(2, frozenset({'Charge'}))])
        path = tmp_path / 'user-difficulty-transaction.json'
        if saved:
            write_json(path, saved)
        loop = runner.MirrorRunner(device, settings={'rounds': 1, 'interval': 0}, directory=tmp_path,
                                   journal=_Journal(), run_id='this-run')
        loop.observer = screen
        loop.store = SimpleNamespace(path=tmp_path / 'user-run-ledger.json', team_slot=2,
                                     data={'rotation': []})
        loop.theme_transaction = SimpleNamespace(data={}, unrecorded_taken=lambda *a: 0,
                                                 current_floor=lambda *a: 1)
        loop.saved = lambda: json.loads(path.read_text(encoding='utf-8'))
        return loop
    return start


def _pending(scope, **extra):
    return dict(scope=scope, pending=dict(before='normal', requested='hard', proof='old', **extra))


def _on_hard(loop):
    (x, y), = loop.device.clicks
    return HARD_BUTTON[0] <= x <= HARD_BUTTON[0] + 40 and HARD_BUTTON[1] <= y <= HARD_BUTTON[1] + 24


def test_a_mode_still_fading_after_the_press_is_looked_at_again(started):
    loop = started(lambda look, presses: 'normal' if look == 1 else None if look < 4 else 'hard')
    loop.run(steps=1, interval=0, round_limit=1)
    assert _on_hard(loop)
    assert loop.artifacts['steps'][-1]['passed'] is True
    assert loop.saved()['hard'] is True and loop.saved()['pending'] is None
    assert loop.saved()['proof'].endswith('frame-0004.json')


def test_a_switch_that_lands_late_closes_its_own_record(started):
    loop = started(lambda look, presses: 'hard', _pending('this-run'))
    loop.run(steps=1, interval=0, round_limit=1)
    assert loop.device.clicks == []
    assert loop.saved() == dict(scope='this-run', pending=None, hard=True, proof=loop.saved()['proof'])
    assert loop.saved()['proof'].endswith('frame-0001.json')


def test_a_record_of_another_run_does_not_stop_this_one(started):
    loop = started(lambda look, presses: 'hard' if presses else 'normal', _pending('another-run', attempts=2))
    loop.run(steps=1, interval=0, round_limit=1)
    assert _on_hard(loop)
    assert loop.saved()['scope'] == 'this-run' and loop.saved()['hard'] is True
    settled = loop.journal.named('hard_switch_record_settled')
    assert [row['record_of'] for row in settled] == ['another-run', 'this-run']


@pytest.mark.parametrize('extra', [{}, {'attempts': 1}])
def test_one_unproven_press_of_this_run_may_be_followed_by_one_more(started, extra):
    loop = started(lambda look, presses: 'normal', _pending('this-run', **extra))
    result = loop.run(steps=20, interval=0, round_limit=20)
    assert _on_hard(loop)
    assert loop.saved()['pending']['attempts'] == 2
    assert result['reason'] in ('difficulty_switch_pending', 'hard_switch_successor_not_proven')


def test_after_two_presses_the_old_stop_stands_and_no_pack_is_pulled(started):
    loop = started(lambda look, presses: 'normal', _pending('this-run', attempts=2))
    assert loop.run(steps=20, interval=0, round_limit=20)['reason'] == 'difficulty_switch_pending'
    assert loop.device.clicks == [] and loop.device.swipes == []


def test_normal_is_never_a_fallback(started):
    loop = started(lambda look, presses: 'normal')
    result = loop.run(steps=40, interval=0, round_limit=40)
    assert len(loop.device.clicks) == runner.HARD_SWITCH_ATTEMPTS and loop.device.swipes == []
    assert result['reason'] in ('difficulty_switch_pending', 'hard_switch_successor_not_proven')


def test_observing_only_leaves_the_record_alone(started):
    loop = started(lambda look, presses: 'hard', _pending('another-run'))
    loop.settings = runner.settings({'rounds': 1, 'interval': 0, 'observe_only': True})
    loop.run(steps=1, interval=0, round_limit=1)
    assert loop.saved() == _pending('another-run')
