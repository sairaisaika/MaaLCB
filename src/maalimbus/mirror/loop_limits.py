"""How long and how often: every bound that keeps the loop from waiting or repeating forever."""
from __future__ import annotations

import os
import time

#: pages the loop guard never counts: the guide book advances card by card from the
#: same control, and a battle legitimately alternates Win Rate and START.
LOOP_GUARD_EXEMPT = ('TUTORIAL', 'BATTLE_HUD', 'BATTLE_PLANNING')
#: The loop guard waits for the page's recovery ladder, and the ladder climbs only on
#: failed steps: a press that "passes" for ever never reaches it (live pi-20261210-122117
#: pressed one shop card 1,465 times in 5.5 hours). This many times `loop_guard` ends the
#: run whatever the ladder says. The most any counted plan repeated on one visit to a page
#: in the 122 stored runs of 2026-11-21 to 12-20 is 4 (the fusion panel).
LOOP_GUARD_ABSOLUTE = 4
#: The plan that leaves a shop, and how often one visit may press it: 19 stored visits
#: needed one press, and live pi-20261211-022252 pressed it a second time.
SHOP_LEAVE_REASON = 'leaving_the_shop_is_the_only_budget_safe_input'
SHOP_LEAVE_TRIES = 5
#: the pages that claiming a finished run walks through, in order and back: the run
#: summary, the reward modal it opens, and the modal's own confirm question. The
#: loop guard below starts over whenever the page changes, so a run that hops
#: between these three never repeats a plan on one page and would never be caught;
#: this family counter is what bounds it.
CLAIM_FAMILY = ('RUN_CLAIM', 'RUN_REWARD_DIALOG', 'RUN_REWARD_CONFIRM')
#: plans the loop guard never counts either: an event's story is tapped through from the
#: same panel for as many taps as it has lines (the user's rule, m10140), and that is
#: progress even though the page name does not move. The step budget bounds them, and a
#: tap that stops changing the frame fails on its own.
LOOP_GUARD_EXEMPT_REASONS = (
    'the_check_outcome_is_tapped_through_until_its_control_lights_up',
    'the_skill_check_story_is_tapped_through_until_it_asks',
    'the_event_result_story_is_tapped_to_reveal_its_continue',
    # The pre-battle team page joins the rotation one identity per tap, so the same plan
    # legitimately runs as many times as the loadout still has empty slots (build/
    # window-run93.json tripped on the third join with eight slots still to fill). The
    # step budget bounds it, and the page moves on to the battle once the team is full.
    'team_card_joins_the_next_unpicked_identity',
    # A skill's detail popup is dismissed by tapping the empty board under it, and that
    # tap is progress even though the page name never moves: live window-20261007-014613
    # is the popup, and the run continues from the battle HUD once it is closed.
    'the_skill_detail_popup_is_dismissed_off_the_board',
    # The victory screen's Confirm can take a tap or two while the result animates in,
    # and the page name does not move until it goes: live window-20261007-015542 shows
    # 130 frames of that one page.
    'victory_confirm_clears_the_result_and_carries_the_rewards',
    # Claiming the run summary plays its own reward animation before the page moves, so
    # the same reason repeats a few times without the page name changing.
    'claiming_is_the_only_forward_input_on_the_run_summary',
    # The reward modal's Claim plays the reward split before it closes, so the same
    # reason and the same page name repeat without meaning the tap was lost.
    'the_reward_modal_is_claimed_and_never_given_up',
    # A story cutscene is skipped once per line and can run several frames long, so the
    # same plan legitimately repeats with the page name standing still: live build/
    # window-run-continue-6.json skipped it three times on the way into an event's check
    # page, and the third skip that actually revealed EVENT_CHECK_READY was the one the
    # guard called a repeat and stopped the run on. The step budget bounds it.
    'the_cutscene_is_skipped_to_resume_the_run',
)
#: exempt reasons whose own count of legitimate repeats is larger than `exempt_rounds`.
#: The team page joins one identity per tap and a deployment holds twelve: live
#: pi-20261128-001149 cleared the inherited order on the next run's first battle, joined
#: seven identities in seven taps (each one committed) and stopped on the seventh with
#: `the_exempt_input_repeated_without_progress`. Twelve slots and one spare.
EXEMPT_REPEATS = {
    'team_card_joins_the_next_unpicked_identity': 13,
}
#: the pages whose fight readout (wave/turn) has to move for the step to count.
BATTLE_PAGES = ('BATTLE_HUD', 'BATTLE_PLANNING')
MAP_PROGRESS_CONTROL = (1780, 8, 128, 104)   # the map page's progress button, agent space
FIXED_LAYOUT_PAGES = ('HOME', 'DRIVE', 'THEME', 'REWARD', 'EXPLORATION_COMPLETE')
# D106: the battle and deployment boards are fixed too, and a drag there is not a view
# move -- it grabs a skill or a sinner card and sends it somewhere.  The user reproduced
# exactly that: a skill slot dragged across the board while the loop was trying to submit
# a turn.  These pages get the settle wait and no gesture at all.
FIXED_CONTROL_PAGES = ('BATTLE_HUD', 'BATTLE_PLANNING', 'BATTLE_TIP', 'BATTLE_RESULT',
                       'DEPLOYMENT', 'PRE_BATTLE_TEAM', 'ENCOUNTER', 'REWARD_CARD')
