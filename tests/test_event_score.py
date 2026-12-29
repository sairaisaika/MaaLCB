"""Event options are scored, not special-cased (player, 2026-12-10)."""
from pathlib import Path

from maalimbus.mirror import event_score
from maalimbus.mirror.whole_source import whole_file

BASE = Path(__file__).resolve().parents[1] / 'assets/resource/base'
POLICY = event_score.load_policy(BASE)
OUTCOMES = [
    dict(event='Two-gift fight', text='Fight them for the gifts.', gifts=2, certainty='certain', battle=True, costs=[]),
    dict(event='Two-gift fight', text='Walk away.', gifts=0, certainty='certain', battle=False, costs=[]),
    dict(event='Gamble', text='Roll the dice.', gifts=1, certainty='check', battle=False, costs=['hp']),
]


def rows(*texts):
    return [((1100, 300 + 80 * i, 400, 30), text) for i, text in enumerate(texts)]


def test_more_gifts_and_surer_gifts_win_and_a_fight_for_gifts_is_taken():
    index, scores = event_score.choose(rows('Walk away.', 'Fight them for the gifts.'), outcomes=OUTCOMES, policy=POLICY)
    assert index == 1 and scores[1]['source'] == 'outcome:Two-gift fight'
    index, _ = event_score.choose(rows('Roll the dice.', 'Fight them for the gifts.'), outcomes=OUTCOMES, policy=POLICY)
    assert index == 1


def test_an_ocr_misread_still_matches_and_an_unknown_row_does_not():
    assert event_score.outcome_of('Fight thern for the gitts', OUTCOMES)['gifts'] == 2
    assert event_score.outcome_of('Something else entirely', OUTCOMES) is None


def test_a_gift_announcement_beats_the_declining_row_which_beats_unknown_rows():
    options = rows('Refuse.', 'Accept the offer.')
    assert event_score.choose(options, hinted=[1], declining=0, policy=POLICY)[0] == 1
    assert event_score.choose(options, declining=0, policy=POLICY)[0] == 0
    assert event_score.choose(rows('A', 'B'), policy=POLICY)[0] == 0


def test_the_runner_scores_options_instead_of_always_declining():
    source = whole_file(BASE.parents[2] / 'src/maalimbus/mirror/runner.py')
    assert 'choice_index,_scores=event_score.choose(' in source
    assert "self.note('event_option_scores'" in source


def test_the_packaged_table_takes_the_fight_for_two_gifts():
    # Ardor Blossom Moth (wiki.gg, CC BY-SA): one gift with a cost, nothing, or a fight for two.
    outcomes = event_score.load_outcomes(BASE)
    assert len(outcomes) > 300
    index, _ = event_score.choose(rows('Reach out.', 'Turn around.', 'Enter the haze.'), outcomes=outcomes, policy=POLICY)
    assert index == 2
