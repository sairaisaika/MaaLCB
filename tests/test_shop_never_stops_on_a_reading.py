"""A shop reading that does not fit never ends the run: re-read twice, then leave.

The player's rule (2026-12-10, repeated 2026-12-11 after a Super Shop counter read at
OCR 0.87 stopped the Mirror task): book what is pending as unproven, buy nothing more
in this visit, and press Leave -- which spends nothing.
"""
import functools
import hashlib
import json
from pathlib import Path
import pytest
from types import SimpleNamespace

from maalimbus.gifts import gift_plan, gift_vision
from maalimbus.mirror import runner
from maalimbus.shop import shop_transaction
from maalimbus.common.policies import Team
from maalimbus.shop.shop_transaction import ShopTransaction
from maalimbus.common.storage import ProfileStore

# The step looks every gift up by its picture, and a public checkout has no game pictures.
GIFT_PICTURES = pytest.mark.needs_local('assets/resource/base/image/gifts/*.png')

ROOT = Path(__file__).resolve().parents[1]
CATALOG = functools.lru_cache(gift_vision.GiftCatalog)


class _Journal:
    def __init__(self, path):
        self.path = path

    def record(self, event, **fields):
        row = {'event': event}
        row.update(fields)
        with self.path.open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(row, default=str) + '\n')


class _Shop:
    def __init__(self, directory):
        self.directory = directory
        self.reads = 0

    def observe(self, deadline=None):
        self.reads += 1
        return {'scene': 'SHOP', 'image_sha256': 'shop-%d' % self.reads, 'size': [1920, 1080], 'frame': None,
                'ocr': [{'text': 'Super Shop', 'box': [282, 154, 202, 54], 'score': 0.96},
                        {'text': '1740', 'box': [852, 174, 88, 56], 'score': 0.87},
                        {'text': 'Refresh', 'box': [1478, 168, 86, 28], 'score': 1.0},
                        {'text': 'Leave', 'box': [1630, 945, 140, 60], 'score': 0.99}]}


class _UnreadableShop:
    """A shop record whose counter never proves itself, faint value or not."""

    data = None

    def begin_visit(self, *args, **kwargs):
        raise ValueError('Unique high-confidence shop currency not proven')


def test_a_shop_that_cannot_be_read_is_left_after_two_rereads(tmp_path, monkeypatch):
    monkeypatch.setattr(runner.time, 'sleep', lambda *a, **k: None)
    events = tmp_path / 'events.jsonl'
    loop = runner.MirrorRunner(runner.FakeDevice(), settings={'rounds': 1, 'interval': 0},
                               directory=tmp_path, journal=_Journal(events))
    loop.observer = _Shop(tmp_path)
    loop.shop_transaction = _UnreadableShop()
    loop.run(steps=4, interval=0, round_limit=12)
    rows = [json.loads(line) for line in events.read_text(encoding='utf-8').splitlines() if line.strip()]
    events_seen = [r['event'] for r in rows]
    first_leave = events_seen.index('mismatch_accepted_and_continued')
    rereads = [r for r in rows[:first_leave] if r['event'] == 'mismatch_reread' and r.get('page') == 'SHOP']
    assert len(rereads) == runner.MISMATCH_REREADS and rows[first_leave].get('leaving_the_shop')
    # The next input is Leave (the fake page never changes, so it is pressed again).
    intents = [r for r in rows[first_leave:] if r['event'] == 'window_intent']
    assert intents[0]['reason'] == 'leaving_the_shop_is_the_only_budget_safe_input'
    assert not [r for r in rows if r['event'] == 'step_finished'
                and r.get('reason') == 'Unique high-confidence shop currency not proven']
    # The faint 1740 was tried as the reading seen most often before the shop was left.
    tried = [r for r in rows if r['event'] == 'mismatch_reread']
    assert tried[0]['read'] == 1740


# -- a visit that keeps producing unproven actions, and a shop that will not be left ----

LEAVE = 'leaving_the_shop_is_the_only_budget_safe_input'
CAP_PURCHASE = 'spending_the_coins_this_visit_would_carry_out_on_the_shelf'


def _row(text, box):
    return {'text': text, 'box': list(box), 'score': .99}


