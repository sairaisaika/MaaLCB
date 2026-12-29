"""The Mirror Dungeon loop, lifted out of ``tools/probes/window_step.py``.

This module exists so that two frontends can drive *the same* loop:

* ``tools/probes/window_step.py`` builds a Maa ADB controller itself and walks one live
  window, exactly as before -- its CLI surface, stdout lines, journal events,
  evidence frames and ledger events are unchanged. Its ``main()`` is now thin:
  it parses the flags, builds the controller, and hands the loop to
  :class:`MirrorRunner`;
* a Maa agent custom action can hand in the controller of the task it is already
  running (``context.tasker.controller``) and drive the same loop without
  building a second controller, without a second ADB device, and without a second
  copy of the plan/guard/DEFEAT/claim logic.

The loop itself is one observe -> plan -> act iteration:

* :meth:`MirrorRunner.step` reads one page through the injected observer, builds
  the same observation record the window has always written into
  ``build/window-debug``, resolves the scene, asks :func:`maalimbus.mirror.window.plan_step`
  for the single input it may send (the ``FORBIDDEN_CONTROLS`` refusal, the loop
  guard, ``unknown_rounds``, ``unreadable_rounds``, ``read_retries``, ``map_tries``,
  ``claim_tries``, ``defeat_tries`` and the retry-reading logic all live on that path),
  sends it through the injected
  :class:`Device`, and records the same events;
* :meth:`MirrorRunner.run` reproduces the outer loop: the step cap, the interval
  sleep, the same stop conditions, the same receipt/ledger side effects through
  :mod:`maalimbus.mirror.run_wiring`, and the same final summary the CLI prints.

Nothing here talks to ADB or to Maa by itself: a page comes from an *observer*
and an input goes to a *device*. That is what makes the loop offline-testable --
:class:`FrameObserver` replays an archived frame into a :class:`FakeDevice`, so a
test drives real archived evidence with no device at all.
"""
from __future__ import annotations

from types import SimpleNamespace
import argparse
import json
import os
import threading
import time
from pathlib import Path

from ..report.player_log import step_line
from ..screen import pages as page_vocabulary
from ..gifts.gift_plan import load as load_gift_plan
from ..mirror_map.map_progress import MapProgress
from .run_wiring import earned_its_payout
from ..device import click_trace
from .window import WAIT_PAGES

#: repository root: the loop resolves the pipeline, the anchors and the templates
#: relative to it, never relative to the caller's cwd (a Maa agent's cwd is not
#: the repository).
from ..common.runtime_paths import ROOT
from .loop_settings import REGISTRY, Settings, _defaults, settings  # noqa: F401
from .loop_limits import (
    BATTLE_INTERVAL, DEEP_STEP_SECONDS, LANDED_INTERVAL, MIN_STEP_SECONDS, READ_LEAD,
    SETTLE_READ_SECONDS,
    wait_decision)
from .game_input import (
    INPUT_DISPATCH_UNCERTAIN, InputDispatchUncertain, ObservationCallbackFailed, RECOVERED_READ_SECONDS,
    RECOVERED_READ_WINDOW, ReadNeverReturned, RouteLost, bounded_read)
from .frames import latest_frame
from .observer import MaaObserver, _params, controls_by_id, observe
from .run_records import _build_id, _completed_runs
from .steps.page import PageSteps
from .steps.map import MapSteps
from .steps.team import TeamSteps
from .steps.shop import ShopSteps
from .steps.gifts import GiftSteps
from .steps.entry import EntrySteps
from .steps.pages import OtherPages
from .steps.act import ActSteps
from .steps.recover import RecoverSteps
from .steps.watch import LoopWatches
# Names other modules, tools and tests read as ``runner.<name>``.
from ..common.jobs import bounded_limit, call_with_a_deadline, wait_task  # noqa: F401
from ..mirror_map import map_vision  # noqa: F401
from ..team.team_vision import CARD_COUNT  # noqa: F401
from .grace_vision import available_starlight  # noqa: F401
from .run_wiring import reconcile  # noqa: F401
from .window import TURN_REREADS, plan_step  # noqa: F401
from .loop_settings import AUTHORIZATION, PIPELINE_DIR, authorized, granted_nonce, prepare  # noqa: F401
from .loop_limits import (  # noqa: F401
    BATTLE_UNREADABLE, BINDING_GONE_AFTER_A_TORN_TASK, BOARD_EXTENSIONS, DEPLOYMENT_PENDING_WAITS,
    FIXED_CONTROL_PAGES, FIXED_LAYOUT_PAGES, HARD_SWITCH_ATTEMPTS, LOOP_GUARD_ABSOLUTE, MAP_ESCAPE_REFUSALS,
    MAP_HEADER_UNIDENTIFIED, MAP_PARTY_CACHE_SECONDS, MAP_PROGRESS_CONTROL, MISMATCH_REREADS,
    PEEK_WAIT_SECONDS, PENDING_TRANSACTION_UNREADABLE, RECOVERY_LADDER, RECOVERY_SECONDS, REUSE_LIMIT,
    SHOP_LEAVE_TRIES, STILL_FRAME_REASON, SUBMIT_TRANSITION_UNREADABLE, WAIT_LIMIT, _is_transition_blocker,
    battle_progress, looks_like_transition, map_escape_wanted, map_refusal_streak, map_stop_reason,
    stall_watchdog, submit_was_ignored, transition_pause)
from .game_input import (  # noqa: F401
    ABANDONED_INPUT, ActionNeverReturned, ActionNodeFailed, EMPTY_BINDINGS, FakeDevice, LocalDevice,
    MaaDevice, ONE_ACTION_SECONDS, ONE_READ_SECONDS, PIPELINE_INPUT_NODES, PIPELINE_INPUT_WINDOW,
    RE_SETTLE_LIMIT_S, ROUTE_LOST, _TARGET_LONG_SIDE, binding_is_empty, bounded_action, local_device,
    point_override)
from .frames import _JournalTail, events, frame_file, frame_for, journal_appended  # noqa: F401
from .observer import FrameObserver, run_node  # noqa: F401
from .map_nodes import (  # noqa: F401
    BOARD, CLICK_KINDS_WITHOUT_EVIDENCE, CLICK_KIND_ORDER, _far_apart, _kind_rank, _on_axis, blind_map_boxes,
    box_key, candidates_of, guess_candidates, header_chrome, inside_chrome, next_untried,
    node_badge_template, node_sized_boxes, one_step_from, order_candidates, party_anchor_gap,
    party_anchor_source, party_in_board, party_on_a_node, party_point, party_probe, pending_target,
    rank_by_distance, train_distance_bounds, train_distance_ok)
