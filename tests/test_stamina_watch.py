"""The stamina watch: when the bar is worth a visit, whose time is moved, what a visit may touch.

The client's side is its own interface as MXU 2.7.1 serves it (`web_server.rs`): the
configuration at ``/api/config`` (GET and PUT) and the instances' state at
``/api/maa/state``. Verified live on 2026-12-02: a schedule time written by PUT while
the client ran fired two minutes later.
"""
import io
import json
import subprocess
import urllib.error
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from maalimbus.daily import stamina_watch as watch
from maalimbus.device.adb_preflight import PACKAGE

NOW = datetime(2026, 12, 3, 4, 0, tzinfo=timezone.utc)
GAME = 'mCurrentFocus=Window{1 u0 %s/%s.LimbusCompanyActivity}' % (PACKAGE, PACKAGE)
LAUNCHER = 'mCurrentFocus=Window{2 u0 com.mumu.launcher/com.mumu.launcher.Launcher}'
OTHER = 'mCurrentFocus=Window{3 u0 com.example.game/.UnityPlayerNativeActivity}'


class Journal:
    def __init__(self):
        self.rows = []

    def record(self, event, **fields):
        self.rows.append((event, fields))


class Client:
    """The running client: serves its configuration and state on one port, remembers PUTs."""

    def __init__(self, configuration, port=12711, running=()):
        self.configuration, self.port, self.running, self.puts = configuration, port, set(running), []

    def __call__(self, request, timeout=None):
        url = request.full_url
        if ':%d/' % self.port not in url:
            raise urllib.error.URLError('refused')
        if url.endswith('/api/config') and request.get_method() == 'GET':
            body = self.configuration
        elif url.endswith('/api/config'):
            self.configuration = json.loads(request.data.decode('utf-8'))
            self.puts.append(self.configuration)
            body = dict(ok=True)
        elif url.endswith('/api/maa/state'):
            body = dict(instances={item['id']: dict(is_running=item['id'] in self.running)
                                   for item in self.configuration['instances']})
        else:
            raise urllib.error.URLError('no such route')
        return io.BytesIO(json.dumps(body).encode('utf-8'))


def configuration(port=12711, watch_enabled=True, daily_times=('18:25',)):
    return dict(settings=dict(webServerEnabled=True, webServerPort=port), instances=[
        dict(id='daily01', name='每日', tasks=[], schedulePolicies=[
            dict(id='p1', name='策略 1', enabled=True, weekdays=list(range(7)), times=list(daily_times))]),
        dict(id='watch01', name='体力', tasks=[], schedulePolicies=[
            dict(id='p2', name='体力看守', enabled=watch_enabled, weekdays=list(range(7)), times=['03:00'])])])


def installation(tmp_path, value):
    (tmp_path / 'config').mkdir(exist_ok=True)
    (tmp_path / 'config/mxu-MaaLimbus.json').write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    return tmp_path


def times(client):
    return {item['id']: [policy['times'] for policy in item['schedulePolicies']] for item in client.configuration['instances']}


def test_the_bar_is_worth_a_visit_at_whole_modules_short_of_its_limit():
    # 147 at level 93: seven modules at 140, and seven points (42 minutes) of room.
    assert watch.target(147) == 140 and watch.target(140) == 135 and watch.target(100) == 95
    assert watch.target(24) == 20 and watch.target(20) == 20
    assert watch.minutes_until(7, 147) == 798                 # (140 - 7) points, six minutes each
    assert watch.minutes_until(139, 147) == watch.MIN_MINUTES and watch.minutes_until(147, 147) == watch.MIN_MINUTES
    assert watch.next_time(7, 147, NOW) == NOW + timedelta(minutes=798)
    reading = dict(read_at=NOW.isoformat(), have=7, limit=147)
    assert watch.estimate(reading, NOW + timedelta(hours=1)) == (17, 147)
    assert watch.estimate(reading, NOW + timedelta(hours=40)) == (147, 147)
    assert watch.estimate(dict(have=7), NOW) is None


