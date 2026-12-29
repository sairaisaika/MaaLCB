"""Go online when the Enkephalin is about to be full, convert it, and set the next time.

The daily list converts Enkephalin once a day, at the hour the player chose. Enkephalin
comes back at one point every six minutes up to a limit that grows with the level (147
at level 93), so a full bar takes under fifteen hours and everything after that is lost.
This is a second loop, apart from the daily one: an instance of the client whose list
holds the one task "stamina watch" and whose schedule policy has "体力" or "stamina" in
its name. Each time Enkephalin is read (by the watch or by the daily exchange) the time
of that policy is moved to when the bar will next be worth converting.

How the time is moved. The client (MXU 2.7.1) keeps its schedule in its configuration
and serves that configuration at ``/api/config`` on a local port; a PUT there is its own
channel for a change from outside the window (``web_server.rs``: "notify every client,
browser and desktop, that the configuration changed"). Verified live on 2026-12-02: a
time written this way while the client ran fired two minutes later. The client matches
a policy's ``HH:MM`` against the wall clock every 30 seconds and repeats it every day,
so a time that could not be moved still fires the next day.

What the watch touches. Two lists share one emulator, and other things use it too, so
the watch is one task that owns its whole visit:

* another instance of the client is running its list: nothing is pressed, the watch
  comes back in half an hour;
* an app other than the game or the launcher is in front: the same;
* the game is already in front: the Enkephalin is converted and the game is left open;
* the launcher is in front: the game is started, the Enkephalin converted, the game
  closed again, and the emulator too when the task's option says so.

Nothing here reads a frame by itself; the exchange is `daily_tasks.assemble_modules`.
"""
import json
import math
import subprocess
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..device.adb_preflight import PACKAGE
from .daily_pages import ENKEPHALIN_PER_MODULE
from ..device.game_launch import ERRORS as START_ERRORS, MISSED_LOOK, NOT_STARTED, refused

TASK = 'stamina_watch'
LEDGER = 'user-stamina-watch.json'
#: One point of Enkephalin comes back every six minutes.
REGEN_SECONDS = 360
#: The bar is converted this many points before its limit at the latest: half an hour
#: for a schedule that fires a minute late or a game that takes long to start.
BUFFER = 5
#: Come back this much later when the emulator is someone else's for now, or when no
#: reading was made.
RETRY_MINUTES = 30
#: Never sooner than this.
MIN_MINUTES = 10
#: A schedule policy is the watch's own when its name says so (the player names it).
POLICY_WORDS = ('体力', 'stamina', 'enkephalin', '脑啡肽')
#: The client tries its configured port and then the next ones (`MAX_PORT_ATTEMPTS`).
PORT_SPAN = 10
DEFAULT_PORT = 12701
#: Keep this far from another list's own time: that list would find the game taken.
AVOID_BEFORE_MINUTES = 10
AVOID_AFTER_MINUTES = 5
AVOID_PUSH_MINUTES = 90

DEFER_LIST = 'stamina_watch_left_for_the_list_that_is_running'
DEFER_APP = 'stamina_watch_left_for_the_app_in_front'
DEFER_UNKNOWN = 'stamina_watch_could_not_tell_what_is_in_front'


