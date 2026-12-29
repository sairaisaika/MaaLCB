import json
import sys
from pathlib import Path
from types import SimpleNamespace
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'agent'))
import recognition
from maalimbus.common.storage import ProfileStore,read_json
from maalimbus.common.policies import Team
from maalimbus.settings.task_preferences import TaskPreferences


@pytest.fixture(autouse=True)
def isolate_fake_dispatch_controller_lease(tmp_path,monkeypatch):
    # These fake-controller unit tests must not compete with a real live runner.
    # Production lock identity/exclusion is covered in test_controller_lease.py.
    import maalimbus.common.controller_lease as leases
    monkeypatch.setattr(leases,'lease_path',lambda path:tmp_path/'unit-dispatch.lock')
    monkeypatch.setattr(recognition,'data_directory',lambda *a:tmp_path)


def test_the_task_list_offers_what_has_a_function_and_no_diagnostic_entry():
    # The stamina task only took one screenshot and returned "not implemented"; it left the
    # list on 2026-11-23 and came back on 2026-12-01 when it started assembling modules.
    # The same day "claim Mirror reward" became "claim rewards" (the season pass) and
    # mail got its own task; the Mirror payout is claimed by the Mirror task itself, and
    # the agent still knows the old name "rewards".
    pi=json.loads((ROOT/'assets/interface.json').read_text(encoding='utf-8'))
    assert [t['name'] for t in pi['task']]==['prepare_assets','open_game','mirror_loop','experience','thread','stamina','stamina_watch','claim','mail',
                                            'read_team_order','detect_emulator','close_game','close_emulator']
    assert all(not t['default_check'] for t in pi['task'])
    nodes=json.loads((ROOT/'assets/resource/base/pipeline/mirror.json').read_text(encoding='utf-8'))
    assert all(nodes[t['entry']]['custom_action']=='limbus_main_task' for t in pi['task'])
    assert 'grace_budget' not in nodes['MirrorLoop']['custom_action_param']


def test_lux_default_edits_preserve_active_mirror_scope(tmp_path):
    ProfileStore(tmp_path/'user-team-profiles.json').save([Team(2,frozenset({'Charge'})),Team(7,frozenset({'Poise'}))])
    ledger=dict(team_slots=[2,7],rotation=1,active={'id':'actual-run','team':7})
    path=tmp_path/'user-run-ledger.json';path.write_text(json.dumps(ledger))
    p=TaskPreferences(tmp_path);p.set_lux_defaults(experience_team=7,thread_team=2)
    assert p.build_for('experience').slot==7 and p.build_for('thread').slot==2
    assert read_json(path)==ledger
    before=p.path.read_bytes()
    with pytest.raises(ValueError):p.set_lux_defaults(thread_team=19)
    assert p.path.read_bytes()==before


@pytest.mark.parametrize('task',['stamina','claim','mail'])
def test_the_small_dailies_are_dispatched_to_their_own_walk(tmp_path,monkeypatch,task):
    from maalimbus.daily import daily_tasks
    monkeypatch.setattr(recognition.InputPreflight,'run',lambda *args:True)
    device=object();seen=[]
    monkeypatch.setattr(recognition.runner,'local_device',lambda *a,**k:device)
    def walk(config,directory,observer,received,journal,*,now,restart,rebind):
        # The walk is handed the one restart of the game it may use (game_restart) and
        # the way to a fresh observer and device after it.
        assert received is device and now.tzinfo is not None and callable(restart) and callable(rebind)
        seen.append((config,directory))
        return dict(task=task,passed=True,reason='not_enough_enkephalin_to_assemble',input_sent=False,clicks_sent=0)
    monkeypatch.setitem(daily_tasks.RUNNERS,task,walk)
    action=recognition.MainTaskAction(SimpleNamespace(callback_failure=None,journal=None))
    context=SimpleNamespace(tasker=SimpleNamespace(controller=SimpleNamespace()))
    args=SimpleNamespace(custom_action_param=json.dumps(dict(task=task,directory=str(tmp_path))),node_name='DailyTask')
    assert action.run(context,args) and seen==[(tmp_path,tmp_path)]
    result=read_json(tmp_path/'agent-result.json')
    assert result['passed'] and not result['input_sent']


