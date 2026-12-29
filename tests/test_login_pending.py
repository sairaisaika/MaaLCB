"""Mandatory startup ownership checks; no optional historical frame dependency."""
import copy
import pytest
from maalimbus.mirror import runner
from maalimbus.screen import service_notice
from maalimbus.screen.vision import Text,classify
from test_recovery_budget import _loop


def title():
    return dict(scene='TITLE',frame='frame-0001',size=[1920,1080],image_sha256='a'*64,
        ocr=[dict(text='TOUCH TO START',box=[844,810,224,41],score=.99)])


def update_notice():
    record=title();record['ocr']+= [dict(text=text,box=box,score=.99) for text,box in (
        ('Game client is not up to date.',[720,465,500,40]),
        ('Please update to the latest version.',[700,510,540,40]),
        ('Close',[760,685,100,35]),('Go to Store',[1010,685,200,35]))]
    return record


def shutdown_notice(scene='GIFT_SEARCH'):
    # live pi-20261125-195746 frame-0048: the dialog over the gift search page.
    return dict(scene=scene,frame='frame-0048',size=[1920,1080],image_sha256='c'*64,ocr=[
        dict(text='E.G.O Gift Search',box=[218,52,290,40],score=.99),
        dict(text='Refuse Gift',box=[1302,843,152,34],score=.99),
        dict(text='Cannot operate the game.',box=[778,466,356,36],score=1.0),
        dict(text='Shutting down now.',box=[826,510,268,28],score=1.0),
        dict(text='Close',box=[910,678,92,40],score=1.0)])


def download_notice(scene='HOME'):
    # live packaged-mirror-20261126-042150 frame-2244: the dialog over the main menu.
    return dict(scene=scene,frame='frame-2244',size=[1920,1080],image_sha256='d'*64,ocr=[
        dict(text='Window',box=[1202,968,80,28],score=.99),dict(text='Drive',box=[1438,968,68,28],score=.99),
        dict(text='A new download has been added.',box=[712,464,488,34],score=.999),
        dict(text='The game will be closed; please restart the',box=[650,500,618,40],score=.998),
        dict(text='game to download the update.',box=[734,540,446,39],score=.995),
        dict(text='Confirm',box=[926,724,114,40],score=1.0)])


def download_question(scene='TITLE'):
    # live pi-20261203-160729 frame-0009: the question over the title screen (words and boxes only).
    return dict(scene=scene,frame='frame-0009',size=[1920,1080],image_sha256='e'*64,ocr=[
        dict(text='Change Account',box=[60,920,160,30],score=.99),
        dict(text='Downloading 18.31 GB of data.',box=[770,353,376,34],score=.97),
        dict(text='You will be returned to the title screen if your device has insufficient',box=[550,450,818,28],score=1.0),
        dict(text='storage space.',box=[866,490,184,28],score=1.0),
        dict(text='A direct Internet connection (Wi-Fi) is recommended.',box=[632,565,648,36],score=1.0),
        dict(text='Close',box=[752,663,94,41],score=1.0),dict(text='Confirm',box=[1054,663,134,41],score=1.0)])


def download_progress():
    # The progress bar after Confirm, as seen on a screenshot of 2026-12-03 (no stored frame).
    return dict(scene='UNKNOWN',frame='frame-0001',size=[1920,1080],image_sha256='f'*64,ocr=[
        dict(text='3.03 MB/S',box=[40,866,120,30],score=.95),
        dict(text='DOWNLOADING UPDATE 40.56% 0/1',box=[40,906,470,36],score=.93),
        dict(text='NOW LOADING...',box=[1620,906,240,34],score=.97)])


@pytest.mark.parametrize('missing',[None,'Confirm','Close','storage space.'])
def test_the_download_question_ends_the_invocation_and_presses_nothing(missing,tmp_path,monkeypatch):
    record=download_question()
    if missing:record['ocr']=[r for r in record['ocr'] if r['text']!=missing]
    notice=service_notice.from_record(record)
    assert notice['kind']=='download_question' and notice['amount']=='18.31 GB'
    assert notice['complete'] is (missing in (None,'storage space.'))
    assert service_notice.close_candidates(record)==[]
    texts=[Text(r['text'],tuple(r['box']),r['score']) for r in record['ocr']]
    assert classify(texts,{},(1920,1080))=='UNKNOWN_DIALOG'
    loop=_loop(tmp_path);loop.state['pending']={'keep':'business'}
    monkeypatch.setattr(loop,'_observe',lambda **kw:record)
    result=loop.step()
    assert result['stopped']=='the_game_asks_to_download_data_first'
    assert not result['input_sent'] and not loop.device.clicks
    assert loop.state['pending']=={'keep':'business'}


