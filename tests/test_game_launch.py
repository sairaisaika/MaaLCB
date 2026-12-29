import json
from types import SimpleNamespace
import pytest
from maalimbus.device.game_launch import open_game
from maalimbus.common.storage import read_json


class Controller:
    info=dict(type='adb',adb_path='fake-adb',adb_serial='test-device')
    def __init__(self):self.starts=[]
    def post_start_app(self,intent):
        self.starts.append(intent)
        return SimpleNamespace(done=True,succeeded=True)
    def post_stop_app(self,package):
        self.stops=getattr(self,'stops',[])+[package]
        return SimpleNamespace(done=True,succeeded=True)


class Journal:
    def record(self,*args,**kwargs):pass


def test_existing_game_does_not_restart_or_touch_current_run(tmp_path):
    controller=Controller()
    result=open_game(controller,tmp_path,Journal(),
        check_any=lambda *args:'focus com.ProjectMoon.LimbusCompany/activity',
        check_game=lambda info:'independent foreground proof')
    assert result['passed'] and not result['input_sent'] and controller.starts==[]


def test_an_unproven_start_is_repaired_once_and_a_later_task_starts_again(tmp_path):
    """Close and start once more per call; the next task is not refused its own start.

    Until 2026-12-20 the second task raised "refuse a second start", and so did every one
    after it, until the player had opened the game by hand.
    """
    controller=Controller()
    def missing(info):raise RuntimeError('not the game')
    result=open_game(controller,tmp_path,Journal(),check_any=lambda *args:'launcher',check_game=missing,rounds=2,interval=0)
    assert not result['passed'] and result['pending'] and result['recovered']
    assert result['front']=='launcher'          # what stood in front instead is named
    assert len(controller.starts)==2 and controller.stops==['com.ProjectMoon.LimbusCompany']
    saved=read_json(tmp_path/'user-open-game-transaction.json')
    assert not saved['completed'] and saved['recovered']
    again=open_game(controller,tmp_path,Journal(),check_any=lambda *args:'launcher',
                    check_game=lambda info:'verified game',rounds=2,interval=0)
    assert again['passed'] and again['reason']=='game_foreground_after_native_launch'
    assert len(controller.starts)==3 and len(controller.stops)==1
    assert read_json(tmp_path/'user-open-game-transaction.json')['completed']


def test_stop_ends_the_wait_and_sends_no_repair(tmp_path):
    controller=Controller();looks=[]
    def missing(info):
        looks.append(1);raise RuntimeError('not the game')
    result=open_game(controller,tmp_path,Journal(),check_any=lambda *a:'launcher',check_game=missing,
                     interval=0,stop=lambda:bool(looks))
    assert result['reason']=='stop_requested' and not result['passed']
    assert len(looks)==1 and len(controller.starts)==1 and not hasattr(controller,'stops')


def test_a_look_that_times_out_is_one_missed_look(tmp_path):
    import subprocess
    controller=Controller();looks=[]
    def slow_then_there(info):
        looks.append(1)
        if len(looks)<3:raise subprocess.TimeoutExpired('adb',8)
        return 'foreground'
    result=open_game(controller,tmp_path,Journal(),check_any=lambda *a:'launcher',check_game=slow_then_there,interval=0)
    assert result['passed'] and len(controller.starts)==1


def test_actual_controller_identity_required_before_start(tmp_path):
    controller=Controller();controller.info={'type':'win32'}
    with pytest.raises(ValueError,match='Windows'):open_game(controller,tmp_path,Journal())
    assert controller.starts==[]


def test_post_job_success_alone_does_not_prove_open(tmp_path):
    controller=Controller()
    checks=[]
    def check(info):
        checks.append(info)
        return 'fresh foreground'
    result=open_game(controller,tmp_path,Journal(),check_any=lambda *args:'launcher',check_game=check)
    assert result['passed'] and result['foreground']=='fresh foreground' and checks


def test_slow_foreground_arrival_is_observed_without_a_second_launch(tmp_path):
    controller=Controller();checks=[];waits=[]
    def later(info):
        checks.append(info)
        if len(checks)<4:raise RuntimeError('activity is still opening')
        return 'independently observed foreground'
    result=open_game(controller,tmp_path,Journal(),check_any=lambda *a:'launcher',
                     check_game=later,pause=waits.append)
    assert result['passed'] and len(controller.starts)==1 and len(checks)==4
    assert waits==[.5,.5,.5]
    assert read_json(tmp_path/'user-open-game-transaction.json')['completed']


def test_invalid_launch_poll_policy_refuses_before_input_or_intent(tmp_path):
    controller=Controller()
    with pytest.raises(ValueError,match='bounded'):
        open_game(controller,tmp_path,Journal(),rounds=0)
    assert not controller.starts and not list(tmp_path.iterdir())


def test_the_repair_brings_the_game_to_the_front(tmp_path):
    controller=Controller();seen=[]
    def after_restart(info):
        seen.append(len(controller.starts))
        if len(controller.starts)<2:raise RuntimeError('the first start never showed')
        return 'foreground after the second start'
    result=open_game(controller,tmp_path,Journal(),check_any=lambda *a:'launcher',check_game=after_restart,
                     rounds=2,interval=0)
    assert result['passed'] and result['recovered'] and result['reason']=='game_foreground_after_recovery'
    assert len(controller.starts)==2 and controller.stops==['com.ProjectMoon.LimbusCompany']
    saved=read_json(tmp_path/'user-open-game-transaction.json')
    assert saved['completed'] and saved['recovered']


