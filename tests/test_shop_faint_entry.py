"""A faint shop counter on the first look is read again, and two agreeing looks open the visit.

Live 2026-12-11 01:49: the Super Shop printed its 1740 coins at OCR 0.87, below the 0.9
the entry asks for, and the Mirror task stopped on its first look at the shop.
"""
from maalimbus.shop.shop_transaction import faint_reading, _coins
from maalimbus.screen.vision import Text
from maalimbus.mirror.whole_source import whole_file

SIZE = (1920, 1080)


def texts(score):
    return [Text('1740', (852, 174, 88, 56), score), Text('Refresh', (1478, 168, 86, 28), 1.0)]


def test_a_faint_counter_alone_is_a_reading_not_a_proof():
    assert faint_reading(texts(.87), SIZE) == 1740
    assert faint_reading(texts(.95), SIZE) is None
    assert faint_reading(texts(.5), SIZE) is None


def test_the_agreed_faint_value_is_taken_and_a_different_one_is_not():
    import pytest
    with pytest.raises(ValueError):
        _coins(texts(.87), SIZE)
    assert _coins(texts(.87), SIZE, (1740,)) == 1740
    with pytest.raises(ValueError):
        _coins(texts(.87), SIZE, (900,))


def test_the_runner_reads_the_shop_entry_again_before_refusing_it():
    from pathlib import Path
    source = whole_file(Path(__file__).resolve().parents[1] / 'src/maalimbus/mirror/runner.py')
    assert "agreed_coins=faint_looks[-1] if len(faint_looks)>=2 and faint_looks[-1]==faint_looks[-2] else None" in source
