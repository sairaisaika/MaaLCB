"""A page one look cannot prove is looked at again before the run stops on it.

Live pi-20261210-061439 (2026-12-10): the settle read after the last notice showed the
floor gift page with neither its counter nor Select (frame-0357), and the next look one
second later had both (frame-0358). A run that resumed on the first of the two stopped
by name on a page that only needed another second. The rows are those frames'.
"""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from maalimbus.mirror import grace_vision, runner
from maalimbus.gifts import initial_gifts
from maalimbus.gifts.floor_gift_transaction import FloorGiftTransaction
from maalimbus.mirror.grace_transaction import GraceTransaction
from maalimbus.common.policies import Team
from maalimbus.common.storage import ProfileStore, write_json
from patching import patch_loop

# The step looks every gift up by its picture, and a public checkout has no game pictures.
GIFT_PICTURES = pytest.mark.needs_local('assets/resource/base/image/gifts/*.png')

ROOT = Path(__file__).resolve().parents[1]
PAGE = json.loads((ROOT / 'tests/fixtures/floor-gift-page-fading-in.json').read_text(encoding='utf-8'))
LOOKS = runner.MISMATCH_REREADS + 1
UNREAD = 'floor_gift_counter_or_cards_not_proven'


def _with_counter(text):
    return [[text if row[0] == '0/2' else row[0], row[1], row[2]] for row in PAGE['settled']]


class _Screens:
    """The looks in order, `(scene, rows)` each; the last one stays."""

    def __init__(self, directory, screens):
        self.directory, self.screens, self.looks = directory, screens, 0

    def observe(self, deadline=None):
        scene, rows = self.screens[min(self.looks, len(self.screens) - 1)]
        self.looks += 1
        stem = 'frame-%04d' % self.looks
        image = stem.encode()
        record = {'scene': scene, 'size': [1920, 1080], 'frame': stem,
                  'image_sha256': hashlib.sha256(image).hexdigest(),
                  'ocr': [{'text': t, 'box': list(b), 'score': s} for t, b, s in rows]}
        Path(self.directory, stem + '.png').write_bytes(image)
        write_json(Path(self.directory, stem + '.json'), record)
        return record


class _Journal:
    def __init__(self):
        self.rows = []

    def record(self, event, **fields):
        self.rows.append({'event': event, **fields})

    def named(self, event, **wanted):
        return [row for row in self.rows if row['event'] == event
                and all(row.get(key) == value for key, value in wanted.items())]


@pytest.fixture
def started(tmp_path, monkeypatch):
    monkeypatch.setattr(runner.time, 'sleep', lambda *a, **k: None)
    run = tmp_path / 'run'
    run.mkdir()
    ProfileStore(tmp_path / 'user-team-profiles.json').save([Team(2, frozenset({'Charge'}))])

    def start(*screens, **settings):
        loop = runner.MirrorRunner(runner.FakeDevice(), directory=run, journal=_Journal(), run_id='run',
                                   settings={'rounds': 1, 'interval': 0, **settings})
        loop.store = SimpleNamespace(path=tmp_path / 'user-run-ledger.json', team_slot=2,
                                     data={'rotation': []})
        loop.observer = _Screens(run, screens)
        loop.floor_gift_transaction = FloorGiftTransaction(tmp_path / 'user-floor-gift-transaction.json')
        return loop
    return start


def _stops_after_the_looks(loop, reason):
    """The old reason, after exactly three more looks and without any input."""
    result = loop.run(steps=5, interval=0, round_limit=20)
    assert result['reason'] == reason
    assert loop.device.clicks == [] and loop.device.swipes == [] and loop.device.keys == []
    assert [row['attempt'] for row in loop.journal.named('mismatch_reread', reason=reason)] \
        == list(range(1, LOOKS + 1))


# -- the floor gift page ----------------------------------------------------------------

@GIFT_PICTURES
def test_the_stored_page_is_picked_from_on_the_second_look(started):
    loop = started(('GIFT_PICK', PAGE['fading']), ('GIFT_PICK', PAGE['settled']),
                   ('GIFT_PICK', _with_counter('1/2')))
    loop.run(steps=1, interval=0, round_limit=5)
    assert loop.artifacts['steps'][-1]['reason'] == 'the_floor_gift_card_must_be_picked_before_select'
    assert len(loop.device.clicks) == 1
    assert loop.floor_gift_transaction.data['selected'] == ['Painkiller']
    assert [row['reason'] for row in loop.journal.named('mismatch_reread')] == [UNREAD]


