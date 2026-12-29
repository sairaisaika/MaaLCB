"""One restart of the game for a task that cannot start from the page it found."""
import json
import subprocess
from functools import partial
from types import SimpleNamespace

from maalimbus.device import device_tasks, game_restart
from maalimbus.device.game_launch import open_game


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
        raise ValueError('Cold launch needs a Maa Android controller')
    journal = Journal()
    assert game_restart.restart('c', 'd', journal, 'claim', close=closed, start=refuse) is False
    assert journal.rows[-1][0] == 'game_restart_stopped' and journal.rows[-1][1]['reason'] == 'open_game_refused'
    journal = Journal()
    unproven = lambda controller, directory, journal: dict(passed=False, reason='launch_foreground_not_proven')
    assert game_restart.restart('c', 'd', journal, 'claim', close=closed, start=unproven) is False
    assert journal.rows[-1][1]['reason'] == 'launch_foreground_not_proven'


def test_a_stop_that_went_out_is_always_followed_by_a_start():
    """The game is never left closed over an adb answer that did not come."""
    opened = []

    def start(controller, directory, journal):
        opened.append(controller)
        return dict(passed=True, reason='game_foreground_after_native_launch')

    def silent(controller, journal):
        raise subprocess.TimeoutExpired('adb', 8)
    assert game_restart.restart('c', 'd', Journal(), 'claim', close=silent, start=start) is True
    unread = lambda controller, journal: dict(passed=False, reason='game_close_not_read')
    assert game_restart.restart('c', 'd', Journal(), 'claim', close=unread, start=start) is True
    assert len(opened) == 2


def test_a_controller_that_is_not_android_is_told_before_anything_is_closed():
    journal = Journal()

    def refuse(controller, journal):
        raise ValueError('This task needs the Android controller')
    assert game_restart.restart('c', 'd', journal, 'mail', close=refuse, start=lambda *a: 1 / 0) is False
    assert journal.rows[-1][1]['input_sent'] is False


def test_a_launch_record_of_a_failed_morning_does_not_leave_the_game_closed(tmp_path):
    """Reproduced from the record of 2026-12-20: the stop was sent, the start was refused."""
    sent = []

    class Controller:
        info = dict(type='adb', adb_path='fake-adb', adb_serial='test-device')

        def post_stop_app(self, package):
            sent.append('stop')
            return SimpleNamespace(done=True, succeeded=True)

        def post_start_app(self, intent):
            sent.append('start')
            return SimpleNamespace(done=True, succeeded=True)
    (tmp_path / 'user-open-game-transaction.json').write_text(json.dumps(dict(
        version=1, serial='test-device', completed=False, recovered=True)), encoding='utf-8')
    front = lambda *a: 'launcher' if sent[-1:] != ['start'] else 'x com.ProjectMoon.LimbusCompany/Activity'
    done = game_restart.restart(
        Controller(), tmp_path, Journal(), 'stamina',
        close=partial(device_tasks.close_game, check_any=front),
        start=partial(open_game, check_any=front, check_game=lambda info: 'the game'))
    assert done is True and sent == ['stop', 'start']