@pytest.mark.parametrize('task',['experience','thread'])
def test_lux_dispatch_without_a_saved_team_stops_before_observation_or_device(tmp_path,monkeypatch,task):
    # Until 2026-12-01 an unfinished Mirror run blocked the Luxcavation tasks
    # (active_mirror_run_blocks_lux_navigation). The game allows both, the stage is
    # fought with its own deployment record, and a daily that waits for a Mirror run to
    # end is a daily that is not done; the run ledger is still never written here.
    from maalimbus.common.storage import write_json
    monkeypatch.setattr(recognition.InputPreflight,'run',lambda *a:True)
    monkeypatch.setattr(recognition,'data_directory',lambda *a:tmp_path)
    monkeypatch.setattr(recognition.runner,'observe',lambda *a:pytest.fail('Blocked task observed game'))
    monkeypatch.setattr(recognition.runner,'local_device',lambda *a,**k:pytest.fail('Blocked task created device'))
    path=tmp_path/'user-run-ledger.json'
    write_json(path,dict(active={'id':'actual-unpaid-run'}))
    before=path.read_bytes()
    owner=SimpleNamespace(callback_failure=None,journal=None)
    context=SimpleNamespace(tasker=SimpleNamespace(controller=SimpleNamespace()),
        get_node_data=lambda name:dict(attach=dict(slot=None)))
    args=SimpleNamespace(custom_action_param=json.dumps(dict(task=task,directory=str(tmp_path))),node_name='LuxTask')
    assert not recognition.MainTaskAction(owner).run(context,args)
    result=read_json(tmp_path/'agent-result.json')
    assert result['reason']=='lux_saved_team_not_found' and not result['input_sent']
    assert owner.callback_failure is None and path.read_bytes()==before
    assert not (tmp_path/'user-task-settings.json').exists()


@pytest.mark.parametrize('task',['experience','thread'])
def test_lux_gives_the_chosen_team_a_record_beside_the_saved_ones(tmp_path,monkeypatch,task):
    # A team chosen by its number used to stop here until its settings had been changed once.
    from maalimbus.daily import lux_run
    monkeypatch.setattr(recognition.InputPreflight,'run',lambda *a:True)
    monkeypatch.setattr(recognition.runner,'local_device',lambda *a,**k:object())
    played=[]
    def stage(data,directory,observer,device,journal,name,build,*a,**k):
        played.append(build)
        return dict(passed=True,reason='lux_cleared',input_sent=False)
    monkeypatch.setattr(lux_run,'run',stage)
    store=ProfileStore(tmp_path/'user-team-profiles.json')
    store.save([Team(1,frozenset({'Burn'}),allow=frozenset({'Golden Urn'}))])
    before=read_json(store.path)['teams']
    context=SimpleNamespace(tasker=SimpleNamespace(controller=SimpleNamespace()),
        get_node_data=lambda name:dict(attach=dict(slot=2)))
    args=SimpleNamespace(custom_action_param=json.dumps(dict(task=task,directory=str(tmp_path))),node_name='LuxTask')
    assert recognition.MainTaskAction(SimpleNamespace(callback_failure=None,journal=None)).run(context,args)
    assert played==[Team(2,frozenset())]
    assert read_json(store.path)['teams'][:1]==before and len(store.load())==2


def test_mirror_dispatch_reads_parsed_native_action_and_preserves_params(tmp_path,monkeypatch):
    monkeypatch.setattr(recognition.InputPreflight,'run',lambda *args:True)
    monkeypatch.setattr(recognition.GlobalSettingsAction,'apply',lambda *args:True)
    seen=[]
    def run(self,context,args):
        seen.append(json.loads(args.custom_action_param));return True
    monkeypatch.setattr(recognition.MirrorLoopAction,'run',run)
    def node(name):
        if name=='MirrorPreferenceEdit':return dict(attach=dict(enabled=False))
        if name=='MirrorStarSource':return dict(attach=dict(source='saved'))
        if name=='MirrorTeamStarEdit':return dict(attach=dict(edit=False))
        if name=='MirrorInitialKeyword':return dict(attach=dict(keyword='poise'))
        if name=='MirrorGiftSearch':return dict(attach=dict(mode='refuse'))
        if name=='MirrorRunBounds':return dict(attach=dict(steps='saved'))
        if name=='MirrorRunCount':return dict(attach=dict(run_count='saved'))
        if name=='MirrorBattleAssignment':return dict(attach=dict(mode='damage'))
        if name=='MirrorShopPolicy':return dict(attach=dict(shop_policy='learned'))
        if name=='MirrorShopRefreshLimit':return dict(attach=dict(shop_refreshes=3))
        if name=='MirrorShopCoinReserve':return dict(attach=dict(shop_reserve_coins=200))
        return dict(action=dict(type='Custom',param=dict(custom_action_param=dict(steps=120,run_store='config/user-run-ledger.json',stop_page='STAR_GRACES'))))
    context=SimpleNamespace(get_node_data=node)
    action=recognition.MainTaskAction(SimpleNamespace(callback_failure=None,journal=None))
    args=SimpleNamespace(custom_action_param=json.dumps(dict(task='mirror',directory=str(tmp_path))),node_name='MirrorTask')
    assert action.run(context,args)
    assert seen==[dict(steps=120,run_store='config/user-run-ledger.json',stop_page='STAR_GRACES',
                       gift_keyword='poise',gift_search='refuse',battle_assignment='damage',
                       shop_policy='learned',shop_refreshes=3,shop_reserve_coins=200,directory=str(tmp_path))]