def test_a_pending_launch_from_an_earlier_call_gets_its_one_repair(tmp_path):
    controller=Controller()
    def missing(info):raise RuntimeError('not the game')
    first=open_game(controller,tmp_path,Journal(),check_any=lambda *a:'launcher',check_game=missing,
                    rounds=1,interval=0,recover=False)
    assert first['pending'] and 'recovered' not in first and len(controller.starts)==1
    second=open_game(controller,tmp_path,Journal(),check_any=lambda *a:'launcher',
                     check_game=lambda info:'foreground after repair',rounds=1,interval=0)
    assert second['passed'] and second['recovered'] and len(controller.starts)==2 and len(controller.stops)==1


def test_without_repair_an_unproven_start_stays_pending(tmp_path):
    controller=Controller()
    def missing(info):raise RuntimeError('not the game')
    result=open_game(controller,tmp_path,Journal(),check_any=lambda *a:'launcher',check_game=missing,
                     rounds=1,interval=0,recover=False)
    assert result['pending'] and len(controller.starts)==1 and not hasattr(controller,'stops')


def saved_launch(tmp_path, **fields):
    record=dict(version=1,serial='test-device',intent='x',before_foreground='launcher/Home',start_sent=True,
                completed=False,recovered=True)
    record.update(fields)
    (tmp_path/'user-open-game-transaction.json').write_text(json.dumps(record),encoding='utf-8')


def test_the_record_a_failed_morning_left_behind_does_not_hold_the_next_start(tmp_path):
    """The record of 2026-12-20: unfinished, its repair used. One start, and the game is there."""
    saved_launch(tmp_path)
    controller=Controller()
    result=open_game(controller,tmp_path,Journal(),check_any=lambda *a:'launcher',
                     check_game=lambda info:'the game',interval=0)
    assert result['passed'] and len(controller.starts)==1 and not hasattr(controller,'stops')
    saved=read_json(tmp_path/'user-open-game-transaction.json')
    assert saved['completed'] and not saved['recovered']
    assert len(saved['unproven'])==1 and saved['unproven'][0]['recovered'] and not saved['unproven'][0]['superseded']


@pytest.mark.parametrize('completed',[True,False])
def test_a_record_of_another_address_neither_refuses_nor_repairs(tmp_path,completed):
    """MuMu moved the port: the old record says nothing about this device."""
    saved_launch(tmp_path,serial='old-device',completed=completed,recovered=False)
    controller=Controller()
    result=open_game(controller,tmp_path,Journal(),check_any=lambda *a:'launcher',
                     check_game=lambda info:'the game',interval=0)
    assert result['reason']=='game_foreground_after_native_launch' and len(controller.starts)==1
    saved=read_json(tmp_path/'user-open-game-transaction.json')
    assert saved['serial']=='test-device' and saved['completed']
    assert [row['superseded'] for row in saved['unproven']]==([] if completed else [True])


@pytest.mark.parametrize('completed',[True,False])
def test_a_game_already_in_front_passes_whatever_the_record_says(tmp_path,completed):
    saved_launch(tmp_path,serial='old-device',completed=completed)
    controller=Controller()
    result=open_game(controller,tmp_path,Journal(),
        check_any=lambda *a:'focus com.ProjectMoon.LimbusCompany/activity',check_game=lambda info:'the game')
    assert result['passed'] and result['reason']=='game_already_foreground' and controller.starts==[]
    saved=read_json(tmp_path/'user-open-game-transaction.json')
    assert saved['serial']=='test-device' and saved['completed'] and saved['foreground']=='the game'


def test_a_record_that_cannot_be_read_forbids_nothing(tmp_path):
    (tmp_path/'user-open-game-transaction.json').write_text('{',encoding='utf-8')
    controller=Controller()
    assert open_game(controller,tmp_path,Journal(),check_any=lambda *a:'launcher',
                     check_game=lambda info:'the game')['passed']


def test_the_kept_unproven_launches_are_bounded_and_say_what_was_in_front(tmp_path):
    controller=Controller()
    def missing(info):raise RuntimeError('not the game')
    for n in range(8):
        result=open_game(controller,tmp_path,Journal(),check_any=lambda *a:'launcher %d'%n,check_game=missing,
                         rounds=1,interval=0)
        assert result['front']=='launcher %d'%n and result['reads']>0
    # Never more than one start and one close-and-start per call.
    assert len(controller.starts)==16 and len(controller.stops)==8
    saved=read_json(tmp_path/'user-open-game-transaction.json')
    assert saved['front']=='launcher 7' and [row['front'] for row in saved['unproven']]==[
        'launcher %d'%n for n in range(2,7)]


def test_a_device_whose_window_is_never_read_is_not_closed(tmp_path):
    """The repair closes the game: only after a look that saw something else in front."""
    import subprocess
    controller=Controller()
    def silent(*args):raise subprocess.TimeoutExpired('adb',8)
    result=open_game(controller,tmp_path,Journal(),check_any=silent,check_game=silent,rounds=2,interval=0)
    assert result['reason']=='launch_foreground_not_readable' and result['input_sent'] and result['front'] is None
    assert len(controller.starts)==1 and not hasattr(controller,'stops')


def test_one_unanswered_first_look_is_looked_at_again(tmp_path):
    import subprocess
    controller=Controller();looks=[]
    def slow(*args):
        looks.append(1)
        if len(looks)==1:raise subprocess.TimeoutExpired('adb',8)
        return 'focus com.ProjectMoon.LimbusCompany/activity'
    result=open_game(controller,tmp_path,Journal(),check_any=slow,check_game=lambda info:'the game',interval=0)
    assert result['reason']=='game_already_foreground' and controller.starts==[]


def test_a_stop_before_the_start_sends_nothing(tmp_path):
    controller=Controller()
    result=open_game(controller,tmp_path,Journal(),check_any=lambda *a:'launcher',
                     check_game=lambda info:'the game',stop=lambda:True)
    assert result['reason']=='stop_requested' and not result['input_sent'] and controller.starts==[]