def test_only_this_installations_running_client_is_spoken_to(tmp_path):
    root = installation(tmp_path, configuration())
    assert watch.client(root, opener=Client(configuration()))[0] == 'http://127.0.0.1:12711/api'
    # The client took a later port because its own was busy.
    assert watch.client(root, opener=Client(configuration(), port=12713))[0] == 'http://127.0.0.1:12713/api'
    # Something else answers on that port, or a client of another project does.
    stranger = Client(dict(instances=[dict(id='someone-else', schedulePolicies=[])]))
    assert watch.client(root, opener=stranger) is None
    assert watch.client(root, opener=Client(configuration(), port=12999)) is None
    off = configuration()
    off['settings']['webServerEnabled'] = False
    assert watch.client(installation(tmp_path, off), opener=Client(configuration())) is None
    assert watch.client(tmp_path / 'nowhere', opener=Client(configuration())) is None


def test_only_the_policy_named_for_the_watch_is_moved_and_only_its_time(tmp_path):
    root = installation(tmp_path, configuration())
    client = Client(configuration())
    when = datetime(2026, 12, 3, 7, 43)
    moved = watch.reschedule(root, when, opener=client)
    assert moved['moved'] == 1 and moved['time'] == '07:43' and moved['reason'] == 'watch_time_moved'
    assert times(client) == dict(daily01=[['18:25']], watch01=[['07:43']]) and len(client.puts) == 1
    # A policy the player switched off keeps its switch; its time is still kept current.
    client = Client(configuration(watch_enabled=False))
    moved = watch.reschedule(root, when, opener=client)
    assert moved['policies'][0]['enabled'] is False
    assert client.configuration['instances'][1]['schedulePolicies'][0]['enabled'] is False
    # No policy named for the watch: nothing is created and nothing is written.
    plain = configuration()
    plain['instances'][1]['schedulePolicies'][0]['name'] = '策略 2'
    client = Client(plain)
    moved = watch.reschedule(installation(tmp_path, plain), when, opener=client)
    assert moved == dict(moved=0, reason='no_schedule_policy_named_for_the_watch', time='07:43') and client.puts == []
    # No client running: the answer says so.
    assert watch.reschedule(root, when, opener=Client(configuration(), port=12999)) == dict(
        moved=0, reason='client_not_reachable')


def test_the_watch_keeps_away_from_another_lists_own_time(tmp_path):
    value = configuration(daily_times=('18:25', '06:00'))
    at = lambda hour, minute: watch.clear_of_other_lists(datetime(2026, 12, 3, hour, minute), value).strftime('%H:%M')
    assert at(7, 43) == '07:43' and at(18, 14) == '18:14' and at(18, 31) == '18:31'
    # Ten minutes before to five after another list's time: after that list instead.
    assert at(18, 15) == '19:55' and at(18, 25) == '19:55' and at(18, 30) == '19:55'
    assert at(5, 55) == '07:30'
    # A disabled policy of another list is no reason to move.
    value['instances'][0]['schedulePolicies'][0]['enabled'] = False
    assert at(18, 25) == '18:25'


def test_another_instance_running_its_list_is_seen(tmp_path):
    root = installation(tmp_path, configuration())
    assert watch.other_list_running(root, opener=Client(configuration())) is False
    assert watch.other_list_running(root, opener=Client(configuration(), running=['daily01'])) is True
    # The watch's own instance is running whenever the watch asks.
    assert watch.other_list_running(root, opener=Client(configuration(), running=['watch01'])) is False
    assert watch.other_list_running(root, opener=Client(configuration(), port=12999)) is None


def test_what_a_visit_may_do_follows_from_what_is_in_front():
    assert watch.decide(GAME, 'com.mumu.launcher', True) == 'defer_list'
    assert watch.decide(GAME, 'com.mumu.launcher', False) == 'game_open'
    assert watch.decide(LAUNCHER, 'com.mumu.launcher', None) == 'start_game'
    assert watch.decide(OTHER, 'com.mumu.launcher', False) == 'defer_app'
    assert watch.decide(None, 'com.mumu.launcher', False) == 'defer_unknown'
    assert watch.decide(OTHER, None, False) == 'defer_unknown'

    def run(arguments, **kw):
        # Live 2026-12-03 on the MuMu instance: without "-a android.intent.action.MAIN"
        # the answer is "No activity found"; with it, the two lines below.
        assert arguments[-4:] == ['-a', 'android.intent.action.MAIN', '-c', 'android.intent.category.HOME']
        return SimpleNamespace(stdout='priority=0 preferredOrder=0 match=0x108000 specificIndex=-1 isDefault=true\n'
                                      'app.lawnchair/.LawnchairLauncher\n')
    assert watch.home_package('adb', '127.0.0.1:1', run=run) == 'app.lawnchair'
    assert watch.home_package('adb', '127.0.0.1:1', run=lambda *a, **k: SimpleNamespace(stdout='No activity found\n')) is None


