"""Name the page this step is on, or wait until it has a name."""
from __future__ import annotations

import cv2
import random
import time

from ...common.runtime_paths import ROOT
from ...mirror_map.map_vision import map_header
from ...screen import pages as page_vocabulary
from ...screen.vision import Text, inset_box
from .. import session_flow as flows
from ..frames import frame_file
from ..loop_limits import (
    BATTLE_CHROME_SECONDS, BATTLE_UNREADABLE, BOARD_EXTENSIONS, CLICK_MEMORY_SECONDS, CUTSCENE_UNREADABLE,
    FROZEN_PICTURE, FROZEN_WINDOWS, MAP_HEADER_UNIDENTIFIED, PEEK_INTERVAL, PEEK_WAIT_SECONDS,
    PENDING_TRANSACTION_UNREADABLE, STILL_FRAME_REASON, SUBMIT_TRANSITION_UNREADABLE, _is_transition_blocker,
    looks_like_transition, transition_pause)
from ..page_facts import resolve_scene
from ..run_wiring import settle_entry_successor
from ..window import TURN_REREADS, plan_step


class PageSteps:
    """Name the page this step is on, or wait until it has a name."""

    def _step_name_page(self, tick):
        """Name the page: wait out a start, read an unreadable frame again, carry the last name over."""
        decided = self._step_reread(tick)
        if decided is not None:
            return decided
        decided = self._step_settle_page(tick)
        if decided is not None:
            return decided
        return None

    def _step_reread(self, tick):
        """A native start still loading, a picture that never changes, or a frame to read once more."""
        # Only a successful native cold launch grants this one absolute window.
        # Rich unknown controls keep their normal exploration path; loading and
        # empty startup pictures need fresh reads, never map gestures.
        remaining=(min(float(self.startup_deadline),self.deadline or float('inf'))-time.monotonic()
                   if self.startup_deadline is not None else 0)
        if (remaining>0 and tick.record.get('scene') in ('UNKNOWN','LOADING')
                and (tick.record.get('scene')=='LOADING' or looks_like_transition(tick.record))):
            self.note('cold_start_wait',scene=tick.record.get('scene'),frame=tick.record.get('frame'),
                      remaining_seconds=round(remaining,2),input_sent=False)
            result=self._result(tick.record.get('scene'),None,False,None,waiting=True,
                                pause=min(1.5,remaining),transition=True)
            result['startup']=True
            if not tick.settings.observe_only and tick.record.get('scene') == 'LOADING' and tick.record.get('frame'):
                result['diagnostic_sample'] = ('cold_start_loader', 'LOADING',
                                               tick.record['frame'], tick.record.get('image_sha256'))
            return result
        frame_sha = tick.record.get('image_sha256')
        # D104: the same picture, read again and again, is the one fault no page rule can
        # repair -- the device is frozen.  Counted here, before a plan exists, so a frozen
        # screen costs reads and never inputs.
        if not frame_sha and not tick.state.get('still_unmeasured'):
            # D105: a missing identity is not a frozen screen. It means the row cannot
            # answer the question, and a guard that silently cannot fire is the defect
            # this series keeps finding -- so it says so, once per run.
            tick.state['still_unmeasured'] = True
            self.note('frozen_check_unmeasured', page=tick.state.get('last_named_page'),
                      reason='the_read_did_not_record_the_picture_it_read')
        if frame_sha and frame_sha == tick.state.get('last_frame_sha'):
            tick.state['same_frames'] = tick.state.get('same_frames', 0) + 1
        else:
            tick.state['same_frames'] = 0
            if frame_sha:
                tick.state['last_frame_sha'] = frame_sha
        if (tick.state.get('same_frames', 0) >= tick.settings.still_frames
                and not page_vocabulary.is_loading(tick.record.get('scene'))):
            self.note('screen_frozen', reads=tick.state['same_frames'], budget=tick.settings.still_frames,
                      page=tick.state.get('last_named_page'), reason=STILL_FRAME_REASON)
            self._end_session(STILL_FRAME_REASON, reads=tick.state['same_frames'],
                              budget=tick.settings.still_frames)
            return {'page': tick.state.get('last_named_page'), 'stopped': STILL_FRAME_REASON,
                    'reason': STILL_FRAME_REASON}
        tick.page = resolve_scene(self.registry, tick.directory, tick.record)
        # 读不出名字时立刻再读一次（D360）。实测 `-150529` 的序列是“相邻两帧一好一坏”：
        # 等 6 s 再读，等于把一次误判拖成一整轮等待；多读一次的代价是 0.6 s。
        from ...screen.page_carry import unknown_needs_reread
        # Inside a battle with the unrecorded look available, the wait below looks again
        # within half a second; a second stored read of the same animation adds nothing.
        peeking = self._can_peek() and str(tick.state.get('last_named_page') or '').startswith('BATTLE')
        if unknown_needs_reread(tick.page, observe_only=tick.settings.observe_only) and not peeking:
            try:
                again = self._observe(phase='reread_unknown')
            except Exception:
                again = None
            if again is not None:
                second = resolve_scene(self.registry, tick.directory, again)
                if not page_vocabulary.is_unreadable(second):
                    self.note('unknown_reread_recovered', was=tick.page, now=second,
                              first_method='native_scene', first_frame=tick.record.get('frame'),
                              fallback_method='fresh_native_reread', frame=again.get('frame'),
                              image_sha256=again.get('image_sha256'), input_sent=False)
                    tick.record, tick.page = again, second
                    startup=self._startup_handoff(tick.record)
                    if startup is not None:return startup
        if page_vocabulary.is_unreadable(tick.page):
            # 文字读不出时还有结构：地图页上同时躺着好几个六边形节点框（D361）。
            from ...screen.page_carry import map_by_structure
            from ...mirror_map.map_vision import map_clicks
            try:
                image = cv2.imread(str(frame_file(tick.directory)))
            except Exception:
                image = None
            if image is not None:
                boxes = [item['box'] for item in map_clicks(image)]
                if map_by_structure(boxes):
                    self.note('page_recovered_by_structure', boxes=len(boxes))
                    tick.page = 'MAP'
        return None

    def _step_settle_page(self, tick):
        """The page has a name: settle what the last step left waiting for it."""
        # 同一张图不会既是地图又不是地图：实测 `-143700` 的页面序列在 MAP 与 UNKNOWN
        # 之间来回跳，一层就这么耗掉半小时。这里只沿用上一帧的页面名，且只在字节完全
        # 相同、上一帧确实是 MAP 时（D354，判定在 maalimbus.screen.page_carry）。
        from ...screen.page_carry import carry_page as _carry_page
        _carried = _carry_page(tick.page, tick.state.get('last_named_page'),
                               tick.record.get('image_sha256'), tick.state.get('frame_sha'))
        if _carried is not tick.page:
            self.note('page_carried', page=_carried, read=tick.page,
                      reason='the_frame_is_the_one_that_was_read_as_a_map')
            tick.page = _carried
        # A frame that differs from the last one is the game doing something, not a
        # deadlock.  Measured on evidence/runtime/packaged-mirror-20261025-055035: eleven
        # frames were read as battle cutscenes and paused the transaction counter, but the
        # other unreadable frames still advanced it to exhaustion, so the pause has to be
        # the moving picture, not one specific kind of frame.
        tick.sha = tick.record.get('image_sha256')
        previous = tick.state.get('frame_sha')
        tick.state['frame_changed'] = bool(tick.sha and previous and tick.sha != previous)
        tick.state['frame_sha'] = tick.sha or previous
        if not page_vocabulary.is_unreadable(tick.page):
            tick.state.pop('battle_unknown_since', None)
            tick.state.pop('battle_chrome_since', None)
            tick.state.pop('battle_chrome_noted', None)
            tick.state.pop('board_unread_reads', None)
            tick.state.pop('board_presses', None)
            from ...battle.battle_chrome import forget_outside_battle
            forget_outside_battle(tick.state, tick.page)
            # D81: the last page the reader could name, kept so that an unknown page can
            # say what it followed.  Only a name is stored; the unreadable page is the
            # absence of one, and asking which page it is belongs to the page vocabulary.
            tick.state['last_named_page'] = tick.page
            # Generic memory of the last press on each page: whether the screen has
            # since shown another page, and when the pressed page came back after that.
            # The planner decides what a returning page means (window.py).  A press
            # older than CLICK_MEMORY_SECONDS is forgotten.
            clicks = tick.state.setdefault('clicks', {})
            for pressed, clicked in list(clicks.items()):
                if time.monotonic() - float(clicked['at']) > CLICK_MEMORY_SECONDS:
                    clicks.pop(pressed)
                elif pressed != tick.page:
                    clicked['left'] = True
                elif clicked.get('left'):
                    clicked.setdefault('returned_at', time.monotonic())
            tick.state.pop('battle_cutscene', None)
            tick.state.pop('battle_cutscene_paused', None)
            tick.state.pop('transition_since', None)
            if not page_vocabulary.is_battle(tick.page):
                # The battle's speed toggle is pressed once per fight; leaving the battle
                # pages starts a new fight, and only then may it be pressed again.
                tick.state.pop('battle_speed', None)
                tick.state.pop('battle_speed_presses', None)
                tick.state.pop('battle_speed_opening', None)
                # Progress belongs to this fight. A later encounter may show the
                # same wave/turn numbers; neither its stall nor blind budget can
                # inherit the previous encounter. Unknown/loading and battle
                # overlays do not establish this boundary.
                if not page_vocabulary.is_loading(tick.page):
                    tick.state['battle_sig'],tick.state['battle_rounds']=None,0
                    tick.state.pop('battle_blind',None)
                    tick.state.pop('battle_frame_sig',None)
        self._turn_signal(tick.page, tick.record)
        self._resolve_map_click(tick.page, observation=tick.record)
        if self.exploration is not None and self.exploration.data.get('pending') is not None:
            outcome=self.exploration.finish(frame_file(tick.directory),tick.page)
            self.note('unknown_exploration_reconciled',**outcome,input_sent=False)
        if self.exploration is not None:self.exploration.resolve_episode(frame_file(tick.directory),tick.page)
        # The map floor numeral blinks. A missing digit is not a failed drag:
        # reread the current page within the existing bounded settle budget.
        if tick.page=='MAP' and self.theme_transaction is not None and self.theme_transaction.data and self.theme_transaction.data.get('pending'):
            from ..theme_vision import ThemeCatalog
            theme_catalog=ThemeCatalog(ROOT/'assets/resource/base')
            for attempt in range(max(1,tick.settings.unknown_rounds)-1):
                tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
                header=map_header(tick.texts,tick.record.get('size') or (1920,1080))
                if self.theme_transaction.matches(self.run_id,header,theme_catalog):break
                self.note('theme_successor_read_retry',attempt=attempt+1,input_sent=False,
                          expected=self.theme_transaction.data['pending'])
                time.sleep(tick.settings.interval)
                tick.record=self._observe()
                tick.page=resolve_scene(self.registry,tick.directory,tick.record)
                if tick.page!='MAP':break
        self._settle_incoming_floor_checkpoint(tick.page)
        handoff = self._incoming_handoff(tick.page, tick.record)
        if handoff is not None:
            return handoff
        return None

    def _step_wait(self, tick):
        """Nothing to press on this page: wait for the next one, by a clock of its own."""
        if tick.page=='UNKNOWN':
            decided = self._step_wait_unknown(tick)
            if decided is not None:
                return decided
        return self._step_wait_round(tick)

    def _step_wait_unknown(self, tick):
        """A page without a name: an animation, a cutscene, or a page nobody taught us."""
        recovered=self._explore_unknown(tick.record,tick.frame,tick.candidates)
        if recovered is not None:return recovered
        if self._pending_transaction_wait():
            # The ending must carry its own reason: `_result(done=True)` writes
            # `no_step_recorded` when the step never produced a record, which is
            # how the first live test of this path named the wrong thing (D96).
            ending=(SUBMIT_TRANSITION_UNREADABLE
                    if 'submit_since' in tick.state else PENDING_TRANSACTION_UNREADABLE)
            self._end_session(ending,
                              blocked_by=list(tick.state.get('unknown_blockers') or []),
                              waited=(round(time.monotonic()-tick.state['submit_since'],1)
                                      if 'submit_since' in tick.state
                                      else int(tick.state.get('transaction_waits', 0))))
            return self._result(tick.page,None,False,ending,done=True)
        # An animation is not a page.  A battle's skill cutscene carries a
        # handful of fragmentary reads and no control of any kind
        # (evidence/runtime/packaged-mirror-20261022-043142/frame-0069 reads
        # eight fragments: `scading`, `Gaze of Awe`, `179`, `+5`, `5`, `151`).
        # Spending the unknown budget on those is what turned an ordinary
        # end-of-battle animation into `page_unreadable_after_waiting`.
        # A page holds still; an animation does not.  The same unnameable frame
        # twice is a page the reader cannot name, and it keeps its budget.  A
        # frame that changes every time, carrying no control, is a transition.
        moved = tick.sha != tick.state.get('unknown_sha')
        tick.state['unknown_sha'] = tick.sha
        # D129: inside a battle there is no third kind of frame.  An
        # unreadable read between two turns is the turn's own animation:
        # the camera moves, the controls are the battle's controls, and
        # `looks_like_transition` is a guess about *other* pages.  Measured
        # 2026-10-24 (`packaged-mirror-20261024-142611`): after a submit a
        # turn held 10-14 `window_unknown_wait` rounds at the unknown
        # interval while the transition path retired after 1-9 polls, so
        # the same animation was being paid for twice.
        tick.in_battle = str(tick.state.get('last_named_page') or '').startswith('BATTLE')
        # D216: a battle is not a page name, it is a screen that prints its
        # own controls.  Measured on `packaged-mirror-20261025-015256`: after
        # the fight the screen kept failing to classify while the name still
        # said BATTLE_HUD, so the clock below counted twelve rounds of a
        # page that was no longer a battle and ended the run with
        # `the_battle_stayed_unreadable`.  A frame that carries none of the
        # board's captions (`MAX`, `Win Rate`, `Damage`) is not a battle, so
        # it is handed to the ordinary unknown budget instead.
        captions = {str(item.get('text') or '').strip().lower()
                    for item in (tick.record.get('ocr') or []) if isinstance(item, dict)}
        # D217: a caption-less frame *inside* a battle is the fight's own
        # animation, not a different page.  D216 handed these to the unknown
        # budget, and the budget then ended healthy runs: measured on
        # `packaged-mirror-20261025-015256`, 14 frames of a skill cutscene
        # (`frame-0035.png`: red/black effect, `TOTAL 27`, the party bar, no
        # board, no `MAX`) were read as an unreadable *page* and the run
        # stopped on `the_battle_stayed_unreadable` after 30 s.  The
        # animation keeps the battle treatment, with its own longer clock.
        tick.cutscene = tick.in_battle and not captions & {'max', 'win', 'rate', 'damage'}
        if tick.cutscene:
            tick.state.pop('battle_unknown_since', None)
            self.note('battle_cutscene_frame', page=tick.page,
                      after=tick.state.get('last_named_page'))
            self.state['battle_cutscene'] = True
        # D218: a picture that does not change is not a phase.  Measured on
        # `packaged-mirror-20261025-020815`: 17 caption-less frames over 92.9 s
        # carried **one** distinct `image_sha256`, i.e. the emulator stopped
        # producing frames mid-battle and the run waited for a board that could
        # not arrive.  The frame hash is already on every record, so the loop
        # can say what happened instead of blaming the board's clock.
        tick.shot = tick.record.get('image_sha256')
        if tick.shot:
            decided = self._step_same_picture(tick)
            if decided is not None:
                return decided
        if tick.in_battle and not tick.state.get('battle_unreadable_noted'):
            tick.state['battle_unreadable_noted'] = True
            self.note('battle_frame_unreadable', page=tick.page,
                      after=tick.state.get('last_named_page'))
        if (looks_like_transition(tick.record) and moved) or tick.in_battle:
            decided = self._step_wait_transition(tick)
            if decided is not None:
                return decided
        else:
            tick.state['transition_seen'] = 0
        return None

    def _step_same_picture(self, tick):
        """The picture did not change: how long has it been standing still?"""
        if tick.state.get('frozen_shot') != tick.shot:
            tick.state['frozen_shot'] = tick.shot
            tick.state.pop('frozen_since', None)
            tick.state['frozen_windows'] = 0
        tick.state.setdefault('frozen_since', time.monotonic())
        frozen = time.monotonic() - float(tick.state['frozen_since'])
        limit = float(getattr(tick.settings, 'frozen_seconds', 30.0))
        if frozen >= limit:
            # D219: a frozen picture gets one more window before the run
            # gives up.  Measured 2026-10-25: a render stall of 93 s hit a
            # window of 30 and would have ended a run that was still on a
            # battle frame (`frame-0034.png`: damage numbers, `Stormcloud`),
            # so the honest first answer is "wait again", not "the game is
            # over" -- but only once, so a dead emulator cannot hold the
            # budget hostage.
            if int(tick.state.get('frozen_windows', 0)) < FROZEN_WINDOWS:
                tick.state['frozen_windows'] = int(tick.state.get('frozen_windows', 0)) + 1
                tick.state['frozen_since'] = time.monotonic()
                self.note('the_picture_was_frozen_and_got_one_more_window',
                          page=tick.page, after=tick.state.get('last_named_page'),
                          seconds=round(frozen, 1),
                          window=tick.state['frozen_windows'])
            else:
                self.note('the_picture_stopped_changing', page=tick.page,
                          after=tick.state.get('last_named_page'),
                          seconds=round(frozen, 1),
                          windows=tick.state['frozen_windows'])
                self._end_session(FROZEN_PICTURE, seconds=round(frozen, 1))
                return self._result(tick.page, None, False, FROZEN_PICTURE, done=True)
        return None

    def _step_wait_transition(self, tick):
        """The picture is moving: count its time, not its frames."""
        # D110: a transition is a duration, and its poll is not a page wait.
        tick.state['transition_seen'] = int(tick.state.get('transition_seen', 0)) + 1
        tick.state.setdefault('transition_since', time.monotonic())
        tick.waited = time.monotonic() - float(tick.state['transition_since'])
        tick.rounds_cap = int(getattr(tick.settings, 'transition_rounds', 40))
        # A battle whose frames stop being readable is not a long
        # transition: measured on `packaged-mirror-20261025-013933`, 40 of
        # 40 waits followed `BATTLE_HUD`, 36 of them were followed by another
        # unreadable frame, and 42 of the 71 battle frames carried no turn
        # badge at all -- so the badge cannot judge them and the loop spent
        # ~144 s of a 300 s budget waiting for a picture that never resolved.
        # Thirty seconds is enough for the longest real animation this
        # archive contains (D110 measured 1.6-1.9 s to a named board), and
        # past it the run says so instead of burning the budget.
        if tick.in_battle:
            decided = self._step_wait_in_battle(tick)
            if decided is not None:
                return decided
        if (tick.waited < float(tick.settings.transition_seconds)
                and tick.state['transition_seen'] <= tick.rounds_cap):
            # The pace this round actually takes, so the journal stops
            # claiming a flat 1.0 s while the backoff ramps (D162).
            pace = transition_pause(tick.settings.transition_interval,
                                    tick.state['transition_seen'])
            self.note('window_transition_wait', page=tick.page,
                      round=tick.state['transition_seen'],
                      interval_s=round(pace, 2),
                      after=tick.state.get('last_named_page'),
                      battle=tick.in_battle,
                      waited=round(tick.waited, 1), input_sent=False)
            # The loop pauses after a waiting step; handing it this pace is
            # what stops a 1 s poll from being added to the 4 s page pause
            # (measured: 1.0 + 4.0 per cycle in the first live shape).
            # D128: a long animation is polled by a loop that can back off.
            # Measured on `packaged-mirror-20261024-135553`: 2..21 transition
            # waits per battle turn, each 1.0 s of pause plus a read, so a
            # 45 s turn spent most of it re-reading the same animation.
            # The pause grows with the count of waits spent on this
            # transition and resets the moment the page is named, so a
            # short animation still gets a short poll.
            pause = transition_pause(tick.settings.transition_interval,
                                     tick.state['transition_seen'])
            # D149: a battle transition is counted by its own clock, not by
            # the loop's "waited without a new page" budget.  Measured
            # 2026-10-24 (`packaged-mirror-20261024-172437`): a healthy
            # battle spent 41 transition waits at 1-4 s each, WAIT_LIMIT=40
            # ended the run at 85 s, and the fight had not finished.  The
            # transition clock (20 s) and the run's own budget still bound it.
            if tick.in_battle and self._can_peek():
                # The poll of this animation is the unrecorded look; the
                # loop's own pause would only add to it.
                self._peek_wait(PEEK_WAIT_SECONDS)
                pause = 0.01
            result = self._result(tick.page, None, False, None, waiting=True,
                                  pause=pause, battle=tick.in_battle, transition=True)
            if (tick.cutscene and tick.record.get('scene') == tick.page == 'UNKNOWN'
                    and tick.record.get('frame') and not tick.state.get('unknown_blockers')
                    and 'submit_since' not in tick.state):
                result['diagnostic_sample'] = ('battle_animation', tick.page, tick.record['frame'], tick.sha)
            return result
        return None

    def _step_wait_in_battle(self, tick):
        """A battle that stopped being readable: a cutscene, or a fight that is stuck."""
        # Contiguous: the stamp is dropped the moment a page is
        # named (`_named_page` below), so a second stall measures
        # from its own first unreadable frame and not from the
        # first one of the run.
        tick.key = 'battle_cutscene_since' if tick.cutscene else 'battle_unknown_since'
        if tick.cutscene:
            # D220: a phase that keeps producing new pictures is not
            # stuck.  Measured 2026-10-25 (`packaged-mirror-20261025-021332`):
            # 18 cutscene frames with a changing picture, ended by the
            # 90 s clock, so the clock was timing a live animation.
            tick.shot = tick.record.get('image_sha256')
            if tick.shot and tick.state.get('cutscene_shot') != tick.shot:
                tick.state['cutscene_shot'] = tick.shot
                tick.state['battle_cutscene_since'] = time.monotonic()
                tick.state['cutscene_extensions'] = int(tick.state.get('cutscene_extensions', 0)) + 1
        if tick.key not in tick.state:
            tick.state['board_extensions'] = 0
            tick.state['board_changes'] = 0
        tick.state.setdefault(tick.key, time.monotonic())
        if not tick.cutscene:
            tick.shot = tick.record.get('image_sha256')
            if tick.shot and tick.state.get('board_shot') != tick.shot:
                if tick.state.get('board_shot') is not None:
                    tick.state['board_changes'] = int(tick.state.get('board_changes', 0)) + 1
                tick.state['board_shot'] = tick.shot
        if not tick.cutscene:
            decided = self._step_battle_unreadable(tick)
            if decided is not None:
                return decided
        stuck = time.monotonic() - float(tick.state[tick.key])
        if (not tick.cutscene and stuck >= float(getattr(tick.settings, 'battle_unreadable_seconds', 30.0))
                and int(tick.state.get('board_changes', 0)) >= 2
                and int(tick.state.get('board_extensions', 0)) < BOARD_EXTENSIONS):
            # Wiki 9.3.18: a board whose captions the OCR keeps losing is
            # still a live fight while its picture keeps changing.  Live
            # pi-20261210-200329 ended a turn-4 board after 31.5 s and 129
            # rounds of changing frames.  A window in which the picture
            # changed earns another window, at most BOARD_EXTENSIONS
            # times; a still picture ends on the base clock as before.
            tick.state['board_extensions'] = int(tick.state.get('board_extensions', 0)) + 1
            self.note('battle_board_still_moving', page=tick.page,
                      waited=round(stuck, 1), changes=tick.state['board_changes'],
                      window=tick.state['board_extensions'])
            tick.state[tick.key] = time.monotonic()
            tick.state['board_changes'] = 0
            stuck = 0.0
        if tick.cutscene:
            base = float(getattr(tick.settings, 'cutscene_seconds', 90.0))
            span = float(getattr(tick.settings, 'cutscene_seconds_max', 300.0))
            grown = base * (1 + min(int(tick.state.get('cutscene_extensions', 0)), 3))
            limit = min(span, grown)
            ending = CUTSCENE_UNREADABLE
        else:
            limit = float(getattr(tick.settings, 'battle_unreadable_seconds', 30.0))
            ending = BATTLE_UNREADABLE
        if stuck >= limit:
            self.note('battle_stayed_unreadable', page=tick.page, cutscene=tick.cutscene,
                      waited=round(stuck, 1), limit_seconds=limit,
                      rounds=tick.state['transition_seen'])
            self._end_session(ending, waited=round(stuck, 1))
            return self._result(tick.page, None, False, ending, done=True)
        return None

    def _step_battle_unreadable(self, tick):
        """Mid-fight and unreadable: look again without recording, then press on or stop."""
        # Wiki 9.3.18: the battle's fixed buttons say "still a
        # battle" when its captions do not.  The framed gear matched
        # every stored board and 83% of the unreadable frames inside
        # a fight, and no other page.  While it shows, the clock is
        # held, up to BATTLE_CHROME_SECONDS from the first such frame.
        from ...battle.battle_chrome import kind as chrome_kind
        held = chrome_kind(tick.record.get('chrome'))
        if held == 'board':
            # Gear and MAX: the planning board is on screen but neither
            # its captions nor its controls are read.  Read again
            # TURN_REREADS times, then press this fight's remembered
            # spots (BOARD_PRESSES times at most), then stop
            # (2026-12-10).  A board whose controls are read is played
            # whether or not TURN is read: what counts is that the
            # press moves the battle on.
            tick.state['board_unread_reads'] = int(tick.state.get('board_unread_reads', 0)) + 1
            from ...battle.battle_chrome import BOARD_PRESSES, remembered_presses
            presses = remembered_presses(tick.state.get('battle_spots'))
            if (tick.state['board_unread_reads'] > TURN_REREADS and presses
                    and int(tick.state.get('board_presses', 0)) < BOARD_PRESSES):
                # The user's rule (2026-12-10): what counts is whether
                # the press moves the fight on.  Press the assignment
                # and Start where this fight's last read board had
                # them; MAX vanishing (gear alone: the fight resolving)
                # is the proof, and resets both counts below.
                tick.state['board_presses'] = int(tick.state.get('board_presses', 0)) + 1
                tick.state['board_unread_reads'] = 0
                tick.points = []
                for box in presses:
                    x, y, w, h = box
                    tick.point = (x + w // 2, y + h // 2)
                    self.device.click(*tick.point)
                    self.artifacts['clicks_sent'] += 1
                    tick.points.append(list(tick.point))
                    time.sleep(0.6)
                self.note('battle_pressed_at_remembered_spots', page=tick.page,
                          points=tick.points, attempt=tick.state['board_presses'])
                return self._result(tick.page, tuple(tick.points[-1]), True, None)
            if tick.state['board_unread_reads'] > TURN_REREADS:
                self.note('battle_stayed_unreadable', page=tick.page, cutscene=False,
                          chrome=held, reads=tick.state['board_unread_reads'],
                          rounds=tick.state['transition_seen'])
                self._end_session(BATTLE_UNREADABLE, reads=tick.state['board_unread_reads'])
                return self._result(tick.page, None, False, BATTLE_UNREADABLE, done=True)
            held = None
        elif held == 'resolving':
            # MAX gone: the fight moved on, the board counts start over.
            tick.state.pop('board_unread_reads', None)
            tick.state.pop('board_presses', None)
        if held is not None:
            tick.state.setdefault('battle_chrome_since', time.monotonic())
            spent = time.monotonic() - float(tick.state['battle_chrome_since'])
            if spent < BATTLE_CHROME_SECONDS:
                if not tick.state.get('battle_chrome_noted'):
                    tick.state['battle_chrome_noted'] = True
                    self.note('battle_held_by_its_buttons', page=tick.page,
                              chrome=held, scores=tick.record.get('chrome'))
                tick.state[tick.key] = time.monotonic()
                # The surrounding transition window is held with it,
                # or its 90 s / 40 rounds would end the same fight
                # through the unreadable-page path instead.
                tick.state['transition_since'] = time.monotonic()
                tick.state['transition_seen'] = min(int(tick.state['transition_seen']), tick.rounds_cap)
                tick.waited = 0.0
        return None

    def _step_wait_round(self, tick):
        """One more round of waiting, or the stop when the page used up its time."""
        # D232: a page whose floor header IS readable but whose theme pack line is
        # not cannot be identified by this reader at all -- the worst retained run
        # spent 420 s and 0 clicks on exactly that screen (evidence/runtime/
        # packaged-mirror-20261025-022715).  Name it after one retry instead of
        # letting the unknown clock idle a whole budget away.
        if tick.record and tick.record.get('ocr'):
            from ...mirror_map.map_vision import floor_label as _floor_label
            header = _floor_label(
                [Text(r.get('text', ''), tuple(r.get('box') or ()), r.get('score', 0.0))
                 for r in tick.record['ocr']],
                tuple(tick.record.get('size') or (1920, 1080)))
            if header is not None:
                tick.state['map_header_unidentified'] = tick.state.get('map_header_unidentified', 0) + 1
                tick.state['map_header_since'] = tick.state.get('map_header_since') or time.monotonic()
                tick.waited = time.monotonic() - float(tick.state['map_header_since'])
                self.note('map_header_without_a_pack_line', floor_text=header.text,
                          page=tick.page, round=tick.state['map_header_unidentified'],
                          waited_s=round(tick.waited, 1), frame=tick.record.get('frame'))
                # D232: two reads was too eager -- the pack line can be hidden by a panel
                # that closes on its own, so the ending waits for its own clock.  The
                # count stays as a floor for the case where the clock never moves (a
                # paused harness).
                # A run that already sent an input to a map keeps its action rights:
                # this screen is a map on the way, and an ending costs the whole floor.
                # Only a run that never acted on a map treats a header-only screen as
                # fatal.  The flag is set where the click is recorded, not when the page
                # is named -- "identified" and "acted on" are two different states.
                if (tick.state['map_header_unidentified'] >= 6 or tick.waited >= 20.0)                             and not tick.state.get('map_acted_once'):
                    self._end_session(MAP_HEADER_UNIDENTIFIED)
                    return self._result(tick.page, None, False, None)
            else:
                tick.state['map_header_unidentified'] = 0
                tick.state['map_header_since'] = None
        tick.state['unknown_seen'] += 1
        # D163: a page nobody can name is bounded by its clock, not only by a count
        # of rounds.  Measured over the retained archive: 38 of 251 runs hold ten or
        # more consecutive unreadable reads, the longest 52 -- at 1.4 s a read and a
        # 4 s poll that is minutes of a run spent asking the same question.
        tick.state['unknown_since'] = tick.state.get('unknown_since') or time.monotonic()
        turn_waiting=time.monotonic()<tick.state.get('turn_wait_until',0)
        spent = time.monotonic() - float(tick.state['unknown_since'])
        if (tick.state['unknown_seen'] > tick.settings.unknown_rounds
                or spent >= float(tick.settings.unknown_seconds)) and not turn_waiting:
            # A page this reader cannot name is still one view: give it the same
            # ladder of gestures before calling the run unreadable.  A battle that
            # is mid-animation and a screen we simply do not know yet look alike
            # from here, and both answer a tap or a drag.
            waiter = dict(reason='page_unreadable_after_waiting')
            recovered = self._recover(tick.page, tick.state, waiter, {})
            if recovered is not None:
                tick.state['unknown_seen'] = 0
                tick.state['unknown_since'] = None
                return recovered
            stopped = self._record(tick.page, tick.record, tick.frame, tick.candidates, None,
                                   'page_unreadable_after_waiting')
            return self._result(tick.page, None, False, stopped)
        # Loading screens, turn animations and the battle result clear themselves;
        # they are not a refusal, so wait them out instead of stopping the window.
        # D81: an unknown page is not one behaviour.  Waiting on a loading screen
        # after a battle and waiting on a transition after the mirror menu have
        # nothing in common, and the group's cost cannot be judged until the journal
        # says which one it was.  `last_named_page` is the last page the reader could
        # name -- the unknown page itself is not a name.
        # D126: a battle animation is not an unknown page.  When the last nameable
        # page was a battle, this frame is the fight playing itself: the measured
        # archive shows 9-17 consecutive unreadable reads after `BATTLE_HUD`, each
        # costing a read plus a wait, and nothing to click until the board returns.
        # Poll it slower, and say in the row which of the two waits it was.
        after = tick.state.get('last_named_page')
        battle_phase = str(after or '').startswith('BATTLE')
        interval = (tick.settings.battle_phase_interval if battle_phase
                    else tick.settings.unknown_interval)
        self.note('window_unknown_wait', page=tick.page, round=tick.state['unknown_seen'],
                  interval_s=interval,
                  after=after, battle_phase=battle_phase,
                  submitted_turn_wait=turn_waiting)
        if battle_phase and self._can_peek():
            self._peek_wait(PEEK_WAIT_SECONDS)
        else:
            time.sleep(interval)
        result = self._result(tick.page, None, False, None, waiting=True)
        # A battle's own animation, polled until the board comes back: 760 of the
        # 1,420 frames of one Mirror run (live pi-20261130-173854) were these, and
        # none was declared, so every one stayed on disk until the tidy after the
        # run. Declared, the journal keeps the first and the latest of each wait and
        # releases the ones between as the wait goes on. Same guards as the
        # transition wait above: nothing pending, no submitted turn on its clock.
        if (battle_phase and tick.record.get('scene') == tick.page == 'UNKNOWN' and tick.record.get('frame')
                and not tick.state.get('unknown_blockers') and 'submit_since' not in tick.state):
            result['diagnostic_sample'] = ('battle_animation', tick.page, tick.record['frame'], tick.sha)
        return result

    def _can_peek(self):
        return callable(self.peek) and not self.settings.observe_only

    def _peek_wait(self, seconds):
        """Wait up to `seconds` for a battle's animation, looking every `PEEK_INTERVAL`.

        Measured 2026-12-01 (pi-20261201-112320): the loop looked at an animation twice
        every six seconds, each look a stored page read, 1,500 of the run's 2,600
        screenshots, and found the board back up to 4.8 s late on every turn. Here the
        looks store nothing; the wait ends at once when one of them names a page (the
        caller's next step reads it in full) and after `seconds` otherwise, so a stored
        read still happens at that pace and the frozen-picture clocks keep their input.
        A look that fails ends looking for the rest of the task.
        """
        started = time.monotonic()
        looks, named = 0, None
        while self._can_peek():
            remaining = seconds - (time.monotonic() - started)
            if remaining <= 0:
                break
            time.sleep(min(PEEK_INTERVAL, remaining))
            try:
                scene = self.peek()
            except Exception as error:
                self.note('wait_peek_unavailable', error=str(error)[:160], input_sent=False)
                self.peek = None
                scene = None
            if scene is None:
                break
            looks += 1
            if not page_vocabulary.is_unreadable(scene) and not page_vocabulary.is_loading(scene):
                named = scene
                break
        left = seconds - (time.monotonic() - started)
        if named is None and left > 0:
            time.sleep(left)
        self.note('battle_wait_peeked', looks=looks, named=named,
                  waited=round(time.monotonic() - started, 2), input_sent=False)
        return named

    # -- records -----------------------------------------------------------
    def _pending_transaction_wait(self):
        """A page nobody can read while a transaction is open is a deadlock candidate.

        The generic wait budget is forty steps of the loop's own interval, so a pending
        transaction on an unreadable page can spend a whole run before anything is said
        (measured: 260 of 346 attributed seconds on 2026-10-24).  This wait gets its own
        budget, and when that is spent the run ends with a reason that names what was
        open -- the start of a diagnosis instead of the end of a budget.
        """
        blockers=self.state.get('unknown_blockers') or []
        if not blockers:
            self.state['transaction_waits']=0
            self.state.pop('submit_since',None)
            return False
        if any(_is_transition_blocker(name) for name in blockers):
            return self._submit_transition_wait(blockers)
        if self.state.get('battle_cutscene') or self.state.get('frame_changed'):
            # The game is animating a battle (D217 read the frame as a cutscene), so an
            # unreadable page is not a deadlock -- the transaction is simply not on screen
            # yet.  Counting these ended a healthy run after 14 clicks on
            # `the_outcome_of_a_pending_transaction_is_unreadable`
            # (evidence/runtime/packaged-mirror-20261025-054458).
            if not self.state.get('battle_cutscene_paused'):
                self.state['battle_cutscene_paused'] = True
                self.note('pending_transaction_paused_for_a_battle_animation',
                          blocked_by=blockers)
            return False
        self.state.pop('submit_since',None)
        waited=int(self.state.get('transaction_waits',0))+1
        self.state['transaction_waits']=waited
        if waited<=int(self.settings.transaction_waits):
            return False
        self.note('pending_transaction_wait_exhausted',blocked_by=blockers,waited=waited,
                  page=self.state.get('page'),limit=int(self.settings.transaction_waits))
        return True

    def _a_page_that_reads_ends_the_submit_clock(self,page):
        """The submit clock times one unreadable stretch; a page that reads ends it.

        The clock started on the first unreadable page after a submit and was only
        cleared by a *later unreadable page that had nothing pending*. Battles whose
        pages all read never produced one, so the clock of the 20:09 battle was still
        running at 20:56: the first unreadable frame after that battle's loader (the
        "WAVE 1" banner) was judged 2834.7 s into a 180 s budget and the run ended
        with `the_submitted_turn_never_showed_a_page` (live pi-20261125-150822).
        The loader is part of the stretch and does not end it.
        """
        if not page_vocabulary.is_unreadable(page) and not page_vocabulary.is_loading(page):
            self.state.pop('submit_since',None)

    def _submit_transition_wait(self,blockers):
        """A submitted turn is loading, and the clock -- not a count -- says when to give up.

        The page is unreadable for as long as the batch is animating.  Counting waits
        makes the budget a function of the pacing, which changed under D79; the measured
        transition (see `TRANSITION_BLOCKERS`) is a duration, so the budget is one too.
        """
        now=time.monotonic()
        since=self.state.get('submit_since')
        if since is None:
            since=now
            self.state['submit_since']=now
        limit=float(self.settings.submit_seconds)
        waited=round(now-since,1)
        if waited<=limit:return False
        self.note('pending_submit_wait_exhausted',blocked_by=blockers,waited=waited,
                  page=self.state.get('page'),limit=limit)
        return True

    def _loading_wait(self, page, settings):
        """A scene loader is a duration, not an unreadable page (D120).

        Live `evidence/runtime/packaged-mirror-20261024-122522` sat on the loader for
        100 s listening to the no-progress budget and then ended a healthy run
        (`the_loop_waited_without_a_new_page`).  The loader has no control to take and
        no name to read, so the honest instrument is a clock: wait, and give up with
        its own name when the clock runs out.  Nothing here is a refusal, so the
        no-progress budget is not charged for it.
        """
        now = time.monotonic()
        since = self.state.get('loading_since')
        if since is None:
            since = now
            self.state['loading_since'] = now
        waited = round(now - since, 1)
        limit = float(settings.submit_seconds)
        if waited > limit:
            # The loader has no control to escalate to and no frame worth keeping: the
            # ending is the clock's, written once through the single ending writer.
            self.note('loading_never_left', page=page, waited=waited, limit=limit)
            self._end_session('the_loading_screen_never_left',
                              waited=waited, limit=limit, page=page)
            return self._result(page, None, False, 'the_loading_screen_never_left')
        self.note('window_loading_wait', page=page, waited=waited, limit=limit,
                  interval_s=settings.transition_interval)
        return self._result(page, None, False, None, waiting=True,
                            pause=settings.transition_interval, transition=True)

    def _settle_incoming_floor_checkpoint(self, page):
        """Publish a native observation fact independently of the next action."""
        if page=='MAP' and self.store is not None and not self.settings.observe_only:
            from ..run_wiring import observe_map_checkpoint
            proof=frame_file(self.directory)
            try:
                checkpoints=observe_map_checkpoint(self.store,self.run_id,proof) if proof else []
            except (OSError,ValueError,KeyError,TypeError) as error:
                checkpoints=[]
                self.note('floor_checkpoint_unverified',reason=str(error),input_sent=False)
            for event in checkpoints:
                self.note('run_ledger_event',kind=event.kind,floor=event.floor,
                          evidence=str(proof),input_sent=False,source='incoming_native_map')

    def _incoming_handoff(self, page, record):
        """A requested fresh-page handoff precedes every candidate or view input."""
        if not self.settings.stop_page or page!=self.settings.stop_page:
            return None
        if self.store is not None and not self.settings.observe_only:
            if settle_entry_successor(self.store,self.run_id,page=page,
                                      proof=frame_file(self.directory)):
                self.note('entry_successor_observed',page=page,input_sent=False)
        self._settle_battle_submission(page)
        stopped=self._record(page,record,str(frame_file(self.directory)),[],None,
                             'stop_page_reached')
        self.artifacts['steps'][-1].update(passed=not page_vocabulary.is_unreadable(page),
                                          page_after=page,handoff=True)
        self.note('window_stop_page',page=page,input_sent=False,incoming=True)
        return self._result(page,None,False,stopped,done=True)

    def _startup_handoff(self, record):
        """Every fresh startup observation reaches the same owner before dungeon reconciliation."""
        service=self._service_handoff(record)
        if service is not None:return service
        login_entry=self.state.get('login_input_entry')
        if (login_entry is not None and record.get('scene')=='HOME'
                and record.get('image_sha256') not in (None,login_entry['observation'].get('image_sha256'))):
            login_entry.update(passed=True,page_after=record['scene'],
                               successor_frame=record.get('frame'),stopped=None)
            self.note('login_successor_observed',before=login_entry['frame'],after=record.get('frame'),
                      page='HOME',business_pending_preserved=True,input_sent=False)
            self.state.pop('login_input_entry',None)
        if (login_entry is not None and not self.settings.observe_only
                and record.get('scene') in ('TITLE','UNKNOWN','LOADING','CONNECTING')):
            remaining=min(self.startup_deadline or 0,self.deadline or float('inf'))-time.monotonic()
            if remaining>0:
                self.note('login_response_wait',page=record['scene'],frame=record.get('frame'),
                          remaining_seconds=round(remaining,2),input_sent=False,
                          business_pending_preserved=True)
                return self._result(record['scene'],None,False,None,waiting=True,
                                    pause=min(1.5,remaining),transition=True)
        if record.get('scene')=='TITLE':
            if login_entry is not None and not self.settings.observe_only:
                reason='login_response_not_observed_before_deadline'
                self._record('TITLE',record,record.get('frame'),[],None,reason)
                self._end_session(reason)
                return self._result('TITLE',None,False,reason)
            return self._resume_login(record)
        return None

    def _service_handoff(self,record):
        """One known Close per invocation; reconcile before any domain action."""
        from ...screen import service_notice
        from ...screen.unknown_exploration import Exploration,NavigationOutcomeUnproven
        notice=service_notice.from_record(record)
        path=self.store.path.parent/'user-service-navigation.json' if self.store is not None else None
        if notice is None and (path is None or not path.exists()):return None
        def stop(reason):
            self._record(record['scene'],record,record.get('frame'),[],None,reason)
            self._end_session(reason)
            return self._result(record['scene'],None,False,reason)
        if self.settings.observe_only:return stop('observe_only')
        if notice:
            self.note('server_notice_observed',notice=notice,frame=record.get('frame'),
                      image_sha256=record.get('image_sha256'),input_sent=False,
                      business_pending_preserved=True)
            ending=service_notice.STOP_REASONS.get(notice['kind'])
            if ending is not None:return stop(ending)
        if path is None:return stop('service_notice_requires_durable_navigation')
        lane=Exploration(path,path.parent.parent/'build/learning-review/transitions',
                         'service-navigation',candidate_provider=service_notice.close_candidates,
                         successor_check=service_notice.dismissed_successor)
        if lane.data.get('pending') is not None:
            pending=lane.data['attempts'][lane.data['pending']]
            if pending.get('dispatch_confirmed') and not service_notice.dismissed_successor(record,record['scene']):
                reads=self.state.get('service_notice_settle_reads',0)
                if reads<2:
                    self.state['service_notice_settle_reads']=reads+1
                    self.note('service_notice_successor_reread',attempt=reads+1,
                              frame=str(frame_file(self.directory)),input_sent=False)
                    return self._result(record['scene'],None,False,None,waiting=True,pause=.75)
            # An SDK timeout may have delivered input: only independent positive
            # outcome can settle that attempt; never resubmit it on restart.
            try:outcome=lane.finish(frame_file(self.directory),record['scene'])
            except NavigationOutcomeUnproven:
                return stop('service_notice_dispatch_outcome_unproven')
            self.note('service_notice_navigation_reconciled',**outcome,input_sent=False,
                      business_pending_preserved=True,server_availability_proven=False)
            self.state.pop('service_notice_settle_reads',None)
        if notice is None:return None
        if self.exploration is not None and self.exploration.data.get('pending') is not None:
            return stop('service_notice_waits_for_pending_navigation')
        if not notice['complete']:return stop('service_notice_control_incomplete')
        episode=str(self.directory.resolve())
        candidate=lane.choose(record,frame_file(self.directory),episode=episode)
        if candidate is None:return stop('service_notice_repeated_after_close')
        plan=plan_step('UNKNOWN_DIALOG',controls={'unknown_dialog.close':candidate['box']})
        self._page_checkpoint(record, plan)
        self._record('UNKNOWN_DIALOG',record,record.get('frame'),[],plan,plan['reason'])
        entry=self.artifacts['steps'][-1]
        entry.update(action='click',stopped=None,handled_retry=True)
        admission=self._admit_capacity('plan',('click',plan['target']))
        refreshed=self._capacity_reobserve(admission,entry,plan)
        if refreshed is not None:return refreshed
        x,y,w,h=plan['target'];delay=random.randint(350,750)
        point=(random.randint(x+w//4,x+max(w//4,w*3//4-1)),
               random.randint(y+h//4,y+max(h//4,h*3//4-1)))
        index=lane.reserve(frame_file(self.directory),candidate,point,delay,episode=episode)
        self.note('window_intent',page=plan['page'],reason=plan['reason'],target=plan['target'],
                  click_point=list(point),delay_ms=delay,frame=str(frame_file(self.directory)),
                  image_sha256=record.get('image_sha256'),input_sent=False)
        self.device.click(*point)
        entry.update(clicks_sent=1,input_sent=True)
        self.artifacts['clicks_sent']+=1;self.state['step']+=1
        self.artifacts['last_step_sent']=True;self.artifacts['input_at']=time.monotonic()
        lane.acknowledge(index)
        self.note('service_notice_close_sent',frame=str(frame_file(self.directory)),
                  input_sent=True,business_pending_preserved=True)
        time.sleep(delay/1000)
        return self._result('UNKNOWN_DIALOG',plan['target'],True,None,waiting=True)

    def _resume_login(self, record):
        """Title foreground owns login; unfinished dungeon intents stay intact."""
        token=flows.token_of(record.get('ocr'),record.get('size'),flows.flow('finish_launch')[1])
        if self.settings.observe_only:
            stopped=self._record('TITLE',record,record.get('frame'),[],None,'observe_only')
            return self._result('TITLE',None,False,stopped,done=True)
        if token is None:
            return self._result('TITLE',None,False,None,done=self.settings.observe_only,
                                waiting=not self.settings.observe_only)
        attempts=self.state.get('login_attempts',0)
        if attempts>=2:
            self._end_session('login_start_did_not_change_after_two_attempts')
            return self._result('TITLE',None,False,'login_start_did_not_change_after_two_attempts')
        plan=plan_step('TITLE',controls={'title.start':token['box']})
        self._page_checkpoint(record, plan)
        self._record('TITLE',record,record.get('frame'),[],plan,plan['reason'])
        entry=self.artifacts['steps'][-1]
        entry.update(action=plan['action'],stopped=None,handled_retry=True)
        admission=self._admit_capacity('plan',(plan['action'],plan['target']))
        refreshed=self._capacity_reobserve(admission,entry,plan)
        if refreshed is not None:return refreshed
        self.state['login_input_entry']=entry
        delay=random.randint(350,750);x,y,w,h=inset_box(tuple(plan['target']),.3)
        point=(random.randint(x,x+max(1,w)),random.randint(y,y+max(1,h)))
        self.note('window_intent',page=plan['page'],target=plan['target'],click_point=list(point),
                  delay_ms=delay,reason=plan['reason'],frame=record.get('frame'),
                  image_sha256=record.get('image_sha256'),input_sent=False)
        self.state['login_attempts']=attempts+1
        self.device.click(*point)
        entry.update(clicks_sent=1,input_sent=True)
        self.artifacts['last_step_sent']=True;self.artifacts['input_at']=time.monotonic()
        time.sleep(delay/1000)
        self.artifacts['clicks_sent']+=1;self.state['step']+=1
        if attempts==0:
            self.startup_deadline=min(self.deadline or float('inf'),time.monotonic()+180)
        self.note('login_start_sent',frame=record.get('frame'),attempt=attempts+1,
                  startup_deadline=self.startup_deadline,input_sent=True,
                  business_pending_preserved=True)
        return self._result('TITLE',plan['target'],True,None,waiting=True,pause=1.5,transition=True)