def test_windows_open_task_requires_actual_existing_game_and_does_not_launch(tmp_path,monkeypatch):
    checked=[]
    def check(*args):checked.append(True);return True
    monkeypatch.setattr(recognition.InputPreflight,'run',check)
    context=SimpleNamespace(tasker=SimpleNamespace(controller=SimpleNamespace(info={'type':'win32'})))
    action=recognition.MainTaskAction(SimpleNamespace(callback_failure=None,journal=None))
    args=SimpleNamespace(custom_action_param=json.dumps(dict(task='open_game',directory=str(tmp_path))),node_name='OpenGameTask')
    assert action.run(context,args) and checked
    assert read_json(tmp_path/'agent-result.json')==dict(passed=True,reason='existing_windows_game_verified',input_sent=False)


def test_reward_entry_dispatches_bounded_executor_and_preserves_failure(tmp_path,monkeypatch):
    import maalimbus.reward.reward_task as task
    monkeypatch.setattr(recognition.InputPreflight,'run',lambda *args:True)
    device=object();seen=[]
    monkeypatch.setattr(recognition.runner,'local_device',lambda *a,**k:device)
    def execute(config,directory,observer,received,journal):
        assert received is device
        seen.append(directory)
        return dict(passed=False,reason='Current claim scope/budget is not authorized',input_sent=False)
    monkeypatch.setattr(task,'execute',execute)
    context=SimpleNamespace(tasker=SimpleNamespace(controller=SimpleNamespace()),
                            get_node_data=lambda name:dict(attach=dict(maximum='saved')))
    action=recognition.MainTaskAction(SimpleNamespace(callback_failure=None,journal=None))
    args=SimpleNamespace(custom_action_param=json.dumps(dict(task='rewards',directory=str(tmp_path))),node_name='RewardsTask')
    assert not action.run(context,args) and seen==[tmp_path]
    assert not read_json(tmp_path/'agent-result.json')['input_sent']


@pytest.mark.parametrize('task',['open_game','experience','thread','rewards','stamina','mirror'])
def test_expected_identity_refusal_has_result_and_does_not_poison_agent(tmp_path,monkeypatch,task):
    monkeypatch.setattr(recognition.InputPreflight,'run',lambda *args:False)
    owner=SimpleNamespace(callback_failure=None,journal=None)
    context=SimpleNamespace(tasker=SimpleNamespace(controller=SimpleNamespace(info={'type':'win32'})))
    args=SimpleNamespace(custom_action_param=json.dumps(dict(task=task,directory=str(tmp_path))),node_name='MainTask')
    assert not recognition.MainTaskAction(owner).run(context,args)
    result=read_json(tmp_path/'agent-result.json')
    assert result['task']==task and not result['input_sent'] and not result['verified_clear']
    assert 'identity failed' in result['reason'] and owner.callback_failure is None
    assert not list(tmp_path.glob('user-*.json'))


def test_busy_controller_has_durable_zero_input_result(tmp_path,monkeypatch):
    def busy(*args):raise PermissionError('canonical controller owned elsewhere')
    monkeypatch.setattr(recognition.ControllerLease,'acquire',busy)
    owner=SimpleNamespace(callback_failure=None,journal=None)
    args=SimpleNamespace(custom_action_param=json.dumps(dict(task='rewards',directory=str(tmp_path))),node_name='RewardsTask')
    assert not recognition.MainTaskAction(owner).run(SimpleNamespace(),args)
    result=read_json(tmp_path/'agent-result.json')
    assert result['reason']=='another_controller_owns_game' and not result['input_sent']
    assert owner.callback_failure is None


def test_manual_next_start_can_recheck_identity_after_expected_refusal(tmp_path,monkeypatch):
    owner=SimpleNamespace(callback_failure=None,journal=None)
    action=recognition.MainTaskAction(owner)
    context=SimpleNamespace(tasker=SimpleNamespace(controller=SimpleNamespace(info={'type':'win32'})))
    args=SimpleNamespace(custom_action_param=json.dumps(dict(task='open_game',directory=str(tmp_path))),node_name='OpenGameTask')
    monkeypatch.setattr(recognition.InputPreflight,'run',lambda *args:False)
    assert not action.run(context,args)
    monkeypatch.setattr(recognition.InputPreflight,'run',lambda *args:True)
    assert action.run(context,args)
    result=read_json(tmp_path/'agent-result.json')
    assert result['passed'] and not result['input_sent'] and owner.callback_failure is None