def visit(tmp_path, client, front, exchange_result=None, close_emulator=False, open_game=None):
    root = installation(tmp_path, configuration())
    calls = []
    controller = SimpleNamespace(info=dict(type='adb', adb_path='adb', adb_serial='127.0.0.1:1'))

    def exchange(config, directory, observer, device, journal, *, now, restart, rebind):
        # live pi-20261203-040604: the exchange works through a pair made after the
        # watch's own questions to the framework, never the one the task began with.
        assert (observer, device) == ('fresh observer', 'fresh device') and rebind() == ('fresh observer', 'fresh device')
        calls.append('exchange')
        return dict(exchange_result or dict(task='stamina', passed=True, reason='modules_assembled', before=143, after=3,
                                            modules=7, limit=147, input_sent=True, clicks_sent=4))
    journal = Journal()
    result = watch.run(
        root, tmp_path, tmp_path, controller, 'first observer', 'first device', journal, now=NOW, exchange=exchange,
        rebind=lambda: ('fresh observer', 'fresh device'),
        open_game=open_game or (lambda controller, config, journal: calls.append('open') or dict(
            passed=True, reason='game_foreground_after_native_launch')),
        close_game=lambda controller, journal: calls.append('close') or dict(passed=True, reason='game_closed'),
        close_emulator=(lambda: calls.append('shutdown') or dict(passed=True, reason='emulator_closed')) if close_emulator else None,
        foreground=front if callable(front) else lambda adb, serial: front, home=lambda adb, serial: 'com.mumu.launcher', opener=client)
    return result, calls, journal


def test_a_visit_to_an_idle_emulator_starts_the_game_converts_and_closes_what_it_opened(tmp_path):
    client = Client(configuration())
    result, calls, _ = visit(tmp_path, client, LAUNCHER, close_emulator=True)
    assert calls == ['open', 'exchange', 'close', 'shutdown']
    assert result['passed'] and result['exchange'] == 'modules_assembled' and result['started_game']
    # 3 left of 147: back at 140, (140 - 3) * 6 minutes later.
    when = (NOW + timedelta(minutes=822)).astimezone().strftime('%H:%M')
    assert result['schedule']['time'] == when and times(client)['watch01'] == [[when]]
    ledger = watch.load(tmp_path)
    assert ledger['have'] == 3 and ledger['limit'] == 147 and ledger['target'] == 140 and ledger['source'] == 'stamina_watch'
    line = watch.say(result)
    assert '兑换了 7 个模块' in line and '已关闭' in line and when in line
    # Without the option the emulator stays on.
    assert visit(tmp_path, Client(configuration()), LAUNCHER)[1] == ['open', 'exchange', 'close']


def test_a_game_that_was_open_already_is_converted_and_left_open(tmp_path):
    result, calls, _ = visit(tmp_path, Client(configuration()), GAME, close_emulator=True)
    assert calls == ['exchange'] and result['passed'] and not result['started_game'] and result['closed'] is None
    # Too little to convert is a reading all the same: the time is set from it.
    low = dict(task='stamina', passed=True, reason='not_enough_enkephalin_to_assemble', before=11, limit=147,
               input_sent=False, clicks_sent=0)
    client = Client(configuration())
    result, calls, _ = visit(tmp_path, client, GAME, exchange_result=low)
    assert result['schedule']['minutes'] == (140 - 11) * 6 and result['schedule']['moved'] == 1


def test_an_emulator_in_someone_elses_use_is_not_touched_and_the_watch_comes_back(tmp_path):
    later = (NOW + timedelta(minutes=watch.RETRY_MINUTES)).astimezone().strftime('%H:%M')
    for front, running, reason in ((GAME, ['daily01'], watch.DEFER_LIST), (OTHER, [], watch.DEFER_APP),
                                   (None, [], watch.DEFER_UNKNOWN)):
        client = Client(configuration(), running=running)
        result, calls, journal = visit(tmp_path, client, front, close_emulator=True)
        assert calls == [] and result['passed'] and result['reason'] == reason and not result['input_sent']
        assert times(client)['watch01'] == [[later]] and later in watch.say(result)
        assert [event for event, _ in journal.rows] == ['stamina_watch_decided', 'stamina_watch_deferred']
    # A visit that read nothing writes no reading.
    assert watch.load(tmp_path) is None