from .page_facts import (  # noqa: F401
    STEP_PRIORITY, _header_was_read, pre_battle_identity_evidence, shop_state, step_preference, team_state,
    team_verdict)
from .node_flow import run_flow  # noqa: F401
from .map_view import MAP_ZOOM_OUT, RECOVERY_DRAG, RECOVERY_PAN, centre_plan, normalise_view, pinch_out  # noqa: F401
from .run_records import record_ledger_event  # noqa: F401
from .one_shot import _settle, observed_page, one_shot_click, one_shot_swipe  # noqa: F401


class MirrorRunner(PageSteps, MapSteps, TeamSteps, ShopSteps, GiftSteps, EntrySteps, OtherPages,
                   ActSteps, RecoverSteps, LoopWatches):
    """One bounded window: walk the live dungeon loop and record every page it meets.

    The runner owns the *decisions*; it owns neither the screen nor the input. A
    page arrives from ``observer`` (a live Maa recognition or a replayed archived
    frame) and every input leaves through ``device`` (a Maa controller or an
    in-memory stand-in), which is what lets the same loop run live, run inside an
    agent custom action, and run in a test with no device at all.
    """

    # The framework's own OCR entry, handed in by the agent after construction: the
    # deployment counter needs it to read the enlarged panel (D25).
    run_recognition_direct = None
    # What a loop that broke earlier in the same task left open (session_resume.carry),
    # handed in by the agent when it builds the next one.
    carried = None

    def __init__(self, device, *, settings, locale='en', registry=None, store=None,
                 directory=None, journal=None, flow=None, log=None, observer=None,
                 roots=None, run_id=None, result=None, startup_deadline=None):
        self.device = device
        self.settings = settings if isinstance(settings, Settings) else Settings(settings)
        self.locale = locale
        self._locale = None
        self.registry = registry if registry is not None else _load_registry()
        self.store = store
        self.run_id = run_id
        self.startup_deadline = startup_deadline
        # The verified-run total this window starts from: a saved number of runs is this
        # launch's own instruction, so only the delta since here may satisfy it -- the
        # ledger's all-time count is not a progress bar for the current launch.
        self.run_baseline = None if store is None else _completed_runs(store)
        self.directory = Path(directory) if directory is not None else Path(os.getcwd())
        self.directory.mkdir(parents=True, exist_ok=True)
        self.journal = journal
        if self.store is not None and (self.store.path.parent/'user-mirror-starlight.json').is_file():
            from .mirror_starlight import resolve
            star=resolve(self.store.path.parent,self.store.team_slot)
            if star is not None:
                self.settings=Settings({**self.settings.as_dict(),**{k:star[k] for k in ('graces','grace_budget','grace_auto','grace_levels','grace_stock')}})
                if journal is not None:journal.record('mirror_star_rule_resolved',**star,enhance=False,conversion=False)
        self.flow = flow
        self.log = log
        self.roots = roots if roots is not None else _roots()
        self.controls = controls_by_id(self.registry)
        self.observer = (observer if observer is not None
                         else MaaObserver(self, self.directory))
        if getattr(self.observer, 'directory', None) is None:
            self.observer.directory = self.directory
        self.deadline = None
        self.last_event = None
        # A caller that already owns a result dict (the CLI does) hands it in: the
        # summary then fills that same dict, so the file it writes keeps the caller's
        # own key order and any extra evidence keys it had put there.
        self.result = result if result is not None else {}
        self.artifacts = {'steps': [], 'flow_steps': [], 'clicks_sent': 0,
                          'verified_clear': False, 'flow': None}
        if result is not None:
            self.artifacts['steps'] = result.setdefault('steps', [])
            self.artifacts['clicks_sent'] = int(result.get('clicks_sent') or 0)
        self.state = _fresh_state(self.settings, self.store)
        from .grace_transaction import GraceTransaction
        self.grace_transaction = (GraceTransaction(self.store.path.parent/'user-grace-transaction.json')
                                  if self.store is not None else None)
        if self.grace_transaction is not None:
            # A launch reads the balance it can see.  The number a dead session recorded is
            # history, not a promise; without this every STAR frame of a revived run is
            # refused as "balance changed outside verified purchases".  A pending purchase
            # keeps its number, and the reset is recorded rather than silent.
            self.grace_transaction.reset_baseline('the_session_resumed')
        from ..gifts.initial_transaction import InitialTransaction
        self.initial_transaction=(InitialTransaction(self.store.path.parent/'user-initial-transaction.json')
                                  if self.store is not None else None)
        from ..team.deployment_transaction import DeploymentTransaction
        self.deployment_transaction=(DeploymentTransaction(self.store.path.parent/'user-deployment-transaction.json')
                                     if self.store is not None else None)
        from .theme_transaction import ThemeTransaction
        self.theme_transaction=(ThemeTransaction(self.store.path.parent/'user-theme-transaction.json')
                                if self.store is not None else None)
        from ..gifts.floor_gift_transaction import FloorGiftTransaction
        self.floor_gift_transaction=(FloorGiftTransaction(self.store.path.parent/'user-floor-gift-transaction.json')
                                     if self.store is not None else None)
        self.floor_gift_catalog=None
        from ..shop.shop_transaction import ShopTransaction
        self.shop_transaction=(ShopTransaction(self.store.path.parent/f'user-shop-{self.run_id}.json')
                               if self.store is not None and self.run_id else None)
        from ..screen.unknown_exploration import Exploration
        self.exploration=(Exploration(self.store.path.parent/f'user-exploration-{self.run_id}.json',
            self.store.path.parent.parent/'build/learning-review/transitions',self.run_id)
            if self.store is not None and self.run_id else None)

    # -- small services the observer/flow may use --------------------------
    @property
    def tasker(self):
        return getattr(self.device, 'tasker', None)

    @property
    def controller(self):
        return getattr(self.device, 'controller', None)

    def configure(self, *, deadline=None, settings=None, flow=None, run_id=None,
                  store=None):
        """Set the per-run values (deadline, settings, flow names) before ``run``."""
        if deadline is not None:
            self.deadline = deadline
        if settings is not None:
            self.settings = settings if isinstance(settings, Settings) else Settings(settings)
            self.state = _fresh_state(self.settings, self.store)
        if flow is not None:
            self.flow = flow
            self.artifacts['flow'] = ','.join(flow) if not isinstance(flow, str) else flow
        if run_id is not None:
            self.run_id = run_id
        if store is not None:
            self.store = store
            if self.run_baseline is None:
                self.run_baseline = _completed_runs(store)

    def _verified_runs(self):
        """How many complete runs this window has seen settle since it started."""
        if self.store is None or self.run_baseline is None:
            return None
        return _completed_runs(self.store) - self.run_baseline


    def _run_is_open(self):
        """Whether the run named by `run_id` is still the ledger's open run, for the task log.

        After a payout the scope stays on the paid run until the next entry; its packs still
        say floor 5, and every step on the way home and into the next run was logged as
        "第 5 层第 n 步" (live pi-20261210-080756, steps 2-17).
        """
        if getattr(self, 'store', None) is None:
            return True
        active = (self.store.data or {}).get('active') or {}
        return active.get('id') == getattr(self, 'run_id', None)

    def _run_count_reached(self):
        """The player's own number of complete runs, once this window delivered it.

        ``completed_runs`` advances only on ``entry_returned``, which the ledger refuses
        before five verified floors, a final victory and a claimed reward
        (``storage.py259-289``), so an abandoned, expired or given-up run never counts.
        The number is this launch's instruction, not a module budget: a following run
        still pays from its own scope, and a run that cannot start keeps its cleared,
        unclaimed state instead of borrowing an older authorisation.
        """
        target = int(self.settings.run_count or 0)
        seen = self._verified_runs()
        if target <= 0 or seen is None or seen < target:
            return None
        return dict(target=target, completed=seen)


    def note(self, name, **fields):
        """Journal one event, when a journal is attached."""
        self.last_event = name
        # Inert bookkeeping: how many events this run has written, so a click can
        # ask whether anything happened after it without scanning the journal.
        self._note_count = getattr(self, '_note_count', 0) + 1
        # Progress has its own clock. A loop can keep taking frames while writing
        # nothing -- live run packaged-mirror-20261022-033911 sat from 07:41:23 with
        # a healthy frame heartbeat and no further event -- and the frame watchdog
        # cannot see that, because frames kept arriving.
        self.artifacts['event_heartbeat'] = time.monotonic()
        if fields.get('page'):
            self._last_page = fields['page']
        # `note` is reachable from a runner built by `__new__` (fixtures, probes) and from
        # a runner whose `__init__` has not finished, so the journal is read defensively:
        # the event is the diagnostic, and losing it must never be the failure.
        journal = getattr(self, 'journal', None)
        if journal is not None:
            journal.record(name, **fields)
        from ..report.decision_log import lines as decision_lines,signature as decision_signature
        rendered=decision_lines(name,fields)
        if rendered:
            key=decision_signature(name,fields)
            seen=getattr(self,'_logged_decisions',set())
            if key not in seen:
                seen.add(key);self._logged_decisions=seen
                self.artifacts.setdefault('decisions',[]).append(dict(event=name,lines=rendered))
                for line in rendered:
                    step_line(journal,line)
        labels={'MAP':'地图','NODE_PANEL':'节点进入','PRE_BATTLE_TEAM':'核对保存编队',
                'BATTLE_HUD':'战斗','BATTLE_PLANNING':'战斗配卡','SHOP':'商店',
                'SHOP_PURCHASE':'商店购买确认','GIFT_PICK':'选择藏品','GIFT_GET':'藏品到账',
                'THEME_PACKS':'选择下一层','RUN_CLAIM':'通关结果'}
        message=None
        if name=='window_intent' and fields.get('page')!=getattr(self,'_ui_phase',None):
            self._ui_phase=fields.get('page')
            message='当前阶段：'+labels.get(self._ui_phase,str(self._ui_phase))
        elif name=='window_map_retry':
            message='地图候选未打开节点，尝试另一候选；次数='+str(fields.get('attempt'))
        elif name=='unknown_reread_recovered':
            message=f"画面初读未识别，重新截图识别为 {fields.get('now')}；帧={fields.get('frame')}"
        elif name=='unknown_exploration_intent':
            message='有界探索：'+str((fields.get('candidate') or {}).get('kind'))
        elif name=='shop_receipt_verified':
            message='商店交易已核对金币与完整货架后继：'+str(fields.get('kind'))
        elif name=='theme_successor_read_retry' and fields.get('attempt') in (1,3,6):
            message='等待主题切换的地图后继；只重新观察，不重拖主题，次数='+str(fields.get('attempt'))
        elif name=='shop_purchase_learning_samples':
            message='购买学习样本已记录：'+str(fields.get('samples'))
            if 'automatic_labels_ready' in fields:
                message+=('；自动事实标签就绪='+str(fields['automatic_labels_ready'])+
                    '；人工标签保留='+str(fields.get('manual_labels_preserved')))
            message+='；模型是否参与排序见商店评分记录'
        # The pre-battle identity report is a measurement for the developer study and
        # steers nothing; it stays in the event file and is not printed (the player,
        # 2026-12-11: a line every pick that said nothing they could act on).
        if message:
            step_line(journal,message.rstrip('。')+'。')

    def locale_dictionary(self):
        """The label patterns of this run's language, loaded once.

        The planner's fresh bindings (a modal's own close control, the layer under an
        overlay) need the same locale patterns the recognizer classifies with, so the
        file is read here instead of hardcoding English labels into the loop.
        """
        if self._locale is None:
            path = ROOT / f'assets/resource/{self.locale}/locale.json'
            self._locale = json.loads(path.read_text(encoding='utf-8'))
        return self._locale

    def input_helper_line(self):
        """This installation's input-helper posture, for a swallowed-click note."""
        from ..device import input_helpers
        return input_helpers.line(input_helpers.report(ROOT))


    def _frame_and_record(self):
        image, name = latest_frame(self.directory)
        if image is None:
            return (None, {})
        record = {'frame': name, 'size': [image.shape[1], image.shape[0]]}
        return (image, record)

    def _observe(self, deadline=None, *, phase='observe', battle_hint=None):
        """One page, from the injected observer, with the journal details attached.

        The frame that comes back is the stall watch's heartbeat: a loop that cannot
        produce a frame is exactly the loop the watch exists for.

        Every read is also bounded by ``ONE_READ_SECONDS``, not only by the run's own
        deadline.  The run budget used to be advisory for native calls: it was checked
        between steps and never inside one, so a single wedged screenshot could spend
        the rest of the budget and leave the watchdog to end a run nobody could explain
        (five runs on 2026-10-23 15:33-16:32 sat 380 s in the settle read after a
        ``RESUME_DIALOG`` click and wrote nothing).  A read that overruns now fails as
        a read, inside the step, and the loop ends with the failure's own name.
        """
        now = time.monotonic()
        self.artifacts['heartbeat'] = now
        run_deadline = self.deadline if deadline is None else deadline
        recovered = float((getattr(self, 'state', None) or {}).get('recovered_at') or 0.0)
        tight = recovered and 0.0 <= now - recovered < RECOVERED_READ_WINDOW
        # One formula for the ceiling: the caller's tighter window wins, and a read may
        # never outlive the run.  `bounded_read` is the same door `MaaObserver` clamps at,
        # so this call is the runner's *report* about the read, not its only bound.
        deadline = (bounded_read(run_deadline, limit=RECOVERED_READ_SECONDS)
                   if tight else bounded_read(run_deadline))
        # The watchdog thread reads this while the call is in flight; the journal
        # cannot say afterwards which call the silence belonged to.
        reading = {'phase': phase, 'since': now, 'page': self.state.get('page'),
                   'limit_seconds': round(deadline - now, 1)}
        self.artifacts['reading'] = reading
        if battle_hint is None:
            battle_hint = str((self.state or {}).get('last_named_page') or '').startswith('BATTLE')
        try:
            if battle_hint and 'battle_hint' in _params(observe):
                record=observe(self.observer, deadline, battle_hint=True)
            else:
                record=observe(self.observer, deadline)
            if record.get('size'):
                self.controls=controls_by_id(self.registry,record['size'])
                self.artifacts['capture_size']=tuple(record['size'])
            if record.get('frame_ref') and record.get('scene'):
                from ..screen.anchors import describe_page
                self.artifacts['last_page_observation'] = describe_page(
                    self.registry, record, self.locale_dictionary())
                self._page_checkpoint(record)
                if self.journal is not None:
                    self.journal.record('step_observation', phase=phase, scene=record['scene'],
                                        frame=record['frame'], image_sha256=record.get('image_sha256'),
                                        native_task_id=record.get('native_task_id'),
                                        elapsed_ms=round((time.monotonic() - now)*1000), input_sent=False)
            return record
        finally:
            reading['lasted_seconds'] = round(time.monotonic() - now, 1)


    def _unreadable_frame(self, before_sha=None):
        """The frame the loop stands in for when a read did not come back (D59).

        A failed read and an unnameable frame are the same observation from the loop's
        side, and ``UNKNOWN`` already has a page, a budget (``unknown_rounds``) and a
        recovery.  Constructing that record here keeps a failed read from unwinding a
        step whose input had already been sent.
        """
        return {'scene': 'UNKNOWN', 'image_sha256': before_sha, 'size': None,
                'ocr': [], 'local_ocr': [], 'unreadable': True,
                'reason': ReadNeverReturned.reason}


    def step(self):
        """One observe -> plan -> act iteration; returns its record.

        The returned dict carries the page it read, the reason the plan gives, the
        target box it aimed at (or ``None``), whether input was sent, the journal
        event that decision produced, the stop reason when this step ended the
        window, whether the window is done, and the observation record itself --
        the same JSON the CLI writes into ``build/window-debug/<label>/frame-*.json``.
        """
        tick = SimpleNamespace()
        self.artifacts['execution_thread_id']=threading.get_ident()
        if getattr(self.device,'dispatch_uncertain',False):
            raise InputDispatchUncertain('Previous native input must be reconciled; no next plan')
        self.artifacts['last_step_sent'] = False
        tick.settings = self.settings
        tick.state = self.state
        tick.directory = self.directory
        tick.record = self._observe()
        startup=self._startup_handoff(tick.record)
        if startup is not None:return startup
        decided = self._step_name_page(tick)
        if decided is not None:
            return decided
        decided = self._step_read_map(tick)
        if decided is not None:
            return decided
        decided = self._step_settle_ledgers(tick)
        if decided is not None:
            return decided
        if not tick.settings.observe_only and tick.page in WAIT_PAGES:
            return self._step_wait(tick)
        decided = self._step_prepare(tick)
        if decided is not None:
            return decided
        if tick.page in ('SHOP', 'SHOP_PURCHASE'):
            decided = self._step_shop(tick)
            if decided is not None:
                return decided
        decided = self._step_gifts(tick)
        if decided is not None:
            return decided
        decided = self._step_bind(tick)
        if decided is not None:
            return decided
        decided = self._step_entry(tick)
        if decided is not None:
            return decided
        decided = self._step_choose(tick)
        if decided is not None:
            return decided
        decided = self._step_plan(tick)
        if decided is not None:
            return decided
        decided = self._step_book_intent(tick)
        if decided is not None:
            return decided
        decided = self._step_send(tick)
        if decided is not None:
            return decided
        self._step_remember_turn(tick)
        self._step_confirm(tick)
        decided = self._step_book_outcome(tick)
        if decided is not None:
            return decided
        self.artifacts['steps'].append(tick.entry)
        if tick.settings.stop_page and (tick.entry.get('page_after') or tick.page) == tick.settings.stop_page:
            # The caller asked to hand control back the moment this page shows, so
            # no further input is sent. An already-sent entry's independently
            # observed successor is settled before this intentional handoff.
            tick.entry['stopped'] = 'stop_page_reached'
            self.note('window_stop_page', page=tick.settings.stop_page, step=tick.entry.get('step'))
            return self._result(tick.page, tick.plan.get('target'), True, tick.entry['stopped'], done=True)
        if not tick.entry['passed']:
            return self._step_not_passed(tick)
        decided = self._step_progress(tick)
        if decided is not None:
            return decided
        return self._result(tick.page, tick.plan.get('target'), True, None)

    def run(self, *, steps=300, interval=6.0, round_limit=5, deadline=None):
        """Walk the loop and return the final summary the CLI prints.

        ``steps`` bounds the walk (the CLI passes its own ``--steps`` budget once a
        flow has run), ``interval`` is the pause between steps, and ``round_limit``
        caps how many steps a single ``run`` call takes: the runner never walks
        forever on its own, and a caller that wants more calls ``run`` again.

        The watches are retired in a ``finally`` because they are the one part of the
        loop that keeps running after it: ``stall_watchdog`` ends a *process*, and a
        process is not scoped to a run. Measured 2026-10-23 -- a run that had already
        returned left a progress watch that fired 5.7 s later and ended the whole test
        suite with ``exit 4`` and no summary.
        """
        previous_progress=getattr(self.journal,'capacity_progress',None)
        owns_progress=hasattr(self.journal,'capacity_progress')
        if owns_progress:self.journal.capacity_progress=self._storage_progress
        try:
            from ..evidence.native_image_archive import verified_reads
            with verified_reads(on_progress=self._storage_progress,on_activity=self._storage_activity):
                return self._walk(steps=steps, interval=interval,
                                  round_limit=round_limit, deadline=deadline)
        except Exception as error:  # noqa: BLE001 - record the stack before it leaves
            import traceback as _traceback
            self.note('loop_unhandled', kind=type(error).__name__,
                      stack=_traceback.format_exc().splitlines()[-8:])
            raise
        finally:
            if owns_progress:self.journal.capacity_progress=previous_progress
            end_step = getattr(self.journal, 'end_step', None)
            if end_step is not None:end_step()
            self._retire_watches()


    def _pause_between_steps(self, interval):
        """The pause before the next step, measured from the last input the loop sent.

        ``interval`` is a spacing between the loop's own actions, not a sleep owed to
        the clock: a settle loop that already spent 2.5 s watching an unchanged page
        has paid part of it. Measured on a live battle turn (evidence/runtime/
        packaged-mirror-20261024-044536) the step is 12.6 s of which ~2.5 s is the
        settle read after the click, and the loop then slept the whole interval again.
        A run that never sends an input pays the full pause, because it has nothing to
        space out.
        """
        at = self.artifacts.get('input_at')
        if at is None:
            # Nothing has been sent yet, so there is nothing to space out: the pause
            # exists to keep the loop from clicking a menu twice (D161).  Paying the
            # whole interval before the first input is what made a read-only step cost
            # 4 s -- 29 steps of a 190 s run were 116 s of pauses.
            return 0.0
        elapsed = max(0.0, time.monotonic() - float(at))
        if not self.artifacts.get('last_step_sent', True):
            elapsed = max(elapsed, SETTLE_READ_SECONDS)
        interval = float(interval)
        page = str((getattr(self, 'state', None) or {}).get('last_named_page') or '')
        if page.startswith('BATTLE'):
            interval = min(interval, BATTLE_INTERVAL)
        elif self._landed_on_another_page():
            interval = min(interval, LANDED_INTERVAL)
        left = interval - elapsed
        return left + READ_LEAD if left > 0 else 0.0


    def _say_step(self, walk):
        """Tell the player the page this step was on, and note a step that outlived its window."""
        if self.journal is not None:
            observation_only = (walk.result.get('waiting') is True
                                and not walk.result.get('input_sent')
                                and not walk.result.get('stopped') and not walk.result.get('done'))
            sample = walk.result.get('diagnostic_sample') if observation_only else None
            self.journal.record('step_finished', page=walk.result.get('page'),
                                dispatched=bool(walk.result.get('input_sent')), waiting=bool(walk.result.get('waiting')),
                                reason=walk.result.get('stopped') or walk.result.get('reason'),
                                capture_role='owner_diagnostic_poll' if sample else None,
                                capture_owner=sample[0] if sample else None,
                                elapsed_ms=round(walk.blocked*1000))
            finish_sample = getattr(self.journal, 'finish_diagnostic_sample', None)
            if finish_sample is not None:
                finish_sample(sample)
        # The every-step view names every page the loop recognised, not only the
        # pages an input was sent on.
        from ..screen.page_names import step_line as page_line
        from ..screen.page_hints import for_step as page_hint
        memory = self.__dict__.setdefault('_narration', {})
        memory['seen'] = memory.get('seen', 0) + 1
        themes = getattr(self, 'theme_transaction', None)
        try:
            # What an unnamed frame shows, for the log only (page_hints).
            declared = walk.result.get('diagnostic_sample') or ()
            shown = page_hint(walk.result.get('page'), walk.result.get('observation'),
                              battle=bool(walk.result.get('battle')) or declared[:1] == ('battle_animation',),
                              directory=getattr(self, 'directory', None))
        except (ValueError, TypeError, KeyError):
            shown = None
        narration = page_line(memory, memory['seen'], walk.result.get('page'),
                              input_sent=bool(walk.result.get('input_sent')),
                              waiting=bool(walk.result.get('waiting')),
                              stopped=walk.result.get('stopped'), hint=shown,
                              floor=themes.current_floor(getattr(self, 'run_id', None))
                              if themes is not None and self._run_is_open() else None)
        if narration:
            step_line(getattr(self, 'journal', None), narration)
        if walk.blocked > DEEP_STEP_SECONDS:
            # Names the block the budget cannot interrupt: next time this fires,
            # the number is the evidence for which Maa node to bound.
            self.note('step_outlived_its_window', seconds=round(walk.blocked, 1),
                      page=self.state.get('page') or getattr(self, '_last_page', None))

    def _arm_resume(self):
        """Settle on the first pages what the session before this one left open."""
        if not getattr(self, '_session_resume_armed', False):
            # Once per runner: what the previous session of this run left open is
            # settled on the first pages of this one (session_resume).
            self._session_resume_armed = True
            if not self.settings.observe_only and getattr(self, 'directory', None) is not None:
                from .session_resume import arm as arm_session_resume
                armed = arm_session_resume(self)
                if armed is not None:
                    self.state['session_resume'] = armed
                    self.note('session_resume_armed', previous_page=armed['previous_page'],
                              battle_may_be_owed=armed['battle_may_be_owed'], input_sent=False)

    def _beat(self):
        """Write the heartbeat before a step, so a silent death names the step it died in."""
        # A heartbeat before each step: the process can die natively inside a step
        # and write nothing, so 22 of 107 retained runs end on their last business
        # event with no cause (`tools/reports/audit_runs.py`).  This line makes the last
        # thing the run started the thing the log reports.
        # Observe only: what the last click left behind.  Nothing stops on this
        # yet; the field exists so a live run can show whether it ever fires.
        _clicked = getattr(self, '_clicked_at', None)
        _verdict = click_trace.classify(
            seconds_since_click=(time.monotonic() - _clicked) if _clicked is not None else None,
            heartbeat_seen=(_clicked is not None
                            and self._note_count > getattr(self, '_notes_at_click', 0)),
            page=self.state.get('page') or getattr(self, '_last_page', None))
        begin_step = getattr(self.journal, 'begin_step', None)
        if begin_step is not None:begin_step()
        self.note('loop_heartbeat', step=self.state['step'],
                  phase='step_start',
                  page=self.state.get('page') or getattr(self, '_last_page', None),
                  build=_build_id(), trace_verdict=_verdict['kind'])

    def _walk(self, *, steps=300, interval=6.0, round_limit=5, deadline=None):
        """The loop itself; `run` owns the watches, this owns the walking."""
        walk = SimpleNamespace()
        settings = self.settings
        if deadline is not None:
            self.deadline = deadline
        self._retire_foreign_pending()
        self._arm_resume()
        # Explicit task settings bind a new reward budget. Resuming the loop
        # must not turn a historical cap into authorization for another scope.
        self._start_stall_watch()
        goal = max(0, int(steps))
        if goal == 0 and not settings.observe_only:
            goal = max(0, int(settings.steps))
        walked = 0
        while self.state['step'] < goal and walked < max(0, int(round_limit)):
            # The budget is a contract with the caller, not a hint: a step can block for
            # minutes inside the recogniser (live 420 s budget kept running to 610 s with
            # one 423.8 s gap between a click and the next event), so check here as well
            # as inside the step.
            if self.deadline is not None:
                remaining = self.deadline - time.monotonic()
                if remaining <= 0.0:
                    self._end_session('loop_deadline_exceeded',
                                      overshoot_s=round(-remaining, 1))
                    break
                if remaining < MIN_STEP_SECONDS:
                    self._end_session('the_budget_could_not_pay_for_another_step',
                                      remaining_s=round(remaining, 1))
                    break
            # D165: a budget too short to pay for a whole step is an ending of its
            # own, not a harness kill.  A step can hold a battle for minutes, so
            # starting one with a tail shorter than MIN_STEP_SECONDS leaves the loop
            # unable to write its own stop -- which is exactly what a frozen screen
            # looks like from the operator's side (live 2026-10-24 21:47, killed at 310 s
            # while the game sat on floor 6).
            if self.state.get('session_ended'):
                self.note('mirror_loop_stopped',
                          reason='the_pipeline_node_failed_before_the_next_input',
                          stop_path='pipeline_error',   # D50: the ending names its writer
                          steps=self.state['step'], clicks=self.artifacts['clicks_sent'])
                break
            self._beat()
            started_step = time.monotonic()
            try:
                walk.result = self.step()
                self.state['read_failures'] = 0
                walk.blocked = time.monotonic() - started_step
                self._say_step(walk)
            except (ObservationCallbackFailed, ReadNeverReturned, InputDispatchUncertain, RouteLost,
                    RuntimeError, OSError) as error:
                if self._step_raised(error):
                    break
                continue
            # A step that only waits is a real iteration and must be counted: a live
            # run once waited 421 s on RESUME_DIALOG while writing nothing, so the
            # progress watchdog, not the loop, was the only thing that noticed.
            if walk.result.get('waiting'):
                self._waited = getattr(self, '_waited', 0)
                if not walk.result.get('battle') and not page_vocabulary.is_loading(walk.result.get('page')):
                    if not walk.result.get('startup'):
                        self._waited += 1
                decision = wait_decision(self._waited)
                if decision['note']:
                    self.note('loop_waited', page=walk.result.get('page'),
                              waited=self._waited, reason=decision['reason'])
                if decision['stop']:
                    self._end_session(decision['reason'], waited=self._waited)
                    break
            else:
                self._waited = 0
                walked += 1
            if walk.result.get('done'):
                break
            if walk.result.get('transition'):
                # D153: the backoff is a poll cadence for one animation, not the spacing
                # between the loop's own actions.  `_pause_between_steps` subtracts the
                # time already spent since the last input, which ate the backoff whole
                # (measured 2026-10-24: 87 transition waits, every gap 1.0-1.3 s while
                # `round` reached 52 in one turn).
                pause = float(walk.result.get('pause') or settings.transition_interval)
            else:
                pause = self._pause_between_steps(walk.result.get('pause') or interval)
            if pause:
                time.sleep(pause)
        return self.summary()

    # -- the unrecorded look -------------------------------------------------
    #: Set by the agent to a callable that names the page on screen without storing
    #: anything (None when the look failed). A loop without it waits as it always did.
    peek = None


    def _record(self, page, record, frame, candidates, plan, reason):
        """Append the record-only step the guard paths write, and return its stop."""
        self.artifacts['steps'].append({
            'step': self.state['step'], 'page_before': page, 'scene_before': record['scene'],
            'frame': frame, 'observation': record, 'plan': plan,
            'candidates': candidates, 'action': 'record', 'reason': reason,
            'passed': False, 'clicks_sent': 0, 'stopped': reason})
        return reason

    def _detail(self, **detail):
        """Attach the numbers the reason needs to the step just recorded.

        The reasons that stop a run are mostly counts -- what was asked for, what was
        bought, what the page offered -- and a person reading the log has no other way
        to see them: the step is a record-only step with no plan of its own.
        """
        if self.artifacts['steps']:
            self.artifacts['steps'][-1].setdefault('detail', {}).update(detail)


    def _result(self, page, target, sent, stopped, *, done=False, waiting=False, pause=None,
                battle=False, transition=False):
        """The public shape of one step."""
        entry = self.artifacts['steps'][-1] if self.artifacts['steps'] else None
        return {'page': page, 'reason': None if entry is None else entry.get('reason'),
                'target': target, 'input_sent': bool(sent),
                'event': self.last_event,
                'stopped': stopped, 'done': bool(done or stopped is not None),
                'waiting': bool(waiting), 'step': self.state['step'],
                'pause': None if pause is None else float(pause),
                # D149: a wait that is a battle transition is counted by the
                # transition clock, not by the page budget.
                'battle': bool(battle),
                # D153: a transition poll carries its own pause and is not spaced by
                # the loop's input cadence.
                'transition': bool(transition),
                'observation': None if entry is None else entry.get('observation')}

    def summary(self):
        """The end-of-window summary, filled into the caller's own result dict.

        Every key the caller already put in ``result`` keeps its position: the CLI
        builds ``pid``/``address``/``run_ledger``/``device`` before the window starts,
        and the summary must add to that record rather than replace it.
        """
        settings = self.settings
        result = self.result
        result.setdefault('pid', os.getpid())
        result.setdefault('address', settings.address)
        result.setdefault('controller', 'Maa AdbController')
        result.setdefault('observe_only', bool(settings.observe_only))
        result.setdefault('steps', self.artifacts['steps'])
        result.setdefault('clicks_sent', self.artifacts['clicks_sent'])
        result.setdefault('verified_clear', self.artifacts['verified_clear'])
        result.setdefault('foreground_before', None)
        if self.store is not None and self.run_id is not None \
                and 'run_ledger' not in result:
            result['run_ledger'] = {'path': str(getattr(self.store, 'path', '')),
                                    'run': self.run_id,
                                    'team': self.store.team_slot,
                                    'rotation': self.store.data['rotation']}
        result['steps'] = self.artifacts['steps']
        result['decisions'] = self.artifacts.get('decisions',[])
        if self.artifacts.get('last_page_observation'):
            result['last_page_observation'] = self.artifacts['last_page_observation']
        result['clicks_sent'] = self.artifacts['clicks_sent']
        result['verified_clear'] = self.artifacts['verified_clear']
        flow_records = self.artifacts['flow_steps']
        if self.artifacts['flow'] is not None:
            result['flow'] = self.artifacts['flow']
            result['flow_steps'] = flow_records
        result['foreground_after'] = _foreground(self.device)
        failed_flow = next((entry for entry in flow_records
                            if not (entry.get('passed')
                                    or entry.get('reason') == 'observe_only')), None)
        last = result['steps'][-1] if result['steps'] else None
        result['page_before'] = None if last is None else last['page_before']
        result['page_after'] = None if last is None else last.get('page_after')
        ended = self.state.get('session_ended')
        if getattr(self.device,'dispatch_uncertain',False):
            ended=INPUT_DISPATCH_UNCERTAIN
            result.update(input_sent=True,dispatch_status='uncertain',
                          native_input_attempts=getattr(self.device,'input_attempts',None))
        result['passed'] = (all(entry['passed'] or entry.get('handled_retry') for entry in result['steps'])
                            and bool(result['steps'] or flow_records)
                            and not self.state.get('navigation_probe_pending')
                            and failed_flow is None
                            and not ended)
        # A session the task killed is never a pass, however clean its step records
        # look: the run stopped where the game did, not where the plan finished.
        result['reason'] = (str(ended) if ended else 'window_steps_passed' if result['passed']
                            else ((failed_flow or {}).get('reason')
                                  or (last or {}).get('stopped')
                                  or (last or {}).get('reason')
                                  or ('navigation_probe_unresolved_at_boundary' if self.state.get('navigation_probe_pending') else 'no_step_recorded')))
        if self.artifacts.get('stop_error'):
            result['error']=self.artifacts['stop_error']
        if not result['passed']:
            observation = result.get('last_page_observation') or {}
            shop = getattr(self, 'shop_transaction', None)
            transaction = (getattr(shop, 'data', None) or {}).get('pending') or {}
            floor = self.state.get('floor_now') or (transaction.get('decision_context') or {}).get('floor')
            result['stop_detail'] = dict(
                page=observation.get('page') or result['page_after'] or result['page_before'],
                frame=observation.get('frame'), floor=floor, pending_kind=transaction.get('kind'),
                pending_stage=transaction.get('stage'), item=transaction.get('name'),
                price=transaction.get('price'),
                expected_page='SHOP' if transaction else None,
                input_status=('uncertain' if result.get('dispatch_status')=='uncertain' else
                              'sent' if self.artifacts.get('last_step_sent') else 'not_sent'))
            reward = ((last or {}).get('detail') or {}).get('reward_handoff')
            if reward:
                result['stop_detail'].update(
                    pending_kind='reward', pending_stage=None, item=None, price=None,
                    expected_page=None, reward_action=reward['action'], reward_quote=reward['quote'])
        if self.store is not None:
            # The one place a verified-run count is visible to the caller and the log:
            # what this launch asked for, what it delivered, and the ledger's own total.
            result['verified_runs'] = dict(target=int(settings.run_count or 0),
                                           completed=self._verified_runs(),
                                           ledger_total=_completed_runs(self.store),
                                           counted_at_launch=self.run_baseline)
        return result