@pytest.mark.parametrize('task',['experience','thread'])
def test_lux_takes_the_teams_settings_before_reading_its_saved_team(tmp_path,monkeypatch,task):
    """Live 2026-12-11 00:10: the EXP stage ran before the Mirror task and deployed team 2's
    old order, though the settings already held the new one (written at 00:05)."""
    from maalimbus.common.storage import write_json
    monkeypatch.setattr(recognition.InputPreflight,'run',lambda *a:True)
    monkeypatch.setattr(recognition,'data_directory',lambda *a:tmp_path)
    monkeypatch.setattr(recognition.runner,'local_device',lambda *a,**k:pytest.fail('no device in this test'))
    write_json(tmp_path/'user-run-ledger.json',dict(active={'id':'run','team':7}))
    calls=[]
    def apply(self,context,running_team=None,queue=True):
        calls.append((running_team,queue))
        ProfileStore(tmp_path/'user-team-profiles.json').save([Team(2,frozenset({'Charge'}))])
        return True
    monkeypatch.setattr(recognition.GlobalSettingsAction,'apply',apply)
    seen=[]
    real=ProfileStore.load
    monkeypatch.setattr(ProfileStore,'load',lambda self:(seen.append(len(calls)),real(self))[1])
    monkeypatch.setattr(recognition,'MirrorLoopAction',lambda *a:pytest.fail('stop before the fight'))
    owner=SimpleNamespace(callback_failure=None,journal=None)
    context=SimpleNamespace(tasker=SimpleNamespace(controller=SimpleNamespace()),
        get_node_data=lambda name:dict(attach=dict(slot=2)))
    args=SimpleNamespace(custom_action_param=json.dumps(dict(task=task,directory=str(tmp_path))),node_name='LuxTask')
    try:
        recognition.MainTaskAction(owner).run(context,args)
    except BaseException:
        pass
    assert calls==[(7,False)] and seen and seen[0]==1


@pytest.mark.parametrize('task',['claim','mail','stamina'])
def test_every_game_task_takes_the_teams_settings_once_at_its_entry(tmp_path,monkeypatch,task):
    """One entry copies the settings for every game task, not each task on its own."""
    from maalimbus.daily import daily_tasks
    monkeypatch.setattr(recognition.InputPreflight,'run',lambda *args:True)
    monkeypatch.setattr(recognition,'data_directory',lambda *a:tmp_path)
    monkeypatch.setattr(recognition.runner,'local_device',lambda *a,**k:object())
    calls=[]
    monkeypatch.setattr(recognition.GlobalSettingsAction,'apply',
                        lambda self,context,running_team=None,queue=True:calls.append((running_team,queue)) or True)
    monkeypatch.setitem(daily_tasks.RUNNERS,task,lambda *a,**k:dict(task=task,passed=True,reason='done',
                                                                    input_sent=False,clicks_sent=0))
    action=recognition.MainTaskAction(SimpleNamespace(callback_failure=None,journal=None))
    context=SimpleNamespace(tasker=SimpleNamespace(controller=SimpleNamespace()),get_node_data=lambda name:{})
    args=SimpleNamespace(custom_action_param=json.dumps(dict(task=task,directory=str(tmp_path))),node_name='DailyTask')
    assert action.run(context,args)
    assert calls==[(None,False)]


@pytest.mark.parametrize('error',[ValueError('Cold launch needs a Maa Android controller'),TimeoutError('Maa job')])
def test_a_start_the_device_refused_is_a_named_result(tmp_path,monkeypatch,error):
    from maalimbus.device import game_launch
    def refuse(*a,**k):raise error
    monkeypatch.setattr(game_launch,'open_game',refuse)
    owner=SimpleNamespace(callback_failure=None,journal=None)
    context=SimpleNamespace(tasker=SimpleNamespace(stopping=False,controller=SimpleNamespace(info={'type':'adb'})))
    args=SimpleNamespace(custom_action_param=json.dumps(dict(task='open_game',directory=str(tmp_path))),node_name='OpenGameTask')
    assert not recognition.MainTaskAction(owner).run(context,args)
    result=read_json(tmp_path/'agent-result.json')
    assert result['reason']=='open_game_refused' and '没有启动' in result['user_message']
    assert result['input_sent'] is not isinstance(error,ValueError) and owner.callback_failure is None


def test_a_restart_after_stop_closes_nothing(tmp_path,monkeypatch):
    from maalimbus.device import game_restart
    monkeypatch.setattr(game_restart,'restart',lambda *a,**k:pytest.fail('the game was closed after Stop'))
    monkeypatch.setitem(recognition._STOP,'tasker',SimpleNamespace(stopping=True))
    context=SimpleNamespace(tasker=SimpleNamespace(controller=object()))
    assert recognition.restart_game(context,SimpleNamespace(),'mail') is False
