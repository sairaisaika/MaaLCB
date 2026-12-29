"""What one start of the loop was asked to do, and whether it may touch the game."""
from __future__ import annotations

import json
from pathlib import Path

from ..common.runtime_paths import ROOT
from ..shop.shop_settings import CARRY_CAP_COINS
from .loop_limits import RECOVERY_LADDER

#: the observation pipeline ``prepare()`` writes; the window drives these nodes and
#: an agent action registers the matching custom recognitions/actions.
PIPELINE = {
    'WindowMapObserve': {
        'recognition': 'DirectHit', 'action': 'Custom',
        'custom_action': 'limbus_map_observe',
        'pre_delay': 0, 'post_delay': 0,      # the framework's own default is 0.2 s each
        'max_hit': 1, 'next': [], 'on_error': [],
    },
    'WindowBattleObserve': {
        'recognition': 'DirectHit', 'action': 'Custom',
        'custom_action': 'limbus_battle_observe',
        'pre_delay': 0, 'post_delay': 0,      # the framework's own default is 0.2 s each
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
