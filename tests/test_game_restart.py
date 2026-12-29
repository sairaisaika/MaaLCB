"""One restart of the game for a task that cannot start from the page it found."""
from maalimbus.device import game_restart


class Journal:
    def __init__(self):
        self.rows = []

    def record(self, event, **fields):
        self.rows.append((event, fields))


def test_restart_closes_the_game_and_then_opens_it():
    order = []

    def close(controller, journal):
        order.append(('close', controller))
        return dict(passed=True, reason='game_closed')

    def start(controller, directory, journal):
        order.append(('open', controller, directory))
        return dict(passed=True, reason='game_foreground_after_native_launch')
    journal = Journal()
    assert game_restart.restart('controller', 'config', journal, 'stamina', close=close, start=start) is True
    assert order == [('close', 'controller'), ('open', 'controller', 'config')]
    assert [event for event, _ in journal.rows] == ['game_restart_intent', 'game_restarted']
    assert journal.rows[-1][1]['task'] == 'stamina'


def test_a_game_that_did_not_close_is_not_started_again():
    opened = []
    journal = Journal()
    done = game_restart.restart('controller', 'config', journal, 'mail',
                                close=lambda controller, journal: dict(passed=False, reason='game_still_in_front_after_stop'),
                                start=lambda *a: opened.append(a))
    assert done is False and opened == []
    assert journal.rows[-1] == ('game_restart_stopped', dict(task='mail', step='close',
                                                             reason='game_still_in_front_after_stop', input_sent=True))


def test_a_refused_or_unproven_start_is_a_restart_that_did_not_happen():
    closed = lambda controller, journal: dict(passed=True, reason='game_closed')

    def refuse(controller, directory, journal):
        raise ValueError('Launch confirmation pending; refuse a second start')
    journal = Journal()
    assert game_restart.restart('c', 'd', journal, 'claim', close=closed, start=refuse) is False
    assert journal.rows[-1][0] == 'game_restart_stopped' and journal.rows[-1][1]['step'] == 'error'
    journal = Journal()
    unproven = lambda controller, directory, journal: dict(passed=False, reason='launch_foreground_not_proven')
    assert game_restart.restart('c', 'd', journal, 'claim', close=closed, start=unproven) is False
    assert journal.rows[-1][1]['reason'] == 'launch_foreground_not_proven'