def target(limit):
    """The Enkephalin at which the bar is worth a visit: whole modules, short of the limit."""
    limit = int(limit)
    whole = ENKEPHALIN_PER_MODULE * (limit // ENKEPHALIN_PER_MODULE)
    return max(ENKEPHALIN_PER_MODULE, min(whole, limit - BUFFER))


def minutes_until(have, limit):
    """Minutes from a reading of `have`/`limit` until the bar reaches `target(limit)`."""
    points = target(limit) - int(have)
    return max(MIN_MINUTES, math.ceil(points * REGEN_SECONDS / 60))


def next_time(have, limit, now):
    return now + timedelta(minutes=minutes_until(have, limit))


def estimate(reading, now):
    """What the bar holds now, from a ledger reading: ``(have, limit)`` or None."""
    try:
        read_at = datetime.fromisoformat(reading['read_at'])
        have, limit = int(reading['have']), int(reading['limit'])
    except (KeyError, TypeError, ValueError):
        return None
    gained = max(0, int((now - read_at).total_seconds() // REGEN_SECONDS))
    return min(limit, have + gained), limit


def load(config):
    try:
        value = json.loads((Path(config) / LEDGER).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) and value.get('version') == 1 else None


def remember(config, have, limit, now, source, next_at=None):
    """Write the reading (and when the watch comes back) to the watch's own ledger."""
    value = dict(version=1, read_at=now.astimezone(timezone.utc).isoformat(), have=int(have), limit=int(limit),
                 target=target(limit), source=source,
                 next_at=None if next_at is None else next_at.astimezone(timezone.utc).isoformat())
    path = Path(config) / LEDGER
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    return value


# -- the client's own configuration ------------------------------------------------
def _client_file(application_root):
    files = sorted(Path(application_root).glob('config/mxu-*.json'))
    return files[0] if files else None


def _saved(application_root):
    path = _client_file(application_root)
    try:
        if path is None or path.stat().st_size > 4 * 1024 * 1024:
            return None
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _call(url, method='GET', body=None, *, opener=urllib.request.urlopen, timeout=4):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode('utf-8')
    request = urllib.request.Request(url, data=data, method=method, headers={'Content-Type': 'application/json'})
    with opener(request, timeout=timeout) as response:
        raw = response.read()
    return json.loads(raw.decode('utf-8')) if raw else None


def client(application_root, *, opener=urllib.request.urlopen):
    """``(base_url, configuration)`` of the running client that owns this installation, or None.

    The port is the one saved in the client's settings, or one of the next few. A server
    is taken for this installation's client only when the configuration it serves holds
    one of the instance ids of the saved file: another program on that port, or another
    project's client, is left alone.
    """
    saved = _saved(application_root)
    if saved is None:
        return None
    settings = saved.get('settings') if isinstance(saved.get('settings'), dict) else {}
    if settings.get('webServerEnabled') is False:
        return None
    try:
        first = int(settings.get('webServerPort') or DEFAULT_PORT)
    except (TypeError, ValueError):
        first = DEFAULT_PORT
    own = {item.get('id') for item in saved.get('instances') or [] if isinstance(item, dict)}
    for port in range(first, first + PORT_SPAN):
        base = 'http://127.0.0.1:%d/api' % port
        try:
            served = _call(base + '/config', opener=opener)
        except (OSError, ValueError, urllib.error.URLError):
            continue
        if isinstance(served, dict) and own & {item.get('id') for item in served.get('instances') or []
                                               if isinstance(item, dict)}:
            return base, served
    return None


def _watch_policies(instance):
    """The schedule policies of `instance` that the player named for the watch."""
    found = []
    for policy in instance.get('schedulePolicies') or []:
        name = str(policy.get('name') or '').lower()
        if any(word in name for word in POLICY_WORDS):
            found.append(policy)
    return found


def _minutes(text):
    hours, minutes = text.split(':')
    return int(hours) * 60 + int(minutes)


def clear_of_other_lists(when, configuration):
    """`when`, moved later if it sits on another list's own time.

    A list that starts while the watch holds the game finds it taken and stops. Within
    `AVOID_BEFORE_MINUTES` before and `AVOID_AFTER_MINUTES` after another instance's
    enabled time the watch stays away: that list is about to run, and when it holds the
    daily exchange it sets the watch's time itself.
    """
    minute = when.hour * 60 + when.minute
    for instance in configuration.get('instances') or []:
        own = _watch_policies(instance)
        for policy in instance.get('schedulePolicies') or []:
            if any(policy is item for item in own) or not policy.get('enabled'):
                continue
            for text in policy.get('times') or []:
                try:
                    other = _minutes(text)
                except (ValueError, AttributeError):
                    continue
                gap = (other - minute) % 1440            # minutes from `when` to that time
                if gap <= AVOID_BEFORE_MINUTES or 1440 - gap <= AVOID_AFTER_MINUTES:
                    return when + timedelta(minutes=(gap if gap <= AVOID_BEFORE_MINUTES else gap - 1440)
                                            + AVOID_PUSH_MINUTES)
    return when


def reschedule(application_root, when, *, opener=urllib.request.urlopen):
    """Move the watch's schedule policies to the local time `when`; returns a summary.

    Only policies the player named for the watch are touched, and only their time: a
    policy that is switched off stays off. Nothing is created.
    """
    found = client(application_root, opener=opener)
    if found is None:
        return dict(moved=0, reason='client_not_reachable')
    base, configuration = found
    when = clear_of_other_lists(when, configuration)
    text = when.strftime('%H:%M')
    moved = []
    for instance in configuration.get('instances') or []:
        for policy in _watch_policies(instance):
            if policy.get('times') != [text]:
                policy['times'] = [text]
            moved.append(dict(instance=instance.get('id'), policy=policy.get('name'), enabled=bool(policy.get('enabled'))))
    if not moved:
        return dict(moved=0, reason='no_schedule_policy_named_for_the_watch', time=text)
    try:
        _call(base + '/config', 'PUT', configuration, opener=opener)
    except (OSError, ValueError, urllib.error.URLError) as error:
        return dict(moved=0, reason='client_refused_the_change', error=str(error)[:160], time=text)
    return dict(moved=len(moved), time=text, policies=moved, reason='watch_time_moved')


def other_list_running(application_root, *, opener=urllib.request.urlopen):
    """Whether an instance other than the watch's own is running its list; None when unknown."""
    found = client(application_root, opener=opener)
    if found is None:
        return None
    base, configuration = found
    own = {instance.get('id') for instance in configuration.get('instances') or [] if _watch_policies(instance)}
    try:
        state = _call(base + '/maa/state', opener=opener)
    except (OSError, ValueError, urllib.error.URLError):
        return None
    instances = state.get('instances') if isinstance(state, dict) else None
    if not isinstance(instances, dict):
        return None
    return any(bool(value.get('is_running')) for key, value in instances.items()
               if key not in own and isinstance(value, dict))


# -- what is in front ----------------------------------------------------------------
def home_package(adb, serial, *, run=subprocess.run):
    """The package of the launcher (the HOME activity), or None."""
    try:
        # Without the action the emulator answers "No activity found" (live 2026-12-03,
        # MuMu, Android 15); with it: "app.lawnchair/.LawnchairLauncher".
        result = run([str(adb), '-s', serial, 'shell', 'cmd', 'package', 'resolve-activity', '--brief',
                      '-a', 'android.intent.action.MAIN', '-c', 'android.intent.category.HOME'],
                     capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=8, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    lines = [line.strip() for line in result.stdout.splitlines() if '/' in line]
    return lines[-1].split('/')[0] if lines else None


def decide(foreground, home, busy):
    """What this visit may do: ``'defer_list' | 'defer_app' | 'defer_unknown' | 'game_open' | 'start_game'``."""
    if busy:
        return 'defer_list'
    if not foreground:
        return 'defer_unknown'
    if PACKAGE + '/' in foreground:
        return 'game_open'
    if home and home + '/' in foreground:
        return 'start_game'
    return 'defer_app' if home else 'defer_unknown'


def after_reading(application_root, config, result, now, source, *, opener=urllib.request.urlopen):
    """Book what an exchange read and move the watch; returns the summary, or None without a reading.

    Called after the watch's own exchange and after the daily list's: whichever read the
    bar last decides when the watch comes back.
    """
    limit = result.get('limit')
    have = result.get('after') if result.get('after') is not None else result.get('before')
    if type(limit) is not int or type(have) is not int or not 0 <= have <= limit:
        return None
    when = next_time(have, limit, now)
    summary = reschedule(application_root, when.astimezone(), opener=opener)
    remember(config, have, limit, now, source, next_at=when)
    return dict(summary, have=have, limit=limit, target=target(limit), minutes=minutes_until(have, limit))


def run(application_root, config, directory, controller, observer, device, journal, *, now, exchange, open_game,
        close_game, close_emulator=None, restart=None, rebind=None, foreground=None, home=None,
        opener=urllib.request.urlopen):
    """One visit of the watch. `exchange`, `open_game`, `close_game` are the tasks' own functions."""
    info = controller.info
    busy = other_list_running(application_root, opener=opener)
    try:
        front = foreground(info['adb_path'], info['adb_serial']) if foreground else None
    except MISSED_LOOK:
        front = None        # adb did not answer: not told apart from "nothing in front"
    launcher = home(info['adb_path'], info['adb_serial']) if home else None
    choice = decide(front, launcher, busy)
    journal.record('stamina_watch_decided', choice=choice, other_list_running=busy, launcher=launcher,
                   game_in_front=bool(front and PACKAGE + '/' in front), input_sent=False)
    base = dict(task=TASK, input_sent=False, clicks_sent=0, verified_clear=False, choice=choice)
    if choice.startswith('defer'):
        when = now + timedelta(minutes=RETRY_MINUTES)
        moved = reschedule(application_root, when.astimezone(), opener=opener)
        reason = dict(defer_list=DEFER_LIST, defer_app=DEFER_APP, defer_unknown=DEFER_UNKNOWN)[choice]
        journal.record('stamina_watch_deferred', reason=reason, schedule=moved, input_sent=False)
        return dict(base, passed=True, reason=reason, schedule=moved)
    started = False
    if choice == 'start_game':
        try:
            opened = open_game(controller, config, journal)
        except START_ERRORS as error:
            # The watch lives on its next time: a start that raised is rescheduled like one
            # that did not bring the game to the front.
            opened = refused(error)
        if not opened.get('passed'):
            journal.record('stamina_watch_start_failed', **{k: opened.get(k) for k in ('reason', 'front', 'error')})
            moved = reschedule(application_root, (now + timedelta(minutes=RETRY_MINUTES)).astimezone(), opener=opener)
            return dict(base, passed=False, reason=opened.get('reason') or 'game_did_not_start', input_sent=True,
                        schedule=moved)
        started = True
    if rebind is not None:
        # The pair is made anew after everything above has asked the framework for its
        # controller. Live 2026-12-03 04:06 (pi-20261203-040604): with the pair made at
        # the start of the task, the first press of the exchange (the title screen's
        # "TOUCH TO START") raised "access violation", with no restart in between; the
        # daily exchange, which asks for nothing in between, has never done that.
        observer, device = rebind()
    result = exchange(config, directory, observer, device, journal, now=now, restart=restart, rebind=rebind)
    moved = after_reading(application_root, config, result, now, TASK, opener=opener)
    if moved is None:
        moved = reschedule(application_root, (now + timedelta(minutes=RETRY_MINUTES)).astimezone(), opener=opener)
    closed = None
    if started:
        # The visit started the game, so the visit ends it; a game that was open already
        # is somebody's and stays as it is.
        closed = _closed(lambda: close_game(controller, journal))
        if close_emulator is not None:
            closed = '%s, %s' % (closed, _closed(close_emulator))
    journal.record('stamina_watch_finished', exchange=result.get('reason'), schedule=moved, closed=closed,
                   input_sent=bool(result.get('input_sent')) or started)
    return dict(result, task=TASK, exchange=result.get('reason'), schedule=moved, started_game=started, closed=closed,
                choice=choice, input_sent=bool(result.get('input_sent')) or started)


def _closed(close):
    """How a close ended, in one word; the exchange before it stands even when it raised."""
    try:
        return close().get('reason')
    except START_ERRORS as error:
        return 'not_closed:%s' % type(error).__name__


def next_visit(schedule, language='zh'):
    """When the watch comes back, as a sentence; '' when no schedule was asked."""
    side = 0 if language == 'zh' else 1
    if not schedule:
        return ''
    if schedule.get('moved'):
        return ('下次看守时间已设为 %s。', 'The next visit is set to %s.')[side] % schedule['time']
    if schedule.get('reason') == 'no_schedule_policy_named_for_the_watch':
        return ('没有找到名字里带「体力」的定时策略，下次时间没有设置。',
                'No schedule with "stamina" in its name was found, so no next visit is set.')[side]
    return ('没能改到客户端的定时（%s）。', "The client's schedule could not be changed (%s).")[side] % schedule.get('reason')


def _say_en(result):
    """`say` for a client that is not set to Chinese."""
    from . import daily_tasks
    reason = result.get('reason')
    when = (' ' + next_visit(result.get('schedule'), 'en')).rstrip()
    left = {DEFER_LIST: 'Another task list is running, so the game was left alone.',
            DEFER_APP: 'Another app is in front on the emulator, so it was left alone.',
            DEFER_UNKNOWN: 'It could not be read what is in front on the emulator, so it was left alone.'}
    if reason in left:
        return left[reason] + when
    closed = ' The game this visit opened is closed again.' if result.get('started_game') else ''
    return daily_tasks.say(dict(result, reason=result.get('exchange') or reason), 'en') + closed + when


def say(result, language='zh'):
    """One line for the task log."""
    reason = result.get('reason')
    if language != 'zh':
        return _say_en(result)
    when = next_visit(result.get('schedule'))
    when = '；' + when if when else ''
    if reason == DEFER_LIST:
        return '体力看守：另一份任务清单正在运行，这次不碰游戏' + when
    if reason == DEFER_APP:
        return '体力看守：模拟器前台是别的应用，这次不碰' + when
    if reason == DEFER_UNKNOWN:
        return '体力看守：读不出模拟器前台是什么，这次不碰' + when
    from . import daily_tasks
    from ..report import event_log
    line = (event_log.explain(reason) if reason in NOT_STARTED
            else daily_tasks.say(dict(result, reason=result.get('exchange') or reason))).rstrip('。')
    tail = '；本次由看守打开的游戏已关闭' if result.get('started_game') else ''
    return '体力看守：' + line + tail + (when or '。')