@GIFT_PICTURES
def test_a_page_that_stays_unread_is_refused_by_its_old_name(started):
    _stops_after_the_looks(started(('GIFT_PICK', PAGE['fading'])), UNREAD)


@GIFT_PICTURES
def test_a_reason_that_carries_numbers_is_one_reason(started, monkeypatch):
    from maalimbus.gifts import floor_gifts
    numbers = iter(range(100))

    def ambiguous(*args, **kwargs):
        raise ValueError('three_free_gift_outline_ambiguous:1:[0.%d]' % next(numbers))
    monkeypatch.setattr(floor_gifts, 'observe', ambiguous)
    loop = started(('GIFT_PICK', PAGE['settled']))
    result = loop.run(steps=5, interval=0, round_limit=20)
    assert result['reason'].startswith('three_free_gift_outline_ambiguous:')
    assert len(loop.journal.named('mismatch_reread')) == LOOKS and loop.device.clicks == []


@GIFT_PICTURES
def test_a_page_that_moves_on_between_the_looks_is_the_next_steps_page(started):
    loop = started(('GIFT_PICK', PAGE['fading']), ('MAP', []), stop_page='MAP')
    loop.run(steps=5, interval=0, round_limit=3)
    assert len(loop.journal.named('mismatch_reread')) == 1
    assert UNREAD not in {row.get('reason') for row in loop.journal.rows if row['event'] != 'mismatch_reread'}


@GIFT_PICTURES
def test_a_page_with_a_price_on_it_is_never_picked_from(started):
    rows = [['Painkiller', [880, 270, 160, 28], .99], ['Acquire E.G.O Gift', [976, 228, 150, 28], .99],
            ['Cost 10 Modules', [860, 700, 200, 28], .99], ['Refuse Gift', [1348, 851, 154, 34], .99],
            ['Select', [1620, 851, 98, 36], .99]]
    _stops_after_the_looks(started(('GIFT_PICK', rows)), 'single_free_gift_trial_or_cost_present')


def test_a_missing_transaction_is_not_a_reading(started):
    loop = started(('GIFT_PICK', PAGE['settled']))
    loop.floor_gift_transaction = None
    assert loop.run(steps=5, interval=0, round_limit=20)['reason'] == 'floor_gift_transaction_missing'
    assert loop.journal.named('mismatch_reread') == [] and loop.device.clicks == []


@GIFT_PICTURES
def test_a_sent_pick_is_booked_from_a_later_look_and_not_pressed_again(started):
    loop = started(('GIFT_PICK', PAGE['settled']), ('GIFT_PICK', PAGE['fading']),
                   ('GIFT_PICK', _with_counter('1/2')))
    loop.run(steps=1, interval=0, round_limit=5)
    assert len(loop.device.clicks) == 1
    data = loop.floor_gift_transaction.data
    assert data['selected'] == ['Painkiller'] and data['pending'] is None


# -- starting gifts ---------------------------------------------------------------------

COUNTER = ['0/3', [1690, 872, 60, 36], .99]


class _InitialRecord:
    """The shape the starting-gift page asks of its transaction."""

    def __init__(self, selected=(), **extra):
        self.data = dict(scope='run', selected=list(selected), pending=None, **extra)

    def rebase_visible(self, *args):
        return False

    def prepare(self, *args):
        return self.data


def test_an_unread_starting_gift_counter_is_looked_at_again(started):
    loop = started(('INITIAL_GIFTS', []))
    loop.initial_transaction = _InitialRecord()
    _stops_after_the_looks(loop, 'initial_gift_counter_or_transaction_missing')


def test_a_missing_starting_gift_record_stops_at_once(started):
    loop = started(('INITIAL_GIFTS', [COUNTER]))
    loop.initial_transaction = None
    assert loop.run(steps=5, interval=0, round_limit=20)['reason'] \
        == 'initial_gift_counter_or_transaction_missing'
    assert loop.journal.named('mismatch_reread') == []


def test_a_tray_without_the_keyword_is_looked_at_again(started):
    loop = started(('INITIAL_GIFTS', [COUNTER]))
    loop.initial_transaction = _InitialRecord()
    loop.state['initial_preview_requested'] = True
    _stops_after_the_looks(loop, 'configured_initial_gift_not_offered')