def test_an_exchange_without_a_reading_brings_the_watch_back_in_half_an_hour(tmp_path):
    client = Client(configuration())
    failed = dict(task='stamina', passed=False, reason='server_scheduled_maintenance', input_sent=False, clicks_sent=0,
                  notice='scheduled_maintenance', resume='You will be able to login after 12:00 (KST)')
    result, calls, _ = visit(tmp_path, client, LAUNCHER, exchange_result=failed)
    assert calls == ['open', 'exchange', 'close'] and not result['passed']
    later = (NOW + timedelta(minutes=watch.RETRY_MINUTES)).astimezone().strftime('%H:%M')
    assert times(client)['watch01'] == [[later]]
    assert '例行维护' in watch.say(result)


@pytest.mark.parametrize('error,reason', [
    (None, 'launch_foreground_not_proven'), (ValueError('not Android'), 'open_game_refused'),
    (subprocess.TimeoutExpired('adb', 8), 'open_game_refused'), (TimeoutError('Maa job'), 'open_game_refused')])
def test_a_game_that_does_not_start_still_brings_the_watch_back(tmp_path, error, reason):
    def start(controller, config, journal):
        if error is not None:
            raise error
        return dict(passed=False, reason=reason, front='launcher', input_sent=True)
    client = Client(configuration())
    result, calls, _ = visit(tmp_path, client, LAUNCHER, open_game=start)
    later = (NOW + timedelta(minutes=watch.RETRY_MINUTES)).astimezone().strftime('%H:%M')
    assert calls == [] and not result['passed'] and result['reason'] == reason
    assert times(client)['watch01'] == [[later]]
    line = watch.say(result)
    assert later in line and reason not in line          # a sentence, not a code


def test_a_window_adb_does_not_name_brings_the_watch_back(tmp_path):
    def silent(adb, serial):
        raise subprocess.TimeoutExpired('adb', 8)
    client = Client(configuration())
    result, calls, _ = visit(tmp_path, client, silent)
    later = (NOW + timedelta(minutes=watch.RETRY_MINUTES)).astimezone().strftime('%H:%M')
    assert calls == [] and result['reason'] == watch.DEFER_UNKNOWN and times(client)['watch01'] == [[later]]


def test_the_daily_exchange_moves_the_watch_too(tmp_path):
    root = installation(tmp_path, configuration())
    client = Client(configuration())
    daily = dict(task='stamina', passed=True, reason='modules_assembled', before=115, after=15, modules=5, limit=147)
    moved = watch.after_reading(root, tmp_path, daily, NOW, 'stamina', opener=client)
    assert moved['moved'] == 1 and moved['have'] == 15 and moved['minutes'] == (140 - 15) * 6
    assert watch.load(tmp_path)['source'] == 'stamina'
    # A result that read nothing changes nothing.
    assert watch.after_reading(root, tmp_path, dict(reason='daily_page_not_recognised'), NOW, 'stamina', opener=client) is None
    assert len(client.puts) == 1


def test_an_exchange_stands_when_the_game_cannot_be_closed(tmp_path, monkeypatch):
    def refuses():
        raise RuntimeError('adb went away')
    calls = []
    controller = SimpleNamespace(info=dict(type='adb', adb_path='adb', adb_serial='127.0.0.1:1'))
    done = dict(task='stamina', passed=True, reason='modules_assembled', before=143, after=3, modules=7, limit=147,
                input_sent=True, clicks_sent=4)
    result = watch.run(
        installation(tmp_path, configuration()), tmp_path, tmp_path, controller, 'observer', 'device', Journal(), now=NOW,
        exchange=lambda *a, **k: done, open_game=lambda *a: dict(passed=True, reason='game_foreground_after_native_launch'),
        close_game=lambda *a: refuses(), foreground=lambda *a: LAUNCHER, home=lambda *a: 'com.mumu.launcher',
        opener=Client(configuration()))
    assert result['passed'] and result['exchange'] == 'modules_assembled' and result['closed'] == 'not_closed:RuntimeError'
