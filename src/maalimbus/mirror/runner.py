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
import hashlib
import json
import os
import random
import threading
import time
from pathlib import Path
from typing import Protocol, runtime_checkable

import cv2
import numpy as np

from ..evidence.documents import write_document
from . import session_flow as flows
from ..screen.anchor import reread_allowed
from ..mirror_map import map_dispatch
from ..device.native_gestures import frame_coordinates,map_pinch
from ..screen.pages import kind_of, ladder_for, recovery_for, superseded_click
from ..report.player_log import step_line
from ..screen import pages as page_vocabulary
from ..screen.anchors import evaluate
from .event_vision import (best_check_choice, check_box, check_stage, choice_options,
                           gift_hints, odds_scores, preferred_choice)
from ..gifts.floor_gift_transaction import RECEIPT_SUCCESSOR_PAGES, receipt_owed
from ..gifts.gift_plan import load as load_gift_plan, wanted as wanted_gifts
from .grace_vision import available_starlight, plan_purchases
from ..common.jobs import bounded_limit, call_with_a_deadline, dispatch, screencap, wait_job, wait_task
from ..mirror_map.map_progress import MapProgress
from ..mirror_map import map_vision
from ..mirror_map.map_vision import (
    edge_target,NODE_BADGE_TEMPLATE, adjacent_to, cyan_step_boxes, map_clicks, map_header,
                         gold_marks, movement_between)
from ..screen.overlay_vision import carousel_dots, page_turn_arrows
from ..reward.reward_vision import (GIFT_COUNTER_BAND, counter_state,
                            gift_cards, select_ready)
from .run_wiring import (earned_its_payout, entry_visit_over, expire, reconcile, settle, settle_entry_successor,
                         start_run_state)
from ..shop.shop_vision import currency as shop_currency, offers as shop_offers
from ..shop.shop_vision import (SHELF_PRICE_FAINT_FLOOR, shelf_tokens,
                          wanted_offers)
from ..shop.shop_settings import CARRY_CAP_COINS, carry_cap_for_visit
from ..team.team_vision import (CARD_COUNT, assignment_numbers, card_states, participants,
                            selected_saved_team, saved_team_header)
from ..screen.vision import Text, inset_box, node_preview
from ..device import click_trace
from .window import (ANY, CLICK, NODE, SWIPE, WAIT_PAGES, TURN_REREADS, plan_step, resolve_overlay,
                     step_result)

#: repository root: the loop resolves the pipeline, the anchors and the templates
#: relative to it, never relative to the caller's cwd (a Maa agent's cwd is not
#: the repository).
from ..common.runtime_paths import ROOT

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

#: the observation pipeline ``prepare()`` writes; the window drives these nodes and
#: an agent action registers the matching custom recognitions/actions.
PIPELINE = {
    'WindowMapObserve': {
        'recognition': 'DirectHit', 'action': 'Custom',
        'custom_action': 'limbus_map_observe',
        'max_hit': 1, 'next': [], 'on_error': [],
    },
    'WindowBattleObserve': {
        'recognition': 'DirectHit', 'action': 'Custom',
        'custom_action': 'limbus_battle_observe',
        'max_hit': 1, 'next': [], 'on_error': [],
    },
    # Mirror menu card: the recognition owns the click box, so the window never
    # invents a coordinate for the dungeon entry.
    'MirrorDrive': {
        'recognition': 'Custom', 'custom_recognition': 'limbus_scene',
        'custom_recognition_param': {'scene': 'DRIVE', 'token': 'mirror_menu',
                                    'roi': [.23, .25, .46, .55]},
        'action': 'Click', 'target': True, 'post_delay': 1000, 'max_hit': 1,
        'next': [], 'on_error': [],
    },
}

#: the pages whose fight readout (wave/turn) has to move for the step to count.
BATTLE_PAGES = ('BATTLE_HUD', 'BATTLE_PLANNING')


def _defaults():
    """The window's argparse defaults, in one place.

    The CLI builds its namespace from this mapping and its help text from the
    parser below, so a default is edited once rather than twice.
    """
    return {
        'steps': 1, 'rounds': 3, 'unknown_rounds': 30, 'battle_rounds': 8,
        # A *complete* run is five verified floors, a claimed payout and a return to the
        # lobby; ``steps``/``rounds`` bound one window and never count runs. Zero means the
        # player did not name a number and the window walks until another bound stops it.
        'run_count': 0,
        'interval': 4.0, 'map_tries': 8, 'page_tries': 3, 'team': 5,
        # D79: how long to hold still on a page the reader could not name.  The step
        # interval is 4 s, but a read costs 2.07 s and the chance that the *next* read
        # names the page does not improve with waiting: measured over 413 unknown-page
        # episodes in 154 retained runs, it is 12% after 4 s, 23% after 8 s, 36% after
        # 12 s, 23% after 20 s and 28% after 40 s -- flat, so waiting is latency and not
        # patience.  A fifth of a second under one read keeps the cadence below the cost
        # of the sample it precedes.
        #
        # D183: but a read is a *read*, and the episode is now clocked (D163), so the pace
        # decides how many reads one unreadable stretch costs.  Measured over the 142
        # unknown-page inputs of the current era: median 8 reads per input, p90 27, i.e.
        # 8 polls of a page that resolves on the game's schedule either way.  At 3 s the
        # same 20 s clock spends six reads instead of thirteen, and D79's flat curve is
        # why nothing is lost by asking less often.
        'unknown_interval': 3.0,
        'battle_phase_interval': 3.0,
        # D110: a transition is a duration, not a number of rounds.  Measured over 190
        # transitions after a submitted turn: median 27 s, p90 54 s.  The page interval
        # (4 s) spends that window asleep, while one read costs ~1.2 s.
        'transition_interval': 1.0,
        'transition_seconds': 90.0,
        # D186: the clock is the primary bound (D110), but a bound must not depend on a
        # clock alone -- a starved or jumped monotonic (tests, a suspended process) turns
        # the same branch into an unbounded loop.  The unknown episode already carries two
        # bounds (D163); this is the transition's second one, high enough to never fire
        # before the clock in practice: at the 4 s ceiling 40 rounds is 160 s.
        'transition_rounds': 40,
        'cutscene_seconds': 90,
        'unknown_seconds': 20.0,
        # D59: how many times one step may be retried after a read did not come
        # back.  Bounded, not a loop: after these the run ends with the read's own
        # reason, which is the ending it used to reach on the first failure.
        'read_retries': 2,
        # D104: how many consecutive reads may hand back the *same picture* before the
        # device is called frozen.  Measured on `packaged-mirror-20261024-072236`: 97
        # reads, **one distinct frame**, 48 clicks sent at it, and the run ended on the
        # caller's clock -- the loop was pressing a screen that never changed.
        'still_frames': 10,
        # D60: how many *consecutive* live settle reads may fail before the step stops
        # asking.  The page budget below bounds rounds that produced a frame and did
        # not change it; a read that never came back is a different event -- a device
        # that failed once usually fails again, and thirty of them at the read window
        # is nine hundred seconds of a four hundred second budget.  A frame that is
        # merely loading recovers within a round or two, which is what this covers.
        'unreadable_rounds': 2,
        # How long a page nobody can read may be waited on while a transaction is open
        # (D96).  The generic wait budget is forty loop steps, which spent a whole run
        # before it said anything on `packaged-mirror-20261024-053406`.
        'transaction_waits': 3,
        'submit_seconds': 180,
        # A wedged recognition never returns, so the loop is watched from outside it:
        # with no new frame for this many seconds the process ends itself loudly
        # instead of sitting silent (live run pi-20261015-191205, 19:16:07).
        'stall_seconds': 300.0,
        # How many viewport gestures a step that did not land may spend before the run
        # ends. The default is the whole ladder; zero leaves the whole mechanism off.
        'recovery_tries': len(RECOVERY_LADDER),
        # The starting gifts' system. With `gift_from_team` it is only the fallback for a
        # team that has no system: each run asks its own team (`_starting_gift_systems`).
        'gift_keyword': 'bleed', 'gift_from_team': False,
        'gift_plan': 'assets/resource/base/gift-plan.json',
        'gift_search': 'refuse', 'shop_refreshes': 2,
        'shop_policy': 'manual', 'shop_reserve_coins': 500,
        'shop_skill_mode': 'off',
        # 'recipes': before leaving a shop, fuse what the game lists as an available
        # recipe (fusion_vision). 'keyword': also look under the team's first keyword
        # when no recipe is listed (keyword fusion, being built 2026-11-29: so far it
        # only chooses the keyword, records the lit gift list and closes). 'off': never
        # open Fuse Gifts.
        'shop_fusion': 'recipes',
        'shop_carry_cap_coins': CARRY_CAP_COINS,
        'battle_assignment':'win_rate', 'loop_guard': 3, 'claim_tries': 6,
        'exempt_rounds': 6,
        'observe_only': False, 'stop_page': None, 'grace_budget': 60, 'grace_auto': False,
        # Each grace's level as "card:level" pairs (1-based card; 1 is +, 2 is ++), and
        # the most starlight a run may take from the owned stock past its allowance.
        'grace_levels': '', 'grace_stock': 0,
        # Refresh a shop only while the refresh is free.
        'shop_free_refresh_only': False,
        'observe_page': False, 'defeat_tries': 2, 'defeat_accept': False,
        'graces': '1,3,5,6,8', 'map_points': '', 'flow': None, 'flow_timeout': None,
        'after_flow': False, 'swipe': None, 'click_box': None, 'label': 'one_shot_click',
        'run_store': None, 'report': None, 'address': '', 'binary': None, 'adb': None,
        'input_method': None, 'authorize': '',
    }


class Settings:
    """A settings bag: named attributes, an argparse namespace or a mapping.

    Anything the caller leaves out keeps the CLI's default, so a fake-device test
    only has to name what it cares about.
    """

    def __init__(self, source=None):
        object.__setattr__(self, '_values', dict(_defaults()))
        if source is not None:
            self._values.update(_overrides(source))
        from ..shop.shop_skill_policy import SKILL_MODES
        if (self._values['shop_policy'] not in ('manual','learned') or
                self._values['shop_skill_mode'] not in SKILL_MODES or
                self._values['shop_fusion'] not in ('recipes','keyword','off') or
                type(self._values['shop_refreshes']) is not int or not 0<=self._values['shop_refreshes']<=5 or
                type(self._values['shop_reserve_coins']) is not int or not 0<=self._values['shop_reserve_coins']<=500 or
                type(self._values['shop_carry_cap_coins']) is not int or not 0<=self._values['shop_carry_cap_coins']<=3000):
            raise ValueError('Invalid bounded shop settings')
        if type(self._values['run_count']) is not int or not 0 <= self._values['run_count'] <= 50:
            raise ValueError('Invalid bounded mirror run count')
        # D60: a read budget is a small number of consecutive losses, never a way to keep
        # asking a dead device; a negative budget would stop the loop before its first read.
        if (type(self._values['unreadable_rounds']) is not int
                or not 0 <= self._values['unreadable_rounds'] <= 30):
            raise ValueError('Invalid bounded unreadable round count')
        # D102: an exemption may repeat, but not forever on one page.
        if (type(self._values['exempt_rounds']) is not int
                or not 1 <= self._values['exempt_rounds'] <= 30):
            raise ValueError('Invalid exempt round count')
        # D104: the frozen-screen budget has to be a real count.
        if (type(self._values['still_frames']) is not int
                or not 1 <= self._values['still_frames'] <= 200):
            raise ValueError('Invalid still frame count')
        # D79: a page the reader cannot name gets its own pacing, and it has to be a real
        # wait (zero would busy-loop the recogniser) inside one step's worth of time.
        if (not isinstance(self._values['battle_phase_interval'], (int, float))
                or isinstance(self._values['battle_phase_interval'], bool)
                or not 0.0 < self._values['battle_phase_interval'] <= 30.0):
            raise ValueError('Invalid battle phase interval')
        if (not isinstance(self._values['unknown_interval'], (int, float))
                or isinstance(self._values['unknown_interval'], bool)
                or not 0.0 < self._values['unknown_interval'] <= 30.0):
            raise ValueError('Invalid bounded unknown-page interval')
        # D110: the transition poll must be shorter than a page wait, and the window it
        # may spend on one transition is a clock, not a count of rounds.
        if (not isinstance(self._values['transition_interval'], (int, float))
                or isinstance(self._values['transition_interval'], bool)
                or not 0.0 < self._values['transition_interval'] <= 30.0):
            raise ValueError('Invalid transition interval')
        if (not isinstance(self._values['transition_seconds'], (int, float))
                or isinstance(self._values['transition_seconds'], bool)
                or not 5.0 <= self._values['transition_seconds'] <= 600.0):
            raise ValueError('Invalid transition window')
        # D96: how long a page nobody can read may be waited on while a transaction is
        # open.  Bounded like every other wait, so a deadlock cannot spend the run.
        if (type(self._values['submit_seconds']) is not int
                or not 1 <= self._values['submit_seconds'] <= 900):
            raise ValueError('Invalid submit transition seconds')
        if (type(self._values['transaction_waits']) is not int
                or not 0 <= self._values['transaction_waits'] <= 40):
            raise ValueError('Invalid bounded transaction wait count')

    def __getattr__(self, name):
        try:
            return self._values[name]
        except KeyError:
            raise AttributeError(name) from None

    def __setattr__(self, name, value):
        self._values[name] = value

    def __getitem__(self, name):
        return self._values[name]

    def get(self, name, default=None):
        return self._values.get(name, default)

    def as_dict(self):
        return dict(self._values)


def _overrides(source):
    if isinstance(source, Settings):
        return source.as_dict()
    if hasattr(source, '_values'):
        return dict(source._values)
    if hasattr(source, '__dict__') and not isinstance(source, (dict, list, tuple)):
        return {key: value for key, value in vars(source).items()
                if not key.startswith('_') and value is not None}
    return dict(source)


def settings(source=None):
    """Normalize settings into the object the runner reads (idempotent)."""
    return source if isinstance(source, Settings) else Settings(source)


# --------------------------------------------------------------------------- the gate


AUTHORIZATION = ROOT / 'build/map-probe-authorization.json'
REGISTRY = ROOT / 'assets/resource/base/anchors.json'
PIPELINE_DIR = ROOT / 'build/window-debug'


def prepare() -> Path:
    """Write the observation pipeline and return the directory it lives in."""
    (PIPELINE_DIR / 'pipeline').mkdir(parents=True, exist_ok=True)
    (PIPELINE_DIR / 'pipeline/window.json').write_text(
        json.dumps(PIPELINE, indent=2) + '\n', encoding='utf-8')
    return PIPELINE_DIR


def authorized(nonce: str) -> bool:
    """Whether the live-input gate grants this nonce."""
    if not AUTHORIZATION.is_file():
        return False
    data = json.loads(AUTHORIZATION.read_text(encoding='utf-8'))
    return (data.get('live_input_authorized') is True and bool(data.get('nonce'))
            and data['nonce'] == nonce)


def granted_nonce():
    """The nonce the live-input gate currently grants, or ``None``.

    A refusal that only says "a grant is required" costs a round: the driver printed
    that and the operator had to go read the file.  The gate already knows the answer,
    so it says it.
    """
    if not AUTHORIZATION.is_file():
        return None
    try:
        data = json.loads(AUTHORIZATION.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if data.get('live_input_authorized') is not True:
        return None
    nonce = data.get('nonce')
    return nonce if isinstance(nonce, str) and nonce else None


# --------------------------------------------------------------------------- device


@runtime_checkable
class Device(Protocol):
    """One screen and one touch surface, whatever is behind them.

    ``screencap`` returns a BGR image already in the 1920x1080 recognition space;
    ``click``/``swipe`` take that same space. The one rule the loop relies on is
    that a sent input has *landed* by the time the call returns -- both Maa and the
    ADB path wait the job out before returning.
    """

    def screencap(self):
        """The fresh frame, BGR, in the 1920x1080 recognition space."""

    def click(self, x: int, y: int) -> None:
        """Tap one point."""

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int) -> None:
        """Drag one point to another over ``duration_ms``."""

    def key(self, code: int) -> None:
        """Press one key by Maa keycode; optional, may raise NotImplementedError."""

    def pinch(self, centre, radius, factor, seconds=0.9) -> None:
        """Close two simulated fingers towards each other; taps nothing."""


MAP_ZOOM_OUT = {'centre': (960, 540), 'radius': 320, 'factor': 0.55, 'seconds': 0.9}
"""The calibrated map pinch-out, in the 1920x1080 recognition space.

``tools/probes/map_zoom.py`` proved this gesture on the live game and the runner sends the
same vector; the tool's one-off nonce is not needed here, because the runner is
already the authorized driver of the run it is pinching for.
"""

RECOVERY_DRAG = (960, 380, 960, 760)
"""The vertical drag a recovery gesture uses, in the same 1920x1080 space."""

_TARGET_LONG_SIDE = int(os.environ.get('MAALIMBUS_TARGET_LONG_SIDE', 1920))

RECOVERY_PAN = (620, 540, 1300, 540)
"""The horizontal pan a recovery gesture uses, in the same 1920x1080 space.

A Mirror Dungeon floor is wider than the viewport: dragging it changed 29272 px on
the live client of 2026-10-22 (``build/t100-swipe-700.png`` versus ``build/t100-s0.png``)
and carried nodes into view that no earlier frame had contained, while the party
stayed where it was.  ``RECOVERY_LADDER`` had drags in one axis only, so a floor whose
last two steps sat off screen looked exactly like a floor with nowhere to go --
which is the shape every stop of that session took.
"""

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


COL_STEP = 190.0   # lattice pitch across a column, measured within single frames
ROW_STEP = 176.0   # pitch between rows; adjacent rows are offset by half a column


def one_step_from(point, cell, *, col=COL_STEP, row=ROW_STEP, slack=0.30):
    """True when `point` is one lattice step from `cell`.

    The floor is a hex lattice.  The pitches are measured, not inferred: taking every
    pair of gold marks inside single frames of
    `evidence/runtime/packaged-mirror-20261022-063646` (298 marks, 120 frames) the
    difference histogram peaks at dx 190 and 100 (half a column) and dy 0 and 180, so a
    walkable neighbour is either the same row one column away or the adjacent row half a
    column away.  Positions must never be taken modulo anything: the map pans, so the
    lattice has no frame-independent origin.
    """
    dx = abs(float(point[0]) - float(cell[0]))
    dy = abs(float(point[1]) - float(cell[1]))
    same_row = dy <= slack * row and abs(dx - col) <= slack * col
    diagonal = abs(dx - col / 2) <= slack * col and abs(dy - row) <= slack * row
    return bool(same_row or diagonal)


# The party can stand against the header: on a fresh floor 1 the torch sits at y about
# 67 of 1080 (build/ob0.png), so a 0.10 top edge excluded the very thing this guard is
# meant to keep and made `party_point` answer None on a page where the dot was visible.
BOARD = (0.0, 0.02, 0.80, 0.88)   # the map is drawn inside these frame fractions


def party_in_board(image, size=None, *, board=BOARD, hud_bottom=0.84):
    """The party reading, refused when it is not on the board.

    `party_point` alone answered (641, 616) on a 1280x720 map frame -- y 616 of 720 is the
    bottom HUD row -- so every measurement built on it (boss distance, line coverage,
    candidate ranking) was measured from the wrong origin (rounds 55-62).  A reading that
    lands in the HUD band or outside the board is not the party; it is a party card.
    """
    point = party_point(image, board=board)
    if not point:
        return None
    width, height = (size if size else (image.shape[1], image.shape[0]))[:2]
    x, y = float(point[0]) / width, float(point[1]) / height
    left, top, right, bottom = board
    if not (left <= x <= right and top <= y <= min(bottom, hud_bottom)):
        return None
    return point


def party_point(image, *, board=BOARD):
    """The party dot inside the board, or None when no reading lands on it.

    `player_of` returns its best-scoring reading even when that reading is the HUD: two
    live frames prove it -- `evidence/runtime/packaged-mirror-20261025-061838/frame-0001.png`
    (1920x1080) and `evidence/runtime/lattice-probe/zoomed2.png` (1280x720) both answer
    `player_of` with the top-right panel, at (1616,82) and (1077,54), while the torch is
    drawn in the middle of the page.  The board gate then refused those points and
    `candidates_of` refused every candidate with them, which is the 0-click stop of
    2026-10-25.

    So the readings are walked in score order and the first one **inside the board** is
    the party; a frame whose every reading is HUD (or that has none) still answers None,
    because a point outside the board is known to be wrong and inventing one costs clicks.
    """
    if image is None:
        return None
    from ..mirror_map.map_node_geometry import occupied_node
    occupied=occupied_node(image)
    if occupied is not None:return tuple(occupied['party'])
    locomotive=map_vision.locomotive_marker(image)
    if locomotive is not None:return locomotive
    height, width = image.shape[:2]
    left, top, right, bottom = board
    try:
        readings = map_vision.player_readings(image, [])
    except (AttributeError, TypeError, ValueError):
        readings = []
    for point in readings:
        if not point:
            continue
        x, y = float(point[0]), float(point[1])
        if left * width <= x <= right * width and top * height <= y <= bottom * height:
            return point
    try:
        fresh = map_vision.party_point(image)
    except (AttributeError, TypeError, ValueError):
        fresh = None
    if fresh:
        x, y = float(fresh[0]), float(fresh[1])
        if left * width <= x <= right * width and top * height <= y <= bottom * height:
            return fresh
    # 灰度几何兜底（D281）：颜色不参与，只在“某节点上方有一枚竖直细长亮块”时成立。
    # 真值依据 evidence/runtime/packaged-mirror-20261025-075711/frame-0002.png（火苗 663,452）。
    try:
        flame = map_vision.party_from_flame(
            image, [item['box'] for item in map_vision.map_clicks(image)])
    except (AttributeError, TypeError, ValueError):
        flame = None
    if flame is not None:
        return flame
    return None

def next_untried(candidates, tried):
    """Index of the first map candidate this page has not already been asked about.

    The map used to click ``candidates[0]`` for ever: `choice_index` starts at 0 and only
    event pages ever moved it, so a rejected node was retried until the page budget ran
    out instead of trying the next one.  Several nodes are usually offered at once (live
    build/t94-now.png has four), and the user's own reading of it is the right one -- try
    the next destination rather than dying on the first.  ``tried`` holds the boxes this
    page already received a click at, and is emptied by the caller when the page changes,
    so a floor that has advanced starts from the best-ranked node again.
    """
    if not candidates:
        return 0
    def box_of(candidate):
        raw = candidate['box'] if isinstance(candidate, dict) else candidate
        return tuple(int(v) for v in raw)

    seen = {tuple(int(v) for v in box) for box in tried or ()}
    for index, candidate in enumerate(candidates):
        if box_of(candidate) not in seen:
            return index
    return 0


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
ONE_READ_SECONDS = 30.0
# A read taken right after a viewport gesture may not spend the whole window: on a
# static page an eight-second silence is the device, not the page.  Measured on
# packaged-mirror-20261024-220736: three `window_recovery` rows held 100.7 s of its
# 251.5 attributed seconds, each one gesture followed by a read that waited out the
# full thirty-second window (D167).
RECOVERED_READ_SECONDS = 8.0
RECOVERED_READ_WINDOW = 20.0
RE_SETTLE_LIMIT_S = ONE_READ_SECONDS   # the settle round's own name for the same rule
"""One page read may not outlive this, whoever asked for it.

Measured live on MuMu (``evidence/runtime/map-live-20261023-175057``, read-only,
``input_sent: false``): reading one 1920x1080 frame through ``WindowMapObserve`` took
0.38-1.02 s per frame, p50 1.00 s, 20 frames in 18.4 s.  30 s is a 30x margin over
that measured p50 and still two orders of magnitude below the 420 s budget it protects.
"""


def _ceiling(deadline, limit, clock):
    """The moment one native call has to be over by: its own window or the caller's.

    One formula for both doors, because the arithmetic drifting between two copies is
    the same class of defect as a rule written twice: ``bounded_read`` protects a page
    read, ``bounded_action`` protects a node action, and neither may extend a window
    its caller already closed.
    """
    own = clock() + float(limit)
    return own if deadline is None else min(float(deadline), own)


def bounded_read(deadline, *, limit=None, clock=time.monotonic):
    """The moment one read has to be over by: the caller's window or the read's own.

    The bound lives here, not at each call site, because the same defect came back
    twice from a site that had been forgotten.  ``7b91b6e`` bounded the settle helper
    and left the inline settle read unbounded, so five runs on 2026-10-23 15:33-16:32
    sat 380 s inside one screenshot and wrote nothing.  ``dea7028`` then bounded
    ``MirrorRunner._observe`` -- the *runner's* door -- while ``MaaObserver.observe``,
    the door ``tools/lux_task.py``, ``tools/reward_task.py`` and the window layer use,
    stayed open.  A read that overruns must fail as a read inside the step that asked
    for it, and that is only true if the clamp sits on the one door every caller
    passes rather than on the callers that remembered.

    The caller's tighter window still wins: this is a ceiling, never an extension.
    """
    limit = ONE_READ_SECONDS if limit is None else float(limit)
    return _ceiling(deadline, limit, clock)


ONE_ACTION_SECONDS = 60.0
"""One pipeline node action may not outlive this, whoever asked for it.

This one is a policy ceiling, not a measurement, and the record says so instead of
implying a measurement: of the 142 retained runs, exactly one ``window_intent``
carries a ``node`` (the only plan that uses one is DRIVE's
``mirror_menu_recognition_owns_the_click_box``), and that row's ISO timestamp cannot
be turned into a duration.  So the number comes from its shape -- an action node is a
click or a short execute -- plus the loop's own ``DEEP_STEP_SECONDS`` (60 s) and the
420 s budget it protects.  The in-flight record added beside it is what will produce
the distribution the next revision of this number needs.
"""


class ActionNodeFailed(RuntimeError):
    """An action node came back and reported failure, so the task is gone (D72).

    Maa torn down the task when the node failed, and the controller behind it stopped
    accepting input while screenshots still answered: measured live twice on 2026-10-23
    (packaged-mirror-20261023-221109 x=966 y=591 and -223237 x=958 y=595), where the next
    click reached the framework as `controller not found [controller_id=]` and the run then
    sat until its budget killed it.  A failed action is therefore an ending: no input may
    follow a task that is gone.
    """

    reason = 'an_action_node_failed_and_the_task_was_torn_down'


class ActionNeverReturned(RuntimeError):
    """A node action did not come back inside its window.

    Raised instead of returning a verdict-shaped dict, because the loop's ending path
    reads ``error.reason``: a wedged action must become a named ending
    (``the_action_node_did_not_finish_inside_its_window``) rather than a step that
    silently spends the budget, which is how five runs on 2026-10-23 died inside a
    read before ``dea7028`` and ``92be12e`` put a bound on the read door.
    """

    reason = 'the_action_node_did_not_finish_inside_its_window'


class ReadNeverReturned(RuntimeError):
    """A page read did not come back inside its window.

    A read that fails is *not* a verdict about the page: it is the same thing as a
    frame the recogniser could not name, which this loop already models as ``UNKNOWN``
    and already spends a bounded budget on.  Before D59 a failed read unwound the whole
    step, so one 30 s emulator hiccup forfeited the rest of a 420 s run -- the bound
    ``dea7028`` added turned a hang into a *stop*, which is the other half of the same
    defect (16 of 51 silent retained runs ended on ``window_no_progress`` with their
    last event a settle read).  Raising a named error lets the settle loop treat it as
    an unproductive round and lets the loop retry the step a bounded number of times
    before it names the ending.
    """

    reason = 'the_page_read_did_not_come_back_inside_its_window'


class ObservationCallbackFailed(RuntimeError):
    """A latched native callback failure is a cause, not an unread game page."""
    reason='native_observation_callback_failed'

    def __init__(self,failure):
        self.failure={k:failure.get(k) for k in ('callback','node','error_type','error')}
        super().__init__(f"{self.failure['error_type']}: {self.failure['error']}")


def bounded_action(deadline, *, limit=None, clock=time.monotonic):
    """The moment one node action has to be over by: the caller's window or its own.

    The read door got its bound in ``dea7028``/``92be12e``; this is the same rule for
    the action door, which stayed on the run-wide deadline: ``MirrorRunner.step``
    passed ``run_node(tasker, plan['node'], self.deadline)``, so one wedged action
    could sit inside the budget exactly like the read that motivated D37 -- and no
    watchdog could name it, because only reads stamped ``artifacts['reading']``.
    """
    limit = ONE_ACTION_SECONDS if limit is None else float(limit)
    return _ceiling(deadline, limit, clock)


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


def centre_plan(party, size, *, tolerance=8):
    """How far, and which way, to drag the map so the party sits at the centre.

    The operator asked for a centred view so the lattice stops moving between frames
    (m17926: the party stood right of centre and the boss room ran off the edge).  A
    drag moves the *content* with the finger, so a party left of centre needs the
    content pushed right, which is a finger travelling right.  The answer is therefore
    the offset itself, and it is empty once the party is within ``tolerance`` pixels:
    the caller loops on this until it returns None instead of counting drags.
    """
    if not party or not size:
        return None
    # Only the horizontal axis matters: the operator asked for "centred, height
    # irrelevant" (m17983) because the lattice is judged by which line the party stands
    # on, and dragging vertically only risks moving it off that line.
    dx = int(round(size[0] / 2.0 - float(party[0])))
    if abs(dx) <= tolerance:
        return None
    return dx, 0


def normalise_view(measure, zoom, drag, *, tolerance=8, rounds=4, zooms=3):
    """Zoom out once, then drag until the party is centred -- on measurements, not counts.

    ``measure()`` returns ``(party, size)`` for the current frame, ``zoom()`` pinches out
    once and ``drag(dx, dy)`` moves the content by that offset.  The loop ends when
    ``centre_plan`` has nothing left to ask for or after ``rounds`` drags, and the answer
    says which happened, because "the view is centred" and "we stopped asking" are
    different facts (the operator's screenshots showed the second one mistaken for the
    first).
    """
    party, size = measure()
    # Zooming out is not free: the party marker is small, and a full pinch can make it
    # unreadable (measured 2026-10-25: `party_point` answered [1458,221] before the pinch
    # and None after it, so the drag loop never ran).  The zoom is therefore a *search*
    # that is bounded by the party still being readable -- the smallest zoom that keeps the
    # party is the one to use, and if none does, the view is left exactly as it was.
    zoomed = 0
    for attempt in range(max(1, int(zooms))):
        try:
            zoom((zoomed, attempt))
        except TypeError:
            # A callable that takes no trial is still a zoom; only the search needs the hint.
            zoom()
        party, size = measure()
        if party and size:
            zoomed = attempt + 1
            break
    else:
        return {'zoomed': False, 'dragged': 0, 'centred': None, 'party': None,
                'steps': [], 'scale_lost_party': True}
    steps = []
    dragged = 0
    band = (0.22, 0.88)
    for _ in range(max(0, int(rounds))):
        if not party or not size:
            break
        width, height = float(size[0]), float(size[1])
        # Maa swipe endpoints move the content with the finger. The old loop
        # inverted both axes and moved vertically even inside the safe band.
        horizontal = centre_plan(party, size, tolerance=tolerance)
        dx = horizontal[0] if horizontal else 0
        dy = 0
        if float(party[1]) < band[0]*height:
            dy = round(band[0]*height-float(party[1]))
        elif float(party[1]) > band[1]*height:
            dy = round(band[1]*height-float(party[1]))
        dx = max(-round(width/5), min(round(width/5), dx))
        dy = max(-round(height/6), min(round(height/6), dy))
        if not dx and not dy:
            break
        previous = tuple(party)
        drag(dx, dy)
        party, size = measure()
        dragged += 1
        if not party:
            break
        steps.append(party)
        if max(abs(float(party[i])-float(previous[i])) for i in (0,1)) <= tolerance:
            break
    centred = centre_plan(party, size, tolerance=tolerance) is None if party and size else None
    return {'zoomed': True, 'dragged': dragged, 'centred': centred,
            'party': list(party) if party else None, 'steps': steps}


def pinch_out(controller, wait, *, centre=MAP_ZOOM_OUT['centre'],
              radius=MAP_ZOOM_OUT['radius'], factor=MAP_ZOOM_OUT['factor'],
              seconds=MAP_ZOOM_OUT['seconds'], steps=12, guard=None):
    """Close two simulated fingers towards each other until the view zooms out.

    Nothing is clicked: the emulator sees two touch points (ids 0 and 1) go down at
    ``centre`` +/- ``radius`` and walk in to +/- ``radius * factor``, which is what
    the game reads as "zoom out". A controller without touch simulation raises
    :class:`NotImplementedError` instead of falling back to a click on the map.
    """
    if getattr(controller, 'post_touch_down', None) is None or getattr(controller, 'post_touch_move', None) is None:
        raise NotImplementedError('this controller cannot simulate two fingers')
    cx, cy = (int(value) for value in centre)
    reach = max(1, int(radius))
    target = max(1, int(reach * float(factor)))
    steps = max(1, int(steps))
    if guard is not None:
        guard('pinch')
    wait(controller.post_touch_down(cx - reach, cy, 0), timeout=10)
    wait(controller.post_touch_down(cx + reach, cy, 1), timeout=10)
    for index in range(1, steps + 1):
        offset = reach - (reach - target) * index / steps
        wait(controller.post_touch_move(int(cx - offset), cy, 0), timeout=10)
        wait(controller.post_touch_move(int(cx + offset), cy, 1), timeout=10)
        time.sleep(float(seconds) / steps)
    wait(controller.post_touch_up(0), timeout=10)
    wait(controller.post_touch_up(1), timeout=10)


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


EMPTY_BINDINGS = ('', None)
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
#: D84: a task that finished -- successfully or not -- takes the controller route with it.
#: Live `packaged-mirror-20261024-014706`: the entry task ended *successfully* on MAP at
#: 05:49:20 (D83), and the click the loop sent at 05:49:27 was answered
#: `controller not found [controller_id=]` and then blocked inside the native call until the
#: harness killed the wrapper.  No task, no route: the door asks the framework, not the id.
INPUT_NEEDS_A_TASK = 'the_input_door_needs_a_task_that_owns_the_controller'
ROUTE_LOST = 'the_controller_route_was_lost_and_rebinding_did_not_help'
# One input request may take this long before it is abandoned.
INPUT_CALL_SECONDS = 10.0
ABANDONED_INPUT = 'the_input_request_was_never_answered'
INPUT_DISPATCH_UNCERTAIN = 'native_input_completion_unproven'

PIPELINE_INPUT_NODES = {'click': 'MirrorPointClick', 'swipe': 'MirrorPointSwipe',
                        'pinch': 'MirrorPointPinch'}
'''The two shapes an input can take when a task has to carry it.

D87: `post_connection` cannot rebuild a route whose controller id is empty -- live
`packaged-mirror-20261024-025135` shows MaaFW answering
`handle_controller_post_connection controller not found [req.controller_id=""]` -- while a
*task* still runs happily with the same empty id.  So the repair is not to ask for the
route back; it is to send the input the way every successful input of the session went:
through a task.
'''

PIPELINE_INPUT_WINDOW = 10.0
'''How long a task carrying one input may take.  It clicks once, so this bounds the
framework's own overhead, not the game.'''



class RouteLost(RuntimeError):
    """The framework refused an input and one rebind did not bring the route back.

    D85: a *rejected* input is the only reliable signal that the controller route is
    gone -- a screenshot answers happily with `controller.id` unset, so no local
    predicate can predict it.  The loop ends with this name instead of posting into a
    pointer the framework has already dropped.
    """

    reason = ROUTE_LOST


class InputDispatchUncertain(RouteLost):
    """An input was attempted; neither a retry grant nor a game verdict."""

    reason = INPUT_DISPATCH_UNCERTAIN
    input_sent = True
    dispatch_status = 'uncertain'


def point_override(entry, payload, *, post_delay=150):
    """The one-node pipeline that sends exactly this input (D87).

    `Recognition: DirectHit` matches without reading the screen, so the task does one
    thing -- the input -- and ends.  Boxes are one pixel wide because MaaFW wants a box
    and a click takes its centre.
    """
    kind = payload[0]
    if kind == 'pinch':
        from ..device.native_gestures import pinch_node
        _, cx, cy, radius, factor, seconds = payload
        return pinch_node((cx, cy), radius, factor, seconds, post_delay=post_delay)
    if kind == 'swipe':
        _, x1, y1, x2, y2, duration_ms = payload
        return {'recognition': 'DirectHit', 'action': 'Swipe',
                'begin': [int(x1), int(y1), 1, 1], 'end': [int(x2), int(y2), 1, 1],
                'duration': int(duration_ms), 'next': [],
                'pre_delay': 0, 'post_delay': int(post_delay)}
    _, x, y = payload
    return {'recognition': 'DirectHit', 'action': 'Click',
            'target': [int(x), int(y), 1, 1],
            'next': [], 'pre_delay': 0, 'post_delay': int(post_delay)}


def binding_is_empty(controller):
    """Whether this binding cannot route input at all.

    MaaFW answers `controller not found [controller_id=]` and the tap never reaches the
    game while screenshots keep working -- measured live on 2026-10-23 in
    packaged-mirror-20261023-153338 (x=963 y=593) and again in
    packaged-mirror-20261023-221109 (x=966 y=591), where the guard let the click through
    because the id was `None` and only `''` was checked (D71).

    A controller *without* the attribute is a stand-in that cannot answer the question, so
    it is let through rather than accused (`tests/test_runner.py`'s device stub has no
    `id`). One predicate, because every input door has to give the same answer.
    """
    return getattr(controller, 'id', 'present') in EMPTY_BINDINGS


class MaaDevice:
    """A :class:`Device` over a MaaFramework controller.

    ``controller`` is ``context.tasker.controller`` in an agent custom action, so
    this never builds a controller of its own and never needs one: the loop's input
    goes out through the task the agent already owns. Every call posts its job,
    waits it out under a deadline and only then returns. Completion of a native
    request is not proof that the game accepted the action: the domain successor
    judge owns that verdict. The Mirror Agent wires pre-input evidence admission
    through ``before_input``; standalone callers migrate separately.
    """

    def __init__(self, controller, *, wait=None, target_long_side=None, deadline=None, tasker=None,
                 before_input=None):
        self.controller = controller
        self.tasker = tasker
        self.before_input = before_input
        self.ended = None
        # Why this device may not post input any more even though the handle looks
        # alive: the task that owned the controller was torn down (D82).
        self.binding_lost = None
        self.rebinds = 0
        self.pipeline_inputs = 0
        self.last_input_error = None
        self.input_attempts = 0
        self.dispatch_uncertain = False
        self.frame_size = None
        self.wait = wait
        self.deadline = deadline
        # None means "the configured default"; 0 means "ask the controller for nothing".
        self.target_long_side = _TARGET_LONG_SIDE if target_long_side is None else target_long_side
        if self.target_long_side:
            controller.set_screenshot_target_long_side(int(self.target_long_side))

    def _limit(self, timeout):
        end = time.monotonic() + timeout
        if self.deadline is not None:
            end = min(end, self.deadline)
        return end

    def _wait(self, job, timeout=10):
        limit = self._limit(timeout)
        if self.wait is not None:
            return self.wait(job, timeout=timeout, deadline=limit)
        return wait_job(job, timeout=timeout, deadline=limit)

    def screencap(self):
        """Post a screencap, wait it out and return the cached BGR frame."""
        self._wait(self.controller.post_screencap())
        image = self.controller.cached_image
        try:
            height, width = image.shape[:2]
            self.frame_size = (int(width), int(height))
        except Exception:
            pass
        return image

    def end_session(self, reason):
        """Name why this device may never post input again.

        Maa tears a task down when one of its pipeline nodes fails, and the
        controller behind it is freed with the task.  A click posted afterwards
        reads through a released pointer, which is a native access violation the
        interpreter cannot catch, so the death has to be recorded here first.
        """
        if self.ended is None:
            self.ended = str(reason)

    def _refuse_if_ended(self, what):
        if getattr(self,'dispatch_uncertain',False):
            raise InputDispatchUncertain('Previous input remains unconfirmed; no further '+what)
        if self.ended is not None:
            raise RuntimeError('the session ended (%s); refusing to post a %s'
                               % (self.ended, what))

    def note_binding_lost(self, reason):
        """Record that the controller behind this device may not route input again.

        Reads stay allowed: the framework runs a screenshot node through the tasker,
        and that kept answering after the tear-down in the live run that motivated
        this.  Input is what got stuck, so input is what this closes.
        """
        if self.binding_lost is None:
            self.binding_lost = str(reason)

    def _refuse_binding_lost(self, what, *, direct=False):
        """Refuse an input that would go through the released controller handle.

        A device with a Tasker sends every click and swipe as a one-node task
        (`_send` -> `send_through_a_task`, D87), never through the controller handle a
        torn-down task released, so for it the binding being gone changes nothing.
        Live pi-20261129-015312: `MirrorDrive` failed after the screen had moved, the
        page reached the entry, and the next click was refused and ended the run. A
        device without a Tasker, and any input that is always direct (a key), still
        refuses.
        """
        if self.binding_lost is not None and (direct or getattr(self, 'tasker', None) is None):
            raise RuntimeError('%s; refusing to post a %s'
                               % (self.binding_lost, what))

    def binding_is_empty(self):
        return binding_is_empty(self.controller)

    def _refuse_empty_binding(self, what):
        if self.binding_is_empty():
            raise RuntimeError('the_controller_binding_is_empty')

    def send_through_a_task(self, what, payload):
        """Send one input as a task, which is the route this session always used.

        Live `packaged-mirror-20261024-025135`: after the loop's own entry task ended,
        every controller request answered `controller not found [controller_id=""]` --
        including `post_connection`, whose job never came back, so the repair D86 added
        blocked instead of helping.  A *task* keeps working with the same empty id (the
        reads two seconds earlier did), and a task can click, so the input goes out the
        way the reads already do: `post_task` with a pipeline override that defines a
        one-node task for this point.
        """
        if getattr(self,'dispatch_uncertain',False):
            raise InputDispatchUncertain('Previous input remains unconfirmed; no new task input')
        tasker = getattr(self, 'tasker', None)
        entry = PIPELINE_INPUT_NODES.get(payload[0] if payload else None)
        if tasker is None or entry is None:
            raise RouteLost('%s; nothing can carry it' % what)
        override = point_override(entry, payload)
        deadline = self._limit(PIPELINE_INPUT_WINDOW)
        if deadline <= time.monotonic():
            raise TimeoutError('Input deadline expired before dispatch')
        self.input_attempts = getattr(self, 'input_attempts', 0) + 1
        try:
            job = tasker.post_task(entry, {entry: override})
        except (RuntimeError, TypeError, ValueError, OSError) as error:
            raise self._uncertain(what,str(error)) from error
        try:
            verdict = wait_task(tasker, job, deadline=deadline)
        except (RuntimeError,OSError) as error:
            raise self._uncertain(what,str(error)) from error
        if not verdict.get('task_succeeded'):
            raise self._uncertain(what,'the task carrying it reported '+str(
                verdict.get('error') or verdict.get('verdict')))
        self.pipeline_inputs += 1
        self.route_suspect = False
        return verdict

    route_suspect = False

    def _uncertain(self,what,detail):
        """Latch uncertainty at the input owner; reading cannot unlock replay."""
        self.dispatch_uncertain=True
        self.route_suspect=True
        self.last_input_error=detail
        return InputDispatchUncertain('%s; %s' % (what,detail))

    def mark_action_ended(self):
        """Retain the legacy completion hint without changing dispatch ownership.

        A Tasker-backed device uses its existing native carrier both before and
        after this mark. No new controller, connection post or uncertain replay
        is purchased by a task ending.
        """
        self.route_suspect = True

    def _send(self, what, post, payload, timeout=10):
        """Post through the declared owner, with direct posts for local bindings.

        A supplied Tasker owns dispatch, including a healthy local binding;
        AgentTasker carries the same request through its Context. Select that
        owner before posting. Standalone controllers have one direct attempt;
        an unanswered request cannot be replayed through a second route.
        """
        if getattr(self,'dispatch_uncertain',False):
            raise InputDispatchUncertain('Previous input remains unconfirmed; no new dispatch')
        admit = getattr(self, 'before_input', None)
        if admit is not None:
            admit(what, payload)
        if payload and (getattr(self, 'tasker', None) is not None or getattr(self, 'route_suspect', False)
                        or self.binding_is_empty()):
            return self.send_through_a_task(what, payload)
        budget=min(float(timeout), INPUT_CALL_SECONDS)
        if getattr(self,'deadline',None) is not None:
            budget=min(budget,max(0,self.deadline-time.monotonic()))
        if budget<=0:raise TimeoutError('Input deadline expired before dispatch')
        self.input_attempts = getattr(self, 'input_attempts', 0) + 1
        answered = call_with_a_deadline(post, timeout=budget)
        if not answered['answered']:
            # The request went out and nothing came back (live 20261024-032301: 740 s of
            # silence inside `post_click`). The daemon can still execute late;
            # never submit the same payload again based on missing acknowledgement.
            self.inputs_abandoned = getattr(self, 'inputs_abandoned', 0) + 1
            self.route_suspect = True
            self.last_input_error = ABANDONED_INPUT
            raise self._uncertain(what,ABANDONED_INPUT)
        if answered['error'] is not None:
            error = answered['error']
            if not isinstance(error,Exception) or isinstance(error,AssertionError):
                raise error
            self.last_input_error = str(error)[:200]
            if 'controller not found' in str(error).lower():
                # Explicit native rejection precedes execution. This is not a
                # timeout or a generic controller exception.
                return self.send_through_a_task(what, payload)
            raise self._uncertain(what,str(error)) from error
        self.last_input_error = None
        try:
            return self._wait(answered['value'], timeout=timeout)
        except (TimeoutError,RuntimeError) as error:
            raise self._uncertain(what,str(error)) from error

    def click(self, x, y):
        self._refuse_if_ended('click')
        self._refuse_binding_lost('click')
        # MaaFramework 5.12.2 ControllerAgent.preproc_touch_point converts
        # screenshot coordinates to raw controller coordinates for both routes.
        # A manual wm-size conversion here would scale the point twice.
        self._send('click', lambda: self.controller.post_click(int(x), int(y)),
                   ('click', int(x), int(y)))

    def swipe(self, x1, y1, x2, y2, duration_ms):
        self._refuse_if_ended('swipe')
        self._refuse_binding_lost('swipe')
        self._send('swipe', lambda: self.controller.post_swipe(
            int(x1), int(y1), int(x2), int(y2), int(duration_ms)),
            ('swipe', int(x1), int(y1), int(x2), int(y2), int(duration_ms)), timeout=15)

    def key(self, code):
        self._refuse_if_ended('key')
        self._refuse_binding_lost('key', direct=True)
        self._refuse_empty_binding('key')
        post = getattr(self.controller, 'post_key', None)
        if post is None:
            raise NotImplementedError('this controller has no key input')
        admit = getattr(self, 'before_input', None)
        if admit is not None:
            admit('key', ('key', int(code)))
        self._wait(post(int(code)))

    def pinch(self, centre, radius, factor, seconds=0.9):
        """Pinch the view out with the calibrated two-finger vector.

        The runner reaches for this when the map refuses to move: the same gesture
        ``tools/probes/map_zoom.py`` sent when it was calibrated on the live game.
        """
        self._touch_door('pinch')
        admit = getattr(self, 'before_input', None)
        if admit is not None:
            admit('pinch', ('pinch', *centre, radius, factor, seconds))
        if getattr(self, 'tasker', None) is not None:
            # Agent controller proxies can read through the task while their
            # reverse touch ID is empty. MultiSwipe is the native two-contact
            # action, carried through the same task context as working clicks.
            return self.send_through_a_task('pinch', ('pinch', *centre, radius, factor, seconds))
        self._refuse_empty_binding('pinch')
        pinch_out(self.controller, self._wait, centre=centre, radius=radius,
                  factor=factor, seconds=seconds, guard=self._touch_door)

    def _touch_door(self, what):
        """The same two refusals every other input door makes (D164).

        A pinch posts two fingers straight to the controller, so without this the
        gesture was the one input that could be sent to a controller that had
        already ended or lost its route: the framework answered
        ``controller not found`` for each touch and the loop counted the gesture
        as sent.
        """
        self._refuse_if_ended(what)
        self._refuse_binding_lost(what)


class LocalDevice:
    """A :class:`Device` over the ADB controller the CLI already built.

    ``tools/probes/window_step.py`` uses this, so its input goes through the same
    ``post_click``/``post_swipe`` calls it always has. It also answers
    ``foreground()``, which the window's summary reports and a Maa task's
    controller cannot.
    """

    def __init__(self, controller, *, device=None, tasker=None, deadline=None,
                 wait=None, target_long_side=1920):
        self.controller = controller
        self.device = device
        self.tasker = tasker
        self.wait = wait
        self.deadline = deadline
        self.target_long_side = target_long_side
        if target_long_side:
            controller.set_screenshot_target_long_side(int(target_long_side))

    def _limit(self, timeout):
        end = time.monotonic() + timeout
        if self.deadline is not None:
            end = min(end, self.deadline)
        return end

    def _wait(self, job, timeout=10):
        limit = self._limit(timeout)
        if self.wait is not None:
            return self.wait(job, timeout=timeout, deadline=limit)
        return wait_job(job, timeout=timeout, deadline=limit)

    def screencap(self):
        self._wait(self.controller.post_screencap())
        return self.controller.cached_image

    def click(self, x, y):
        self._wait(self.controller.post_click(int(x), int(y)))

    def swipe(self, x1, y1, x2, y2, duration_ms):
        self._wait(self.controller.post_swipe(int(x1), int(y1), int(x2), int(y2),
                                              int(duration_ms)), timeout=15)

    def key(self, code):
        post = getattr(self.controller, 'post_key', None)
        if post is None:
            raise NotImplementedError('this controller has no key input')
        self._wait(post(int(code)))

    def pinch(self, centre, radius, factor, seconds=0.9):
        """Pinch the view out with the calibrated two-finger vector.

        The runner reaches for this when the map refuses to move: the same gesture
        ``tools/probes/map_zoom.py`` sent when it was calibrated on the live game.
        """
        pinch_out(self.controller, self._wait, centre=centre, radius=radius,
                  factor=factor, seconds=seconds)

    def foreground(self):
        """The foreground window of the ADB device, or ``None`` when unknown."""
        if self.device is None:
            return None
        from ..device.adb_device import foreground_of
        return foreground_of(self.device)


def local_device(controller, device=None, tasker=None, *, deadline=None, wait=None,
                 target_long_side=None):
    """Build the ADB-side device the window has always driven.

    ``MAALIMBUS_TARGET_LONG_SIDE`` overrides the 1920 upscale for every run: the frame
    the loop reads and the pixels maafw clicks have to agree, and 1280 keeps the frame
    at the device's own size.  That is the one-variable experiment for whether a click
    is scaled back before it reaches the device (the live runs of 2026-10-22 sent
    clicks that changed not one pixel inside the target box).
    """
    return LocalDevice(controller, device=device, tasker=tasker, deadline=deadline,
                       wait=wait, target_long_side=target_long_side or _TARGET_LONG_SIDE)


class FakeDevice:
    """A :class:`Device` for tests: replays frames and remembers what was sent."""

    def __init__(self, frames=(), foreground=None):
        self.frames = list(frames)
        self.ended = None
        self.clicks = []
        self.swipes = []
        self.keys = []
        self.pinches = []
        self._foreground = foreground

    def push(self, frame):
        self.frames.append(frame)

    def screencap(self):
        return self.frames.pop(0) if self.frames else None

    def end_session(self, reason):
        """Model the real device's refusal: after this, no input is posted (D72)."""
        if self.ended is None:
            self.ended = str(reason)

    def _refuse_if_ended(self, what):
        if self.ended is not None:
            raise RuntimeError('the session ended (%s); refusing to post a %s'
                               % (self.ended, what))

    def click(self, x, y):
        self._refuse_if_ended('input')
        self.clicks.append((int(x), int(y)))

    def swipe(self, x1, y1, x2, y2, duration_ms):
        self._refuse_if_ended('input')
        self.swipes.append((int(x1), int(y1), int(x2), int(y2), int(duration_ms)))

    def key(self, code):
        self._refuse_if_ended('input')
        self.keys.append(int(code))

    def pinch(self, centre, radius, factor, seconds=0.9):
        self.pinches.append((tuple(int(value) for value in centre), int(radius),
                             float(factor), float(seconds)))

    def foreground(self):
        return self._foreground


# --------------------------------------------------------------------------- frames


class _JournalTail:
    """One journal's rows of the kinds that were asked for, each line parsed once.

    The observer asks two to four times per page read, and every answer used to parse
    the whole file again: on pi-20261210-122117 (63,992 rows) the time before a map read
    grew from 0.10 s to 1.53 s. Only what was added since the last question is read now,
    and a row this process wrote itself is handed over by its writer (`appended`): the
    first open after a write waits for the virus scanner, 6 ms and up to 100 ms for a
    journal of a few megabytes (measured 2026-12-20). A file that was cut or replaced is
    read again from its start.
    """

    MARK = 64

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()      # the watch threads write rows too
        self._restart(())

    def _restart(self, names):
        self.offset, self.mark, self.seen = 0, b'', None
        self.rows = {name: [] for name in names}

    def _stamp(self):
        try:
            now = self.path.stat()
        except FileNotFoundError:
            return None
        return now.st_size, now.st_mtime_ns

    def _take(self, added):
        self.offset += len(added)
        self.mark = (self.mark + added)[-self.MARK:]
        wanted = [json.dumps(kind, ensure_ascii=False).encode() for kind in self.rows]
        for line in added.split(b'\n'):
            if any(kind in line for kind in wanted):
                record = json.loads(line)
                if record.get('event') in self.rows:
                    self.rows[record['event']].append(record)

    def _catch_up(self):
        with self.path.open('rb') as file:
            file.seek(self.offset - len(self.mark))
            if file.read(len(self.mark)) != self.mark:
                self._restart(self.rows)
                file.seek(0)
            added = file.read()
        # A line still being written has no end yet; the next question reads it whole.
        self._take(added[:added.rfind(b'\n') + 1])

    def read(self, name):
        with self.lock:
            if name not in self.rows:
                self._restart((*self.rows, name))
            stamp = self._stamp()
            if stamp is None:
                self._restart(self.rows)
            elif stamp != self.seen:
                self._catch_up()
                self.seen = stamp
            return list(self.rows[name])

    def appended(self, start, end, line):
        """Take one row from its writer, when it landed right behind what is known."""
        for tail in (b'\n', b'\r\n'):
            row = line.encode('utf-8') + tail
            if end - start == len(row):
                with self.lock:
                    if self.seen is not None and self.offset == start:
                        self._take(row)
                        self.seen = self._stamp()
                return


_journal_tail = None


def events(directory, name):
    """Every journal event of one kind, oldest first."""
    global _journal_tail
    path = Path(directory) / 'events.jsonl'
    if _journal_tail is None or _journal_tail.path != path:
        _journal_tail = _JournalTail(path)
    return _journal_tail.read(name)


def journal_appended(path, start, end, line):
    """The journal's writer added `line` between these two file positions."""
    if _journal_tail is not None and _journal_tail.path == path:
        _journal_tail.appended(start, end, line)


def _gift_picture(directory, observer=None):
    """The pixels a pixel-reading layout needs, or ``None`` when the run kept none.

    `latest_frame(...)[0] or ...` raised `The truth value of an array with more than
    one element is ambiguous` the moment a picture *was* available -- the numpy array
    has no truth value (D133).  Explicit is the only correct form here.
    """
    image = latest_frame(directory)[0]
    if image is not None:
        return image
    return getattr(observer, 'last_image', None)


def frame_for(directory, record):
    """The image `record` was written from, falling back to the newest readable frame."""
    name = record.get('frame') if record else None
    if name:
        path = Path(directory) / ('%s.png' % name)
        from ..evidence.native_image_archive import read_png
        try:image=cv2.imdecode(np.frombuffer(read_png(path),dtype=np.uint8),cv2.IMREAD_COLOR)
        except FileNotFoundError:image=None
        if image is not None:
            return image, path.name
        if record.get('frame_ref'):
            raise ValueError('Named native FrameRef image is unavailable')
    return latest_frame(directory)


def latest_frame(directory):
    """The newest readable frame image and its name, or ``(None, None)``."""
    from ..evidence.native_image_archive import read_png
    paths=set(Path(directory).glob('frame-*.png'))
    paths.update(p.with_suffix('.png') for p in Path(directory).glob('frame-*.json'))
    for path in sorted(paths, reverse=True):
        try:image=cv2.imdecode(np.frombuffer(read_png(path),dtype=np.uint8),cv2.IMREAD_COLOR)
        except FileNotFoundError:continue
        if image is not None:
            return image, path.name
    return None, None


def frame_sha(directory):
    """The sha256 the journal recorded for the newest stored frame.

    A frame is only stored when the pixels change, so the newest frame's hash is
    the identity of the screen just observed.
    """
    for path in sorted(Path(directory).glob('frame-*.json'), reverse=True):
        try:
            sha = json.loads(path.read_text(encoding='utf-8')).get('image_sha256')
        except (OSError, ValueError):
            continue
        if sha:
            return sha
    return None


def frame_file(directory):
    """The newest stored frame's JSON, which is the proof a ledger event names.

    ``RunStore.record`` hashes the file it is handed, so the ledger's proof is the
    same frame the window just read rather than a page name taken on trust.
    """
    for path in sorted(Path(directory).glob('frame-*.json'), reverse=True):
        try:
            if json.loads(path.read_text(encoding='utf-8')).get('image_sha256'):
                return path
        except (OSError, ValueError):
            continue
    return None


def frame_details(directory):
    """The newest stored frame's ``ocr`` tokens and ``size``, or ``None``.

    The analyze event carries only semantic fields (scene, floor, pack, boxes), so
    the token list and frame size that the guide-book and team readers need come
    from the frame record the journal writes next to the image.
    """
    for path in sorted(Path(directory).glob('frame-*.json'), reverse=True):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if data.get('ocr') or data.get('size'):
            return data
    return None


def _next_frame_name(directory):
    index = len(list(Path(directory).glob('frame-*.png'))) + 1
    while (Path(directory) / ('frame-%04d.json' % index)).exists():
        index += 1
    return 'frame-%04d' % index


def store_frame(directory, record, image=None, *, name=None):
    """Persist one frame record (and its pixels) into ``directory``.

    ``record`` is the same shape the journal writes; ``image`` is the BGR frame it
    came from. This is how :class:`FrameObserver` turns an archived frame or an
    in-memory page into a real ``frame-NNNN{.json,.png}`` pair, so every helper
    that resolves the observation directory -- map candidates, page-turn arrows,
    the ledger's evidence proof -- reads exactly the frame the record came from.
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    name = name or (record.get('frame') if isinstance(record, dict) else None)
    if not name or (directory / (str(name) + '.json')).exists():
        name = _next_frame_name(directory)
    record = dict(record)
    record.pop('image', None)
    record.pop('frame', None)
    if image is not None:
        cv2.imwrite(str(directory / (str(name) + '.png')), image)
        record['size'] = record.get('size') or [image.shape[1], image.shape[0]]
    write_document(directory / (str(name) + '.json'), record)
    return record


def load_frame(path, directory, *, name=None):
    """Copy an archived ``frame-NNNN.png``/``.json`` pair into ``directory``."""
    path = Path(path)
    record = json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))
    image = cv2.imread(str(path.with_suffix('.png')))
    return store_frame(directory, record, image, name=name)


def screencap_record(device, directory, *, name=None, scene='UNKNOWN'):
    """Read one screenshot through the device and store it as a frame record.

    The pixels are all a bare :class:`Device` can prove: the record carries the
    image hash, the frame name and the size. Recognition fills the rest in when
    the observer has it.
    """
    image = device.screencap()
    if image is None:
        raise RuntimeError('the device returned no screenshot')
    digest = hashlib.sha256(image.tobytes()).hexdigest()
    return store_frame(directory, {'scene': scene, 'image_sha256': digest,
                                   'size': [image.shape[1], image.shape[0]]},
                       image, name=name)


# --------------------------------------------------------------------------- observer


@runtime_checkable
class Observer(Protocol):
    """Where a page comes from.

    A page is the record the window's journal has always written: ``scene``,
    ``size``, ``floor``/``pack``/``wave``/``turn``, ``start_box``,
    ``auto_assign_buttons`` and the OCR tokens. The loop never reads the game
    itself, so a replayed archived frame and a live Maa recognition are
    interchangeable.
    """

    directory: Path

    def observe(self, *, deadline=None) -> dict:
        """Read one fresh page."""


class FrameObserver:
    """A page from an already-recorded frame: the offline half of the loop.

    ``frames`` may be frame records (the JSON the journal writes), ``frame-NNNN``
    names, or ``.png``/``.json`` paths; each one is copied into ``directory``
    under its own or the next free frame name, so a test replays archived evidence
    and gets the same frames on disk that a live window would have written.
    """

    def __init__(self, directory, frames=(), *, index=0, settings=None):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.frames = list(frames)
        self.index = index
        self.settings = settings
        self.records = []

    def observe(self, *, deadline=None):
        if self.index >= len(self.frames):
            raise IndexError('FrameObserver has no frame left to observe')
        frame = self.frames[self.index]
        self.index += 1
        if isinstance(frame, (str, Path)):
            frame = load_frame(Path(frame), self.directory)
        else:
            frame = store_frame(self.directory, frame,
                                frame.get('image') if isinstance(frame, dict) else None)
        self.records.append(frame)
        return frame


#: The unrecorded look during a battle's animation: how often, and how long one wait
#: lasts before the loop takes a stored read again.
PEEK_INTERVAL = 0.5
PEEK_WAIT_SECONDS = 6.0


class MaaObserver:
    """A page from Maa pipeline nodes, driven through an injected context.

    ``context`` is anything with the three things a page needs: ``tasker`` (the
    tasker whose pipeline nodes are run), ``run`` (a callable that runs one node by
    name), and ``journal`` (an object with ``record(name, **fields)`` -- the
    window's journal). ``tools/probes/window_step.py`` passes its own; an agent custom
    action passes the ones its context already has.
    """

    requires_frame_ref = True

    def __init__(self, context, directory=None, *, pipeline='WindowMapObserve',
                 battle_pipeline='WindowBattleObserve', read_tries=2,failure_provider=None,
                 identity_only=False):
        self.context = context
        self.directory = Path(directory if directory is not None
                              else getattr(context, 'directory', '.'))
        self.pipeline = pipeline
        self.battle_pipeline = battle_pipeline
        self.read_tries = read_tries
        self.failure_provider=failure_provider
        self.identity_only=identity_only
        # The picture this observer last read, for a reader that needs pixels and
        # cannot get them from the run directory (D132: packaged-mirror-20261024-155044
        # wrote frame-0001.json and no frame-0001.png).
        self.last_image = None

    def _check_callback(self):
        failure=self.failure_provider() if self.failure_provider is not None else None
        if failure:raise ObservationCallbackFailed(failure)

    @property
    def tasker(self):
        """The tasker whose pipeline nodes are run (a runner or a context has one)."""
        return getattr(self.context, 'tasker', None)

    def observe(self, *, deadline=None, battle_hint=None):
        """This frame's page, never the previous frame's event.

        A node whose own screencap fails records nothing and still returns a finished
        job, so a reader that only takes the newest event of its kind hands back the
        page from the *previous* frame. The packaged agent stopped a live run exactly
        that way: evidence/runtime/packaged-mirror-20261012-032032 has one
        ``map_observed`` in the whole run while the click it had sent was already on
        the board, and the deployment successor was then judged against the pre-click
        counter. A node that records nothing is re-run, and one that never records
        stops the run with that as the reason instead of a page it did not read.
        """
        self._check_callback()
        if battle_hint is None and not self.identity_only:
            # A hint chooses which *new* native read to try first. It supplies no
            # cached page, controls or input permission. A preflight in this same
            # recorder may already have named combat before the loop was created.
            import re
            prior=events(self.directory,'map_observed')[-1:]+events(self.directory,'battle_observed')[-1:]
            ranked=[]
            for row in prior:
                match=re.fullmatch(r'frame-(\d+)',Path(str(row.get('frame') or '')).stem)
                if match:ranked.append((int(match.group(1)),row))
            battle_hint=bool(ranked and max(ranked,key=lambda pair:pair[0])[1].get('scene') in BATTLE_PAGES)
        if battle_hint and not self.identity_only:
            # A battle page reads half its cost from the map node it does not need
            # (D159: `map_observed` 1.43 s per read, 54 of them in 180 s of a battle
            # run).  The battle node names the page on its own, so it is tried first
            # and the map node is only run when it records nothing.
            battle = events(self.directory, 'battle_observed')
            seen = len(battle)
            try:verdict=run_node(self.tasker, self.battle_pipeline, bounded_read(deadline))
            finally:self._check_callback()
            battle = events(self.directory, 'battle_observed')
            if len(battle) > seen and battle[-1].get('scene'):
                return dict(battle[-1], native_task_id=verdict.get('native_task_id'))
        recorded = events(self.directory, 'map_observed')
        before = len(recorded)
        for attempt in range(max(1, self.read_tries)):
            # One attempt is one read: the bound is taken per attempt, so a retry
            # costs at most one more `ONE_READ_SECONDS` instead of doubling the whole
            # call's window, and the whole call still cannot outlive two of them.
            try:verdict=run_node(self.tasker, self.pipeline, bounded_read(deadline))
            finally:self._check_callback()
            recorded = events(self.directory, 'map_observed')
            if len(recorded) > before:
                break
        if len(recorded) <= before:
            raise ReadNeverReturned('the observation node recorded no page for this frame')
        record = dict(recorded[-1], native_task_id=verdict.get('native_task_id'))
        named = record
        if record.get('scene') in BATTLE_PAGES and not self.identity_only:
            battle = events(self.directory, 'battle_observed')
            before_battle = len(battle)
            for attempt in range(max(1, self.read_tries)):
                try:verdict=run_node(self.tasker, self.battle_pipeline, bounded_read(deadline))
                finally:self._check_callback()
                battle = events(self.directory, 'battle_observed')
                if len(battle) > before_battle:
                    break
            if len(battle) <= before_battle:
                raise ReadNeverReturned('the battle observation node recorded no page for this frame')
            record = dict(battle[-1], native_task_id=verdict.get('native_task_id'))
            if (record.get('scene') == 'UNKNOWN'
                    and named.get('scene') in BATTLE_PAGES):
                # A caption this reader dropped is not a different page (D99), and the
                # battle node runs *after* the map node: letting an unreadable battle
                # frame demote a named board to UNKNOWN is what put a live run into 19
                # `window_transition_wait` rounds at `loop step 0` with 0 clicks
                # (evidence/runtime/packaged-mirror-20261024-084701). The board keeps
                # its name; whatever the battle reader did see travels beside it.
                record = dict(record, scene=named['scene'],
                              battle_scene=record.get('scene'),
                              battle_read='unreadable')
        return record


def _params(func):
    """The keyword names a callable accepts, so an older reader can be called as it is."""
    import inspect
    try:
        return set(inspect.signature(func).parameters)
    except (TypeError, ValueError):
        return set()


def observe(observer, deadline=None, *, battle_hint=False):
    """Read the live page once and return its journal record.

    The analyze event itself carries no frame hash, tokens or size, so they are
    attached here: the repeated-card guard, the "did the click move the screen"
    check, the guide-book carousel and the pre-battle team reader all need them.

    The native local reads are attached for the same reason. ``MaaObserver``
    answers with the semantic ``map_observed`` event, so a live pre-battle page
    reached :func:`team_state` without the ``deployment_availability`` record the
    frame the same step had just written carried: the run then read an 11-card
    capacity with no unavailable card, spent both re-reads, and stopped on
    ``Current deployment capacity requires independent unavailable-card proof``
    (evidence/runtime/window-20261012-202916/frame-0003.json holds the accepted
    proof, ``unavailable: [6]``). Replayed frames keep working: a frame record
    already carries its own local reads, and only a missing list is filled in.
    """
    window = bounded_read(deadline)
    if battle_hint and 'battle_hint' in _params(observer.observe):
        record = observer.observe(deadline=window, battle_hint=True)
    else:
        record = observer.observe(deadline=window)
    if getattr(observer,'requires_frame_ref',False):
        from ..evidence.native_evidence import observation_frame
        try:
            return observation_frame(observer.directory,record)[0]
        except (OSError,ValueError,TypeError,KeyError) as error:
            raise ReadNeverReturned('Native observation frame binding failed: '+str(error)) from error
    # Unnamed legacy replay remains an adapter, not verified native FrameRef.
    # A named legacy record may use only its own metadata; do not borrow latest.
    if record.get('frame'):
        name=Path(str(record['frame'])).stem
        path=Path(observer.directory)/(name+'.json')
        try:
            details=json.loads(path.read_text(encoding='utf-8'))
        except (OSError,ValueError):
            details=None
        if isinstance(details,dict):
            for key in ('image_sha256','size','ocr','local_ocr','chrome'):
                if not record.get(key) and key in details:record[key]=details[key]
        return record
    if not record.get('image_sha256'):
        record['image_sha256'] = frame_sha(observer.directory)
    details = frame_details(observer.directory)
    if details:
        if not record.get('size'):
            record['size'] = details.get('size')
        if not record.get('ocr'):
            record['ocr'] = details.get('ocr')
        local = details.get('local_ocr')
        if local and not record.get('local_ocr'):
            record['local_ocr'] = local
        if details.get('chrome') and not record.get('chrome'):
            record['chrome'] = details['chrome']
    return record


# --------------------------------------------------------------------------- readings


def controls_by_id(registry: dict, size=(1920,1080)) -> dict:
    """Measured 1920-frame control boxes in the current capture coordinates.

    The registry's 1280 reference is for normalized identity bands, not these
    historical ``verified_on.box`` pixels. Do not rescale a previously scaled map.
    Maa owns the later capture-to-device input conversion.
    """
    controls = {}
    for page in registry.get('pages', []):
        for control in page.get('controls', []):
            box = (control.get('verified_on') or {}).get('box')
            if box is not None:
                controls[control['id']] = list(frame_coordinates(box,size))
    return controls


def node_badge_template():
    """The crescent emblem every map node hangs under its hexagon, or None."""
    if not hasattr(node_badge_template, 'cache'):
        path = ROOT / 'assets/resource/base' / NODE_BADGE_TEMPLATE
        node_badge_template.cache = cv2.imread(str(path)) if path.exists() else None
    return node_badge_template.cache


def header_chrome(record):
    """The floor caption and pack line of a MAP page, as boxes no node can occupy.

    The top left of the map page carries the page's own chrome over the artwork, and
    lit glyphs under it come back as nodes (live window-20261012-022147/frame-0021.json:
    a ``lit_icon`` at (278,132,40,40) whose centre sits inside the ``Exploring Floor 1``
    caption). A real node never overlaps those captions.
    """
    if record.get('scene') != 'MAP':
        return []
    texts = [Text(item['text'], tuple(item['box']), item['score'])
             for item in record.get('ocr') or ()]
    header = map_header(texts, record.get('size') or (1920, 1080))
    if header is None:
        return []
    boxes = [list(header.exploring_text.box)]
    if header.pack_text is not None:
        boxes.append(list(header.pack_text.box))
    # Caption digits blink and OCR may split Exploring/Floor. Reserve the
    # visible header panel even when the last glyph's OCR box disappears.
    width,height=record.get('size') or (1920,1080)
    boxes.append([round(width*.02),round(height*.105),round(width*.28),round(height*.105)])
    return boxes


def inside_chrome(box, chrome):
    """True when a candidate box's centre falls inside one of ``chrome``'s boxes."""
    centre = (box[0] + box[2] / 2, box[1] + box[3] / 2)
    return any(item[0] <= centre[0] <= item[0] + item[2]
               and item[1] <= centre[1] <= item[1] + item[3] for item in chrome)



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


def overlaps(box, other):
    """True when two boxes share any area (used to drop page chrome from the map list)."""
    x, y, w, h = (float(v) for v in box)
    ox, oy, ow, oh = (float(v) for v in other)
    return x < ox + ow and ox < x + w and y < oy + oh and oy < y + h


# The reader's kinds, ordered by how much the game's own marking says about them (D75).
# `bright_lit_icon`/`lit_icon`/`lit_node`/`bright_lit_icon` are the glyph the client
# draws on the step it will accept; the badge tiles are destinations whose click box is
# the tile centre, which is empty space when the node sits on a corner.  Everything
# unranked keeps its place after them rather than being dropped -- a frame that offers
# only tiles must still offer something to try.
# D127: the order is the measured one.  Over the archived corpus
# (`python tools/reports/audit_map_clicks.py`, 506 verdicts, 102 of them naming a kind) the
# acceptance rate is lit_icon 7/22, bright_lit_icon 2/9, gold_badge_node 2/21,
# lit_node 3/31, badge_mark 1/9, lit_ring 0/6, lattice_step 0/3 -- so the bright glyph
# still leads, but a ring or a lattice tile has never once moved the party and may not be
# spent while anything else is on offer.
# `path_node` first: it is the cyan step the page lights up between the party and the next
# node (measured on evidence/runtime/window-20261007-174525/frame-0002.png: hue 94, sat 161,
# fully lit), i.e. the game's own answer to "which node may I take next".
CLICK_KIND_ORDER = ('path_node', 'lit_icon', 'bright_lit_icon', 'gold_badge_node', 'lit_node',
                    'relaxed_node',
                    'badge_mark', 'neutral_outline_candidate', 'node_away_from_player',
                    'lit_ring', 'lattice_step')
# Kinds with no accepted click in the whole archive.  They stay in the ranking (an
# unknown kind must not outrank them) and are dropped before the click when any other
# kind is offered: clicking a tile's centre is clicking the empty floor between nodes.
CLICK_KINDS_WITHOUT_EVIDENCE = ('lit_ring', 'lattice_step')


def box_key(box):
    """A click box as a JSON-safe key: ``"678,353,40,40"``."""
    return ','.join(str(int(v)) for v in list(box)[:4])


def _kind_rank(kind):
    """0 for the marked step, then the tiles; an unknown kind sorts with the tiles."""
    try:
        return CLICK_KIND_ORDER.index(kind)
    except ValueError:
        return len(CLICK_KIND_ORDER)


def order_candidates(boxes, kinds):
    """Rank click boxes by what the reader called them, and drop the never-accepted ones.

    ``kinds`` maps :func:`box_key` to the kind the reader gave that box.  A kind in
    ``CLICK_KINDS_WITHOUT_EVIDENCE`` has never moved the party in the archive, so it is
    dropped when anything else is offered; a frame that offers only such kinds returns an
    empty list on purpose, and the window takes its own no-candidate path (a viewport
    nudge and a re-read) instead of clicking empty floor (D127).
    """
    ordered = sorted(boxes, key=lambda box: _kind_rank(kinds.get(box_key(box))))
    tried = [box for box in ordered
             if kinds.get(box_key(box)) not in CLICK_KINDS_WITHOUT_EVIDENCE]
    return tried


def pending_target(state, plan, *, tries=3):
    """The target to click on the map, reusing a click that has not settled yet (D197).

    Measured on `packaged-mirror-20261025-005408`: 29 map clicks produced 2 accepted, 10
    `superseded` and 10 `unjudged`, and every superseded one was the loop chasing a
    candidate list that had moved on.  A click that has not been answered is not evidence
    that another target is better: while one is pending, click it again (bounded by
    `tries`) and let the page answer before the offer is re-read.

    Measured again on 592 settled clicks (2026-10-25): the first attempt at a target is
    accepted 22% of the time and the **second only 3%** (2 of 74), so a re-send is almost
    always a wasted input.  D197's reuse is therefore capped at one extra attempt (D204).
    """
    pending = (state or {}).get('map_pending')
    if not pending:
        return plan.get('target'), False
    budget = min(int(tries), REUSE_LIMIT)
    if budget <= 0:           # an explicit zero means never reuse
        return plan.get('target'), False
    used = int((state or {}).get('map_retries') or 0)
    if used >= budget:
        state['map_retries'] = 0
        return plan.get('target'), False
    state['map_retries'] = used + 1
    return list(pending), True


def blind_map_boxes(directory, record):
    """Ranked click boxes for a page that looks like a map but was not named as one.

    `candidates_of` refuses a scene that is not `MAP`, and the one screen this matters
    on is the map whose theme pack the reader could not read: the header is there, the
    destinations are drawn, and nothing is offered because the page has no name
    (evidence/runtime/packaged-mirror-20261025-033318: 21 map reads, 0 offers, 0 clicks).
    So this reader skips the name and the adjacency filter -- the party is often what
    could not be read in the first place -- and keeps only the page's own chrome out.
    The order is the reader's own kind rank, which is all the frame can say.
    """
    image, name = frame_for(directory, record)
    if image is None:
        return []
    clicks = map_clicks(image, template=node_badge_template())
    chrome = header_chrome(record)
    if chrome:
        clicks = [item for item in clicks if not inside_chrome(item['box'], chrome)]
    clicks = [item for item in clicks if not overlaps(item['box'], frame_coordinates(MAP_PROGRESS_CONTROL,(image.shape[1],image.shape[0])))]
    kinds = record.setdefault('map_candidate_kinds', {})
    for item in clicks:
        kinds.setdefault(box_key(item['box']), item.get('kind'))
    # Distance beats kind here: on the frame this reader exists for
    # (evidence/runtime/packaged-mirror-20261025-035558/frame-0019.png, party read at
    # (861,209)) the nearest marker is the step the player can take, while the kind
    # order put a marker two hops away first -- so the run clicked a shop it could not
    # reach and three empty tiles, and never tried the adjacent node.
    party = party_point(image)
    steps = []
    if party is not None:
        try:
            from ..mirror_map.map_vision import cyan_step_boxes
            steps = cyan_step_boxes(image, party)
        except (ImportError, ValueError):
            steps = []
        order = {tuple(box): index
                 for index, box in enumerate(rank_by_distance([list(i['box']) for i in clicks], party))}
        clicks.sort(key=lambda item: order[tuple(list(item['box']))])
    else:
        clicks.sort(key=lambda item: _kind_rank(item.get('kind')))
    # The outlined step comes first: it is the one the game is offering, and the badge
    # reader does not see it at all (D240).
    ranked = [step for step in steps]
    seen = {tuple(step) for step in ranked}
    for item in clicks:
        box = [int(v) for v in item['box']]
        if tuple(box) in seen:
            continue
        if any(abs(box[0] - s0) < 30 and abs(box[1] - s1) < 30 for s0, s1, _w, _h in ranked):
            continue  # the same node, already listed by its outline
        ranked.append(box)
        seen.add(tuple(box))
    return ranked


def rank_by_distance(boxes, party):
    """Nearest first: the step the player can actually take is the closest one."""
    if party is None:
        return list(boxes)
    def _gap(box):
        return ((box[0] + box[2] / 2 - party[0]) ** 2
                + (box[1] + box[3] / 2 - party[1]) ** 2)
    return sorted(boxes, key=_gap)




def party_probe(directory, record):
    """Read the party from the frame this run just recorded, and say what happened.

    Never raises and never sends input: it exists so "the agent said null" and "the
    package can read this frame" stop being one sentence (D286).
    """
    try:
        import cv2
        from ..mirror_map.map_vision import party_point
        path = frame_file(directory).with_suffix('.png')
        image = cv2.imread(str(path))
        if image is None:
            return {'read': False, 'reason': 'the_frame_png_is_not_readable'}
        point = party_point(image)
        return {'read': point is not None, 'point': list(point) if point else None,
                'size': [int(image.shape[1]), int(image.shape[0])],
                'channels': int(image.shape[2]) if image.ndim == 3 else 1,
                'reason': 'the_same_frame_read_here'}
    except Exception as error:  # noqa: BLE001 - a probe must never end a run
        return {'read': False, 'reason': 'probe_failed:%s' % type(error).__name__}

def party_anchor_gap(party, candidates):
    """Why this frame offers no reachable node, or None when it does (D285).

    A frame whose party cannot be read produces an empty candidate list, and the run
    then stops as `no_candidate_node_observed` -- a message about nodes for a failure
    about the party.  Naming the gap where it happens keeps the two apart.
    """
    if party is not None:
        return None
    return 'no_candidate' if not (candidates or ()) else 'no_party'

def party_anchor_source(record):
    """Where the geometry anchor came from, as one of three words.

    Every downstream decision (adjacency, the lattice, centring) starts at the party,
    and until now the journal could not say whether that point was *read* this frame,
    *carried* from the last frame that read it (D266), or *absent* -- so two rounds of
    measurements were taken on an anchor whose provenance was unknown (m18391/m18406).
    This is the field that makes the question answerable; it is derived from the record
    that `candidates_of` already writes, so it cannot disagree with it.
    """
    source = record.get('map_party_source')
    if source in ('read', 'carried', 'none'):
        return source
    if record.get('map_party_from_cache'):
        return 'carried'
    if record.get('map_candidates_refused'):
        return 'none'
    return 'read' if record.get('map_party') else 'none'



def _far_apart(first, second, *, share=1.0):
    """Are two map targets a different decision, or the same tile re-estimated?

    D337 replaced a reused pending target whenever its box key differed, because a
    reuse had once sent a click three tiles from the intent.  `-191421` showed the
    other half of that rule: the planner alternated between two neighbours 160 px
    apart, so every frame "replaced" the last one and no click ever settled.  A
    replacement now has to move at least one tile (``share=1.0`` of the smaller box's
    side) to be treated as a different decision.
    """
    first, second = list(first or ()), list(second or ())
    if len(first) >= 4 and len(second) >= 4:
        side = min(first[2], first[3], second[2], second[3])
        dx = (first[0] + first[2] / 2.0) - (second[0] + second[2] / 2.0)
        dy = (first[1] + first[3] / 2.0) - (second[1] + second[3] / 2.0)
        return (dx * dx + dy * dy) ** 0.5 >= side * share
    return box_key(first) != box_key(second)


def party_on_a_node(party, boxes, *, share=1.2):
    """Whether the party reading stands on a node, i.e. is a plausible anchor.

    The board gate alone is not enough: live `packaged-mirror-20261025-075247` read the
    party at (162, 430) of 1920x1080 -- inside the board fractions, so every gate passed --
    while the nodes were elsewhere, the adjacency filter then emptied the candidate list
    and the run ended `no_candidate_node_observed`.  The party never stands between nodes;
    it stands on one, so a reading with no node within a fraction of a node's own side is
    not the party and must travel the `carried` / `none` path instead of anchoring geometry.

    ``share`` is the fraction of the box side used as the reach, so the rule is expressed
    in the reader's own units (the boxes it found) and not in pixels of one screen size.
    """
    if not party or not boxes:
        return False
    px, py = float(party[0]), float(party[1])
    for box in boxes:
        try:
            x, y, w, h = [float(v) for v in box[:4]]
        except (TypeError, ValueError):
            continue
        cx, cy = x + w / 2.0, y + h / 2.0
        reach = max(8.0, share * max(w, h))
        if ((px - cx) ** 2 + (py - cy) ** 2) ** 0.5 <= reach:
            return True
    return False


def node_sized_boxes(clicks, *, width, floor_share=0.05):
    """A click must land on a node, and a node is a big box.

    Live `packaged-mirror-20261031-131917` clicked 42 times and was accepted 3: every
    target was a 40x40 box (`neutral_outline_candidate`, `lit_ring`), i.e. the ornament
    drawn on a node rather than the node.  The node itself is `0.10 * width` across
    (190 px at 1920).  So: keep only boxes at node scale, and when a frame offers
    nothing but small boxes, grow those to node size around their own centre instead
    of clicking the ornament.
    """
    sizes = [int(item['box'][2]) for item in clicks]
    widest = max(sizes) if sizes else 0
    min_side = max(48, int(round(float(floor_share) * float(width))))
    kept = [item for item in clicks if int(item['box'][2]) >= min_side]
    expanded = 0
    info = {'min_side': min_side, 'widest': widest, 'kept': len(kept), 'expanded': 0}
    # A small box the page itself draws is the next step, not an ornament (D436).  Live
    # A/B on one frame: a 40x40 `lit_ring` at the tile centre opened the node preview
    # (frame diff 11.16) while the 190px gold badge did nothing (0.13).  Dropping the
    # ring for being small is what left the loop with only the badge to press.
    page_drawn = ('lit_ring', 'chevron_target', 'highlighted_node', 'cyan_node', 'path_node',
                  'bright_lit_icon','lit_icon')
    grown_from_small = []
    side = max(min_side, int(round(0.10 * float(width))))
    for item in clicks:
        if int(item['box'][2]) >= min_side or item.get('kind') not in page_drawn:
            continue
        x, y, w, h = [int(v) for v in item['box']]
        cx, cy = x + w // 2, y + h // 2
        point = item.get('point') or (cx, cy)
        grown_from_small.append(dict(item, box=[cx - side // 2, cy - side // 2, side, side],
                                     point=(int(point[0]), int(point[1])),
                                     grown_from='small'))
    if grown_from_small:
        kept = kept + grown_from_small
        info['grown_from_small'] = len(grown_from_small)
        info['expanded'] = len(grown_from_small)
    if not kept and clicks:
        side = widest if widest >= min_side else max(min_side, int(round(0.10 * float(width))))
        for item in clicks:
            x, y, w, h = [int(v) for v in item['box']]
            cx, cy = x + w // 2, y + h // 2
            point = item.get('point') or (cx, cy)
            kept.append(dict(item, box=[cx - side // 2, cy - side // 2, side, side],
                             point=(int(point[0]), int(point[1]))))
            expanded += 1
        info['expanded'] = expanded
    info['kept'] = len(kept)
    return kept, info


DECORATION_KINDS = ('lattice_step', 'badge_mark', 'node_away_from_player',
                    'neutral_outline_candidate', 'relaxed_node')


def guess_candidates(image, clicks, *, kinds=None):
    """The nodes a frame marks even when the party cannot be read.

    A gold badge sits on a node the game will accept one step later.  Without a party the
    loop used to answer "no candidates" and stop, which is right for a *click* and wrong
    for a *read*: live `packaged-mirror-20261031-133626` offered six of them on every MAP
    frame for ten minutes and walked nowhere.  So the badges become candidates, nearest to
    the frame's centre first, and the caller records that they were guessed.
    """
    wanted = {'gold_badge_node', 'lit_ring', 'lit_node', 'chevron_target',
              'highlighted_node', 'cyan_node'}
    height, width = image.shape[:2]
    centre = (width / 2.0, height / 2.0)
    rows = []
    for item in clicks or ():
        kind = item.get('kind')
        if kinds is not None:
            kind = kinds.get(kind, kind)
        if kind not in wanted:
            continue
        box = [int(v) for v in item['box'][:4]]
        if box[2] < 96 or box[3] < 96:
            continue
        rows.append((abs(box[0] + box[2] / 2 - centre[0]) + abs(box[1] + box[3] / 2 - centre[1]), box))
    rows.sort(key=lambda pair: pair[0])
    return [box for _, box in rows]


def _board_key(boxes):
    """A fingerprint of the board's own boxes, so a carried answer cannot outlive a change."""
    return sorted(tuple(int(v) for v in (item.get('box') if isinstance(item, dict) else item)[:4])
                  for item in (boxes or ()))


def _same_board(record, board):
    if board is None:
        return False
    return _board_key(record.get('map_candidates') or []) == board


def train_distance_ok(point, party, side, *, low=0.8, high=1.6):
    """Is this extrapolation where its own formula says it must be? (D413)

    ``train_next_point`` answers ``party + 2 * (head - party)``: the *direction* is read off
    the head marker and the *distance* is fixed at twice that.  So the result belongs one to
    two steps away, whatever the zoom, the theme or the resolution -- that is algebra, not a
    tuned constant.  Live `-181512` answered (293,796) for a party at (863,456): 910 px,
    nearly five steps, which means the thing it called a head marker was not one.  The
    formula stays as it is; this check rejects the *input*.
    """
    if point is None or party is None or not side:
        return True
    distance = abs(float(point[0]) - float(party[0])) + abs(float(point[1]) - float(party[1]))
    return float(low) * side <= distance <= float(high) * side


def train_distance_bounds(side):
    """The window `train_next_point` must land in, given this frame's step (D414)."""
    return 0.8 * float(side), 1.6 * float(side)


def _promote_lead(ordered, record):
    """Put the mechanism the step table prefers first (D404/D409).

    Called after every mechanism has recorded its answer — the table cannot be
    consulted before the train extrapolation exists, which is what made one step
    alternate between two tiles.
    """
    # One owner for "who goes first" (D404): the three mechanisms only record their answer,
    # this table decides which one leads, and everything else keeps the order it had.
    _source, _lead = step_preference(record)
    if _lead is not None:
        # `train_next` synthesises its box from the extrapolated point (side = 0.10 width),
        # so it never equals a detected box to the pixel: match by centre, not by corners
        # (live `-172710` had lead None on every frame while train_next was present).
        _lead_cx = float(_lead[0]) + float(_lead[2]) / 2.0
        _lead_cy = float(_lead[1]) + float(_lead[3]) / 2.0
        _tol = max(float(_lead[2]), 190.0) / 2.0

        def _same(box):
            return (abs(float(box[0]) + float(box[2]) / 2.0 - _lead_cx) <= _tol
                    and abs(float(box[1]) + float(box[3]) / 2.0 - _lead_cy) <= _tol)

        _hit = [box for box in ordered if _same(box)]
        _distances = [int(abs(float(box[0]) + float(box[2]) / 2.0 - _lead_cx)
                          + abs(float(box[1]) + float(box[3]) / 2.0 - _lead_cy))
                      for box in ordered]
        # Record the miss as loudly as the hit: three rounds went into guessing why lead
        # stayed None while the list it searched was never printed (D407).
        record['map_step_lead'] = {
            'source': _source,
            'lead': [int(v) for v in _lead[:4]],
            'ordered': len(ordered),
            'hit': bool(_hit),
            'nearest_px': min(_distances) if _distances else None,
            'centres': [[int(float(box[0]) + float(box[2]) / 2.0),
                         int(float(box[1]) + float(box[3]) / 2.0)]
                        for box in ordered[:6]],
        }
        if _hit:
            ordered = _hit[:1] + [box for box in ordered if box is not _hit[0]]
            record['map_step_lead']['box'] = [int(v) for v in _hit[0][:4]]
        else:
            # The arrow is the game's own "next step is this way", and the adjacency filter
            # is our inference: when they disagree the game wins, so the lead is appended
            # even if `ordered` never contained it (live `-173218`: ordered 1, lead 352 px
            # away).  `added` keeps "it was already there" apart from "we put it there".
            ordered = [_lead] + [box for box in ordered]
            record['map_step_lead']['added'] = True
            record['map_step_lead']['box'] = [int(v) for v in _lead[:4]]
    # The warm bracket is a *node type*, not the step the game has selected: the operator
    return ordered


def _on_axis(box, party, axis, *, share=0.5):
    """Whether ``box`` sits inside the cone the page's arrow points into."""
    cx, cy = box[0] + box[2] / 2.0, box[1] + box[3] / 2.0
    dx, dy = cx - party[0], cy - party[1]
    length = (dx * dx + dy * dy) ** 0.5
    if length < 1e-6:
        return True
    cos = (dx * axis[0] + dy * axis[1]) / (length * ((axis[0] ** 2 + axis[1] ** 2) ** 0.5))
    return cos >= share


def hard_presses(progress):
    """How many presses of Hard a difficulty record still waits for (old records: one)."""
    pending = progress.get('pending')
    return int(pending.get('attempts') or 1) if pending else 0


def unfit_shop(record):
    """What a shop that buys nothing more offers the planner: its dialog's Cancel, or None.

    None leaves the planner with Leave, which spends nothing.
    """
    from ..shop.shop_vision import native_purchase_dialog
    dialog = native_purchase_dialog([Text(t['text'], tuple(t['box']), t['score'])
                                     for t in record.get('ocr', [])], record.get('size') or (1920, 1080))
    if dialog is None:
        return None
    return {'cancel': list(dialog['cancel'].box),
            'cancel_reason': 'a_shop_reading_that_did_not_fit_buys_nothing_more'}


#: A mismatch is read this many more times before the run goes on (player, 2026-12-10).
MISMATCH_REREADS = 2
#: Seconds between presses sent in one step (the rest of a saved deployment order).
BURST_GAP = 0.45
#: Seconds before a page one look could not prove is looked at again: a fade or a row of
#: cards sliding in needs time, not only another frame.
REREAD_PAUSE = 1.0
#: How often one run may press Hard on the floor-1 pack page before it stops by name.
HARD_SWITCH_ATTEMPTS = 2


def _gift_score_policy():
    """The gift score table (gift_score), read from the installed assets."""
    from ..gifts import gift_score
    return gift_score.load(ROOT / 'assets/resource/base')


def _connected_candidates(look):
    """The nodes joined to the train by a drawn track, when the page shows them."""
    if look.alternatives:
        # Measurement returns all independently supported bodies. Keep selection
        # in this planner consumer, using its existing nearest-step preference.
        look.alternatives=sorted(look.alternatives,key=lambda row:
            (_kind_rank(row.get('candidate_kind','lit_ring')),row['step']))
        # Events first where the map offers one (the player's rule, 2026-12-10): a
        # node without a coin badge is not a fight (map_node_kinds).
        from maalimbus.mirror import event_score
        from maalimbus.mirror_map import map_node_kinds
        try:
            weights=event_score.load_policy(ROOT/'assets/resource/base')['map_node']
        except (OSError,ValueError):
            weights=None
        look.alternatives,node_kinds=map_node_kinds.order(look.alternatives,look.image,weights)
        for row,kind in zip(look.alternatives,node_kinds):
            row['node_kind']=kind
        connected=look.alternatives[0];look.boxes=[row['target'] for row in look.alternatives]
        box = connected['target']
        look.record.update(map_connected_step=connected, map_party=connected['party'],
                      map_party_source='locomotive', party_node=connected['party'],
                      map_seen_node=True,
                      map_frame_seen=dict(image=look.name, size=list(look.image.shape[:2]),
                                          party=connected['party']),
                      map_connected_alternatives=look.alternatives,
                      map_candidate_kinds={box_key(row['target']):row.get('candidate_kind','lit_ring')
                                           for row in look.alternatives},
                      map_step_reach=dict(step=max(row['step'] for row in look.alternatives),
                                          reach=round(1.25 * max(row['step'] for row in look.alternatives)),
                                          source='measured_connected_segment', before=len(look.boxes), after=len(look.boxes)),
                      map_candidate_scores=[dict(box=row['target'],kind=row.get('candidate_kind','lit_ring'),final_rank=i+1,
                          policy='no_coin_event_first_then_kind_then_nearest_step',distance_px=row['step'],
                          node_kind=row.get('node_kind'),
                          **{k:row[k] for k in ('warm_share','saturated_share','bright_share') if k in row})
                          for i,row in enumerate(look.alternatives)])
        return look.name, look.boxes
    return None


def _read_party(look):
    """Where the party stands, and which picture and reading said so."""
    look.party, look._party_source = map_vision.party_tracked(look.image, look.previous_party)
    if look._party_source == 'tracked':
        look.record['map_party_source'] = 'tracked'
    # `-154351` answered `adjacency {before: 1, after: 1}` and `offered 0` together, and
    # `party_snap_failed` never fired: the list had already been emptied by the
    # `fallback_party is None` return, while the step's own anchor read (1091,252) was on
    # the same frame.  So the two readings disagree and this line says which way: `read`
    # is this function's own reading, `fallback` is what the caller handed over, and
    # `size` names the frame it was read from (D319).
    _read_party = None if look.party is None else [int(v) for v in look.party]
    look.record['map_party_in_candidates'] = {
        'read': _read_party,
        'size': [int(look.image.shape[1]), int(look.image.shape[0])],
        'fallback': None if look.fallback_party is None else [int(v) for v in look.fallback_party]}
    # Which picture and which size this process read (D310).  Live `-150912` shows
    # `record_party: None` while the repository, on the same run's archived frame, answers
    # (1091,252) -- the reader itself has been proven right at 720p and 1080p, so the only
    # remaining variable is the input: this line names it.
    look.record['map_frame_seen'] = {'image': look.name,
                                'size': [int(v) for v in look.image.shape[:2]],
                                'party': None if look.party is None else [int(v) for v in look.party]}
    # The chevron the page draws is its own statement of which step it will accept,
    # and every reading of it needs the party: this caller never passed it, so
    # `chevron_target` was answered None for its whole life and the ranking fell back
    # to distance (live `-135349`: nine clicks at a node the page never accepted, with
    # an arrow one tile away).  The party is read for the adjacency filter anyway (D299).
    # A party cannot move more than a step between two frames, and that is a kinematic
    # limit rather than a geometric one: live `-182829` frame 2 read (489,326) on blank
    # screen while the flame was still at (860,210) -- 530 px, 2.8 steps -- and every
    # candidate was then filtered against that point (D415/D416).  The previous centre is
    # the better answer when the new reading is impossible; without one there is nothing to
    # compare against and the reading stands.
    _previous_party = look.record.get('party_node')
    if look.party is not None and _previous_party is not None:
        _jump_limit = 0.12 * look.image.shape[1]
        _jump = abs(float(look.party[0]) - float(_previous_party[0])) + abs(
            float(look.party[1]) - float(_previous_party[1]))
        if _jump > _jump_limit:
            look.record['party_jumped'] = {'read': [int(v) for v in look.party],
                                      'previous': [int(v) for v in _previous_party],
                                      'jump': int(_jump), 'limit': int(_jump_limit)}
            look.party = (float(_previous_party[0]), float(_previous_party[1]))


def _read_nodes(look):
    """The nodes the page offers and the one the party stands on."""
    look.clicks = map_clicks(look.image, template=node_badge_template(), player=look.party)
    look.record['map_native_glyphs']=[item['native_glyph'] for item in look.clicks if item.get('native_glyph')]
    look.record['map_filter_funnel'] = {'raw': len(look.clicks)}   # D410: 真漏斗，每一层记一次
    # A reading has to be on the board the game drew, and the board is exactly the boxes
    # `map_clicks` found -- not a fraction of the screen.  Live `-165116` read the flame at
    # (862,552) while `glow_point` answered (860,209): the grey decoration above the
    # lattice, inside the old 0.10-0.90 h band.  The boxes do not lie (D390).
    if look.party is not None and not map_vision.inside_lattice(look.party, look.clicks):
        look.record['party_outside_lattice'] = {'party': [int(look.party[0]), int(look.party[1])],
                                           'boxes': len(look.clicks)}
        look.party = None
        look.clicks = map_clicks(look.image, template=node_badge_template(), player=None)
    # The party stands on a node and the node does not move, so the reading is only needed
    # once: snap it to that node's centre and keep the centre until the loop actually
    # walks.  Without this the board's 17 fixed boxes get a different "nearest" answer
    # every frame (D393).
    _nearest_px = None
    if look.party is not None and look.clicks:
        def _centre(item):
            box = item.get('box') if isinstance(item, dict) else item
            return (box[0] + box[2] / 2.0, box[1] + box[3] / 2.0)
        _nearest_px = min(int(abs(look.party[0] - _centre(item)[0])
                             + abs(look.party[1] - _centre(item)[1])) for item in look.clicks)
    if look._party_source=='locomotive' and look.party is not None:
        _confirmed=look.party
        look.record['map_locomotive_anchor']=list(look.party)
    else:
        look.party, _confirmed = map_vision.lock_party_to_node(
            look.party, look.clicks, previous=look.record.get('party_node'))
    look.record['party_node'] = list(_confirmed) if _confirmed else None
    look.record['party_nearest_px'] = _nearest_px
    look.record['map_seen_node'] = True


def _drop_decorations(look):
    """Drawings and page buttons are framed like nodes but cannot be walked to."""
    # 节点上画着装饰，装饰也是框：实跑 `-135856` 的 22 次点击里绝大多数 target 是
    # `lattice_step`（装饰），距离我方 297-485 px（1.5-2.5 格），点了页面不动。
    # 只保留“节点语义”的读法，装饰留给 `guess_candidates` 之外的分析。
    _real = [item for item in look.clicks if item.get('kind') not in DECORATION_KINDS]
    if _real:
        look.clicks = _real
    look.record['map_filter_funnel']['after_decoration'] = len(look.clicks)

    # D331: what the drawn line says, recorded before any decision uses it.  The share of lit
    # pixels along the segment is the only reading that separates a connected tile from a bare
    # one on this screen (median grey 4, p90 22), so it is measured here and kept next to the
    # party the step already records.
    _party_for_line = look.party if look.party is not None else look.fallback_party
    if _party_for_line is not None:
        look.record.setdefault('map_lattice', {})['line_step'] = map_vision.neighbour_by_line(
            look.image, _party_for_line, [list(item['box']) for item in look.clicks])
    chrome = header_chrome(look.record)
    if chrome:
        look.clicks = [item for item in look.clicks if not inside_chrome(item['box'], chrome)]
    # The map page's own progress button is warm and framed like a node, so it was offered
    # as a destination -- and because opening it dims the board, the party reading moved and
    # the click was booked `accepted` (evidence/runtime/packaged-mirror-20261023-050219:
    # the only two acceptances are target=[1780,8,128,104], the progress button, while all
    # six real nodes came back `rejected`).  A control is never a destination.
    look.clicks = [item for item in look.clicks if not overlaps(item['box'], frame_coordinates(MAP_PROGRESS_CONTROL,(look.image.shape[1],look.image.shape[0])))]


def _keep_reachable(look):
    """Only a node one step from the party can move it; note what each box is."""
    # Only a node one step from the party can move it.  Without this filter the list
    # was ordered but unconstrained, so runs kept clicking nodes two or more steps out
    # and every verdict came back `rejected` while the party stood still
    # (evidence/runtime/packaged-mirror-20261022-085428: party (1052,562), targets from
    # (576,361) outward).  If the party cannot be read the list is left whole, because
    # an unread party must not leave the run with nothing to try.
    if (look.party is not None and look._party_source!='locomotive'
            and not party_on_a_node(look.party, [item['box'] for item in look.clicks])):
        # Inside the board is not the same as on a node (D280): the live reading
        # (162, 430) passed every fraction gate and then emptied the candidate list.
        look.record['map_party_rejected'] = [int(v) for v in look.party]
        # A refused reading is the node's own marker a constant offset away (D306), so the
        # row it belongs to is adopted instead of dropping the anchor altogether.
        snapped = map_vision.nearest_centre(look.party, [item['box'] for item in look.clicks])
        if snapped is None:
            # When the row snap also fails the anchor is dropped, and a dropped anchor is
            # what empties the candidate list -- `-154148` answered `adjacency {after: 1}`
            # and `map_nodes_offered {offered: 0}` together, and this branch is the only
            # place between them.  How far the nearest box actually was decides whether
            # that drop is right or whether the snap rule is too strict (D318), so the
            # measurement is written here instead of being inferred later.
            nearest = None
            for item in look.clicks:
                box = item['box']
                gap = max(abs(box[0] + box[2] / 2 - look.party[0]),
                          abs(box[1] + box[3] / 2 - look.party[1]))
                if nearest is None or gap < nearest[0]:
                    nearest = (gap, [int(v) for v in box])
            look.record['party_snap_failed'] = {
                'read': [int(v) for v in look.party],
                'nearest_px': None if nearest is None else int(round(nearest[0])),
                'nearest_box': None if nearest is None else nearest[1]}
            look.party = None
        else:
            look.record['party_snapped'] = {'read': [int(v) for v in look.party],
                                       'snapped': [int(v) for v in snapped]}
            look.party = snapped
    # The verdict that follows this click must carry the same party the candidates
    # were filtered against; nothing else records it (see `_map_verdict`).
    # D147: `party_point` can answer with an array, and `if party` on an array is a
    # ValueError, not a truth test.  Measured 2026-10-24
    # (packaged-mirror-20261024-155435): the run ended with "The truth value of an
    # array with more than one element is ambiguous" one event after its first read.
    party_source=('locomotive' if look._party_source=='locomotive' and look.party is not None
                  else 'read' if look.party is not None else 'none')
    # Perception and click targets have different scales. A unique 40px native
    # party mark remains an anchor even when node_sized_boxes drops ornaments
    # from the 190px destination targets. Multiple marks do not name one party.
    lit_boxes=[item['box'] for item in look.clicks if item.get('kind')=='lit_node']
    if len(lit_boxes)==1:
        lit_box=lit_boxes[0]
        lit_centre=(int(lit_box[0])+int(lit_box[2])//2,
                    int(lit_box[1])+int(lit_box[3])//2)
        if look.party is None:
            look.party=lit_centre;party_source='lit_node'
        elif abs(int(look.party[0])-lit_centre[0])+abs(int(look.party[1])-lit_centre[1])<=60:
            look.party=lit_centre;party_source='lit_node_refined'
    look.record['map_party'] = [int(v) for v in look.party] if look.party is not None else None
    look.record['map_party_source'] = party_source
    look.clicks, _size = node_sized_boxes(look.clicks, width=look.image.shape[1])
    look.record['map_click_size'] = dict(_size)
    look.boxes = [list(item['box']) for item in look.clicks]
    # The kind the reader gave a box never reached the journal, so a verdict could say
    # which box was refused but not what the reader thought it was -- and `map_clicks`
    # returns nine kinds across the archive (`gold_badge_node`, `lattice_step`,
    # `lit_icon`, `bright_lit_icon`, `lit_ring`, ...).  A click that lands and a click
    # that does nothing differ by kind, and that is the question the next run has to
    # answer (D75).  The kind travels on the record the same way the party does.
    # Keyed by the box as text, not as a tuple: this dict travels into the loop's state
    # and the final result, and a tuple key makes `json.dumps` raise
    # `TypeError: keys must be str, int, float, bool or None, not tuple` -- live run
    # `packaged-mirror-20261023-233056` ended with `callback_failed` for exactly that.
    look.record['map_candidate_kinds'] = {box_key(box): item.get('kind')
                                     for box, item in zip(look.boxes, look.clicks)
                                     if item.get('kind')}


def _without_party(look):
    """No party was read: say what the page did show."""
    if look.party is None:
        # No party, no adjacency, no click.  Every frame of
        # `evidence/runtime/packaged-mirror-20261022-090550` read None while the board
        # band stopped short of where the party stood, and the "unread party filters
        # nothing" fallback then let the loop spend six clicks on nodes two steps away.
        # A frame that cannot say where the party is must say so, not guess -- and it
        # must say *which* reading failed: live
        # `evidence/runtime/packaged-mirror-20261025-061838/frame-0001.png` read 8
        # candidates (6 gold badges) with the party unreadable, and the run died with
        # `no_candidate_node_observed`, which points at the nodes and not at the party.
        if look.fallback_party is None:
            # ... but a frame with a gold badge on it is a frame that says where a walkable
            # node is, and refusing every candidate there is how `-133626` spent 600 s on
            # the first floor: 27 frames offered 6 gold badges each and answered 0
            # candidates.  The badge is the game's own mark for a node reached with one
            # step, so it is a guess with evidence, and the guess is journalled as such.
            _guess = guess_candidates(look.image, look.clicks)
            look.record['map_candidates_refused'] = {'party': None, 'read': len(look.clicks),
                                                'guessed': len(_guess)}
            if _guess:
                look.record['map_candidate_kinds'] = {box_key(b): 'guessed_badge' for b in _guess}
                return look.name, _guess
            return look.name, []
        # The party does not teleport inside one floor, so a frame that cannot read it is
        # not a frame without a party: the last point the same floor produced is the best
        # evidence there is, and it is journalled as such (D266).
        look.party = tuple(int(v) for v in look.fallback_party)
        look.record['map_party'] = [int(v) for v in look.party]
        look.record['map_party_from_cache'] = True
        look.record['map_party_source'] = 'carried'
    return None


def _measure_steps(look):
    """Bosses apart, the drawn edge, and the distance between two nodes on this frame."""
    # Which box the loop tries first is a policy, and the reader has already said what
    # each box is.  `map_clicks` claims in its own docstring that the marked step comes
    # first, but it returns the 190x190 badge tiles before the bright glyph, and a tile's
    # centre is often the empty floor between two nodes: live run
    # `packaged-mirror-20261023-232612` clicked `gold_badge_node` twice and the map
    # refused both (`the_page_stayed_on_the_map_after_the_click`), while the one
    # `bright_lit_icon` box was never reached because it sat fourth in the list.  The
    # bright glyph is the game's own "this is the step it will accept" mark, so it goes
    # first; the tie inside a rank keeps the reader's order.
    # D127: rank by what the reader called the box and drop the kinds that have never
    # moved the party.  An empty list is a verdict: the window nudges the view instead.
    look.boss_boxes = [list(item['box']) for item in look.clicks if item.get('kind') == 'boss_node']
    walkable = [box for box in look.boxes if list(box) not in look.boss_boxes]
    # The room that ends the floor is drawn beside the last node, not on the ring the
    # player can already reach: the band filter is right for ordinary nodes and wrong for
    # it (measured 2026-10-25: boss centre 711 px from the player against far=430), so the
    # boss keeps its place after the ordered walk rather than being dropped with the rest.
    look.kinds = look.record['map_candidate_kinds']
    look.bosses = [box for box in walkable if look.kinds.get(box_key(box)) == 'boss_node']
    look.rest = [box for box in walkable if box not in look.bosses]
    # The drawn edge names the step the page will accept (D277): the lit segment leaving
    # the party is the game's own statement about which node is reachable, and it is the
    # one adjacency signal that does not depend on the zoom -- `pitch_of` answers None on
    # both retained fixtures, so the distance band kept a two-step box on the 192 px zoom
    # while the same 385 px is one step on the 384 px zoom.
    look.edge = edge_target(look.image, look.party, look.rest or walkable)
    if look.edge is not None:
        look.record['map_edge_target'] = [int(v) for v in look.edge[:4]]
    # The lattice's own step, measured on this frame (D314).  `adjacent_to` falls back to the
    # constant STEP_CENTRES when it cannot measure, and a page whose zoom changed then looks
    # like "no neighbour at all": live `-152830` answered party (1091,252) and candidates 0
    # on four MAP frames, while the same reader gave four candidates on the previous run's
    # zoom.  Recording the measurement is what turns that from a mystery into a number.
    measured = map_vision.pitch_of(look.party, [box for box in (look.rest or walkable)])
    look.record['map_lattice'] = {'pitch': None if measured is None else [int(v) for v in measured],
                             'step_fallback': measured is None,
                             'boxes': len(look.rest or walkable)}
    # The page draws the step it will accept, so when that reading lands the list is cut to
    # the one box it names (D313).  Measured on `-152516`: the party's own tile centre is
    # (1247,264), and the loop spent 14 clicks on (863,264) -- two steps out -- and
    # (1458,264) -- adjacent but with no edge drawn to it, every one `rejected`.  A reading
    # that is empty keeps the old behaviour; nothing is lost when the page says nothing.
    look.record['map_filter_funnel']['before_pick'] = len(look.rest or walkable)


def _pick_steps(look):
    """Cut the list to the steps the page will accept."""
    picked = look.rest
    if look.edge is not None:
        near = [box for box in look.rest
                if abs((box[0] + box[2] / 2) - (look.edge[0] + look.edge[2] / 2)) <= look.edge[2] / 2
                and abs((box[1] + box[3] / 2) - (look.edge[1] + look.edge[3] / 2)) <= look.edge[3] / 2]
        if near:
            # The kept box may be the small glyph the edge is drawn from (a 40x40 ring or
            # badge) rather than the 190px tile it points at.  A glyph's kind sits in
            # `CLICK_KINDS_WITHOUT_EVIDENCE`, so `order_candidates` drops it and the frame
            # ends with zero candidates while the page named the step -- measured offline on
            # `-154855`: edge [1063,227,40,40], kept 1, offered 0 (D321).  The tile holding
            # the edge's centre is the step the page means.
            cx = look.edge[0] + look.edge[2] / 2
            cy = look.edge[1] + look.edge[3] / 2
            holders = [box for box in look.rest
                       if box[0] <= cx <= box[0] + box[2] and box[1] <= cy <= box[1] + box[3]
                       and box[2] >= look.edge[2]]
            promoted = 0
            if holders:
                # A drawn edge is one reading, not a verdict on the whole page: it may move a
                # tile to the front but it may not delete the others (D336).  Measured on
                # `-163056`: this line cut 12 candidates to 1, the kept tile was refused three
                # times, and the loop had nothing else to try.
                best = min(holders, key=lambda box: box[2] * box[3])
                near = [best] + [box for box in look.rest if box != best]
                promoted = 1
            look.record['map_edge_only'] = {'edge': [int(v) for v in look.edge[:4]],
                                       'kept': len(near), 'promoted': promoted,
                                       'dropped': len(look.rest) - len(near)}
            picked = near
    near = adjacent_to(look.party, picked)
    if look.edge is not None and picked and not near:
        # The page drew this step and the step filter disagrees (D317).  Measured on
        # `-153919`: 12 candidates, `map_edge_only {kept: 1, dropped: 11}`, and then
        # `adjacency {before: 1, after: 0}` on all three MAP frames -- the one box the page
        # pointed at was the one box the distance rule refused.  A drawn edge is the game's
        # own statement about reachability; the distance rule is our inference, so the
        # page wins and the disagreement is recorded rather than swallowed.
        look.record['map_edge_overrules_adjacency'] = {
            'edge': [int(v) for v in look.edge[:4]], 'kept': len(picked)}
        near = picked
    # How many candidates the *adjacency* step removed, next to how many the page offered
    # (D316).  `-153050` answered `pitch: None, step_fallback: true` and then `candidates: 0`
    # on three MAP frames without saying whether the page had nothing to give or the step
    # filter ate everything; the two numbers answer that in one line.
    look.record['map_lattice']['adjacency'] = {'before': len(picked), 'after': len(near),
                                          'dropped': len(picked) - len(near)}
    # The page draws the step it will accept; that arrow is the only statement of reachability
    # the screen makes (D328).  It is tried before distance, which measured 0.00 lit pixels on
    # the box it had chosen.
    _arrow = map_vision.arrow_target(look.image, look.party, near) if (look.party is not None and near) else None
    if _arrow is not None:
        look.record['map_arrow_target'] = {'guess': _arrow['guess'], 'gap': _arrow['gap'],
                                      'direction': _arrow['arrow']['direction'],
                                      'target': _arrow['target']}
    look.ordered = order_candidates(near, look.kinds) + look.bosses
    if not look.ordered and near:
        # No rest box holds the edge's centre, so the edge itself is the only reading the
        # page gave for that step, and its kind has no history in
        # `CLICK_KINDS_WITHOUT_EVIDENCE`.  A kind with no history may not veto a step the
        # page drew: the list is kept as read and the window decides (D321, `-154855`).
        look.record['map_edge_without_history'] = {'kept': len(near)}
        # The edge sits on the tile the party is standing on (`-155344`: ring centre
        # (1083,247) against the party's own (1091,252) -- 9 px apart while one step is
        # 192), so clicking it clicks the party's own tile and the game refuses.  The step
        # the edge is about to take is the neighbour one pitch away along its row (D322).
        if look.party is not None:
            one_step = [box for box in look.rest if box[2] >= 100
                        and 150 <= max(abs(box[0] + box[2] / 2 - look.party[0]),
                                       abs(box[1] + box[3] / 2 - look.party[1])) <= 240]
            if one_step:
                # A candidate with no drawn line to the party cannot be walked to: measured on
                # `-160619/frame-0005`, the nearest box scored 0.00 while the other two scored
                # 0.07 and 0.13, and both clicks on the nearest came back `rejected` (D325).
                _lit = [(box, map_vision.line_lit(look.image, look.party,
                                                  (box[0] + box[2] / 2, box[1] + box[3] / 2)))
                        for box in one_step]
                _lined = [box for box, score in _lit if score > 0.03]
                look.record['map_step_line'] = {'scores': [[int(v) for v in box[:4]], score]
                                           for box, score in _lit[:4]}
                if _lined:
                    one_step = _lined
                nearest = min(one_step, key=lambda box:
                              (box[0] + box[2] / 2 - look.party[0]) ** 2
                              + (box[1] + box[3] / 2 - look.party[1]) ** 2)
                look.record['map_edge_step'] = {'from_edge': [int(v) for v in near[0]],
                                           'step': [int(v) for v in nearest]}
                look.ordered = [nearest]
        # D322 set `ordered` to the neighbouring tile; an unconditional `ordered = list(near)`
        # right after it put the party's own ring back, which is why the step was computed
        # and then thrown away (offline: `map_edge_step` right, `offered` wrong).
        if not look.ordered:
            look.ordered = list(near)


def _place_marked_nodes(look):
    """The boss, the hard fight and the marked step, which stand outside the plain grid."""
    if look.edge is not None:
        front = [int(v) for v in look.edge[:4]]
        look.ordered = [box for box in look.ordered if [int(v) for v in box[:4]] == front] +                   [box for box in look.ordered if [int(v) for v in box[:4]] != front]
    # The floor's last node is a red room far outside one pitch, so the band above
    # cannot keep it: measured 2026-10-25 on
    # `evidence/runtime/packaged-mirror-20261025-040555/frame-0004.png`, party (482,347),
    # boss (1026,306,324,248) at 710.9 px while the band keeps 245-406 px.  It is
    # appended after the walk's own steps and never replaces one (D244).
    for box in look.boss_boxes:
        if box not in look.ordered:
            look.ordered.append(box)
    # corrected D205 on 2026-10-25 ("这种高亮框一般代表困难的集中战斗关卡，对应的奖励也会高")
    # -- it marks a hard focused battle whose reward sits a tier or two higher.  So it is
    # recorded as evidence about the destination and never used to reorder the list: the
    # ordering answers "which step can I take", and this answers "what is that step".
    bracket = map_vision.selection_bracket(look.image)
    look.record['map_hard_node'] = None
    if bracket is not None:
        for box in look.ordered:
            if overlaps(bracket, box):
                look.record['map_hard_node'] = [int(v) for v in box]
                break
    # The step the game is offering is often a plain cyan outline that the badge template
    # never matches, so it was absent from the list and no ordering could pick it
    # (D240/D241).  Read after the adjacency filter, because that filter would drop the
    # arc again, and put it first: it is the only box the game itself marks as reachable.
    party_read = party_point(look.image)
    if party_read is not None:
        try:
            steps = [list(box) for box in cyan_step_boxes(look.image, party_read)]
        except (ValueError, TypeError):
            steps = []
        if steps:
            look.kinds = look.record.setdefault('map_candidate_kinds', {})
            for step in steps:
                look.kinds[box_key(step)] = 'cyan_step'
            look.ordered = [[int(v) for v in step] for step in steps] + list(look.ordered)
    # The 190px node box wraps the badge above the tile and the arrow base below it, so its
    # centre sits ~34px below the hexagon the game accepts (`-155917` frame-0005: box centre
    # (1247,264), tile centre about (1236,230)).  Shifting the returned box's centre onto the
    # tile is a click-point correction, not a re-identification: the kind and size stay (D323).
    # A uniform shift was a local observation dressed as a rule: the top row needed -34px and
    # the bottom row needed 0 on the same frame (D326).  Each full-size box now reports the
    # lit-edge centroid inside itself, and the click point follows that measurement.
    # 只能走一格：实测 `-141847` 的 party (861,562) 与目标 (671,230) 相距 368 px ≈ 1.9 格，
    # 点它当然不动。格距取本帧节点框边长（190），没有大框时退到 0.10*width。
    # The reach is a property of the frame, not of a successful party reading: a step whose
    # party was missed still knows how big a node is here, and the click door needs that
    # number on every map step (measured `-143247`: 3 refusals, and every debug row without
    # `step_reach` because this line sat inside the party branch).
    _sizes_any = [int(box[2]) for box in look.ordered if int(box[2]) >= 96]
    _step_any = _sizes_any[0] if _sizes_any else int(round(0.10 * look.image.shape[1]))
    look.record['map_step_reach'] = {'step': _step_any, 'reach': int(round(1.25 * _step_any)),
                                'before': len(look.ordered), 'after': len(look.ordered)}
    if look.party is not None and look.ordered:
        _sizes = [int(box[2]) for box in look.ordered if int(box[2]) >= 96]
        _step = _sizes[0] if _sizes else int(round(0.10 * look.image.shape[1]))
        _reach = int(round(1.25 * _step))
        # 同一格上的候选不是“下一步”：实跑 `-155429` 点的 (671,264) 距我方 (575,335) 只有
        # 119 px（一格 190），也就是脚下那格的徽章，点下去不动；手动成功那一下在右下一格。
        # 先把不足 0.8 格的候选剔掉，再谈相邻与可达（D373）。
        _stand = int(round(0.8 * _step))
        _off_my_tile = [b for b in look.ordered
                        if max(abs(int(b[0] + b[2] // 2) - int(look.party[0])),
                               abs(int(b[1] + b[3] // 2) - int(look.party[1]))) >= _stand]
        if _off_my_tile:
            look.ordered = _off_my_tile
        _near = []
        for _box in look.ordered:
            _cx = int(_box[0] + _box[2] // 2)
            _cy = int(_box[1] + _box[3] // 2) - int(round(0.18 * _box[3]))
            if abs(_cx - int(look.party[0])) <= _reach and abs(_cy - int(look.party[1])) <= _reach:
                _near.append(_box)
        look.record['map_step_reach'] = {'step': _step, 'reach': _reach,
                                    'before': len(look.ordered), 'after': len(_near)}
        if _near:
            look.ordered = _near


def _lead_step(look):
    """The next stop the game itself draws goes first."""
    # 框中心本来就是六边形中心：在 `-154323/frame-0001` 上并排看了两个点——框中心
    # (671,264) 落在六边形里，而 D345 的 `node_point` (671,230) 落在上方的徽章上。
    # 所以这里**不再平移框**；落点是 `map_clicks` 给的 `point`，框只负责几何（D372）。
    _centred = [[int(v) for v in _box[:4]] for _box in look.ordered]
    look.ordered = _centred
    # 车头图标 + 2(A-P)：游戏自己画出来的“下一站”，比任何推断出来的 kind 都硬（D377）。
    # 一格约等于 0.10 帧宽（实测 190/1920），用它合成一个框放到候选最前面。
    if look.party is not None and look.ordered:
        _previous_party = look.previous_party
        look._side = None
        if look.record.get('map_candidates'):
            try:
                look._side = min(int(box[2]) for box in look.record['map_candidates'] if len(box) >= 4)
            except (TypeError, ValueError):
                look._side = None
        _next = map_vision.train_next_point(look.image, look.party, previous=_previous_party,
                                            side=look._side)
        if _next is None:
            # The head marker is drawn small and is sometimes occluded for a frame or two
            # while the board is still the same board; dropping the extrapolation for those
            # frames lets `edge_target` win alternately, which is what made one step
            # alternate between two different tiles (live `-171940`, D402).
            _carried = look.record.get('map_train_carried')
            if _carried and _same_board(look.record, _carried.get('board')):
                _next = tuple(_carried['point'])
        if _next is not None:
            look._side = int(round(0.10 * look.image.shape[1]))
            _low, _high = train_distance_bounds(look._side)
            if not train_distance_ok(_next, look.party, look._side, low=0.8, high=1.6):
                look.record['map_train_rejected'] = {
                    'point': [int(_next[0]), int(_next[1])],
                    'party': [int(look.party[0]), int(look.party[1])],
                    'distance': int(abs(_next[0] - look.party[0]) + abs(_next[1] - look.party[1])),
                    'step': look._side}
                _next = None
        if _next is not None:
            _train_box = [int(_next[0] - look._side // 2), int(_next[1] - look._side // 2), look._side, look._side]
            look.record['map_train_next'] = {'point': [int(_next[0]), int(_next[1])],
                                        'party': [int(look.party[0]), int(look.party[1])],
                                        'box': _train_box}
            look.ordered = [_train_box] + [box for box in look.ordered if box != _train_box]
            look.record.setdefault('map_candidate_kinds', {})[box_key(_train_box)] = 'train_next'
            look.record['map_train_carried'] = {'point': [int(_next[0]), int(_next[1])],
                                           'board': _board_key(look.clicks)}
    # 空候选也要能返回：`ordered[0]` 在没有候选时是 IndexError，实跑 `-153805` 就是
    # 这么整条 run 崩掉的（D370）。没有候选是正常状态，不是异常。
    look.ordered = _promote_lead(look.ordered, look.record)
    look.record['map_click_centre'] = ({'box': [int(v) for v in look.ordered[0][:4]],
                                   'centre': list(map_vision.tile_centre(look.image, look.ordered[0][:4]))}
                                  if look.ordered else None)


def _note_boxes(look):
    """Say which of the boxes stand on the lit path and on which side of the party."""
    # The plain path: no extrapolation, no commitment, no next_untried.  Read the
    # tiles the page draws and keep the ones one step from the party (D429).
    _party = look.record.get('map_party') or look.fallback_party
    # `record['map_candidates']` is written by the guided path only; reading it here
    # meant the plain path always saw zero boxes (`-201850`: party read, boxes 0 while
    # the same frame gives ten offline).  The plain path reads the tiles itself (D432).
    _boxes = [list(item['box'][:4]) if isinstance(item, dict) else list(item)[:4]
              for item in (look.clicks or ()) if len(item.get('box') if isinstance(item, dict) else item) >= 4]
    _sides = sorted(int(box[2]) for box in _boxes if int(box[2]) > 100)
    look._side = _sides[len(_sides) // 2] if _sides else None
    # A silent branch is indistinguishable from a branch that never ran: print the
    # inputs once per box-mode step so the next run can say which (D432).
    look.record['map_box_path'] = {'party': bool(_party), 'side': look._side, 'boxes': len(_boxes)}
    if _party and look._side:
        def _near(box):
            cx, cy = box[0] + box[2] / 2.0, box[1] + box[3] / 2.0
            dist = ((cx - _party[0]) ** 2 + (cy - _party[1]) ** 2) ** 0.5
            return 0.55 * look._side <= dist <= 1.75 * look._side
        _kept = [box for box in look.boxes if _near(box)]
        if not _kept:
            # Every box the page drew sits too far from where the party reads: on
            # `-200234` that was two boxes with the party at (1236,256), and the run
            # stopped with "no destination" while the page clearly offered nodes.  The
            # nearest box is still the best guess the plain path has; a wrong nearest
            # box at least produces a verdict (D430).
            def _dist(box):
                cx, cy = box[0] + box[2] / 2.0, box[1] + box[3] / 2.0
                return ((cx - _party[0]) ** 2 + (cy - _party[1]) ** 2) ** 0.5
            _pool = look.boxes or _boxes
            _kept = [min(_pool, key=_dist)] if _pool else []
            look.record['map_candidates_farthest_fallback'] = {
                'kept': [list(v) for v in _kept]}
        # A contrast ray alone can point at board decoration. Only the
        # reader that binds this arrow to an independently detected box
        # may eliminate other one-step options.
        _arrow = map_vision.arrow_target(look.image, _party, _kept)
        _axis = _arrow['arrow']['direction'] if _arrow and _arrow['target'] is not None else None
        if _axis and _kept:
            _on = [box for box in _kept if _on_axis(box, _party, _axis)]
            if _on and len(_on) != len(_kept):
                look.record['map_candidates_off_axis'] = {
                    'dropped': len(_kept) - len(_on), 'left': len(_on),
                    'axis': [round(_axis[0], 2), round(_axis[1], 2)]}
                _kept = _on
        if len(_kept) != len(look.boxes):
            look.boxes = _kept
    # Box mode avoids extrapolated targets, but must keep the explicit kind
    # policy: raw detector order puts distant badges before the lit step.
    look.ordered = order_candidates(look.boxes,look.kinds) or look.boxes


def candidates_of(directory, record, *, header_only=False, fallback_party=None,
                  previous_party=None, mode='box'):
    """Ordered click boxes for a MAP page, the step the game marks first.

    Which nodes the run may step to depends on the paths drawn under the dots, and
    that connectivity is not readable from a frame, so the list is ordered and only the
    page's own chrome is dropped: the window tries the rest in turn and stops at the
    first that really opens the panel, and a click on an unreachable node is a harmless
    no-op. The order comes from map_vision.map_clicks: the desaturated-bright glyph the
    game uses to mark the step it will accept, then the crescent-badge nodes away from
    the player.
    """
    look = SimpleNamespace(record=record, fallback_party=fallback_party, previous_party=previous_party)
    if look.record['scene'] != 'MAP' and not header_only:
        return None, None
    # The frame this record describes, not the newest one on disk (D307).  `latest_frame`
    # answers the last image written, and by the time a replay or a late verdict asks for
    # the candidates the directory may already hold a later page: measured 2026-10-25 on
    # `-144303`, whose `frame-0001.json` says `scene: GIFT_PICK` while `latest_frame`
    # returned `frame-0059.png` -- so every offline reading of "the candidates of that
    # record" was taken from a different picture, which is why the pool looked like ten
    # boxes online and six offline.
    look.image, look.name = frame_for(directory, look.record)
    if look.image is None:
        return None, None
    # The train sprite and a coloured outgoing segment measure their own pitch.
    # A clickable box is not a ruler: the actual post-shop frame has190px boxes
    # but384px between node centres. Keep this independent measurement out of
    # the legacy badge/chevron fallback filters that assume the two are equal.
    from maalimbus.mirror_map.map_node_geometry import connected_nodes, gold_path_support
    texts = [Text(item['text'], tuple(item['box']), item['score']) for item in look.record.get('ocr') or ()]
    header = map_header(texts, (look.image.shape[1], look.image.shape[0]))
    if header is not None and header.floor is not None:
        look.record['map_board'] = (header.floor, header.pack.casefold())
    look.alternatives = connected_nodes(look.image,template=node_badge_template())
    decided = _connected_candidates(look)
    if decided is not None:
        return decided
    _read_party(look)
    _read_nodes(look)
    _drop_decorations(look)
    _keep_reachable(look)
    decided = _without_party(look)
    if decided is not None:
        return decided
    _measure_steps(look)
    _pick_steps(look)
    _place_marked_nodes(look)
    _lead_step(look)
    if mode == 'box':
        _note_boxes(look)
    rail = gold_path_support(look.image, look.record.get('map_party'), look.ordered) if (
        look.record.get('map_board') and look.record.get('map_party_source') in ('locomotive', 'read')) else {}
    if rail:
        look.ordered = sorted(look.ordered, key=lambda box: tuple(box) not in rail)
        look.record['map_gold_path_supported'] = [list(box) for box in look.ordered if tuple(box) in rail]
    look.record['map_candidate_scores']=[dict(box=list(box),kind=look.kinds.get(box_key(box)),
        kind_priority_score=len(CLICK_KIND_ORDER)-_kind_rank(look.kinds.get(box_key(box))),
        gold_path_support=rail.get(tuple(box)),
        final_rank=index+1) for index,box in enumerate(look.ordered)]
    return look.name, look.ordered


def check_of(directory, record, *, page=None):
    """The identity slot a skill check should be rolled by, or ``None``.

    The check page prints an odds caption over every identity card, and OCR merges the
    whole row into one token, so the captions are matched as templates instead (see
    maalimbus.mirror.event_vision). The best trusted slot's card box is what the plan clicks.

    ``page`` is the scene the run loop resolved, and it is what gates this reading: a
    check whose question the recogniser has not learned yet is still named EVENT_CHECK
    by resolve_scene's Commence fallback while its raw scene stays UNKNOWN.
    """
    if (page or record['scene']) != 'EVENT_CHECK':
        return None
    stage = check_stage(record.get('ocr') or ())
    if stage:
        return {'stage': stage}
    image, name = frame_for(directory, record)
    if image is None:
        return None
    scores = odds_scores(image)
    slot = best_check_choice(scores)
    if not slot:
        return None
    height, width = image.shape[:2]
    chosen = next((item for item in scores if item['index'] == slot), {})
    return {'slot': slot, 'tier': chosen.get('tier'),
            'box': check_box(slot, (width, height)), 'frame': name,
            'odds': scores}


def overlay_hit(registry, directory, record):
    """True when the guide book is on screen.

    Only identities that exist *without* the book count here: the book's carousel
    dots and the template of its own continue control. The page-turn triangle is
    deliberately not an identity -- it shares its right-hand band with other UI, and
    in live run window-20261006-034009 that turned twelve team page observations
    into "tutorial" clicks on the Details button.
    """
    image, name = frame_for(directory, record)
    if image is None:
        return None
    size = tuple(record.get('size') or ())
    if len(size) == 2 and record.get('ocr'):
        records = [Text(item['text'], tuple(item['box']), item['score'])
                   for item in record['ocr']]
        if carousel_dots(records, size):
            return True
    arrows = page_turn_arrows(image)
    if not arrows.get('previous') and not arrows.get('next'):
        return False
    height, width = image.shape[:2]
    observation = {'size': [width, height],
                   'image_sha256': record.get('image_sha256')}
    report = evaluate(registry, observation, page='tutorial',
                      image_path=str(directory / name),
                      template_root=ROOT / 'assets/resource/base')
    for page in report['pages']:
        for anchor in list(page.get('identity') or []) + list(page.get('controls') or []):
            if anchor.get('id') == 'tutorial.next_glyph':
                return anchor.get('hit')
    return None


def arrows_of(directory):
    """The guide overlay's live page-turn triangles, or ``None`` without a frame."""
    image, _name = latest_frame(directory)
    if image is None:
        return None
    return page_turn_arrows(image)


def resolve_scene(registry, directory, record):
    """Page identity, with the tutorial overlay taking precedence while it is up."""
    scene = record['scene']
    # The skill check prints its question several ways, and a wording the locale has
    # not learned yet would leave the rolled page UNKNOWN while the run waited out its
    # clock (build/window-run84.json). Its Commence button exists nowhere else, so the
    # button names the page whatever the question says.
    if scene == 'UNKNOWN' and check_stage(record.get('ocr') or ()) == 'commence':
        scene = 'EVENT_CHECK'
    return resolve_overlay(scene,
                           overlay_hit=bool(overlay_hit(registry, directory, record)))


def team_state(record, controls):
    """The pre-battle page's per-card participation badges, or ``None``.

    The page opens with 0/12 picked and a dark Battle! button, so the driver has to
    hand the planner what is already in the team rather than clicking blind.
    """
    size = tuple(record.get('size') or ())
    if len(size) != 2 or not record.get('ocr'):
        return None
    records = [Text(item['text'], tuple(item['box']), item['score'])
               for item in record['ocr']]
    boxes = [controls.get('pre_battle.card_%02d' % index)
             for index in range(1, CARD_COUNT + 1)]
    if not any(boxes):
        return None
    local=record.get('local_ocr',[])
    # Legacy frames can contain stringified provider objects. They establish no
    # availability proof; retain the original bytes and use only typed records.
    availability=next((p for p in (local if isinstance(local,list) else [])
                       if isinstance(p,dict) and p.get('purpose')=='deployment_availability'
                       and p.get('accepted') is True),None)
    return {'availability':availability,'unavailable':list((availability or {}).get('unavailable',[])),
            'states': card_states(records, boxes, size),
            'participants': participants(records, size),
            'numbers': assignment_numbers(records, boxes, size),
            # The header says which saved team the game put on this page. Without it
            # the plan's keywords come from the rotation's slot alone, and a run that
            # resumed someone else's exploration would shop for the wrong team
            # (2026-10-24: gifts planned for slot 2's Charge/Tremor while the game had
            # slot 1's Bleed in play).
            'saved_team': selected_saved_team(records, size),
            'saved_team_word': (saved_team_header(records, size) or {}).get('word'),
            'saved_team_box': (saved_team_header(records, size) or {}).get('box')}


def team_verdict(seen, wanted):
    """Does the saved team the screen shows match the slot this run planned for?

    ``seen`` is the page's own ``TEAMS # N`` header; ``wanted`` is the slot the
    rotation (or ``--team``) picked. Unknown on either side is not a verdict: a
    page that could not be read must not be turned into a mismatch.
    """
    if seen is None or wanted is None:
        return {'kind': None, 'seen': seen, 'wanted': wanted}
    kind = 'verified' if int(seen) == int(wanted) else 'mismatch'
    return {'kind': kind, 'seen': int(seen), 'wanted': int(wanted)}


def pre_battle_identity_evidence(directory, record, saved_order=(), order_badges=()):
    """The twelve grid slots' identity reading for one real pre-battle frame.

    Presence is measured from the frame's own pixels, so a grid slot whose card
    border was not found is reported missing rather than assumed occupied. The
    reading comes from the caption and emblem teachers only: no detector is read
    here, and nothing here sends input. Returns ``None`` when this frame is not
    the pinned 1920x1080 team screen, because the card grid is only proven there.

    ``saved_order`` is the rotation's own position order and ``order_badges`` the
    per-slot printed deployment numbers; the order verdict is only reported when
    the caller really measured those badges, since the grid position alone does
    not say which deployment position a card occupies.
    """
    from ..team import pre_battle_identity as teacher
    from ..learning.neural_shadow import measured_card_border
    from ..common.storage import read_json
    if record.get('scene') != 'PRE_BATTLE_TEAM' or list(record.get('size') or []) != [1920, 1080]:
        return None
    image, name = frame_for(directory, record)
    if image is None or list(image.shape[:2]) != [1080, 1920]:
        return None
    # The reading must be about the frame in hand, not about whatever the newest
    # stored pixels happen to be: a frame the observer has already moved past would
    # otherwise be reported under this record's evidence.
    if hashlib.sha256((Path(directory)/name).read_bytes()).hexdigest() != record.get('image_sha256'):
        return None
    present = [slot for slot in range(teacher.SLOTS)
               if measured_card_border(image, teacher.card_box(slot)) is not None]
    index = read_json(ROOT / 'assets/resource/base/identity-index.json')
    report = teacher.identity_report(record.get('ocr') or [], present_slots=present,
                                     pixels=image, aliases=teacher.alias_index(index))
    fields = dict(frame=name, schema_version=report['schema_version'],
                  teacher=report['teacher'], detector_read=report['detector_read'],
                  slot_count=report['slot_count'], slot_states=report['slot_states'],
                  measured_slots=report['measured_slots'],
                  missing_slots=report['missing_slots'],
                  resolved=[dict(grid_slot=row['grid_slot'], caption=row['caption'],
                                 identity_id=row['resolution'].get('identity_id'),
                                 sinner=row['resolution'].get('sinner'),
                                 sinner_index=row['resolution'].get('sinner_index'),
                                 method=row['resolution'].get('method'))
                            for row in report['slots']
                            if row['resolution'].get('resolved') is True],
                  unresolved=[dict(grid_slot=row['grid_slot'], caption=row['caption'],
                                   reason=row['resolution'].get('reason'),
                                   slot_state=row['slot_state'],
                                   badge_reason=row.get('badge_reason'))
                              for row in report['slots']
                              if row['resolution'].get('resolved') is not True],
                  unresolved_reasons=report['unresolved_reasons'], input_sent=False)
    order = [value for value in saved_order if type(value) is int]
    if len(order) == teacher.SLOTS:
        fields['saved_order'] = order
        team_verdict = teacher.agrees_with_saved_team(report, order)
        fields['verified_against_saved_team'] = team_verdict['verified']
        fields['saved_but_not_read'] = team_verdict['saved_but_not_read']
        fields['read_but_not_saved'] = team_verdict['read_but_not_saved']
        badges = list(order_badges) if len(list(order_badges)) == teacher.SLOTS else []
        if badges:
            order_verdict = teacher.agrees_with_saved_order(report, order, badges)
            fields['order_badges'] = badges
            fields['verified_against_saved_order'] = order_verdict['verified']
            fields['mismatched'] = order_verdict['mismatched']
            fields['unaligned_slots'] = order_verdict['unaligned_slots']
    return fields


def _spend(shelf):
    """What this visit may spend its coins on: a wished gift, a refresh, or the coins it may not carry."""
    from ..shop.shop_vision import refreshes as shop_refreshes
    affordable = [offer for offer in shelf.wanted_offers_now
                  if offer.price is not None and offer.price <= shelf.cash-shelf.reserve_coins]
    if shelf.policy=='learned':
        from ..learning.shop_learning import rank_offers
        affordable,shelf.policy_trace=rank_offers(affordable,shelf.learning or [],dict(shelf.value_context or {},
            coins=shelf.cash,reserve_coins=shelf.reserve_coins,refreshes_used=shelf.refreshes_used,
            refresh_limit=shelf.refresh_limit,wanted=list(shelf.wanted)))
    if affordable:
        offer = affordable[0]
        shelf.buy = {'box': list(offer.click), 'name': offer.name, 'price': offer.price,
               'index': offer.index, 'why': 'gift_plan'}
        shelf.reason = 'the_gift_plan_asked_for_this_offer_and_the_shop_covers_it'
    elif shelf.wanted_offers_now:
        shelf.reason = 'every_offer_the_plan_asked_for_costs_more_than_the_shop_holds'
    elif not wanted_offers(shelf.gift_offers, shelf.wanted):
        shelf.reason = 'no_offer_matches_the_gift_plan'
    else:
        shelf.reason = 'every_offer_the_gift_plan_asked_for_was_already_bought'
    buttons = shop_refreshes(shelf.records, shelf.size)
    plain = buttons.get('regular')
    worth_it = (not affordable
                and bool(list(shelf.wanted))
                and shelf.refreshes_used < shelf.refresh_limit
                and plain is not None and plain.box is not None
                and plain.cost is not None and shelf.cash is not None
                and shelf.cash >= 2 * plain.cost and shelf.cash-plain.cost>=shelf.reserve_coins
                # "Only free refreshes": the button must print a cost of zero. A cost
                # that was not read is not zero.
                and (not shelf.free_refresh_only or plain.cost == 0))
    if worth_it and shelf.policy=='learned':
        from ..learning.shop_learning import refresh_decision
        worth_it,shelf.policy_trace=refresh_decision(shelf.learning or [],shelf.policy_trace)
    if worth_it:
        shelf.refresh = {'box': list(plain.box), 'cost': plain.cost,
                   'reason': 'no_offer_matches_the_gift_plan_yet'}
    # Last, and only when the visit has nothing better: the coins it would carry out
    # of the shop above its cap are spent on the cheapest offer the shelf itself
    # prints.  Every guard is the shelf's own reading -- a printed price inside the
    # budget, a printed box to click -- never a coordinate or a guess, and the same
    # printed price the purchase then has to prove itself against.  The shelf also
    # sells skill services. The retained Super Shop shelf prints `??`; full
    # OCR can read it as `77` even though the actual quote is inside the chooser.
    # The gift catalog names no such offer (its
    # closest ratio is .48), so when the catalog's own names are supplied the cap
    # only spends on an offer the catalog names, and a shelf of services is left.
    if (shelf.buy is None and shelf.refresh is None and shelf.carry_cap_coins is not None
            and shelf.cash > shelf.carry_cap_coins):
        forbidden = {name.strip().casefold() for name in shelf.blocked if isinstance(name, str)}
        forbidden.update(name.strip().casefold() for name in shelf.bought
                         if isinstance(name, str))
        named = {name.strip().casefold() for name in shelf.gift_names if isinstance(name, str)}
        cheap = [offer for offer in shelf.gift_offers
                 if offer.click and offer.price is not None
                 and offer.price <= shelf.cash-shelf.reserve_coins
                 and offer.name.strip().casefold() not in forbidden
                 and (not named or offer.name.strip().casefold() in named)]
        if cheap:
            offer = min(cheap, key=lambda item: (item.price, item.index))
            shelf.buy = {'box': list(offer.click), 'name': offer.name, 'price': offer.price,
                   'index': offer.index, 'why': 'carry_cap'}
            shelf.reason = ('the_visit_would_carry_out_more_coins_than_its_cap_holds_so_'
                      'the_shelf_is_spent_on')
        else:
            # The cap could not be honoured and the trace has to say so.  The live
            # window-20261012-221631 spent three cards down to 2400 and then printed
            # ``no_offer_matches_the_gift_plan`` for a shelf whose only unbought offer
            # was the service "Replace Don Qubote's Sil" at 77 -- true of the plan,
            # silent about the 900 coins the cap still wanted to spend.
            shelf.reason = ('the_visit_would_carry_out_more_coins_than_its_cap_holds_but_no_'
                      'affordable_unbought_offer_the_shelf_prints_is_the_catalogs')


def shop_state(record, wanted=(), bought=(), refreshes_used=0, refresh_limit=2,
               reserve_coins=0, policy='manual', learning=None, value_context=None,
               blocked=(), carry_cap_coins=None, gift_names=(), known_coins=(),
               free_refresh_only=False):
    """What the shop page offers and the one input a shop visit may spend.

    A shop is spent from by reading its own page: every offer prints its name and
    its price, so the target is the card the page printed rather than a coordinate
    somebody guessed.  The answer carries, in the order a plan may use them:

    * ``confirm`` -- the Confirm of the shop's own purchase dialog, when one is up,
    * ``buy`` -- the first offer the gift plan asked for that the shop's currency
      covers, and which this run has not already paid for; its ``why`` says which rule
      chose it,
    * ``refresh`` -- the plain Refresh button, while a shop visit still has refreshes
      left and the currency covers one twice over (a refresh must never be able to
      eat the price of a gift the plan wants),
    * ``reason`` -- why none of the above is offered.

    The visit's carry cap comes last, and only when the visit has nothing better to do
    with its coins: when the gift plan has no affordable offer, no refresh is left worth
    taking, and the visit would still walk out with more than ``carry_cap_coins``, the
    surplus is spent on the cheapest offer the shelf itself prints that the player has
    not blocked and no earlier visit already bought (``why='carry_cap'``).  A run that
    leaves a shop with thousands of coins has bought nothing with them (the operator's
    directive of 2026-10-12: keep 500, at most 1500), and the purchase still has to prove
    itself against the shop's own printed price, exactly like the plan's own offers.
    ``carry_cap_coins=None`` disables that rule, and ``blocked`` names offers the player
    forbade: neither the plan nor the cap may buy one.  ``gift_names`` is the gift
    catalog's own vocabulary, and when it is supplied the cap only spends on an offer it
    names: the shelf also sells skill-replacement services, and buying one opens a
    chooser the shop's own purchase question never appears in.
    """
    shelf = SimpleNamespace(wanted=wanted, bought=bought, refreshes_used=refreshes_used, refresh_limit=refresh_limit, reserve_coins=reserve_coins, policy=policy, learning=learning, value_context=value_context, blocked=blocked, carry_cap_coins=carry_cap_coins, gift_names=gift_names, free_refresh_only=free_refresh_only)
    if record.get('scene') not in ('SHOP', 'SHOP_PURCHASE') or not record.get('ocr'):
        return None
    from ..shop.shop_vision import purchase_confirm_target
    from ..shop.shop_skill_vision import is_skill_service
    shelf.size = record.get('size') or (1920, 1080)
    shelf.records = [Text(item['text'], tuple(item['box']), item['score'])
               for item in record['ocr'] if item['score']>=.9]
    # The shelf's own price badge is read below the currency's floor, so a six-slot
    # shelf whose badge OCRs at .835 is still six offers instead of four -- an
    # unchanged shelf must never pass for a refreshed one.  A badge can read fainter
    # still (frame-0149 of window-20261012-203743 printed a real badge at .763), so the
    # shelf keeps every token ``shelf_tokens`` will price; that reader is the one place
    # that decides a faint number is a badge.  A faint title is still not a title, and
    # the currency and refresh costs keep the stricter records, so a low-confidence
    # number can never price a refresh.
    shelf_read = [Text(item['text'], tuple(item['box']), item['score'])
                  for item in record['ocr'] if item['score']>=SHELF_PRICE_FAINT_FLOOR]
    question = record.get('scene') == 'SHOP_PURCHASE'
    found = shop_offers(shelf_tokens(shelf_read), shelf.size)
    shelf.cash = shop_currency(shelf.records, shelf.size)
    if shelf.cash is None and known_coins:
        # A counter read just under the floor, printing the number the shop record
        # already expects (shop_transaction.faint_counter): the visit goes on with it.
        from ..shop.shop_transaction import faint_counter
        shelf.cash = faint_counter(shelf_read, shelf.size, known_coins)
    shelf.gift_offers = [offer for offer in found if not is_skill_service(offer.name)]
    shelf.wanted_offers_now = wanted_offers(shelf.gift_offers, shelf.wanted, shelf.bought)
    shelf.buy = None
    shelf.refresh = None
    # On the shop's own purchase question the only readable input is its own Confirm:
    # buying, refreshing or leaving behind it would spend or cancel a purchase nobody
    # asked for, so no other answer is offered there.  The modal's own Purchase button
    # is a *scene* anchor and never an authorization: on this page the runner's
    # SHOP_PURCHASE branch may only hand a confirm over when the account proves it
    # (a reserved gift at its price on the currency the intent was written against).
    # The live 21:24:38 run died here -- a resumed 159-coin reservation met a dialog
    # whose own badge asked 390, the scene's button was planned anyway, and the
    # transaction layer refused it, ending the whole run.
    readable = purchase_confirm_target(shelf.records, shelf.size, require_offers=not question)
    confirm = None if question else readable
    if question:
        shelf.reason = ('the_shop_asked_about_a_purchase_and_its_confirm_is_the_only_input'
                  if readable else
                  'the_shop_asked_about_a_purchase_and_its_confirm_was_not_read')
        return {'currency': shelf.cash, 'buy': None, 'refresh': None, 'confirm': confirm,
                'reason': shelf.reason, 'wanted': list(shelf.wanted),
                'offers': [{'index': offer.index, 'name': offer.name,
                            'price': offer.price,
                            'click': list(offer.click) if offer.click else None}
                           for offer in found]}
    shelf.policy_trace = None
    if not found:
        shelf.reason = 'shop_offers_not_read'
    elif shelf.cash is None:
        shelf.reason = 'shop_currency_not_read'
    else:
        _spend(shelf)
    return {'currency': shelf.cash, 'buy': shelf.buy, 'refresh': shelf.refresh,
            'policy_trace': shelf.policy_trace,
            'confirm': purchase_confirm_target(shelf.records, shelf.size), 'reason': shelf.reason,
            'wanted': list(shelf.wanted),
            'offers': [{'index': offer.index, 'name': offer.name, 'price': offer.price,
                        'click': list(offer.click) if offer.click else None}
                       for offer in found]}


def reward_state(record):
    """The encounter reward page's pick counter, as ``{'chosen': n, 'required': m}``."""
    return counter_state(record)


def unselected_reward_successor(record):
    """Independent encounter-reward anchors, not a page label alone.

    Every anchor is a substring test, because the pick counter rides one of the
    lines the OCR keeps whole: the reward page prints ``Selectable 0/1``, so an
    exact-match ``'Selectable' in texts`` never fires, and a floor gift receipt
    clearing its notice onto that page has no provable successor.
    """
    texts = [r['text'].strip() for r in record.get('ocr', []) if r['score'] >= .9]
    count = reward_state(record)
    if (count == {'chosen': 0, 'required': 1}
            and any('Select Encounter Reward Card' in t for t in texts)
            and any('Selectable' in t for t in texts)
            and any('Confirm' in t for t in texts)
            and any('Cancel' in t for t in texts)):
        return dict(count=count, title='Select Encounter Reward Card')
    return None


def gift_state(record, *, image=None, select_box=None, picks=0):
    """The floor gift page's pick state, as ``{'chosen': n, 'required': m, 'ready': b}``.

    ``chosen`` falls back to the driver's own count of the cards it has already
    clicked on this page, and ``ready`` comes from the button's pixels, which both
    live variants of the page share.
    """
    state = counter_state(record, band=GIFT_COUNTER_BAND) or {}
    chosen = state.get('chosen')
    return {'chosen': int(picks if chosen is None else chosen),
            'required': state.get('required'),
            'ready': select_ready(image, select_box) if select_box else None}


def flow_token(record, step):
    """The token a named-flow step is waiting for on the page just read, or ``None``."""
    return flows.token_of(record.get('ocr') or [],
                          record.get('size') or (1920, 1080), step)


def run_node(tasker, name, deadline):
    """Run one pipeline node and wait it out inside the window's deadline."""
    # The loop owns the next observation/intent. The legacy standalone Drive
    # graph also entered/confirmed a new run; following it here bypassed the loop
    # and tore down the controller on a maintenance modal (2026-11-19). That graph
    # was removed from the resources on 2026-11-27; the override stays so a resource
    # that still carries those edges cannot be followed either.
    job = (tasker.post_task(name,{name:{'next':[],'on_error':[]}})
           if name=='MirrorDrive' else tasker.post_task(name))
    try:
        outcome = wait_task(tasker, job, deadline=deadline)
        subtask_id = getattr(job, 'native_task_id', None)
        if subtask_id is not None:
            outcome['native_task_id'] = subtask_id
        return outcome
    except RuntimeError as error:
        if not job.done:
            wait_job(tasker.post_stop(), timeout=5)
        return {'task_succeeded': False, 'stop_confirmed': job.done, 'error': str(error)}


def record_ledger_event(store, run_id, directory, page, plan, floor_now, journal=None, *,
                        collect_learning=True):
    """Record every ledger event this page settles, each proved by its own frame.

    The rule and the loop live in ``maalimbus.mirror.run_wiring.settle`` so they can be tested
    without a device; this wrapper hands them the frame the event must name and journals
    what was recorded (or refused).
    """
    proof = frame_file(directory)
    if proof is None:
        return []

    def note(event):
        if journal is not None:
            journal.record('run_ledger_event', kind=event.kind, floor=event.floor,
                           evidence=str(proof))

    def refuse(event, error):
        if journal is not None:
            journal.record('run_ledger_refused', kind=event.kind, floor=event.floor,
                           evidence=str(proof), reason=str(error))

    # Capture the settled scope before entry_returned archives it and rotates.
    scope=((store.data or {}).get('active') or {}).get('id')
    events=settle(store, page=page, reason=plan.get('reason'),
                  floor=floor_now if page == 'MAP' else None, proof=proof,
                  on_event=note, on_refusal=refuse)
    if events and collect_learning:
        from ..shop.shop_outcomes import refresh_scope
        refresh_scope(store.path.parent,scope or ((store.data or {}).get('active') or {}).get('id'),
                      trigger='ledger:'+','.join(event.kind for event in events),journal=journal)
    return events


# --------------------------------------------------------------------------- flows


def _await_token(flow):
    """Look until the step's caption shows, or its time is up."""
    limit = time.monotonic() + flow.step.timeout_s
    flow.record, flow.token = None, None
    while True:
        flow.record = flow.first_record if flow.first_record is not None else observe(flow.observer, flow.deadline)
        flow.first_record = None
        flow.token = flow_token(flow.record, flow.step)
        if flow.token is not None or flow.step.optional or time.monotonic() >= limit:
            break
        time.sleep(min(flow.interval, 2.0))
    flow.entry.update(page=flow.record.get('scene'), observation=flow.record, token=flow.token)


def _press_token(flow):
    """Press the caption as often as the step asks, reading the page after each press."""
    for _index in range(max(1, flow.step.repeat)):
        before_sha = flow.record.get('image_sha256')
        x, y, w, h = flows.center(flow.token['box'])
        point = (random.randint(x, x + max(1, w - 1)),
                 random.randint(y, y + max(1, h - 1)))
        delay = random.randint(350, 750)
        flow.journal.record('flow_intent', step=flow.step.id, note=flow.step.note,
                       pattern=flow.step.pattern, target=list(flow.token['box']),
                       point=list(point), delay_ms=delay)
        # The framework rejects a click whose controller_id is empty while
        # screenshots keep working, so record what the handle says about itself
        # right before the click. One line per click; nothing here changes input.
        flow.journal.record('flow_controller_state',controller_id=getattr(flow.controller,'id',None))
        # The flow path posts through the raw controller, so it needs the same answer
        # the device door gives: an empty binding cannot route a click (D71).
        if binding_is_empty(flow.controller):
            raise RuntimeError('the_controller_binding_is_empty')
        # A click that never returns must not stay pending: the next capture
        # would talk to a request that is still in flight (the 0xC0000409 crash).
        dispatch(flow.controller, flow.controller.post_click(*point), timeout=10, deadline=flow.deadline,
                 probe=lambda: screencap(flow.controller, timeout=5) is not None,
                 on_soft=lambda why: flow.journal.record('window_intent_soft', reason=why))
        flow.sent += 1
        time.sleep(delay / 1000)
        settled = flow.record
        for round_index in range(max(1, flow.rounds)):
            if round_index:
                time.sleep(flow.interval)
            settled = observe(flow.observer, flow.deadline)
            if settled.get('image_sha256') not in (None, before_sha):
                break
        flow.changed = settled.get('image_sha256') not in (None, before_sha)
        flow.record = settled
        flow.token = flow_token(settled, flow.step)
        if flow.token is None:
            break


def run_flow(tasker, controller, journal, directory, deadline, steps, *, observer=None,
             registry=None, observe_only=False, interval=4.0, rounds=3):
    """Walk a named flow and return one record per step.

    Each step waits for its own token, clicks inside that token's box, and stops the
    whole flow the moment the page does not answer. One step is one input: the flow
    never guesses a coordinate for a control it has not recognised, and never sends a
    second input to a page that did not move.
    """
    flow = SimpleNamespace(controller=controller, journal=journal, deadline=deadline, observer=observer, interval=interval, rounds=rounds)
    if flow.observer is None:
        flow.observer = MaaObserver(tasker, directory)
    records = []
    resume_at = None
    flow.first_record = None
    for step_index, flow.step in enumerate(steps):
        flow.entry = {'step': flow.step.id, 'kind': flow.step.kind, 'pattern': flow.step.pattern,
                 'roi': None if flow.step.roi is None else list(flow.step.roi),
                 'optional': bool(flow.step.optional), 'repeat': flow.step.repeat, 'clicks': 0,
                 'note': flow.step.note}
        if flow.step.kind == 'start_app':
            if observe_only:
                flow.entry.update(passed=False, reason='observe_only')
                records.append(flow.entry)
                continue
            dispatch(flow.controller, flow.controller.post_start_app(flows.LAUNCH_INTENT), timeout=30,
                     deadline=flow.deadline)
            flow.journal.record('flow_start_app', intent=flows.LAUNCH_INTENT)
            flow.entry.update(passed=True, reason='start_app_sent')
            records.append(flow.entry)
            time.sleep(min(flow.interval, 3.0))
            continue
        if resume_at is None and any(item.resume_page is not None for item in steps):
            flow.first_record = observe(flow.observer, flow.deadline)
            resume_at = flows.checkpoint_index(flow.first_record, steps)
            if resume_at > step_index:
                flow.journal.record('flow_checkpoint_observed', step=steps[resume_at].id,
                               page=flow.first_record.get('scene'), frame=flow.first_record.get('frame'),
                               image_sha256=flow.first_record.get('image_sha256'), input_sent=False)
        if resume_at is not None and step_index < resume_at:
            flow.entry.update(passed=True, skipped=True, reason='flow_checkpoint_already_observed',
                         page=flow.first_record.get('scene'), input_sent=False,
                         checkpoint_step=steps[resume_at].id)
            records.append(flow.entry)
            continue
        _await_token(flow)
        if flow.token is None:
            flow.entry.update(passed=bool(flow.step.optional),
                         reason=('flow_token_absent_skipped' if flow.step.optional
                                 else 'flow_token_not_seen'))
            records.append(flow.entry)
            if not flow.step.optional:
                return records
            continue
        if flow.step.kind == 'wait':
            flow.entry.update(passed=True, reason='flow_token_seen')
            records.append(flow.entry)
            continue
        if observe_only:
            flow.entry.update(passed=False, reason='observe_only')
            records.append(flow.entry)
            continue
        flow.sent, flow.changed = 0, False
        _press_token(flow)
        flow.entry.update(clicks=flow.sent, changed=bool(flow.changed), token_after=flow.token,
                     page_after=flow.record.get('scene'), settled=flow.record,
                     passed=bool(flow.changed or flow.token is None),
                     reason='flow_step_clicked' if flow.changed else 'flow_step_unchanged')
        records.append(flow.entry)
        if not flow.entry['passed']:
            return records
    return records


class _Context:
    """Kept for callers that still hand a bare tasker and journal to a helper."""

    def __init__(self, tasker, journal=None, directory=None):
        self.tasker = tasker
        self.journal = journal
        self.directory = directory


# --------------------------------------------------------------------------- runner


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


class ViewHands:
    """What one normalisation of the map view may do: measure, zoom out, drag, look again."""
    def __init__(self, runner, device, record, picture):
        self.runner, self.device, self.picture = runner, device, picture
        self.current = record          # the newest reading; None when a look failed
        self.moved = False             # whether any gesture reached the game

    def refresh(self, phase):
        self.current=None
        try:
            observed=self.runner._observe(phase=phase)
            if isinstance(observed,dict):self.current=observed
        except Exception as error:
            self.runner.note('view_successor_read_failed',phase=phase,
                      error=type(error).__name__,input_sent=False)

    def intent(self, kind):
        self.runner.note('map_view_intent',kind=kind,frame=self.current.get('frame'),
                  image_sha256=self.current.get('image_sha256'),input_sent=False)
        self.runner.artifacts['last_step_sent']=True

    def measure(self):
        # The party can be read two ways: this process's `party_point` on the newest
        # stored frame, or the `map_party` the observation node already wrote into the
        # record this step is holding.  Measured 2026-10-25: the main process answered
        # None on every live frame while the record carried `[1458,221]`, and the
        # normalisation gave up (`steps:0`) with a reading in hand.  Either answer is a
        # measurement; having neither still means "do not drag".
        if not self.current or not map_dispatch.is_map(self.current.get('scene')):
            return (None,None)
        image, name = frame_for(self.runner.directory, self.current)
        if image is None:
            self.refresh('view_normalise')
            if not self.current or not map_dispatch.is_map(self.current.get('scene')):
                return (None,None)
            image,name=frame_for(self.runner.directory,self.current)
        if image is None:
            return (None, None)
        party = party_point(image)
        if party is None:
            candidate = self.current.get('map_party')
            # The record's reading earns the same band check: measured 2026-10-25, the
            # fallback handed the normalisation the very HUD point `party_point` had
            # just refused, so the drag loop ran on chrome again.
            if candidate and map_vision._on_the_board(candidate, image):
                party = candidate
        size = tuple(self.current.get('size') or (image.shape[1], image.shape[0]))
        return (party, size)

    def zoom(self, trial=None):
        if not self.current or not map_dispatch.is_map(self.current.get('scene')):return
        self.intent('zoom')
        # Use the sole device input owner, including its capacity admission
        # and callback task route. Changing interpolation step count never
        # changed the old pinch's endpoints; keep that calibrated geometry.
        centre,radius=map_pinch(self.current.get('size') or (self.picture.shape[1],self.picture.shape[0]))
        self.device.pinch(centre,radius,
                     MAP_ZOOM_OUT['factor'], MAP_ZOOM_OUT['seconds'])
        self.moved=True
        self.refresh('view_zoom')

    def drag(self, dx, dy):
        if not self.current or not map_dispatch.is_map(self.current.get('scene')):return
        width, height = self.measure()[1] or (1920, 1080)
        if not self.current or not map_dispatch.is_map(self.current.get('scene')):return
        self.intent('drag')
        self.device.swipe(width // 2, height // 2,
                     width // 2 + int(dx), height // 2 + int(dy), 350)
        self.moved=True
        # Observe *after* the gesture: frames are only written when the loop observes,
        # so without this the next self.measure() reads the picture from before the drag and
        # the displacement is always zero -- which is exactly the self-contradicting
        # `dragged:1 / steps:0` pair measured on 2026-10-25.
        self.refresh('view_drag')


class MirrorRunner:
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

    def _learn_unknown_offers(self, shop, catalog, facts, directory, state):
        """Count unrecognised gift offers; learn one after three reads, two alike.

        The player's rule (2026-12-10). A slot is a shelf position in this visit; a
        skill service ("Replace ...'s Skill") is not a gift and is not counted. The tier
        and badge are read off the card's icon, which has the fusion grid's layout.
        """
        from ..gifts import learned_gifts
        from ..gifts.fusion_grid import tier_of, badge_of
        image = None
        memory = state.setdefault('unknown_gift_reads', {})
        for offer in shop.get('offers') or ():
            name = str(offer.get('name') or '').strip()
            if not name or learned_gifts.is_service(name):
                continue
            known = facts.of(name) is not None or catalog.text_identity(name) is not None
            tier = badge = None
            if not known:
                if image is None:
                    image = cv2.imread(str(frame_file(directory).with_suffix('.png')))
                box = offer.get('click') or ()
                if image is not None and len(box) == 4:
                    cx, cy = box[0] + box[2] // 2, box[1] + box[3] // 2
                    size = (image.shape[1], image.shape[0])
                    for dx, dy in ((5, -7), (0, 0), (5, 0), (0, -7), (8, -10), (-5, -7)):
                        tier = tier_of(image, cx + dx, cy + dy, size)
                        if tier is not None:
                            badge = badge_of(image, cx + dx, cy + dy, size)
                            break
            slot = '%s:%s' % ((self.shop_transaction.data or {}).get('current_visit')
                              if getattr(self, 'shop_transaction', None) else None, offer.get('index'))
            learned = learned_gifts.observe(memory, slot, dict(text=name, keyword=badge, tier=tier), known)
            if learned is not None:
                new = learned_gifts.record(self.store.path.parent, learned, frame_file(directory))
                learned_gifts.add_to_facts(facts, [learned])
                self.note('unknown_gift_learned', gift=learned['name'], badge=learned['badge'],
                          tier=learned['tier'], reads=learned['reads'], new=new, input_sent=False)

    def _accept_shop_mismatch(self, shop_tx, page, record, directory, reason, error):
        """After the re-reads, close the shop's pending action as unproven and go on."""
        visit = (shop_tx.data or {}).get('current_visit')
        accepted = shop_tx.accept_unproven(self.run_id, visit, frame_file(directory), reason)
        self.note('mismatch_accepted_and_continued', page=page, reason=reason, error=error,
                  frame=record.get('frame'), accepted=accepted, input_sent=False)
        return self._result(page, None, False, None, waiting=True)

    def _shop_leave_swallowed(self, page, plan, entry):
        """Wait for another look after a Leave the shop did not answer; None for other plans.

        Leave spends nothing and the page still shows the shop, so the next look may press
        it again. `SHOP_LEAVE_TRIES` bounds that, not the viewport ladder: the ladder is
        kept per page name, so one lost press in an earlier shop could have spent it.
        """
        if plan.get('reason') != SHOP_LEAVE_REASON or entry.get('reason') != 'unexpected_successor':
            return None
        entry['handled_retry'] = True
        entry['stopped'] = 'click_was_swallowed_by_the_game'
        self.note('window_click_swallowed', page=page, target=list(plan['target']),
                  attempt=self.state.get('shop_leaves'), reason=plan.get('reason'),
                  input_helpers=self.input_helper_line())
        time.sleep(self.settings.interval)
        return self._result(page, plan.get('target'), True, None, waiting=True)

    def _final_floor_shop(self, state):
        """Whether this shop is on floor 5 of the open run (shop_settings.final_floor_shop)."""
        from ..shop.shop_settings import final_floor_shop
        if self.store is None:
            return False
        return final_floor_shop(active=(self.store.data or {}).get('active') or {},
                                scope=self.run_id, observed_floor=state.get('floor_now'))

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

    def _assign_already_sent(self, record):
        """True when this turn already got its auto-assignment.

        Measured on `packaged-mirror-20261024-195529`: 23 assignments for 12 submitted
        turns, up to 15 under one turn signature.  The reassignment cannot change
        anything -- the board's assignment is per turn -- so the second one is spent
        reading a board that is already assigned.  The turn badge (D113/D156) is what
        says "this is still the same turn".
        """
        signature = (record or {}).get('turn_signature')
        # A badge crop that never changes is not reading the badge: on
        # `packaged-mirror-20261025-014906` every battle frame carried the identical
        # 64-value vector, so "same signature" was true for the whole fight and this
        # method suppressed the assignment on an unassigned board -- the submit then
        # did nothing and the run stopped on the battle clock 32 s later.  A signal has
        # to have distinguished two turns at least once before its "no change" counts.
        known = self.state.setdefault('turn_signatures', set())
        if signature:
            known.add(tuple(signature))
        seen = self.state.get('assign_signature')
        if not signature or seen is None or len(known) < 2:
            return False
        return list(seen) == list(signature)

    def _turn_signal(self, page, record):
        """D113: the battle badge says whether the turn advanced, without any OCR.

        Measured on `evidence/runtime/packaged-mirror-20261024-095825`: the badge crop
        varies by <= 0.06 within one turn and by 13.56 across a turn boundary, while the
        caption's digit is not recognised at all (`turn` is None on 41 of 41 reads).  A
        new signature means the submit landed, so the pair counter D112 introduced is
        cleared by evidence instead of by hope.
        """
        from ..battle.battle_vision import turn_changed
        if not str(page or '').startswith('BATTLE'):
            return
        signature = (record or {}).get('turn_signature')
        if not signature:
            return
        before = self.state.get('turn_signature')
        if before is not None and turn_changed(before, signature):
            if int(self.state.get('battle_pairs') or 0) > 0:
                self.note('battle_turn_advanced', page=page,
                          pairs_cleared=int(self.state.get('battle_pairs') or 0))
            self.state['battle_pairs'] = 0
            self.state['battle_assigns'] = 0
            self.state['assign_signature'] = None
        self.state['turn_signature'] = signature

    def _map_verdict(self, **fields):
        """Record a map click verdict together with the party it was judged against.

        `map_player` is only filled after a verdict and `latest_frame()` always returns
        the newest frame, so an offline check compared a party from one frame with
        candidates from another and "proved" the adjacency filter broken (it was not).
        The party the candidate list was filtered against travels with the verdict.
        """
        fields.setdefault('party', self.state.get('map_party'))
        if fields.get('outcome') == 'accepted':
            self.state.pop('map_refused_relative', None)
            self.state.pop('map_pending_relative', None)
            retired = map_dispatch.retire_recovery_after_progress(self.state)
            if retired is not None:
                self.note('map_recovery_episode_closed',
                          rungs=retired.get('recovery_rung',0),
                          reason=fields.get('reason'),
                          after_frame=fields.get('after_frame'),
                          outcome='accepted')
        # D209: the refusal streak is documented as *consecutive* refusals, but only an
        # `accepted` verdict cleared it, so an `unjudged` (D76's late verdict) or a
        # `superseded` (D197's reuse) left two separate refusals counting as two in a row.
        # Measured 2026-10-25: 19 escapes in 43 current-era runs and 16 of them reached the
        # threshold with only two real refusals.  Any verdict that is not a refusal breaks
        # the sequence, which is what the docstring always said.
        if fields.get('outcome') != 'rejected':
            self.state['map_refused_streak'] = 0
        # Where inside that box the click actually went (D203).  The verdict carried the
        # box and nothing else, so "did the click land on the node or on the floor beside
        # it" could not be asked of 592 settled clicks: 100 accepted of 592 is the question
        # this field exists to answer.  The centre is what `inset_box` aims at unless the
        # caller recorded a different point.
        if fields.get('target') is not None and fields.get('point') is None:
            x, y, w, h = (list(fields['target']) + [0, 0, 0, 0])[:4]
            fields['point'] = [int(x + w / 2), int(y + h / 2)]
        # Which kind of thing the reader thought this box was (D75).  Only the offered
        # list knows it, and only the movement verdict needs it.
        if fields.get('target') is not None and not fields.get('kind'):
            kinds = self.state.get('map_candidate_kinds') or {}
            fields['kind'] = (kinds.get(box_key(fields['target']))
                              or (self.state.get('map_pending_kind')
                                  if list(fields['target']) == list(self.state.get('map_pending')
                                                                    or ()) else None))
        # One place for "this click did not move us".  Four sites record a rejection in
        # the 2026-10-23 tree; wiring the recovery ladder into each of them separately
        # is how one mechanism ends up implemented four times.  Set the flag here,
        # spend it once at the step tail.
        if fields.get('outcome') == 'rejected':
            self.state['map_refused_since_progress'] = True
        # A run that was accepted once on a map has action rights on this screen, and
        # `map_acted_once` is what the header-without-a-pack-line ending reads.  It used
        # to be set only by the blind-map branch, so live `-135034` was accepted three
        # times and then ended 20 s later on a frame whose pack line the OCR missed --
        # "never acted" was false, but nothing had written it down.
        if fields.get('outcome') in ('accepted', 'unjudged', 'superseded'):
            # D364: 一次地图点击只要**发出去**且没被游戏明确拒绝，就算在这张地图上行动过。
            # 之前只认 `accepted`，而实跑的点击大量是 `unjudged`（发出去了、结果没判），
            # 于是“从没行动过”被写成了事实，header-only 的屏幕一亮就结束整个 run。
            self.state['map_acted_once'] = True
        self.note('map_click_result', **fields)

    def _map_click_allowed(self, point):
        """A map click outside one step is not sent.

        The game only accepts a step to a neighbouring tile, so a click 1.5-2.5 steps away
        cannot be refused and then retried usefully: it is a lost input and a lost read.
        Measured `-142243`: 10 of 21 clicks were outside one step, from paths that never ask
        the candidate list (retry, blind branch, pending reuse) -- so the rule lives at the
        door as well as in the filter.
        """
        party = (self.state or {}).get('map_party')
        reach = ((self.state or {}).get('map_step_reach') or {}).get('reach')
        if not party or not reach:
            return True
        dx = abs(int(point[0]) - int(party[0]))
        dy = abs(int(point[1]) - int(party[1]))
        if dx <= reach and dy <= reach:
            return True
        self.note('map_click_out_of_step', point=[int(point[0]), int(point[1])],
                  party=[int(party[0]), int(party[1])], reach=int(reach))
        return False

    def _resolve_map_click(self, page, *, observation=None):
        """Settle the click the last step could not judge.

        The 2026-10-23 23:39 run clicked the marked node at (1028,480), the settle
        window still read MAP, the loop recorded "the page stayed on the map" -- and
        the very next read named NODE_PANEL.  The panel had opened one read late, but
        the verdict was already spent: it fed ``map_refused_streak``, and a streak of
        one hands the window the progress-panel escape hatch that leaves the
        exploration (``the_exploration_must_be_resumed_before_a_node_click``).

        So the click is recorded as ``unjudged`` when it happens and settled here,
        against the page the next read actually names.  "Did not move the page" is a
        statement about what the loop saw, and only the next observation can make it.
        """
        pending = self.state.get('map_unjudged')
        if not pending:
            target=self.state.get('map_pending')
            if not target:return None
            pending=dict(target=target,frame=self.state.get('map_click_frame'),
                         kind=self.state.get('map_pending_kind'),
                         expect=self.state.get('map_pending_expect'))
        transition = map_dispatch.node_transition(page, pending.get('expect'))
        if transition.outcome == 'unjudged':
            self.note('map_transition_pending', page=page, reason=transition.reason,
                      before_frame=pending.get('frame'),
                      after_frame=(observation or {}).get('frame'), input_sent=False)
            return 'unjudged'
        self.state['map_unjudged'] = None
        target = pending.get('target')
        # The question is "is this still the map", which `map_dispatch.is_map` already
        # answers -- asking it as a page literal would add a 150th page comparison to
        # the loop and D44's ratchet would (rightly) count it as new dispatch.
        if transition.outcome == 'accepted':
            self._map_verdict(target=target, page=page, outcome='accepted',
                              frame=pending.get('frame'), kind=pending.get('kind'),
                              after_frame=(observation or {}).get('frame'),
                              after_image_sha256=(observation or {}).get('image_sha256'),
                              reason='the_click_was_taken_after_the_verdict')
            map_dispatch.retire_judged_target(self.state,target)
            self.state['map_refused_streak'] = 0
            self.state.pop('map_resume_attempted',None)
            self.state.pop('map_escape_own_node',None)
            self.state.pop('resume_requested',None)
            return 'accepted'
        # A refusal is a fact the run must keep: the game does not accept that step from
        # where the party stands, and clicking it again spends the page budget to learn the
        # same thing twice -- measured at 76 of 139 rejected clicks (55%) being repeats
        # (`tools/reports/audit_refused_retries.py`).  It is remembered with the party it was
        # refused from, so a party that later moves gets a fresh opinion of that node.
        refused = self.state.setdefault('refused_targets', set())
        party = self.state.get('map_party')
        if target:
            refused.add((box_key(target), tuple(party) if party else None))
        relative = self.state.pop('map_pending_relative', None)
        if relative is not None:
            rejected = self.state.setdefault('map_refused_relative', [])
            if not any(map_dispatch.same_relative_destination(row, relative) for row in rejected):
                rejected.append(relative)
                del rejected[:-12]
        self._map_verdict(target=target, page=page, outcome='rejected',
                          frame=pending.get('frame'), kind=pending.get('kind'),
                          reason='the_click_was_not_taken_and_the_page_stayed')
        if map_dispatch.retire_judged_target(self.state, target):
            self.note('map_rejected_intent_retired', target=target,
                      reason='fresh_read_judged_the_prior_input_as_no_op', input_sent=False)
        map_refusal_streak(self.state,
                           lambda event, **fields: self.note(event, page=page, **fields))
        return 'rejected'

    def _note_controller_state(self, controller):
        """Write what the controller handle looks like just before a click.

        A live run posted clicks with ``controller_id=""`` while screenshots kept
        working; knowing whether the handle already looked unbound *before* the
        click (rather than in the request) is what separates a binding-lifetime
        defect from a request-construction one.
        """
        try:
            info = dict(getattr(controller, 'info', None) or {})
        except (RuntimeError, OSError, AttributeError, TypeError):
            info = {}
        empty = [key for key in info if str(key).lower().endswith('id')
                 and not info.get(key)]
        # One probe is not enough: the request that MaaFW rejected carried
        # `controller_id=""` while this very probe found no empty id field, so the
        # handle exposes more than one place an id can live and only one of them was
        # being read.  Record each source separately, so a live run can say which
        # source disagrees instead of showing "no empty fields" beside a rejected click.
        sources = {}
        for name in ('controller_id', '_controller_id', 'handle', 'id'):
            try:
                sources[name] = str(getattr(controller, name, '') or '')
            except (RuntimeError, OSError, AttributeError, TypeError):
                sources[name] = ''
        self.note('controller_probe', keys=sorted(str(key) for key in info),
                  empty_id_fields=empty,
                  empty_sources=[n for n, v in sources.items() if not v],
                  reason='what the handle said before the click')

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

    def _check_team(self, team, *, page='PRE_BATTLE_TEAM'):
        """Only an explicit Teams caption may contradict the selected saved slot.

        A preset-only battle page supplies no global team identity and cannot
        replace the verified entry or the user's saved deployment preference.
        """
        verdict = team_verdict((team or {}).get('saved_team'),
                              self.store.team_slot if self.store is not None
                              else getattr(self.settings, 'team', None))
        if verdict['kind'] is not None:
            self.note(verdict['kind'] == 'verified' and 'team_verified' or 'team_mismatch',
                      page=page, word=(team or {}).get('saved_team_word'), **verdict)
        return verdict

    def _saved_team(self):
        """The saved record of the team that plays this run, or None.

        The one lookup behind every choice the team decides: starting gifts, shop, floor
        gifts and theme packs. It is read again each time, because one task plays run
        after run with different teams and the settings may change between two of them.
        A board that shows another team stops the run (`_check_team`), so the ledger's
        slot is the team in play.
        """
        from ..common.storage import ProfileStore
        return ProfileStore(self.store.path.parent/'user-team-profiles.json').team(self.store.team_slot)

    def _starting_gift_systems(self):
        """The systems this run's starting gifts are taken for, '+'-joined, first one first.

        The player's own choice in the Mirror task wins. Left at "saved", they are the
        systems of the team that plays this run. Until 2026-12-20 they were looked up once
        per task, in the client's settings file: a rotation kept the first team's systems
        for every later run, and an old installation's file was read as well (live
        pi-20261210-104132: team 1, Bleed, opened its gifts with team 2's systems).
        """
        if not self.settings.gift_from_team or self.store is None:
            return self.settings.gift_keyword
        from ..gifts.initial_gifts import SYSTEMS
        from ..gifts.keyword_order import priority
        systems=priority(self._saved_team())
        # Only a system with a column on that page can be opened there.
        chosen=('+'.join(name for name in systems if name in SYSTEMS).lower()
                or self.settings.gift_keyword)
        said=(self.run_id,chosen)
        if said!=getattr(self,'_starting_systems_said',None):
            self._starting_systems_said=said
            self.note('starting_gift_systems',team=self.store.team_slot,systems=list(systems),
                      keyword=chosen,input_sent=False)
        return chosen

    def _normalise_view_once(self, record=None):
        """Normalize a map visit; battle return can reset scale on the same floor.

        The operator's screenshots (m17926) show the loop's own view -- the party right of
        centre and the boss room off the edge -- because nothing ever centred it.  A
        gesture failure is journalled and never fatal: the walk still works off-centre,
        just worse, and the event says which of the two happened.
        """
        state = self.state
        if self.settings.observe_only:
            return
        # Candidate measurement also runs on non-map pages. A gift icon can
        # resemble a party mark; that never authorizes a map pinch or drag on
        # the catalogue. Do not consume the floor's normalization on a refusal.
        if not map_dispatch.is_map((record or {}).get('scene')):
            if map_dispatch.rearm_after_battle(self.state,(record or {}).get('scene')):
                self.note('map_view_rearmed_after_battle',page=(record or {}).get('scene'),input_sent=False)
            return
        if state.get('view_normalised'):return
        if (self.exploration is not None
                and (self.exploration.current_room_ready(record,frame_file(self.directory))
                     or self.exploration.continuing_map_recovery(record,frame_file(self.directory)))):
            self.note('map_view_deferred',reason='current_room_probe_has_fresh_pixels',input_sent=False)
            return record
        device, controller = self.device, getattr(self.device, 'controller', None)
        if controller is None:
            return
        if not self._prepare_view_change():
            return
        # Which party readings exist at this instant is a fact worth journalling before the
        # normalisation decides anything: five live rounds were spent guessing whether the
        # record, the stored frame or neither carried one (2026-10-25).
        image_now, _ = frame_for(self.directory, record)
        # A fresh, independently connected one-step room already fits the
        # viewport. Normalizing every new controller session wastes gestures
        # and evidence without making this target more reachable. A rejected
        # navigation goal still takes the existing recovery path.
        if (image_now is not None and not state.get('resume_requested')
                and not state.get('map_refused_streak')):
            texts=[Text(t['text'],tuple(t['box']),t['score']) for t in record.get('ocr',[])]
            header=map_header(texts,record.get('size') or (image_now.shape[1],image_now.shape[0]))
            from ..mirror_map.map_node_geometry import connected_nodes
            connected=connected_nodes(image_now,template=node_badge_template()) if header else []
            if connected:
                state['view_normalised']=True
                self.note('view_normalisation_unneeded',frame=record.get('frame'),
                          reason='fresh_connected_one_step_room_is_visible',
                          connected=connected,input_sent=False)
                return record
        self.note('map_view_probe', input_sent=False,
                  keys=sorted((record or {}).keys())[:12],
                  record_party=(record or {}).get('map_party'),
                  image_party=party_point(image_now) if image_now is not None else None)
        state['view_normalised'] = True
        hands = ViewHands(self, device, record, image_now)
        from ..evidence.evidence_capacity import FreshPlanningRequired
        try:
            result = normalise_view(hands.measure, hands.zoom, hands.drag)
        except FreshPlanningRequired:
            # This optional gesture never reached the controller. Keep any
            # earlier successful gesture and re-read before ordinary routing.
            state['view_read_pending']=True
            state['view_refresh_input_sent']=hands.moved
            self.note('map_view_deferred',reason='fresh_frame_required_after_storage_maintenance',input_sent=hands.moved)
            return None
        except Exception as error:  # noqa: BLE001 - record the stack before it leaves
            import traceback as _traceback
            self.note('loop_unhandled', kind=type(error).__name__,
                      stack=_traceback.format_exc().splitlines()[-8:])
            raise
        except (RuntimeError, OSError) as error:
            self.note('view_normalisation_failed', error=str(error)[:200])
            return
        self.note('view_normalised', centred=result.get('centred'),
                  steps=len(result.get('steps') or ()),
                  dragged=result.get('dragged'), party=result.get('party'),
                  zoomed=result.get('zoomed'),
                  scale_lost_party=bool(result.get('scale_lost_party')))
        state['view_read_pending']=hands.current is None
        return hands.current

    def _prepare_view_change(self):
        expired=map_dispatch.prepare_view_change(self.state)
        if expired is None:
            self.note('map_view_deferred',reason='node_outcome_is_still_pending',input_sent=False)
            return False
        if expired:
            self.note('map_view_coordinates_expired',keys=sorted(expired),
                      committed=expired.get('map_committed'),input_sent=False)
        return True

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

    def _page_checkpoint(self, record, plan=None):
        """Keep the observed route and each new plan before any input admission."""
        observation = self.artifacts.get('last_page_observation')
        if (self.journal is None or not observation or observation['frame'] != record.get('frame')
                or observation['image_sha256'] != record.get('image_sha256')):
            return
        from .run_wiring import journey_progress
        progress = journey_progress(self.store.data, self.run_id) if self.store is not None else None
        floor = record.get('floor')
        if type(floor) is not int or not 1 <= floor <= 5:
            floor = None
        proposal = None if plan is None else dict(page=plan['page'], action=plan['action'],
                control_id=plan.get('control_id'), expected=list(plan.get('expect', ())),
                reason=plan['reason'])
        signature = (self.run_id, observation['page'], floor, progress,
                     [(item['id'], item['state']) for item in observation['components']])
        key = 'last_page_checkpoint' if plan is None else 'last_page_proposal'
        # The existing native observation records each frame. This structural
        # checkpoint adds only changes in page, components, progress or proposal.
        if plan is not None:
            signature = (*signature, proposal)
        if signature == self.artifacts.get(key):
            return
        self.journal.record('page_checkpoint', run_scope=self.run_id, observed=observation,
                            floor=floor, progress=progress, proposal=proposal, input_sent=False)
        self.artifacts[key] = signature
        if plan is None:
            self.artifacts.pop('last_page_proposal', None)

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

    def _page_after_a_failed_node(self, page):
        """What the screen says after the framework ended the task it was handed.

        A pipeline task ends on ``LimbusUnknown`` when it reaches a page outside its own
        ``next`` lists -- which is a failure verdict for a task whose job was exactly
        that transition (the entry task drives DRIVE -> MIRROR_ENTRY -> RESUME_DIALOG ->
        MAP and then has nothing left to match).  The page is evidence; the return code
        is a proxy.  One bounded read here, and ``None`` means the screen did not move.
        """
        if self.observer is None:
            return None
        try:
            record = self._observe(phase='after_failed_node')
        except (ReadNeverReturned, RuntimeError, OSError):
            return None
        after = (record or {}).get('scene')
        if after and after not in (page, 'UNKNOWN'):
            return after
        return None


    def _act(self, node, *, phase='node_action'):
        """One pipeline node action, bounded and visible while it runs.

        A read stamps itself so the watchdog can name the call the silence belongs to;
        an action did not, so a run wedged inside ``run_node`` looked exactly like a run
        with nothing in flight.  This stamps the same way, bounds the call with
        ``bounded_action``, and refuses to carry on when the node never came back: the
        plan said an input would be sent, so a missing answer is a failed step, not a
        step to repeat silently.

        A node that *did* come back and reported failure is different: the screen still
        answers and nothing is stuck.  That case is journalled as
        ``node_action_unconfirmed`` and then **the page decides** (D74): the entry task
        ends on ``LimbusUnknown`` whenever it reaches a page outside its own ``next``
        lists, so its failure verdict is a statement about the task's route, not about
        the screen.  One bounded read is taken in the page the action was sent from; if
        the screen moved, the action did its job and the loop carries on.  If it did not
        move, the task really is torn and the run ends with a named reason (D72).
        """
        if self.tasker is None:
            raise RuntimeError('a node plan needs a Maa tasker')
        now = time.monotonic()
        self.artifacts['heartbeat'] = now
        deadline = bounded_action(self.deadline)
        acting = {'phase': phase, 'since': now, 'node': node,
                  'page': self.state.get('page'),
                  'limit_seconds': round(deadline - now, 1)}
        self.artifacts['acting'] = acting
        try:
            verdict = run_node(self.tasker, node, deadline)
        finally:
            acting['lasted_seconds'] = round(time.monotonic() - now, 1)
        # A task the loop started itself hands the controller route back when it ends,
        # whether it succeeded or not (D86, live `packaged-mirror-20261024-022543`: the
        # entry task ended and the next click wedged the framework for 781 s).  Reads
        # started by the loop do not do this, so the moment is known here and nowhere else.
        mark = getattr(self.device, 'mark_action_ended', None)
        if mark is not None:
            mark()
        if verdict.get('error') or verdict.get('timed_out'):
            raise ActionNeverReturned(
                'the action node %s did not come back inside %.1f s (%s)'
                % (node, acting['limit_seconds'],
                   verdict.get('error') or verdict.get('verdict')))
        if not verdict.get('task_succeeded'):
            self.note('node_action_unconfirmed', node=node,
                      verdict=verdict.get('verdict'),
                      lasted_seconds=acting['lasted_seconds'],
                      page=acting['page'])
            moved = self._page_after_a_failed_node(acting['page'])
            if moved is not None:
                self.note('the_task_ended_but_the_page_moved', node=node,
                          page=acting['page'], now=moved)
                # The page moved, so the loop may keep *reading* (D74) -- but the task
                # that owned this controller was torn down, and MaaFW answers the next
                # click with `controller not found [req.controller_id=]` while the
                # Python side blocks inside the native call.  Live run
                # `packaged-mirror-20261024-010918` froze exactly there: the journal
                # stopped at that intent and the harness had to kill the process six
                # minutes later, with no watchdog line and no ending.  ``controller.id``
                # still read non-empty, which is the limit D71 could not close from the
                # outside, so the door closes from the inside instead: reads stay open,
                # input does not, and the next input names the ending.
                lost = getattr(self.device, 'note_binding_lost', None)
                if lost is not None:
                    lost(BINDING_GONE_AFTER_A_TORN_TASK)
                return verdict
            # Maa tears the task down when a node fails; the controller stops answering
            # clicks while screenshots still do (two live runs, 2026-10-23).  Ending here
            # is what turns "sits until the budget" into a named stop, and it also blocks
            # any later input through this device (D72).
            end = getattr(self.device, 'end_session', None)
            if end is not None:
                end(ActionNodeFailed.reason)
            raise ActionNodeFailed('the action node %s reported %s'
                                   % (node, verdict.get('verdict')))
        return verdict

    def _flow(self, deadline, steps, observe_only):
        """Walk the named session flow, then report its records.

        Each step waits for its own token, clicks inside that token's box, and stops
        the whole flow the moment the page does not answer. One step is one input:
        the flow never guesses a coordinate for a control it has not recognised, and
        never sends a second input to a page that did not move.
        """
        if self.controller is None:
            raise RuntimeError('a named flow needs a controller')
        return run_flow(self.tasker, self.controller, self.journal, self.directory,
                        deadline, steps, observer=self.observer,
                        registry=self.registry,
                        observe_only=observe_only or self.settings.observe_only,
                        interval=self.settings.interval, rounds=self.settings.rounds)

    # -- the loop ----------------------------------------------------------
    def _admit_capacity(self, kind, payload):
        """Native evidence admission precedes domain input intents, not receipts."""
        admit = getattr(self.device, 'before_input', None)
        if admit is None:
            return None
        now = time.monotonic()
        observation = self.artifacts.get('last_page_observation') or {}
        stamp = dict(phase='evidence_admission', since=now, page=observation.get('page'))
        self.artifacts['admitting'] = stamp
        try:
            return admit(kind, payload)
        finally:
            stamp['lasted_seconds'] = round(time.monotonic() - now, 1)

    def _shop_review_samples(self, visit, names, keywords):
        key = (self.run_id, visit, tuple(sorted(names)), tuple(sorted(keywords)))
        cached, samples = getattr(self, '_shop_review_cache', (None, []))
        if key == cached:
            return samples
        from ..learning.shop_learning import verified_samples
        try:
            samples = verified_samples(self.store.path.parent.parent/'build/learning-review/shop',
                                       names, keywords)
        except (ValueError, OSError) as error:
            samples = []
            self.note('shop_learning_unavailable', reason=str(error), input_sent=False)
        self._shop_review_cache = key, samples
        return samples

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
        from ..screen.page_carry import unknown_needs_reread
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
            from ..screen.page_carry import map_by_structure
            from ..mirror_map.map_vision import map_clicks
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
        from ..screen.page_carry import carry_page as _carry_page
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
            from ..battle.battle_chrome import forget_outside_battle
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
            from .theme_vision import ThemeCatalog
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

    def _step_read_map(self, tick):
        """Everything the map says: the party, the nodes it can reach, and why there may be none."""
        decided = self._step_find_party(tick)
        if decided is not None:
            return decided
        self._step_commit_node(tick)
        self._step_drop_refused(tick)
        decided = self._step_note_map(tick)
        if decided is not None:
            return decided
        return None

    def _step_find_party(self, tick):
        """Where the party stands, from this frame or from the last sure reading on this floor."""
        view_record=self._normalise_view_once(tick.record)
        if tick.state.pop('view_read_pending',False):
            self._record(tick.page,tick.record,str(frame_file(tick.directory)),[],None,'map_view_successor_awaiting_capture')
            self.artifacts['steps'][-1]['passed']=True
            return self._result(tick.page,None,tick.state.pop('view_refresh_input_sent',True),None,waiting=True)
        if view_record is not None:
            tick.record=view_record
            tick.page=resolve_scene(self.registry,tick.directory,tick.record)
            if not map_dispatch.is_map(tick.page):
                self._record(tick.page,tick.record,str(frame_file(tick.directory)),[],None,'map_view_successor_requires_reobserve')
                self.artifacts['steps'][-1]['passed']=True
                return self._result(tick.page,None,True,None,waiting=True)
        # The party does not teleport inside one floor (D266): remember the last point this
        # floor produced, and hand it back to the reader when a frame cannot read it.
        tick.cached = self.state.get('map_party_point')
        tick.floor = tick.record.get('floor') or self.state.get('map_floor')
        if tick.record.get('floor') is not None:
            self.state['map_floor'] = tick.record.get('floor')
        tick.now = time.monotonic()
        tick.fallback = None
        if (tick.cached and tick.floor is not None and self.state.get('map_party_floor') == tick.floor
                and tick.now - float(tick.cached.get('at', 0.0)) <= MAP_PARTY_CACHE_SECONDS):
            tick.fallback = tuple(tick.cached['point'])
        # A party the agent could not read is not the same fact as a frame with no
        # party: the loop's own process can read the very frame the agent wrote
        # (`packaged-mirror-20261025-083716`: probe read (1012,595) while the field was
        # null), and an empty candidate list then stops the run for the wrong reason.
        # So the field is a first reading and this is a second; both must fail before
        # the frame is treated as unreadable (D287).
        # Zooming out and pushing the view to its bottom edge happens once per floor,
        # before the candidates are asked for: the operator's instruction (m18974) is
        # that every node of the floor must be in the frame the reader samples.  It is
        # idempotent (`state['view_normalised']`) and never fatal -- a gesture failure is
        # journalled and the walk continues off-centre.
        # Only a MAP frame: `candidates_of` answers (None, None) for any other scene, so on
        # 2,113 non-map steps of five Mirror runs (2026-12-11) these two readings cost 592 s
        # and nothing used the party they reported on 2,087 of them.
        tick.probe_party = None
        tick.on_map = map_dispatch.is_map(tick.record.get('scene'))
        if tick.on_map and tick.record.get('map_party') is None:
            # A null party now names the reader that came back empty (D294): the next live
            # run says whether it was the torch pair, the marker or the ring, instead of
            # leaving three rounds to guess.
            try:
                readings = map_vision.party_readings(cv2.imread(str(frame_file(tick.directory).with_suffix('.png'))))
            except Exception as error:  # a diagnostic may never end a run
                readings = {'failed': type(error).__name__}
            if readings.get('chosen') is None:
                self.note('map_party_readings', input_sent=False, **readings)
            probe = party_probe(tick.directory, tick.record)
            if probe and probe.get('read'):
                # `candidates_of` re-reads the frame, so handing the reading over as
                # the fallback party is the only way it is actually used (D288: live
                # `packaged-mirror-20261025-083843` wrote the point and still produced
                # zero candidates because the record was rebuilt from disk).
                tick.probe_party = tuple(probe['point'])
                self.note('map_party_from_probe', point=list(probe['point']),
                          size=probe.get('size'), channels=probe.get('channels'))
        return None

    def _step_commit_node(self, tick):
        """Keep to the node already chosen while it is still offered, and note what was read."""
        tick.frame, tick.candidates = candidates_of(tick.directory, tick.record,
                                          fallback_party=tick.fallback or tick.probe_party,
                                          previous_party=self.state.get('last_party'))
        tick._side_hint = None
        try:
            _sides = [int(box[2]) for box in (tick.candidates or ()) if len(box) >= 4 and int(box[2]) > 100]
            if _sides:
                _sides.sort()
                tick._side_hint = _sides[len(_sides) // 2]
        except (TypeError, ValueError, IndexError):
            tick._side_hint = None
        # Every frame re-votes on which node to take, and the vote legitimately alternates
        # between two mechanisms (edge said [1345,94] on every frame of `-191823`, while the
        # intent target flipped to [768,169] every other frame -- 578 px, three tiles).  A
        # click that has already gone out is a decision, so it holds until it is answered or
        # the retry budget runs out, instead of being re-decided on each frame (D424).
        tick.committed = self.state.get('map_committed')
        if tick.committed and tick.candidates and box_key(tick.candidates[0]) != box_key(tick.committed):
            self.note('map_commitment_held', committed=[int(v) for v in tick.committed],
                      planned=[int(v) for v in tick.candidates[0]])
            tick.candidates = [tick.committed] + [box for box in tick.candidates
                                        if box_key(box) != box_key(tick.committed)]
        if tick.record.get('map_party'):
            self.state['last_party'] = [int(v) for v in tick.record['map_party']]
        # The one-step rule is enforced at every map click, so the numbers it needs travel
        # with the step: the reach the candidate list measured and the party it measured it
        # from.  Without this the door would always open (D352).
        _reach = tick.record.get('map_step_reach')
        if _reach:
            self.state['map_step_reach'] = _reach
        if tick.record.get('map_party') is not None:
            self.state['map_party'] = list(tick.record['map_party'])

        # A record field is not a log line (D310 shipped one and no wire): `party_snap_failed`
        # and `map_party_in_candidates` were written onto the record and never appeared in the
        # journal, so an earlier round read "the key never appeared" as "the branch never ran".
        # `_debug` used to be a hand-written list, and every field I forgot to add read
        # afterwards like "that branch never ran" (D310, D396, D397, D404 -- four times).
        # It now collects every `map_*` field by prefix and only skips the ones too large
        # to be useful in a journal line.
        _BULKY = ('map_candidates', 'map_candidate_kinds', 'map_step_line')
        _debug = {name: value for name, value in tick.record.items()
                  if name.startswith('map_') and name not in _BULKY
                  and value is not None}
        if _debug:
            self.note('map_candidates_debug', **_debug)
        # A field whose value is legitimately None never reaches `_debug` (the dict filters
        # on `is not None`), so "party_node is absent" reads exactly like "locking never
        # ran".  This line always fires once per map step, so absence means absence (D397).
        if tick.record.get('map_seen_node') is not None or tick.record.get('party_node') is not None:
            self.note('map_party_node', node=tick.record.get('party_node'),
                      read=tick.record.get('map_party'), nearest_px=tick.record.get('party_nearest_px'),
                      seen=tick.record.get('map_seen_node'))

    def _step_drop_refused(self, tick):
        """Leave out the nodes this party was already refused."""
        # The record knows which picture and which size this process read; that fact has to
        # reach the journal explicitly, because a field written into `record` is only
        # serialised by a `note(...)` that names it (D310 shipped the field and no wire).
        tick.seen = (tick.record or {}).get('map_frame_seen')
        if tick.seen:
            self.note('map_frame_seen', **tick.seen)
        # Drop the nodes this party has already been refused on (see the refused_targets note
        # below); the set is keyed by box *and* party so moving the party clears the verdict.
        relative_refusals = self.state.get('map_refused_relative')
        if relative_refusals and tick.candidates and not tick.committed:
            untried = [box for box in tick.candidates if not any(map_dispatch.same_relative_destination(
                previous, map_dispatch.relative_destination(tick.record, box)) for previous in relative_refusals)]
            if len(untried) != len(tick.candidates):
                self.note('map_relative_refusals_retained', dropped=len(tick.candidates)-len(untried), left=len(untried))
                tick.candidates = untried
        refused = self.state.get('refused_targets')
        if refused and tick.candidates:
            party_now = tick.record.get('map_party')
            key_party = tuple(party_now) if party_now else None
            kept = [box for box in tick.candidates
                    if (box_key(box), key_party) not in refused]
            if len(kept) != len(tick.candidates):
                dropped = len(tick.candidates) - len(kept)
                if kept:
                    self.note('map_candidates_refused_before', dropped=dropped, left=len(kept))
                    tick.candidates = kept
                else:
                    # Refusing every candidate refuses every input: the memory may narrow the
                    # list but never empty it (D335).  Measured on `-162808`, where one refused
                    # target left nothing and the loop answered "no destination" three times.
                    self.note('map_refused_all_fell_back', dropped=dropped,
                              reason='refusing_the_last_candidate_would_refuse_every_input')
                    # Every destination ahead was pressed and ignored: the battle the party
                    # stands on may still be owed, so its own node is tried once first.
                    from .run_wiring import own_node_offer
                    own_node = own_node_offer(self.state, party_now, tick._side_hint, tick.candidates, refused_all=True)
                    if own_node is not None:
                        self.note('map_own_node_offered', box=own_node, party=list(party_now),
                                  after='every_destination_ahead_was_refused', input_sent=False)
                        tick.candidates = [own_node]
        # A click can only take the party one tile: `-194702` alternated between a target 1.1
        # tiles away and one 2.0 tiles away, and the far one can never be walked to, so half
        # the intents were dead on arrival (D427).  Measured with the frame's own box side as
        # the ruler, never a constant.
        if tick.candidates and tick.record.get('map_party') and isinstance(tick._side_hint, int) and tick._side_hint > 0:
            _party = tick.record['map_party']
            _pitch_hint = ((tick.record.get('map_connected_step') or {}).get('step')
                           or tick._side_hint)
            def _reachable_ish(box):
                bx = box['box'] if isinstance(box, dict) else box
                cx, cy = bx[0] + bx[2] / 2.0, bx[1] + bx[3] / 2.0
                dist = ((cx - _party[0]) ** 2 + (cy - _party[1]) ** 2) ** 0.5
                return 0.55 * _pitch_hint <= dist <= 1.75 * _pitch_hint
            _kept = [box for box in tick.candidates if _reachable_ish(box)]
            if len(_kept) != len(tick.candidates):
                # An empty list must also replace the old one: keeping the unfiltered list
                # whenever every candidate was too far is how a 4.1-tile target still got
                # clicked on `-195204` (dropped=1 left=1 repeated while the click went 770 px
                # away).  Nothing reachable is a real answer -- the recovery ladder owns it.
                self.note('map_candidates_too_far', dropped=len(tick.candidates) - len(_kept),
                          left=len(_kept), side=tick._side_hint)
                tick.candidates = _kept
        if self.state.get('battle_may_be_owed') and tick.record.get('map_party') and tick.candidates is not None:
            # The previous session ended in a battle: the game takes it back by a press
            # on the node under the party (session_resume), offered once.
            self.state.pop('battle_may_be_owed', None)
            from .run_wiring import own_node_box
            _owed = own_node_box(tick.record['map_party'], tick._side_hint)
            self.note('map_own_node_offered', box=_owed, party=list(tick.record['map_party']),
                      after='the_previous_session_ended_in_a_battle', input_sent=False)
            tick.candidates = [_owed]
        if tick.candidates is not None:
            # Nothing ahead, twice: the party may be standing on a battle it still owes.
            from .run_wiring import own_node_offer
            own_node = own_node_offer(self.state, tick.record.get('map_party'), tick._side_hint, tick.candidates)
            if own_node is not None:
                self.note('map_own_node_offered', box=own_node, party=list(tick.record['map_party']),
                          empty_reads=self.state['map_empty_offers'], input_sent=False)
                tick.candidates = [own_node]

    def _step_note_map(self, tick):
        """Keep the reading for the next step, and note why a map shows no node."""
        self._step_note_party(tick)
        decided = self._step_note_no_node(tick)
        if decided is not None:
            return decided
        return None

    def _step_note_party(self, tick):
        """Hold the commitment through the filters and note how the party was found."""
        # The commitment has to be re-applied after every filter that may drop it: the
        # refused-target memory above is exactly a list of tiles this party already failed
        # on, so a committed target that was refused once vanished here and the plan went
        # back to the new vote (D424's first live run: `map_commitment_held` fired five
        # times, yet `window_intent` still carried the planned target).
        tick.committed = self.state.get('map_committed')
        if tick.committed and tick.candidates and box_key(tick.candidates[0]) != box_key(tick.committed):
            self.note('map_commitment_restored', committed=[int(v) for v in tick.committed],
                      planned=[int(v) for v in tick.candidates[0]])
            tick.candidates = [tick.committed] + [box for box in tick.candidates
                                        if box_key(box) != box_key(tick.committed)]
        # The source says where the anchor *came from*, not whether a probe also answered.
        # The old rule (`'probe' if probe_party is not None else ...`) labelled every step
        # `probe` as soon as the D286 probe answered -- which it almost always does -- so the
        # journal claimed the main reader was silent while `map_frame_seen` showed it
        # answering (1091,252) on the same frames (D312).  Eight rounds were spent chasing a
        # fallback that was never used.
        lattice = (tick.record or {}).get('map_lattice')
        if lattice:
            self.note('map_lattice', **lattice)
            # D333: the line reading is its own event, so a MAP frame says what it pointed at
            if (tick.record.get('map_lattice') or {}).get('line_step'):
                self.note('map_line_step', **(tick.record['map_lattice']['line_step']))
        if tick.on_map:
            self.note('map_party_anchor',
                      source=(party_anchor_source(tick.record) if tick.record.get('map_party')
                              else ('probe' if tick.probe_party is not None else 'none')),
                      party=tick.record.get('map_party') or tick.probe_party,
                      candidates=len(tick.candidates or ()))
        # Off the map there is no party to miss: a row here counted as a failed reading in
        # the run history, 2,113 of the 2,120 it reported for those runs.
        gap = party_anchor_gap(tick.record.get('map_party'), tick.candidates) if tick.on_map else None
        if gap:
            # Live `packaged-mirror-20261025-083025` stopped as `no_candidate_node_observed`
            # with three frames whose party read as null: the missing fact was the party,
            # not the nodes (D285).
            self.note('map_party_unread', page=tick.page, scene=tick.record.get('scene'),
                      source=party_anchor_source(tick.record), cached=tick.fallback is not None,
                      candidates=len(tick.candidates or ()), reason=gap)

        if tick.record.get('map_party_from_cache'):
            # `candidates_of` may report a cached party while this loop holds no cache
            # of its own (the probe reading is handed over as `fallback_party`), so the
            # age is optional rather than assumed (D289: live run 084116 crashed here).
            self.note('map_party_from_cache', floor=tick.floor,
                      age_s=(round(tick.now - float(tick.cached['at']), 1) if tick.cached else None))
        elif tick.record.get('map_party'):
            self.state['map_party_point'] = {'point': [int(v) for v in tick.record['map_party']],
                                             'at': tick.now}
            self.state['map_party_floor'] = tick.floor

    def _step_note_no_node(self, tick):
        """Remember the candidates; when there are none, say which kind of none it is."""
        self.state['map_party'] = tick.record.get('map_party')
        self.state['map_candidate_kinds'] = tick.record.get('map_candidate_kinds')
        if tick.candidates is not None:
            # `candidates_of` answers None for every page that offers no destinations, so
            # this is the map case without spending another page comparison on it (D44
            # ratchets the runner's page checks; D65 only needed the offer recorded).
            # The journal never carried the destinations a map frame offered, so a
            # gesture's effect could only be judged by the page chrome: a rung that
            # brings a node into view without touching the header left no evidence at
            # all, which is why `rarely` was a lower bound and not a verdict (D62).
            # Record the offer as the loop saw it -- adjacency filter included, because
            # that is what the loop was really allowed to choose from.
            kinds = self.state.get('map_candidate_kinds') or {}
            boxes = [[int(v) for v in (item['box'] if isinstance(item, dict)
                                       else item)] for item in (tick.candidates or ())]
            self.note('map_nodes_offered', offered=len(tick.candidates or ()),
                      boxes=boxes,
                      kinds=[kinds.get(box_key(box)) for box in boxes],
                      scores=tick.record.get('map_candidate_scores'),
                      native_glyphs=tick.record.get('map_native_glyphs',[]),
                      party=self.state.get('map_party'),
                      reason='the_destinations_this_map_frame_offered_to_the_loop')
        # When a MAP page yields no candidate the reason is one of two very different
        # things -- the image handed to the reading is not the one the evidence file
        # holds, or the party was not read in it.  Record both so the next live stop
        # answers it instead of being guessed at: the offline reading of the same PNG
        # gives the party every time (evidence/runtime/packaged-mirror-20261022-092529/
        # frame-0002.png -> (1628,558)) while the packaged loop reported no candidate.
        if tick.page=='MAP' and not tick.candidates and hasattr(tick.frame,'shape'):
            here=party_point(tick.frame)
            self.note('map_candidates_empty',size=[int(tick.frame.shape[1]),int(tick.frame.shape[0])],
                      party=list(here) if here else None,
                      ocr=len(tick.record.get('ocr') or []))
        # D236: a map whose theme pack the reader could not read still offers
        # destinations, and the only screen that fakes them is the node panel -- the
        # page that prints `Enter`.  So when the header says what the page is, no
        # panel is on screen and this run has not clicked a map yet, one click goes
        # out; the settle read judges it like any other, and the page stays UNKNOWN
        # (acting on a page is not identifying it -- `map_header` keeps failing closed).
        if map_dispatch.can_probe_header_only(tick.page) and _header_was_read(tick.record):
            tried = self.state.setdefault('map_blind_tried', [])
            panel = _panel_on_screen(tick.record)
            boxes = list(tick.candidates or ())
            if panel is None and not boxes:
                # `candidates_of` refuses an unnamed scene, and the party is often what
                # could not be read here, so the ranked boxes come from the frame alone.
                try:
                    # The floor header was read, so this *is* a map: its nodes are
                    # readable even though the pack line -- the page's identity -- is
                    # not, and walking needs the nodes, not the identity (operator,
                    # m17003: "你要走进boss房和卡包有什么关系").  The ranked list is
                    # the same one a named map uses, so the boss room and the cyan
                    # step are offered instead of three blind boxes.
                    _, ranked = candidates_of(self.directory, tick.record, header_only=True)
                    boxes = list(ranked or ()) or blind_map_boxes(self.directory, tick.record)
                except (OSError, ValueError, RuntimeError):
                    boxes = []
            if boxes:
                self.state['map_blind_boxes'] = True
            fresh = [item for item in boxes if box_key(item) not in tried]
            if panel is None and fresh and len(tried) < BLIND_MAP_STEPS:
                box = list(fresh[0])[:4]
                tick.point = [int(box[0] + box[2] / 2), int(box[1] + box[3] / 2)]
                if not self._map_click_allowed(tick.point):
                    reason='map_target_outside_current_step'
                    self.note('map_input_withheld',target=box,point=tick.point,
                              reason=reason,input_sent=False)
                    recovered=self._recover(tick.page,tick.state,{'reason':reason},
                                            {'page':tick.page,'action':CLICK,'target':box})
                    if recovered is not None:return recovered
                    self._end_session(reason)
                    return self._result(tick.page,None,False,reason,done=True)
                self._admit_capacity('blind_map', ('click', *tick.point))
                self.note('acted_on_a_map_without_a_pack_line', target=box, point=tick.point,
                          frame=tick.record.get('frame'), tried=len(tried) + 1,
                          budget=BLIND_MAP_STEPS)
                tried.append(box_key(box))
                self.state['map_acted_once'] = True
                self.state['map_pending'] = box
                self.device.click(*tick.point)
                return self._result(tick.page, tick.point, True, None)
            if panel is None and self.state.get('map_blind_boxes') and not fresh:
                # Every destination this frame offered was already tried: nothing is
                # left to learn here, so name the ending instead of idling to the clock.
                self._end_session(MAP_HEADER_UNIDENTIFIED)
                return self._result(tick.page, None, False, self.state.get('session_ended'))
        return None

    def _step_settle_ledgers(self, tick):
        """Bring the run's own records up to this page before anything is planned."""
        decided = self._step_settle_transactions(tick)
        if decided is not None:
            return decided
        decided = self._step_read_choices(tick)
        if decided is not None:
            return decided
        return None

    def _step_settle_transactions(self, tick):
        """Deployment, exploration, run, event and payout records follow the page."""
        # The participant screen (maalimbus/party_vision.py): a node opens it and
        # nothing leaves it until the party is full.  Read here, before the page
        # switch, so a frame the classifier has no name for is still answered --
        # the live loops used to walk into it, leave `Total Participants 0 / 12`
        # untouched, and then sit in front of a battle HUD that never advanced.
        deployment_data=self.deployment_transaction.data if self.deployment_transaction else {}
        tick.stop_requested = tick.settings.stop_page == tick.page
        if not tick.settings.observe_only and not tick.stop_requested:
            from ..battle import party_vision
            size = tick.record.get('size') or (1920, 1080)
            party_reads = [Text(t['text'], tuple(t['box']), t['score'])
                           for t in tick.record.get('ocr', [])]
            # The deployment transaction owns this page once it has seen it: it knows
            # the saved order and whether that order is already printed, which is more
            # than "fill the party" can say.  Only an unowned page falls through here.
            # These scenes already have an owner (the deployment reader, which knows
            # the saved order and whether that order is printed).  The party plan only
            # answers a page the classifier cannot name.
            party_plan = party_vision.plan(
                party_reads, size, tick.state.get('party_cards_clicked', 0),scene=tick.page,
                unresolved=bool((deployment_data or {}).get('pending')
                                or (deployment_data or {}).get('submit_pending')))
            if party_plan is None and party_vision.is_page(party_reads, size) is False:
                # Say why this frame was not answered instead of returning None
                # silently: an unread counter and a page that is not this one look
                # identical from the outside (D25's lesson, applied to the plan).
                counted = party_vision.participants(party_reads, size)
                if counted is not None or party_vision.looks_like_page(party_reads, size):
                    self.note('party_plan_refused', participants=list(counted) if counted else None,
                              reason='the_counter_and_the_label_did_not_both_read',
                              input_sent=False)
            if party_plan is not None:
                x,y,w,h=party_plan['target']
                tick.point=(random.randint(x+max(0,w//3),x+max(0,2*w//3)),
                       random.randint(y+max(0,h//3),y+max(0,2*h//3)))
                tick.delay=random.randint(350,750)
                self.note('party_intent', target=list(party_plan['target']),point=list(tick.point),delay_ms=tick.delay,
                          reason=party_plan['reason'],
                          selected=party_plan['selected'], total=party_plan['total'])
                self.device.click(tick.point[0], tick.point[1])
                self.artifacts['clicks_sent'] += 1
                if party_plan['action'] == 'select':
                    tick.state['party_cards_clicked'] = int(tick.state.get('party_cards_clicked', 0)) + 1
                time.sleep(tick.delay/1000+tick.settings.interval)
                return self._result(tick.page, list(tick.point), True, None)
        if (not tick.settings.observe_only and not tick.stop_requested and tick.page=='MAP' and self.exploration is not None
                and (not tick.candidates or tick.state['map_attempts']>=2
                     or self.exploration.current_room_ready(tick.record,frame_file(tick.directory))
                     or self.exploration.continuing_map_recovery(tick.record,frame_file(tick.directory)))):
            recovered=self._explore_unknown(tick.record,tick.frame,tick.candidates)
            if recovered is not None:
                tick.state['map_attempts']=0;tick.state['map_progress'].leave()
                return recovered
        if self.store is not None and not tick.settings.observe_only:
            active=self.store.data.get('active') or {}
            if settle_entry_successor(self.store,self.run_id,page=tick.page,proof=frame_file(tick.directory)):
                self.note('entry_successor_observed',page=tick.page,input_sent=False)
            if active.get('phase')=='entry_pending' and tick.page=='DUNGEON_TEAM':
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'entry_confirmation_pending_no_retry')
                return self._result(tick.page,None,False,stopped,done=True)
        tick.event_result_page = tick.page == 'EVENT_RESULT'
        if tick.event_result_page:
            from .event_vision import result_stalled
            if result_stalled(tick.state,tick.record.get('ocr'),tick.record.get('size') or (1920,1080)):
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'event_result_semantic_progress_stalled')
                return self._result(tick.page,None,False,stopped,done=True)
        else:
            tick.state['event_unchanged']=0;tick.state['event_signature']=None
            tick.state.pop('event_result_dispatched',None)
        self._settle_battle_submission(tick.page)
        # Only the screens that *print a module cost* may be stopped for a budget
        # proof.  The closing dialog is the claim step -- it prints the floors and
        # `Last Mirror Complete`, no cost at all -- and gating it stopped every
        # cleared run at the doorway to its reward (live `packaged-mirror-20261025-052807`:
        # `RUN_REWARD_DIALOG` frame read `[HARD] Floor1 6/6 ... Last Mirror Complete`
        # and the run ended `reward_module_cost_not_proven`, 0 clicks).  The claim
        # button is still anchored by the page's own plan (`run_reward_claim_not_anchored`).
        # Only the enkephalin-module purchase screen is a cost gate.  The weekly-bonus
        # question is answered by the ledger (window.plan_step: `bonus.spend` picks
        # Confirm or Cancel and refuses by name when the control is not anchored), and
        # the closing dialog prints no cost at all (D248).  Gating the bonus screen on a
        # module cost stopped a cleared five-floor run at
        # `reward_module_cost_not_proven` (evidence/runtime/packaged-mirror-20261025-053045:
        # its frame reads "Spend your 'Weekly Bonuses, to claim the bonus rewards?" with
        # `Confirm` [1110,718,116,40] and `Claim` [1680,859,86,42]).
        if page_vocabulary.is_run_summary(tick.page):
            self._observe_clear_summary(tick.record)
        self._observe_lost_summary(tick.record)
        reward_result = self._paid_reward_handoff(tick.page, tick.record, tick.frame, tick.candidates)
        if reward_result is not None:
            return reward_result
        return None

    def _step_read_choices(self, tick):
        """An event's choices, the map's next node and the healing offer."""
        self._step_read_event(tick)
        decided = self._step_read_healing(tick)
        if decided is not None:
            return decided
        return None

    def _step_read_event(self, tick):
        """Which event choice to take."""
        tick.choice_index = 0
        if tick.page == 'EVENT_CHOICE':
            options = choice_options(tick.record.get('ocr'), tick.record.get('size'))
            tick.candidates = [box for box, _text in options]
            tick.choice_index = preferred_choice(options,
                                            gift_hints(tick.record.get('ocr'),
                                                       tick.record.get('size')))
            from .event_vision import (cyborg_city_choice, garden_refusal_choice,
                                       refusal_choice)
            try:
                city_choice=cyborg_city_choice(tick.record.get('ocr'),tick.record.get('size'),options)
                garden_choice=garden_refusal_choice(tick.record.get('ocr'),tick.record.get('size'),options)
            except ValueError as error:
                # An event the loop has not been taught by name is not a stop: the page
                # still prints the controls it offers, and a page with exactly one
                # decline row can be declined without knowing which event it is.
                self.note('event_identity_not_known',reason=str(error),
                          answer='the page\'s own declining control, if it prints one')
                city_choice = garden_choice = None
            if city_choice is not None:
                tick.choice_index=city_choice
                self.note('cyborg_city_choice',answer='No',source='current exact city question and Yes/No labels',
                          strategy='three No answers disable the factory; each page is freshly identified')
            if garden_choice is not None:
                tick.choice_index=garden_choice
                self.note('garden_refusal_choice',answer='Refuse',
                          source='current exact garden dialogue and two high-confidence controls',
                          strategy='bounded refusal; no inferred gift/healing benefit')
            if city_choice is None and garden_choice is None:
                # One score per option (event_score): more gifts and surer ones first,
                # a fight for gifts like any gift option; the one declining row only
                # wins over rows nothing is known about (player, 2026-12-10). Until then
                # a declining row was taken even over a row announcing a gift.
                from . import event_score
                from .event_vision import hinted_options
                decline=refusal_choice(tick.record.get('ocr'),tick.record.get('size'),options)
                base=ROOT/'assets/resource/base'
                tick.choice_index,_scores=event_score.choose(
                    options,hinted=hinted_options(options,gift_hints(tick.record.get('ocr'),tick.record.get('size'))),
                    declining=decline,outcomes=event_score.load_outcomes(base),
                    policy=event_score.load_policy(base))
                self.note('event_option_scores',chosen=tick.choice_index,answer=options[tick.choice_index][1] if options else None,
                          scores=_scores,input_sent=False)
                if decline is not None and tick.choice_index==decline:
                    self.note('refusal_choice',answer=options[decline][1],
                              source='the declining row scored highest of the rows read',
                              strategy='bounded refusal; nothing else on the page scored above it')
            # A dialogue that asks several rounds greys out the answers already given,
            # and a greyed row does nothing when pressed. Live pi-20261129-115300: the
            # LCB Checkup boss's Hohenheim questions, the first row greyed, pressed every
            # six seconds for over an hour (the event's timer kept the frame changing, so
            # no repeat guard fired). event_vision.choose_live_option skips greyed rows and
            # moves on after two presses of the same row on the same set of rows.
            from .event_vision import choose_live_option
            image=cv2.imread(str(frame_file(tick.directory).with_suffix('.png'))) if tick.directory else None
            picked,why=choose_live_option(options,tick.choice_index,image,tick.state.setdefault('event_choice_presses',{}))
            tick.candidates=[box for box,_text in options]   # a live card below the read rows may be added
            if picked!=tick.choice_index:
                self.note('event_choice_moved',was=tick.choice_index,now=picked,reason=why,
                          answer=options[picked][1],input_sent=False)
            tick.choice_index=picked

    def _step_read_healing(self, tick):
        """The map's own bookkeeping, then what may be healed here."""
        if map_dispatch.is_map(tick.page):
            if self.theme_transaction is not None and self.theme_transaction.data.get('pending'):
                from .theme_vision import ThemeCatalog
                tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
                try:
                    self.theme_transaction.observe(self.run_id,map_header(tick.texts,tick.record.get('size') or (1920,1080)),
                                                   ThemeCatalog(ROOT/'assets/resource/base'),frame_file(tick.directory))
                except ValueError as error:
                    stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,str(error))
                    return self._result(tick.page,None,False,stopped,done=True)
            # A node the run has already sent a click to is not offered again on the
            # same floor: live run build/window-run76.json clicked one spot eight times,
            # each time opening the same gift tray over the map and confirming it away.
            # Only a *named* floor change starts a new floor and clears the tried set.
            header = map_header([Text(item['text'], tuple(item['box']), item['score'])
                                 for item in tick.record.get('ocr') or []],
                                tick.record.get('size') or (1920, 1080))
            tick.floor = getattr(header, 'floor', None)
            tick.state['map_progress'].note_floor(tick.floor)
            tick.state['floor_now'] = tick.floor
            if tick.state['map_points']:
                # The calibration path: the caller names the points, so a floor whose
                # nodes the frame does not read can still be walked while the reading
                # is being fixed. Scale is taken from the frame, not assumed.
                frame_width = (tick.record.get('size') or (1920, 1080))[0]
                scale = frame_width / 1280.0
                side = max(40, round(60 * scale))
                tick.candidates = []
                for x, y in tick.state['map_points']:
                    cx, cy = int(round(x * scale)), int(round(y * scale))
                    tick.candidates.append([cx - side // 2, cy - side // 2, side, side])
            offered = tick.candidates
            tick.candidates = tick.state['map_progress'].remaining(offered)
            if offered and not tick.candidates:
                # Every spot this frame offers has already had its turn, but the page
                # still shows those spots: the bookkeeping is stale, not the reading.
                # evidence/runtime/packaged-mirror-20261022-070445 stopped on
                # `no_candidate_node_observed` while its own last four frames read four
                # candidates each, because all four were already in `tried`.
                tick.state['map_progress'].tried.clear()
                tick.candidates = list(offered)
                self.note('map_tried_reset', offered=len(offered),
                          reason='every_offered_node_was_already_tried')
        tick.heal_options=None
        if tick.page=='HEAL_SINNERS' or tick.page in ('UNKNOWN','UNKNOWN_DIALOG'):
            # The shop's Heal Sinners modal is drawn over the shop page: its three
            # numbered options are read from this frame (live
            # window-20261012-212047/frame-0012.json, whose third option reads
            # '3. Revive a single Sinner.' with its own 100 badge at [1768,611,50,42]).
            # The classifier names the modal off its own title and structure, and this read
            # binds the option the plan may aim at; an UNKNOWN frame that shows the same
            # structure is named here as well, so a window started while the modal is open
            # still reaches the one input that brings a key saved slot back.
            from ..shop.shop_revive import heal_sinners_options
            tick.heal_options=heal_sinners_options(
                [Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])],
                tick.record.get('size') or (1920,1080))
            if tick.heal_options is not None:
                tick.page='HEAL_SINNERS'
        tick.sha = tick.record.get('image_sha256')
        if page_vocabulary.is_loading(tick.page):
            # The loader shares WAIT_PAGES for planning, but owns a separate
            # bounded clock in the running loop.
            tick.state['unknown_seen'] = 0
            tick.state['unknown_since'] = None
            result = self._loading_wait(tick.page, tick.settings)
            if not tick.settings.observe_only and result.get('waiting') and tick.record.get('scene') == tick.page == 'LOADING':
                if tick.record.get('frame'):
                    result['diagnostic_sample'] = ('mirror_loader', tick.page, tick.record['frame'], tick.sha)
            return result
        tick.state.pop('loading_since', None)
        self._a_page_that_reads_ends_the_submit_clock(tick.page)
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
        from ..battle.battle_chrome import kind as chrome_kind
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
            from ..battle.battle_chrome import BOARD_PRESSES, remembered_presses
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
            from ..mirror_map.map_vision import floor_label as _floor_label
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

    def _step_prepare(self, tick):
        """What this page needs known before its plan: the team, a defeat, a skill offer."""
        decided = self._step_read_team(tick)
        if decided is not None:
            return decided
        if tick.page=='PRE_BATTLE_TEAM' and tick.team is not None and tick.team.get('order'):
            decided = self._step_read_order(tick)
            if decided is not None:
                return decided
        decided = self._step_read_defeat(tick)
        if decided is not None:
            return decided
        decided = self._step_read_notice(tick)
        if decided is not None:
            return decided
        return None

    def _step_read_team(self, tick):
        """The team page: which team is shown, and which order it carries."""
        tick.state['unknown_seen'] = 0
        tick.state['unknown_since'] = None
        tick.resume_hold = False
        if tick.state.get('session_resume') and not tick.settings.observe_only:
            from .session_resume import reconcile as resume_reconcile
            try:
                for action in resume_reconcile(self, tick.page, frame_file(tick.directory)):
                    self.note('session_resume_settled', input_sent=False, **action)
            except (ValueError, OSError) as error:
                self.note('session_resume_refused', page=tick.page, error=str(error)[:200], input_sent=False)
            tick.resume_hold = bool((tick.state.get('session_resume') or {}).get('hold'))
        if not tick.settings.observe_only and tick.page == 'TUTORIAL' and tick.sha in tick.state['tutorial_cards']:
            stopped = self._record(tick.page, tick.record, tick.frame, tick.candidates, None,
                                   'tutorial_card_repeated')
            return self._result(tick.page, None, False, stopped, done=True)
        if tick.page == 'TUTORIAL' and tick.sha:
            tick.state['tutorial_cards'].add(tick.sha)
        if tick.page in BATTLE_PAGES:
            # The battle is exempt from the repeated-plan guard because assigning and
            # submitting legitimately repeat the same two controls for many turns, but
            # it is not exempt from progress: the wave and turn readouts have to move.
            signature = (tick.record.get('wave'), tick.record.get('turn'))
            verdict = battle_progress(tick.state, signature, rounds=tick.settings.battle_rounds,
                                      frame=tick.frame,
                                      read_only_refresh=bool(tick.state.get('capacity_reobservations')))
            if verdict == 'stalled':
                stopped = self._record(tick.page, tick.record, tick.frame, tick.candidates, None,
                                       'battle_progress_stalled')
                return self._result(tick.page, None, False, stopped, done=True)
            if verdict == 'blind_long':
                waiter = dict(reason='battle_readouts_unreadable_for_a_whole_fight')
                recovered = self._recover(tick.page, tick.state, waiter, tick.candidates)
                if recovered is not None:
                    tick.state['battle_blind'] = 0
                    return recovered
                stopped = self._record(tick.page, tick.record, tick.frame, tick.candidates, None,
                                       'battle_readouts_unreadable_for_a_whole_fight')
                return self._result(tick.page, None, False, stopped, done=True)
        tick.team = team_state(tick.record, self.controls) if tick.page == 'PRE_BATTLE_TEAM' else None
        if tick.page=='DEPLOYMENT_RESET':
            tick.d=self.deployment_transaction.data if self.deployment_transaction else None
            pending=tick.d.get('pending') if tick.d else None
            tick.team={'reset_pending':bool(tick.d and tick.d['scope']==self.run_id and pending
                  and pending['kind']=='clear' and not pending.get('confirm_sent'))}
        if tick.team is not None:
            # Any page that produced a team reading is asked which saved team it
            # shows; only the pre-battle page and the deployment-reset stand-in ever
            # do, and the stand-in carries no header, so it writes nothing (D90).
            verdict = self._check_team(tick.team, page=tick.page)
            if (verdict or {}).get('kind') == 'mismatch':
                # A real TEAMS contradiction cannot silently substitute a different
                # saved build. Preset-only pages do not produce this verdict.
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,
                    'the_board_shows_a_different_saved_team_than_the_plan_deploys')
                self._detail(expected=verdict['wanted'],observed=verdict['seen'])
                return self._result(tick.page,None,False,stopped,done=True)
            tick.team['shown'] = (verdict or {}).get('seen')
        if tick.team is not None:
            from ..common.storage import ProfileStore, SINNERS
            slot = self.store.team_slot if self.store is not None else tick.settings.team
            from ..common.runtime_paths import data_directory
            saved = ProfileStore(data_directory(ROOT) / 'user-team-profiles.json').team(slot)
            if saved is not None and saved.deployment:
                tick.team['order'] = [SINNERS.index(sinner) + 1 for sinner in saved.deployment]
        if (tick.page=='PRE_BATTLE_TEAM' and tick.team is not None and not tick.team.get('order')
                and tick.team.get('numbers') and not tick.state.get('team_order_recorded')):
            # No saved order: the run follows the order the game shows for this team. What it
            # read is written down with its frame, because the settings cannot show it back.
            from ..common.runtime_paths import data_directory as _data_directory
            from ..team import team_order_record
            try:
                slot=self.store.team_slot if self.store is not None else tick.settings.team
                tick.entry=team_order_record.record(_data_directory(ROOT),slot,tick.team['numbers'],frame_file(self.directory))
            except (OSError,ValueError,TypeError):
                tick.entry=None
            if tick.entry:
                tick.state['team_order_recorded']=True
                self.note('deployment_order_read_from_game',slot=slot,order=tick.entry['order'],
                          frame=tick.entry['frame'],changed=tick.entry['changed'],input_sent=False)
                step_line(getattr(self,'journal',None),team_order_record.line(slot,tick.entry))
        return None

    def _step_read_order(self, tick):
        """The order on the page against the saved one: deploy, reset, or submit."""
        # Badges verify reuse of the saved order; they do not replace the user's
        # desired order merely because another permutation is readable.
        from ..team.team_order import order_from_badges
        read_order, read_reason = order_from_badges(tick.team.get('numbers') or ())
        if read_order is not None:
            if read_order != list(tick.team['order']):
                self.note('deployment_order_from_badges', order=read_order,
                          configured=list(tick.team['order']),
                          reason='observed_order_must_match_the_saved_order_for_reuse')
            tick.state['deployment_order_source'] = ('saved_verified_on_page'
                if read_order==list(tick.team['order']) else 'config')
        elif tick.team.get('numbers'):
            self.note('deployment_order_badges_unreadable', reason=read_reason,
                      configured=list(tick.team['order']))
            tick.state['deployment_order_source'] = 'config'

        if self.deployment_transaction is None:
            stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'deployment_transaction_or_counter_missing')
            return self._result(tick.page,None,False,stopped,done=True)
        if not tick.team.get('participants'):
            # The counter rolls up while it changes, so a frame that carries none is
            # a frame rather than a page (see _unread_deployment_retry): spend a
            # bounded round re-reading before the run gives up on the deployment.
            retry=self._unread_deployment_retry(tick.state,tick.page,'deployment_counter_not_read')
            if retry is not None:
                return retry
            stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'deployment_transaction_or_counter_missing')
            return self._result(tick.page,None,False,stopped,done=True)
        try:
            availability=tick.team.get('availability')
            if availability:
                if hashlib.sha256(frame_file(tick.directory).with_suffix('.png').read_bytes()).hexdigest()!=tick.record.get('image_sha256'):
                    raise ValueError('Deployment availability frame bytes differ')
                availability=dict(availability,frame=str(frame_file(tick.directory)),image_sha256=tick.record.get('image_sha256'))
            if tick.team['participants'][1]!=len(tick.team['order']) and not tick.team.get('unavailable'):
                retry=self._unread_deployment_retry(tick.state,tick.page,'deployment_availability_not_read')
                if retry is not None:return retry
            pending=self.deployment_transaction.data.get('pending') if self.deployment_transaction.data else None
            if pending and self.deployment_transaction.data['scope']==self.run_id:
                if pending['kind']=='clear' and tick.team['participants'][0]==0:
                    self.deployment_transaction.observe(tuple(tick.team['participants']))
                elif pending['kind']=='card' and pending.get('then'):
                    landed=self.deployment_transaction.observe_burst(tuple(tick.team['participants']),tick.team['states'])
                    self.note('deployment_burst_booked',landed=landed,
                              participants=list(tick.team['participants']),input_sent=False)
                elif (pending['kind']=='card' and tick.team['participants'][0]==pending['before']+1
                      and tick.team['states'][pending['card']-1] in ('selected','backup')):
                    self.deployment_transaction.observe(tuple(tick.team['participants']))
                elif (pending['kind']=='card' and pending.get('before')==0
                      and tuple(tick.team['participants'])==(pending['capacity']-1,pending['capacity'])
                      and tick.team['states'][pending['card']-1] not in ('selected','backup')):
                    # The page had not shown the saved team yet when the card was
                    # clicked; the whole board now says what the click really did.
                    self.deployment_transaction.reconcile_toggled_off(self.run_id,
                        tuple(tick.team['participants']),tick.team['states'],str(frame_file(tick.directory)))
                    self.note('deployment_click_took_a_card_off_a_loaded_team',card=pending['card'],
                              participants=list(tick.team['participants']),input_sent=False)
                elif pending['kind']=='card' and pending['card'] in tick.team.get('unavailable',[]):
                    self.deployment_transaction.reconcile_unavailable(self.run_id,tuple(tick.team['participants']),
                                                                     tick.team['unavailable'],availability)
                    self.note('deployment_unavailable_attempt_reconciled',card=pending['card'],proof=availability)
            tick.team.update(self.deployment_transaction.prepare(self.run_id,tick.team['order'],
                tuple(tick.team['participants']),tick.team.get('numbers'),tick.team.get('unavailable',[]),availability))
            if tick.team.get('order_uncertain'):
                retry=self._unread_deployment_retry(tick.state,tick.page,'deployment_order_digits_incomplete')
                if retry is not None:return retry
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'deployment_order_digits_incomplete_after_retries')
                return self._result(tick.page,None,False,stopped,done=True)
        except ValueError as error:
            text=str(error)
            if text=='Unverified deployment input remains pending':
                # The input went out and the page still looks like it did: what is
                # pending is the *verification*, not a decision. Ending the run here
                # costs everything after the deployment (`packaged-mirror-20261024-
                # 105501` stopped at 35 s on the first deployment it clicked), so the
                # loop waits a bounded number of reads for the page to answer and only
                # then names the pending input (D116).
                tick.waited=int(tick.state.get('deployment_pending_waits') or 0)+1
                tick.state['deployment_pending_waits']=tick.waited
                if tick.waited<=DEPLOYMENT_PENDING_WAITS:
                    self.note('deployment_input_awaiting_verification', page=tick.page,
                              waits=tick.waited, limit=DEPLOYMENT_PENDING_WAITS)
                    return self._result(tick.page,None,False,None,waiting=True,
                                        pause=self.settings.transition_interval)
                tick.state['deployment_pending_waits']=0
            stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,text)
            return self._result(tick.page,None,False,stopped,done=True)
        return None

    def _step_read_defeat(self, tick):
        """The dungeon team, a lost battle, and a skill question still open in the shop."""
        if tick.page == 'DUNGEON_TEAM':
            from ..team.team_vision import selected_saved_team
            # A click is intent; the fresh TEAMS header proves which slot is selected.
            tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
            tick.team = {'wanted': self.store.team_slot if self.store is not None
                    else tick.settings.team,
                    'selected': selected_saved_team(tick.texts,tick.record.get('size') or (1920,1080))}
        else:
            tick.state['team_slot_picked'] = None
        tick.defeat = None
        if tick.page == 'BATTLE_DEFEAT':
            # A wipe is the one page where the run's survival is decided. The row is
            # sent once, then its own Confirm; a retry is counted only when that Confirm
            # has landed, so --defeat-tries counts finished retries and a retry in
            # flight is never cut in half. Once the tries are spent nothing is sent at
            # all and the decision goes back to the player, unless --defeat-accept.
            spent = (not tick.state['defeat_row_sent']
                     and tick.state['defeat_attempts'] >= max(1, tick.settings.defeat_tries))
            tick.defeat = {'row_sent': tick.state['defeat_row_sent'], 'spent': spent,
                      'accept': bool(tick.settings.defeat_accept),
                      'accept_sent': bool(tick.state.get('defeat_accept_sent'))}
            if spent:
                self.note('window_defeat', page=tick.page, retries=tick.state['defeat_attempts'],
                          sent=bool(tick.settings.defeat_accept))
        else:
            tick.state['defeat_row_sent'] = False
            tick.state['defeat_accept_sent'] = False
        tick.shop = None
        tick.shop_gave_up = False
        tick.shop_tx=self.shop_transaction
        tick.notice_ack=None
        tick.skill_chooser=False
        tick.skill_question=None
        tick.pending_skill=(tick.shop_tx.data or {}).get('pending') if tick.shop_tx is not None else None
        if not tick.settings.observe_only and tick.pending_skill and tick.pending_skill['kind'] in ('skill_service','skill_replacement'):
            # The game left the shop before anything could be bought (an opened chooser, or
            # the chooser's Confirm whose question was never answered): nothing was spent.
            # The transaction decides from the frame's own page; elsewhere it answers None.
            try:
                retired=tick.shop_tx.retire_unanswered_skill_away(self.run_id,tick.pending_skill['visit'],frame_file(tick.directory))
            except (ValueError,OSError) as error:
                retired=None
                self.note('shop_skill_retire_refused',page=tick.page,error=str(error),input_sent=False)
            if retired is not None:
                self.note('shop_skill_retired_unspent',page=tick.page,sinner=tick.pending_skill['skill'].get('sinner'),
                          stage=tick.pending_skill.get('stage'),settled_on=retired['settled_on'],input_sent=False)
                tick.pending_skill=None
        if not tick.settings.observe_only and tick.pending_skill and tick.pending_skill['kind'] in ('skill_service','skill_replacement'):
            try:
                if tick.pending_skill['kind']=='skill_service':
                    outcome=tick.shop_tx.reconcile_skill_service(self.run_id,tick.pending_skill['visit'],frame_file(tick.directory))
                    tick.skill_chooser=outcome=='chooser'
                    self.note('shop_skill_service_observed',outcome=outcome,input_sent=False)
                else:
                    receipt=tick.shop_tx.reconcile_skill_replacement(self.run_id,tick.pending_skill['visit'],frame_file(tick.directory))
                    if receipt.get('question'):
                        # "Spend N Cost to replace this Skill?": the purchase is its Confirm.
                        tick.skill_question=receipt
                        self.note('shop_skill_question_observed',sinner=tick.pending_skill['skill'].get('sinner'),
                                  price=tick.pending_skill.get('price'),target=receipt['confirm_box'],input_sent=False)
                    elif receipt.get('unspent'):
                        self.note('shop_skill_confirm_spent_nothing',settled_on=receipt['settled_on'],input_sent=False)
                        if receipt['settled_on']=='chooser':
                            # The open intent is back; the next, independent chooser frame is
                            # read as its own and answered with Cancel.
                            return self._result(tick.page,None,False,None,waiting=True)
                    else:
                        self.note('shop_skill_receipt_verified',receipt=receipt,input_sent=False)
                        step_line(getattr(self,'journal',None),'商店技能替换已购买：%s 的 %d 阶技能换成 3 阶，花费 %d 金币，剩 %d。'%(
                            receipt['sinner'],receipt['from_tier'],receipt['price'],receipt['coins_after']))
            except (ValueError,OSError) as error:
                waits=tick.state.setdefault('shop_settle_waits',{})
                tick.key=tick.pending_skill['kind']+':'+str(tick.pending_skill['before'].get('png_sha256','unknown'))
                waits[tick.key]=waits.get(tick.key,0)+1
                self.note('shop_skill_receipt_unproven',page=tick.page,frame=tick.record.get('frame'),error=str(error),
                          attempt=waits[tick.key],input_sent=False)
                if waits[tick.key]<=tick.settings.transaction_waits:
                    return self._result(tick.page,None,False,None,waiting=True)
                return self._accept_shop_mismatch(tick.shop_tx,tick.page,tick.record,tick.directory,
                                                  'shop_skill_receipt_successor_not_proven',str(error))
        return None

    def _step_read_notice(self, tick):
        """A skill chooser or a notice over the page, and the map's own preparation."""
        if not tick.skill_chooser and tick.skill_question is None and not tick.resume_hold and not tick.settings.observe_only and tick.shop_tx is not None and tick.shop_tx.data and tick.shop_tx.data.get('pending') and tick.page not in ('SHOP','SHOP_PURCHASE'):
            pending=tick.shop_tx.data['pending']
            # A purchase's own ``E.G.O Gift GET!`` notice is the one successor a pending
            # purchase may be answered through, and it is answered exactly once: the
            # acknowledgement is written down before the click goes out, so a run that
            # restarts on the notice it already acknowledged stops instead of clicking the
            # same notice twice.  Anything else -- another pending kind, a purchase whose
            # notice was already acknowledged, an unread notice, observe-only -- keeps the
            # pending bytes untouched and stops the run where it stands.
            answerable=(tick.page=='GIFT_GET' and not tick.settings.observe_only
                        and pending.get('kind')=='purchase'
                        and pending.get('stage')=='confirm_intent'
                        and not pending.get('overlay_acknowledgement'))
            # A purchase intent's own click can land on a service modal instead of the
            # shop's question: the live window-20261012-210547 spent its surplus on the
            # shelf offer "Replace Don Qubote's Sil" and got the skill-replacement
            # chooser.  The shelf whose receipt has to be read is behind that modal, so
            # the modal is dismissed through its own close control (the next step's
            # UNKNOWN_DIALOG plan) and the page after it is where the intent is either
            # booked or dropped unspent.  Nothing else is allowed through: any other
            # successor still keeps the pending bytes untouched and stops the run.
            recoverable=(tick.page=='UNKNOWN_DIALOG' and not tick.settings.observe_only
                         and pending.get('kind')=='purchase'
                         and pending.get('stage')=='card_intent')
            if answerable:
                from ..shop.shop_transaction import ShopNoticeNameUnproven
                try:
                    tick.notice_ack=tick.shop_tx.preview_overlay_acknowledgement(
                        self.run_id,pending['visit'],frame_file(tick.directory))
                except ShopNoticeNameUnproven as error:
                    waits=tick.state.setdefault('shop_settle_waits',{})
                    tick.key='shop_notice_name:'+pending['before']['png_sha256']
                    waits[tick.key]=waits.get(tick.key,0)+1
                    self.note('shop_notice_name_wait',page=tick.page,frame=tick.record.get('frame'),item=pending['name'],
                              attempt=waits[tick.key],input_sent=False)
                    if waits[tick.key]<=tick.settings.transaction_waits:
                        return self._result(tick.page,None,False,None,waiting=True)
                    return self._accept_shop_mismatch(tick.shop_tx,tick.page,tick.record,tick.directory,
                                                      'shop_notice_name_unproven',str(error))
                except (ValueError,OSError) as error:
                    waits=tick.state.setdefault('shop_settle_waits',{})
                    tick.key='shop_notice:'+str(error)+':'+str(pending.get('before',{}).get('png_sha256'))
                    waits[tick.key]=waits.get(tick.key,0)+1
                    if waits[tick.key]<=MISMATCH_REREADS:
                        self.note('mismatch_reread',page=tick.page,reason=str(error),attempt=waits[tick.key],input_sent=False)
                        return self._result(tick.page,None,False,None,waiting=True)
                    return self._accept_shop_mismatch(tick.shop_tx,tick.page,tick.record,tick.directory,str(error),str(error))
            elif recoverable:
                self.note('shop_receipt_recovery_modal',page=tick.page,stage=pending.get('stage'),
                          reason='the_intent_click_opened_a_modal_and_the_shop_is_behind_it',
                          input_sent=False)
            else:
                self.note('shop_receipt_blocked',page=tick.page,frame=tick.record.get('frame'),
                          pending_kind=pending.get('kind'),pending_stage=pending.get('stage'),
                          scope=pending.get('scope'),visit=pending.get('visit'),
                          item=pending.get('name'),price=pending.get('price'),
                          expected_page='SHOP',input_sent=False)
                waits=tick.state.setdefault('shop_settle_waits',{})
                tick.key='shop_blocked:'+str(tick.page)+':'+str(pending.get('before',{}).get('png_sha256'))
                waits[tick.key]=waits.get(tick.key,0)+1
                if waits[tick.key]<=MISMATCH_REREADS:
                    self.note('mismatch_reread',page=tick.page,reason='shop_receipt_successor_not_proven',
                              attempt=waits[tick.key],input_sent=False)
                    return self._result(tick.page,None,False,None,waiting=True)
                return self._accept_shop_mismatch(tick.shop_tx,tick.page,tick.record,tick.directory,
                                                  'shop_receipt_successor_not_proven',None)
        if tick.page=='MAP':
            tick.state.pop('shop_leaves',None)
            if not tick.settings.observe_only and tick.shop_tx is not None and tick.shop_tx.data:
                tick.visit=tick.shop_tx.data['current_visit']
                if not tick.shop_tx.data['visits'][tick.visit].get('closed'):
                    tick.shop_tx.close_visit(self.run_id,tick.visit,frame_file(tick.directory))
        return None

    def _step_shop(self, tick):
        """The shop: open its record, read the shelf, choose what to buy."""
        tick.on_shelf = tick.page == 'SHOP'
        tick.names=wanted_gifts(tick.state['gift_plan'],tick.settings.gift_keyword,fallback=())
        tick.keywords=[]
        tick.gift_vocabulary=()
        tick.profile=None
        tick.gift_facts=tick.catalog=None
        if self.store is not None:
            self._step_shop_wishes(tick)
        try:
            if not tick.settings.observe_only:
                decided = self._step_shop_visit(tick)
                if decided is not None:
                    return decided
        except (ValueError,OSError) as error:
            # The player's rule (2026-12-10, again 2026-12-11): a shop reading that
            # does not fit never ends the run. The page is read twice more; then
            # whatever the shop left pending is booked unproven and this visit buys
            # nothing more -- the plan leaves (or cancels a question), which spends
            # nothing. Live 2026-12-11 01:49 stopped here on a Super Shop counter.
            # A record this run cannot own (no scope, another run's scope) is no
            # reading: no input is sent without the run's own shop record.
            if isinstance(error,OSError) or 'scope' in str(error):
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,str(error))
                return self._result(tick.page,None,False,stopped,done=True)
            waits=tick.state.setdefault('shop_settle_waits',{})
            tick.key='shop_refused:'+str(error)
            waits[tick.key]=waits.get(tick.key,0)+1
            if waits[tick.key]<=MISMATCH_REREADS:
                self.note('mismatch_reread',page=tick.page,reason=str(error),attempt=waits[tick.key],input_sent=False)
                return self._result(tick.page,None,False,None,waiting=True)
            waits.pop(tick.key,None)
            accepted=None
            if tick.shop_tx is not None and (tick.shop_tx.data or {}).get('pending'):
                try:
                    accepted=tick.shop_tx.accept_unproven(self.run_id,tick.shop_tx.data.get('current_visit'),
                                                     frame_file(tick.directory),str(error))
                except (ValueError,OSError,KeyError,TypeError) as unbooked:
                    accepted=dict(unbooked=str(unbooked))
            self.note('mismatch_accepted_and_continued',page=tick.page,reason=str(error),
                      accepted=accepted,leaving_the_shop=True,input_sent=False)
            tick.shop_gave_up=True
            tick.shop=unfit_shop(tick.record)
        if not tick.shop_gave_up and not tick.settings.observe_only and tick.shop_tx.gave_up(tick.visit):
            # The visit's own record says so, so a restart in this shop leaves too.
            tick.shop_gave_up=True
            tick.shop=unfit_shop(tick.record)
            self.note('shop_visit_buys_nothing_more',page=tick.page,visit=tick.visit,
                      unproven=tick.shop_tx.unproven_total(tick.visit),leaving_the_shop=True,input_sent=False)
        if not tick.shop_gave_up:
            self._step_shop_shelf(tick)
        return None

    def _step_shop_wishes(self, tick):
        """What this team wants from a shelf: its gifts, keywords and recipes."""
        from ..gifts.gift_plan import shop_wanted
        from ..gifts.gift_vision import GiftCatalog
        tick.profile=self._saved_team()
        if tick.profile is None:raise ValueError('Current saved shop team absent')
        tick.catalog=GiftCatalog(ROOT/'assets/resource/base')
        from ..gifts.gift_fusion import FILE as FUSION_FILE,load as load_fusion_recipes
        fusion_recipes=load_fusion_recipes(ROOT/'assets/resource/base'/FUSION_FILE)
        # The carry cap spends only on names it knows are gifts; the recipe table
        # names gifts the pinned catalogue does not.
        from ..gifts.gift_facts import load as load_gift_facts
        tick.gift_facts=load_gift_facts(ROOT/'assets/resource/base')
        # Gifts learned from three reads join the facts under their system and
        # tier (learned_gifts), so the shop sorts them like any other.
        from ..gifts import learned_gifts
        learned_gifts.add_to_facts(tick.gift_facts,learned_gifts.load(self.store.path.parent))
        tick.gift_vocabulary=(tuple(tick.catalog.entries)+tuple(fusion_recipes.names)
                         +tuple(row['name'] for row in tick.gift_facts.by_name.values()))
        from ..shop.shop_priority import load as load_shop_priorities
        tick.explicit_priorities=load_shop_priorities(ROOT/'assets/resource/base/shop-priorities.json',tick.catalog)
        # The player's own weights from the Mirror task settings (shop_weights).
        from ..shop import shop_weights
        economic=set(tick.explicit_priorities)   # every packaged preset is an economic gift
        players,unread=shop_weights.load(self.store.path.parent,tick.catalog)
        tick.explicit_priorities=shop_weights.overlay(tick.explicit_priorities,players)
        final=self._final_floor_shop(tick.state)
        if final:
            tick.explicit_priorities=shop_weights.demote_economy(
                tick.explicit_priorities,economic,
                weight=_gift_score_policy()['economy_final_floor'])
        said=(self.run_id,final,tuple(sorted(players.items())),len(unread))
        if said!=getattr(self,'_shop_weights_said',None):
            self._shop_weights_said=said
            self.note('shop_manual_weights_applied',weights=players,problems=unread,
                      final_floor_economy_demoted=sorted(economic) if final else [],
                      input_sent=False)
        tick.names=shop_wanted(tick.profile,tick.catalog,tick.explicit_priorities,fusion_recipes,tick.gift_facts)
        tick.keywords=sorted(tick.profile.keywords)
        # Most important first (keyword_order.priority): fusion looks under the
        # first one, and every keyword here is kept out of a keyword fusion.
        from ..gifts.keyword_order import priority as keyword_priority
        tick.state['shop_keywords']=list(keyword_priority(tick.profile))
        self.note('shop_saved_team_plan',team=tick.profile.slot,keywords=tick.keywords,
                  wanted=tick.names,blocked=sorted(tick.profile.block),input_sent=False,
                  manual_priorities=tick.explicit_priorities,manual_weights_are_learned=False)

    def _step_shop_visit(self, tick):
        """This visit's record: settle a purchase still open, then count refreshes and purchases."""
        if tick.shop_tx is None:
            raise ValueError('shop_transaction_scope_missing')
        tick.d=tick.shop_tx.data
        if tick.d and tick.d.get('pending') and tick.on_shelf:
            decided = self._step_shop_settle_open(tick)
            if decided is not None:
                return decided
        tick.d=tick.shop_tx.data
        if tick.on_shelf:
            tick.visit=(tick.d['current_visit'] if tick.d and not tick.d['visits'][tick.d['current_visit']].get('closed')
                   else str(len(tick.d['visits'])+1 if tick.d else 1))
            # A faint counter on the first look is read again; the same faint
            # value on two looks opens the visit (shop_transaction.faint_reading).
            from ..shop.shop_transaction import faint_reading
            entry_looks=tick.state.get('shop_entry_faint') or {}
            if entry_looks.get('visit')!=(self.run_id,tick.visit):
                entry_looks=tick.state['shop_entry_faint']=dict(visit=(self.run_id,tick.visit),looks=[])
            faint_looks=entry_looks['looks']
            try:
                tick.shop_tx.begin_visit(self.run_id,tick.visit,frame_file(tick.directory),
                    learning_context=dict(keywords=tick.keywords,wanted=sorted(tick.names),reserve_coins=tick.settings.shop_reserve_coins),
                    agreed_coins=faint_looks[-1] if len(faint_looks)>=2 and faint_looks[-1]==faint_looks[-2] else None)
            except ValueError as error:
                reading=faint_reading([Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])],
                                      tick.record.get('size') or (1920,1080))
                if str(error)!='Unique high-confidence shop currency not proven':
                    raise
                if len(faint_looks)>=MISMATCH_REREADS:
                    # The reading seen most often is tried once more; if it
                    # still does not open the visit, the catch below leaves
                    # the shop without its own re-reads (already spent here).
                    tick.seen=[value for value in faint_looks+[reading] if value is not None]
                    tick.state.setdefault('shop_settle_waits',{})['shop_refused:'+str(error)]=MISMATCH_REREADS
                    if not tick.seen:
                        raise
                    chosen=max(set(tick.seen),key=lambda value:(tick.seen.count(value),len(tick.seen)-tick.seen[::-1].index(value)))
                    tick.shop_tx.begin_visit(self.run_id,tick.visit,frame_file(tick.directory),
                        learning_context=dict(keywords=tick.keywords,wanted=sorted(tick.names),reserve_coins=tick.settings.shop_reserve_coins),
                        agreed_coins=chosen)
                    self.note('mismatch_resolved_by_majority',reason=str(error),reads=faint_looks+[reading],
                              chosen=chosen,input_sent=False)
                    tick.state['shop_settle_waits'].pop('shop_refused:'+str(error),None)
                else:
                    faint_looks.append(reading)
                    self.note('mismatch_reread',page=tick.page,reason=str(error),attempt=len(faint_looks),
                              read=reading,input_sent=False)
                    return self._result(tick.page,None,False,None,waiting=True)
            tick.state.pop('shop_entry_faint',None)
        else:
            if not tick.d or not tick.d.get('pending') or tick.d['pending']['kind']!='purchase' or tick.d['pending']['stage']!='card_intent':
                raise ValueError('shop_purchase_question_has_no_unsent_matching_intent')
            tick.visit=tick.d['current_visit']
        tick.state['shop_refreshes']=tick.shop_tx.refreshes_used(self.run_id,tick.visit)
        tick.state['shop_bought']=list(tick.shop_tx.data['bought'])
        # A card this visit opened and cancelled twice is left on the shelf.
        held=tick.shop_tx.held_back(tick.visit)
        if held!=tick.state.get('shop_held_back'):
            self.note('shop_offers_held_back_after_repeated_cancels',names=held,
                      visit=tick.visit,input_sent=False)
        tick.state['shop_held_back']=held
        return None

    def _step_shop_settle_open(self, tick):
        """An input of this visit is still open: did the shelf answer it?"""
        shop_reconcile=(tick.shop_tx.reconcile_purchase if tick.d['pending']['kind']=='purchase' else tick.shop_tx.reconcile_refresh)
        kind=tick.d['pending']['kind']
        try:
            reconciled=shop_reconcile(self.run_id,tick.d['current_visit'],frame_file(tick.directory))
        except (ValueError,OSError) as error:
            # A refresh's successor frame can be caught while the shelf is still
            # being redrawn.  The live window of 2026-10-14 (run
            # pi-20261014-193945, frame-0004) read two of the six slots and the
            # counter still showed the pre-refresh coins, so that one frame
            # proved neither the delta nor the changed shelf.  Wait for a
            # settled frame instead of stopping -- bounded, and only for a
            # refresh: the pending intent stays unclaimed through the wait, so
            # nothing is booked by waiting, and an unchanged page still stops.
            tick.key=f'{kind}:{tick.d["current_visit"]}'
            waits=tick.state.setdefault('shop_settle_waits',{})
            if kind=='purchase':
                # The player's rule (2026-12-10): a mismatch is read twice
                # more, then the purchase is closed as unproven and the run
                # goes on. Live pi-20261210-112638 stopped here on
                # "Exact shop purchase currency delta not proven".
                pkey='shop_purchase_delta:'+str(tick.d['pending'].get('before',{}).get('png_sha256'))
                waits[pkey]=waits.get(pkey,0)+1
                if waits[pkey]<=MISMATCH_REREADS:
                    self.note('mismatch_reread',page=tick.page,reason=str(error),
                              attempt=waits[pkey],input_sent=False)
                    return self._result(tick.page,None,False,None,waiting=True)
                return self._accept_shop_mismatch(tick.shop_tx,tick.page,tick.record,tick.directory,
                                                  'shop_purchase_delta_unproven',str(error))
            if kind!='refresh':
                raise
            if waits.get(tick.key,0)>=3:
                return self._accept_shop_mismatch(tick.shop_tx,tick.page,tick.record,tick.directory,
                                                  'shop_refresh_delta_unproven',str(error))
            waits[tick.key]=waits.get(tick.key,0)+1
            self.note('shop_refresh_settling',page=tick.page,kind=kind,
                      reason='the_refresh_successor_frame_is_mid_change',
                      error=str(error),attempt=waits[tick.key],input_sent=False)
            return self._result(tick.page,None,False,None,waiting=True)
        if not reconciled:
            tick.key='shop_currency:'+tick.d['pending']['before']['png_sha256']
            waits=tick.state.setdefault('shop_settle_waits',{})
            waits[tick.key]=waits.get(tick.key,0)+1
            self.note('shop_purchase_receipt_wait',page=tick.page,frame=tick.record.get('frame'),
                      item=tick.d['pending']['name'],attempt=waits[tick.key],input_sent=False)
            if waits[tick.key]<=tick.settings.transaction_waits:
                return self._result(tick.page,None,False,None,waiting=True)
            return self._accept_shop_mismatch(tick.shop_tx,tick.page,tick.record,tick.directory,
                                              'shop_purchase_balance_unreadable',None)
        self.note('shop_receipt_verified',kind=kind,input_sent=False)
        return None

    def _step_shop_shelf(self, tick):
        """Read the shelf and rank it."""
        learning=[]
        if (tick.on_shelf and tick.settings.shop_policy=='learned' and
                not tick.settings.observe_only and self.store is not None):
            learning=self._shop_review_samples(tick.visit,tick.names,tick.keywords)
        active = ((self.store.data or {}).get('active') or {}) if self.store else {}
        tick.visit_cap = carry_cap_for_visit(tick.settings.shop_carry_cap_coins, tick.settings.shop_reserve_coins,
                                        active=active, scope=self.run_id,
                                        observed_floor=tick.state['floor_now'])
        tick.shop = shop_state(tick.record, tick.names,
                          # A read-only window asks the shop record nothing but its data.
                          known_coins=(tick.shop_tx.held_coins() if tick.shop_tx is not None
                                       and not tick.settings.observe_only else ()),
                          bought=[entry['name'] for entry in tick.state['shop_bought']]
                                 +list(tick.state.get('shop_held_back') or ()),
                          refreshes_used=tick.state['shop_refreshes'],
                          refresh_limit=tick.settings.shop_refreshes,reserve_coins=tick.settings.shop_reserve_coins,
                          free_refresh_only=bool(tick.settings.shop_free_refresh_only),
                          policy=tick.settings.shop_policy,learning=learning,
                          blocked=sorted(tick.profile.block) if tick.profile else (),
                          carry_cap_coins=tick.visit_cap,
                          gift_names=tick.gift_vocabulary,
                          value_context=dict(floor=tick.state['floor_now'],keywords=tick.keywords))
        if tick.on_shelf and tick.shop and self.store is not None and tick.gift_facts is not None:
            try:
                self._learn_unknown_offers(tick.shop,tick.catalog,tick.gift_facts,tick.directory,tick.state)
            except Exception as error:  # learning is an extra: it never ends a run
                self.note('unknown_gift_learning_skipped', error=type(error).__name__,
                          detail=str(error)[:200], input_sent=False)
        if tick.on_shelf and not tick.settings.observe_only and tick.shop and tick.settings.shop_skill_mode!='off':
            from ..shop.shop_skill_policy import choose_skill_service
            from ..shop.shop_skill_vision import named_skill_services
            deployment=self.deployment_transaction.data if self.deployment_transaction else None
            current=tick.shop['buy'] or {}
            if current.get('why')!='gift_plan':
                attempted=tick.shop_tx.data['visits'][tick.visit].get('skill_service_attempts', ())
                service=choose_skill_service(named_skill_services(tick.record['ocr'],tick.record['size']),
                                             tick.shop['currency'],tick.settings.shop_reserve_coins,
                                             deployment,self.run_id,attempted,tick.profile.block if tick.profile else (),
                                             mode=tick.settings.shop_skill_mode)
                if service is not None:
                    tick.shop['buy']=service
        if tick.on_shelf and tick.settings.shop_skill_mode != 'off' and tick.record.get('frame_ref'):
            from ..evidence.native_image_archive import read_png
            from ..shop.shop_skill_vision import identity_skill_search
            if any(row['text'].strip().casefold() == 'id skill search' for row in tick.record['ocr']):
                try:
                    png = read_png(Path(tick.directory) / (tick.record['frame'] + '.png'))
                    if hashlib.sha256(png).hexdigest() == tick.record['image_sha256']:
                        pixels = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_COLOR)
                        search = identity_skill_search(tick.record['ocr'], pixels)
                        if search is not None:
                            self.note('shop_identity_skill_search_observed', frame=tick.record['frame'],
                                      image_sha256=tick.record['image_sha256'], **search, input_sent=False)
                except (OSError, ValueError, cv2.error):
                    pass  # The optional read cannot change the shop's plan.
        if tick.on_shelf and tick.shop:
            self._step_shop_judge(tick)
        self._step_shop_card(tick)

    def _step_shop_judge(self, tick):
        """Judge every offer on the shelf by the player's policy."""
        # A revive planned at this shop is booked from the shop's own counter: the
        # Heal Sinner service is paid for with the run's in-run currency, so the
        # step back onto the panel has to show it lower by exactly the price the
        # modal printed.  The receipt is consumed once, and a panel that does not
        # prove it is recorded instead of believed.
        receipt=tick.state.pop('revive_receipt',None)
        if receipt:
            before=receipt.get('coins_before'); cost=receipt.get('cost')
            after=tick.shop.get('currency')
            proof=dict(source='shop_currency_delta',
                       image_sha256=tick.record.get('image_sha256'))
            if (self.deployment_transaction is not None and isinstance(before,int)
                    and isinstance(after,int) and isinstance(cost,int)
                    and before-after==cost):
                self.deployment_transaction.book_revive(
                    receipt['card'],cost,before,after,proof=proof)
                self.note('shop_revive_booked',card=receipt['card'],cost=cost,
                          coins_before=before,coins_after=after,proof=proof,
                          reason='the_shop_s_own_counter_moved_by_the_price_the_modal_printed',
                          input_sent=False)
            else:
                self.note('shop_revive_receipt_not_proven',card=receipt.get('card'),
                          cost=cost,coins_before=before,coins_after=after,proof=proof,
                          reason='the_shop_s_counter_did_not_show_the_revive_price',
                          input_sent=False)
        # A key slot the deployment page's own proof could not field comes back
        # before the visit spends anything else: the operator's standing rule is
        # that a Sinner in the first seven slots of the saved order must be
        # revived, and the shop's Heal Sinner service is the only way back.  The
        # card list is the deployment transaction's own proof, never a guess at
        # a portrait, and the click box is the service's own two label tokens.
        from ..shop.shop_revive import heal_sinner,key_losses,saved_order,unavailable_sinners
        store_state=self.deployment_transaction.data if self.deployment_transaction is not None else None
        lost=key_losses(unavailable_sinners(store_state),saved_order(store_state))
        service=heal_sinner([Text(t['text'],tuple(t['box']),t['score']) for t in tick.record['ocr']],
                            tick.record.get('size')) if lost else None
        if service is not None:
            tick.shop['revive']={'box':list(service.box),'cost':service.cost,
                            'cost_box':list(service.cost_box) if service.cost_box else None,
                            'cards':lost}
            tick.state['revive_receipt']=dict(card=lost[0],cost=service.cost,
                                         coins_before=tick.shop.get('currency'))
            self.note('shop_revive_planned',cards=lost,cost=service.cost,
                      coins_before=tick.shop.get('currency'),
                      reason='a_key_saved_slot_is_dead_and_the_shop_sells_the_way_back',
                      input_sent=False)

    def _step_shop_card(self, tick):
        """Follow the opened card, and note what the shop offered."""
        self.note('shop_policy',mode=tick.settings.shop_policy,refresh_limit=tick.settings.shop_refreshes,
                  reserve_coins=tick.settings.shop_reserve_coins,
                  carry_cap_coins=tick.visit_cap,
                  decision=tick.shop.get('policy_trace'),input_sent=False)
        if tick.page=='SHOP' and tick.shop:
            chosen=tick.shop.get('buy') or {};offers=tick.shop.get('offers') or []
            from ..shop.shop_vision import wanted_offers,Offer
            # Reuse the exact matching/order function that chose the purchase.
            matches=wanted_offers([Offer(o['index'],o['name'],(),o['price'],None,tuple(o['click']) if o.get('click') else None) for o in offers],tick.names,
                [entry['name'] for entry in tick.state['shop_bought']])
            ranks={o.index:len(matches)-n for n,o in enumerate(matches)}
            rows=[]
            for offer in offers:
                price=offer['price'];eligible=offer['index'] in ranks
                affordable=price is not None and tick.shop['currency'] is not None and price<=tick.shop['currency']-tick.settings.shop_reserve_coins
                rows.append(dict(name=offer['name'],price=price,manual_weight=(tick.explicit_priorities if tick.profile else {}).get(offer['name'],0),
                    score=ranks.get(offer['index']),status='可购买' if eligible and affordable else '不在候选队列' if not eligible else '超过可用金币',
                    chosen=chosen.get('index')==offer['index']))
            self.note('shop_decision_ranking',ranking=rows,currency=tick.shop['currency'],reserve=tick.settings.shop_reserve_coins,
                refresh_limit=tick.settings.shop_refreshes,refreshes_used=tick.state['shop_refreshes'],
                carry_cap_coins=tick.visit_cap,reason=tick.shop['reason'],learning=tick.shop.get('policy_trace'),input_sent=False)
        if tick.page=='SHOP_PURCHASE' and tick.shop:
            from ..shop.shop_vision import (matching_purchase_question, native_purchase_dialog,
                                      purchase_dialog_answer)
            tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record['ocr']]
            pending=tick.shop_tx.data.get('pending') if tick.shop_tx is not None else None
            # The gate below decides whether this frame can answer the dialog at
            # all, and its three conditions live in two different objects (the
            # ledger's pending record and this frame's OCR). Write which one was
            # missing, so a cancelled purchase says why instead of looking like a
            # shop that refused to buy (D418).
            self.note('shop_pending_at_dialog',
                      present=pending is not None,
                      keys=sorted(pending) if isinstance(pending, dict) else None,
                      has_name=bool(pending and pending.get('name')),
                      has_price=bool(pending and pending.get('price')),
                      visit=tick.shop_tx.data.get('current_visit') if tick.shop_tx is not None else None)
            if pending and pending.get('name') and pending.get('price'):
                answer=purchase_dialog_answer(tick.texts,pending['name'],pending['price'],tick.record['size'],
                                              coins=pending.get('coins'))
                if answer is None:
                    tick.shop['confirm']=matching_purchase_question(tick.texts,pending['name'],pending['price'],tick.record['size'],coins=pending.get('coins'))
                    if tick.shop['confirm'] is None:
                        # The generic "Purchase E.G.O Gifts?" question prints no item
                        # name and no price, so a matcher that looks for both finds
                        # nothing and the loop cancels a purchase it had reserved
                        # (-185214: ten rounds of buy -> this dialog -> cancel). The
                        # dialog's own Purchase control is still the answer (D419).
                        dialog=native_purchase_dialog(tick.texts,tick.record['size'])
                        if dialog and dialog.get('purchase') is not None:
                            tick.shop['confirm']=dialog['purchase']
                            self.note('shop_generic_dialog_confirm',
                                      text=getattr(dialog['purchase'],'text',None),
                                      box=list(getattr(dialog['purchase'],'box',()) or ()))
                elif answer[0]=='purchase':
                    tick.shop['confirm']=answer[1]
                else:
                    # The modal's own Cancel answers a question this project did not
                    # reserve, so the shelf is re-read on the next frame instead of
                    # the run ending over one unreadable band or a drifted counter.
                    tick.shop['cancel']=answer[1]
                    tick.shop['cancel_reason']='the_dialog_does_not_name_the_reserved_gift_at_its_price'
            else:
                # A question nobody reserved (the operator's own click, or a run that
                # died mid-dialog): nothing may authorize a purchase this project did
                # not plan, so the modal's own Cancel is the only input offered here.
                dialog=native_purchase_dialog(tick.texts,tick.record['size'])
                if dialog is not None:
                    tick.shop['cancel']=list(dialog['cancel'].box)
                    tick.shop['cancel_reason']='a_purchase_question_this_run_never_reserved'
        self.note('shop_offers', currency=tick.shop['currency'] if tick.shop else None,
                  reason=tick.shop['reason'] if tick.shop else 'shop_page_not_read',
                  buy=tick.shop['buy'] if tick.shop else None,
                  refresh=tick.shop['refresh'] if tick.shop else None,
                  confirm=tick.shop['confirm'] if tick.shop else None,
                  offers=tick.shop['offers'] if tick.shop else [])

    def _step_gifts(self, tick):
        """A reward card, a floor gift, or a gift already taken."""
        tick.reward = reward_state(tick.record) if tick.page == 'REWARD_CARD' else None
        if tick.reward is not None:
            clicked = (tick.state.get('clicks') or {}).get(tick.page) or {}
            tick.reward['last_click'] = dict(reason=clicked.get('reason'), page=tick.page if clicked else None,
                                        left=bool(clicked.get('left')),
                                        back_for=(round(time.monotonic() - clicked['returned_at'], 1)
                                                  if clicked.get('returned_at') else None))
        tick.gift, tick.cards = None, None
        tick.floor_offers=None
        if tick.page == 'GIFT_PICK':
            decided = self._step_floor_gift(tick)
            if decided is not None:
                return decided
        else:
            tick.state['gift_picks'] = 0
            tick.state.pop('gift_clears', None)
        decided = self._step_floor_receipt(tick)
        if decided is not None:
            return decided
        return None

    def _step_floor_gift(self, tick):
        """The floor gift page: read its cards and rank them for this team."""
        tick.gift = gift_state(tick.record, image=latest_frame(tick.directory)[0],
                          select_box=self.controls.get('gift_pick.select_button'),
                          picks=tick.state['gift_picks'])
        tick.cards = gift_cards([Text(item['text'], tuple(item['box']), item['score'])
                            for item in tick.record.get('ocr') or []],
                           tick.record.get('size') or (1920, 1080))
        from ..gifts import floor_gifts
        try:
            decided = self._step_rank_floor_gifts(tick)
            if decided is not None:
                return decided
        except (ValueError,FileNotFoundError) as error:
            from ..gifts.floor_gift_transaction import UNATTRIBUTED_PICK
            picked=None
            if str(error)==UNATTRIBUTED_PICK and tick.floor_offers:
                # Live pi-20261210-204830 21:42: a stray press selected a card this
                # run never ranked, and every later run met that page and stopped.
                # When the outlines name exactly the picks the counter shows, the
                # first one is pressed again to clear it (at most twice per page);
                # the next read must show the counter lower before anything else.
                picked=floor_gifts.picked_by_outline(_gift_picture(tick.directory,self.observer),tick.floor_offers)
                if (picked is None or len(picked)!=int(tick.gift.get('chosen') or 0)
                        or int(tick.state.get('gift_clears',0))>=2):
                    picked=None
            if not picked:
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,str(error))
                return self._result(tick.page,None,False,stopped,done=True)
            tick.state['gift_clears']=int(tick.state.get('gift_clears',0))+1
            tick.gift['clear']=list(picked[0].box)
            self.note('floor_gift_unattributed_pick_cleared',title=picked[0].title,
                      picked=[o.title for o in picked],chosen=tick.gift.get('chosen'),
                      attempt=tick.state['gift_clears'],input_sent=False)
        return None

    def _step_rank_floor_gifts(self, tick):
        """Rank the cards against the saved team, and settle a pick still open."""
        from ..gifts import floor_gifts
        decided = self._step_open_floor_record(tick)
        if decided is not None:
            return decided
        pending=(self.floor_gift_transaction.data or {}).get('pending')
        if pending and pending.get('kind')=='pick':
            self._step_settle_floor_pick(tick)
        elif pending and pending.get('kind')=='refuse_owned':
            outlived=self.floor_gift_transaction.reconcile_outlived_refusal(
                self.run_id,tick.floor_offers,frame_file(tick.directory))
            if outlived:
                self.note('floor_gift_pending_refusal_outlived',input_sent=False,**outlived)
        elif pending and pending.get('kind')=='commit':
            # A commit the old attempt clicked and never judged cannot be replayed,
            # and keeping it refused every later run (measured 2026-10-25:
            # floor_gift_previous_transaction_unresolved on a fresh page).  Retire
            # the record -- no input, evidence kept in history -- and let the
            # normal path prepare this page (D293).
            retired=self.floor_gift_transaction.retire_stale_commit(self.run_id)
            if retired:
                self.note('floor_gift_stale_commit_retired',input_sent=False,**retired)
            elif (self.floor_gift_transaction.data or {}).get('offer')!=self.floor_gift_transaction.signature(tick.floor_offers):
                # This run's own commit whose last notice never came, met on a
                # different shelf: that notice cannot come any more. Live
                # 2026-12-11 00:53: the floor-1 gift owed since a stopped list
                # refused the floor-3 shelf. It is booked unproven and closed.
                booked=self.floor_gift_transaction.accept_unproven_receipt(
                    tick.page,None,frame_file(tick.directory),'a_new_floor_gift_shelf_replaced_it')
                self.note('mismatch_accepted_and_continued',reason='floor_gift_previous_transaction_unresolved',
                          reads=[],chosen=None,booked=booked,input_sent=False)
        elif pending and pending.get('kind')=='receipt':
            # The notice that pick produced was never booked before the attempt that
            # made it ended. A fresh floor gift page proves that receipt's successor
            # the same way the settling path would, and the retained notice frame is
            # re-read by hash, so nothing is assumed and no input is replayed
            # (dist/MaaLimbus/evidence/runtime/pi-20261015-172554 stopped with
            # floor_gift_previous_transaction_unresolved on exactly this page).
            self._resolve_floor_receipt(self.floor_gift_transaction,'GIFT_PICK','',
                                        tick.directory,tick.record)
        tick.d=self.floor_gift_transaction.prepare(self.run_id,tick.floor_offers,tick.gift,frame_file(tick.directory))
        tick.profile=self._saved_team()
        if tick.profile is None:raise ValueError('floor_gift_saved_team_missing')
        from ..gifts.gift_facts import GiftFacts
        from ..gifts.gift_fusion import FILE as FUSION_FILE,load as load_fusion_recipes
        # A gift a wanted recipe still needs counts for more (the player's rule,
        # 2026-11-29); what the run owns is what its gift ledger booked.
        from ..gifts import learned_gifts
        floor_facts=GiftFacts(ROOT/'assets/resource/base')
        learned_gifts.add_to_facts(floor_facts,learned_gifts.load(self.store.path.parent))
        ranking=floor_gifts.rank(tick.floor_offers,tick.profile,tick.d['selected'],
                                 floor_facts,
                                 recipes=load_fusion_recipes(ROOT/'assets/resource/base'/FUSION_FILE),
                                 owned=[o.canonical for o in tick.floor_offers if o.owned])
        for offer in tick.floor_offers:
            if offer.unpriced:
                from ..screen.unknown_exploration import queue_trial
                proposal=queue_trial(frame_file(tick.directory),offer,self.run_id,
                    self.store.path.parent.parent/'build/learning-review')
                self.note('unclassified_trial_review_queued',**proposal,title=offer.title,input_sent=False)
        if not ranking and tick.gift['chosen']<tick.gift['required']:
            ranking=floor_gifts.exploration_rank(tick.floor_offers,tick.profile,tick.d['selected'])
            self.note('floor_gift_bounded_exploration_ranking',ranking=ranking,
                reason='player_authorized_unknown_game_choices',learned_applied=False)
        tick.gift['ranking']=ranking
        owned_single=(len(tick.floor_offers)==1 and tick.floor_offers[0].owned
            and tick.floor_offers[0].selection_source=='single_free_select_button'
            and tick.gift['chosen']==0 and not tick.d['selected'])
        if owned_single:
            from ..screen.vision import find
            refuse=find(tick.texts,r'^Refuse Gift$',(.68,.77,.80,.84),tick.record['size'],.9)
            if len(refuse)!=1:raise ValueError('owned_gift_refuse_control_missing')
            tick.gift.update(refuse_owned=True,refuse_target=list(refuse[0].box))
        elif tick.gift['chosen']<tick.gift['required']:
            if not ranking:
                unpriced=[o.title for o in tick.floor_offers if o.unpriced]
                raise ValueError('floor_gift_unpriced_choices_insufficient'
                                 if unpriced else 'floor_gift_no_allowed_offer')
            selected=next(o for o in tick.floor_offers if o.title==ranking[0]['title'])
            tick.gift.update(target=list(selected.box),title=selected.title)
        self.note('floor_gift_ranking',team=tick.profile.slot,ranking=ranking,
                  unpriced=[dict(title=o.title,printed=o.unpriced)
                            for o in tick.floor_offers if o.unpriced],
                  selected=tick.d['selected'],selection_source=tick.floor_offers[0].selection_source,
                  proof=str(frame_file(tick.directory)))
        return None

    def _step_open_floor_record(self, tick):
        """Open the floor gift record and read the cards."""
        from ..gifts.gift_vision import GiftCatalog
        from ..gifts import floor_gifts
        if self.floor_gift_transaction is None:
            raise ValueError('floor_gift_transaction_missing')
        if self.floor_gift_catalog is None:
            self.floor_gift_catalog=GiftCatalog(ROOT/'assets/resource/base')
        tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
        def _observe_gifts(texts, size, record):
            """The gift layout, with one fresh read when the picture is missing.

                    The reader needs pixels for the outline, and a run directory can hold
                    a frame record without its picture.  One bounded re-read asks the
                    pipeline for a frame again instead of stopping a healthy run on a
                    wiring gap (D133); the second miss is refused by name.
                    """
            picture = _gift_picture(tick.directory, self.observer)
            try:
                return floor_gifts.observe(texts, size, self.floor_gift_catalog,
                                           image=picture,
                                           select_box=self.controls.get('gift_pick.select_button'))
            except ValueError as error:
                if 'picture_missing' not in str(error):
                    raise
                again = self._observe(phase='gift_picture')
                self.note('gift_picture_reread', page=again.get('scene'),
                          frame=again.get('frame'))
                retry_texts = [Text(t['text'], tuple(t['box']), t['score'])
                               for t in again.get('ocr', [])]
                return floor_gifts.observe(retry_texts, again.get('size') or size,
                                           self.floor_gift_catalog,
                                           image=_gift_picture(tick.directory, self.observer),
                                           select_box=self.controls.get('gift_pick.select_button'))
        try:
            tick.floor_offers,tick.gift=_observe_gifts(tick.texts, tick.record.get('size') or (1920,1080), tick.record)
        except ValueError as error:
            # What the page could not prove is looked at again before it is refused
            # by name: the cards, the counter and Select each arrive on their own
            # while the page fades in (pi-20261210-061439 frame-0357, then -0358).
            # A page that has moved on by then is simply the next step's page.
            again=self._reread_or_none(tick.page,str(error))
            if again is not None:
                return again
            raise
        # A record left by a run that ended without completing is not this run's
        # debt: prepare would refuse every new attempt with it (measured
        # 2026-10-25, `floor_gift_previous_transaction_unresolved` on a fresh
        # GIFT_PICK page).  Retire it -- no input, evidence kept -- and continue (D295).
        leased=self.floor_gift_transaction.retire_stale_run(
            self.run_id,self.floor_gift_transaction.signature(tick.floor_offers))
        if leased:
            self.note('floor_gift_stale_record_retired',input_sent=False,**leased)
        return None

    def _step_settle_floor_pick(self, tick):
        """The last pick is still open: does this page prove it?"""
        self.floor_gift_transaction.recover_pick(self.run_id,tick.floor_offers,tick.gift,
            frame_file(tick.directory),self.floor_gift_catalog)
        self.note('floor_gift_pending_pick_reconciled',input_sent=False,
                  successor=str(frame_file(tick.directory)),count=tick.gift)

    def _step_floor_receipt(self, tick):
        """The gift page after a pick: is this the gift that was taken?"""
        tick.floor_receipt=None
        tick.receipt_booked=False
        floor_tx=self.floor_gift_transaction
        if floor_tx is not None and floor_tx.data and floor_tx.data['scope']==self.run_id and floor_tx.data['commit_sent'] and not floor_tx.data['completed']:
            from ..gifts import initial_gifts
            tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
            tick.floor_receipt=initial_gifts.receipt_name(tick.texts,tick.record.get('size') or (1920,1080))
            tick.d=floor_tx.data
            remaining=[n for n in tick.d['selected'] if n not in [r['title'] for r in tick.d['receipts']]]
            def _attributed(data):
                pending=data.get('pending') or {}
                printed=pending.get('granted')
                left=[n for n in data['selected'] if n not in [r['title'] for r in data['receipts']]]
                return (pending.get('kind')=='commit' and bool(tick.floor_receipt)
                        and (any(initial_gifts.same_name(tick.floor_receipt,n) for n in left)
                             or bool(printed and initial_gifts.same_name(tick.floor_receipt,printed))))
            # A notice page whose own name plate answers no pick still proves the press:
            # live run pi-20261014-072228 printed 'Dark Vestige' for a selection the run
            # really made. The receipt stage labels that name; reading it as an
            # unattributable page here is what stopped the run.
            notice=_attributed(tick.d) or (tick.page=='GIFT_GET'
                                      and floor_tx.notice_matches_a_pick(tick.floor_receipt))
            if tick.page!='GIFT_GET' or not notice:
                # An outstanding receipt whose own confirm already landed is resolved from
                # the retained pair: the notice the run booked, its hash-checked frame, and
                # this fresh successor. It books what the page printed instead of stopping.
                # The successor is any page the settling rule itself honours, not only
                # another notice: a cleared notice usually lands on the encounter reward
                # page, and demanding a notice there stranded the receipt on every later
                # step. A notice successor still has to attribute the next commit, because
                # that page is the one the run goes on to click.
                booked=(tick.page in RECEIPT_SUCCESSOR_PAGES
                        and (tick.d.get('pending') or {}).get('kind')=='receipt'
                        and self._resolve_floor_receipt(floor_tx,tick.page,tick.floor_receipt,tick.directory,tick.record)
                        and (_attributed(floor_tx.data) if tick.page=='GIFT_GET'
                             else bool(floor_tx.data['completed'])))
                if not booked and receipt_owed(tick.d):
                    # D150: a receipt can only be printed by a page that prints one
                    # (`E.G.O Gift GET!`).  Measured 2026-10-24
                    # (`packaged-mirror-20261024-174857`): the debt was raised on a
                    # BATTLE_HUD page in the middle of a fight, where no notice can
                    # ever appear, and the run stopped with 9 clicks sent and the
                    # battle still going.  So the debt waits for a printing page
                    # instead of ending the run -- the page budget and the run
                    # deadline still bound how long it may wait.
                    if not page_vocabulary.prints_a_gift_receipt(tick.page):
                        self.note('floor_receipt_awaits_a_printing_page',page=tick.page,
                                  reason='a_receipt_can_only_be_printed_by_the_gift_get_page')
                    else:
                        stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'floor_gift_receipt_unknown_repeated_or_pending')
                        return self._result(tick.page,None,False,stopped,done=True)
                tick.receipt_booked=True
        return None

    def _step_bind(self, tick):
        """Bind the controls only this page has, each to a box read from this frame."""
        decided = self._step_bind_common(tick)
        if decided is not None:
            return decided
        decided = self._step_bind_dialogs(tick)
        if decided is not None:
            return decided
        self._step_bind_healing(tick)
        return None

    def _step_bind_common(self, tick):
        """The library, fusion, resume, tutorial, event and team controls."""
        tick.plan_controls=dict(self.controls)
        _tip_box = self._battle_tip_control(tick.page, tick.state)
        if _tip_box is not None:
            tick.plan_controls['battle_tip.dismiss_point'] = _tip_box
        if tick.page=='TEAM_LIBRARY':
            # The Sinners page keeps the main screen's bar. Its "Drive" tab is bound from
            # this frame, and only with the rest of the bar read beside it: a dungeon's
            # team page mistaken for the library (it has happened, see map_vision) has no
            # such bar and stays a page with nothing to press.
            from ..daily import daily_pages
            _bar=daily_pages.drive_tab([Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])],
                                       tuple(tick.record.get('size') or (1920,1080)))
            if _bar is not None:tick.plan_controls['team_library.drive_tab']=[int(value) for value in _bar]
        # Shop fusion: which page this is and what may be pressed on it is decided in
        # fusion_vision, so this chain gains no page comparison of its own.
        from ..gifts.fusion_vision import bind as bind_fusion
        _fusion_box,_fusion_note=bind_fusion(
            tick.page,tick.record,tick.shop,tick.state.setdefault('fusion',{}),
            visit=(tick.shop_tx.data or {}).get('current_visit') if tick.shop_tx is not None else None,
            systems=tick.state.get('shop_keywords') or (),
            enabled=tick.settings.shop_fusion in ('recipes','keyword') and not tick.settings.observe_only,
            keyword_fusion=tick.settings.shop_fusion=='keyword',
            # What is fodder is a score under the cut line (gift_score); the final
            # floor only changes what an economic gift weighs (player, 2026-12-10).
            final_floor=self._final_floor_shop(tick.state),
            score_policy=_gift_score_policy(),
            load_image=lambda:cv2.imread(str(frame_file(tick.directory).with_suffix('.png'))))
        if _fusion_note is not None:
            self.note('shop_fusion',input_sent=False,**_fusion_note)
        if _fusion_box is not None:
            tick.plan_controls['fusion.next']=list(_fusion_box)
        if _fusion_note is not None and _fusion_note.get('scroll'):
            tick.plan_controls['fusion.scroll_from'],tick.plan_controls['fusion.scroll_to']=(
                list(box) for box in _fusion_note['scroll'])
        # Rejected targets can be a reader defect, not a suspended run. Resume is
        # one bounded hypothesis; HOME and a fresh Resume dialog do not prove it.
        if map_dispatch.resume_return_has_untried_path(tick.state,tick.record,tick.candidates):
            self.note('map_resume_return_offers_untried_path',frame=tick.record.get('frame'),input_sent=False)
        if tick.page=='MAP' and map_escape_wanted(tick.state):
            decided = self._step_bind_map_escape(tick)
            if decided is not None:
                return decided
        if tick.page=='TUTORIAL' and tick.record.get('overlay_dismissal',{}):
            closer=tick.record['overlay_dismissal']
            if closer.get('kind')=='tutorial_book':
                tick.plan_controls['tutorial.book_close']=closer['box']
        if tick.event_result_page:
            from .event_vision import factory_result_panel, result_skip
            size=tick.record.get('size') or (1920,1080)
            box=factory_result_panel(tick.record.get('ocr'),size)
            if box:tick.plan_controls['factory_result.result_panel']=list(box)
            tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
            skip=result_skip(tick.texts,size,self.locale_dictionary())
            if skip:tick.plan_controls['event_result.skip_button']=list(skip.box)
        if tick.page=='DEPLOYMENT_RESET':
            from ..screen.vision import deployment_reset_confirm
            tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
            box=deployment_reset_confirm(tick.texts,tick.record.get('size') or (1920,1080))
            if box:tick.plan_controls['deployment_reset.confirm']=list(box)
        if tick.page=='PRE_BATTLE_TEAM':
            self._step_bind_team(tick)
        return None

    def _step_bind_map_escape(self, tick):
        """The map offers nothing: go back through the pause menu."""
        # Every node ahead refused: the battle the party stands on may still be owed.
        # Its node is pressed once before the panel, or before the stop when the
        # panel came first (see `run_wiring.escape_own_node`).
        _own_node_first=None
        if not tick.settings.observe_only and not tick.stop_requested:
            from .run_wiring import escape_own_node
            _own_node_first=escape_own_node(tick.state,tick.record.get('map_party'),tick._side_hint)
        if _own_node_first is not None:
            self.note('map_own_node_offered',box=_own_node_first,party=list(tick.record['map_party']),
                      after='the_refusal_streak_asked_for_the_progress_panel',
                      resumed=bool(tick.state.get('map_resume_attempted')),input_sent=False)
            tick.candidates=[_own_node_first]
        else:
            if not tick.settings.observe_only and not tick.stop_requested:
                probe = self._explore_unknown(tick.record,tick.frame,tick.candidates)
                if probe is not None:
                    return probe
            if tick.state.get('map_resume_attempted'):
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,
                    'map_resume_did_not_restore_navigation')
                return self._result(tick.page,None,False,stopped,done=True)
            # Nine refusals before `entry -> Enter -> Dungeon Progress -> Resume` and one
            # click after it (see `window.plan_map`): a map that is read but refuses every
            # node may be a run that was never resumed, and the resume lives behind the map's
            # own progress control at the top right of the page.  The ladder answers the
            # first two refusals (D91): see `MAP_ESCAPE_REFUSALS`.
            tick.plan_controls['map.progress_button']=list(frame_coordinates(MAP_PROGRESS_CONTROL,tick.record['size']))
            # Carry the intent across the page change: the streak is reset when the
            # progress panel takes over, so the panel below cannot read it.  Live run
            # `packaged-mirror-20261023-053843` opened the panel four times and then
            # fell into `window_recovery`, because by then the streak was 0.
            tick.state['resume_requested']=True
        return None

    def _step_bind_team(self, tick):
        """The team page's own buttons."""
        from ..mirror_map.map_vision import pre_battle_team_page
        tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
        current_team=pre_battle_team_page(tick.texts,tick.record.get('size') or (1920,1080))
        if current_team is not None:
            # Clear Selection is a page identity anchor, not a static control.
            # Bind its fresh, paired caption before asking the planner to reset.
            tick.plan_controls['pre_battle.clear_selection']=list(current_team.clear_selection.box)
        # The saved deployment is only really on the screen when an independent
        # teacher reads all twelve slots that way, and that reading is journaled
        # per distinct frame. It never sends input and never certifies itself:
        # a slot whose card was not measured there, or whose caption did not
        # resolve, is reported as a gap rather than counted as a match.
        tick.sha=tick.record.get('image_sha256')
        if tick.sha and tick.sha!=tick.state.get('identity_sha'):
            saved_order=(tick.team or {}).get('order') or ()
            badges=(tick.team or {}).get('numbers') or ()
            evidence=pre_battle_identity_evidence(tick.directory,tick.record,saved_order,badges)
            if evidence is not None:
                tick.state['identity_sha']=tick.sha
                tick.state['identity_evidence']=evidence
                self.note('pre_battle_identity_report',**evidence)

    def _step_bind_dialogs(self, tick):
        """The progress page, the resume question and dialogs without a name."""
        if tick.page=='DUNGEON_PROGRESS':
            # The panel prints Progress / Forfeit / Continue / To Window / Config. Its
            # planner only ever presses Continue, but nothing bound that anchor, so a
            # resumed-in-progress run stopped here (`packaged-mirror-20261022-084358`:
            # the resume plan opened the panel, then `continue_button_not_anchored`).
            # Bind the row the panel actually draws, and never Forfeit.
            for row in (tick.record.get('ocr') or []):
                text=str(row.get('text') or '').strip().lower()
                if text=='continue':
                    tick.plan_controls['dungeon_progress.continue_button']=[int(v) for v in row['box']]
                elif text=='resume':
                    # The entry's own progress dialog offers Resume / Halt Exploration /
                    # Cancel; that Resume is the control that re-enters a suspended
                    # exploration (a paused panel's Continue only closes the panel and
                    # hands back the same map that refuses every node click).
                    tick.plan_controls['dungeon_progress.resume_button']=[int(v) for v in row['box']]
                elif text.endswith('window'):
                    # "To Window" / "Window": the pause panel's way back to the entry,
                    # where the run can actually be resumed.
                    tick.plan_controls['dungeon_progress.window_button']=[int(v) for v in row['box']]
            # One refused click is evidence enough: live, a run that opened with
            # `a_run_is_still_in_progress` refused twice and then wedged, never
            # reaching three.  The resume chain is reversible, so paying it once
            # early costs less than a run that never gets there.
            active_run=(self.store.data.get('active') or {}) if self.store is not None else {}
            if map_dispatch.resume_navigation_requested(tick.state,active_run,self.run_id):
                tick.state['resume_requested']=True
                tick.plan_controls['dungeon_progress.resume_via_entry']=True
        if tick.page=='RESUME_DIALOG':
            # The entry asks whether to rejoin the run that is still in progress.
            # The panel's own words are `Resume` [902,579,114,34] (live
            # `evidence/runtime/packaged-mirror-20261023-054332/frame-0027.json`,
            # 41 OCR rows), and the chain reaches this page only after it has
            # already left for the entry on purpose, so the answer is `Resume`.
            for row in (tick.record.get('ocr') or []):
                text=str(row.get('text') or '').strip().lower()
                if text=='resume' or text.endswith(' resume') or text.startswith('resume '):
                    tick.plan_controls['resume.resume_button']=[int(v) for v in row['box']]
                    break
        if tick.page=='UNKNOWN_DIALOG':
            decided = self._step_bind_unknown_dialog(tick)
            if decided is not None:
                return decided
        return None

    def _step_bind_unknown_dialog(self, tick):
        """A dialog nobody named: press only a button that is safe on every dialog."""
        # A modal that named no page is dismissed through its own close control,
        # bound from this frame: the modal is drawn wherever the page under it puts
        # it, and its other control (Confirm) spends a resource the run never chose.
        from ..screen.vision import dialog_dismissal, pause_exploration_confirm
        tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
        size=tick.record.get('size') or (1920,1080)
        from ..shop.shop_skill_vision import read_replacement_modal
        try:
            replacement=read_replacement_modal(tick.texts,size)
        except ValueError:
            replacement=None  # The chooser has only been measured at its proportional aspect ratio.
        if tick.skill_question is not None:
            # Only the question's own Confirm; never the generic dismissal (its Cancel).
            tick.plan_controls['shop.skill_question_confirm']=list(tick.skill_question['confirm_box'])
            replacement=None
        elif tick.skill_chooser and replacement is None:
            stopped = self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'shop_skill_chooser_controls_not_proven')
            return self._result(tick.page,None,False,stopped,done=True)
        if tick.skill_question is not None:
            box=None
        elif replacement is not None:
            from ..shop.shop_skill_policy import SKILL_MODES, eligible, propose_replacement
            from ..team.pre_battle_identity import submitted_identity
            deployment=self.deployment_transaction.data if self.deployment_transaction else None
            identity=submitted_identity(deployment,self.run_id,replacement.sinner)
            previews={}
            for mode in SKILL_MODES:
                choice=propose_replacement(replacement,mode,tick.settings.shop_reserve_coins)
                previews[mode]=None if choice is None else dict(
                    from_tier=choice.quote.from_tier,price=choice.quote.price,
                    counts_after=choice.counts_after,coins_after=choice.coins_after)
            self.note('shop_skill_choices_observed',frame=tick.record.get('frame'),
                      sinner=replacement.sinner,counts=replacement.counts,
                      coins=replacement.balance,reserve_coins=tick.settings.shop_reserve_coins,
                      active_mode=tick.settings.shop_skill_mode,
                      quotes=[dict(from_tier=q.from_tier,to_tier=q.to_tier,price=q.price,
                                   tiers_verified=q.tiers_verified) for q in replacement.quotes],
                      previews=previews,deployment_identity=identity,input_authorized=False)
            if (tick.skill_chooser and not tick.pending_skill.get('selection') and identity
                    and eligible(tick.settings.shop_skill_mode,identity['role'])
                    and tick.pending_skill['skill']['mode']==tick.settings.shop_skill_mode
                    and tick.pending_skill['skill']['reserve_coins']==tick.settings.shop_reserve_coins):
                choice=propose_replacement(replacement,tick.settings.shop_skill_mode,tick.settings.shop_reserve_coins)
                if choice:
                    tick.plan_controls['shop.skill_choice']=list(choice.quote.select_box)
            if (tick.skill_chooser and tick.pending_skill.get('selection') and not tick.pending_skill.get('cancel')
                    and not tick.pending_skill.get('confirm_unspent') and identity
                    and eligible(tick.settings.shop_skill_mode,identity['role'])
                    and tick.pending_skill['skill']['mode']==tick.settings.shop_skill_mode
                    and tick.pending_skill['skill']['reserve_coins']==tick.settings.shop_reserve_coins):
                # The card chosen on the step before is still the plan, on a chooser
                # that proved it unchanged: Confirm buys it. Never twice; a Confirm
                # that changed nothing is followed by Cancel.
                tick.plan_controls['shop.skill_confirm']=list(replacement.confirm_box)
            box=None if 'shop.skill_confirm' in tick.plan_controls else replacement.cancel_box
        else:
            box=dialog_dismissal(tick.texts,size,self.locale_dictionary())
        if box:
            control = 'shop.skill_cancel' if tick.skill_chooser else 'unknown_dialog.close'
            tick.plan_controls[control] = list(box)
        # One refused click is evidence enough: live, a run that opened with
        # `a_run_is_still_in_progress` refused twice and then wedged, never
        # reaching three.  The resume chain is reversible, so paying it once
        # early costs less than a run that never gets there.
        if int(tick.state.get('map_refused_streak') or 0)>=1 or tick.state.get('resume_requested'):
            # Leaving for the entry asks a confirmation of its own; the generic
            # dismissal would close it and hand back the same paused panel
            # (live: 09:24:16 `the_unexpected_dialog_is_dismissed_with_its_own_close`
            # returned to DUNGEON_PROGRESS twice in a row).
            confirm=pause_exploration_confirm(tick.texts,tick.record.get('size') or (1920,1080))
            if confirm is not None:
                tick.plan_controls['pause_exploration.confirm']=list(confirm)
                tick.plan_controls['leave_for_entry_pending']=True
        return None

    def _step_bind_healing(self, tick):
        """Healing, reviving and a notice's own button."""
        if tick.page=='HEAL_SINNERS' and tick.heal_options is not None:
            tick.plan_controls['heal_sinners.revive']=list(tick.heal_options.revive_box)
        if tick.page in ('REVIVE_PICK','REVIVE_DONE'):
            # The modal's second step asks for the Sinner itself (live
            # evidence/runtime/window-20261012-213008/frame-0002.json reads 'Select the
            # Sinner to revive.' [102,567,330,36] with the party bar along the bottom of the
            # screen, the dead card 6's portrait highlighted and its number the one this OCR
            # never reads), and its own bottom-right button then answers that pick.  Which
            # card is dead is the deployment page's own proof, so the bar box comes from the
            # deck that proof names; only one input leaves per picker frame, so a picker that
            # answers a click with itself gets the modal's own button answered next, never
            # its portrait clicked twice (a second click takes a selection back, live
            # window-20261012-214600).
            from ..shop.shop_revive import (key_losses,modal_bottom_control,picker_slot,saved_order,
                                      unavailable_sinners)
            store_state=(self.deployment_transaction.data
                         if self.deployment_transaction is not None else None)
            tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
            size=tick.record.get('size') or (1920,1080)
            words=self.locale_dictionary()
            if tick.page=='REVIVE_DONE':
                # Somebody is back ("<Sinner>, revived, returns to battle.") and the modal's
                # own button is now Leave, which hands the panel back to the shop.  The row
                # above it would heal again for another 100 and is never aimed at here.
                tick.state.pop('revive_pick_frames',None)
                box=modal_bottom_control(tick.texts,[words.get('leave',r'^Leave$')],size)
                if box is not None:
                    tick.plan_controls['revive_done.leave']=box
                    self.note('revive_done_leave_bound',box=box,
                              reason='the_modal_s_own_bottom_right_button_is_the_way_back',
                              input_sent=False)
            else:
                picked=tick.state.get('revive_pick_frames',0)
                tick.state['revive_pick_frames']=picked+1
                if picked:
                    box=modal_bottom_control(tick.texts,[words.get('select',r'^Select$')],size)
                    if box is not None:
                        tick.plan_controls['revive_pick.action']=box
                        self.note('revive_pick_confirm_bound',box=box,
                                  reason='the_modal_s_own_bottom_right_button_answers_the_pick',
                                  input_sent=False)
                else:
                    box=picker_slot(unavailable_sinners(store_state),saved_order(store_state),
                                    size)
                    if box is not None:
                        tick.plan_controls['revive_pick.slot']=list(box)
                        self.note('revive_pick_slot_bound',box=list(box),
                                  cards=key_losses(unavailable_sinners(store_state),
                                                   saved_order(store_state)),
                                  reason='the_picker_asks_for_the_card_the_deployment_page_could_not_field',
                                  input_sent=False)
        elif tick.state.pop('revive_pick_frames',None) is not None:
            pass
        if tick.page=='GIFT_GET' and tick.notice_ack is not None:
            # The notice's own Confirm was just re-proved against this very frame and
            # stored as the pending purchase's acknowledgement, so that box -- not the
            # static registry anchor -- is the only target this page may click.  It is
            # the one control on the notice that reads a gift back to the shelf; the
            # neighbouring control would spend currency the run never chose.
            tick.plan_controls['gift_get.confirm_button']=list(tick.notice_ack)

    def _step_entry(self, tick):
        """The pages of entering a run: starting gifts, the team, the graces."""
        tick.initial = None
        if tick.page == 'INITIAL_GIFTS':
            decided = self._step_initial_gifts(tick)
            if decided is not None:
                return decided
        decided = self._step_entry_team(tick)
        if decided is not None:
            return decided
        decided = self._step_grace_receipt(tick)
        if decided is not None:
            return decided
        if tick.page == 'STAR_GRACES':
            decided = self._step_graces(tick)
            if decided is not None:
                return decided
        elif tick.page!='STAR_CONFIRM':
            tick.state['grace_bought'] = set()
        return None

    def _step_initial_gifts(self, tick):
        """The starting gifts: which keyword, and which three."""
        from ..gifts import initial_gifts
        tick.records = [Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
        size=tick.record.get('size') or (1920,1080)
        tick.count=initial_gifts.counter(tick.records,size)
        image,_=latest_frame(tick.directory)
        if tick.count is None and self.initial_transaction is not None:
            again=self._reread_or_none(tick.page,'initial_gift_counter_or_transaction_missing')
            if again is not None:
                return again
        if tick.count is None or self.initial_transaction is None:
            stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'initial_gift_counter_or_transaction_missing')
            return self._result(tick.page,None,False,stopped,done=True)
        try:
            # A revived scope reuses its id while the counter on screen belongs to the
            # attempt being shown now; adopt it instead of claiming a mismatch.
            if self.initial_transaction.rebase_visible(self.run_id,tick.count,frame_file(tick.directory)):
                self.note('initial_gift_rebased',counter=list(tick.count))
            systems=self._starting_gift_systems()
            tick.d=self.initial_transaction.prepare(self.run_id,systems,tick.count,frame_file(tick.directory))
        except ValueError as error:
            stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,str(error))
            return self._result(tick.page,None,False,stopped,done=True)
        chosen,required=tick.count
        tick.point=reason=tick.gift=None
        rows=[initial_gifts.row_target(tick.records,size,i) for i in (1,2,3)]
        if chosen<required:
            preferences=wanted_gifts(tick.state['gift_plan'],systems,fallback=())
            # The plan's names count only when it has a list for the team's first
            # keyword: for Burn > Charge > Tremor the plan knows Charge alone, and a
            # tray left on the Charge column must not start a Burn team on Charge.
            first=str(systems or '').split('+')[0].strip().lower()
            if '+' in str(systems or '') and first not in {
                    str(k).strip().lower() for k in (tick.state['gift_plan'] or {}).get('teams',{})}:
                preferences=[]
            selected={x['title'] for x in tick.d['selected']}
            candidates_by_name={r[1]:(i+1,r[0]) for i,r in enumerate(rows) if r is not None}
            match=next((n for n in preferences if n in candidates_by_name and n not in selected),None)
            if match is None and (chosen or tick.state.get('initial_preview_requested')):
                # The plan names no gift this tray shows. The player's rule
                # (2026-11-29): take as many as the counter allows, from the team's
                # first keyword. A row is taken, top first, when the game's own
                # table files its gift under one of the team's keywords
                # (initial_gifts.keyword_row).
                from ..gifts.gift_facts import load as load_gift_facts
                match=initial_gifts.keyword_row(rows,selected,systems,
                                                load_gift_facts(ROOT/'assets/resource/base'))
            if match:
                row,box=candidates_by_name[match]
                tick.point=(box[0]+box[2]//2,box[1]+box[3]//2)
                tick.gift=dict(row=row,title=match)
                reason='the_starting_gift_row_is_taken_from_the_tray'
            elif not chosen and not tick.state.get('initial_preview_requested'):
                # A resumed catalogue may display another system's preview.
                # Open the configured group once before calling its offers
                # missing. Never clear or switch an already-selected gift.
                box=initial_gifts.group_target(tick.records,size,systems.title())
                if box:
                    tick.point=(box[0]+box[2]//2,box[1]+box[3]//2)
                    tick.state['initial_preview_requested']=True
                    self.note('initial_gift_preview_requested',keyword=systems,
                              previous_rows=[r[1] for r in rows if r is not None],
                              selection_count=chosen,attempt=1)
            else:
                again=self._reread_or_none(tick.page,'configured_initial_gift_not_offered')
                if again is not None:
                    return again
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'configured_initial_gift_not_offered')
                return self._result(tick.page,None,False,stopped,done=True)
        elif initial_gifts.selected_rows(image)!=sorted(x['row'] for x in tick.d['selected']):
            again=self._reread_or_none(tick.page,'initial_gift_selected_rows_not_proven')
            if again is not None:
                return again
            stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'initial_gift_selected_rows_not_proven')
            return self._result(tick.page,None,False,stopped,done=True)
        # `reason` is not part of this hand-off any more: the window layer writes the
        # two legal words itself, because a reason carried through a state dict was
        # invisible to the index that gates plan successors (D64).
        tick.initial=dict(chosen=chosen,required=required,point=tick.point,
                     keyword=systems if tick.gift is None else None,gift=tick.gift)
        return None

    def _step_entry_team(self, tick):
        """The gifts received, the record of a new run, and the team to enter with."""
        if tick.page=='GIFT_GET' and self.initial_transaction is not None:
            tick.d=self.initial_transaction.data
            if tick.d and tick.d['scope']==self.run_id and len(tick.d.get('acknowledged',[]))<len(tick.d['selected']):
                from ..gifts import initial_gifts
                tick.records=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
                title=initial_gifts.receipt_name(tick.records,tick.record.get('size') or (1920,1080))
                expected=tick.d['selected'][len(tick.d.get('acknowledged',[]))]['title']
                if not tick.d.get('receipt_pending') and not initial_gifts.same_name(title,expected):
                    again=self._reread_or_none(tick.page,'initial_gift_receipt_not_proven_or_pending',read=title)
                    if again is not None:
                        return again
                if tick.d.get('receipt_pending') or not initial_gifts.same_name(title,expected):
                    stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'initial_gift_receipt_not_proven_or_pending')
                    return self._result(tick.page,None,False,stopped,done=True)
                tick.state['initial_receipt']=dict(title=expected,proof=str(frame_file(tick.directory)))
        if tick.state.get('entry_reconciled') and entry_visit_over(tick.page):
            tick.state['entry_reconciled']=False
        if tick.page=='DUNGEON_TEAM' and self.store is not None and not tick.settings.observe_only and not tick.state.get('entry_reconciled'):
            previous_scope=self.run_id
            reconcile(self.store,page=tick.page,proof=frame_file(tick.directory))
            if not (self.store.data or {}).get('active'):
                # A new run is about to start: the team settings held for the run that
                # just ended (kept_for_the_run) are applied first (the Agent binds this).
                hook=getattr(self,'on_new_run',None)
                if hook is not None:
                    hook()
                # The payout and the queue the player set are in the file, not in this copy.
                self.store.reload_between_runs()
            self.run_id=self.store.start()
            tick.team['wanted']=self.store.team_slot
            self.result['run_ledger']=dict(path=str(self.store.path),run=self.run_id,
                                          team=self.store.team_slot,rotation=self.store.data['rotation'])
            if previous_scope!=self.run_id:
                # These files are named by scope. Preserve the old run's pending
                # evidence; never book the next run into an old shop/review file.
                from ..shop.shop_transaction import ShopTransaction
                from ..screen.unknown_exploration import Exploration
                self.shop_transaction=ShopTransaction(self.store.path.parent/f'user-shop-{self.run_id}.json')
                self.exploration=Exploration(self.store.path.parent/f'user-exploration-{self.run_id}.json',
                    self.store.path.parent.parent/'build/learning-review/transitions',self.run_id)
                start_run_state(tick.state)
                self.note('mirror_run_scope_changed',previous=previous_scope,current=self.run_id,
                          team=self.store.team_slot,rotation=self.store.data['rotation'],old_evidence_preserved=True)
            tick.state['entry_reconciled']=True
            tick.state['run_settled_itself']=False
            if self.grace_transaction is not None:
                # A launch reads the balance it can see: the previous session's number is
                # history once nothing is pending, and a run that resumed a dead session
                # would otherwise refuse every later frame as "changed outside purchases".
                stale = self.grace_transaction.data
                if not stale or stale.get('scope') != self.run_id:
                    self.grace_transaction.begin(self.run_id,tick.state['grace_wanted'],
                                                 tick.settings.grace_budget,frame_file(tick.directory))
                else:
                    # Same scope, resumed: keep the record of what was bought, drop the
                    # dead session's balance so this frame's number can be adopted.
                    self.grace_transaction.reset_baseline('the_session_resumed')
        if tick.page=='DUNGEON_TEAM' and tick.team and tick.team['selected']!=tick.team['wanted']:
            from ..team.team_navigation import prepare
            rows=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
            location=prepare((self.store.path.parent if self.store else tick.directory)/'user-team-navigation.json',
                             self.run_id,rows,tick.record.get('size') or (1920,1080),tick.team['wanted'])
            tick.team.update(visible_rows=location.get('rows',[]),visible_target=location.get('target'),navigation=location)
            self.note('team_list_search',wanted=tick.team['wanted'],selected=tick.team['selected'],navigation=location)
        return None

    def _step_grace_receipt(self, tick):
        """Graces already bought or still waiting for their proof."""
        tick.graces = None
        tick.transaction=self.grace_transaction
        if tick.page in ('STAR_GRACES','STAR_CONFIRM') and tick.transaction is not None:
            tick.records=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
            tick.available=available_starlight(tick.records,tick.record.get('size') or (1920,1080),
                                          expect_zero=tick.transaction.is_zero_expected())
            try:
                if tick.page=='STAR_GRACES' and tick.transaction.data and tick.transaction.data.get('pending'):
                    recovered=tick.transaction.recover(self.run_id,tick.state['grace_wanted'],tick.settings.grace_budget,
                                                  tick.available,frame_file(tick.directory))
                    self.note('grace_purchase_recovered',card=recovered['card'],cost=recovered['cost'],
                              available=tick.available,input_sent=False,proof=str(frame_file(tick.directory)))
                if tick.settings.grace_auto:
                    priorities=[int(n) for n in tick.settings.graces.split(',') if n]
                    tick.costs=None
                    if tick.page=='STAR_GRACES':
                        from .grace_vision import observed_board
                        image,_=latest_frame(tick.directory)
                        tick.board=observed_board(image,tick.records,priorities) if image is not None else None
                        if tick.board is None:raise ValueError('Automatic star candidate costs not proven')
                        tick.costs=tick.board['costs']
                    tick.state['grace_wanted']=tick.transaction.seal_auto(self.run_id,priorities,
                        tick.settings.grace_budget,tick.available,tick.costs,frame_file(tick.directory))
                tick.d=tick.transaction.validate(self.run_id,tick.state['grace_wanted'],tick.settings.grace_budget,tick.available)
                tick.state['grace_bought']=set(tick.d['selected'])
            except ValueError as error:
                # An unread balance is not a changed one, whatever the books call it.
                reason='starlight_available_balance_not_proven' if tick.available is None else str(error)
                unread=tick.available is None or reason.startswith('Automatic star candidate costs')
                again=self._reread_or_none(tick.page,reason,books=str(error)) if unread else None
                if again is not None:
                    return again
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,reason)
                return self._result(tick.page,None,False,stopped,done=True)
        if tick.page=='STAR_CONFIRM' and tick.transaction is not None:
            from .grace_vision import conversion_state
            image,_=latest_frame(tick.directory)
            tick.graces=conversion_state(image,tick.records,ROOT/'assets/resource/base/image/navigation')
            complete=set(tick.transaction.data['selected'])==set(tick.state['grace_wanted'])
            tick.graces.update(complete=complete,incomplete=not complete)
        return None

    def _step_graces(self, tick):
        """The grace board: what is affordable and still wanted."""
        tick.records = [Text(item['text'], tuple(item['box']), item['score'])
                   for item in tick.record.get('ocr') or []]
        tick.available = available_starlight(tick.records, tick.record.get('size') or (1920, 1080),
                                        expect_zero=(tick.transaction is not None
                                                     and tick.transaction.is_zero_expected()))
        if tick.available is None:
            retry = self._unread_grace_retry(tick.state, tick.page,
                                             'starlight_available_balance_not_proven')
            if retry is not None:
                return retry
            stopped = self._record(tick.page, tick.record, tick.frame, tick.candidates, None,
                                   'starlight_available_balance_not_proven')
            self._detail(requested=tick.state['grace_wanted'],
                         bought=sorted(tick.state['grace_bought']))
            return self._result(tick.page, None, False, stopped, done=True)
        decided = self._step_grace_board(tick)
        if decided is not None:
            return decided
        decided = self._step_grace_buy(tick)
        if decided is not None:
            return decided
        return None

    def _step_grace_board(self, tick):
        """Read the board and plan the purchases inside the allowance."""
        from .grace_vision import observed_board
        image, _ = latest_frame(tick.directory)
        tick.board=observed_board(image,tick.records,tick.state['grace_wanted']) if image is not None else None
        if tick.board is None:
            retry = self._unread_grace_retry(tick.state, tick.page,
                                             'configured_grace_costs_not_proven')
            if retry is not None:
                return retry
            stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'configured_grace_costs_not_proven')
            self._detail(requested=tick.state['grace_wanted'],
                         bought=sorted(tick.state['grace_bought']))
            return self._result(tick.page,None,False,stopped,done=True)
        from .grace_vision import cost_at, owned_starlight
        tick.levels = tick.state.get('grace_levels') or {}
        stock_room = 0
        if int(tick.settings.grace_stock or 0) > 0:
            # The player allowed this plan to draw on the owned stock: read the stock
            # and what this page already takes from it.
            owned = owned_starlight(tick.records, tick.record.get('size') or (1920, 1080))
            if owned is None:
                retry = self._unread_grace_retry(tick.state, tick.page, 'starlight_owned_balance_not_proven')
                if retry is not None:
                    return retry
                stopped = self._record(tick.page, tick.record, tick.frame, tick.candidates, None,
                                       'starlight_owned_balance_not_proven')
                self._detail(requested=tick.state['grace_wanted'], bought=sorted(tick.state['grace_bought']))
                return self._result(tick.page, None, False, stopped, done=True)
            stock_room = max(0, min(int(tick.settings.grace_stock), owned[0]) - owned[1])
        tick.state['grace_stock_room'] = stock_room
        tick.state['grace_read_attempts'] = 0
        # What every card costs once it stands at the level asked for; a bought card
        # costs what it shows. The page's own number is checked again before a press.
        tick.costs = list(tick.board['costs'])
        for index in tick.state['grace_wanted']:
            if index not in tick.state['grace_bought']:
                tick.costs[index - 1] = cost_at(index, tick.levels.get(index, 0))
        spent = sum(tick.board['costs'][index-1] for index in tick.state['grace_bought'])
        # `available` is the allowance left less what is taken from the stock, so past
        # the allowance it is negative; the stock room is what may still be taken.
        tick.total_budget = min(tick.settings.grace_budget, spent + max(0, tick.available) + stock_room)
        tick.wanted = plan_purchases(tick.state['grace_wanted'], tick.total_budget,
                                bought=tick.state['grace_bought'], costs=tick.costs)
        tick.points = tick.board['points']
        self.journal.record('grace_purchase_plan', requested=tick.state['grace_wanted'],
                            bought=sorted(tick.state['grace_bought']), available=tick.available,
                            budget=tick.settings.grace_budget, costs=tick.board['costs'], next=tick.wanted,
                            levels={str(index): tick.levels.get(index, 0) for index in tick.state['grace_wanted']},
                            target_costs=tick.costs, stock_room=stock_room)
        return None

    def _step_grace_buy(self, tick):
        """Bind the next grace, or leave a board with nothing left to buy."""
        from .grace_vision import level_of
        remaining = set(tick.state['grace_wanted']) - tick.state['grace_bought']
        if remaining and not tick.wanted:
            # The page's balance is the hard limit on how much of the configured set
            # one run can buy: live 2026-10-12 the Graces page offered 60 starlight
            # against a 100-starlight selection, so 2,4,5 were bought and the run
            # then refused the page forever (config/user-grace-transaction.json,
            # selected [2,4,5], spent 60). The wish list narrows onto the affordable
            # prefix -- the same freeze an automatic plan gets -- so the run can
            # leave the page, and what Enter verifies is that narrowed plan.
            try:
                narrowed=tick.transaction.seal_affordable(
                    self.run_id,[int(n) for n in str(tick.settings.graces).split(',') if n.strip()],
                    tick.settings.grace_budget,tick.total_budget,tick.costs,frame_file(tick.directory))
            except ValueError as error:
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,
                                     'configured_graces_incomplete_within_budget')
                self._detail(requested=tick.state['grace_wanted'],
                             bought=sorted(tick.state['grace_bought']), available=tick.available,
                             budget=tick.total_budget, unaffordable=sorted(remaining),
                             costs={index: tick.board['costs'][index - 1]
                                    for index in tick.state['grace_wanted']},
                             error=str(error))
                return self._result(tick.page,None,False,stopped,done=True)
            self.note('grace_selection_narrowed_to_the_affordable_prefix',
                      requested=sorted(tick.state['grace_wanted']),affordable=narrowed,
                      bought=sorted(tick.state['grace_bought']),available=tick.available,
                      budget=tick.total_budget,unaffordable=sorted(remaining))
            tick.state['grace_wanted']=narrowed
            tick.wanted=plan_purchases(tick.state['grace_wanted'],tick.total_budget,
                                  bought=tick.state['grace_bought'],costs=tick.costs)
        if tick.wanted and tick.wanted[0] in tick.points:
            card = tick.wanted[0]
            asked = tick.levels.get(card, 0)
            shown = level_of(card, tick.board['costs'][card - 1])
            if shown is None:
                # Neither one, two nor three times the card's base cost: the season's
                # cost table is out of date, and a press would buy at an unknown price.
                # One misread digit looks the same, so the card is read again first.
                again = self._reread_or_none(tick.page, 'grace_cost_is_not_a_known_level', card=card,
                                             cost=tick.board['costs'][card - 1])
                if again is not None:
                    return again
                stopped = self._record(tick.page, tick.record, tick.frame, tick.candidates, None,
                                       'grace_cost_is_not_a_known_level')
                self._detail(card=card, cost=tick.board['costs'][card - 1], asked_level=asked)
                return self._result(tick.page, None, False, stopped, done=True)
            if shown != asked:
                # The card's own + / ++ button first: it changes the level and the
                # price, selects nothing and spends nothing. Pressing the lit button
                # again returns the card to plain.
                tries = tick.state.setdefault('grace_level_tries', {})
                tries[card] = tries.get(card, 0) + 1
                if tries[card] > 2:
                    stopped = self._record(tick.page, tick.record, tick.frame, tick.candidates, None,
                                           'grace_level_not_set_after_two_presses')
                    self._detail(card=card, shown_level=shown, asked_level=asked,
                                 cost=tick.board['costs'][card - 1])
                    return self._result(tick.page, None, False, stopped, done=True)
                press = asked if asked else shown
                tick.graces = {'level_card': card, 'level': press, 'available': tick.available,
                          'box': list(tick.board['level_boxes'][card][press])}
                self.note('grace_level_press', card=card, shown_level=shown, asked_level=asked,
                          button=press, attempt=tries[card], input_sent=False)
            else:
                tick.graces = {'card': card, 'point': tick.points[card], 'available': tick.available}
        return None

    def _step_choose(self, tick):
        """The pages whose answer is chosen from what they show: a check, a pack, a node, a turn."""
        tick.check = check_of(tick.directory, tick.record, page=tick.page)
        tick.arrows = arrows_of(tick.directory)
        tick.difficulty = None
        tick.theme_choice=None
        if tick.page == 'THEME_PACKS':
            decided = self._step_choose_theme(tick)
            if decided is not None:
                return decided
        if tick.page == 'MAP' and tick.candidates and not self.state.get('map_committed'):
            self._step_choose_node(tick)
        elif tick.page != 'MAP':
            tick.state.pop('map_tried', None)
        if tick.page=='MAP' and not tick.candidates:
            # The stop the live loops keep reporting is `no_candidate_node_observed`, and the
            # two causes behind it read very differently: either the record carries a
            # different frame size than the evidence PNG the reading agrees with offline, or
            # the observation itself came back empty.  Record both with the same stop, so the
            # next run answers it instead of needing another instrumented pass.
            self.note('map_candidates_empty',scene=tick.record.get('scene'),
                      size=tick.record.get('size'),ocr=len(tick.record.get('ocr') or []),
                      reason='the_map_reader_offered_no_destination')
        if page_vocabulary.is_battle_hud(tick.page):
            # `turn_submitted` in the observation row was a hard-coded False the agent never
            # filled in (removed in this change); the turn the page shows this frame is the
            # honest reading, so the runner records it whenever it moves (D439).
            turn_now = tick.record.get('turn')
            if turn_now is not None and turn_now != tick.state.get('last_turn'):
                tick.state['last_turn'] = turn_now
                self.note('battle_turn_changed', turn=turn_now, page=tick.page,
                          reason='the_turn_badge_this_frame_is_not_the_one_we_last_read')
        tick.repeat_assignment = (page_vocabulary.is_battle_hud(tick.page)
                             and self._assign_already_sent(tick.record)
                             and tick.state.get('battle_previous') == 'assign')
        if tick.repeat_assignment:
            self.note('assign_skipped_same_turn', page=tick.page,
                      reason='this_turn_was_already_assigned')
        if page_vocabulary.is_battle_hud(tick.page) and tick.state.get('battle_speed') != 'on':
            from ..battle.battle_vision import speed_control
            speed = speed_control(tick.record.get('ocr') or [], tick.record.get('size') or (1920, 1080))
            if speed is not None and speed['state'] == 'max':
                # Already the fastest: nothing to press this battle.
                tick.state['battle_speed'] = 'on'
                self.note('battle_speed_already_max', input_sent=False)
            elif speed is not None and int(tick.state.get('battle_speed_presses') or 0) < 3:
                tick.plan_controls['battle.speed'] = speed['box']
                tick.state['battle_speed_opening'] = speed['state'] == 'lower'
        tick.preview = None
        if tick.page == 'NODE_PREVIEW':
            # Controls belong to this incoming observation, not the preceding
            # MAP record or a serialized/stale node_preview convenience field.
            tick.preview = node_preview([Text(str(item.get('text', '')),
                tuple(item.get('box') or (0, 0, 0, 0)), float(item.get('score') or 0.0))
                for item in tick.record.get('ocr') or []], tick.record.get('size') or (1920, 1080))
        return None

    def _step_choose_theme(self, tick):
        """The theme pack to take on this floor."""
        from .theme_vision import ThemeCatalog, theme_page
        image, _ = latest_frame(tick.directory)
        if image is not None:
            tick.texts = [Text(t['text'], tuple(t['box']), t['score']) for t in tick.record.get('ocr', [])]
            locale = json.loads((ROOT/'assets/resource/en/locale.json').read_text(encoding='utf-8'))
            tick.difficulty = theme_page(image, ThemeCatalog(ROOT/'assets/resource/base'), tick.texts, locale)
        tick.progress=self._settle_hard_switch(tick.difficulty,tick.directory) if tick.difficulty and self.store is not None else {}
        if tick.difficulty=='normal' and self.store is not None:
            from ..screen.vision import find
            mode_boxes=ThemeCatalog(ROOT/'assets/resource/base').matches(image,'normal_mode',(.61,0,.83,.13))
            header=find(tick.texts,r'^SELECT\s*FLOOR\s*1\s*THEME\s*PACK$',(.38,.13,.63,.20),(1920,1080),.85)
            floor_one=len(header)==1 and len(mode_boxes)==1
            if tick.progress.get('pending') and not (floor_one and hard_presses(tick.progress)<HARD_SWITCH_ATTEMPTS):
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'difficulty_switch_pending')
                return self._result(tick.page,None,False,stopped,done=True)
            if floor_one and not (tick.progress.get('scope')==self.run_id and tick.progress.get('hard')):
                x,y,w,h=mode_boxes[0]
                tick.plan_controls['theme_packs.enable_hard']=[x+110,y+13,40,24]
        if tick.difficulty=='hard':
            from .theme_vision import pack_candidates,recommend_pack
            from ..screen.vision import find
            if self.theme_transaction is None or self.theme_transaction.data.get('pending'):
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'theme_transaction_missing_or_pending')
                return self._result(tick.page,None,False,stopped,done=True)
            tick.profile=self._saved_team()
            cat=ThemeCatalog(ROOT/'assets/resource/base')
            choices=pack_candidates(image,tick.texts,cat)
            headers=find(tick.texts,r'^SELECT\s*FLOOR\s*[1-5]\s*THEME\s*PACK$',(.38,.13,.63,.20),(image.shape[1],image.shape[0]),.85)
            from .pack_strategy import load as load_pack_facts
            from ..gifts.gift_fusion import FILE as FUSION_FILE,load as load_fusion_recipes
            owned_gifts=list((self.floor_gift_transaction.data or {}).get('selected') or [])                     if getattr(self,'floor_gift_transaction',None) is not None else []
            # Interstellar Travel (grace card 3): an unrecorded pack raises every
            # identity by 3 levels, three times at most (Huiji, 西西弗之镜).
            from .pack_strategy import unrecorded_bonus
            grace=(getattr(self,'grace_transaction',None) and self.grace_transaction.data) or {}
            bonus=unrecorded_bonus(grace.get('selected') if grace.get('scope')==self.run_id else (),
                                   self.theme_transaction.unrecorded_taken(self.run_id))
            from .pack_levels import assign as assign_pack_levels
            tick.levels=assign_pack_levels(choices,tick.texts)
            tick.theme_choice,ranking=recommend_pack(choices,tick.profile,load_pack_facts(ROOT/'assets/resource/base'),
                recipes=load_fusion_recipes(ROOT/'assets/resource/base'/FUSION_FILE),
                owned=owned_gifts,unrecorded_bonus=bonus,levels=tick.levels) if tick.profile else (None,[])
            if not tick.theme_choice or len(headers)!=1:
                # The packs slide in after the header: live 2026-12-11 00:23 a resumed
                # run read the floor-3 header while the cards were still fading in, no
                # pack name was read, and the run stopped on its first look.
                again=self._reread_or_none(tick.page,'theme_candidates_profile_or_floor_not_proven',
                                           packs=len(choices),headers=len(headers)) if tick.profile is not None else None
                if again is not None:
                    return again
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'theme_candidates_profile_or_floor_not_proven')
                return self._result(tick.page,None,False,stopped,done=True)
            import re
            tick.theme_choice['floor']=int(re.search(r'[1-5]',headers[0].text).group())
            x,y,w,h=tick.theme_choice['box'];scale=image.shape[1]/1280
            tick.plan_controls['theme_packs.pack_01']=[int(x+w/2-20),int(y+70*scale-12),40,24]
            tick.plan_controls['theme_packs.pull_to']=[int(x+w/2-20),int(image.shape[0]*.925-12),40,24]
            self.note('theme_pack_recommendation',chosen=tick.theme_choice,ranking=ranking,required='hard')
        self.journal.record('difficulty_gate', difficulty=tick.difficulty,
                            frame=tick.frame, required='hard', verified_clear=False)
        return None

    def _step_choose_node(self, tick):
        """The next node, by the way the lines on the map run."""
        # Breadth over the nodes this page offers, not depth on the first one.
        # Skipped while a click is committed: `next_untried` exists to try a *different*
        # node after one was refused, which is exactly what it did to a click that had
        # not been answered yet (`-193047`: intents alternated [978,158] / [770,164]
        # 208 px apart, six superseded) (D424c).
        tried = tick.state.setdefault('map_tried', [])
        if len(tried) >= len(tick.candidates):
            tried.clear()
        # The neighbour of where the party stands is the best bet, but it is only a
        # preference: `tried` is bookkeeping for the whole page, so dropping the other
        # candidates would leave the two lengths in different coordinate systems and
        # the page would run out of candidates after a couple of refusals
        # (evidence/runtime/packaged-mirror-20261022-065931 stopped after 7 steps
        # that way).  Order, never filter.
        here = tick.state.get('map_player')
        if here:
            def point_of(candidate):
                if isinstance(candidate, dict):
                    return candidate['point']
                box = candidate
                return (box[0] + box[2] / 2, box[1] + box[3] / 2)
            near = [c for c in tick.candidates if one_step_from(point_of(c), here)]
            far = [c for c in tick.candidates if not one_step_from(point_of(c), here)]
            tick.candidates = near + far
        tick.choice_index = next_untried(tick.candidates, tried)
        chosen = tick.candidates[tick.choice_index]
        tried.append([int(v) for v in (chosen['box'] if isinstance(chosen, dict)
                                       else chosen)])
        self.note('map_candidate_breadth',index=tick.choice_index,
                  tried=len(tried),offered=len(tick.candidates),
                  reason='try_the_next_destination_instead_of_the_same_node')

    def _step_plan(self, tick):
        """Ask for the plan, note it, and make sure its proof can be stored."""
        tick.plan = plan_step(tick.page, controls=tick.plan_controls, arrows=tick.arrows,
                         difficulty=tick.difficulty,
                         start_box=tick.record.get('start_box'),
                         auto_assign=(None if tick.repeat_assignment
                                      else self._with_switch_state(tick.record.get('auto_assign_buttons'))),
                         battle_assignment=tick.settings.battle_assignment,
                         battle_previous=tick.state.get('battle_previous'),
                         battle_assigns=tick.state.get('battle_assigns') or 0,
                         battle_pairs=tick.state.get('battle_pairs') or 0,
                         candidates=tick.candidates, candidate_index=tick.choice_index,
                         team=tick.team, reward=tick.reward, gift=tick.gift, cards=tick.cards,
                         graces=tick.graces, initial=tick.initial, check=tick.check, defeat=tick.defeat,
                         search={'mode': tick.settings.gift_search},
                         shop=tick.shop,
                         bonus={'spend': tick.state['run_settled_itself']},
                         page_detail=tick.record.get('battle_detail'),
                         preview=tick.preview)
        if tick.page=='UNKNOWN_DIALOG' and self.floor_gift_transaction is not None:
            from ..gifts.floor_gift_transaction import refusal_confirm_target
            tick.d=self.floor_gift_transaction.data;p=tick.d.get('pending') if tick.d else None
            target=refusal_confirm_target(tick.record)
            if (tick.d and tick.d['scope']==self.run_id and p and p['kind']=='refuse_owned'
                and not p.get('confirm_sent') and target):
                tick.plan=dict(page=tick.page,action='click',target=target,node=None,
                    expect=['MAP','REWARD_CARD','UNKNOWN'],advance=False,
                    reason='confirm_proven_owned_gift_refusal')
        tick.entry = {'step': tick.state['step'], 'page_before': tick.page, 'scene_before': tick.record['scene'],
                 'frame': tick.frame, 'observation': tick.record, 'plan': tick.plan, 'team': tick.team,
                 'reward': tick.reward, 'gift': tick.gift, 'cards': tick.cards, 'graces': tick.graces,
                 'initial': tick.initial, 'search': {'mode': tick.settings.gift_search},
                 'battle_assignment':tick.settings.battle_assignment,
                 'check': tick.check, 'defeat': tick.defeat, 'shop': tick.shop,
                 'bonus': {'spend': tick.state['run_settled_itself']},
                 'arrows': tick.arrows, 'candidates': tick.candidates}
        if tick.plan['action'] not in ('click', SWIPE, NODE) or tick.settings.observe_only:
            tick.entry.update(step_result(tick.plan, sent=False, before=tick.page, after=None, page=tick.page))
            tick.entry['stopped'] = ('observe_only' if tick.settings.observe_only
                                else tick.plan['reason'])
            # A refusal that says the reading is missing can be the frame's fault rather
            # than the page's: live build/window-run86.json refused the picked skill check
            # because the frame it settled on was the roll's transition, and Commence
            # arrived on the next one. Looking again costs one interval, sends no input,
            # and page_tries bounds it.
            # D34: a missing control is a *class* of refusal, not 46 page-specific
            # endings.  An anchor miss is exactly as re-readable as a `no_...`
            # reading miss -- the frame may have settled mid-transition and the
            # button arrived on the next one -- so it spends the same bounded
            # reading retry instead of ending the run.  `page_tries` still bounds
            # it, and nothing is sent while we look again.
            retry_reading = reread_allowed(
                tick.plan, attempts=tick.state['page_attempts'],
                tries=tick.settings.page_tries, observe_only=tick.settings.observe_only)
            if (map_dispatch.is_map(tick.page) and not tick.candidates
                    and not tick.settings.observe_only
                    and int(tick.state.get('map_blank_retries', 0)) < 2):
                tick.state['map_blank_retries'] = int(tick.state.get('map_blank_retries', 0)) + 1
                retry_reading = True
            self.artifacts['steps'].append(tick.entry)
            if retry_reading:
                tick.state['page_attempts'] += 1
                tick.entry['stopped'] = 'page_reading_retried'
                self.note('window_page_retry', reason=tick.plan.get('reason'),
                          attempt=tick.state['page_attempts'],
                          **({'anchor': tick.plan['anchor']} if tick.plan.get('anchor') else {}))
                time.sleep(tick.settings.interval)
                return self._result(tick.page, tick.plan.get('target'), False, None, waiting=True)
            if tick.settings.observe_only and tick.state['step'] + 1 < tick.settings.steps:
                tick.state['step'] += 1
                time.sleep(tick.settings.interval)
                return self._result(tick.page, tick.plan.get('target'), False, None, waiting=True)
            return self._result(tick.page, tick.plan.get('target'), False, tick.entry['stopped'], done=True)
        self._page_checkpoint(tick.record, tick.plan)
        admission=self._admit_capacity('plan', (tick.plan['action'], tick.plan.get('target') or tick.plan.get('node')))
        refreshed=self._capacity_reobserve(admission,tick.entry,tick.plan)
        if refreshed is not None:
            self.artifacts['steps'].append(tick.entry)
            return refreshed
        return None

    def _step_book_intent(self, tick):
        """Write down what is about to be pressed, before it is pressed."""
        decided = self._step_book_choice(tick)
        if decided is not None:
            return decided
        self._step_book_purchase(tick)
        return None

    def _step_book_choice(self, tick):
        """Graces, gifts, the Hard switch, the theme pack and the team order."""
        if tick.plan.get('reason')==SHOP_LEAVE_REASON:
            if tick.state.get('shop_leaves',0)>=SHOP_LEAVE_TRIES:
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,tick.plan,'shop_could_not_be_left')
                return self._result(tick.page,None,False,stopped,done=True)
            tick.state['shop_leaves']=tick.state.get('shop_leaves',0)+1
        if tick.plan.get('reason')=='dungeon_team_confirm_brings_the_chosen_team_in' and self.store is not None:
            self.store.entry_intent(self.run_id,tick.team['selected'],frame_file(tick.directory))
        if tick.plan.get('reason')=='the_level_warning_proceeds_with_the_rotation_team' and self.store is not None:
            self.store.entry_warning_intent(self.run_id,frame_file(tick.directory))
        if tick.page=='STAR_GRACES' and (tick.plan.get('detail') or {}).get('card') and tick.transaction is not None:
            card=tick.plan['detail']['card']
            tick.transaction.intent(card,tick.board['costs'][card-1],tick.available,frame_file(tick.directory),
                               stock=int(tick.state.get('grace_stock_room') or 0))
        if tick.page=='INITIAL_GIFTS' and (tick.initial or {}).get('gift'):
            g=tick.initial['gift'];self.initial_transaction.intent(g['row'],g['title'],tick.count,frame_file(tick.directory))
        if tick.page=='GIFT_PICK' and (tick.gift or {}).get('title'):
            # Whether the card was a known duplicate explains a substituted receipt.
            picked=next((o for o in (tick.floor_offers or []) if o.title==tick.gift['title']),None)
            self.floor_gift_transaction.intent(tick.gift['title'],
                dict(chosen=tick.gift['chosen'],required=tick.gift['required']),frame_file(tick.directory),
                owned=bool(picked is not None and picked.owned))
        if tick.plan.get('reason')=='refuse_proven_owned_single_free_gift':
            self.floor_gift_transaction.refuse_owned(tick.floor_offers,
                dict(chosen=tick.gift['chosen'],required=tick.gift['required']),frame_file(tick.directory))
        if tick.plan.get('reason')=='confirm_proven_owned_gift_refusal':
            self.floor_gift_transaction.refusal_confirm_intent(self.run_id,frame_file(tick.directory))
        if tick.plan.get('reason')=='select_takes_the_picked_floor_gifts':
            self.floor_gift_transaction.commit(frame_file(tick.directory))
        if tick.floor_receipt and not tick.receipt_booked:
            # Only an outstanding commit expects a receipt, and never a page that has
            # just booked one above: this reader is a loose middle-band text match, so
            # the encounter reward page prints '2~3 E.G.O Gift' straight into it. An
            # intent the transaction cannot prove stops the run before any input.
            pending=(self.floor_gift_transaction.data or {}).get('pending') or {}
            if pending.get('kind')=='commit':
                try:
                    self.floor_gift_transaction.receipt_intent(tick.floor_receipt,frame_file(tick.directory),
                                                               on_notice_page=(tick.page=='GIFT_GET'))
                except ValueError as error:
                    tick.entry.update(passed=False,reason=str(error),
                                 stopped='unverified_floor_gift_receipt_intent')
                    self.artifacts['steps'].append(tick.entry)
                    return self._result(tick.page,None,False,tick.entry['stopped'],done=True)
        if tick.page=='GIFT_GET' and tick.state.get('initial_receipt'):
            from ..common.storage import write_json
            self.initial_transaction.data['receipt_pending']=tick.state['initial_receipt']
            write_json(self.initial_transaction.path,self.initial_transaction.data)
        if tick.plan.get('reason')=='enable_hard_on_proven_floor_one':
            from ..common.storage import write_json
            write_json(self._hard_switch_path(),dict(scope=self.run_id,pending=dict(before='normal',requested='hard',
                proof=str(frame_file(tick.directory)),attempts=hard_presses(tick.progress)+1)))
        if tick.plan.get('reason')=='the_floor_theme_pack_is_pulled_down_to_be_taken':
            # The floor on screen is being chosen now; a selection recorded by a dead
            # attempt for this same floor is history, not a reason to stop the launch.
            if self.theme_transaction.rebase_visible(self.run_id):
                self.note('theme_selection_rebased',floor=tick.theme_choice['floor'])
            self.theme_transaction.intent(self.run_id,tick.theme_choice['floor'],tick.theme_choice['name'],frame_file(tick.directory),
                                          unrecorded=bool(tick.theme_choice.get('new')))
        if tick.page=='PRE_BATTLE_TEAM' and tick.plan.get('reason') in ('clear_inherited_participant_order_before_saved_deployment','team_card_joins_the_next_unpicked_identity'):
            kind='clear' if tick.plan['reason'].startswith('clear_inherited') else 'card'
            if kind=='clear' and tick.team.get('reset_reopen_required'):
                path=frame_file(tick.directory)
                proof=dict(frame=str(path),record_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    image_sha256=tick.record.get('image_sha256'),participants=list(tick.team['participants']),
                    numbers=list(tick.team['numbers']))
                self.deployment_transaction.reserve_clear_reopen(self.run_id,tuple(tick.team['participants']),tick.team['numbers'],proof)
                self.note('deployment_reset_reopen_intent',proof=proof,
                          attempt=self.deployment_transaction.data['pending']['reopen_count'])
            else:
                tick.detail=tick.plan.get('detail') or {}
                self.deployment_transaction.intent(kind,tuple(tick.team['participants']),tick.detail.get('card_index'),
                                                   then=tick.detail.get('then') or ())
        return None

    def _step_book_purchase(self, tick):
        """Purchases, skill replacements and the start of a battle."""
        tick.point = None
        if tick.page == 'SHOP_PURCHASE' and tick.plan.get('reason') == (
                'the_dialogs_own_cancel_answers_a_question_this_project_did_not_reserve'):
            # The modal is not the question this project reserved, so the reservation
            # is retired with the Cancel that answers it (shop_transaction.
            # retire_pending): a stale intent would otherwise keep the shelf from
            # being bought from at all -- every purchase would be refused as already
            # reserved -- and the run would loop on this one dialog.
            if tick.shop_tx is not None and tick.shop_tx.data.get('pending'):
                tick.shop_tx.retire_pending(self.run_id, tick.shop_tx.data['current_visit'],
                                       (tick.plan.get('detail') or {}).get('why'))
        if tick.page in ('SHOP','SHOP_PURCHASE') and tick.plan.get('reason') in (
                'buying_the_gift_the_gift_plan_asked_for',
                'spending_the_coins_this_visit_would_carry_out_on_the_shelf',
                'open_verified_frontline_skill_service',
                'refreshing_the_shelf_for_the_gift_the_plan_wants',
                'confirming_the_purchase_the_shop_asked_about'):
            self._step_book_shelf(tick)
        if tick.page=='GIFT_GET' and tick.notice_ack is not None:
            if list(tick.plan['target'])!=list(tick.notice_ack):
                raise ValueError('Shop notice target differs from the proved current control')
            tick.notice_ack=tick.shop_tx.reserve_overlay_acknowledgement(
                self.run_id,tick.shop_tx.data['pending']['visit'],frame_file(tick.directory),
                expected_target=tick.notice_ack)
            self.note('shop_notice_intent',page=tick.page,target=list(tick.notice_ack),
                      reason=tick.plan['reason'],receipt_pending=True,
                      acknowledgement=tick.shop_tx.data['pending']['overlay_acknowledgement'],
                      receipt_owner='returning_shelf_coin_delta_and_removed_offer')
        self._step_book_skill(tick)
        if tick.plan.get('reason')=='confirm_pending_deployment_reset_once':
            self.deployment_transaction.confirm_clear(self.run_id)
        if tick.plan.get('reason')=='battle_button_submits_the_team' and self.deployment_transaction is not None:
            self._step_book_battle(tick)

    def _step_book_shelf(self, tick):
        """Write down the purchase before its button is pressed."""
        tick.visit=tick.shop_tx.data['current_visit']
        if tick.plan['reason']=='open_verified_frontline_skill_service':
            target=tick.shop_tx.reserve_skill_service(self.run_id,tick.visit,tick.plan['detail']['name'],frame_file(tick.directory),
                tick.settings.shop_skill_mode,tick.settings.shop_reserve_coins,self.deployment_transaction.data)
            self.note('shop_skill_service_intent',sinner=tick.shop_tx.data['pending']['skill']['sinner'],
                      target=target,input_sent=False)
        elif tick.plan['reason'] in ('buying_the_gift_the_gift_plan_asked_for',
                              'spending_the_coins_this_visit_would_carry_out_on_the_shelf'):
            target=tick.shop_tx.reserve_purchase(self.run_id,tick.visit,tick.plan['detail'],tick.shop['currency'],frame_file(tick.directory),
                reserve_coins=tick.settings.shop_reserve_coins,decision_context=dict(team=self.store.team_slot,
                keywords=tick.keywords,floor=tick.state['floor_now'],
                # Names, not the records: a record carries its own decision context, so
                # embedding them made each purchase embed the last and the store passed
                # the 2 MiB state guard after seven of them (live pi-20261014-082856
                # could then no longer start: the loop raised on its own shop store).
                owned_bought=[row.get('name') for row in tick.state['shop_bought']],
                wanted=list(tick.shop['wanted']),
                policy=tick.settings.shop_policy,policy_trace=tick.shop.get('policy_trace'),
                reserve_coins=tick.settings.shop_reserve_coins,refresh_limit=tick.settings.shop_refreshes,
                refreshes_used=tick.state['shop_refreshes'],offers=tick.shop['offers'],
                why=(tick.plan['detail'] or {}).get('why'),
                carry_cap_coins=tick.visit_cap))
        elif tick.plan['reason']=='refreshing_the_shelf_for_the_gift_the_plan_wants':
            target=tick.shop_tx.reserve_refresh(self.run_id,tick.visit,tick.plan['detail']['cost'],tick.shop['currency'],tick.settings.shop_refreshes,frame_file(tick.directory),reserve_coins=tick.settings.shop_reserve_coins)
        else:
            target=tick.shop_tx.reserve_confirm(self.run_id,tick.visit,frame_file(tick.directory))
        if list(target)!=list(tick.plan['target']):
            raise ValueError('Shop transaction target differs from planned current control')

    def _step_book_skill(self, tick):
        """Write down a skill replacement before its button is pressed."""
        if tick.skill_chooser and tick.plan.get('control_id') == 'shop.skill_cancel':
            tick.shop_tx.reserve_skill_service_cancel(self.run_id,tick.pending_skill['visit'],frame_file(tick.directory),
                                                 tick.plan['target'])
        if tick.skill_chooser and tick.plan.get('control_id') == 'shop.skill_confirm':
            target=tick.shop_tx.reserve_skill_confirm(self.run_id,tick.pending_skill['visit'],frame_file(tick.directory),
                tick.settings.shop_skill_mode,tick.settings.shop_reserve_coins,self.deployment_transaction.data,tick.plan['target'])
            self.note('shop_skill_confirm_intent',sinner=tick.shop_tx.data['pending']['skill']['sinner'],
                      price=tick.shop_tx.data['pending']['price'],target=target,input_sent=False)
        if tick.skill_question is not None and tick.plan.get('control_id') == 'shop.skill_question_confirm':
            target=tick.shop_tx.reserve_skill_question_confirm(self.run_id,tick.pending_skill['visit'],frame_file(tick.directory),
                                                          tick.plan['target'])
            self.note('shop_skill_question_confirm_intent',sinner=tick.shop_tx.data['pending']['skill']['sinner'],
                      price=tick.shop_tx.data['pending']['price'],target=target,input_sent=False)
        if tick.skill_chooser and tick.plan.get('control_id') == 'shop.skill_choice':
            selection=tick.shop_tx.reserve_skill_selection(self.run_id,tick.pending_skill['visit'],frame_file(tick.directory),
                tick.settings.shop_skill_mode,tick.settings.shop_reserve_coins,self.deployment_transaction.data,tick.plan['target'])
            self.note('shop_skill_selection_intent',selection=selection,confirm_authorized=False,input_sent=False)

    def _step_book_battle(self, tick):
        """Write down the battle's start with its team."""
        from ..common.storage import read_json,write_json
        from ..evidence.native_evidence import frame_reference
        from ..team.pre_battle_identity import DEPLOYMENT_SIZES, alias_index, deployment_roles, submitted_identities
        deployment=self.deployment_transaction.data
        deployment.pop('identity_witness',None)
        deployment['submit_pending']=True
        evidence=tick.state.get('identity_evidence')
        size=tuple(tick.record.get('size') or ())
        native=getattr(self,'run_recognition_direct',None)
        native_titles=(native is not None and tick.settings.shop_skill_mode!='off'
                       and self.locale=='en' and size in DEPLOYMENT_SIZES)
        resolved=(list(evidence['resolved']) if evidence is not None
                  and tick.state.get('identity_sha')==tick.record.get('image_sha256') else [])
        if resolved or native_titles:
            roles=deployment_roles(tick.record['ocr'],size)
            badges=(tick.team or {}).get('numbers') or ()
            caption_reads=[]
            try:
                proof,_=frame_reference(frame_file(tick.directory))
                if proof.png_sha256==tick.record.get('image_sha256'):
                    known={row['grid_slot'] for row in resolved if row.get('method')=='exact_alias'}
                    needed=[slot for slot,role in roles.items() if role=='frontline' and slot not in known]
                    if native_titles and needed and proof.size==size:
                        from ..team.deployment_identity_native import read_frontline_titles
                        from ..evidence.native_image_archive import read_png
                        try:
                            pixels=read_png(Path(proof.record_path).with_suffix('.png'))
                            if hashlib.sha256(pixels).hexdigest()==proof.png_sha256:
                                image=cv2.imdecode(np.frombuffer(pixels,dtype=np.uint8),cv2.IMREAD_COLOR)
                                index=read_json(ROOT/'assets/resource/base/identity-index.json')
                                recovered,caption_reads=read_frontline_titles(native,image,needed,alias_index(index,('en',)))
                                recovered_slots={row['grid_slot'] for row in recovered}
                                resolved=[row for row in resolved if row['grid_slot'] not in recovered_slots]+recovered
                        except (OSError,ValueError,TypeError,RuntimeError,cv2.error) as error:
                            self.note('deployment_caption_recovery_unavailable',reason=str(error),input_sent=False)
                    roster=submitted_identities(resolved,deployment['order'],badges,roles)
                    if roster:
                        deployment['identity_witness']=dict(roster=roster,record=proof.record_path,
                            json_sha256=proof.json_sha256,png_sha256=proof.png_sha256,caption_reads=caption_reads)
            except (OSError,ValueError,TypeError,RuntimeError,cv2.error) as error:
                self.note('deployment_identity_witness_unavailable',reason=str(error),input_sent=False)
        write_json(self.deployment_transaction.path,deployment)

    def _step_send(self, tick):
        """Send the one input this step planned."""
        tick.state.setdefault('clicks', {})[tick.page] = dict(reason=tick.plan.get('reason'), at=time.monotonic())
        from ..battle.battle_chrome import remember as remember_battle_spot
        remember_battle_spot(tick.state.setdefault('battle_spots', {}), tick.plan)
        tick.delay = random.randint(350, 750)
        if tick.plan['action'] == NODE:
            self._step_send_node(tick)
        elif tick.plan['action'] == SWIPE:
            self._step_send_drag(tick)
        else:
            decided = self._step_send_click(tick)
            if decided is not None:
                return decided
        self._step_sent(tick)
        return None

    def _step_send_node(self, tick):
        """A node of the pipeline does the pressing."""
        self.note('window_intent', page=tick.page, node=tick.plan['node'],
                  reason=tick.plan['reason'], delay_ms=tick.delay)
        if self.tasker is None:
            raise RuntimeError('a node plan needs a Maa tasker')
        self._act(tick.plan['node'])

    def _step_send_drag(self, tick):
        """Drag from inside the planned box to its target."""
        # A drag's start point is jittered inside its anchored box just like a click,
        # and its end point is jittered around the anchored pull target (``to`` is a
        # point, not a box); MuMu only ever sees Maa's simulated touch.
        start = inset_box(tuple(tick.plan['target']), .3)
        tick.point = (random.randint(start[0], start[0] + max(1, start[2])),
                 random.randint(start[1], start[1] + max(1, start[3])))
        target_x, target_y = (int(value) for value in tick.plan['to'])
        drop = (target_x + random.randint(-8, 8), target_y + random.randint(-8, 8))
        duration = int(tick.plan.get('duration_ms') or 600)
        self.note('window_intent', page=tick.page, target=list(tick.plan['target']),
                  reason=tick.plan['reason'], point=list(tick.point), swipe_to=list(drop),
                  duration_ms=duration, delay_ms=tick.delay)
        self.device.swipe(tick.point[0], tick.point[1], drop[0], drop[1], duration)

    def _step_send_click(self, tick):
        """Press near the middle of the planned box."""
        box = inset_box(tuple(tick.plan['target']), .3)
        x, y, w, h = box
        # A click lands near the box's centre, not anywhere inside it (D438).  The
        # battle's START dial accepts only its middle: frame `-205402` kept
        # `turn_submitted: false` across eight inputs with points drawn from the whole
        # 86x79 box, while one adb tap on the centre advanced the turn (diff 10.14).
        _jx = max(1, int(round(w * 0.15)))
        _jy = max(1, int(round(h * 0.15)))
        _cx, _cy = x + w // 2, y + h // 2
        tick.point = (random.randint(_cx - _jx, _cx + _jx),
                 random.randint(_cy - _jy, _cy + _jy))
        if map_dispatch.is_progress_action(tick.plan):
            tick.state['map_resume_attempted']=dict(frame=tick.record.get('frame'),
                image_sha256=tick.record.get('image_sha256'))
            self.note('map_resume_recovery_reserved',attempt=1,maximum=1,
                hypothesis=True,frame=tick.record.get('frame'),frame_ref=tick.record.get('frame_ref'),
                input_sent=False)
        self.note('window_intent', page=tick.page, target=list(tick.plan['target']),
                  reason=tick.plan['reason'], point=list(tick.point), delay_ms=tick.delay,
                  expect=list(tick.plan.get('expect') or []),
                  target_role=tick.plan.get('target_role'), control_id=tick.plan.get('control_id'))
        if tick.plan.get('reason') == 'the_saved_team_is_selected_on_the_board':
            # Bounded: a header that has not cycled in SELECT_TEAM_TRIES presses is a
            # page the loop cannot fix from here, and the window refuses it instead
            # (D117).  The count lives beside the page so leaving it forgets it.
            tick.state['preset_tries'] = int(tick.state.get('preset_tries') or 0) + 1
        # Inert: when the click went out, and how many events preceded it. A later
        # round can ask `click_trace.classify` with these two numbers; nothing here
        # changes what gets clicked or when the run stops.
        # The click a label can be earned from: this is where input actually goes
        # out. It used to be remembered only on the retry branch, so a run whose
        # clicks all worked recorded no click verdicts at all.
        if map_dispatch.is_node_action(tick.plan):
            decided = self._step_mark_node_click(tick)
            if decided is not None:
                return decided
        self._clicked_at = time.monotonic()
        self._notes_at_click = self._note_count
        # Bracket the dispatch in a side channel.  A native crash (`access violation
        # reading 0xFFFFFFFFFFFFFFFF`, evidence/runtime/packaged-mirror-20261023-044354)
        # says nothing about which call died, and the maafw log for that run shows the
        # controller destroyed in the same second with no pipeline failure before it.
        # This cannot go through `note()`: `step()` returns the last noted event and
        # every caller reads it, so an extra event would change that contract (that is
        # exactly what `db6c9ba` reverted).  A file the run grows line by line keeps the
        # event stream intact and still survives a hard crash.
        def _bracket(phase):
            try:
                with (Path(tick.directory) / 'input-bracket.jsonl').open('a', encoding='utf-8') as handle:
                    handle.write(json.dumps(dict(phase=phase, page=tick.page,
                                                 target=list(tick.point),
                                                 reason=tick.plan.get('reason')),
                                            ensure_ascii=False) + '\n')
            except OSError:
                pass
        _bracket('begin')
        if not map_dispatch.is_node_action(tick.plan) or self._map_click_allowed(tick.point):
            self.device.click(*tick.point)
            # A plan may name further presses for the same step (the rest of a
            # saved deployment order); they go out in order, one settle read after.
            for extra in (tick.plan.get('detail') or {}).get('then_points') or ():
                time.sleep(BURST_GAP)
                self.device.click(int(extra[0]), int(extra[1]))
                self.artifacts['clicks_sent'] += 1
            if tick.plan.get('control_id')=='resume.resume_button' and tick.state.get('map_resume_attempted'):
                tick.state['map_resume_return_pending']=True
            if tick.event_result_page:
                tick.state['event_result_dispatched']=True
        _bracket('end')
        return None

    def _step_mark_node_click(self, tick):
        """Keep the picture and the facts of a node click for its verdict."""
        # A click that has not been judged is judged before the loop is allowed to
        # choose a different target: every `superseded` row in
        # `evidence/runtime/packaged-mirror-20261025-070108` was written 0.0 s after
        # the re-plan, so the old click never got its read (18 clicks, 0 accepted).
        if tick.state.get('map_unjudged'):
            self._resolve_map_click(tick.page, observation=tick.record)
        if not self._map_click_allowed(tick.point):
            reason='map_target_outside_current_step'
            self.note('map_input_withheld',target=list(tick.plan['target']),point=list(tick.point),
                      reason=reason,input_sent=False)
            recovered=self._recover(tick.page,tick.state,{'reason':reason},tick.plan)
            if recovered is not None:return recovered
            stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,tick.plan,reason)
            return self._result(tick.page,None,False,stopped,done=True)
        reused_target, reused = pending_target(
            tick.state, tick.plan, tries=self.settings.map_tries)
        if reused and _far_apart(reused_target, tick.plan['target'], share=1.0):
            # A pending click may hold the loop back, but it may not rewrite a
            # different decision: measured on `-163457`, the intent [578,142] went out
            # as [1153,143] -- 575 px, three tiles, (D337).
            self.note('map_pending_target_replaced',
                      intent=[int(v) for v in tick.plan['target']],
                      pending=[int(v) for v in reused_target])
            reused = False
        if reused:
            tick.plan = dict(tick.plan, target=reused_target)
            self.note('map_click_reuses_its_pending_target', target=reused_target,
                      retries=tick.state.get('map_retries'))
        elif superseded_click(tick.state.get('map_pending'), tick.plan['target']):
            # Measured: 19 of 19 rejections recorded beside a map recovery were this
            # branch -- the loop replaced its own click before the page had time to
            # settle.  Counting that as the game's refusal lets our own re-planning
            # drive the refusal streak (which decides a suspended exploration), so a
            # click replaced inside MIN_SETTLE is recorded as superseded and the
            # streak is left alone.
            tick.waited = time.monotonic() - float(tick.state.get('_clicked_at') or 0.0)
            early = tick.waited < MIN_SETTLE
            # Both branches are superseded: the loop replaced its own target, so
            # the page staying on the map says nothing about whether the game took
            # the click (live `packaged-mirror-20261024-102349` re-read the board
            # after each node click and offered a different set). Only a set that
            # has not changed at all can speak for the game, so neither branch may
            # feed the refusal streak that decides a suspended exploration.
            self._map_verdict(target=tick.state['map_pending'], page=tick.page,
                      outcome='superseded',
                      frame=tick.state.pop('map_click_frame', None),
                      reason=('the_loop_replaced_this_click_before_it_could_settle'
                              if early else
                              'a_new_target_replaced_this_one_before_the_page_settled'))
            # A superseded click is a finished commitment: keeping it would hold the
            # next frame against a target this one already gave up on, which is how
            # `-193539` still alternated [1343,98] / [768,169] after D424c (D425).
            tick.state.pop('map_committed', None)
        tick.state['map_pending'] = list(tick.plan['target'])
        tick.state['map_pending_relative'] = map_dispatch.relative_destination(tick.record, tick.plan['target'])
        tick.state['map_pending_expect'] = list(tick.plan.get('expect') or [])
        # The decision that just went out is the commitment the next frames hold
        # to (D424).  It is cleared by the same retry budget that bounds the
        # pending click, so a target that never works still ends the map walk.
        tick.state['map_committed'] = list(tick.plan['target'])
        tick.state['map_acted_once'] = True
        tick.state['map_pending_kind'] = (self.state.get('map_candidate_kinds') or {}).get(
            box_key(tick.plan['target']))
        # The verdict below is only diagnosable if it names the frame it judged;
        # `getattr(self, 'frames', None)` read nothing because that attribute lives
        # on the journal, not on the Runner, so every verdict carried frame=None.
        # D185: the frame file is not always on disk (the runs that keep
        # pictures and the runs that do not differ), so a missing name is not
        # an exception -- the verdict says `None` and still names its step.
        kept = tick.record.get('frame') or frame_file(tick.directory)
        tick.state['map_click_frame'] = Path(kept).name if kept else None
        return None

    def _step_sent(self, tick):
        """The input is out: count it, and remember what was bought or clicked."""
        if page_vocabulary.is_battle_hud(tick.page) and tick.point is not None:
            # D103: the skill-detail overlay is opened by clicking a skill card and
            # closed by clicking the same card again. Measured over the retained
            # archive: 52 of 52 dismissals at the anchored empty-board point left the
            # page on `BATTLE_TIP`, so the toggle -- not the board -- is the way out.
            tick.state['battle_tip_from'] = [int(tick.point[0]), int(tick.point[1])]
        self.artifacts['clicks_sent'] += 1
        # When the input left, for the pause that follows a step: `interval` is the
        # spacing between the loop's own actions, and the settle reads after the
        # click are part of that spacing already (D93).
        self.artifacts['input_at'] = time.monotonic()
        self.artifacts['last_step_sent'] = True
        if tick.plan.get('reason') in ('buying_the_gift_the_gift_plan_asked_for',
                                  'spending_the_coins_this_visit_would_carry_out_on_the_shelf'):
            # The price is booked as spent the moment the click goes out: a purchase
            # the shop answers with its own question is still a purchase this run has
            # committed the currency to, and the next shop frame must not offer it
            # again after a refresh brings the same name back.
            bought = dict((tick.plan.get('detail') or {}), step=tick.state['step'],
                          frame=frame_file(tick.directory).name, point=None if tick.point is None else list(tick.point))
            self.note('shop_purchase_sent', gift=bought.get('name'), price=bought.get('price'),
                      why=bought.get('why'), currency=bought.get('currency'),
                      point=bought['point'],receipt_verified=False)
        elif tick.plan.get('reason') == 'refreshing_the_shelf_for_the_gift_the_plan_wants':
            tick.state['shop_refreshes']=tick.shop_tx.refreshes_used(self.run_id,tick.shop_tx.data['current_visit'])
            self.note('shop_shelf_refreshed', cost=(tick.plan.get('detail') or {}).get('cost'),
                      refreshes_used=tick.state['shop_refreshes'])
        elif tick.plan.get('control_id') == 'shop.confirm_purchase':
            self.note('shop_purchase_confirmed', point=None if tick.point is None else list(tick.point))
        elif tick.notice_ack is not None:
            # The notice's Confirm has gone out once.  The receipt is still unproven: only
            # the returning shelf's exact coin delta and complete offer list may clear it,
            # and no run state here may treat this click as payment.
            self.note('shop_notice_input_sent',target=list(tick.notice_ack),receipt_pending=True,
                      receipt_owner='returning_shelf_coin_delta_and_removed_offer')
        if map_dispatch.is_node_action(tick.plan) and tick.plan.get('target') is not None:
            # Whether or not the click opened anything, that spot has had its turn:
            # live run build/window-run76.json opened the same gift tray eight times
            # because a click that did open something was never remembered.
            tick.state['map_progress'].note_click(tick.plan['target'])
            if tick.state.get('map_pending') not in (None, list(tick.plan['target'])):
                # Two clicks planned before one page settled would leave the first one
                # unjudged, and an unjudged click cannot reach the refusal streak that
                # decides a suspended exploration (3 intents produced 1 verdict live).
                # Superseded, not rejected (D115): the board was re-read and offered a
                # different target, so the page staying on the map is not evidence about
                # this click. Counting it drove `map_refused_streak` to three off the
                # loop's own re-planning and sent a live run out of its exploration
                # (`packaged-mirror-20261024-102349`).
                self._map_verdict( target=tick.state['map_pending'], page=tick.page,
                          outcome='superseded', frame=tick.state.pop('map_click_frame', None),
                          reason='a_new_target_replaced_this_one_before_the_page_settled')
            tick.state['map_pending'] = list(tick.plan['target'])
            tick.state['map_pending_relative'] = map_dispatch.relative_destination(tick.record, tick.plan['target'])
            tick.state['map_pending_expect'] = list(tick.plan.get('expect') or [])
            tick.state['map_acted_once'] = True
            tick.state['map_pending_kind'] = (self.state.get('map_candidate_kinds') or {}).get(
                box_key(tick.plan['target']))
            kept = tick.record.get('frame') or frame_file(tick.directory)
            tick.state['map_click_frame'] = Path(kept).name if kept else None
        tick.entry.update(click_point=None if tick.point is None else list(tick.point), delay_ms=tick.delay)

    def _step_remember_turn(self, tick):
        """Remember which battle input went out."""
        # Remember which of the two battle intents went out, so a page that comes back
        # with the same turn can be answered with the other one instead of a repeat.
        if tick.page in ('BATTLE_HUD','BATTLE_PLANNING'):
            if str(tick.plan.get('reason', '')).endswith('_is_the_proven_auto_assign_control'):
                self.state['assign_signature'] = self.state.get('turn_signature')
            if tick.plan.get('speed'):
                # The press either opened the selector (its MAX is pressed on the next
                # read) or chose MAX. At most three presses a battle: a selector that
                # will not answer must not hold the fight up.
                tick.state['battle_speed_presses'] = int(tick.state.get('battle_speed_presses') or 0) + 1
                if not tick.state.pop('battle_speed_opening', False) or tick.state['battle_speed_presses'] >= 3:
                    tick.state['battle_speed']='on'
            if str(tick.plan.get('reason','')).endswith('_is_the_proven_auto_assign_control'):
                # An assign that follows a submit is the pair the board may not answer:
                # neither the turn caption nor the frame can say whether it advanced
                # (D112), so this count is the only bound on repeating the pair.
                if tick.state.get('battle_previous')=='submit':
                    tick.state['battle_pairs']=int(tick.state.get('battle_pairs') or 0)+1
                tick.state['battle_previous']='assign'
                tick.state['battle_assigns']=int(tick.state.get('battle_assigns') or 0)+1
        else:
            tick.state['battle_previous']=None
            tick.state['battle_assigns']=0
            tick.state['battle_pairs']=0
        if tick.plan.get('reason')=='start_button_submits_the_assigned_turn':
            tick.state['battle_previous']='submit'
            tick.state['battle_assigns']=0
            # All twelve sinners can animate for longer than the ordinary page
            # read budget. Wait at most two minutes after the submitted turn;
            # this does not send another START or manufacture a HUD identity.
            tick.state['turn_wait_until']=time.monotonic()+120
            # The page name cannot tell a submitted turn from an ignored one: the plan's
            # `expect` holds BATTLE_HUD, BATTLE_PLANNING and UNKNOWN, so the page coming
            # back looking like itself is "success" either way, and `advance` is False on
            # this plan so the swallowed-click detector at the end of this method can never
            # fire.  The HUD's own turn counter is the only fact that separates the two,
            # and it is read every frame, so remember it here and judge it on the next one.
            if submit_was_ignored(tick.state.get('submit_turn'),tick.record.get('turn'),
                    time.monotonic()-float(tick.state.get('submit_turn_at') or 0)):
                # Submitting again from the same turn number is the measured stall: the
                # previous submit was ignored.  This sends nothing and changes no page; it
                # only makes the stall a recorded fact instead of a silent one.
                ignored=tick.state.setdefault('submit_ignored',{})
                tick.key=str(tick.record.get('turn')).strip()
                ignored[tick.key]=ignored.get(tick.key,0)+1
                self.note('battle_submit_not_accepted',turn=tick.record.get('turn'),
                          waited_s=round(time.monotonic()-float(tick.state.get('submit_turn_at') or 0),1),
                          attempts=ignored[tick.key],
                          reason='the_hud_turn_did_not_change_after_the_submit')
                if ignored[tick.key]>=SUBMIT_IGNORED_ATTEMPTS:
                    # Three submits from one turn is not a slow animation: the board is
                    # refusing the click.  Stop feeding it and let the cell that watches
                    # for stalled progress take the page over, so this ends in a recovery
                    # attempt with a recorded cause instead of an unbounded re-click loop.
                    self.note('battle_submit_ignored_repeatedly',turn=tick.record.get('turn'),
                              attempts=ignored[tick.key],
                              reason='the_board_refused_three_submits_of_the_same_turn')
                    tick.state['turn_wait_until']=0.0
            tick.state['submit_turn']=tick.record.get('turn')
            tick.state['submit_turn_at']=time.monotonic()

    def _step_confirm(self, tick):
        """Look until the page answers the input, and write the step's result."""
        time.sleep(tick.delay / 1000)
        self._step_await_answer(tick)
        if tick.page=='DUNGEON_TEAM' and tick.settled_page!='DUNGEON_TEAM':tick.state['entry_reconciled']=False
        tick.entry.update(page_after=tick.settled_page, settled=tick.settled,
                     scene_after=tick.settled['scene'],
                     reads_failed=tick.reads_failed)
        if tick.settled_page not in (None, 'MAP', 'UNKNOWN'):
            # The step landed off the map, so this map visit is over and its spots may
            # be walked again when the page comes back: live window build/
            # window-run-continue-4.json returned from the event behind the "?" node to
            # the same map, where that node was still the forward step.
            tick.state['map_progress'].leave()
        tick.entry.update(step_result(tick.plan, sent=True, before=tick.page, after=tick.settled_page,
                                 page=tick.settled_page,
                                 frame_changed=(tick.settled.get('image_sha256')
                                                not in (None, tick.before_sha))))
        if not (tick.plan.get('expect') or ()):
            # The input just sent states no successor set, so `step_result` above could
            # only ever agree: for these words (28 at 2026-10-23, declared in
            # `pages.PLANS_WITHOUT_PROOF`) a swallowed tap and a landed one look the
            # same until the run wedges.  Journal every one of them -- with the page it
            # was sent on and the word that justified it -- so a later round can measure
            # how often they land instead of guessing a successor set.
            self.note('input_without_a_proof', page=tick.page, reason=tick.plan.get('reason'),
                      target=tick.plan.get('target') or tick.plan.get('node'))
        if tick.page=='MAP' and tick.settled_page=='UNKNOWN':
            tick.entry.update(passed=False,reason='map_successor_unidentified_after_wait')

    def _step_await_answer(self, tick):
        """Look at the page after the input until it answers, or the looks run out."""
        tick.settled, tick.settled_page = None, None
        tick.before_sha = tick.record.get('image_sha256')
        # The floor theme pack is pulled down into the floor and the game answers with a
        # black loading frame before the map is drawn, so that one step reads its
        # successor on the unknown budget instead of the ordinary settle rounds. Live
        # evidence/runtime/window-20261012-021508: the drag was sent at 02:17:11 and
        # frame-0020 (02:17:13) is that empty frame with no text at all, while the next
        # live probe found the game already on MAP — so the run had stopped on a page
        # that was merely still loading.
        patient = tick.plan.get('reason') == 'the_floor_theme_pack_is_pulled_down_to_be_taken'
        settle_budget = max(1, tick.settings.unknown_rounds if patient else
                            min(6,tick.settings.unknown_rounds) if tick.page=='MAP' else tick.settings.rounds)
        # A plan may say how much confirmation its input needs.  A mode toggle changes the
        # board's selection and not the page, so the settle rounds after it read the same
        # frame; the plan's own bound is a ceiling on the page budget, never a raise
        # (live `packaged-mirror-20261024-082246`, D108).
        settle_budget = min(settle_budget, max(1, int(tick.plan.get('settle_rounds') or settle_budget)))
        from ..gifts.floor_gift_transaction import refusal_fade_rounds, refusal_page_still_fading
        settle_budget = max(settle_budget, refusal_fade_rounds(tick.plan.get('reason')))
        map_successor_reads=0
        unreadable_rounds=0      # consecutive failed reads: what the small budget counts
        tick.reads_failed=0           # how many this step lost, for the step record
        for index in range(settle_budget):
            if index:
                time.sleep(tick.settings.interval)
            # The read after an input is the one that wedged: name it in the breadcrumb
            # the watchdog writes down, so a silent stop says *this* call and not "observe".
            try:
                tick.settled = self._observe(phase='settle')
            except ReadNeverReturned as error:
                # D59: the input is already out, so ending the step here would forfeit a
                # run whose click has landed.  This round produced no frame; the page is
                # unreadable for this round only, and both the settle budget and the run
                # deadline still bound how many rounds that can happen.
                #
                # D60: they are not the same bound.  The page budget counts rounds that
                # produced a frame and did not change it; a read that never came back is
                # a device event, and a device that failed once usually fails again -- at
                # the read window, thirty patient rounds is nine hundred seconds of a
                # four hundred second budget.  A frame that is only still loading answers
                # within a round or two, so this budget stays small and counts *consecutive*
                # failures: a round that read something clears it.
                unreadable_rounds=unreadable_rounds+1
                tick.reads_failed=tick.reads_failed+1
                reading=self.artifacts.get('reading') or {}
                self.note('settle_read_never_returned', page=tick.page, round=index + 1,
                          reason=error.reason, detail=str(error)[:160],
                          seconds=reading.get('lasted_seconds'),
                          limit_seconds=reading.get('limit_seconds'),
                          consecutive=unreadable_rounds, reads_failed=tick.reads_failed,
                          budget=tick.settings.unreadable_rounds)
                tick.settled = self._unreadable_frame(tick.before_sha)
                tick.settled_page = 'UNKNOWN'
                if unreadable_rounds > tick.settings.unreadable_rounds:
                    # The step stops asking and leaves the page unreadable, which the
                    # unknown budget already owns; this is not an ending.
                    break
                continue
            unreadable_rounds=0
            tick.settled_page = resolve_scene(self.registry, tick.directory, tick.settled)
            if tick.page=='MAP' and tick.settled_page in ('MAP','UNKNOWN'):
                # A fading map or hover animation is not an opened node.
                map_successor_reads=map_successor_reads+1 if tick.settled_page=='MAP' else 0
                # D184: one read is enough to know the page kept its name.  The second
                # read used to prove "not a fading map", but the click's own verdict is
                # settled by the *next* step's read since D76 (`_resolve_map_click`), so
                # the in-step second read bought nothing and cost one observer call per
                # map input -- 115 of them in the 106 current-era runs.
                if map_successor_reads>=1:break  # The map kept its name: hand the verdict on.
                continue
            if patient and tick.settled_page=='MAP':
                from .theme_vision import ThemeCatalog
                header=map_header([Text(t['text'],tuple(t['box']),t['score']) for t in tick.settled.get('ocr',[])],tick.settled.get('size') or (1920,1080))
                if not self.theme_transaction.matches(self.run_id,header,ThemeCatalog(ROOT/'assets/resource/base')):
                    self.note('theme_successor_read_retry',attempt=index+1,input_sent=False,
                              expected=self.theme_transaction.data['pending'])
                    continue
            if refusal_page_still_fading(tick.plan.get('reason'), tick.settled_page):
                self.note('floor_gift_refusal_page_fading', round=index + 1, frame=tick.settled.get('frame'),
                          input_sent=False)
                continue
            if tick.settled_page not in (tick.page, 'UNKNOWN'):
                break
            # A tutorial card keeps the same page label but changes the pixels, so a
            # changed frame is the only evidence that the click landed.
            # Select can first show CONNECTING on the same gift offer. That pixel
            # change is not a named GET receipt; spend the remaining read-only
            # settle rounds without sending Select again.
            awaiting_gift_receipt = tick.plan.get('reason') == 'select_takes_the_picked_floor_gifts'
            # The pixel rule is about the page the run came from keeping its label; a
            # changed frame on a page it cannot name is a page still loading, not a
            # landed successor, so waiting continues under the budget above (the floor
            # theme pull answers with exactly that empty frame).
            if (not awaiting_gift_receipt and not patient
                    and tick.settled_page == tick.page
                    and tick.settled.get('image_sha256') not in (None, tick.before_sha)):
                break

    def _step_book_outcome(self, tick):
        """Book what the answer proves."""
        self._step_book_picks(tick)
        self._step_book_receipts(tick)
        decided = self._step_book_team(tick)
        if decided is not None:
            return decided
        self._step_book_progress(tick)
        return None

    def _step_book_picks(self, tick):
        """Graces, starting gifts and floor gifts."""
        if tick.page=='STAR_GRACES' and (tick.plan.get('detail') or {}).get('card') and tick.transaction is not None:
            try:
                observed=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.settled.get('ocr',[])]
                after_available=available_starlight(observed,tick.settled.get('size') or (1920,1080))
                for attempt in range(1,4):
                    if after_available is not None or tick.settled_page!='STAR_GRACES':break
                    self.note('grace_successor_balance_read_retry',attempt=attempt,input_sent=False,
                              pending_card=tick.transaction.data['pending']['card'])
                    tick.settled=self._observe();tick.settled_page=tick.settled.get('scene')
                    observed=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.settled.get('ocr',[])]
                    after_available=available_starlight(observed,tick.settled.get('size') or (1920,1080))
                    tick.entry.update(settled=tick.settled,page_after=tick.settled_page,scene_after=tick.settled_page)
                if tick.settled_page!='STAR_GRACES':raise ValueError('Grace purchase left selection unexpectedly')
                if after_available is None and tick.transaction.is_zero_expected():
                    # The purchase spent everything, so the counter is a lone zero that only
                    # reads weakly. Book it when two separate observations both show zero
                    # and nothing else in the counter's place. No input is sent.
                    from .grace_vision import zero_successor
                    proof=zero_successor(tick.settled,self._observe)
                    self.note('grace_zero_balance_corroborated',first=proof['first'],
                              second=proof['second'],input_sent=False,
                              pending_card=tick.transaction.data['pending']['card'])
                    tick.settled=proof['settled'];tick.settled_page=tick.settled.get('scene')
                    tick.entry.update(settled=tick.settled,page_after=tick.settled_page,scene_after=tick.settled_page)
                    if not proof['on_page']:
                        raise ValueError('Grace purchase left selection unexpectedly')
                    if proof['zero']:after_available=0
                tick.transaction.observe(after_available,frame_file(tick.directory))
            except ValueError as error:
                tick.entry.update(passed=False,reason=str(error),stopped='unverified_grace_purchase')
        if tick.page=='INITIAL_GIFTS' and (tick.initial or {}).get('gift'):
            try:
                from ..gifts import initial_gifts
                post_records=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.settled.get('ocr',[])]
                post_count=initial_gifts.counter(post_records,tick.settled.get('size') or (1920,1080))
                post_image,_=latest_frame(tick.directory)
                self.initial_transaction.observe(post_count,initial_gifts.selected_rows(post_image),frame_file(tick.directory))
            except ValueError as error:
                tick.entry.update(passed=False,reason=str(error),stopped='unverified_initial_gift_selection')
        if tick.page=='GIFT_PICK' and (tick.gift or {}).get('title'):
            try:
                self._book_floor_pick(tick.settled,tick.settled_page,tick.directory,tick.entry)
            except ValueError as error:
                tick.entry.update(passed=False,reason=str(error),stopped='unverified_floor_gift_selection')
        if tick.plan.get('reason')=='select_takes_the_picked_floor_gifts':
            from ..gifts import initial_gifts
            post_records=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.settled.get('ocr',[])]
            title=initial_gifts.receipt_name(post_records,tick.settled.get('size') or (1920,1080))
            # The press is proven by the notice page and its own name plate, not by the
            # plate agreeing with the run's picks: live run pi-20261014-072228 pressed
            # 'Select 2/2' for 'Prejudice'/'Uncapped Defibrilator' and the device answered
            # 'Dark Vestige'. The receipt stage keeps that name as a labelled substitution;
            # refusing it here is what stopped the run after the press had already landed.
            if not (tick.settled_page=='GIFT_GET' and bool(title)
                    and self.floor_gift_transaction.notice_matches_a_pick(title)):
                tick.entry.update(passed=False,reason='floor_gift_commit_receipt_not_proven',stopped='unverified_floor_gift_commit')
            elif not any(initial_gifts.same_name(title,n) for n in self.floor_gift_transaction.data['selected']):
                self.note('floor_gift_notice_outside_selection',printed=title,
                          selected=list(self.floor_gift_transaction.data['selected']),
                          successor=str(frame_file(tick.directory)),input_sent=False)
        if tick.plan.get('reason') in ('refuse_proven_owned_single_free_gift','confirm_proven_owned_gift_refusal'):
            try:
                from ..gifts.floor_gift_transaction import refusal_confirm_target, refusal_map_floor
                from .theme_vision import ThemeCatalog
                map_floor,floor_source=refusal_map_floor(tick.settled_page,tick.settled,self.theme_transaction,self.run_id,
                                                         lambda:ThemeCatalog(ROOT/'assets/resource/base'))
                if floor_source:
                    self.note('floor_gift_refusal_map_floor_from_pack',pack=tick.settled.get('pack'),
                              floor=map_floor,input_sent=False)
                self.floor_gift_transaction.observe_refusal(tick.settled_page,frame_file(tick.directory),
                    map_floor=map_floor,
                    next_reward_offer=unselected_reward_successor(tick.settled) if tick.settled_page=='REWARD_CARD' else None,
                    confirm_question=refusal_confirm_target(tick.settled) is not None)
            except ValueError as error:
                tick.entry.update(passed=False,reason=str(error),stopped='unverified_floor_gift_refusal')

    def _step_book_receipts(self, tick):
        """Gift receipts, the Hard switch and the theme pack."""
        if tick.floor_receipt:
            title=next_free=next_reward=None
            from ..gifts import initial_gifts
            try:
                post_records=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.settled.get('ocr',[])]
                title=initial_gifts.receipt_name(post_records,tick.settled.get('size') or (1920,1080))
                next_free,next_reward=self._receipt_successor_offers(tick.settled,tick.settled_page,tick.directory)
                label=self.floor_gift_transaction.observe_receipt(tick.settled_page,title,frame_file(tick.directory),
                    next_free_offer=next_free,
                    next_reward_offer=next_reward)
                if label:
                    # The page answered the pick with a different gift. Keep what the
                    # device printed as a labelled observation instead of a silent guess.
                    self.note('floor_gift_receipt_substituted',expected=label['expected'],
                              printed=label['printed'],expected_owned=label['expected_owned'],
                              successor=label['proof'],input_sent=False)
            except ValueError as error:
                # Re-read twice, try the reading seen most often, then go on (player,
                # 2026-12-10): a mismatch no longer stops the run.
                from ..gifts.floor_gift_transaction import majority_title
                titles=[title]
                for attempt in range(MISMATCH_REREADS):
                    again=self._observe()
                    again_records=[Text(t['text'],tuple(t['box']),t['score']) for t in again.get('ocr',[])]
                    titles.append(initial_gifts.receipt_name(again_records,again.get('size') or (1920,1080)))
                    self.note('mismatch_reread',page=tick.settled_page,reason=str(error),attempt=attempt+1,
                              read=titles[-1],input_sent=False)
                chosen=majority_title(titles)
                try:
                    self.floor_gift_transaction.observe_receipt(tick.settled_page,chosen,frame_file(tick.directory),
                        next_free_offer=next_free,next_reward_offer=next_reward)
                    self.note('mismatch_resolved_by_majority',reason=str(error),reads=titles,chosen=chosen,
                              input_sent=False)
                except ValueError as again_error:
                    booked=self.floor_gift_transaction.accept_unproven_receipt(
                        tick.settled_page,chosen,frame_file(tick.directory),str(again_error))
                    self.note('mismatch_accepted_and_continued',reason=str(again_error),reads=titles,
                              chosen=chosen,booked=booked,input_sent=False)
        if tick.page=='GIFT_GET' and tick.state.get('initial_receipt'):
            from ..gifts import initial_gifts
            from ..common.storage import write_json
            post_records=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.settled.get('ocr',[])]
            post_title=initial_gifts.receipt_name(post_records,tick.settled.get('size') or (1920,1080))
            current=tick.state['initial_receipt']['title']
            successor=(tick.settled_page in ('GIFT_SEARCH','THEME_PACKS','MAP') or
                       (tick.settled_page=='GIFT_GET' and post_title and not initial_gifts.same_name(post_title,current)))
            if successor:
                tick.d=self.initial_transaction.data
                tick.d.setdefault('acknowledged',[]).append(dict(title=current,receipt=tick.state['initial_receipt']['proof'],successor=str(frame_file(tick.directory))))
                tick.d['receipt_pending']=None;write_json(self.initial_transaction.path,tick.d)
                tick.state['initial_receipt']=None
            else:
                # Not proven: re-read twice, then book it and go on (player, 2026-12-10).
                reads=[post_title]
                for attempt in range(MISMATCH_REREADS):
                    again=self._observe()
                    again_page=again.get('scene')
                    again_title=initial_gifts.receipt_name(
                        [Text(t['text'],tuple(t['box']),t['score']) for t in again.get('ocr',[])],
                        again.get('size') or (1920,1080))
                    reads.append(again_title)
                    self.note('mismatch_reread',page=again_page,reason='initial_gift_receipt_successor_not_proven',
                              attempt=attempt+1,read=again_title,input_sent=False)
                    if (again_page in ('GIFT_SEARCH','THEME_PACKS','MAP') or
                            (again_page=='GIFT_GET' and again_title and not initial_gifts.same_name(again_title,current))):
                        break
                tick.d=self.initial_transaction.data
                tick.d.setdefault('acknowledged',[]).append(dict(title=current,receipt=tick.state['initial_receipt']['proof'],
                    successor=str(frame_file(tick.directory)),accepted_unproven=dict(reads=reads)))
                tick.d['receipt_pending']=None;write_json(self.initial_transaction.path,tick.d)
                tick.state['initial_receipt']=None
                self.note('mismatch_accepted_and_continued',reason='initial_gift_receipt_successor_not_proven',
                          reads=reads,input_sent=False)
        if tick.plan.get('reason')=='enable_hard_on_proven_floor_one' and not self._hard_switch_landed(tick.settled,tick.directory,tick.entry):
            tick.entry.update(passed=False,reason='hard_switch_successor_not_proven',stopped='unverified_hard_switch')
        if tick.plan.get('reason')=='the_floor_theme_pack_is_pulled_down_to_be_taken':
            from .theme_vision import ThemeCatalog
            tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.settled.get('ocr',[])]
            try:
                self.theme_transaction.observe(self.run_id,map_header(tick.texts,tick.settled.get('size') or (1920,1080)),
                                               ThemeCatalog(ROOT/'assets/resource/base'),frame_file(tick.directory))
            except ValueError as error:
                tick.entry.update(passed=False,reason=str(error),stopped='unverified_theme_drag')

    def _step_book_team(self, tick):
        """The team order, the start of a battle and the run's own record."""
        if ((tick.page=='PRE_BATTLE_TEAM' and tick.plan.get('reason') in ('clear_inherited_participant_order_before_saved_deployment','team_card_joins_the_next_unpicked_identity'))
                or tick.plan.get('reason')=='confirm_pending_deployment_reset_once'):
            try:
                post_records=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.settled.get('ocr',[])]
                if not (tick.plan['reason']=='clear_inherited_participant_order_before_saved_deployment' and tick.settled_page=='DEPLOYMENT_RESET'):
                    size=tick.settled.get('size') or (1920,1080)
                    from ..battle.party_vision import deployment_count
                    post_image,_=latest_frame(tick.directory)
                    tick.count=deployment_count(post_records,size,
                                           run_direct=getattr(self,'run_recognition_direct',None),
                                           image=post_image)
                    if tick.count is None:
                        retry=self._unread_deployment_retry(tick.state,tick.page,tick.plan.get('reason'))
                        if retry is not None:
                            return retry
                    pending=self.deployment_transaction.data.get('pending') or {}
                    burst=pending.get('then')
                    if burst and tick.count is not None and tuple(tick.count)!=(pending['before']+1+len(burst),pending['capacity']):
                        # Fewer cards than pressed: the next read of the page books the
                        # ones its card states show (DeploymentTransaction.observe_burst).
                        self.note('deployment_burst_short',pressed=[pending['card']]+list(burst),
                                  participants=list(tick.count),input_sent=False)
                    else:
                        self.deployment_transaction.observe(tick.count)
                    if tick.plan['reason']=='team_card_joins_the_next_unpicked_identity' and not self.deployment_transaction.data.get('pending'):
                        from ..team.deployment_evidence import selection_commit
                        try:
                            before_path=Path(tick.directory)/(Path(tick.record['frame']).stem+'.json')
                            after_path=Path(tick.directory)/(Path(tick.settled['frame']).stem+'.json')
                            deployment=self.deployment_transaction.data
                            commit=selection_commit(before_path,after_path,self.run_id,
                                deployment['order'],deployment['sequence'])
                        except (OSError,ValueError,KeyError,TypeError) as error:
                            self.note('deployment_diagnostic_commit_unavailable',error=str(error),input_sent=False)
                        else:self.note('deployment_selection_committed',commit=commit,input_sent=False)
                    tick.state['deployment_read_attempts']=0
            except ValueError as error:tick.entry.update(passed=False,reason=str(error),stopped='unverified_deployment_input')
        if tick.plan.get('reason')=='battle_button_submits_the_team' and self.deployment_transaction is not None:
            from ..common.storage import write_json
            submitted = tick.settled_page in ('BATTLE_HUD','DEPLOYMENT')
            self.deployment_transaction.data['submitted'] = submitted
            self.deployment_transaction.data['submit_pending'] = not submitted
            write_json(self.deployment_transaction.path,self.deployment_transaction.data)
        if self.store is not None and tick.entry['passed']:
            # Every completed step is offered to the ledger; only the page that proves
            # an event (a floor's map, the run summary, the reward modal's Confirm, the
            # loadout Confirm) settles one -- and a page may settle two, in order.
            ledger = [] if page_vocabulary.is_run_summary(tick.page) else record_ledger_event(
                self.store, self.run_id, tick.directory, tick.page, tick.plan,
                tick.state['floor_now'], self.journal, collect_learning=False)
            if ledger:
                tick.entry['ledger_events'] = [dict(kind=event.kind, floor=event.floor)
                                          for event in ledger]
                if any(event.kind in ('final_victory', 'reward_received')
                       for event in ledger):
                    # This run reached its payout, so the weekly-bonus question that
                    # follows the claim may spend one. Only three exist per week and they
                    # do not carry over, so a run that was given up asks the other way
                    # round and keeps them.
                    tick.state['run_settled_itself'] = True
            # An expired session is not a completion: the game threw the run away and
            # this Confirm claims what it left behind, so the run is filed as abandoned
            # and the rotation stays on the same team.
            expired = expire(self.store, page=tick.page, reason=tick.plan.get('reason'),
                             proof=frame_file(tick.directory),
                             on_event=lambda run: self.note(
                                 'run_expired', run=run.get('id'),
                                 evidence=str(frame_file(tick.directory))))
            if expired is not None:
                tick.entry['ledger_expired'] = expired.get('id')
                tick.state['run_settled_itself'] = False
            # A run the game no longer holds is filed too: the loadout picker is only
            # drawn for a new dungeon, so seeing it while the ledger still calls a run
            # active means that run ended without a receipt and the ledger would
            # otherwise never open the next one.
            # The player's own number of complete runs. This window keeps walking into the
            # next run -- every scope pays from its own budget -- until the launch has
            # delivered what it was asked for, and only then hands control back.
            reached = self._run_count_reached()
            if reached is not None:
                tick.entry['reason'] = 'run_count_reached'
                tick.entry['stopped'] = 'run_count_reached'
                tick.entry['verified_runs'] = reached
                self.artifacts['run_count'] = reached
                self.note('run_count_reached', **reached)
                result = self._result(tick.page, tick.plan.get('target'), True, 'run_count_reached',
                                      done=True)
                # ``_result`` reads the last appended step, and this step's record is
                # appended after the ledger block, so the stop names itself here.
                result['reason'] = 'run_count_reached'
                result['verified_runs'] = reached
                return result
        return None

    def _step_book_progress(self, tick):
        """Retries, cards and an answer nobody expected."""
        tick.detail = tick.plan.get('detail') or {}
        if tick.entry['passed'] and tick.detail.get('slot'):
            # The loadout slot has been sent; the next step on this page must fall
            # through to Confirm instead of pressing the same slot again.
            tick.state['team_slot_picked'] = tick.detail['slot']
        if tick.entry['passed'] and tick.plan.get('reason') == 'the_wiped_stage_is_picked_for_a_retry':
            # The retry row is highlighted; the next step on this dialog sends its own
            # Confirm, and no further row is picked.
            tick.state['defeat_row_sent'] = True
        if tick.entry['passed'] and tick.plan.get('defeat_accept'):
            # The accept row is highlighted and the next step on this dialog sends its
            # Confirm; after that Confirm nothing more is owed here.
            tick.state['defeat_accept_sent'] = tick.plan['defeat_accept'] == 'row'
        if tick.entry['passed'] and tick.plan.get('reason') == 'the_retry_is_confirmed_and_the_stage_starts_over':
            # One retry is now committed; the budget counts finished retries.
            tick.state['defeat_attempts'] += 1
            tick.state['defeat_row_sent'] = False
        if tick.entry['passed'] and tick.detail.get('card'):
            # That grace is paid for; the next step buys the next affordable card.
            tick.state['grace_bought'].add(tick.detail['card'])
        if not tick.entry['passed'] and tick.entry['reason'] == 'unexpected_successor':
            # Live run build/window-run36 pressed To Battle! on a full 12/12 team page,
            # and the settle loop still read PRE_BATTLE_TEAM while the game had already
            # moved into the battle: the successor arrives after the transition, so one
            # more observation decides whether the input was swallowed or the frame was
            # merely early. No second input is sent.
            time.sleep(tick.settings.interval)
            late = self._observe()
            late_page = resolve_scene(self.registry, tick.directory, late)
            if late_page != tick.page:
                tick.entry.update(page_after=late_page, settled=late,
                             scene_after=late['scene'], late_observation=True)
                tick.entry.update(step_result(tick.plan, sent=True, before=tick.page, after=late_page,
                                         page=late_page,
                                         frame_changed=(late.get('image_sha256')
                                                        not in (None, tick.before_sha))))
                if tick.page=='MAP' and late_page=='UNKNOWN':
                    tick.entry.update(passed=False,reason='map_successor_unidentified_after_wait')
                elif tick.page=='MAP':
                    # 点完之后到了**另一页**（商店、礼物、事件…）：那是前进，不是失败（D363）。
                    # 之前的判定把它当 `unexpected_successor` 直接收场，正是“路径失败就停”
                    # 最典型的一种：地图上唯一合法输入把运行带到了下一页，而循环说“不像我猜的”。
                    tick.entry.update(passed=True,reason='the_map_moved_the_run_to_another_page')
                    self.note('map_successor_elsewhere', from_page=tick.page, to=late_page)
        if self.store is not None and not tick.settings.observe_only:
            if settle_entry_successor(self.store,self.run_id,
                    page=tick.entry.get('page_after') or tick.page,proof=frame_file(tick.directory)):
                self.note('entry_successor_observed',page=tick.entry.get('page_after') or tick.page,input_sent=False)

    def _step_not_passed(self, tick):
        """The page did not answer as planned: try again, or stop with the reason."""
        decided = self._step_retry_or_stop(tick)
        if decided is not None:
            return decided
        return self._step_refused_node(tick)

    def _step_retry_or_stop(self, tick):
        """Whether this input may be tried once more."""
        # The map fades in and out between nodes, so an observation caught mid-fade
        # carries no candidate at all (live build/window-run75.json step26 refused on
        # exactly such a frame while the next one had the shop node again). Waiting a
        # round is the whole fix, and map_attempts still bounds it.
        no_candidate = tick.plan.get('reason') == 'no_candidate_node_observed'
        # A click whose plan declared `advance` with an ANY expectation has already
        # said that this input must change something: the page stays and the pixels
        # do not move, so the input was swallowed rather than merely early. On an
        # emulator the usual cause is an input channel that fell back to `adb shell
        # input tap` (the controller reports success and the game ignores the tap),
        # so the page is re-read and the plan retried a bounded number of times
        # instead of ending the whole run on the first swallowed tap.
        swallowed = (tick.entry.get('reason') == 'unexpected_successor'
                     and tick.plan.get('action') == CLICK
                     and tick.plan.get('advance')
                     and ANY in (tick.plan.get('expect') or [])
                     and tick.plan.get('target') is not None
                     and tick.state['swallowed_attempts'] + 1 < max(1, tick.settings.page_tries))
        if swallowed:
            tick.state['swallowed_attempts'] += 1
            tick.entry['handled_retry']=True
            tick.entry['stopped'] = 'click_was_swallowed_by_the_game'
            self.note('window_click_swallowed', page=tick.page, target=list(tick.plan['target']),
                      attempt=tick.state['swallowed_attempts'], reason=tick.plan.get('reason'),
                      input_helpers=self.input_helper_line())
            time.sleep(tick.settings.interval)
            return self._result(tick.page, tick.plan.get('target'), True, None, waiting=True)
        left = self._shop_leave_swallowed(tick.page, tick.plan, tick.entry)
        if left is not None:
            return left
        retryable = (tick.page == 'MAP' and tick.settled_page in ('MAP', 'UNKNOWN')
                     and (tick.plan.get('target') is not None or no_candidate)
                     and tick.state['map_attempts'] + 1 < max(1, tick.settings.map_tries))
        zoomed = (self._map_zoom_once(tick.page, tick.state, tick.entry, tick.plan)
                  if tick.page == 'MAP' and tick.settled_page in ('MAP', 'UNKNOWN') else None)
        if zoomed is not None:
            return zoomed
        # Count every attempt at this page, not only the ones that were allowed to
        # retry: with `map_tries: 1` the retry arm is unreachable, so counting inside
        # it left `map_attempts` at 0 forever and the ladder was the only consumer.
        tick.state['map_attempts'] += 1
        # 地图上点了一格、页面**没动**：这不是“去了别的页”，而是一次没被接受的输入。
        # 之前它落到 `done=True`，run 当场收场——第一层就是这么一次次结束的（D366）。
        # 有界重试，预算仍是 `map_tries`。
        stuck_on_map = (tick.entry.get('reason') == 'unexpected_successor'
                        and tick.page == 'MAP'
                        and tick.plan.get('action') == CLICK)
        if stuck_on_map and tick.state['map_attempts'] + 1 < max(1, tick.settings.map_tries):
            tick.state['map_attempts'] += 1
            tick.entry['handled_retry'] = True
            tick.entry['stopped'] = 'the_map_click_did_not_move_the_run'
            self.note('map_click_did_not_move_the_run', target=list(tick.plan.get('target') or []),
                      attempt=tick.state['map_attempts'], tries=tick.settings.map_tries)
            time.sleep(tick.settings.interval)
            return self._result(tick.page, tick.plan.get('target'), True, None, waiting=True)
        if not retryable:
            # 数字先落地，再谈改条件（D367）：停止原因在两个分支之间摆动时，
            # 只看 reason 分不清是“预算用尽”还是“压根没进重试”。
            self.note('map_run_ending', reason=tick.entry.get('reason'), page=tick.page,
                      settled_page=tick.settled_page, map_attempts=tick.state['map_attempts'],
                      map_tries=max(1, tick.settings.map_tries),
                      had_target=tick.plan.get('target') is not None,
                      plan_reason=tick.plan.get('reason'),
                      page_tries=max(1, tick.settings.page_tries))
            recovered = self._recover(tick.page, tick.state, tick.entry, tick.plan)
            if recovered is not None:
                return recovered
            tick.entry['stopped'] = tick.entry['reason']
            return self._result(tick.page, tick.plan.get('target'), True, tick.entry['stopped'],
                                done=True)
        tick.entry['handled_retry']=True
        tick.state['navigation_probe_pending']=True
        if no_candidate:
            # A frame with no candidate is not the same failure as a floor that
            # refused every click. Live evidence/runtime/packaged-mirror-
            # 20261021-202503 spent seven inputs on nodes the game never accepted
            # (ringed, chevron-marked and `?` nodes all left the page identical,
            # while the gear button at (1229,42) moved 228 435 pixels) and then
            # reported `no_candidate_node_observed`, which reads as "the reader
            # missed a node" when the truth was "the page would not step". Say
            # which one happened, so the next run does not chase the reader.
            tick.entry['stopped'] = map_stop_reason(
                tried=bool(tick.state['map_progress'].tried),
                attempts=tick.state['map_attempts'])
            if tick.entry['stopped'] == 'map_clicks_had_no_effect':
                self.note('window_map_clicks_inert', page=tick.page,
                          attempts=tick.state['map_attempts'],
                          clicked=[list(box) for box in
                                   sorted(tick.state['map_progress'].tried)])
            time.sleep(tick.settings.interval)
            return self._result(tick.page, tick.plan.get('target'), True, None, waiting=True)
        return None

    def _step_refused_node(self, tick):
        """The map refused the node: leave it out and look for another way."""
        # An unreachable node swallows the click and the page stays MAP, so skip it
        # and let the next candidate be tried in its place.
        tick.state['map_progress'].note_click(tick.plan['target'])
        tick.entry['stopped'] = 'map_click_opened_no_panel'
        remaining = len([box for box in tick.candidates
                         if tuple(box) != tuple(tick.plan['target'])])
        self.note('window_map_retry', target=list(tick.plan['target']),
                  attempt=tick.state['map_attempts'], remaining=remaining)
        # This click is refuted by the game itself: the page never left MAP. Record
        # it as a labelled negative while the judgement is still local -- the 91 map
        # clicks in the archived runs left 79 of them with no verdict at all, and an
        # unlabelled click cannot teach a reader anything.
        settled_frame = tick.state.pop('map_click_frame', None)
        settled_kind = dict(tick.plan.get('detail') or {}).get('kind')
        self._map_verdict( target=list(tick.plan['target']), page=tick.page,
                  outcome='unjudged',
                  frame=settled_frame,
                  kind=settled_kind,
                  reason='the_page_stayed_on_the_map_after_the_click')
        # The verdict is settled by the next read (D76): a panel that opens one
        # read late must not be recorded as a refusal, because a refusal feeds the
        # streak that abandons the exploration.
        tick.state['map_unjudged'] = {'target': list(tick.plan['target']),
                                 'kind': settled_kind,
                                 'expect': list(tick.plan.get('expect') or []),
                                 'frame': settled_frame}
        # A refused click can mean two very different things, and the difference is
        # not visible in the frame: the candidate was wrong, or the exploration is
        # not resumed yet.  A controlled experiment on one device settled it --
        # before `entry -> Enter -> Dungeon Progress -> Resume` nine clicks moved
        # nothing (300..2000 px of animation only), and the first click after the
        # resume opened the node panel (107860 px).  So name the second case once a
        # streak of refusals has accumulated, instead of letting the run look like a
        # reader defect.
        # A refused click that will not be retried is a *stop* like any other, so it
        # spends the recovery ladder instead of handing control back to candidate
        # selection.  Measured on the recovery fixture without this: the rung sat at
        # 2 for eight consecutive steps (pinches 1, swipes 1) while the ladder has
        # six rungs, and the last four were never reached.
        if not remaining:
            recovered = self._recover(tick.page, tick.state, tick.entry, tick.plan)
            if recovered is not None:
                return recovered
        return self._result(tick.page, tick.plan.get('target'), True, None, waiting=True)

    def _step_progress(self, tick):
        """The step worked: reset the counters and watch for a page that never moves on."""
        decided = self._step_settle_map(tick)
        if decided is not None:
            return decided
        decided = self._step_loop_guard(tick)
        if decided is not None:
            return decided
        tick.state['step'] += 1
        return None

    def _step_settle_map(self, tick):
        """Settle the map click and the zoom it needed."""
        self._step_settle_open_click(tick)
        if map_dispatch.is_map(tick.page) and tick.state.get('map_pending') is not None:
            # An intent with no verdict cannot teach a reader anything and cannot be
            # diagnosed later (the archived runs had 79 of 91 clicks in exactly this
            # state).  The click was made, the page settled, and neither "the party
            # moved" nor "a new control appeared" was true: record that, do not stay
            # silent.
            #
            # Provisional, for the same reason as the refused-click site (D76): the
            # party's pixels do not move when the click opens a panel, so the live run
            # `packaged-mirror-20261023-235553` recorded `the_map_stayed_with_the_party
            # _in_place` for the marked node at (1036,457) and named NODE_PANEL on the
            # very next read.  The next read settles it.
            settled_frame = tick.state.pop('map_click_frame', None)
            self._map_verdict( target=tick.state['map_pending'], page=tick.page,
                      outcome='unjudged',
                      frame=settled_frame,
                      reason='the_map_stayed_with_the_party_in_place')
            tick.state['map_unjudged'] = {'target': list(tick.state['map_pending']),
                                     'kind': (tick.state.get('map_candidate_kinds') or {}).get(
                                         box_key(tick.state['map_pending'])),
                                     'expect': list(tick.plan.get('expect') or []),
                                     'frame': settled_frame}
            tick.state['map_pending'] = None
        tick.state['map_attempts'] = 0
        map_dispatch.after_settle(tick.state, tick.page, tick.settled_page, expected=tick.plan.get('expect'))
        tick.state['page_attempts'] = 0
        tick.state['swallowed_attempts'] = 0
        # A refused click is a stop like any other: spend the next rung here, once,
        # for every recording site instead of at each of the four call sites.
        refused = tick.state.pop('map_refused_since_progress', False)
        if refused and map_dispatch.is_map(tick.page) and map_dispatch.is_map(tick.settled_page):
            recovered = self._recover(tick.page, tick.state, tick.entry, tick.plan)
            if recovered is not None:
                return recovered
        # The rung is NOT cleared here: a step that returned without progress must
        # keep the ladder where it is, otherwise every round starts at rung 0 and a
        # six-rung ladder is spent one rung deep, forever.  `_recover` clears it when
        # the page itself changes, which is the only thing that counts as fresh.
        tick.state['map_zoom_for'] = None
        if tick.plan['reason'] == 'the_floor_gift_card_must_be_picked_before_select':
            tick.state['gift_picks'] += 1
        if tick.detail.get('keyword') and tick.entry.get('passed'):
            tick.state['initial_picked'] += 1
        return None

    def _step_settle_open_click(self, tick):
        """A node click still waiting for its verdict gets it from this page."""
        # Page-based map outcomes are owned by _resolve_map_click. In
        # particular, an UNKNOWN/covered page must not positively label the
        # earlier navigation merely because it is spelled differently.
        # The other way a click is taken: the page stays MAP and the party walks. The
        # player's own point is the evidence -- it moves when the step is spent, and a
        # click the game refused leaves it exactly where it was.
        if map_dispatch.is_map(tick.page) and tick.state.get('map_pending'):
            # `player_of` takes a list of markers; handing it the single value
            # `player_marker` returns makes `player_readings` fail on `marker.node`
            # (an int, not a marker).  An empty list is the supported "no markers"
            # case and was measured to agree with the train reading on a live MAP
            # frame (evidence/runtime/packaged-mirror-20261022-063646/frame-0023:
            # both give (694,384)), so ask that way and keep the dot check honest.
            frame_image = latest_frame(tick.directory)[0]
            here = party_point(frame_image)
            was = tick.state.get('map_player')
            # A step is one lattice pitch, not any displacement: the reading can lock
            # onto a yellow HUD blob and jump ~900 px (frames 0023..0027 read (694,384)
            # in evidence/runtime/packaged-mirror-20261022-063646 while 0028..0032 read
            # (1616,82)), which a >20 px test would happily call a move.
            if here and was and one_step_from(here, was):
                self._map_verdict( target=tick.state['map_pending'], page=tick.page,
                          outcome='accepted',
                          frame=tick.state.pop('map_click_frame', None),
                          reason='the_party_moved_after_the_click')
                tick.state['map_pending'] = None
            # A reading that is not one lattice pitch from the last confirmed position is
            # not a step: on `packaged-mirror-20261023-060803` the locator answered
            # (703,316) for frames 0001-0005 and then (1052,439) from frame-0006 on -- a
            # 349 px jump in one click, because the brighter blob there is the fight
            # node's emblem, not the locomotive.  Adopting it made the adjacency filter
            # (and every later verdict) reason about a point that is not the party, so a
            # jump is refused and the confirmed position kept.
            if here and was and not one_step_from(here, was):
                # A jump is either a misread OR a view change, and refusing both traps
                # the run: `packaged-mirror-20261023-055547` read (703,316) then
                # (1052,439) with a *different badge set* around it (the camera moved),
                # and keeping the stale point made every later verdict reason about a
                # node the party had left.  The badges decide which of the two it is.
                marks = [list(pt) for pt in (gold_marks(frame_image) or [])]
                stored = tick.state.get('map_view_marks')
                if stored and marks and movement_between(
                        dict(party=was, badges=stored),
                        dict(party=here, badges=marks)) == 'the_view_changed':
                    tick.state['map_player'] = list(here)
                    tick.state['map_view_marks'] = marks
                    self.note('map_view_changed', was=list(was), now=list(here),
                              reason='the_camera_moved_so_the_old_point_was_not_the_party')
                elif tick.state.get('map_party_jump') != list(here):
                    tick.state['map_party_jump'] = list(here)
                    self.note('map_party_jump_ignored', read=list(here),
                              kept=list(was),
                              reason='the_reading_is_not_one_lattice_step_away')
            elif here:
                tick.state['map_player'] = list(here)
            if here:
                marks_now = [list(pt) for pt in (gold_marks(frame_image) or [])]
                if marks_now:
                    tick.state['map_view_marks'] = marks_now

    def _step_loop_guard(self, tick):
        """Stop a plan that keeps working while the page stays the same."""
        # A plan that keeps succeeding while the page never moves on is a loop, not
        # progress: live run window-20261006-034009 passed twelve rounds of TUTORIAL then
        # To Battle! with nothing changing underneath. Battles are exempt because a fight
        # legitimately alternates the same two clicks for as many turns as it has waves.
        # The counts belong to one visit to one page: a run that leaves and comes back is
        # moving, so a page change starts the counts over -- even when the plan on this
        # page is exempt.
        if tick.page != tick.state['guard_page']:
            tick.state['repeated_plans'] = {}
            tick.state['guard_page'] = tick.page
        # The claim family is guarded across pages, not within one: claiming the run
        # walks RUN_CLAIM -> RUN_REWARD_DIALOG -> RUN_REWARD_CONFIRM and back, so the
        # per-page counts above reset on every hop and can never see the loop. Leaving
        # the family resets this counter; staying in it is bounded by --claim-tries.
        if tick.page in CLAIM_FAMILY:
            tick.state['claim_steps'] += 1
            tick.state['claim_page'] = tick.page
            if tick.state['claim_steps'] > max(1, tick.settings.claim_tries):
                tick.entry['passed'] = False
                tick.entry['stopped'] = 'claim_family_made_no_progress'
                self.note('window_claim_guard', page=tick.page, steps=tick.state['claim_steps'],
                          reason=tick.plan.get('reason'))
                return self._result(tick.page, tick.plan.get('target'), True, tick.entry['stopped'],
                                    done=True)
        else:
            if tick.state.get('claim_steps'):
                # The family was entered and left: the claim walk finished.  This is the
                # only place the loop can say a payout happened, because the reward is
                # granted by the game between these pages and nothing else observes it
                # (live `packaged-mirror-20261025-053423`: RUN_REWARD_BONUS -> RUN_CLAIM
                # -> HOME with no reward row at all).
                self.note('reward_claimed', steps=tick.state['claim_steps'],
                          from_page=tick.state.get('claim_page'),
                          reason='the_claim_family_was_walked_to_its_end')
            tick.state['claim_steps'] = 0
        if tick.page not in LOOP_GUARD_EXEMPT and tick.plan.get('reason') not in LOOP_GUARD_EXEMPT_REASONS:
            tick.key = (tick.page, tick.plan['action'], tick.plan.get('node'),
                   None if tick.plan.get('target') is None else tuple(tick.plan['target']))
            tick.state['repeated_plans'][tick.key] = tick.state['repeated_plans'].get(tick.key, 0) + 1
            # The guard may not end a run the ladder has not finished: the ladder is
            # the page's own recovery budget and it is per page, not per wording.
            # Past LOOP_GUARD_ABSOLUTE times the limit that no longer protects anything:
            # every one of those steps passed, so the ladder was never asked.
            spent = tick.state.get('recovery_rung', 0) >= self._ladder_length(tick.page)
            limit = max(2, tick.settings.loop_guard)
            if tick.state['repeated_plans'][tick.key] >= (limit if spent else LOOP_GUARD_ABSOLUTE * limit):
                tick.entry['passed'] = False
                tick.entry['stopped'] = 'the_same_plan_repeated'
                self.note('window_loop_guard', plan=list(tick.key),
                          repeats=tick.state['repeated_plans'][tick.key])
                return self._result(tick.page, tick.plan.get('target'), True, tick.entry['stopped'],
                                    done=True)
        else:
            # D102: an exemption says "this input may repeat", not "this input may
            # repeat forever on the same page".  Live
            # `packaged-mirror-20261024-070705` sent 43 identical dismissals on
            # `BATTLE_TIP` with every frame different (the overlay animates), so a
            # frame test cannot see it; the repeat count can.  Over the budget the
            # ladder gets its turn, and only when it has nothing left does the run end.
            if self._exempt_step(tick.page, tick.plan.get('reason')) == 'exhausted':
                waiter = dict(reason='the_exempt_input_repeated_without_progress')
                recovered = self._recover(tick.page, tick.state, waiter, tick.plan)
                self.state['exempt_steps'].pop((tick.page, tick.plan.get('reason')), None)
                if recovered is not None:
                    self.note('exempt_repeat_recovered', page=tick.page,
                              reason=tick.plan.get('reason'))
                    return recovered
                tick.entry['passed'] = False
                tick.entry['stopped'] = 'the_exempt_input_repeated_without_progress'
                self.note('window_exempt_guard', page=tick.page, reason=tick.plan.get('reason'),
                          repeats=max(1, tick.settings.exempt_rounds,
                                      EXEMPT_REPEATS.get(tick.plan.get('reason'), 0)))
                return self._result(tick.page, tick.plan.get('target'), True, tick.entry['stopped'],
                                    done=True)
        return None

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

    def _storage_activity(self):
        """Completed work may refresh the watch without writing guarded bytes."""
        if self.deadline is not None and time.monotonic()>=self.deadline:
            from ..evidence.evidence_capacity import EvidenceCapacityUnavailable
            raise EvidenceCapacityUnavailable('Original run deadline exceeded during evidence maintenance')
        self.artifacts['event_heartbeat']=time.monotonic()

    def _storage_progress(self, milestone):
        """Persistent delivery occurs outside guarded journal snapshots."""
        self._storage_activity()
        self.note('evidence_storage_progress',**milestone,input_sent=False)

    def _retire_watches(self):
        """Tell the watches this runner started that the run they watch has ended."""
        live = getattr(self, '_watch_live', None)
        if live is not None:
            live.clear()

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
        return max(0.0, interval - elapsed)

    def _landed_on_another_page(self):
        """Whether the last step pressed something and its settle read named another page."""
        artifacts = getattr(self, 'artifacts', None) or {}
        steps = artifacts.get('steps') or []
        if not steps or not artifacts.get('last_step_sent', False):
            return False
        before, after = steps[-1].get('page_before'), steps[-1].get('page_after')
        return bool(before and after and after != before
                    and not page_vocabulary.is_unreadable(after) and not page_vocabulary.is_loading(after))

    def _observation_failed(self, error):
        """The recogniser itself failed: end the session with its own reason."""
        reason = ('evidence_capacity_unavailable_before_input'
                  if error.failure.get('error_type')=='EvidenceCapacityUnavailable' else error.reason)
        self.result.update(error=str(error),callback_failure=error.failure)
        self.note('loop_observation_callback_failed',reason=reason,**error.failure)
        self._end_session(reason,error=str(error))
        return True

    def _read_failed(self, error):
        """One read never came back: True when the retries are used up."""
        # D59: one unreadable page is not a verdict.  The read door already bounds
        # every call (`dea7028`, `92be12e`), so before this the *bound* was the
        # ending: one 30 s hiccup ended a 420 s run.  Retry the step a bounded
        # number of times (``settings.read_retries``), then name the ending.
        failures = int(self.state.get('read_failures', 0)) + 1
        self.state['read_failures'] = failures
        retries = max(0, int(self.settings.read_retries))
        page_now = self.state.get('page') or getattr(self, '_last_page', None)
        self.note('loop_read_failed', failures=failures, retries=retries,
                  page=page_now, reason=error.reason, detail=str(error)[:160])
        if failures > retries:
            self._end_session(error.reason, failures=failures,
                              page=page_now, error=str(error)[:300])
            return True
        time.sleep(min(float(self.settings.interval), 1.0))
        return False

    def _input_uncertain(self, error):
        """Nobody knows whether the last input arrived: look once, then end."""
        # This is transport uncertainty after an attempted input, not
        # an unreadable page or proof that nothing happened. Preserve
        # domain pending and collect one independent observation for
        # recovery; never send a replacement payload or credit a result.
        page_now=self.state.get('page') or getattr(self,'_last_page',None)
        self.result.update(input_sent=True,dispatch_status='uncertain',
                           native_input_attempts=getattr(self.device,'input_attempts',None))
        self.note('input_dispatch_uncertain',page=page_now,reason=error.reason,
                  input_sent=True,dispatch_status='uncertain',detail=str(error)[:200])
        try:
            after=self._observe()
            self.note('input_uncertain_observation',page=after.get('scene'),
                      frame=after.get('frame'),image_sha256=after.get('image_sha256'),
                      input_sent=False,transition_verdict='unjudged')
        except (RuntimeError,OSError,ValueError) as read_error:
            self.note('input_uncertain_observation_failed',detail=str(read_error)[:160],input_sent=False)
        self._end_session(error.reason,page=page_now,error=str(error)[:300])
        return True

    def _route_lost(self, error):
        """The way to the game is gone and nothing was sent."""
        # D85: the framework refused an input, one rebind was spent, and the
        # route did not come back.  Nothing was sent, so this is the moment to
        # stop -- and to say which door refused it.
        page_now = self.state.get('page') or getattr(self, '_last_page', None)
        self.note('input_withheld', page=page_now, reason=error.reason,
                  target=self.state.get('map_pending'), detail=str(error)[:200],
                  rebinds=getattr(self.device, 'rebinds', None),
                  pipeline_inputs=getattr(self.device, 'pipeline_inputs', None),
                  abandoned=getattr(self.device, 'inputs_abandoned', 0))
        self._end_session(error.reason, page=page_now, error=str(error)[:300])
        return True

    def _runtime_failed(self, error):
        """Anything else the step raised."""
        # One end, one reason: the deadline the caller set outranks a failure that
        # is only its symptom, and the loop must stop rather than end twice.
        import traceback as _traceback
        self.note('loop_native_or_runtime_error',error_type=type(error).__name__,
                  stack=_traceback.format_exc().splitlines()[-12:],
                  input_sent=bool(self.artifacts.get('last_step_sent')))
        overdue = self.deadline is not None and time.monotonic() >= self.deadline
        named = getattr(error, 'reason', None)
        self._end_session(named or ('loop_deadline_exceeded' if overdue
                                    else 'the_task_raised_before_the_next_input'),
                          error=str(error)[:300])
        return True

    def _step_raised(self, error):
        """The step raised instead of answering: True when the session ends here."""
        if isinstance(error, ObservationCallbackFailed):
            return self._observation_failed(error)
        if isinstance(error, ReadNeverReturned):
            return self._read_failed(error)
        if isinstance(error, InputDispatchUncertain):
            return self._input_uncertain(error)
        if isinstance(error, RouteLost):
            return self._route_lost(error)
        return self._runtime_failed(error)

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

    def _explore_unknown(self,record,frame,candidates):
        """Try independently read navigation controls, never unresolved payments."""
        explorer=self.exploration
        if explorer is None:return None
        active=self.store.data.get('active') or {}
        transactions=(self.grace_transaction,self.initial_transaction,
                      self.deployment_transaction,self.theme_transaction,
                      self.floor_gift_transaction,self.shop_transaction)
        # The gate below is not silent any more (D96): measured on
        # `packaged-mirror-20261024-053406`, 51 of these waits plus 42 transition waits
        # made 260 of the run's 346 attributed seconds, and the run ended on the generic
        # `the_loop_waited_without_a_new_page` -- with no way to say what was open.
        blockers=[]
        if active.get('victory'): blockers.append('active.victory')
        if active.get('phase')=='entry_pending': blockers.append('active.entry_pending')
        for tx in transactions:
            name=getattr(tx,'name',None) or type(tx).__name__.replace('Transaction','_transaction')
            for key in ('pending','receipt_pending','submit_pending'):
                if tx is not None and (tx.data or {}).get(key):
                    blockers.append('%s.%s' % (str(name).strip('_'), key))
        self.state['unknown_blockers']=blockers
        if blockers:
            self.note('unknown_exploration_waits_for_existing_transaction',
                      blocked_by=blockers,input_sent=False)
            return None
        self.state['unknown_blockers']=[]
        canonical_frame=frame_file(self.directory)
        candidate=explorer.choose(record,canonical_frame)
        if candidate is None:return None
        box=candidate['box'];x,y,w,h=box
        point=(random.randint(x+w//4,x+max(w//4,w*3//4-1)),
               random.randint(y+h//4,y+max(h//4,h*3//4-1)))
        delay=random.randint(350,750)
        end=None
        if candidate.get('action')=='swipe':
            ex,ey,ew,eh=candidate['to_box'];end=(random.randint(ex+ew//4,ex+ew*3//4),random.randint(ey+eh//4,ey+eh*3//4))
            if map_dispatch.is_map(record['scene']) and not self._prepare_view_change():
                return None
        elif (map_dispatch.is_map(record['scene'])
              and candidate.get('target_role')!='current_node_inspection'
              and not self._map_click_allowed(point)):
            self.note('unknown_exploration_withheld', candidate=candidate,
                      reason='map_target_outside_current_step', input_sent=False)
            return None
        self._admit_capacity('exploration', ('swipe' if end else 'click', point, end))
        attempt_index=explorer.reserve(canonical_frame,candidate,point,delay,end)
        self.note('unknown_exploration_intent',candidate=candidate,point=list(point),end=end,delay_ms=delay)
        entry=dict(step=self.state['step'],page_before=record['scene'],scene_before=record['scene'],
            observation=record,frame=frame,candidates=candidates,action=candidate.get('action','click'),
            target=box,click_point=list(point),delay_ms=delay,clicks_sent=1,
            passed=False,stopped=None,reason='unknown_navigation_probe')
        self.artifacts['steps'].append(entry)
        self.artifacts['clicks_sent']+=1;self.state['step']+=1
        # Attempt counts and intent are durable before Maa receives any input.
        if end is not None:self.device.swipe(*point,*end,delay)
        else:self.device.click(*point)
        explorer.acknowledge(attempt_index)
        time.sleep(delay/1000)
        after=record;page='UNKNOWN'
        for attempt in range(max(1,self.settings.rounds)):
            if attempt:time.sleep(self.settings.interval)
            after=self._observe();page=resolve_scene(self.registry,self.directory,after)
            if page not in WAIT_PAGES:break
        outcome=explorer.finish(frame_file(self.directory),page)
        self.note('unknown_exploration_review_queued',**outcome,input_sent=False)
        entry.update(page_after=page,settled=after,passed=True,
            progress_verified=outcome['success'],review_proposal=outcome['proposal'],
            reason='unknown_navigation_succeeded' if outcome['success'] else 'unknown_navigation_unresolved')
        return self._result(record['scene'],box,True,None)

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

    def _receipt_successor_offers(self,record,page,directory):
        """The fresh offers that prove a floor-gift receipt's successor on this page.

        Both the settling path and the retained-evidence recovery path read the same
        page through here, because a proof one of them accepts and the other does not
        is how a cleared notice leaves a receipt that can never be booked.
        """
        next_free=None
        if page=='GIFT_PICK':
            from ..gifts.floor_gifts import observe as observe_gifts
            records=[Text(t['text'],tuple(t['box']),t['score']) for t in record.get('ocr',[])]
            offers,count=observe_gifts(records,record.get('size') or (1920,1080),self.floor_gift_catalog,
                image=latest_frame(directory)[0],select_box=self.controls.get('gift_pick.select_button'))
            if (count==dict(chosen=0,required=1) and offers
                    and all(o.selection_source.endswith('_free_select_button') for o in offers)):
                next_free=dict(count=count,source=offers[0].selection_source,
                    offer=self.floor_gift_transaction.signature(offers))
        next_reward=unselected_reward_successor(record) if page=='REWARD_CARD' else None
        return next_free,next_reward

    def _resolve_floor_receipt(self,floor_tx,page,name,directory,record=None):
        """Book an outstanding floor-gift receipt from retained evidence.

        Never re-sends input: the booked notice's own frame is re-read and its image
        hash checked, so the resolution rests on what the device already produced.
        The successor page has to prove itself the same way the settling path reads
        it; the recovery path is not a weaker rule, it is the same rule over a frame
        the run no longer has in hand.
        """
        from ..gifts import initial_gifts
        from ..gifts.floor_gift_transaction import retained_notice_name
        if record is None:return False
        from ..gifts.floor_receipt_recovery import recover_closed_receipts
        try:
            recovered=recover_closed_receipts(floor_tx,self.run_id,Path(directory).parent)
        except (ValueError,KeyError,TypeError,OSError):recovered=None
        if recovered:
            self.note('floor_gift_retained_chain_recovered',**recovered,input_sent=False)
            return True
        pending=floor_tx.data.get('pending') or {}
        try:
            retained=retained_notice_name(pending['proof'],Path(directory).parent)
        except (ValueError,KeyError,TypeError,FileNotFoundError,OSError):
            return False
        if not retained or not initial_gifts.same_name(retained,pending.get('printed') or pending['title']):return False
        next_free,next_reward=self._receipt_successor_offers(record,page,directory)
        try:
            label=floor_tx.observe_receipt(page,name,frame_file(directory),
                next_free_offer=next_free,next_reward_offer=next_reward)
        except ValueError:
            return False
        self.note('floor_gift_receipt_recovered',title=pending['title'],before=str(pending['proof']),
                  successor=str(frame_file(directory)),printed=name,substituted=label)
        return True

    def _settle_battle_submission(self, page):
        if self.settings.observe_only:
            return
        if page in ('BATTLE_HUD','DEPLOYMENT') and self.deployment_transaction is not None:
            data=self.deployment_transaction.data
            if not data or data.get('scope')!=self.run_id:
                return
            changed=False
            if data.get('submit_pending'):
                data.update(submitted=True,submit_pending=False,
                            battle_proof=str(frame_file(self.directory)))
                changed=True
            witness=data.get('identity_witness')
            if page=='BATTLE_HUD' and data.get('submitted') and witness and not witness.get('battle_hud'):
                from ..evidence.native_evidence import frame_reference
                try:
                    proof,record=frame_reference(frame_file(self.directory))
                    if record.get('scene')=='BATTLE_HUD' and proof.png_sha256!=witness['png_sha256']:
                        witness['battle_hud']=dict(record=proof.record_path,json_sha256=proof.json_sha256,
                                                  png_sha256=proof.png_sha256)
                        changed=True
                except (OSError,ValueError,TypeError,KeyError):
                    pass  # Preserve the submit result even when diagnostic evidence is unavailable.
            if changed:
                from ..common.storage import write_json
                write_json(self.deployment_transaction.path,data)

    def _paid_reward_handoff(self, page, record, frame, candidates):
        """Give every paid stage to the current-scope receipt executor."""
        from ..reward import reward_task
        from ..reward.paid_reward_action import scoped_module_cap, verified_offer
        from ..common.storage import read_json
        from types import SimpleNamespace

        if self.settings.observe_only:
            return None
        store = self.store
        config = store.path.parent if store is not None else ROOT/'config'
        action = 'home' if page_vocabulary.is_home(page) else reward_task.action_for(record)
        if page in reward_task.ACTIONS and action is None:
            action = reward_task.ACTIONS[page]
        if action is None and reward_task.entry_return(config, self.run_id, record):
            # A payout claimed from the dungeon list returns to the entry page, not the
            # lobby. Until its bookkeeping is finished this page must not start a new run.
            action = 'home'
        if action is None:
            return None
        active = (store.data.get('active') or {}) if store is not None else {}
        confirmed = False
        if action in ('receipt', 'pass', 'home'):
            path = config/'user-reward-claim-transaction.json'
            transaction = read_json(path) if active.get('id') == self.run_id and self.run_id and path.is_file() else {}
            confirmed = transaction.get('scope') == self.run_id and transaction.get('confirm_sent') is True
            if action == 'home' and not confirmed:
                return None

        reason = None
        from ..reward.paid_reward_action import lost_claim_allowed
        from .run_wiring import payout_state
        outcome = payout_state(active)
        if (store is None or store.path.name != 'user-run-ledger.json' or not self.run_id
                or active.get('id') != self.run_id or outcome is None):
            reason = 'completed_mirror_run_required'
        elif action in ('claim', 'confirm'):
            path = config/'user-mirror-settings.json'
            policy = read_json(path) if path.is_file() else {}
            if scoped_module_cap(policy, self.run_id) is None:
                reason = 'reward_module_budget_pending'
            elif outcome == 'lost' and not lost_claim_allowed(policy):
                # The user's own choice: a lost run's partial rewards cost the same 5
                # modules, and "do not claim" stops here with the dialog untouched.
                reason = 'lost_run_claim_not_chosen'
        elif not confirmed:
            reason = 'reward_receipt_without_current_confirmation'
        if reason:
            detail = dict(action=action, quote=None)
            if action == 'claim' and record.get('frame_ref'):
                from ..evidence.native_evidence import observation_frame
                try:
                    _, _, raw = observation_frame(self.directory, record)
                    detail['quote'] = verified_offer(raw)
                except (OSError, ValueError, TypeError, KeyError):
                    pass
            self._record(page, record, frame, candidates, None, reason)
            self._detail(reward_handoff=detail)
            self.note('mirror_reward_blocked', reason=reason, page=page,
                      frame=record.get('frame'), input_sent=False, **detail)
            return self._result(page, None, False, reason)

        observer = SimpleNamespace(observe=self._observe, directory=self.directory)
        deadline = min(self.deadline or float('inf'), time.monotonic()+90)
        result = reward_task.execute(config, self.directory, observer, self.device, self.journal,
                                     deadline=deadline)
        self._record(page, record, frame, candidates, None, result['reason'])
        entry = self.artifacts['steps'][-1]
        sent = result.get('input_attempts', 0)
        self.artifacts['clicks_sent'] += sent
        self.artifacts['last_step_sent'] = sent > 0
        entry.update(action='reward_handoff', clicks_sent=sent)
        self._detail(reward_handoff=dict(action=action, quote=None))
        if not result.get('reward_received'):
            return self._result(page, None, sent > 0, result['reason'])

        store.data = read_json(store.path)
        self.state.update(page='HOME', claim_steps=0, run_settled_itself=False)
        self.state['step'] += 1
        # A lost run's payout brings the loop home like any other, but it is not a clear.
        cleared = not result.get('lost')
        entry.update(passed=True, stopped=None, page_after='HOME', scene_after='HOME',
                     verified_clear=cleared)
        if cleared:
            self.artifacts['verified_clear'] = True
        else:
            self.note('lost_run_paid_out', reason=result['reason'], input_sent=False)
        reached = self._run_count_reached()
        if reached:
            self.artifacts['run_count'] = reached
            self.note('run_count_reached', **reached)
            return self._result('HOME', None, sent > 0, None, done=True)
        return self._result('HOME', None, sent > 0, None)

    def _with_switch_state(self, buttons):
        """The auto-assignment buttons, with whether each is seen switched on."""
        if not buttons:
            return buttons
        from ..battle.battle_vision import assignment_lit
        frame = frame_file(self.directory)
        image = cv2.imread(str(frame.with_suffix('.png'))) if frame is not None else None
        return dict(buttons, lit={mode: assignment_lit(image, buttons.get(mode))
                                  for mode in ('win_rate', 'damage') if buttons.get(mode)})

    def _observe_lost_summary(self, record):
        """Record a lost run on the summary that says so, before a button covers it.

        The game's summary states a total progress below 100% when the run ended before
        the dungeon was cleared (pi-20261123-232359/frame-0002: `Floor 5 3/4`, `95%`).
        That frame is the proof the ledger keeps; without it the reward dialog that
        follows belongs to a run the ledger knows nothing final about.
        """
        if self.settings.observe_only or self.store is None or not record.get('frame_ref'):
            return
        active = self.store.data.get('active') or {}
        if (not self.run_id or active.get('id') != self.run_id or active.get('victory')
                or active.get('lost')):
            return
        from .dungeon_progress import exploration_summary
        from ..evidence.native_evidence import observation_frame

        try:
            _, proof, raw = observation_frame(self.directory, record)
            texts = [Text(item['text'], tuple(item['box']), item['score']) for item in raw['ocr']]
            summary = exploration_summary(texts, proof.size) or {}
        except (OSError, ValueError, TypeError, KeyError):
            return
        percent = summary.get('total_percent')
        on_summary = (raw.get('scene') == 'EXPLORATION_COMPLETE'
                      and type(percent) is int and 0 <= percent < 100)
        # The reward dialog covers the percentage but prints the floor the run ended on
        # and how far it got there. A task that starts on the dialog (the previous one
        # stopped there) has only this to go by: `Floor 5 [HARD] 3/4`.
        from ..reward.reward_cost import floor_count
        count = floor_count(texts, proof.size) if raw.get('scene') == 'RUN_REWARD_DIALOG' else None
        on_dialog = count is not None and (count[0] < 5 or count[1] < count[2])
        if not on_summary and not on_dialog:
            return
        try:
            self.store.record(self.run_id, 'native-lost-summary', 'run_lost', Path(proof.record_path))
        except (OSError, ValueError) as error:
            self.note('lost_summary_not_recorded', reason=str(error), input_sent=False)
            return
        self.note('mirror_lost_summary_verified', frame=proof.frame_id, total_percent=percent,
                  floor_count=list(count) if count else None,
                  image_sha256=proof.png_sha256, input_sent=False)

    def _observe_clear_summary(self, record):
        """Record victory on its original summary before a button changes the page."""
        if self.settings.observe_only or self.store is None or not record.get('frame_ref'):
            return
        active = self.store.data.get('active') or {}
        if not self.run_id or active.get('id') != self.run_id or active.get('victory'):
            return
        from .dungeon_progress import exploration_summary
        from ..evidence.native_evidence import observation_frame

        try:
            _, proof, raw = observation_frame(self.directory, record)
            texts = [Text(item['text'], tuple(item['box']), item['score']) for item in raw['ocr']]
            summary = exploration_summary(texts, proof.size) or {}
        except (OSError, ValueError, TypeError, KeyError):
            return
        if raw.get('scene') != 'RUN_CLAIM' or summary.get('total_percent') != 100:
            return
        events = settle(self.store, page='RUN_CLAIM', proof=Path(proof.record_path))
        if any(event.kind == 'final_victory' for event in events):
            self.state['run_settled_itself'] = True
            self.note('mirror_clear_summary_verified', frame=proof.frame_id,
                      image_sha256=proof.png_sha256, input_sent=False)

    def _settle_incoming_floor_checkpoint(self, page):
        """Publish a native observation fact independently of the next action."""
        if page=='MAP' and self.store is not None and not self.settings.observe_only:
            from .run_wiring import observe_map_checkpoint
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

    def _reread_or_none(self, page, reason, **seen):
        """Another look at a page this one did not prove; None once the looks are spent.

        For readings only: a transaction or scope error says the same on every frame. The
        looks (MISMATCH_REREADS + 1) are counted per page and reason while no input is
        sent, so any press starts them again, and a reason that carries numbers after a
        colon counts as the same one. Nothing is pressed; the caller's named stop follows
        when None comes back, and a page that moved on is handled by the next step.
        """
        key = (str(page), str(reason).partition(':')[0])
        sent = self.artifacts.get('input_at')
        last, looks = self.state.get('unproven_looks') or (None, {})
        looks = dict(looks) if last == sent else {}
        looks[key] = looks.get(key, 0) + 1
        self.state['unproven_looks'] = (sent, looks)
        if looks[key] > MISMATCH_REREADS + 1:
            return None
        self.note('mismatch_reread', page=page, reason=str(reason), attempt=looks[key],
                  input_sent=False, **seen)
        time.sleep(REREAD_PAUSE)
        return self._result(page, None, False, None, waiting=True)

    def _hard_switch_path(self):
        return self.store.path.parent / 'user-difficulty-transaction.json'

    def _settle_hard_switch(self, difficulty, directory):
        """The saved Normal -> Hard press, settled by the mode this pack page shows.

        The press is written down before it is sent, and only the look right after it used
        to close the record. A switch that landed late left it pending for ever, and every
        later run that met Normal on floor 1 stopped on it, whichever run had written it.
        """
        from ..common.storage import read_json, write_json
        path = self._hard_switch_path()
        progress = read_json(path) if path.exists() else {}
        if not progress.get('pending') or self.settings.observe_only:
            return progress
        if progress.get('scope') != self.run_id:
            settled = dict(scope=progress.get('scope'), pending=None, abandoned=progress['pending'])
        elif difficulty == 'hard':
            settled = dict(scope=self.run_id, pending=None, hard=True, proof=str(frame_file(directory)))
        else:
            return progress
        write_json(path, settled)
        self.note('hard_switch_record_settled', mode=difficulty, record_of=progress.get('scope'),
                  attempts=hard_presses(progress), input_sent=False)
        return settled

    def _hard_switch_landed(self, settled, directory, entry):
        """Whether the pack page shows Hard after the press, looking again while it fades."""
        from .theme_vision import ThemeCatalog, theme_page
        locale = json.loads((ROOT/'assets/resource/en/locale.json').read_text(encoding='utf-8'))
        for look in range(MISMATCH_REREADS + 1):
            if look:
                self.note('mismatch_reread', page='THEME_PACKS', reason='hard_switch_successor_not_proven',
                          attempt=look, input_sent=False)
                time.sleep(REREAD_PAUSE)
                settled = self._observe()
                entry.update(settled=settled, page_after=settled.get('scene'), scene_after=settled.get('scene'))
            image, _ = latest_frame(directory)
            texts = [Text(t['text'], tuple(t['box']), t['score']) for t in settled.get('ocr', [])]
            if image is not None and theme_page(image, ThemeCatalog(ROOT/'assets/resource/base'),
                                                texts, locale) == 'hard':
                self._settle_hard_switch('hard', directory)
                return True
        return False

    def _book_floor_pick(self, settled, settled_page, directory, entry):
        """Book a sent pick from the page it led to, looking again while that page reads short.

        The press is out and is never repeated here. Raises the reading's or the
        transaction's own reason when the looks are spent or the page disagrees.
        """
        from ..gifts import floor_gifts
        tx = self.floor_gift_transaction
        for look in range(MISMATCH_REREADS + 1):
            if settled_page not in ('GIFT_PICK',) + tx.POST_PICK_PAGES:
                raise ValueError('floor_gift_selection_left_page')
            if settled_page != 'GIFT_PICK':
                # The pick took the page with it, which is what a taken pick does
                # (13 of 13 archived selects end on GIFT_GET); the successor page is
                # the receipt, so the count on a page that no longer exists cannot be
                # the evidence (D135).
                tx.observe_pick_left(settled_page, frame_file(directory))
                return
            try:
                offers, count = floor_gifts.observe(
                    [Text(t['text'], tuple(t['box']), t['score']) for t in settled.get('ocr', [])],
                    settled.get('size') or (1920, 1080), self.floor_gift_catalog,
                    image=_gift_picture(directory, self.observer),
                    select_box=self.controls.get('gift_pick.select_button'))
            except ValueError as error:
                if look == MISMATCH_REREADS:
                    raise
                self.note('mismatch_reread', page=settled_page, reason=str(error), attempt=look + 1,
                          input_sent=False)
                time.sleep(REREAD_PAUSE)
                settled = self._observe()
                settled_page = settled.get('scene')
                entry.update(settled=settled, page_after=settled_page, scene_after=settled_page)
                continue
            tx.observe_pick(offers, count, frame_file(directory))
            return

    def _unread_grace_retry(self, state, page, reason):
        """Wait out a Grace page whose own reading did not prove this frame.

        The counter and the prices are re-read from the newest frame on every round, so
        a reading that fails describes one frame rather than the page: the live run that
        stopped on 'configured_grace_costs_not_proven' read card 4's price twice in the
        frame taken right after the purchase that re-rendered it, while the frame before
        and the frame seven rounds later both read it once
        (evidence/runtime/window-20261012-015054/frame-0005.json against frame-0003 and
        frame-0007). page_tries bounds the wait, and the round that gives up still stops
        with the same reason on the record.
        """
        if state['grace_read_attempts'] + 1 >= max(1, self.settings.page_tries):
            return None
        state['grace_read_attempts'] += 1
        self.note('grace_page_reread', page=page, attempt=state['grace_read_attempts'],
                  reason=reason, input_helpers=self.input_helper_line())
        time.sleep(self.settings.interval)
        return self._result(page, None, False, None, waiting=True)

    def _unread_deployment_retry(self, state, page, reason):
        """Wait out a participant counter this frame did not carry.

        The page's own counter rolls up while it changes and the settled frame can be
        read without it at all: live evidence/runtime/window-20261012-022454/frame-0026
        is a PRE_BATTLE_TEAM frame whose counter band held only the 'Chai' label under
        it, while the frames either side read 7/12, so the run stopped on 'Deployment
        successor participant count not proven' although its click had landed. Re-reading
        sends nothing, and page_tries bounds it; the round that gives up still stops with
        the reason the log has always shown.
        """
        if state['deployment_read_attempts'] + 1 >= max(1, self.settings.page_tries):
            return None
        state['deployment_read_attempts'] += 1
        self.note('deployment_counter_reread', page=page,
                  attempt=state['deployment_read_attempts'], reason=reason,
                  input_helpers=self.input_helper_line())
        time.sleep(self.settings.interval)
        return self._result(page, None, False, None, waiting=True)

    def _capacity_reobserve(self,admission,entry,plan):
        """Storage work invalidates any unsent plan, including title login."""
        state=self.state;page=plan['page'];directory=self.directory
        if isinstance(admission,dict) and admission.get('storage_maintenance'):
            attempt=int(state.get('capacity_reobservations',0))+1
            state['capacity_reobservations']=attempt
            self.note('capacity_plan_discarded',kind='plan',attempt=attempt,input_sent=False,
                      before_frame=admission['before_frame'],
                      before_json_sha256=admission['before_json_sha256'],
                      before_image_sha256=admission['before_image_sha256'],
                      capacity_sequence=admission['capacity_sequence'])
            entry.update(step_result(plan,sent=False,before=page,after=None,page=page))
            entry.update(passed=False,handled_retry=attempt<=3,storage_reobserve_attempt=attempt)
            if attempt>3:
                entry['stopped']='evidence_capacity_unavailable_before_input'
                return self._result(page,plan.get('target'),False,entry['stopped'],done=True)
            # This plan was never submitted. Storage work finishes before a new
            # native observation; it cannot refresh old coordinates or quotes.
            if getattr(self.journal, 'history_maintenance', True):
                from ..evidence.capture_retention import prune_discarded_plan
                prune_discarded_plan(directory,admission['before_frame'])
            return self._result(page,None,False,None,waiting=True)
        state['capacity_reobservations']=0
        return None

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
        from ..screen import service_notice
        from ..screen.unknown_exploration import Exploration,NavigationOutcomeUnproven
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

    def _map_zoom_once(self, page, state, entry, plan):
        """Move the map view before spending another candidate node.

        A map click that leaves the page exactly where it was means the node the plan
        aimed at was not on screen: live run pi-20261015-200848 clicked five candidates
        in ninety seconds with ``Exploring Floor 3`` never changing, because the map was
        still zoomed in on the panel it had opened. The map's own remedy -- a pinch-out,
        the first rung of :data:`RECOVERY_LADDER` -- is therefore spent once per stalled
        click, before the next candidate is tried, instead of only after every candidate
        has failed. This remedy is restricted to a positively identified MAP;
        other page owners retain their own reread/control strategies.
        """
        if not map_dispatch.is_map(page):return None
        signature = str(page)
        if state.get('map_zoom_for') == signature:
            return None
        state['map_zoom_for'] = signature
        # The pinch *is* the ladder's first rung; booking it here keeps the ladder from
        # spending it a second time on the same stop and lets the later rungs follow.
        state['recovery_for'] = signature
        state['recovery_rung'] = 1
        entry['handled_retry'] = True
        entry['stopped'] = 'the_map_view_is_pinched_out_before_another_candidate'
        self.note('window_recovery', page=page, gesture='pinch_out', rung=0,
                  before_another_candidate=True, input_helpers=self.input_helper_line(),
                  **self._recovery_fields(entry, plan))
        self._viewport_recovery(page,'pinch_out')
        time.sleep(self.settings.interval)
        return self._result(page, plan.get('target'), True, None, waiting=True)

    def _battle_tip_control(self, page, state):
        """The box that closes the skill-detail overlay, or ``None`` (D103).

        The overlay has no close control of its own and is a toggle on the skill card
        that opened it.  The anchored point -- the empty board under the toggles -- was
        measured over the retained archive and **closed the overlay 0 times in 52
        attempts** (`packaged-mirror-20261024-070705` sent 43 of them at one frame per
        click), so the loop now answers the same card instead.
        """
        if not page_vocabulary.is_battle_tip(page):
            return None
        point = state.get('battle_tip_from')
        if not point:
            # D106: a run that started with the overlay already open has no card in hand;
            # the user's rule is that a skill slot is a harmless tap, so the measured slot
            # point dismisses it instead of the board (which closed it 0 times in 52).
            from ..battle.battle_vision import SKILL_ROW_POINT
            point = SKILL_ROW_POINT
        return [int(point[0]) - 2, int(point[1]) - 2, 4, 4]

    def _exempt_step(self, page, reason):
        """Count one use of one exemption; ``'allow'`` or ``'exhausted'`` (D102).

        Only the current ``(page, reason)`` is kept, so leaving a page forgets it: an
        exemption is per page and per wording, and a popup that repeats on `BATTLE_TIP`
        says nothing about the same wording somewhere else.
        """
        key = (page, reason)
        steps = self.state.setdefault('exempt_steps', {})
        steps[key] = steps.get(key, 0) + 1
        if steps[key] > max(1, self.settings.exempt_rounds, EXEMPT_REPEATS.get(reason, 0)):
            return 'exhausted'
        self.state['exempt_steps'] = {key: steps[key]}
        return 'allow'

    def _recovery_fields(self, entry, plan):
        """Every field a `window_recovery` event carries, computed in one place.

        There are two producers of that event (the pinch-the-map-first path and the
        ladder path).  Each one used to assemble its own kwargs, so a field added to
        one was silently absent from the other -- measured on
        `evidence/runtime/packaged-mirror-20261023-085334`, where the pinch path wrote
        a recovery with no `refused_kind` at all. Recording and dispatch now use
        the same canonical kind, including stopped_reason and plan_reason.
        """
        recorded = kind_of(reason=entry.get('reason'),
                           stopped_reason=entry.get('stopped_reason') or entry.get('reason'),
                           plan_reason=plan.get('reason'))
        deciding = recorded
        return dict(refused_kind=recorded, recovery_action=recovery_for(recorded),
                    build=_build_id(),
                    deciding_kind=deciding, stopped_reason=entry.get('stopped_reason') or entry.get('reason'),
                    plan_reason=plan.get('reason'))

    def _recovery_gesture(self, name):
        """Send one gesture that moves the view and presses no game control."""
        size=self.artifacts.get('capture_size') or (1920,1080)
        drag=frame_coordinates(RECOVERY_DRAG,size);pan=frame_coordinates(RECOVERY_PAN,size)
        if name == 'pinch_out':
            centre,radius=map_pinch(size)
            self.device.pinch(centre,radius,
                              MAP_ZOOM_OUT['factor'], MAP_ZOOM_OUT['seconds'])
        elif name == 'drag_down':
            self.device.swipe(*drag,400)
        elif name == 'drag_up':
            self.device.swipe(drag[2],drag[3],drag[0],drag[1],400)
        elif name == 'pan_left':
            self.device.swipe(*pan,400)
        elif name == 'pan_right':
            self.device.swipe(pan[2],pan[3],pan[0],pan[1],400)
        else:
            time.sleep(1.5)
        # A gesture is not a click: ``clicks_sent`` keeps counting the taps that were
        # aimed at something, and the recovery is counted on its own.
        self.artifacts['recoveries'] = self.artifacts.get('recoveries', 0) + 1

    def _viewport_recovery(self,page,name):
        """Both the early pinch and the ladder share coordinate lifetime rules."""
        if not map_dispatch.is_map(page) and name!='wait':
            self.note('viewport_recovery_withheld',page=page,gesture=name,
                      reason='map_page_not_proven',input_sent=False)
            return False
        if map_dispatch.is_map(page) and name!='wait':
            if not self._prepare_view_change():return False
            view_frame=frame_file(self.directory)
            self.note('map_view_intent',kind=name,frame=view_frame.stem if view_frame else None,
                      input_sent=False)
        self._recovery_gesture(name)
        return True

    def _recover(self, page, state, entry, plan):
        """Spend the next recovery rung instead of ending the run; ``None`` when spent.

        Only a proven MAP may spend viewport gestures. Other pages can reread
        within the existing bounded episode; their own named control strategies
        retain input ownership. A loading picture does not establish a map.
        """
        # Identity of a *stop*, not of the wording it arrived with.  Keying on the
        # reason made the ladder unspendable: the reason changes between rounds
        # (`no_candidate_node_observed`, then a click verdict, then the loop guard),
        # so the signature changed and the rung went back to 0.  Measured on the
        # recovery fixture -- rungs spent 1, 2, then 0, 0 and the run ended with
        # `the_same_plan_repeated` while four rungs were still unspent.
        signature = str(page)
        if state.get('recovery_for') != signature:
            state['recovery_for'] = signature
            state['recovery_rung'] = 0
        raw = self.settings.get('recovery_tries')
        ladder = RECOVERY_LADDER[:(len(RECOVERY_LADDER) if raw is None
                                   else max(0, int(raw)))]
        if str(page) in FIXED_LAYOUT_PAGES or str(page) in FIXED_CONTROL_PAGES:
            # A fixed screen has no view to move: pinching it proved to kill the task
            # (2026-10-22 00:09 run, access violation right after rung 0 on DRIVE), so
            # those pages get the settle wait and nothing that drags or pinches.
            ladder = tuple(entry for entry in ladder if entry[0] == 'wait')
        # The refusal's reason is not always `entry['reason']`: the pinch path of the
        # same ladder names it `stopped_reason`, and the plan carries `plan_reason`.
        # Reading only `reason` left every historical recovery event with a null
        # kind (0 of 181 events carried `refused_kind`), so the table below never
        # decided anything and the full six-rung ladder was always spent.
        refused_reason = (entry.get('reason') or entry.get('stopped_reason')
                          or entry.get('plan_reason'))
        # The same refusal kind must explain both the log and the actual ladder.
        recorded_kind = self._recovery_fields(entry, plan)['refused_kind']
        deciding_kind = recorded_kind
        ladder = ladder_for(recovery_for(deciding_kind), ladder)
        if not map_dispatch.is_map(page):
            ladder = ladder_for('reread_text',ladder)
        rung = state['recovery_rung']
        if rung >= len(ladder):
            # The exhausted ladder is the outcome of the same decision, so it carries
            # the same recorded kind: otherwise the one case where the engine gave up
            # is the one case the audit cannot classify.
            self.note('window_recovery_exhausted', page=page, reason=entry.get('reason'),
                      rungs=[name for name, _ in ladder],
                      input_helpers=self.input_helper_line(),
                      **self._recovery_fields(entry, plan))
            return None
        # D166: a ladder is a budget, not a queue.  Three `window_recovery` rows of the
        # 2026-10-24 22:07 run held 100.7 s of its 251.5 attributed seconds (33.6 s each),
        # and the last one sat silent for 91 s before the no-progress watch ended the run.
        # Each rung is cheap; the *attempt* is what costs a third of a run, so the clock
        # belongs to the episode and not to the gesture.
        now = time.monotonic()
        since = state.get('recovery_since')
        if since is None or state.get('recovery_episode') != signature:
            state['recovery_episode'] = signature
            state['recovery_since'] = now
        elif now - since > RECOVERY_SECONDS:
            self.note('window_recovery_out_of_time', page=page, reason=entry.get('reason'),
                      spent_seconds=round(now - since, 1), rungs=rung,
                      **self._recovery_fields(entry, plan))
            return None
        name, why = ladder[rung]
        state['recovery_rung'] = rung + 1
        entry['handled_retry'] = True
        entry['stopped'] = why
        # The refusal's *kind* decides what the engine may do next; recording it here
        # makes the decision inspectable while the gesture set is still the shared
        # ladder.  `recovery_for` is the single table that will drive the choice.
        self.note('window_recovery', page=page, gesture=name, rung=rung,
                  **self._recovery_fields(entry, plan),
                  input_helpers=self.input_helper_line())
        if not self._viewport_recovery(page,name):
            return self._result(page,None,False,None,waiting=True)
        time.sleep(self.settings.interval)
        # The rung goes out, so the read that follows is a read after a gesture.
        state['recovered_at'] = time.monotonic()
        return self._result(page, plan.get('target'), True, None, waiting=True)

    def _ladder_length(self, page):
        """How many rungs this page is allowed, matching :meth:`_recover` exactly."""
        raw = self.settings.get('recovery_tries')
        length = len(RECOVERY_LADDER) if raw is None else max(0, int(raw))
        if str(page) in FIXED_LAYOUT_PAGES or str(page) in FIXED_CONTROL_PAGES:
            length = min(length, 1)
        return length

    # How long the loop may go without writing a single journal row before the progress
    # watch ends the run (D89).  Measured over 25 880 gaps between consecutive rows in the
    # retained corpus: p50 0.02 s, p90 5.07 s, p99 9.27 s, and every gap over 60 s was one
    # of the 25 wedges (421-601 s), never a healthy step.  The old 900 s default could not
    # fire at all for the budgets this project uses -- it was clamped to the remaining
    # budget, so the live 900 s run's watch fired at 903.6 s, after the harness.
    PROGRESS_SECONDS = 90.0
    STALL_SECONDS = 300.0
    """How long the loop may go without a new frame before the process ends itself."""

    def _end_session(self, reason, **detail):
        """Record that the task this loop runs inside is gone.

        A failed pipeline node takes the controller down with it, so every later
        input would post through a released pointer.  The window says so once and
        then stops instead of clicking into a dead session.
        """
        if self.state.get('session_ended'):
            return False
        self.state['session_ended'] = str(reason)
        if detail.get('error'):
            self.artifacts['stop_error']=str(detail['error'])
        device = getattr(self, 'device', None)
        if hasattr(device, 'end_session'):
            device.end_session(reason)
        # 谁结束的这条 run：同一个 reason 可能从几个分支写出来，而日志里只看得到
        # reason 本身。实跑 `-152305` 就是“header 缺 pack 行”这个 reason，可对应的
        # `map_header_without_a_pack_line` 却是 0 次——没有调用点就无法判断是哪一处。
        import sys as _sys
        caller = ''
        try:
            frame = _sys._getframe(1)
            caller = '%s:%d' % (Path(frame.f_code.co_filename).name, frame.f_lineno)
        except Exception:
            caller = 'unknown'
        self.note('mirror_session_ended', reason=str(reason), caller=caller, **detail)
        return True

    def _retire_foreign_pending(self):
        """A reservation another run left open can never be observed by this one.

        The deployment ledger is persistent and its pending card is only cleared by
        `observe` with the party count of the battle that run submitted.  Measured on
        `evidence/runtime/packaged-mirror-20261024-061628`: a fresh run inherited the
        card from `...-055841`, read `Deployment_transaction.pending` for the whole
        window, sent **no click at all**, and ended on
        `the_submitted_turn_never_showed_a_page`.  Retiring it writes the abandonment
        into the ledger and sends nothing.
        """
        gift = getattr(self, 'floor_gift_transaction', None)
        retire = getattr(gift, 'retire_from_another_run', None)
        if retire is not None:
            try:
                retired = retire(self.directory, 'a_previous_run_left_it_open', scope=self.run_id)
            except (OSError, ValueError) as error:
                self.note('stale_card_not_retired', transaction='FloorGiftTransaction',
                          error=str(error)[:200])
            else:
                if retired:
                    self.note('stale_card_retired', transaction='FloorGiftTransaction',
                              **retired)
        for tx in (getattr(self, 'deployment_transaction', None),
                   getattr(self, 'theme_transaction', None),
                   getattr(self, 'initial_transaction', None),
                   getattr(self, 'floor_gift_transaction', None)):
            retire = getattr(tx, 'retire_foreign', None)
            if retire is None:
                continue
            dangling = (getattr(tx, 'data', None) or {}).get('pending')
            if dangling:
                self.note('stale_card_check', transaction=type(tx).__name__,
                          scope=(getattr(tx, 'data', None) or {}).get('scope'),
                          pending=dict(dangling) if isinstance(dangling, dict) else dangling)
            try:
                retired = retire(self.run_id, 'a_previous_run_left_it_open')
            except (OSError, ValueError) as error:
                self.note('stale_card_not_retired', transaction=type(tx).__name__,
                          error=str(error)[:200])
                continue
            if retired:
                self.note('stale_card_retired', transaction=type(tx).__name__,
                          **retired)

    def _start_stall_watch(self):
        """Watch the frame heartbeat so a wedged recognition ends the run loudly.

        No gesture recovers a call that never returns, so the loop is watched from
        outside it: a daemon thread ends the process once no frame has arrived for
        ``settings.stall_seconds``, and leaves the record of where it stopped in the
        run's own directory first.
        """
        raw = self.settings.get('stall_seconds')
        limit = self.STALL_SECONDS if raw is None else float(raw)
        # A second `run()` on the same runner re-arms the watches it retired; a watch
        # that was left alive after a finished run could end a process that has moved
        # on, so the token that tells it the run is live is kept here and nowhere else.
        live = getattr(self, '_watch_live', None) or threading.Event()
        live.set()
        self._watch_live = live
        if limit <= 0 or getattr(self, '_stall_watch', None) is not None:
            return None
        self.artifacts['heartbeat'] = time.monotonic()
        watch = threading.Thread(
            target=stall_watchdog, name='maalimbus-stall', daemon=True,
            args=(lambda: self.artifacts.get('heartbeat', 0.0),),
            kwargs={'limit': limit,
                    'on_stall': lambda probe_changed=None: self._record_stall(
                        limit, probe_changed=probe_changed),
                    'probe': self._screen_answers_a_reread,
                    'alive': live.is_set})
        watch.start()
        self._stall_watch = watch
        # The frame watchdog only catches a recognition call that never returns.
        # A loop that observes happily and journals nothing is the other wedge, so
        # it gets its own watch over the newest event rather than the newest frame.
        raw_progress = self.settings.get('progress_seconds')
        progress = self.PROGRESS_SECONDS if raw_progress is None else float(raw_progress)
        # One live run was given 450 s and took 1058 s because this watch outlived the
        # budget by 2.5x.  A watchdog may never be longer than the run it protects.
        configured = progress
        progress = bounded_limit(progress, getattr(self, 'deadline', None))
        # Once the window was shortened because the run's own budget is running out,
        # a grace window would push the run past that budget again (live 420 s budget
        # took 608.9 s: the watch fired on time, then bought up to two more windows).
        # A clamped watch never asks for grace.
        clamped = progress != configured
        if clamped:
            def on_stall():
                record = self._record_no_progress(progress) or {}
                record['stillness_action'] = 'stop'
                return record
        else:
            on_stall = lambda: self._record_no_progress(progress)
        if progress > 0:
            self.artifacts.setdefault('event_heartbeat', time.monotonic())
            self._progress_watch = threading.Thread(
                target=stall_watchdog, name='maalimbus-progress', daemon=True,
                args=(lambda: self.artifacts.get('event_heartbeat', 0.0),),
                kwargs={'limit': progress, 'on_stall': on_stall, 'alive': live.is_set})
            self._progress_watch.start()
        return watch

    def _screen_answers_a_reread(self):
        """Re-read the current screen once and say whether anything changed."""
        try:
            first = self.device.screencap() if hasattr(self.device, 'screencap') else None
        except Exception:
            return None
        if first is None:
            return None
        time.sleep(1.5)
        try:
            second = self.device.screencap() if hasattr(self.device, 'screencap') else None
        except Exception:
            return None
        if second is None:
            return None
        return bytes(first) != bytes(second)

    def _record_stall(self, limit, *, probe_changed=None):
        """Leave the evidence of the wedge before the process ends itself."""
        heartbeat = self.artifacts.get('heartbeat', 0.0)
        # Name the stillness before acting on it.  With no probe available this is
        # `frozen_page`, which keeps today's behaviour (stop) while recording which of
        # the five kinds the evidence actually supports -- so the next live stop is a
        # lookup, not an investigation.
        from ..screen import stillness as _stillness
        _age = round(time.monotonic() - heartbeat, 1)
        _verdict = _stillness.classify(still_seconds=_age, limit=limit,
                                       page=self.state.get('page'),
                                       probe_changed=probe_changed,
                                       last_event=self.last_event)
        record = {'reason': _verdict['reason'],
                  'stillness_kind': _verdict['kind'],
                  'stillness_action': _verdict['action'],
                  'limit_seconds': limit,
                  'heartbeat_age_seconds': round(time.monotonic() - heartbeat, 1),
                  'step': self.state.get('step'), 'page': self.state.get('page'),
                  'last_event': self.last_event,
                  'in_flight': self._in_flight_report(),
                  'execution_stack':self._execution_stack(),
                  'steps_recorded': len(self.artifacts.get('steps', []))}
        try:
            # The event carried only the heartbeat age, so every diagnosis of this stop
            # had to re-read the whole journal to learn which page and which intent it
            # died on (`packaged-mirror-20261023-060803`: the answer was RESUME_DIALOG and
            # `resume_rejoins_the_run_that_is_already_in_progress`).  The record already
            # knew both; the event did not say.
            self.note('window_stall', reason=record['reason'],
                      limit_seconds=record['limit_seconds'],
                      heartbeat_age=record['heartbeat_age_seconds'],
                      step=record['step'], page=record['page'],
                      last_event=record['last_event'],
                      stillness_kind=record['stillness_kind'],
                      stillness_action=record['stillness_action'])
        except Exception:  # pragma: no cover - a journal may be closing
            pass
        self._write_ending('stall_watchdog', record)
        try:
            write_document(Path(self.directory) / 'agent-stall.json', record)
        except Exception:  # pragma: no cover - the directory may be gone
            pass
        return record

    def _in_flight_report(self):
        """What the loop was waiting on when the journal went quiet.

        A wedge inside a native call writes nothing, so the only witness is memory:
        ``_observe`` stamps the read it entered and ``_act`` stamps the action, and this
        turns the later of those two stamps into the piece of the ending record that
        names the call (and says whether the loop is still inside it).  Both stamps are
        needed: with only reads stamped, a run stuck inside ``run_node`` reported
        ``in_flight: false`` and read as if nothing had been in flight at all.
        """
        stamps = [stamp for stamp in (self.artifacts.get('reading'),
                                      self.artifacts.get('acting'),
                                      self.artifacts.get('admitting'))
                  if stamp and stamp.get('since')]
        if not stamps:
            return None
        stamp = max(stamps, key=lambda item: float(item['since']))
        report = {'phase': stamp.get('phase'), 'page': stamp.get('page'),
                  'age_seconds': round(time.monotonic() - float(stamp['since']), 1),
                  'limit_seconds': stamp.get('limit_seconds')}
        if stamp.get('node'):
            report['node'] = stamp['node']
        if 'lasted_seconds' in stamp:
            report['lasted_seconds'] = stamp['lasted_seconds']
        else:
            report['in_flight'] = True
        return report

    _reading_report = _in_flight_report   # the name D37 shipped under

    def _write_ending(self, stop_path, record):
        """Write the end of a run, whichever watch ended it.

        ``stall_watchdog`` ends the process with ``os._exit(4)``, so the loop's own
        ``mirror_loop_stopped`` never runs for a watchdog stop.  Both watches therefore
        write the stop themselves, through this one function: the canonical record of
        why a run ended must not depend on which path ended it.  The frame watch did
        this and the progress watch did not, so 16 of 51 silent runs (measured on
        ``evidence/runtime`` 2026-10-23 with ``tools/reports/audit_runs.py``) ended on a
        ``window_no_progress`` and no cause at all.
        """
        in_flight = record.get('in_flight') or {}
        fields = {'reason': record.get('reason'), 'stop_path': stop_path,
                  'step': record.get('step'), 'page': record.get('page'),
                  'last_event': record.get('last_event')}
        if record.get('last_page_observation'):
            fields['last_page_observation'] = record['last_page_observation']
        if in_flight:
            fields.update(in_flight_phase=in_flight.get('phase'),
                          in_flight_seconds=in_flight.get('age_seconds'),
                          in_flight=bool(in_flight.get('in_flight')))
            if in_flight.get('node'):
                fields['in_flight_node'] = in_flight['node']
        try:
            self.note('mirror_loop_stopped', **fields)
        except Exception:  # pragma: no cover - a journal may be closing
            pass

    def _execution_stack(self):
        """Bounded locations only: never source text, locals or argument values."""
        import sys,traceback
        frame=sys._current_frames().get(self.artifacts.get('execution_thread_id'))
        if frame is None:return []
        return [dict(file=Path(item.filename).name,line=item.lineno,function=item.name)
                for item in traceback.extract_stack(frame,limit=24)]

    def _record_no_progress(self, limit):
        """Leave the record of a loop that kept looking and stopped moving."""
        heartbeat = self.artifacts.get('event_heartbeat', 0.0)
        reading = self._in_flight_report() or {}
        observation = self.artifacts.get('last_page_observation')
        record = {'reason': 'the_run_kept_observing_without_writing_anything',
                  'limit_seconds': limit,
                  'event_age_seconds': round(time.monotonic() - heartbeat, 1),
                  'step': self.state.get('step'),
                  'page': self.state.get('page') or (observation or {}).get('page'),
                  'last_event': self.last_event, 'in_flight': reading,
                  'execution_stack':self._execution_stack()}
        if observation:
            record['last_page_observation'] = observation
        try:
            self.note('window_no_progress', reason=record['reason'],
                      limit_seconds=record['limit_seconds'],
                      event_age=record['event_age_seconds'], step=record['step'],
                      page=record['page'],
                      in_flight_phase=reading.get('phase'),
                      in_flight_seconds=reading.get('age_seconds'),
                      in_flight=bool(reading.get('in_flight')),
                      **({'in_flight_node': reading['node']} if reading.get('node') else {}))
        except Exception:  # pragma: no cover - a journal may be closing
            pass
        self._write_ending('no_progress_watchdog', record)
        try:
            (Path(self.directory) / 'agent-no-progress.json').write_text(
                json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
        except Exception:  # pragma: no cover
            pass
        return record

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


def _completed_runs(store):
    """The ledger's all-time verified-run total, or 0 when it cannot be read."""
    try:
        return int((store.data or {}).get('completed_runs') or 0)
    except (AttributeError, TypeError, ValueError):
        return 0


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


def _settle(observer, before, before_sha, rounds, interval, deadline, *, on_round=None):
    """Read until the screen moves, at most ``rounds`` times: the window's own loop.

    The first observation is the frame the caller already has; a reading that is
    still the same picture is read again until ``rounds`` is spent. ``changed`` is
    the final reading compared with ``before_sha``: a frame with no hash at all is
    never called a change.
    """
    after = before
    for round_index in range(max(1, rounds)):
        if round_index:
            time.sleep(interval)
        # A re-read must not be able to wait forever: with no deadline the call below
        # could spend minutes inside one screenshot (the 383 s gap in
        # evidence/runtime/packaged-mirror-20261023-134753 had no bound of its own).
        after = observe(observer, bounded_read(deadline))
        # A re-read is a step the run took, so it must be visible in the journal: the
        # 383 s gap in evidence/runtime/packaged-mirror-20261023-134753 was spent here
        # and wrote nothing, which is why it read as a hang of unknown origin.
        if on_round is not None:
            on_round(round_index + 1)
        if after.get('image_sha256') not in (None, before_sha):
            break
    changed = after.get('image_sha256') not in (None, before_sha)
    return after, changed


def one_shot_click(device, observer, box, *, label='one_shot_click', index=None,
                   deadline=None, journal=None, rounds=3, interval=4.0, preflight=None):
    """One diagnostic click on a named box, proved by the frame changing.

    The window's ``--click-box``. It is not part of the dungeon loop: it exists so a
    calibration point can be pressed and watched, and it never plans anything.
    """
    before = observe(observer, deadline)
    if preflight is not None:
        box = preflight(before)
    before_sha = before.get('image_sha256')
    box = [int(value) for value in box]
    inset = inset_box(tuple(box), .3)
    x, y, w, h = inset
    point = (random.randint(x, x + max(1, w)), random.randint(y, y + max(1, h)))
    delay = random.randint(350, 750)
    label = label if index is None else '%s[%d]' % (label, index)
    if journal is not None:
        journal.record('one_shot_intent', label=label, box=box, point=list(point),
                       delay_ms=delay)
    device.click(point[0], point[1])
    time.sleep(delay / 1000)
    after, changed = _settle(observer, before, before_sha, rounds, interval, deadline,
                            on_round=(None if journal is None
                                      else lambda index: journal.record('window_reobserve', round=index)))
    return {'label': label, 'action': 'click', 'target': box,
            'click_point': list(point), 'delay_ms': delay,
            'page_before': before.get('scene'), 'page_after': after.get('scene'),
            'scene_before': before.get('scene'), 'scene_after': after.get('scene'),
            'observation': before, 'settled': after, 'passed': bool(changed),
            'reason': ('one_shot_screen_changed' if changed
                       else 'one_shot_screen_unchanged')}


def one_shot_swipe(device, observer, parts, *, label='one_shot_click', index=None,
                   deadline=None, journal=None, rounds=3, interval=4.0):
    """One diagnostic drag, proved by the frame changing (the window's ``--swipe``)."""
    before = observe(observer, deadline)
    before_sha = before.get('image_sha256')
    parts = [int(value) for value in parts]
    duration = parts[4] if len(parts) > 4 else 600
    label = '%s_swipe' % label if index is None else '%s_swipe[%d]' % (label, index)
    if journal is not None:
        journal.record('one_shot_intent', label=label, gesture='swipe',
                       points=list(parts), duration_ms=duration)
    device.swipe(parts[0], parts[1], parts[2], parts[3], duration)
    time.sleep(max(0.6, duration / 1000))
    after, changed = _settle(observer, before, before_sha, rounds, interval, deadline,
                            on_round=(None if journal is None
                                      else lambda index: journal.record('window_reobserve', round=index)))
    return {'label': label, 'action': 'swipe', 'target': parts,
            'duration_ms': duration,
            'page_before': before.get('scene'), 'page_after': after.get('scene'),
            'scene_before': before.get('scene'), 'scene_after': after.get('scene'),
            'observation': before, 'settled': after, 'passed': bool(changed),
            'reason': ('one_shot_screen_changed' if changed
                       else 'one_shot_screen_unchanged')}


def observed_page(observer, registry, settings, *, journal=None, deadline=None):
    """The zero-input read the window's ``--observe-page`` prints."""
    record = observe(observer, deadline)
    page = resolve_scene(registry, observer.directory, record)
    frames = sorted(Path(observer.directory).glob('frame-*.png'))
    tokens = [[item['text'], list(item['box']), round(item['score'], 3)]
              for item in record.get('ocr') or []]
    return {'scene': record.get('scene'), 'page': page, 'size': record.get('size'),
            'floor': record.get('floor'), 'pack': record.get('pack'),
            'wave': record.get('wave'), 'turn': record.get('turn'),
            'start_box': record.get('start_box'),
            'auto_assign_buttons': record.get('auto_assign_buttons'),
            'sha256': record.get('image_sha256'),
            'frame': None if not frames else frames[-1].name, 'tokens': tokens}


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


def _build_id():
    """The commit this app was frozen from, or None when it cannot be read.

    A recovery recorded without it cannot be compared against a fix: the audit read
    196 recoveries with `named: 0` and called the decision table dead, when every one
    of them predated the recorder (`frozen build: 5973462a`).  Recording the build
    beside the decision makes "0 named" mean one thing only.
    """
    import json
    for candidate in (ROOT / 'build-info.json', ROOT / 'dist' / 'MaaLimbus' / 'build-info.json'):
        try:
            return json.loads(candidate.read_text(encoding='utf-8')).get('source_commit')
        except (OSError, ValueError):
            continue
    return None

def _header_was_read(record):
    """Does this frame print the floor header the map identity starts from?"""
    from ..mirror_map import map_vision
    from ..screen.vision import Text
    try:
        return map_vision.floor_label([Text(r.get('text', ''), tuple(r.get('box') or ()),
                                            r.get('score', 0.0))
                                       for r in record.get('ocr') or ()],
                                      tuple(record.get('size') or (1920, 1080))) is not None
    except (TypeError, ValueError):
        return False


def _panel_on_screen(record):
    """Is the node panel (the one screen that also offers destinations) on screen?"""
    from ..mirror_map import map_vision
    from ..screen.vision import Text
    try:
        return map_vision.node_panel([Text(r.get('text', ''), tuple(r.get('box') or ()),
                                           r.get('score', 0.0))
                                      for r in record.get('ocr') or ()],
                                     tuple(record.get('size') or (1920, 1080)))
    except (TypeError, ValueError, AttributeError):
        return None


STEP_PRIORITY = ('train_next', 'edge', 'line', 'adjacent')


def step_preference(record):
    """Who goes first, as one table instead of three `if`s racing (D404).

    `train_next` (the head marker extrapolation), `edge_target` (the arrow the game draws)
    and `line_lit` (the bright line to a neighbour) each used to reorder the list on their
    own, so whichever ran later that frame won and the target alternated between two tiles
    (live `-172640`: 8 superseded, one step never settled).  The priority is now data:
    read every mechanism's answer from the record, keep the first one that is present, and
    let the caller append the rest unchanged.
    """
    answers = {}
    train = record.get('map_train_next') or {}
    if train.get('box'):
        answers['train_next'] = [int(v) for v in train['box']]
    edge = record.get('map_edge_only') or {}
    if edge.get('edge'):
        answers['edge'] = [int(v) for v in edge['edge']]
    step = record.get('map_edge_step') or {}
    if step.get('step'):
        answers['line'] = [int(v) for v in step['step']]
    for name in STEP_PRIORITY:
        if name in answers:
            return name, answers[name]
    return None, None