class _NeverProvesShop:
    """A shelf whose coins never move by the price of the card that was pressed.

    ``names(look)`` is what the one card reads as on that look.  Leave brings the map
    when ``leaves`` is set, and nothing at all when it is not.
    """

    def __init__(self, device, names, leaves=True):
        self.device, self.names, self.leaves, self.looks, self.directory = device, names, leaves, 0, None

    def observe(self, deadline=None):
        self.looks += 1
        assert self.looks < 100, 'this shop visit never ends'
        left = self.leaves and any(x > 1600 and y > 900 for x, y in self.device.clicks)
        stem = 'frame-%04d' % self.looks
        image = stem.encode()
        record = {'scene': 'MAP' if left else 'SHOP', 'size': [1920, 1080], 'frame': stem,
                  'image_sha256': hashlib.sha256(image).hexdigest(),
                  'ocr': [_row(str(2400 - self.looks), (850, 180, 80, 35)), _row('Refresh', (1490, 160, 100, 35)),
                          _row('15', (1510, 210, 40, 30)), _row('159', (915, 460, 40, 30)),
                          _row(self.names(self.looks), (850, 494, 160, 30)), _row('Leave', (1630, 945, 140, 60))]}
        Path(self.directory, stem + '.png').write_bytes(image)
        Path(self.directory, stem + '.json').write_text(json.dumps(record), encoding='utf-8')
        return record


def _visit(tmp_path, monkeypatch, names, *, leaves=True):
    monkeypatch.setattr(runner.time, 'sleep', lambda *a, **k: None)
    # One catalogue for all looks, and no wanted gift: the carry cap does the buying.
    monkeypatch.setattr(gift_vision, 'GiftCatalog', CATALOG)
    monkeypatch.setattr(gift_plan, 'shop_wanted', lambda *a, **k: [])
    events = tmp_path / 'events.jsonl'
    ProfileStore(tmp_path / 'user-team-profiles.json').save([Team(2, frozenset({'Charge'}))])
    device = runner.FakeDevice()
    store = SimpleNamespace(path=tmp_path / 'user-run-ledger.json', team_slot=2, data={'rotation': []})
    (tmp_path / 'run').mkdir()
    loop = runner.MirrorRunner(device, directory=tmp_path / 'run', journal=_Journal(events), run_id='run',
                               settings={'rounds': 1, 'interval': 0, 'shop_refreshes': 0, 'stop_page': 'MAP'})
    loop.store = store
    loop.shop_transaction = ShopTransaction(tmp_path / 'user-shop-run.json')
    loop.observer = _NeverProvesShop(device, names, leaves)
    loop.observer.directory = loop.directory
    loop.run(steps=80, interval=0, round_limit=200)
    rows = [json.loads(line) for line in events.read_text(encoding='utf-8').splitlines() if line.strip()]
    return loop, rows, [row['reason'] for row in rows if row['event'] == 'window_intent']


def _gifts(count):
    return sorted(CATALOG(ROOT / 'assets/resource/base').entries)[:count]


def test_one_card_whose_purchase_never_proves_is_pressed_three_times_at_most(tmp_path, monkeypatch):
    # Live pi-20261210-122117 pressed it 1,465 times: nothing held the card back then.
    monkeypatch.setattr(ShopTransaction, 'held_back', lambda self, visit, limit=None: [])
    name = _gifts(1)[0]
    loop, rows, pressed = _visit(tmp_path, monkeypatch, lambda look: name)
    assert pressed == [CAP_PURCHASE] * 3 + [LEAVE]
    assert loop.shop_transaction.gave_up('1')
    assert loop.artifacts['steps'][-1]['stopped'] == 'stop_page_reached'
    # The record answers the same for a run that is started again in this shop.
    again = ShopTransaction(loop.shop_transaction.path)
    assert again.gave_up('1') and again.unproven_total('1') == 3 and not again.gave_up('2')


def test_a_shelf_of_cards_that_never_prove_ends_the_visit(tmp_path, monkeypatch):
    assert shop_transaction.UNPROVEN_VISIT == 8
    monkeypatch.setattr(shop_transaction, 'UNPROVEN_VISIT', 4)
    names = _gifts(40)
    loop, rows, pressed = _visit(tmp_path, monkeypatch, lambda look: names[look % len(names)])
    assert pressed == [CAP_PURCHASE] * 4 + [LEAVE]
    assert [row['unproven'] for row in rows if row['event'] == 'shop_visit_buys_nothing_more'] == [4]


@GIFT_PICTURES
def test_a_shop_whose_leave_never_lands_ends_by_name(tmp_path, monkeypatch):
    loop, rows, pressed = _visit(tmp_path, monkeypatch, lambda look: 'Nothing Anybody Lists', leaves=False)
    assert pressed == [LEAVE] * runner.SHOP_LEAVE_TRIES
    assert loop.summary()['reason'] == 'shop_could_not_be_left'


@GIFT_PICTURES
def test_another_shop_counts_its_own_leaves(tmp_path, monkeypatch):
    loop, rows, pressed = _visit(tmp_path, monkeypatch, lambda look: 'Nothing Anybody Lists')
    assert pressed == [LEAVE] and loop.state['shop_leaves'] == 1
    loop.settings = runner.settings({'rounds': 1, 'interval': 0, 'observe_only': True})
    loop.step()  # the map the shop was left for
    assert 'shop_leaves' not in loop.state