def _foreground(device):
    if hasattr(device, 'foreground'):
        return device.foreground()
    return None


def _fresh_state(settings, store=None):
    """The per-window counters the loop carries; one dict, so a caller can resume."""
    wanted_plan = None
    try:
        wanted_plan = load_gift_plan(ROOT / str(settings.gift_plan))
    except (OSError, ValueError):
        wanted_plan = None
    grace_wanted = [int(part) for part in str(settings.graces).replace(' ', '').split(',')
                    if part.strip().isdigit()]
    grace_levels = {}
    for part in str(settings.grace_levels or '').replace(' ', '').split(','):
        card, _, level = part.partition(':')
        if card.isdigit() and level in ('0', '1', '2') and 1 <= int(card) <= 10:
            grace_levels[int(card)] = int(level)
    map_points = []
    for part in str(settings.map_points or '').split(';'):
        pieces = [piece.strip() for piece in part.split(',') if piece.strip()]
        if len(pieces) == 2 and all(piece.isdigit() for piece in pieces):
            map_points.append((int(pieces[0]), int(pieces[1])))
    return {'step': 0, 'unknown_seen': 0, 'unknown_since': None, 'battle_sig': None, 'battle_rounds': 0,
            'map_progress': MapProgress(), 'floor_now': None, 'map_attempts': 0,
            'recovery_for': None, 'recovery_rung': 0, 'map_zoom_for': None,
            'page_attempts': 0, 'gift_picks': 0, 'initial_picked': 0,
            'swallowed_attempts': 0, 'grace_read_attempts': 0, 'deployment_read_attempts': 0,
            'shop_bought': [], 'shop_refreshes': 0,
            'repeated_plans': {}, 'guard_page': None, 'claim_steps': 0,
            'exempt_steps': {},
            'team_slot_picked': None, 'defeat_row_sent': False, 'defeat_attempts': 0,
            'defeat_accept_sent': False,
            'identity_sha': None, 'session_ended': None,
            'tutorial_cards': set(), 'grace_wanted': grace_wanted, 'grace_bought': set(), 'grace_levels': grace_levels,
            'gift_plan': wanted_plan, 'map_points': map_points,
            # Whether the run this window is paying out earned its payout: it starts
            # from the ledger (a window that begins on a claim still knows what it is
            # claiming) and every summary this window settles refreshes it.
            'run_settled_itself': bool(earned_its_payout(store))}