def test_a_title_that_only_says_how_much_to_download_is_still_the_question():
    # Frames 0017-0045 of the same run: an Android dialog covered everything but the first line.
    record=dict(download_question(),ocr=[dict(text='Downloading 18.31 GB of data',box=[772,355,370,26],score=.98)])
    notice=service_notice.from_record(record)
    assert notice['kind']=='download_question' and notice['complete'] is False


def test_the_download_progress_screen_ends_the_invocation_and_presses_nothing(tmp_path,monkeypatch):
    record=download_progress()
    notice=service_notice.from_record(record)
    assert (notice['kind'],notice['stage'],notice['percent'])==('download_in_progress','UPDATE',40.56)
    split=dict(record,ocr=[dict(text='DOWNLOADING RESOURCES',box=[40,906,330,36],score=.93),
                           dict(text='3.21% 48/1496',box=[380,906,200,36],score=.9)])
    assert service_notice.from_record(split)['percent']==3.21
    loop=_loop(tmp_path)
    monkeypatch.setattr(loop,'_observe',lambda **kw:record)
    result=loop.step()
    assert result['stopped']=='the_game_is_downloading_data' and not loop.device.clicks
    from maalimbus.daily import daily_tasks
    from maalimbus.device import startup_wait
    texts=[Text(r['text'],tuple(r['box']),r['score']) for r in record['ocr']]
    assert startup_wait.state(texts,(1920,1080))==dict(kind='service',notice='download_in_progress')
    assert '下载完成后再运行' in daily_tasks.say(dict(passed=False,reason='the_game_is_downloading_data'))
    # The same words anywhere but the bottom edge are not the progress bar.
    elsewhere=dict(record,ocr=[dict(text='DOWNLOADING UPDATE 40.56% 0/1',box=[700,400,470,36],score=.93)])
    assert service_notice.from_record(elsewhere) is None


@pytest.mark.parametrize('missing',[None,'Confirm','game to download the update.'])
def test_the_restart_to_download_dialog_ends_the_invocation_and_presses_nothing(missing,tmp_path,monkeypatch):
    record=download_notice()
    if missing:record['ocr']=[r for r in record['ocr'] if r['text']!=missing]
    notice=service_notice.from_record(record)
    assert notice['kind']=='restart_for_download' and notice['complete'] is (missing is None)
    assert service_notice.close_candidates(record)==[]
    loop=_loop(tmp_path);loop.state['pending']={'keep':'business'}
    monkeypatch.setattr(loop,'_observe',lambda **kw:record)
    result=loop.step()
    assert result['stopped']=='the_game_asks_to_be_restarted_to_download_an_update'
    assert not result['input_sent'] and not loop.device.clicks
    assert loop.state['pending']=={'keep':'business'}
    assert not runner.events(tmp_path,'window_intent')
    assert not service_notice.dismissed_successor(record,'HOME')


@pytest.mark.parametrize('missing',[None,'Close','Shutting down now.'])
def test_the_shutdown_dialog_ends_the_invocation_by_name_and_presses_nothing(missing,tmp_path,monkeypatch):
    record=shutdown_notice()
    if missing:record['ocr']=[r for r in record['ocr'] if r['text']!=missing]
    notice=service_notice.from_record(record)
    assert notice['kind']=='session_shutdown' and notice['complete'] is (missing is None)
    # Its Close shuts the client down: it is never offered as a way on.
    assert service_notice.close_candidates(record)==[]
    loop=_loop(tmp_path);loop.state['pending']={'keep':'business'}
    monkeypatch.setattr(loop,'_observe',lambda **kw:record)
    result=loop.step()
    assert result['stopped']=='the_game_says_it_cannot_be_operated_and_is_shutting_down'
    assert not result['input_sent'] and not loop.device.clicks
    assert loop.state['pending']=={'keep':'business'}
    assert not runner.events(tmp_path,'window_intent')


def test_the_page_under_the_shutdown_dialog_is_not_a_dismissed_notice():
    for page in ('HOME','TITLE','DRIVE','MIRROR_ENTRY'):
        assert not service_notice.dismissed_successor(shutdown_notice(page),page)
    # The maintenance notice keeps its own kind; the two are told apart by their titles.
    maintenance=dict(shutdown_notice(),ocr=[
        dict(text='Server is under Scheduled Maintenance.',box=[686,470,542,28],score=1.0),
        dict(text='You will be able to login after 12:00 (KST)',box=[674,504,566,36],score=.99),
        dict(text='Close',box=[910,678,92,40],score=1.0)])
    assert service_notice.from_record(maintenance)['kind']=='scheduled_maintenance'


