"""The map: where the party stands, which node is next, and what a node click did."""
from __future__ import annotations

import cv2
import time
from pathlib import Path

from ...device.native_gestures import frame_coordinates
from ...mirror_map import map_dispatch, map_vision
from ...mirror_map.map_vision import gold_marks, map_header, movement_between
from ...screen.pages import superseded_click
from ...screen.vision import Text
from ..frames import frame_file, frame_for, latest_frame
from ..loop_limits import (
    BLIND_MAP_STEPS, MAP_HEADER_UNIDENTIFIED, MAP_PARTY_CACHE_SECONDS, MAP_PROGRESS_CONTROL, MIN_SETTLE,
    map_refusal_streak)
from ..map_nodes import (
    _far_apart, blind_map_boxes, box_key, candidates_of, next_untried, node_badge_template, one_step_from,
    party_anchor_gap, party_anchor_source, party_point, party_probe, pending_target)
from ..map_view import ViewHands, normalise_view
from ..page_facts import _header_was_read, _panel_on_screen, resolve_scene
from ..window import CLICK


class MapSteps:
    """The map: where the party stands, which node is next, and what a node click did."""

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
            from ...mirror_map.map_node_geometry import connected_rooms
            connected=connected_rooms(image_now,template=node_badge_template()) if header else []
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
        from ...evidence.evidence_capacity import FreshPlanningRequired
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
                    from ..run_wiring import own_node_offer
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
            from ..run_wiring import own_node_box
            _owed = own_node_box(tick.record['map_party'], tick._side_hint)
            self.note('map_own_node_offered', box=_owed, party=list(tick.record['map_party']),
                      after='the_previous_session_ended_in_a_battle', input_sent=False)
            tick.candidates = [_owed]
        if tick.candidates is not None:
            # Nothing ahead, twice: the party may be standing on a battle it still owes.
            from ..run_wiring import own_node_offer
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

    def _step_bind_map_escape(self, tick):
        """The map offers nothing: go back through the pause menu."""
        # Every node ahead refused: the battle the party stands on may still be owed.
        # Its node is pressed once before the panel, or before the stop when the
        # panel came first (see `run_wiring.escape_own_node`).
        _own_node_first=None
        if not tick.settings.observe_only and not tick.stop_requested:
            from ..run_wiring import escape_own_node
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
