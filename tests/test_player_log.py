"""The task log a player reads: short, in one language, and true to the run's own rows."""
import re
import string

import pytest

from maalimbus.report import player_log, stop_sentences

ZH = re.compile('[\u3400-\u9fff]')


def at(seconds, event, **fields):
    return dict(event=event, utc='2026-12-10T10:%02d:%02d+00:00' % divmod(seconds, 60), **fields)


def said(rows, **options):
    lines = []
    log = player_log.PlayerLog('mirror', out=lines.append, **options)
    for row in rows:
        log.feed(row)
    return log, lines


def test_both_languages_have_every_line_with_the_same_blanks():
    blanks = lambda text: sorted({name for _, name, _, _ in string.Formatter().parse(text) if name})
    for key, (chinese, english) in player_log.TEXT.items():
        assert blanks(chinese) == blanks(english), key
        assert not ZH.search(english), key


def test_every_sentence_exists_in_english():
    rows = [*stop_sentences.SENTENCES.values(), *(row for _, row in stop_sentences.FAMILIES),
            *stop_sentences.KINDS.values(), stop_sentences.GENERAL]
    for row in rows:
        assert row[1] and not ZH.search(row[1]), row      # a None in Chinese: the task words it itself


def test_a_step_is_only_said_in_the_every_step_view():
    for every_step, count in ((False, 0), (True, 1)):
        log, lines = said([at(0, 'mirror_loop_start')], every_step=every_step)
        before = len(lines)
        log.step('第 1 步')
        assert len(lines) - before == count


def test_a_silent_minute_gets_a_sign_of_life_and_five_minutes_a_warning():
    _, lines = said([at(0, 'mirror_loop_start')] + [at(n, 'step_observation', page='SHOP') for n in range(5, 400, 5)])
    alive = [line for line in lines if '还在运行' in line]
    stalled = [line for line in lines if '没有进展' in line]
    assert len(alive) == 4 and len(stalled) == 1


def test_a_broken_row_never_ends_the_run():
    log, _ = said([])
    log.feed({'event': 'page_checkpoint', 'utc': 'not a time'})
    log.feed({'event': 'page_checkpoint', 'utc': '2026-12-10T10:00:00+00:00', 'progress': 7})


def test_a_pressed_stop_is_answered_once():
    _, lines = said([at(n, 'step_observation', page='MAP') for n in range(0, 200, 5)], stop=lambda: True)
    assert lines == ['收到停止，正在收尾。']


@pytest.mark.parametrize('language, how, word', [('zh', '没有完成', '停在第 4 层'), ('en', 'not finished', 'On floor 4')])
def test_the_ending_names_what_happened_where_and_the_code(language, how, word):
    line = stop_sentences.ending(dict(passed=False, reason='page_unreadable_after_waiting', stop_detail=dict(floor=4),
                                      verified_runs=dict(completed=1, target=10)), 'mirror', 3000, language, 'pi-1')
    assert how in line and word in line and '1/10' in line.replace('1 of 10', '1/10')
    assert line.endswith('pi-1 · page_unreadable_after_waiting' + ('］' if language == 'zh' else ']'))
    if language == 'en':
        assert not ZH.search(line)


def test_an_error_text_loses_the_folders_it_names():
    assert stop_sentences.scrub(r"cannot open 'Z:\someone\games\app\a.json'") == 'cannot open a.json'


def test_the_hint_about_the_setting_is_said_only_when_asked_for():
    assert '任务失败后' in stop_sentences.skipped('mail', 'mirror', hint=True)
    assert '任务失败后' not in stop_sentences.skipped('mail', 'mirror')


def test_a_task_that_words_its_own_failure_keeps_its_words():
    line = stop_sentences.ending(dict(passed=False, reason='emulator_not_remembered',
                                      message='还没有记住模拟器，请先运行一次「检测模拟器」。'), 'close_emulator', 1, 'zh')
    assert '还没有记住模拟器' in line and '没有预料到' not in line


@pytest.mark.parametrize('reason, bought', [('shop_purchase_delta_unproven', True), ('shop_transaction_scope_missing', False),
                                            ('shop_skill_chooser_controls_not_proven', False)])
def test_only_a_sent_purchase_is_called_one(reason, bought):
    line = stop_sentences.ending(dict(passed=False, reason=reason), 'mirror', 1, 'zh')
    assert ('买了' in line) is bought


def test_a_restart_in_a_fight_does_not_call_the_fight_over():
    fight = [at(1, 'step_finished', page='MAP', dispatched=True), at(2, 'step_finished', page='BATTLE_HUD', dispatched=True),
             at(9, 'mirror_stop_recovery_started', action='restart_game', unread=True, attempt=1, limit=2),
             at(60, 'step_finished', page='TITLE', dispatched=True)]
    _, lines = said(fight)
    assert not any('战斗打完' in line for line in lines)
    assert any('正在重开游戏' in line and '第 1 次' in line for line in lines)