"""Pages whose layout does not scroll or zoom, so viewport gestures are not recoveries."""
SUBMIT_IGNORED_WINDOW_S = 25.0
SUBMIT_IGNORED_ATTEMPTS = 3


def submit_was_ignored(previous_turn, turn, elapsed, *, window=SUBMIT_IGNORED_WINDOW_S):
    """True when a second submit is about to be sent from the turn the first one left.

    The page name cannot answer this: the submit plan expects BATTLE_HUD, BATTLE_PLANNING
    and UNKNOWN, so a board that ignored the click looks exactly like one that accepted it.
    The HUD's own turn counter is read every frame and is the only fact that separates
    them; 25 s is well under the measured 43 s a real turn takes.
    """
    if previous_turn is None or turn is None:
        return False
    return str(turn).strip() == str(previous_turn).strip() and float(elapsed) > float(window)


SETTLE_READ_SECONDS = 0.5
"""The least a read-only step may sleep after an input the loop already sent (D161).

A pause spaces *inputs*; a step that only reads does not need the page interval, but
it must still let the screen move after the click it is reading, so it sleeps until at
least half a second has passed since that click.  Measured on packaged-mirror-20261024-
204450: 29 steps, 190 s, 26 reads and 10 clicks, with ~116 s of the run spent in
pauses paid by steps that sent nothing.
"""
LANDED_INTERVAL = 1.5