def _roots():
    return ROOT


def _load_registry():
    return json.loads(REGISTRY.read_text(encoding='utf-8'))


# --------------------------------------------------------------------------- helpers


def build_parser(defaults=None):
    """The window CLI's parser: its flags and its help text live here for both users."""
    defaults = defaults or _defaults()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--binary', type=Path, required=True,
                        help='MaaFramework build to load (the maafw development tree)')
    parser.add_argument('--adb', type=Path,
                        help='adb binary; MuMu\'s own adb is used when omitted')
    parser.add_argument('--input-method', help='pin the Maa input backend by name')
    parser.add_argument('--address', required=True, help='device serial, host:port')
    parser.add_argument('--authorize', required=True,
                        help='nonce granted by build/map-probe-authorization.json')
    parser.add_argument('--steps', type=int, default=defaults['steps'],
                        help='how many steps to walk (default: one)')
    parser.add_argument('--rounds', type=int, default=defaults['rounds'],
                        help='settle rounds after each input')
    parser.add_argument('--unreadable-rounds', type=int,
                        default=defaults['unreadable_rounds'],
                        help='how many consecutive settle reads may fail before the step '
                             'stops asking (default: 2)')
    parser.add_argument('--unknown-rounds', type=int, default=defaults['unknown_rounds'],
                        help='how many turns an unreadable page may hold the run '
                             '(default: 30)')
    parser.add_argument('--battle-rounds', type=int, default=defaults['battle_rounds'],
                        help='how many turns a battle may repeat one readout')
    parser.add_argument('--interval', type=float, default=defaults['interval'],
                        help='seconds between observations')
    parser.add_argument('--battle-phase-interval', type=float,
                        default=defaults['battle_phase_interval'],
                        help='seconds between reads while a battle plays itself '
                             '(default: 3.0)')
    parser.add_argument('--unknown-interval', type=float,
                        default=defaults['unknown_interval'],
                        help='seconds to hold still on a page the reader could not name')
    parser.add_argument('--map-tries', type=int, default=defaults['map_tries'],
                        help='how many map spots may be tried before stopping')
    parser.add_argument('--page-tries', type=int, default=defaults['page_tries'],
                        help='how many times a missing reading may be retried')
    parser.add_argument('--map-points', default=defaults['map_points'],
                        help='calibration points as x,y;x,y (1280-space)')
    parser.add_argument('--team', type=int, default=defaults['team'],
                        help='which saved team slot to bring')
    parser.add_argument('--run-store', type=Path, default=defaults['run_store'],
                        help='run ledger; its rotation decides the team slot')
    parser.add_argument('--graces', default=defaults['graces'],
                        help='which star-grace card indexes may be bought')
    parser.add_argument('--grace-budget', type=int, default=defaults['grace_budget'],
                        help='starlight budget when the page does not print one')
    parser.add_argument('--gift-keyword', default=defaults['gift_keyword'],
                        help='the E.G.O gift keyword the rotation wants')
    parser.add_argument('--gift-plan', default=defaults['gift_plan'],
                        help='gift plan file naming the keyword\'s wanted gifts')
    parser.add_argument('--battle-assignment',choices=('win_rate','damage','observe'),
                        default=defaults['battle_assignment'],help='Proven battle auto-assignment control or stop without battle input')
    parser.add_argument('--gift-search', choices=('refuse', 'select'),
                        default=defaults['gift_search'],
                        help='what to do on the gift-search page')
    parser.add_argument('--shop-refreshes', type=int, default=defaults['shop_refreshes'],
                        help='how many plain shelf refreshes one shop visit may pay for')
    parser.add_argument('--shop-policy',choices=('manual','learned'),default=defaults['shop_policy'],
                        help='rules or observed shelf-yield learning, always within player caps')
    parser.add_argument('--shop-reserve-coins',type=int,default=defaults['shop_reserve_coins'],
                        help='minimum run coins preserved after purchases and refreshes')
    parser.add_argument('--loop-guard', type=int, default=defaults['loop_guard'],
                        help='how many times one plan may repeat before stopping')
    parser.add_argument('--exempt-rounds', type=int, default=defaults['exempt_rounds'],
                        help='how often one exempt input may repeat on one page before the ladder')
    parser.add_argument('--claim-tries', type=int, default=defaults['claim_tries'],
                        help='how many claim steps may repeat across the family')
    parser.add_argument('--observe-page', action='store_true',
                        default=defaults['observe_page'],
                        help='read one page, print it and send nothing')
    parser.add_argument('--observe-only', action='store_true',
                        default=defaults['observe_only'],
                        help='walk the pages but send no input at all')
    parser.add_argument('--defeat-tries', type=int, default=defaults['defeat_tries'],
                        help='how many wipes may be retried before accepting')
    parser.add_argument('--defeat-accept', action='store_true',
                        default=defaults['defeat_accept'],
                        help='accept the wipe instead of retrying it')
    parser.add_argument('--stop-page', default=defaults['stop_page'],
                        help='hand control back the moment this page shows')
    parser.add_argument('--click-box', action='append', default=defaults['click_box'],
                        help='one diagnostic click as x,y,w,h')
    parser.add_argument('--swipe', action='append', default=defaults['swipe'],
                        help='one diagnostic swipe as x1,y1,x2,y2[,duration_ms]')
    parser.add_argument('--flow', default=defaults['flow'],
                        help='named session flow to walk before the loop')
    parser.add_argument('--after-flow', action='store_true',
                        default=defaults['after_flow'],
                        help='walk the dungeon loop after the flow')
    parser.add_argument('--flow-list', action='store_true',
                        help='print every flow step and exit')
    parser.add_argument('--label', default=defaults['label'],
                        help='label for --click-box/--swipe records')
    parser.add_argument('--report', type=Path, default=defaults['report'],
                        help='also write the summary JSON here')
    return parser