def test_rows_that_do_not_show_the_picks_are_looked_at_again(started, monkeypatch):
    monkeypatch.setattr(initial_gifts, 'selected_rows', lambda image: None)
    loop = started(('INITIAL_GIFTS', [['3/3', [1690, 872, 60, 36], .99]]))
    loop.initial_transaction = _InitialRecord([dict(row=n, title=str(n)) for n in (1, 2, 3)])
    _stops_after_the_looks(loop, 'initial_gift_selected_rows_not_proven')


def test_a_starting_gift_notice_is_looked_at_again_unless_its_confirm_was_sent(started):
    reason = 'initial_gift_receipt_not_proven_or_pending'
    loop = started(('GIFT_GET', []))
    loop.initial_transaction = _InitialRecord([dict(row=1, title='Painkiller')])
    _stops_after_the_looks(loop, reason)
    loop = started(('GIFT_GET', []))
    loop.initial_transaction = _InitialRecord([dict(row=1, title='Painkiller')], receipt_pending=True)
    assert loop.run(steps=5, interval=0, round_limit=20)['reason'] == reason
    assert loop.journal.named('mismatch_reread') == [] and loop.device.clicks == []


# -- graces -----------------------------------------------------------------------------

def _graces(started, tmp_path, rows, **settings):
    loop = started(('STAR_GRACES', rows), grace_budget=60, graces='3,5', **settings)
    loop.grace_transaction = GraceTransaction(tmp_path / 'user-grace-transaction.json')
    loop.grace_transaction.begin('run', loop.state['grace_wanted'], 60, 'proof')
    return loop


def test_an_unread_grace_balance_is_not_a_changed_one(started, tmp_path):
    loop = _graces(started, tmp_path, [])
    loop.grace_transaction.data['available'] = 40
    _stops_after_the_looks(loop, 'starlight_available_balance_not_proven')


def test_a_balance_that_really_changed_still_stops_at_once(started, tmp_path):
    loop = _graces(started, tmp_path, [['Available', [1350, 90, 120, 32], .99], ['55', [1480, 90, 40, 32], .99]])
    loop.grace_transaction.data['available'] = 40
    assert loop.run(steps=5, interval=0, round_limit=20)['reason'] \
        == 'Grace balance changed outside verified purchases'
    assert loop.journal.named('mismatch_reread') == [] and loop.device.clicks == []


BALANCE = [['Available', [1350, 90, 120, 32], .99], ['60', [1480, 90, 40, 32], .99]]


def test_auto_candidates_without_a_price_are_looked_at_again(started, tmp_path, monkeypatch):
    monkeypatch.setattr(grace_vision, 'observed_board', lambda *args: None)
    patch_loop(monkeypatch, 'latest_frame', lambda directory: (np.zeros((1080, 1920, 3), np.uint8), None))
    loop = _graces(started, tmp_path, BALANCE, grace_auto=True)
    _stops_after_the_looks(loop, 'Automatic star candidate costs not proven')


def test_a_price_no_level_explains_is_looked_at_again_and_never_bought(started, tmp_path, monkeypatch):
    monkeypatch.setattr(grace_vision, 'observed_board', lambda *args: dict(
        costs=[7] * 10, points={n: (900, 500) for n in range(1, 11)}, level_boxes={}))
    monkeypatch.setattr(grace_vision, 'level_of', lambda card, cost: None)
    patch_loop(monkeypatch, 'latest_frame', lambda directory: (np.zeros((1080, 1920, 3), np.uint8), None))
    _stops_after_the_looks(_graces(started, tmp_path, BALANCE), 'grace_cost_is_not_a_known_level')


# -- the count itself -------------------------------------------------------------------

def test_any_input_starts_the_looks_again_and_each_reason_has_its_own(started):
    loop = started(('MAP', []))
    for _ in range(LOOKS):
        assert loop._reread_or_none('GIFT_PICK', 'a')['waiting'] is True
    assert loop._reread_or_none('GIFT_PICK', 'a') is None
    assert loop._reread_or_none('GIFT_PICK', 'b')['waiting'] is True
    assert loop._reread_or_none('THEME_PACKS', 'a')['waiting'] is True
    loop.artifacts['input_at'] = 12.5
    assert loop._reread_or_none('GIFT_PICK', 'a')['waiting'] is True