READ_LEAD = 0.2
"""Added to a pause that spaces inputs: the framework used to wait this long before every read,
so an input and the next picture stay as far apart as they were."""
"""Spacing after an input whose settle read already named another page.

The page interval (4 s from the input) keeps the loop from pressing one menu twice
while the game has not answered yet. Once the read after the press has named a
different page, that press has been answered: the next step reads the new page again
before it decides anything, so what is left to wait for is that page's own entrance.
Measured on a whole Mirror run (pi-20261201-112320, 2026-12-01): 218 presses outside
battles were answered by a settle read that named another page, and the loop then
slept a median 2.0 s, 6.6 minutes in all, to fill the interval. The read after that
sleep named the same page 210 times; the other 8 were pages still changing, which
the next step's own read meets either way. With this spacing the next press still
comes about 4 s after the last (settle read, the step's own read, the decision and
the press delay), which other MAA projects do in about one. A press that left the
page's name unchanged keeps the full interval.
"""
BATTLE_INTERVAL = 1.5
"""Spacing between the loop's own steps while a battle is on screen (D158).

Measured per battle turn on `packaged-mirror-20261024-201117`: 20.4-27.4 s carrying
three steps, six or seven reads (each 0.6-1.4 s) and, after the submit, a readable
board again in 1.6-1.9 s with **zero** poll rounds.  The rest was the loop's own
input spacing, applied three times a turn at the page interval.  A battle board is
not a page whose controls need care (D106/D114: its controls are at measured points),
so it may be walked at this spacing while every other page keeps the caller's.
"""
DEEP_STEP_SECONDS = 60.0
MIN_STEP_SECONDS = 20.0   # D165: below this tail the loop ends itself
REUSE_LIMIT = 1   # one re-send of a refused target, not `tries` (D204)
MIN_SETTLE = 1.5
# D166: the whole attempt is bounded, not each rung.  Measured 2026-10-24 22:07: three
# recovery rows took 100.7 s of 251.5 attributed seconds, and the last attempt ran 91 s
# with no journal line before the no-progress watch ended the run.
RECOVERY_SECONDS = 45.0
RECOVERY_LADDER = (
    ('pinch_out', 'the_view_is_pinched_out_so_the_page_shows_all_of_itself'),
    # Order is evidence, not taste.  A stop spends the rungs in order and most stops never
    # get past the second one (274 recoveries in the retained archive: rung 0 spent 157
    # times, rung 1 seventy-seven, rungs 2-5 three to sixteen times each), so the front of
    # this tuple is what the engine actually tries.  Measured on `evidence/runtime/
    # packaged-mirror-*` (2026-10-23): on MAP `drag_down` changed what the reader could see
    # 18 times of 72, while `drag_up` changed it 14 of 14 and `pan_left` 7 of 8.  The weak
    # rung therefore sits behind the strong ones instead of in front of them.
    ('drag_up', 'the_page_is_dragged_on_towards_its_later_rows'),
    ('pan_left', 'the_page_is_wider_than_the_viewport_and_is_panned_back_towards_its_start'),
    ('pan_right', 'the_page_is_wider_than_the_viewport_and_is_panned_on_towards_its_end'),
    ('drag_down', 'the_page_is_dragged_back_towards_its_first_rows'),
    # `wait` stays last whatever the numbers say: it is the settle round, not a gesture.
    ('wait', 'the_page_is_given_one_more_round_to_settle'),
)
"""What a step that did not land gets before the run is allowed to end.

Every rung moves the viewport and presses no game control, so the ladder is safe on
a page whose layout the reader does not know yet. ``_recover`` spends one rung per
stop, and the run ends only once the ladder is spent for that stop.
"""


def map_stop_reason(*, tried, attempts):
    """Which map failure happened: nothing to read, or nothing accepted.

    A frame with no candidate means the reader missed a node and waiting is the
    cure. A floor that refused every click it was given means the page itself
    would not step -- live ``evidence/runtime/packaged-mirror-20261021-202503``
    sent seven inputs to ringed, chevron-marked and ``?`` nodes that all left the
    page identical while the gear button moved 228 435 pixels -- and calling that
    `no_candidate_node_observed` sends the next run after the reader instead.
    """
    return ('map_clicks_had_no_effect' if tried and attempts
            else 'map_candidates_not_observed_yet')


def stall_watchdog(heartbeat_of, *, limit, on_stall, every=5.0, rounds=None,
                   probe=None, sleep=time.sleep, exit=os._exit, alive=None):
    """End a process that has stopped producing frames.

    ``heartbeat_of`` returns the monotonic stamp of the newest frame. A recognition
    call that never returns cannot be recovered by any gesture -- live run
    pi-20261015-191205 wedged in one at 19:16:07 and sat silent for twelve minutes
    with no frame, no event and no result -- so the loop is watched from outside it
    and the process ends itself loudly rather than hanging. ``rounds`` bounds the
    watch so a test can run it without arranging a real hang.

    ``alive`` is how the watch learns that the run it protects is over. A watch is a
    daemon thread, so it keeps ticking after ``MirrorRunner.run`` has returned and
    the process has moved on to other work -- and ``exit(4)`` cannot be scoped to a
    run. Measured 2026-10-23: one finished run's watch ended the *test suite* 5.7 s
    after the last test passed (exit 4, no summary, twice). A watch that outlived
    its run must retire, because the only ending it may write is the ending of the
    run that is still in flight.
    """
    from ..screen import stillness as _stillness
    looked = 0
    grace = 0
    while rounds is None or looked < rounds:
        if alive is not None and not alive():
            return looked
        sleep(every)
        looked += 1
        if alive is not None and not alive():
            return looked
        if time.monotonic() - float(heartbeat_of()) > limit * (1 + grace):
            # One bounded re-read is the only honest source for `probe_changed`: a
            # static screen that still answers a re-read is alive, one that answers
            # nothing is frozen.  Without a probe the answer stays `None`, which the
            # classifier treats as "no evidence", never as "dead".
            changed = probe() if probe is not None else None
            try:
                record = on_stall(probe_changed=changed) or {}
            except TypeError:
                record = on_stall() or {}
            verdict = _stillness.should_exit(
                action=record.get('stillness_action', _stillness.STOP),
                grace_used=grace)
            if not verdict['exit']:
                # A static interstitial or an alive page buys one more window; the
                # bound is explicit so a real wedge still ends the process.
                grace = verdict['grace_used']
                continue
            exit(4)
    return looked