@pytest.mark.parametrize('page',['TITLE','UNKNOWN','LOADING','CONNECTING'])
def test_acknowledged_login_waits_on_original_clock_without_second_input(page,tmp_path,monkeypatch):
    loop=_loop(tmp_path);clock=[100.]
    monkeypatch.setattr(runner.time,'monotonic',lambda:clock[0]);monkeypatch.setattr(runner.time,'sleep',lambda *a:None)
    loop.state['pending']={'business':'keep'}
    assert loop._startup_handoff(title())['input_sent'];deadline=loop.startup_deadline
    clock[0]=130.;record=dict(title(),scene=page,frame='frame-0002')
    result=loop._startup_handoff(record)
    assert result['waiting'] and not result['input_sent'] and not result['done']
    assert loop.startup_deadline==deadline and len(loop.device.clicks)==1
    assert loop.state['pending']=={'business':'keep'}
    assert runner.events(tmp_path,'login_response_wait')[-1]['remaining_seconds']==150.


def test_login_wait_obeys_tighter_task_deadline_and_home_can_settle(tmp_path,monkeypatch):
    loop=_loop(tmp_path);clock=[100.]
    monkeypatch.setattr(runner.time,'monotonic',lambda:clock[0]);monkeypatch.setattr(runner.time,'sleep',lambda *a:None)
    loop._startup_handoff(title());original=loop.startup_deadline;loop.deadline=110.
    assert loop._startup_handoff(title())['waiting']
    assert runner.events(tmp_path,'login_response_wait')[-1]['remaining_seconds']==10.
    home=dict(title(),scene='HOME',frame='frame-0002',image_sha256='b'*64)
    assert loop._startup_handoff(home) is None and 'login_input_entry' not in loop.state
    assert loop.startup_deadline==original and len(loop.device.clicks)==1


def test_title_deadline_exhaustion_names_missing_response_not_an_input_failure(tmp_path,monkeypatch):
    loop=_loop(tmp_path);clock=[100.]
    monkeypatch.setattr(runner.time,'monotonic',lambda:clock[0]);monkeypatch.setattr(runner.time,'sleep',lambda *a:None)
    loop._startup_handoff(title());clock[0]=281.
    result=loop._startup_handoff(title())
    assert result['stopped']=='login_response_not_observed_before_deadline'
    assert len(loop.device.clicks)==1 and loop.startup_deadline==280.


@pytest.mark.parametrize('missing',[None,'Close','Go to Store','Please update to the latest version.'])
def test_client_update_foreground_veto_never_grants_close_or_store(missing,tmp_path,monkeypatch):
    record=update_notice()
    if missing:record['ocr']=[r for r in record['ocr'] if r['text']!=missing]
    notice=service_notice.from_record(record)
    assert notice['kind']=='client_update_required'
    assert service_notice.close_candidates(record)==[]
    assert classify([Text(r['text'],tuple(r['box']),r['score']) for r in record['ocr']],{},record['size'])=='UNKNOWN_DIALOG'
    loop=_loop(tmp_path);loop.state['pending']={'keep':'business'}
    monkeypatch.setattr(loop,'_observe',lambda **kw:record)
    result=loop.step()
    assert result['stopped']=='game_client_update_required' and not result['input_sent']
    assert not loop.device.clicks and loop.state['pending']=={'keep':'business'}
    assert not runner.events(tmp_path,'window_intent')


def test_delayed_client_update_preempts_pending_login_wait(tmp_path,monkeypatch):
    loop=_loop(tmp_path);monkeypatch.setattr(runner.time,'sleep',lambda *a:None)
    loop._startup_handoff(title());entry=loop.state['login_input_entry']
    result=loop._startup_handoff(update_notice())
    assert result['stopped']=='game_client_update_required' and len(loop.device.clicks)==1
    assert loop.state['login_input_entry'] is entry and not entry['passed']


def test_observe_only_does_not_wait_or_repeat_an_old_login(tmp_path,monkeypatch):
    loop=_loop(tmp_path);monkeypatch.setattr(runner.time,'sleep',lambda *a:None)
    loop._startup_handoff(title());deadline=loop.startup_deadline
    loop.settings=runner.Settings({'observe_only':True})
    result=loop._startup_handoff(title())
    assert result['done'] and not result['input_sent'] and len(loop.device.clicks)==1
    assert loop.startup_deadline==deadline


def test_expired_unknown_can_still_reach_normal_independent_reread(tmp_path,monkeypatch):
    loop=_loop(tmp_path);clock=[100.]
    monkeypatch.setattr(runner.time,'monotonic',lambda:clock[0]);monkeypatch.setattr(runner.time,'sleep',lambda *a:None)
    loop._startup_handoff(title());clock[0]=281.
    assert loop._startup_handoff(dict(title(),scene='UNKNOWN')) is None
    assert loop.startup_deadline==280. and len(loop.device.clicks)==1