# A task torn down mid-run releases the controller binding it owned.  MaaFW then
# answers a click with `controller not found [req.controller_id=]` and the Python side
# blocks inside the native call -- live run `packaged-mirror-20261024-010918` froze
# there for six minutes, with no journal line and no watchdog.  ``controller.id`` still
# read non-empty, so the door is closed from the inside (D82) rather than guessed from
# the outside.
# A pending receipt/submit nobody can read is its own ending (D96): the page is
# unreadable, so no reader can close the transaction, and the generic wait budget
# spends the run before saying so.
PENDING_TRANSACTION_UNREADABLE = 'the_outcome_of_a_pending_transaction_is_unreadable'
SUBMIT_TRANSITION_UNREADABLE = 'the_submitted_turn_never_showed_a_page'
# One blocker is a transition, not a stall: a deployment input the loop submitted is
# pending exactly until the battle page shows the party count.  Measured across the
# retained archive (2026-10-24): 190 transitions after
# `start_button_submits_the_assigned_turn` named a page in median 27 s and p90 54 s,
# the slowest in 143.9 s, and six never named one.  A count of three waits would have
# ended a run the game was still loading (D96 used 3), so this class is bounded by the
# clock instead, at a number above the measured maximum.
TRANSITION_BLOCKERS = ('deployment_transaction',)
TRANSITION_KEYS = ('pending', 'submit_pending')
SUBMIT_TRANSITION_SECONDS = 180.0


def transition_pause(interval, seen, *, ceiling=4.0):
    """How long to pause after the nth poll of one transition (D128).

    `interval` is the measured short poll (1.0 s); the pause doubles per wait and stops
    at `ceiling`, because a longer animation is still a duration and not a page.
    """
    try:
        count = max(0, int(seen))
    except (TypeError, ValueError):
        count = 0
    pause = float(interval) * (2.0 ** min(count, 3))
    return round(min(float(ceiling), pause), 2)


def _is_transition_blocker(name):
    """A pending card on the *deployment* transaction is a submitted turn, not a stall.

    The blocker label is built from the transaction's own name when it has one
    (`Deployment_transaction.pending`) and from its class otherwise
    (`deployment_transaction.submit_pending`), so the test is on the two halves.
    """
    text = str(name or '').lower()
    owner, _, key = text.partition('.')
    return owner == 'deployment_transaction' and key in TRANSITION_KEYS


MAP_HEADER_UNIDENTIFIED = 'the_map_header_was_read_but_the_theme_pack_was_not'
# How many destinations a map that cannot be named may be walked by.  One was not
# enough: a floor needs several hops and the first blind click often lands on a node
# that does not move the party (evidence/runtime/packaged-mirror-20261025-034220).
BLIND_MAP_STEPS = 3
MAP_PARTY_CACHE_SECONDS = 60.0
BINDING_GONE_AFTER_A_TORN_TASK = 'the_controller_binding_was_released_when_the_task_was_torn_down'
# D104: the picture never changed across the whole read budget, so the app (not the
# page, and not the plan) is what stopped.  Naming it separately is what lets the next
# attempt tell a frozen device from a page the loop does not know.
STILL_FRAME_REASON = 'the_screen_never_changed_and_no_input_was_sent'
#: The unrecorded look during a battle's animation: how often, and how long one wait
#: lasts before the loop takes a stored read again.
PEEK_INTERVAL = 0.5
PEEK_WAIT_SECONDS = 6.0
CONTROLS = ('enter', 'battle', 'start', 'confirm', 'cancel', 'select', 'proceed', 'refresh',
            'leave', 'continue', 'accept', 'refuse', 'close', 'next', 'skip', 'claim', 'to window')
BATTLE_UNREADABLE = 'the_battle_stayed_unreadable'
#: How many extra 30 s windows a battle board with a changing picture earns (wiki 9.3.18).
BOARD_EXTENSIONS = 3
#: How long the generic per-page press memory (state['clicks']) is kept.
CLICK_MEMORY_SECONDS = 60.0
#: How long the battle's own buttons (battle_chrome: the framed gear, with or without
#: MAX) keep an unreadable fight alive.  The longest stored resolution between two
#: named boards is under a minute; four minutes bounds a fight whose OCR never returns.
BATTLE_CHROME_SECONDS = 240.0
# D217: a fight whose animation never gives the board back is its own ending.
# D218: a screen that repeats its pixels is the emulator, not a phase of the game.
FROZEN_PICTURE = 'the_emulator_stopped_producing_new_frames'
# D219: how many windows a frozen picture may have before the run ends.
FROZEN_WINDOWS = 1
CUTSCENE_UNREADABLE = 'the_battle_animation_never_returned_to_the_board'


def looks_like_transition(record):
    """Is this frame an animation rather than a page the loop should answer?

    A transition is *empty of meaning*: a few fragmentary reads (damage numbers, half a
    word from a cutscene caption) and not one control.  A page this reader does not know
    yet still prints its buttons, so it stays a page and keeps the unknown budget.
    """
    texts = [str(t.get('text') or '') for t in (record.get('ocr') or [])]
    words = [t for t in texts if any(ch.isalpha() for ch in t)]
    if len(words) > 6 or len(texts) > 24:
        return False
    lowered = ' '.join(texts).lower()
    return not any(control in lowered for control in CONTROLS)


def hard_presses(progress):
    """How many presses of Hard a difficulty record still waits for (old records: one)."""
    pending = progress.get('pending')
    return int(pending.get('attempts') or 1) if pending else 0


#: A mismatch is read this many more times before the run goes on (player, 2026-12-10).
MISMATCH_REREADS = 2
#: Seconds between presses sent in one step (the rest of a saved deployment order).
BURST_GAP = 0.45
#: Seconds before a page one look could not prove is looked at again: a fade or a row of
#: cards sliding in needs time, not only another frame.
REREAD_PAUSE = 1.0
#: How often one run may press Hard on the floor-1 pack page before it stops by name.
HARD_SWITCH_ATTEMPTS = 2


def map_refusal_streak(state, emit):
    """Count consecutive refused map clicks and name the un-resumed case once.

    A refused click has two very different causes and the frame cannot tell them apart:
    the candidate was wrong, or the exploration was never resumed.  One device settled
    it -- before `entry -> Enter -> Dungeon Progress -> Resume` nine clicks moved
    nothing (300..2000 px of animation), and the first click after the resume opened the
    node panel (107860 px).  Naming the second case at three refusals keeps a run from
    looking like a reader defect; `accepted` resets the streak.
    """
    streak = int(state.get('map_refused_streak') or 0) + 1
    state['map_refused_streak'] = streak
    if streak == 3:
        emit('map_clicks_refused_while_the_exploration_may_be_unresumed', streak=streak,
             detail='a resumed exploration answers the first click; a run that is still '
                    'in progress but not resumed refuses all of them')
    return streak


#: How many refused map clicks the ladder may answer before the run considers the
#: exploration un-resumed.  The old rule was one, and live run
#: packaged-mirror-20261024-040640 shows what that costs: one refused click opened
#: the progress panel, the panel left the exploration, the entry dialog resumed it,
#: and the next click was refused exactly as before -- a 70 s round trip that never
#: spent a single ladder rung.  `map_refusal_streak` already names the third refusal
#: as the un-resumed case, so the panel waits that long too.
MAP_ESCAPE_REFUSALS = 3


def map_escape_wanted(state):
    """Whether the map's progress control should be offered instead of a node.

    The panel is a real answer for a map that refuses every node -- the 2026-10-23
    05:38 run needed it after nine refusals -- but it is the *last* answer, not the
    first: it costs a page change, an entry dialog and a fresh resume, while one
    ladder rung costs a gesture on the same screen.
    """
    return int(state.get('map_refused_streak') or 0) >= MAP_ESCAPE_REFUSALS


def battle_progress(state, signature, *, rounds, frame=None, read_only_refresh=False):
    """Whether this battle round shows progress, and if not, what that justifies.

    A guard that cannot see progress must not claim its absence.  Live run
    ``packaged-mirror-20261022-014748`` stopped a healthy fight with
    ``battle_progress_stalled`` because the OCR on that theme's HUD returns the ``WAVE``
    and ``TURN`` captions and no values (frames 0050-0058), so ``(None, None)`` was the
    signature on every round and looked perfectly static.  An unread signature is
    therefore not a stall: it is counted separately, and only a long blind stretch is
    handed to the recovery ladder -- which can change the screen -- instead of ending
    the run.

    Returns ``'progress'``, ``'stalled'`` or ``'blind_long'``.
    """
    # A storage-only reread replaces an unsent proposal, not a failed battle
    # action. Keep its existing count; a genuinely changed turn still resets
    # below. The capacity reread budget and task deadline remain independent.
    if read_only_refresh and signature == state.get('battle_sig'):
        return 'progress'
    if signature == (None, None):
        # D100: an unread signature is not evidence either way, so the frame stands in
        # for it.  The live HUD after D99 (packaged-mirror-20261024-063942) reads the
        # WAVE caption and no values at all, and a fight where the numbers are
        # unreadable but the screen keeps moving is a fight that is going somewhere.
        if frame is not None and frame != state.get('battle_frame_sig'):
            state['battle_frame_sig'] = frame
            state['battle_blind'] = 0
            state['battle_sig'], state['battle_rounds'] = signature, 1
            return 'progress'
        state['battle_blind'] = state.get('battle_blind', 0) + 1
        state['battle_sig'], state['battle_rounds'] = signature, 1
        if state['battle_blind'] > max(rounds * 4, 12):
            return 'blind_long'
        return 'progress'
    state['battle_blind'] = 0
    # ``WAVE 0/x`` is the gap between waves: the turn number cannot advance until the
    # next wave spawns, so an unchanging HUD there is the fight running, not stopping.
    # Live ``build/wr2.png`` shows that gap with the attack animation already playing.
    wave = signature[0] or ''
    if wave.replace(' ', '').startswith('0/'):
        state['battle_sig'], state['battle_rounds'] = signature, 1
        return 'progress'
    if signature == state.get('battle_sig'):
        state['battle_rounds'] = state.get('battle_rounds', 0) + 1
    else:
        state['battle_sig'], state['battle_rounds'] = signature, 1
    return 'stalled' if state['battle_rounds'] > rounds else 'progress'


# How many consecutive waiting steps are tolerated before the loop ends itself.
WAIT_LIMIT = 40
# How many reads a sent deployment input may stay unverified before the run names it
# instead of ending on the first one (D116: live `packaged-mirror-20261024-105501`).
DEPLOYMENT_PENDING_WAITS = 4


def wait_decision(waited, *, limit=WAIT_LIMIT):
    """What a waiting step does: report every fifth, end once the limit is passed.

    Extracted so the rule can be tested without building a frame sequence that
    never changes page: the behaviour is a decision, not a side effect.
    """
    if waited > limit:
        return {'note': True, 'stop': True,
                'reason': 'the_loop_waited_without_a_new_page'}
    return {'note': waited % 5 == 0, 'stop': False,
            'reason': 'a_waiting_step_is_still_a_step'}
