import hashlib
import json
import os
import random
import re
import time
import traceback
from datetime import datetime, timezone
from functools import partial, wraps
from pathlib import Path
from types import SimpleNamespace

import cv2
from maa.custom_action import CustomAction
from maa.custom_recognition import CustomRecognition
from maa.pipeline import JOCR, JRecognitionType, JTemplateMatch
from maa.toolkit import Toolkit

from maalimbus.screen.vision import Text, classify, find, inset_box
from maalimbus.team.team_vision import CARD_COUNT
from maalimbus.device.windows_preflight import check_window, InputPermissionError
from maalimbus.device.adb_preflight import controller_foreground
from maalimbus.common.controller_lease import ControllerLease
from maalimbus.gifts.gift_vision import GiftCatalog
from maalimbus.common.jobs import screencap
from maalimbus.mirror import runner
from maalimbus.report import event_log
from maalimbus.device import input_helpers
from maalimbus.common import workspace
from maalimbus.common.runtime_paths import ROOT, data_directory, ledger_path
from maalimbus.mirror.theme_vision import ThemeCatalog, theme_page
from maalimbus.team.deployment import deployment_page,badge_rois
from maalimbus.battle.battle_vision import BattleCatalog,planning_anchors,battle_hud,detail_back_box,auto_assign_plan,auto_assign_buttons,begin_turn_plan,start_button,turn_signature
from maalimbus.mirror import star_vision
from maalimbus.gifts import initial_gifts
from maalimbus.mirror_map.map_vision import (map_header, node_panel, party_point, pre_battle_team_page,
                                     route_decision)
from maalimbus.common.storage import read_json
from maalimbus.common.storage import RunStore
from maalimbus.settings.global_settings import apply_builds, collect_builds, ensure_teams
from maalimbus.report.player_log import PlayerLog, step_line
from maalimbus.report.stop_sentences import duration, skipped
from maalimbus.settings.task_preferences import TaskPreferences, collect_mirror_queue


def guarded_callback(failed_result, *, new_task=False):
    """Never let Python exceptions become undefined Maa C callback returns.

    A fault latches this Agent instance closed, including recognition alternatives.
    Journal failures cannot undo the latch or escape the callback boundary.
    The latch belongs to the task it happened in: one Agent serves a whole task list, so
    the callback that begins a new task (`new_task`) runs, and clears it itself.
    """
    def decorate(callback):
        @wraps(callback)
        def guarded(self, context, argv):
            recognition = self if callback.__name__ == 'analyze' else self.recognition
            if getattr(recognition, 'callback_failure', None) is not None and not new_task:
                return failed_result
            try:
                return callback(self, context, argv)
            except Exception as error:
                failure = dict(callback=type(self).__name__,
                    node=getattr(argv, 'node_name', ''), error_type=type(error).__name__,
                    error=str(error), traceback=traceback.format_exc(),
                    verified_clear=False)
                recognition.callback_failure = failure
                try:
                    recognition.journal.record('callback_failed', **failure)
                except Exception:
                    # Retain the failure in memory even when the evidence disk fails.
                    failure['journal_failed'] = True
                return failed_result
        return guarded
    return decorate


def _json_or_named(data):
    """JSON that always writes, naming a field it could not represent (D194/D195).

    A frame row is a diagnostic answer about one frame: a cycle or a framework object in
    `extra` may not cost the whole answer, and a cycle defeats `default=str` as well, so a
    value that cannot be represented becomes its own `repr`.
    """
    try:
        return json.dumps(data, ensure_ascii=False, indent=2, default=str)
    except (TypeError, ValueError):
        safe, dropped = {}, []
        for key, value in data.items():
            try:
                json.dumps(value, ensure_ascii=False, default=str)
            except (TypeError, ValueError):
                safe[key] = repr(value)[:400]
                dropped.append(key)
            else:
                safe[key] = value
        if dropped:
            safe['journal_fields_dropped'] = dropped
        return json.dumps(safe, ensure_ascii=False, indent=2, default=str)


def frame_box(box, width, height):
    """An OCR box as whole pixels inside the image, the shape every frame reader checks.

    A reader that scales a region read from the 1280x720 reference space hands over
    fractional boxes; live pi-20261128-072916 wrote the faint floor-name row as
    [28.5, 259.5, 303.0, 88.5], and the shop transaction's strict reader refused the
    whole map frame ("Invalid shop OCR record"), which ended the run on its first step.
    """
    try:
        x, y, w, h = (int(round(float(v))) for v in box)
    except (TypeError, ValueError):
        return box
    x = min(max(x, 0), max(width - 1, 0))
    y = min(max(y, 0), max(height - 1, 0))
    return [x, y, max(1, min(w, width - x)), max(1, min(h, height - y))]


class Journal:
    #: The task's log in the client (player_log.PlayerLog), fed the rows as they are written.
    player = None

    def __init__(self, directory, *, history_maintenance=False):
        self.directory = Path(directory)
        self.history_maintenance = history_maintenance
        self.directory.mkdir(parents=True, exist_ok=True)
        # Explicit evidence directories can be reused after a bounded stop. Never
        # overwrite a frame already referenced by a transaction or run ledger.
        self.index = max((int(p.stem.split('-')[-1]) for p in self.directory.glob('frame-*')
                          if p.suffix in ('.json','.png') and p.stem.split('-')[-1].isdigit()),default=0)
        self.capacity_scope = None
        self.capacity_scope_provider = None
        self.capacity_successor_size = None
        self.capacity_progress = None
        self._step_attempt = 0
        self._step_active = False
        self._step_first_index = self.index
        self._input_check_started = False
        self._last_diagnostic_step = 0
        self._diagnostic_samples = []

    def begin_step(self):
        self._step_attempt += 1
        self._step_active = True
        self._step_first_index = self.index
        self._input_check_started = False

    def finish_diagnostic_sample(self, sample):
        """Keep the first and latest originals from the owner's passive wait."""
        samples = self._diagnostic_samples
        if sample is None or not self._step_active or self._input_check_started:
            samples.clear()
            return
        if self._last_diagnostic_step + 1 != self._step_attempt:
            samples.clear()
        self._last_diagnostic_step = self._step_attempt
        owner, scene, name, image_hash = sample
        phase = (owner, scene)
        if samples and phase != samples[-1][0]:
            samples.clear()
        if samples and name == samples[-1][1] and self.index == self._step_first_index:
            return  # Recognition reused the last observation; no new payload.
        # A step reads the page once, or twice when the first read named no page and
        # the loop read again at once (`reread_unknown`). Both are polls of this wait:
        # live pi-20261130-173854 took two frames in each of 282 battle-animation
        # steps, and a rule that knew only one-frame steps released none of them.
        captured = [f'frame-{number:04d}' for number in range(self._step_first_index + 1, self.index + 1)]
        if not 1 <= len(captured) <= 2 or name not in captured or not image_hash:
            samples.clear()
            return
        read = []
        for frame in captured:
            path = self.directory / (frame + '.json')
            try:
                body = path.read_bytes()
                row = json.loads(body)
            except (OSError, ValueError):
                samples.clear()
                return
            shot = row.get('image_sha256') if isinstance(row, dict) else None
            if (not isinstance(row, dict) or row.get('scene') != scene or not shot
                    or (frame == name and shot != image_hash)):
                samples.clear()
                return
            read.append((phase, frame, shot, hashlib.sha256(body).hexdigest()))
        # Only a step whose every frame is this wait's own adds to it.
        for entry in read:
            samples.append(entry)
            self._release_superseded_sample(owner, scene)

    #: How long one read of what the program's state pins is trusted inside one passive
    #: wait. The read costs 0.45 s on the live installation (measured 2026-12-01) and a
    #: battle animation releases a frame at nearly every poll; a wait sends no input and
    #: writes no transaction, so nothing new can pin its frames while it lasts.
    SAMPLE_PIN_SECONDS = 30.0

    def _sample_pins(self, root, first):
        from maalimbus.common import workspace
        cached = getattr(self, '_diagnostic_pins', None)
        now = time.monotonic()
        if cached is None or cached[0] != (str(root), first) or now - cached[1] > self.SAMPLE_PIN_SECONDS:
            cached = ((str(root), first), now, workspace.protected_evidence(root))
            self._diagnostic_pins = cached
        return cached[2]

    def _release_superseded_sample(self, owner, scene):
        """With three samples of one wait in hand, release the middle one."""
        samples = self._diagnostic_samples
        if len(samples) < 3:
            return
        first, middle, last = samples
        samples[:] = [last] if first[2] == last[2] != middle[2] else [first, last]
        # An intervening visual change bracketed by two identical frames may
        # be a transient dialog. Keep its PNG even during the loading wait.
        if len(samples) == 1:
            return
        old_image = self.directory / (middle[1] + '.png')
        old_record = old_image.with_suffix('.json')
        details = dict(owner=owner, scene=scene, frame=middle[1], image_sha256=middle[2],
                       record_sha256=middle[3], input_sent=False, reason='superseded_passive_poll')
        try:
            pixels = old_image.read_bytes()
            if (hashlib.sha256(pixels).hexdigest() != middle[2]
                    or hashlib.sha256(old_record.read_bytes()).hexdigest() != middle[3]):
                return
            from maalimbus.evidence import capture_retention
            root, _ = capture_retention.roots(ROOT)
            inside = None
            if old_image.resolve().is_relative_to(root):
                inside = capture_retention._plain(old_image, root)
                capture_retention._plain(old_record, root)
                protected = self._sample_pins(root, first[1])
                if old_image.resolve() in protected or old_record.resolve() in protected:
                    return
            self.record('diagnostic_sample_release_intent', durable=True, **details)
            archived = None
            if inside is not None:
                # The user's rule (2026-11-22): evidence leaves the project for the archive
                # beside it and is never deleted here; the archive is trimmed by its own
                # setting. Until 2026-12-01 this release unlinked the frame.
                archived = capture_retention.retire_capture(inside, root, middle[2])
            else:
                old_image.unlink()      # a folder outside the installation has no archive
        except (OSError, ValueError):
            return  # A locked image stays available for later maintenance.
        self.record('diagnostic_sample_released', bytes=len(pixels), archived=archived, **details)

    def end_step(self):
        self._step_active = False

    def before_input(self, kind, payload):
        self._input_check_started = True
        self._diagnostic_samples.clear()
        from maalimbus.evidence.evidence_capacity import EvidenceCapacity, EvidenceCapacityUnavailable, FreshPlanningRequired
        before = self.directory / ('frame-%04d.json' % self.index)
        scope = (self.capacity_scope_provider() if self.capacity_scope_provider is not None
                 else self.capacity_scope)
        try:
            options=({'successor_size':self.capacity_successor_size}
                     if self.capacity_successor_size is not None else {})
            from maalimbus.evidence.native_image_archive import verified_reads
            with verified_reads(on_progress=self.capacity_progress):
                admission = EvidenceCapacity(ROOT, live=not self.history_maintenance).admit(
                    before, kind=kind, payload=payload,
                                                        scope=scope,**options)
        except (ValueError, OSError) as error:
            raise EvidenceCapacityUnavailable(str(error)) from error
        self.record('evidence_capacity_admitted', kind=kind, **admission)
        if kind!='plan' and admission.get('storage_maintenance'):
            self.record('evidence_capacity_refresh_required',kind=kind,input_sent=False)
            raise FreshPlanningRequired('Fresh planning required after pre-dispatch storage maintenance')
        return admission

    def record(self, event, *, durable=False, **details):
        data = {'event': event, 'utc': datetime.now(timezone.utc).isoformat(), **details}
        if self._step_active:
            data['step_attempt'] = self._step_attempt
        path = self.directory / 'events.jsonl'
        with path.open('a', encoding='utf-8') as file:
            start = file.tell()
            # A journal write is a diagnostic: a field that will not serialise (a cycle,
            # a framework object) is dropped by name instead of ending a healthy run (D194).
            try:
                line = json.dumps(data, ensure_ascii=False)
            except (TypeError, ValueError):
                kept, dropped = {}, []
                for key, value in data.items():
                    try:
                        json.dumps(value, ensure_ascii=False)
                    except (TypeError, ValueError):
                        dropped.append(key)
                    else:
                        kept[key] = value
                kept['journal_fields_dropped'] = dropped
                line = json.dumps(kept, ensure_ascii=False, default=str)
            file.write(line + chr(10))
            if durable:
                file.flush()
                os.fsync(file.fileno())
            end = file.tell()
        runner.journal_appended(path, start, end, line)
        if self.player is not None:
            self.player.feed(data)

    def needs_fresh_capture(self, name):
        """An unchanged picture may still need a newly published native record."""
        from maalimbus.evidence.evidence_capacity import EvidenceCapacity,refresh_required
        pool=EvidenceCapacity(ROOT)
        path=(self.directory/(str(name)+'.json')).resolve()
        if not path.is_relative_to(pool.root):return False
        owner=pool.load().get('owner') or {}
        return bool(refresh_required(owner)
                    and owner.get('frame')==str(path.relative_to(pool.root)))

    def frame(self, frame, records, scene, **extra):
        from maalimbus.evidence.evidence_capacity import (EvidenceCapacity,validate_capture_image,
                                                validate_capture_metadata)
        # New native provenance is plain data. Do not let logging's default=str
        # hide an internal OCR object as a string that downstream readers expect
        # to be a record. Older raw evidence remains byte-for-byte unchanged.
        local=extra.get('local_ocr',[])
        if not isinstance(local,list) or any(not isinstance(row,dict) for row in local):
            raise ValueError('Native local OCR provenance must be a list of records')
        try:json.dumps(local,allow_nan=False)
        except (TypeError,ValueError) as error:
            raise ValueError('Native local OCR provenance must contain plain finite JSON data') from error
        validate_capture_image(frame)
        name = f'frame-{self.index + 1:04d}'
        ok, encoded = cv2.imencode('.png', frame, [cv2.IMWRITE_PNG_COMPRESSION, FRAME_PNG_LEVEL])
        if not ok:
            raise OSError('Evidence screenshot could not be saved')
        pixels = encoded.tobytes()
        data = {'frame': name, 'scene': scene, 'size': [frame.shape[1], frame.shape[0]],
                'utc': datetime.now(timezone.utc).isoformat(),
                'image_sha256': hashlib.sha256(pixels).hexdigest(),
                'ocr': [{'text': t.text, 'score': t.score, 'box': frame_box(t.box, frame.shape[1], frame.shape[0])}
                        for t in records],**extra}
        metadata = _json_or_named(data).encode('utf-8')
        validate_capture_metadata(metadata)
        # Reserve the pair and stop-report room before creating either file.
        # Review-bundle copies reserve their additional space separately.
        from maalimbus.evidence.native_image_archive import verified_reads
        from maalimbus.evidence.evidence_capacity import EvidenceCapacityUnavailable
        try:
            with verified_reads(on_progress=self.capacity_progress):
                capacity = EvidenceCapacity(ROOT, live=not self.history_maintenance)
                if not capacity.consume_capture(self.directory, len(pixels)+len(metadata)):
                    if self.directory.resolve().is_relative_to(capacity.root):
                        capacity.reserve_space(self.directory, len(pixels)+len(metadata)+2_000_000)
        except (OSError, ValueError) as error:
            raise EvidenceCapacityUnavailable(str(error)) from error
        (self.directory / (name + '.png')).write_bytes(pixels)
        (self.directory / (name + '.json')).write_bytes(metadata)
        self.index += 1
        return name



def frame_identity(directory, name):
    """The picture's own name, read from the frame record the recorder just wrote (D105).

    The journal row used to carry `frame` (a fresh file name per read, so it names the
    *file*, not the picture) and no hash, which is why D104's frozen-screen rule could
    never fire: over `packaged-mirror-20261024-072236` all 97 `map_observed` rows had
    `image_sha256` absent. The frame JSON already holds the hash, so the row copies it.
    """
    if not name:
        return None
    path = Path(directory) / (str(name) + '.json')
    try:
        return json.loads(path.read_text(encoding='utf-8')).get('image_sha256')
    except (OSError, ValueError):
        return None


def in_roi(record, roi, size):
    """Whether a record's centre sits inside ``roi`` (normalised 0..1 corners)."""
    x, y, w, h = record.box
    cx, cy = (x + w / 2) / size[0], (y + h / 2) / size[1]
    return roi[0] <= cx <= roi[2] and roi[1] <= cy <= roi[3]


class LimbusRecognition(CustomRecognition):
    @staticmethod
    def card_box(rows, band=200):
        """Join the rows one card label was read as into a single click box.

        A label is sometimes OCR'd as two stacked rows ('Mirror' / 'Dungeons'),
        which used to answer "not exactly one match" and leave the node without a
        click box -- the DRIVE page then repeated its plan until the loop stopped
        on `the_same_plan_repeated` (live
        evidence/runtime/packaged-mirror-20261021-210039). Rows whose centres sit
        within ``band`` pixels of the first row belong to the same card; a row from
        another card is left out rather than swallowed.
        """
        first = rows[0]
        same = [b for b in rows
                if abs((b[1] + b[3] / 2) - (first[1] + first[3] / 2)) <= band]
        x0 = min(b[0] for b in same); y0 = min(b[1] for b in same)
        x1 = max(b[0] + b[2] for b in same); y1 = max(b[1] + b[3] for b in same)
        return (x0, y0, x1 - x0, y1 - y0)

    def __init__(self, locale='en', journal=None):
        super().__init__()
        self.locale = json.loads((ROOT / f'assets/resource/{locale}/locale.json').read_text(encoding='utf-8'))
        # The verified anchor boxes (the same registry the driver plans with) so a page
        # can ask for a narrow read of its own cards, not just the whole screen.
        self.control_registry=json.loads(runner.REGISTRY.read_text(encoding='utf-8'))
        self.controls = runner.controls_by_id(self.control_registry)
        self.journal = journal or Journal(os.environ.get('MAALIMBUS_EVIDENCE', ROOT / 'evidence/runtime/agent'))
        self.cache = None
        self.last_frame = None
        self.last_scene = None
        self.locale_name = locale
        self.gifts = None
        self.themes = None
        self.battle = None
        self.battle_before = None
        self.callback_failure = None
        self.input_validator = None
        self.last_timing = None
        self.last_battle_detail = None

    def theme_catalog(self):
        if self.themes is None:
            self.themes=ThemeCatalog(ROOT/'assets/resource/base')
        return self.themes

    def gift_catalog(self):
        if self.gifts is None:self.gifts=GiftCatalog(ROOT/'assets/resource/base')
        return self.gifts

    def battle_catalog(self):
        if self.battle is None:self.battle=BattleCatalog(ROOT/'assets/resource/base')
        return self.battle

    def timing_fields(self):
        """How long the last read spent on each phase, or nothing when it was cached.

        D68 made every observation row say how long the read took, which could not say
        which half spent it; D69 then priced the capture at 0.05 s of 1.44 s, leaving
        ~1.39 s of recognition in a single unexplained number. These are the three parts
        of that number (D70). A cached read reports nothing, because nothing was spent.
        """
        record = getattr(self, 'last_timing', None) or {}
        if record.get('cached') or record.get('total_seconds') in (None, 0.0):
            return {}
        return dict(ocr_seconds=record.get('frame_seconds'),
                    roi_seconds=record.get('roi_seconds'),
                    classify_seconds=record.get('classify_seconds'),
                    roi_reads=record.get('roi_calls'))

    def peek(self, context, controller):
        """Look at the screen and write nothing: the page's name by one full-frame read.

        A page read (`observe`) stores a screenshot, a record and its bookkeeping, about
        half a second each time, and during a battle's animation the loop only wants to
        know whether the board is back. Other MAA projects (MaaEnd, M9A and the
        framework's own `save_on_error`, compared on 2026-12-02) recognise in
        milliseconds and store a picture only when something fails. This is that look:
        one screenshot, one OCR, the classifier; no frame, no record, no journal row.
        The name it returns decides nothing by itself: the loop follows it with a full
        read before any input.
        """
        screencap(controller, timeout=5)
        image = controller.cached_image
        digest = hashlib.sha256(image.tobytes()).hexdigest()
        seen = getattr(self, 'peeked', None)
        if seen is not None and seen[0] == digest:
            return seen[1]
        detail = context.run_recognition_direct(JRecognitionType.OCR, JOCR(threshold=.2), image)
        if detail is None:
            return None
        records = []
        for result in detail.all_results:
            if hasattr(result, 'text'):
                b = result.box
                box = (b.x, b.y, b.w, b.h) if hasattr(b, 'x') else tuple(b)
                records.append(Text(result.text, box, result.score))
        scene = classify(records, self.locale, (image.shape[1], image.shape[0]))
        self.peeked = (digest, scene)
        return scene

    def _name_map_or_pack(self, look):
        """A map, a battle's turn counter or a theme pack page that the caption reader missed."""
        if look.scene in ('MAP','UNKNOWN'):
            header=map_header(look.records,look.size)
            labels=find(look.records,r'^Exploring$',(.02,.10,.14,.17),look.size,.9)
            floors=find(look.records,r'^Floor$',(.12,.10,.20,.17),look.size,.9)
            joined=find(look.records,r'^Exploring\s*Floor$',(.02,.10,.20,.17),look.size,.9)
            label_gate=(len(labels)==len(floors)==1 and not joined) or (len(joined)==1 and not labels and not floors)
            # Full-frame detection can read 'ExploringeFlapr' during the map's
            # glow. A unique known pack line is an independent gate for the same
            # exact caption/digit pair; neither a pending drag nor artwork is used.
            from maalimbus.mirror.theme_vision import ThemeCatalog
            pack_rows=find(look.records,r'^.{4,80}$',(.02,.17,.29,.215),look.size,.9)
            pack_gate=(len(pack_rows)==1 and ThemeCatalog(ROOT/'assets/resource/base').identity(pack_rows[0].text) is not None)
            if ((header and header.floor is None and label_gate) or (header is None and pack_gate)):
                w,h=look.size
                readings=[]
                from maalimbus.mirror_map.map_vision import HEADER_PATTERN
                for source_roi,expected in (((364,134,36,40),r'^[1-5]$'),
                                           ((370,136,25,37),r'^[1-5]$'),
                                           ((55,120,370,65),HEADER_PATTERN)):
                    roi=tuple(round(v*(w/1920 if i%2==0 else h/1080)) for i,v in enumerate(source_roi))
                    detail=look.roi_direct(JRecognitionType.OCR,
                        JOCR(roi=roi,only_rec=True,expected=[expected],threshold=.9),look.image)
                    found=detail.filtered_results if detail is not None and detail.hit else []
                    readings.append((roi,found))
                    look.map_local.append(dict(purpose='map_floor_header',roi=list(roi),
                        results=[dict(text=r.text,score=r.score) for r in found]))
                digit,second,caption=(reading[1] for reading in readings)
                match=re.fullmatch(HEADER_PATTERN,caption[0].text.strip(),re.I) if len(caption)==1 else None
                if (len(digit)==len(second)==len(caption)==1 and match and match.group(1)
                        and digit[0].text.strip()==second[0].text.strip()==match.group(1)):
                    label_records=labels+floors+joined
                    look.records=[t for t in look.records if all(t is not label for label in label_records)]
                    look.records.append(Text(caption[0].text,readings[2][0],min(digit[0].score,second[0].score,caption[0].score)))
        if look.scene in ('UNKNOWN','BATTLE_HUD') and len(find(look.records,r'^TURN$',(.0,.06,.06,.13),look.size,.9))==1 and auto_assign_buttons(look.records,look.size) is not None:
            w,h=look.size;roi=(round(68*w/1920),round(90*h/1080),round(82*w/1920),round(40*h/1080))
            detail=look.roi_direct(JRecognitionType.OCR,
                JOCR(roi=roi,only_rec=True,expected=[r'^\d{1,3}$'],threshold=.9),look.image)
            if detail is not None and detail.hit:
                x,y,rw,rh=roi
                look.records=[t for t in look.records if not (x<=t.box[0]+t.box[2]/2<=x+rw and y<=t.box[1]+t.box[3]/2<=y+rh)]
                for result in detail.filtered_results:look.records.append(Text(result.text,roi,result.score))
        from maalimbus.mirror.theme_vision import selection_floor,selection_header
        if (look.scene=='UNKNOWN' and selection_header(look.records,look.size) is not None
                and not find(look.records,r'^Pack\s*Search$',(.10,0,.21,.10),look.size,.9)):
            w,h=look.size
            for crop in ((174,31,69,25),(176,32,66,22),(178,35,60,17)):
                roi=tuple(round(v*s) for v,s in zip(crop,(w/1280,h/720,w/1280,h/720)))
                detail=look.roi_direct(JRecognitionType.OCR,
                    JOCR(roi=roi,only_rec=True,expected=[r'^Pack\s*Search$'],threshold=.9),look.image)
                found=detail.filtered_results if detail is not None and detail.hit else []
                look.map_local.append(dict(purpose='theme_pack_search',roi=list(roi),
                    results=[dict(text=r.text,score=r.score) for r in found],
                    readings=[dict(text=r.text,score=r.score) for r in detail.all_results] if detail else []))
                if len(found)==1:
                    look.records.append(Text(found[0].text,roi,found[0].score));break
        if look.scene=='UNKNOWN' and selection_floor(look.records,look.size) is not None:
            # Decorations beside HARD confuse the detector. Independent page
            # controls gate a narrow recognizer; unchanged .9 confidence gate.
            w,h=look.size;roi=(round(1372*w/1920),round(48*h/1080),round(64*w/1920),round(38*h/1080))
            detail=look.roi_direct(JRecognitionType.OCR,
                JOCR(roi=roi,only_rec=True,expected=[r'^HARD$'],threshold=.9),look.image)
            if detail is not None and detail.hit:
                look.records=[t for t in look.records if not (t.text.strip()=='HARD'
                         and .61<=(t.box[0]+t.box[2]/2)/w<=.83
                         and 0<=(t.box[1]+t.box[3]/2)/h<=.13)]
                for result in detail.filtered_results:
                    look.records.append(Text(result.text,roi,result.score))

    def _name_team_or_star(self, look):
        """The starting gifts, the starlight pages, the team pages and the pack page by their pictures."""
        from maalimbus.mirror.theme_vision import selection_floor
        if look.scene=='UNKNOWN' and initial_gifts.page(look.records,look.size,self.locale):
            look.scene='INITIAL_GIFTS'
        if look.scene=='UNKNOWN' and star_vision.page(look.records,look.size,self.locale) and star_vision.grid(look.image):
            look.scene='STAR_GRACES'
        if look.scene=='UNKNOWN' and deployment_page(look.records,self.locale,(look.image.shape[1],look.image.shape[0])):
            look.scene='DEPLOYMENT'
        look.local=look.map_local
        if look.scene in ('UNKNOWN','BATTLE_HUD'):
            from maalimbus.battle.battle_counter_native import repair_turn
            look.records,turn_local=repair_turn(look.roi_direct,look.image,look.records)
            look.local.extend(turn_local)
        if look.scene=='DEPLOYMENT':
            # Isolated ordinal digits are often absent from the full-frame text
            # detector. Recognize only the small badge strips, retaining ROIs.
            for sinner,roi in badge_rois((look.image.shape[1],look.image.shape[0])).items():
                detail=look.roi_direct(JRecognitionType.OCR,
                    JOCR(roi=roi,only_rec=True,expected=[r'^\s*(?:[1-9]|1[0-2])\s*$'],threshold=.85),look.image)
                if detail is None:raise RuntimeError('Maa local deployment OCR did not return evidence')
                x,y,w,h=roi
                look.records=[t for t in look.records if not (x<=t.box[0]+t.box[2]/2<=x+w and y<=t.box[1]+t.box[3]/2<=y+h)]
                found=[]
                if detail.hit:
                    for result in detail.all_results:
                        if hasattr(result,'text'):
                            b=result.box;box=(b.x,b.y,b.w,b.h) if hasattr(b,'x') else tuple(b)
                            look.records.append(Text(result.text,box,result.score))
                            found.append(dict(text=result.text,score=result.score,box=box))
                look.local.append(dict(sinner=sinner,roi=roi,only_rec=True,results=found))
        if look.scene=='UNKNOWN' and theme_page(look.image,self.theme_catalog(),look.records,self.locale):
            look.scene='THEME_PACKS'
        if look.scene=='UNKNOWN':
            if selection_floor(look.records,look.size) is not None:
                look.scene='THEME_PACKS' # Page identity only; mode/action gates remain.

    def _name_pack_node_or_map(self, look):
        """Read a pack page more closely; name a node panel and a map by their headers."""
        if look.scene=='THEME_PACKS':
            # Here, after the page is known: the first classification is often UNKNOWN
            # and the theme page is proven only by theme_page/selection_floor above (live pi-20261129-225552
            # frame-0008: the page was THEME_PACKS, the enlarged reads never ran, and
            # the floor 5 Burn pack with LV +3 was left out again).
            # The cards' "LV +N" (levels for our identities) is too small for the
            # full-frame read; read their bottom band enlarged (pack_levels).
            try:
                from maalimbus.mirror import pack_levels
                level_tokens,level_proof=pack_levels.read(look.roi_direct,look.image)
                look.records=list(look.records)+list(level_tokens)
                look.local.append(dict(purpose='theme_pack_levels_magnified',slices=level_proof))
            except Exception as error:   # a missed badge costs a bonus, never the page
                look.local.append(dict(purpose='theme_pack_levels_magnified',error=type(error).__name__))
            # Titles printed small or over artwork are missed by the full-frame read
            # too, and a card without a name is never offered (theme_vision.read_titles).
            try:
                from maalimbus.mirror.theme_vision import read_titles
                title_tokens,title_proof=read_titles(look.roi_direct,look.image)
                look.records=list(look.records)+list(title_tokens)
                look.local.append(dict(purpose='theme_pack_titles_magnified',slices=title_proof))
            except Exception as error:   # the full-frame titles still stand
                look.local.append(dict(purpose='theme_pack_titles_magnified',error=type(error).__name__))
        if look.scene=='UNKNOWN' and node_panel(look.records,look.size) is not None:
            # A click on the map opens this node info panel. It is judged before the
            # map on purpose: the panel leaves the floor header readable behind it, so
            # MAP would otherwise swallow the panel and the click that opened it would
            # look like a no-op (evidence/runtime/window-20261006-041345/frame-0002.json).
            look.scene='NODE_PANEL'
        if look.scene=='UNKNOWN' and map_header(look.records,look.size) is not None:
            # The floor header plus its pack line is the only map identity anchor;
            # artwork, currency and season icons are never consulted.
            look.scene='MAP'

    def _name_leftovers(self, look):
        """The pages only a picture or a small reading can name."""
        from maalimbus.mirror.theme_vision import ThemeCatalog
        if look.scene=='UNKNOWN':
            # One map variant prints its pack line in a faint small face the full-frame
            # pass never emits: six consecutive frames of
            # evidence/runtime/packaged-mirror-20261025-044012 carry the caption but no pack
            # row at all, so the identity above never fires and every later rule (floor
            # gate, candidates, walk) is unreachable.  One narrow low-threshold read
            # recovers 'SunkClom' at 0.551; space-and-case proximity resolves it to the
            # catalogue's 'Sunk Gloom', which is handed over as an identity rather than
            # smuggled in as a high-score OCR row.
            import difflib
            w,h=look.size
            roi=[round(.010*w),round(.160*h),round(.105*w),round(.055*h)]
            faint=look.roi_direct(JRecognitionType.OCR,
                JOCR(roi=roi,only_rec=True,threshold=.1),look.image)
            faint_rows=[]
            if faint is not None:
                for result in faint.all_results:
                    if hasattr(result,'text') and result.text.strip():
                        b=result.box
                        box=(b.x,b.y,b.w,b.h) if hasattr(b,'x') else tuple(b)
                        # Maa reports roi reads in the 1280x720 reference space while the
                        # frame is 1920x1080; unscaled the row misses the pack band.
                        scaled=tuple(int(round(v)) for v in (box[0]*w/1280,box[1]*h/720,box[2]*w/1280,box[3]*h/720))
                        faint_rows.append([result.text,list(box),result.score])
                        look.records.append(Text(result.text,scaled,result.score))
            resolved=None
            if faint_rows:
                catalogue=ThemeCatalog(ROOT/'assets/resource/base')
                squash=lambda text: ''.join(str(text).split()).lower()
                by_squashed={squash(name): name for name in catalogue.names}
                hit=difflib.get_close_matches(squash(faint_rows[0][0]),list(by_squashed),
                                              n=1,cutoff=.82)
                resolved=by_squashed[hit[0]] if hit else None
            if resolved is not None:
                resolved_header=map_header(look.records,look.size,pack_name=resolved)
                if resolved_header is not None:
                    look.scene='MAP'
                    header=resolved_header
                    look.map_local.append(dict(floor=resolved_header.floor,pack=resolved,
                                          faint=True))

    def _read_team_page(self, look):
        """The page before a fight: its counter and its buttons."""
        if look.scene in ('UNKNOWN','TEAM_LIBRARY','DEPLOYMENT') and pre_battle_team_page(look.records,look.size) is not None:
            # Reached from the node panel's Enter: the pre-battle team/identity page
            # carries its own `Clear Selection` and `Battle!` actions, so the generic
            # team-library judgement above is corrected only with both captions.
            look.scene='PRE_BATTLE_TEAM'
        if look.scene=='PRE_BATTLE_TEAM':
            # Full-screen detection dropped the numerator in actual 1/12, and the fixed
            # crop then clipped the digits themselves: live window-20261012-023229
            # frames 0066-0068 read '8 / 12' off the pixels while (1700,754,128,58)
            # recognized nothing at all, so the run spent both re-reads and stopped on a
            # deployment it had already made. The crop keeps a margin and the OCR detects
            # inside it, accepting only the counter's own shape. The redesigned pre-battle
            # page moves the same row down and left: the old crop (1680,738,180,92) cut the
            # numerator off '2 / 12', which sits at x1662-1773 y762-792 in build/live-now2.png
            # (2026-10-15, 1920x1080 game frame), so the entry observation died on
            # 'Maa local participant OCR returned no evidence'
            # (dist/MaaLimbus/evidence/runtime/pi-20261015-130115). The crop now covers the
            # whole row with margin on both sides.
            # This calibration is in 1920x1080 frame coordinates, whereas native
            # recognition receives the current capture size. Maa converts input
            # coordinates later; only this crop is converted here.
            roi=tuple(round(v*scale) for v,scale in zip((1610,745,250,80),
                      (look.size[0]/1920,look.size[1]/1080,look.size[0]/1920,look.size[1]/1080)))
            detail=look.roi_direct(JRecognitionType.OCR,
                JOCR(roi=roi,expected=[r'\d{1,2}\s*/\s*\d{1,2}'],threshold=.8),look.image)
            if detail is None:
                # A frame whose counter has not settled is still a frame, not a page: the
                # run's own deployment step re-reads a missing counter a bounded number of
                # times and stops honestly when it never arrives. Raising here took the whole
                # start-up down with it -- the app's own Start died on this line before it
                # could reach the loop (dist/MaaLimbus/evidence/runtime/pi-20261015-130827)
                # -- so the absence is recorded and let through.
                pass
            x,y,w,h=roi
            look.records=[t for t in look.records if not (x<=t.box[0]+t.box[2]/2<=x+w and y<=t.box[1]+t.box[3]/2<=y+h)]
            found=[]
            if detail is not None and detail.hit:
                for result in detail.filtered_results:
                    look.records.append(Text(result.text,roi,result.score))
                    found.append(dict(text=result.text,score=result.score,box=list(roi)))
            look.local.append(dict(purpose='deployment_participants',roi=list(roi),only_rec=False,results=found))
            # Every card in the team prints its place in the deployment order, and the page
            # keeps the previous encounter's order, so reading those glyphs is what lets the
            # driver accept an inherited order instead of clearing and re-picking it. The
            # full-frame detector finds only some of them (window-20261012-023229/frame-0068
            # reads card 7's '6' at .79 and card 10's '8' at .99), so each card gets its own
            # narrow crop.
            from maalimbus.team.deployment_numbers_native import read_assignments
            look.records,assignment_proof=read_assignments(look.roi_direct,look.image,look.records,
                [self.controls.get('pre_battle.card_%02d' % i) for i in range(1,CARD_COUNT+1)])
            look.local.extend(assignment_proof)
            from maalimbus.team.deployment_availability_native import read_availability
            look.local.extend(read_availability(look.roi_direct,look.image,look.records,
                [self.controls.get('pre_battle.card_%02d' % i) for i in range(1,CARD_COUNT+1)]))

    def _name_battle(self, look):
        """A battle page by its board, its turn counter or its planning buttons."""
        hud = battle_hud(look.records, look.size) if (look.records and look.size) else None
        # live `packaged-mirror-20261031-125442/frame-0007.png`: Resume 之后进到一场还在打的
        # 战斗，敌人详情页把整个 HUD 盖住 —— 34 条 OCR 里没有 WAVE/TURN/START。详情页自己
        # 就是战斗证据（D339），而它唯一的控件是左上角的返回键；这里只记位置，不规划输入。
        self.last_battle_detail = ({'back': detail_back_box(look.size)}
                                   if hud and hud.get('detail_panel') else None)
        if look.scene=='UNKNOWN' and hud is not None:
            # The combat HUD's own WAVE/TURN captions; a battle is never inferred
            # from artwork, and this identifies the page only.
            look.scene='BATTLE_HUD'
        if look.scene=='UNKNOWN' and planning_anchors(look.image,self.battle_catalog(),self.locale_name):
            look.scene='BATTLE_PLANNING'

    def _read_priced_pages(self, look):
        """Starlight, gifts, shop and dialogs: the numbers and marks their rules need."""
        if look.scene in ('STAR_GRACES','STAR_CONFIRM'):
            from maalimbus.mirror.grace_balance_native import repair as repair_grace_balance
            look.records, balance_proof=repair_grace_balance(look.roi_direct,look.image,look.records)
            look.local.extend(balance_proof)
        if look.scene=='STAR_CONFIRM':
            from maalimbus.device.native_gestures import frame_coordinates
            roi=frame_coordinates((1318,459,66,45),look.size)
            detail=look.roi_direct(JRecognitionType.OCR,
                JOCR(roi=roi,only_rec=True,expected=[r'^\d{1,4}$'],threshold=.85),look.image)
            if detail is None:raise RuntimeError('Maa local conversion cost OCR returned no evidence')
            x,y,w,h=roi
            look.records=[t for t in look.records if not (x<=t.box[0]+t.box[2]/2<=x+w and y<=t.box[1]+t.box[3]/2<=y+h)]
            found=[]
            if detail.hit:
                for result in detail.filtered_results:
                    look.records.append(Text(result.text,roi,result.score))
                    found.append(dict(text=result.text,score=result.score,box=list(roi)))
            look.local.append(dict(purpose='star_conversion_cost',roi=list(roi),only_rec=True,results=found))
        if look.scene=='STAR_GRACES':
            boxes=star_vision.grid(look.image)
            if boxes is not None:
                for box in boxes:
                    roi=star_vision.cost_roi(box)
                    # The badge may put the starlight glyph in the same crop the digits
                    # are read from (2026-10 client); the digits are the cost.
                    detail=look.roi_direct(JRecognitionType.OCR,
                        JOCR(roi=roi,only_rec=True,expected=[r'^\D{0,2}\s*\d{1,3}\s*$'],threshold=.85),look.image)
                    if detail is None:raise RuntimeError('Maa local grace cost OCR returned no evidence')
                    found=[]
                    if detail.hit:
                        for result in detail.filtered_results:
                            if hasattr(result,'text'):
                                # This box is the requested crop, not an invented
                                # character box; retain native confidence and ROI.
                                look.records.append(Text(result.text,tuple(roi),result.score))
                                found.append(dict(text=result.text,score=result.score,box=list(roi)))
                    look.local.append(dict(purpose='grace_cost',roi=list(roi),only_rec=True,results=found))
        if look.scene=='GIFT_PICK':
            from maalimbus.gifts.floor_trial_vision import repair_levels
            look.records, trial_local=repair_levels(look.roi_direct,look.image,look.records)
            look.local.extend(trial_local)
        if look.scene=='SHOP':
            from maalimbus.shop.shop_native import repair_refresh_cost,repair_purchased_badges
            look.records,shop_local=repair_refresh_cost(look.roi_direct,look.image,look.records)
            look.local.extend(shop_local)
            look.records,shop_local=repair_purchased_badges(look.roi_direct,look.image,look.records)
            look.local.extend(shop_local)
        if look.scene=='SHOP_PURCHASE':
            from maalimbus.shop.shop_native import repair_purchase_balances
            look.records,shop_local=repair_purchase_balances(look.roi_direct,look.image,look.records)
            look.local.extend(shop_local)
        if look.scene == 'UNKNOWN_DIALOG':
            from maalimbus.shop.shop_native import repair_replacement_evidence
            look.records, shop_local = repair_replacement_evidence(look.roi_direct, look.image, look.records)
            look.local.extend(shop_local)

    def _read_side_facts(self, look):
        """Costs, a page over the page, the neural shadow and the battle's fixed buttons."""
        if look.scene in ('PRE_BATTLE_TEAM','DEPLOYMENT','TEAM_LIBRARY'):
            # The participant counter is fine print on a textured plate, so the
            # whole-frame pass misses it (D25).  Read that panel on its own and fold
            # the results into this frame's records, in frame coordinates.
            from maalimbus.battle.party_vision import counter_reads, participants,counter_crop,COUNTER_SCALE
            if participants(look.records,(look.image.shape[1],look.image.shape[0])) is None:
                extra=counter_reads(lambda crop: look.roi_direct(
                    JRecognitionType.OCR, JOCR(threshold=.2), crop), look.image)
                if extra:
                    look.records=list(look.records)+[Text(row['text'],tuple(row['box']),row['score']) for row in extra]
                    look.local.append(dict(purpose='deployment_participants_fallback',
                        roi=list(counter_crop(look.size)),scale=COUNTER_SCALE,
                        only_rec=False,source_ocr_threshold=.2,results=extra))
        from maalimbus.reward.reward_cost import observe_native as observe_reward_cost
        look.reward_cost,look.reward_cost_provenance=observe_reward_cost(look.context,look.image,look.records)
        from maalimbus.screen.overlay_dismissal import recognize as recognize_overlay
        look.overlay_dismissal=recognize_overlay(look.roi_direct,look.image,
            dict(scene=look.scene,size=[look.image.shape[1],look.image.shape[0]],
                ocr=[dict(text=t.text,box=list(t.box),score=t.score) for t in look.records]))
        from maalimbus.learning.neural_shadow import observe as observe_neural_shadow
        try:
            look.neural_sinners=observe_neural_shadow(look.context,look.image,ROOT/'assets/resource/base',
                record=dict(scene=look.scene,size=[look.image.shape[1],look.image.shape[0]],
                    ocr=[dict(text=t.text,box=list(t.box),score=t.score) for t in look.records]))
        except (ValueError,OSError,RuntimeError,KeyError) as error:
            # Optional shadow cannot change recognition, intents or device input.
            look.neural_sinners=dict(status='unavailable',error_type=type(error).__name__,
                                input_authorized=False,training_eligible=False)
        # The battle's fixed buttons (wiki 9.3.18), once cut from this player's own board:
        # they hold the unreadable-battle clock while the captions are lost.
        from maalimbus.battle import battle_chrome
        try:
            chrome=battle_chrome.read(ROOT,look.image)
        except (OSError,ValueError) as error:
            chrome=None;self.journal.record('battle_chrome_failed',error_type=type(error).__name__)
        look.extra_chrome={} if chrome is None else {'chrome':chrome}

    def _note_team_cards(self, look):
        """Tell the shadow recorder which cards this frame shows."""
        if look.scene in ('PRE_BATTLE_TEAM','DEPLOYMENT','TEAM_LIBRARY') or look.neural_sinners.get('status')=='shadow':
            try:
                from maalimbus.learning.semantic_labels import persist_frame_proposals
                frame_path=self.journal.directory/(look.name+'.json')
                state_root=data_directory(ROOT).parent
                proposal_root=ROOT if frame_path.resolve().is_relative_to(ROOT.resolve()) else state_root
                ledger=data_directory(ROOT)/'user-run-ledger.json'
                active=read_json(ledger).get('active') if ledger.exists() else None
                episode=(active or {}).get('id') or 'capture:'+self.journal.directory.name
                queued=persist_frame_proposals(proposal_root,frame_path,episode,self.locale_name,
                    state_root/'build/learning-review/frames',sample_limit=32)
                self.journal.record('semantic_frame_proposal',**queued,episode=episode)
            except (ValueError,OSError,KeyError) as error:
                self.journal.record('semantic_frame_proposal_refused',reason=str(error),input_sent=False)

    def observe(self, context, image):
        look = SimpleNamespace(context=context, image=image)
        digest = hashlib.sha256(look.image.tobytes()).hexdigest()
        refresh=getattr(self.journal,'needs_fresh_capture',None)
        # A cached read names a frame in the journal it was read under. Each task has its
        # own journal and folder: live pi-20261201-140541, the Mirror task's first look
        # showed the still starting-gift page the task before it had just read, the cache
        # answered "frame-0001" of that task's folder, and the loop found no such frame
        # in its own and stopped before its first step.
        if (self.cache and self.cache[0] == digest and getattr(self, 'cache_journal', None) is self.journal
                and not (refresh and refresh(self.cache[3]))):
            # A cached read is the same frame again: it says so and claims no phase time,
            # because nothing was spent on it (D70).
            self.last_timing = dict(cached=True, frame_seconds=None, roi_seconds=None,
                                    roi_calls=0, classify_seconds=None, total_seconds=0.0)
            return self.cache[1:]
        # A read that says how long it took, and not which half spent it, cannot be
        # optimised: D68 put one read at 1.08-1.44 s and D69 priced the capture at 0.05 s,
        # so the remaining ~1.39 s is recognition. These counters split it into the
        # full-frame OCR, the narrow ROI re-reads and everything else in this method,
        # and every observation writer puts the three on its own row (D70).
        started = time.monotonic()
        costs = {"frame_seconds": 0.0, "roi_seconds": 0.0, "roi_calls": 0}

        def frame_direct(kind=None, param=None, image=None):
            began = time.monotonic()
            try:
                return look.context.run_recognition_direct(kind, param, image)
            finally:
                costs["frame_seconds"] += time.monotonic() - began

        def roi_direct(kind=None, param=None, image=None):
            began = time.monotonic()
            try:
                return look.context.run_recognition_direct(kind, param, image)
            finally:
                costs["roi_calls"] += 1
                costs["roi_seconds"] += time.monotonic() - began
        look.roi_direct = roi_direct

        detail = frame_direct(JRecognitionType.OCR, JOCR(threshold=.2), look.image)
        if detail is None:
            raise RuntimeError('Maa OCR did not return evidence')
        look.records = []
        for result in detail.all_results:
            if hasattr(result, 'text'):
                b = result.box
                box = (b.x, b.y, b.w, b.h) if hasattr(b, 'x') else tuple(b)
                look.records.append(Text(result.text, box, result.score))
        look.size = (look.image.shape[1], look.image.shape[0])
        self.controls=runner.controls_by_id(self.control_registry,look.size)
        # Mode-specific anchors request bounded same-image caption reads. Shared
        # bottom navigation never proves HOME when the mode content is unread.
        from maalimbus.screen.drive_menu_native import repair as repair_drive_menu
        look.records,look.map_local=repair_drive_menu(look.roi_direct,look.image,look.records,self.locale)
        look.scene = classify(look.records, self.locale, look.size)
        if not getattr(self,'own_pictures_complete',False):
            # The small pictures that are cut from the player's own game the first time
            # their page is on screen (own_capture.py). Here, before anything below asks
            # for one: a picture written now is found by the framework's matcher on this
            # very frame (measured offline 2026-12-03: not found, written, score 1.0).
            from maalimbus.release import own_capture
            try:
                cut=own_capture.offer(ROOT,look.records,look.image,scene=look.scene)
                self.own_pictures_complete=not own_capture.wanted(ROOT)
            except (OSError,ValueError) as error:
                cut=[];self.journal.record('own_capture_failed',error_type=type(error).__name__)
            if cut:
                if any(row['path']==own_capture.THEME_CLIP for row in cut):self.themes=None
                self.journal.record('own_capture',pictures=cut,scene=look.scene)
                log=player()
                log.say(own_capture.say(cut,log.language))
        self._name_map_or_pack(look)
        self._name_team_or_star(look)
        self._name_pack_node_or_map(look)
        self._name_leftovers(look)
        self._read_team_page(look)
        self._name_battle(look)
        self._read_priced_pages(look)
        self._read_side_facts(look)
        look.name = self.journal.frame(look.image, look.records, look.scene,local_ocr=look.local,
            reward_cost=look.reward_cost,reward_cost_provenance=look.reward_cost_provenance,
            neural_sinners=look.neural_sinners,overlay_dismissal=look.overlay_dismissal,**look.extra_chrome)
        self._note_team_cards(look)
        self.last_frame, self.last_scene = look.image.copy(), look.scene
        self.cache = (digest, look.records, look.scene, look.name)
        self.cache_journal = self.journal
        total = time.monotonic() - started
        self.last_timing = dict(cached=False,
            frame_seconds=round(costs["frame_seconds"], 2),
            roi_seconds=round(costs["roi_seconds"], 2),
            roi_calls=costs["roi_calls"],
            classify_seconds=round(max(0.0, total - costs["frame_seconds"] - costs["roi_seconds"]), 2),
            total_seconds=round(total, 2))
        return look.records, look.scene, look.name

    @guarded_callback(None)
    def analyze(self, context, argv):
        params = json.loads(argv.custom_recognition_param or '{}')
        records, scene, frame = self.observe(context, argv.image)
        expected = params['scene']
        if scene != expected:
            # A node that is asked for a page the agent did not name returns nothing,
            # and the window answers that by repeating the same plan until
            # `the_same_plan_repeated` stops the run (live
            # evidence/runtime/packaged-mirror-20261021-210712: page DRIVE, three
            # identical intents, no click box). Record the disagreement once so the
            # frame says which name was wrong instead of only that a box was missing.
            self.journal.record('scene_mismatch', expected=expected, scene=scene,
                                frame=frame, node=argv.node_name)
            return None
        if params.get('tutorial_back') or params.get('team_library_back'):
            if params.get('team_library_back') and scene!='TEAM_LIBRARY':
                return None
            if argv.image.shape[1:] != (1920,3):
                return None
            template=('navigation/team-library-back.png' if params.get('team_library_back')
                      else 'navigation/tutorial-back.png')
            detail=context.run_recognition_direct(JRecognitionType.TemplateMatch,
                JTemplateMatch(template=[template],roi=(75,25,135,95),
                               threshold=[.92]),argv.image)
            if detail is None or not detail.hit or len(detail.filtered_results)!=1:
                return None
            b=detail.filtered_results[0].box
            box=inset_box((b.x,b.y,b.w,b.h) if hasattr(b,'x') else tuple(b))
            delay=random.randint(350,750)
            context.override_pipeline({argv.node_name:{'pre_delay':delay}})
        elif params.get('battle_mode')=='start_turn':
            # Submit the assigned turn: the battle's own `START` action. No skill or
            # target is chosen here; the page must already be an assigned battle.
            if scene!='BATTLE_HUD':return None
            size=(argv.image.shape[1],argv.image.shape[0])
            plan=begin_turn_plan(records,size,argv.image)
            if plan['target'] is None:
                self.journal.record('battle_turn_blocked',frame=frame,scene=scene,
                                    reason=plan['reason'],verified_clear=False)
                return None
            box=inset_box(plan['target'],.2)
            delay=random.randint(350,750)
            context.override_pipeline({argv.node_name:{'pre_delay':delay}})
            self.journal.record('battle_turn_intent',frame=frame,scene=scene,
                                wave=plan['wave'],turn=plan['turn'],box=box,
                                delay_ms=delay,victory_verified=False,verified_clear=False)
        elif params.get('battle_mode')=='win_rate':
            # Android touch equivalent of the upstream win-rate step: one bounded
            # tap on the battle's own Win Rate button. Skill slots, targets and the
            # turn are not touched here.
            if scene!='BATTLE_HUD':return None
            size=(argv.image.shape[1],argv.image.shape[0])
            plan=auto_assign_plan(records,size)
            if plan['target'] is None:
                self.journal.record('battle_auto_assign_blocked',frame=frame,scene=scene,
                                    reason=plan['reason'],verified_clear=False)
                return None
            box=inset_box(plan['target'],.2)
            delay=random.randint(350,750)
            context.override_pipeline({argv.node_name:{'pre_delay':delay}})
            self.journal.record('battle_auto_assign_intent',frame=frame,scene=scene,
                                wave=plan['wave'],turn=plan['turn'],box=box,
                                damage_box=plan['damage'],delay_ms=delay,
                                verified_clear=False)
        elif 'token' in params:
            matches = find(records, self.locale[params['token']], params['roi'],
                           (argv.image.shape[1], argv.image.shape[0]))
            if not matches:
                # A token miss used to be silent, and the window answered it by
                # repeating the same plan until `the_same_plan_repeated` stopped the
                # run (live evidence/runtime/packaged-mirror-20261021-210328: the page
                # was DRIVE, the OCR read the card as "Dungeons", and this branch
                # returned nothing). Record what the ROI did contain, so the next
                # frame says which word the reader missed instead of only that it did.
                self.journal.record('mirror_menu_token_miss', token=params['token'],
                                    roi=params['roi'],
                                    seen=[t.text for t in records
                                          if in_roi(t, params['roi'],
                                                          (argv.image.shape[1],
                                                           argv.image.shape[0]))][:8])
                return None
            # A card label is sometimes read as two stacked rows ('Mirror' /
            # 'Dungeons'), which used to read as "not one match" and leave the node
            # with no click box at all -- the DRIVE page then repeated the same
            # plan until the loop gave up (`the_same_plan_repeated`, live
            # evidence/runtime/packaged-mirror-20261021-210039). Rows that sit
            # within one card band are joined instead; anything further away is a
            # different card and is left alone.
            box = inset_box(self.card_box([m.box for m in matches]))
            # Maa performs the click; random delay is an explicit bounded node override.
            delay = random.randint(180, 480)
            context.override_pipeline({argv.node_name: {'pre_delay': delay}})
        else:
            box, delay = (0, 0, 1, 1), 0
        if delay and self.input_validator is not None:
            self.input_validator()
        result = {'scene': scene, 'frame': frame, 'target': box, 'pre_delay_ms': delay}
        self.journal.record('recognized', node=argv.node_name, **result)
        return CustomRecognition.AnalyzeResult(box, result)


class MapObservation(CustomAction):
    """Read-only map identity check: records the page and sends no input."""
    def __init__(self,recognition):
        super().__init__();self.recognition=recognition

    @guarded_callback(False)
    def run(self,context,argv):
        started=time.monotonic()
        try:
            controller=context.tasker.controller
            screencap(controller,timeout=5)
        except (TimeoutError,RuntimeError):return False
        image=controller.cached_image
        records,scene,frame=self.recognition.observe(context,image)
        size=(image.shape[1],image.shape[0])
        party=party_point(image) if scene=='MAP' else None
        header=map_header(records,size) if scene=='MAP' else None
        panel=node_panel(records,size) if scene=='NODE_PANEL' else None
        team=pre_battle_team_page(records,size) if scene=='PRE_BATTLE_TEAM' else None
        self.recognition.journal.record('map_observed',frame=frame,scene=scene,
            seconds=round(time.monotonic()-started,2),
            image_sha256=frame_identity(getattr(self.recognition.journal,'directory',None),frame),
            **self.recognition.timing_fields(),
            floor=None if header is None else header.floor,
            pack=None if header is None else header.pack,
            header_box=None if header is None else header.exploring_text.box,
            pack_box=None if header is None else header.pack_text.box,
            panel_title=None if panel is None else panel.title,
            panel_enter_box=None if panel is None else panel.enter.box,
            panel_clear_rewards=None if panel is None or panel.clear_rewards is None
            else panel.clear_rewards.box,
            panel_cost_texts=None if panel is None else list(panel.cost_texts),
            # Own the value from this callback's actual image. A locals guard
            # without any assignment silently serialized None on every MAP.
            map_player=None if party is None else list(party),
            battle_box=None if team is None else team.battle.box,
            clear_selection_box=None if team is None else team.clear_selection.box,
            participant_texts=None if team is None else list(team.participants),
            route=route_decision(header,size),
            input_sent=False,verified_clear=False,
            scope='fresh page identity and bounded route refusal; no node input')
        return header is not None or panel is not None or team is not None


class BattleObservation(CustomAction):
    """Read-only battle page recorder: identity, controls and frame change only."""
    def __init__(self,recognition):
        super().__init__();self.recognition=recognition

    @guarded_callback(False)
    def run(self,context,argv):
        started=time.monotonic()
        try:
            screencap(context.tasker.controller,timeout=5)
        except (TimeoutError,RuntimeError):return False
        image=context.tasker.controller.cached_image
        records,scene,frame=self.recognition.observe(context,image)
        size=(image.shape[1],image.shape[0])
        digest=hashlib.sha256(image.tobytes()).hexdigest()
        changed=digest!=self.recognition.battle_before
        self.recognition.battle_before=digest
        hud=battle_hud(records,size)
        buttons=auto_assign_buttons(records,size)
        begin=start_button(records,size,image)
        self.recognition.journal.record('battle_observed',frame=frame,scene=scene,
            **({'battle_detail': self.recognition.last_battle_detail}
               if getattr(self.recognition, 'last_battle_detail', None) else {}),
            seconds=round(time.monotonic()-started,2),
            turn_signature=turn_signature(image) if hud is not None else None,
            **self.recognition.timing_fields(),
            frame_changed=changed,wave=None if hud is None else hud['wave'],
            turn=None if hud is None else hud['turn'],
            diagnostics=[] if hud is None else hud['diagnostics'],
            auto_assign_buttons=None if buttons is None else
                {'win_rate':list(buttons['win_rate']),'damage':list(buttons['damage'])},
            start_box=None if begin is None else list(begin),
            verified_clear=False,
            scope='page identity, HUD counters and battle controls; no input')
        return hud is not None


class InputPreflight(CustomAction):
    #: Why the check refused, when that is not the game's own identity.
    refused=None

    def __init__(self,recognition):
        super().__init__(); self.recognition=recognition

    @guarded_callback(False)
    def run(self,context,argv):
        # Game bitmaps are supplied locally, never shipped. A recogniser whose templates
        # are absent matches nothing and the run would stall on the first page that needs
        # one, so name the missing groups before any input is sent.
        from maalimbus.release import local_assets
        try:asked=json.loads(argv.custom_action_param or '{}').get('task')
        except (ValueError,AttributeError,TypeError):asked=None
        # A task that matches no bitmap runs without them (local_assets.BITMAP_FREE_TASKS).
        # The pictures the program cuts from the player's own game when it first meets
        # them, and those it works without, are not asked for (own_capture.gate).
        from maalimbus.release import own_capture
        absent=[] if asked in local_assets.BITMAP_FREE_TASKS else own_capture.gate(ROOT)
        if absent:
            self.recognition.journal.record('preflight_failed',reason='local_game_assets_missing',
                groups=absent,guide=local_assets.GUIDE)
            self.refused='local_game_assets_missing'
            return False
        try:
            lease=ControllerLease.acquire(ROOT/'build/controller.lock')
        except OSError:
            self.recognition.journal.record('preflight_failed',reason='another_controller_owns_game')
            return False
        info=dict(context.tasker.controller.info)
        helpers=input_helpers.report(ROOT)
        self.recognition.journal.record('input_helpers', **helpers)
        missing=input_helpers.warning(helpers)
        # Only an Android device is pressed through these helpers. A player on the Windows
        # window was told to repair the installation over them (GitHub issue 1).
        if missing and info.get('type')=='adb':
            # The fallback is otherwise silent: MaaFramework reports the click as
            # succeeded while the game ignores it, so the run looks healthy and stops on
            # the first page that does not move. Name it once, before any input is sent.
            self.recognition.journal.record('input_helpers_missing', reason=missing)
            player().tell('helpers_missing')
        if info.get('type')=='adb':
            try:
                # Retain device identity, not the callback Context or a borrowed
                # native handle. Every call still checks the actual foreground.
                self.recognition.input_validator=lambda:controller_foreground(info)
                identity=self.recognition.input_validator()
            except Exception as error:
                self.recognition.journal.record('preflight_failed',reason=str(error))
                lease.close();return False
            self.recognition.journal.record('preflight_passed',controller='adb',foreground=identity,
                address=info['adb_serial'])
            return True
        if info.get('type')!='win32':
            self.recognition.journal.record('preflight_failed',reason='unsupported_actual_controller_binding')
            lease.close();return False
        windows=[w for w in Toolkit.find_desktop_windows()
                 if w.window_name=='LimbusCompany' and w.class_name=='UnityWndClass']
        if len(windows)!=1:
            self.recognition.journal.record('preflight_failed',reason='game_window_not_unique')
            lease.close()
            return False
        try:
            identity=check_window(windows[0].hwnd)
        except InputPermissionError as error:
            self.recognition.journal.record('preflight_failed',reason='windows_integrity_mismatch',**error.identity)
            lease.close()
            return False
        self.recognition.input_validator=lambda:check_window(windows[0].hwnd)
        self.recognition.journal.record('preflight_passed',**identity)
        return True


class LimbusTerminal(CustomAction):
    def __init__(self, recognition):
        super().__init__()
        self.recognition = recognition

    @guarded_callback(False)
    def run(self, context, argv):
        params = json.loads(argv.custom_action_param or '{}')
        self.recognition.journal.record('terminal', reason=params['reason'],
                                       last_scene=self.recognition.last_scene,
                                       verified_clear=False)
        return False


# ------------------------------------------------------------------ the whole run


#: The environment variable that aims one run's evidence at a known directory.
LOOP_DIR_ENV = 'MAALIMBUS_RUN_DIR'
#: Every runner setting can also be overridden as ``MAALIMBUS_LOOP_<SETTING>``.
LOOP_ENV_PREFIX = 'MAALIMBUS_LOOP_'
# A Mirror loop that crashes is built again from the run's own records and goes on, at
# most this many times per task, after a short pause, and only while more than the
# margin of the task's time is left.
LOOP_RESUMES = 2
RESUME_PAUSE = 5.0


def pause_unless_stopped(seconds):
    """Wait, but no longer than a moment once Stop is pressed."""
    end = time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0 and not stop_requested():
        time.sleep(min(left, .25))
RESUME_MARGIN = 60.0
#: The task's own wall clock, per run it is asked to finish. A node's ``timeout`` is the
#: timeout of its ``next`` list, not of a custom action, so the task has to bound itself.
#: It was 90 minutes for the whole task whatever the run count: measured on 2026-11-24 one
#: run takes 115 to 140 minutes of program time, so a task asked for three runs was cut
#: off on floor 4 of its first full one (pi-20261124-023156, 90 minutes without a single
#: stop). Three hours a run leaves room for a slow boss; twelve hours bounds a task that
#: was asked for many.
LOOP_BUDGET_SECONDS = 10800.0
LOOP_BUDGET_CAP_SECONDS = 43200.0
#: This action's defaults on top of the runner's: the CLI defaults describe one
#: one-shot window, while this node drives the whole dungeon and its run ledger.
LOOP_DEFAULTS = {'steps': 400, 'run_store': 'config/user-run-ledger.json', 'grace_budget': 0}
#: Node parameters that are not runner settings.
LOOP_EXTRA_PARAMS = ('directory', 'budget', 'battle_scope')


def loop_flag(raw):
    """An environment string as the boolean it means."""
    return str(raw).strip().lower() in ('1', 'true', 'yes', 'on')


def loop_environment():
    """Read every ``MAALIMBUS_LOOP_<SETTING>`` override, typed like its default.

    The CLI cannot pass a node's ``custom_action_param``, so the environment is how a
    live run is aimed without a second controller or an edit to the pipeline.
    """
    chosen = {}
    for name, default in runner.settings().as_dict().items():
        raw = os.environ.get(LOOP_ENV_PREFIX + name.upper())
        if raw is None:
            continue
        if isinstance(default, bool):
            chosen[name] = loop_flag(raw)
        elif isinstance(default, int):
            chosen[name] = int(raw)
        elif isinstance(default, float):
            chosen[name] = float(raw)
        else:
            chosen[name] = raw or None
    return chosen


def loop_parameters(params):
    """One run's settings, and the parameters that were not settings.

    Precedence: the CLI defaults, this action's whole-run defaults, the environment,
    then the node's own ``custom_action_param``. A parameter the runner does not know
    is reported rather than silently kept, so a typo shows up in the run journal.
    """
    known = set(runner.settings().as_dict())
    chosen = dict(LOOP_DEFAULTS)
    launch_path = data_directory(ROOT)/'user-launch.json'
    if launch_path.exists():
        saved_launch = read_json(launch_path)
        chosen.update({key: saved_launch[key] for key in
                       ('graces','grace_budget','gift_keyword','gift_search','battle_assignment',
                        'shop_policy','shop_refreshes','shop_reserve_coins','shop_skill_mode') if key in saved_launch})
    chosen.update(loop_environment())
    chosen.update({key: value for key, value in params.items() if key in known})
    from maalimbus.shop.shop_settings import resolve_shop_settings,FIELDS
    shops=resolve_shop_settings({key:chosen[key] for key in FIELDS if key in chosen},{})
    chosen.update({key:shops[key] for key in FIELDS})
    ignored = sorted(set(params) - known - set(LOOP_EXTRA_PARAMS))
    return runner.settings(chosen), ignored


def loop_budget(params, runs=0):
    """How long the task may take, in seconds.

    An explicit ``budget`` (or the environment's) is taken as given. Otherwise it is one
    allowance per run the task was asked to finish, one when no number was named, and
    never more than the cap.
    """
    raw = params.get('budget')
    if raw is None:
        raw = os.environ.get(LOOP_ENV_PREFIX + 'BUDGET')
    if raw is not None:
        return max(1.0, float(raw))
    count = runs if type(runs) is int and runs > 0 else 1
    return min(LOOP_BUDGET_CAP_SECONDS, LOOP_BUDGET_SECONDS * count)


def loop_directory(params):
    """Where one run's evidence goes: the node, the environment, then a fresh stamp."""
    chosen = params.get('directory') or os.environ.get(LOOP_DIR_ENV)
    if chosen:
        directory = Path(chosen)
        if not directory.is_absolute():
            directory = ROOT / directory
    else:
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        directory = ROOT / 'evidence/runtime' / ('pi-' + stamp)
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def give_teams_a_record(directory, slots, journal):
    """Let a team that was chosen but never set up play with an empty record, and say so.

    Until 2026-12-20 only an edited team had a record, so on an empty data folder seven of
    eight first starts failed: the Luxcavation tasks at once, a Mirror run on its queue or
    on its first theme pack page.
    """
    added = ensure_teams(directory, slots)
    if added:
        journal.record('team_records_created', slots=added, device_input=False)
        log = player()
        log.tell('teams_unset', teams=('、' if log.language == 'zh' else ', ').join(map(str, added)))


def loop_store(settings, journal):
    """Open the evidence ledger or stop before any game input on invalid state."""
    path = settings.run_store
    if not path or settings.observe_only:
        return None, None
    ledger = ledger_path(path, ROOT)
    try:
        existing = read_json(ledger) if ledger.exists() else None
        slots = existing['team_slots'] if existing else [settings.team]
        preferences = TaskPreferences(ledger.parent)
        if preferences.path.exists() and not (existing or {}).get('active'):
            # A run the game is still holding keeps the team it was started with: a new
            # preference applies to the next start, never to this one. Reading it anyway
            # aborted the resume with 'Existing run uses another rotation; do not overwrite
            # it' -- the ledger's active run is rotation team 1 while
            # config/user-task-settings.json now asks for single team 2
            # (dist/MaaLimbus/evidence/runtime/pi-20261015-171658, 0 inputs).
            slots = preferences.load()['mirror']['teams']
        store = RunStore(ledger, [SimpleNamespace(slot=slot) for slot in slots])
        give_teams_a_record(ledger.parent, slots, journal)
        run_id = store.start()
    except (OSError, ValueError, KeyError, TypeError) as error:
        journal.record('mirror_loop_store_rejected', path=str(path), error=str(error))
        raise ValueError('Cannot safely resume the saved run ledger') from error
    settings.team = store.team_slot
    return store, run_id


#: How long after a start of the game the Mirror loop waits for its title and loading screens.
STARTUP_SECONDS = 180
#: The tasker of the task now running, so its ending can tell a stop the user pressed
#: from a failure (MainTaskAction._run sets it).
_STOP = {'tasker': None}
#: The log of the task now running (player_log.PlayerLog); MainTaskAction._run sets it.
_PLAYER = {'log': None}


def player():
    """The running task's log; a plain one for a call outside a task (a test, a diagnostic)."""
    return _PLAYER['log'] or PlayerLog()


def every_step(get_node):
    """Whether the player asked for a line per step (Settings -> Log); the default is short."""
    try:
        mode = get_node('Global_task_log').get('attach', {}).get('mode', 'short')
    except (KeyError, TypeError, AttributeError):
        return False    # a pipeline built before the setting existed
    return mode == 'every_step'


def open_player_log(context, journal, task):
    """Start the task's log: from here on the journal's rows are what the player reads."""
    from maalimbus.settings import mxu_settings
    sent = os.environ.get('PI_CLIENT_LANGUAGE')
    log = PlayerLog(task, folder=journal.directory.name, language=mxu_settings.language(ROOT/'config', sent),
                    every_step=every_step(getattr(context, 'get_node_data', None)), stop=stop_requested)
    _PLAYER['log'] = journal.player = log
    # What the client really sends as its language had never been seen (2026-12-20).
    journal.record('task_log', task=task, language=log.language, client_language=sent,
                   every_step=log.every_step, device_input=False)


def stop_requested():
    """Whether the user pressed Stop on the running task list (Maa's own stopping flag).

    A pressed Stop makes every page read come back empty, so the loop ended with
    the_page_read_did_not_come_back_inside_its_window and the log said the task had
    failed; then the end-of-task tidy held the list for minutes (2026-11-30: the user
    saw a finished Mirror run "fail" and not stop). Unknown counts as not requested.
    """
    tasker = _STOP.get('tasker')
    try:
        return bool(tasker is not None and tasker.stopping)
    except Exception:
        return False


def clear_callback_failure(recognition, journal):
    """Let the Agent act again after a latched failure: another task begins, or another loop."""
    latched = getattr(recognition, 'callback_failure', None)
    if latched is not None:
        recognition.callback_failure = None
        journal.record('earlier_callback_failure_cleared', callback=latched.get('callback'),
                       error_type=latched.get('error_type'), error=latched.get('error'))


def restart_game(context, journal, task):
    """Close the game and start it again for `task`; a pressed Stop sends neither."""
    from maalimbus.device import game_launch, game_restart
    if stop_requested():
        return False
    return game_restart.restart(context.tasker.controller, data_directory(ROOT), journal, task,
                                start=partial(game_launch.open_game, stop=stop_requested))


def write_loop_result(directory, result, *, announce=True):
    """Write one run's summary next to its evidence and return the path.

    The task's one ending line is said here (player_log), unless the caller still has more
    to do or says it differently: a Luxcavation fight inside its task, a skipped task.
    """
    path = Path(directory) / 'agent-result.json'
    if not result.get('passed') and stop_requested():
        # The reason the loop recorded stays as it is; the result also says who ended it.
        result = dict(result, stopped_on_request=True,
                      user_message='按你的停止请求停下，不是任务失败')
    from maalimbus.evidence.evidence_capacity import EvidenceCapacity
    capacity = EvidenceCapacity(ROOT)
    try:
        capacity.release_for_result(directory)
    except (ValueError, OSError) as error:
        # Unverified credit must remain untouched, but must not hide the original
        # stop reason when the already-budgeted diagnostic headroom can save it.
        result = dict(result, evidence_capacity_release_error=str(error))
    if result.get('reason') in (
            'evidence_capacity_unavailable_before_input', 'native_input_completion_unproven',
            'reward_module_budget_pending', 'completed_mirror_run_required',
            'reward_receipt_without_current_confirmation', 'reward_claim_over_budget'):
        result = dict(result, user_message=event_log.explain(result['reason']))
    if path.resolve().is_relative_to(capacity.root):
        used = workspace.size(capacity.root)
        result = dict(result, workspace_retention=dict(
            used_bytes=used, target_bytes=workspace.BUDGET_BYTES,
            over_target=used > workspace.BUDGET_BYTES))
        # Not announced here: this is written before the tidy at the end of the task
        # list, which moves the frames out (2026-12-10: 3.6 GB said here, 2.96 GB two
        # minutes later). The tidy says so itself when the folder is still over the line.
    # The same writer the journal and the frame document use (D196): a run's summary is
    # evidence too, and a field it cannot represent must not cost the file.
    from maalimbus.evidence.documents import write_document
    write_document(path, result, application_root=ROOT)
    if announce:
        log = player()
        if log.folder != path.parent.name:      # a result written outside the running task
            log = PlayerLog(result.get('task'), folder=path.parent.name, language=log.language)
        log.end(result)
    return path


#: A task that wrote fewer frames than this is a small one (a daily of a few presses writes
#: about ten; a Mirror run about 1,400).
SMALL_TASK_FRAMES = 300
#: How hard a screenshot is compressed when it is written. PNG is lossless at every
#: level; the level only trades time for size. Measured 2026-12-02 on a 1920x1080 frame
#: of the live run: level 6 took 277 ms and gave 1,368 KB, level 1 took 65 ms and gave
#: 1,634 KB. The frame is written inside every page read (median 0.69 s), about 2,600
#: times in a Mirror run: twelve minutes of a run went into squeezing out a fifth of
#: files that are moved out within the run and deleted from the archive within days.
FRAME_PNG_LEVEL = 1
#: A small task's end does not start the tidy unless the project is over its line by more
#: than this share of the line (1 GB on the 3 GB line).
SMALL_TASK_SLACK = 1 / 3


def settle_evidence(directory, *, between_runs=False):
    """After a task: the program reclaims its own old diagnostic frames (moved, not deleted).

    Also between two runs of one Mirror task (`between_runs`): a task that plays run
    after run for hours never ends, and on 2026-11-29 one such task's folder alone grew
    to 4.5 GB (3,500 frames) with the project at 10 GB over a 3 GB line.

    Called while the task still holds the controller lease, after its result is written.
    Whatever happens here is reported and never changes the task's own outcome.
    """
    import time as clock
    from maalimbus.evidence import capture_retention
    # The reclaim measures and re-verifies every kept frame of the installation before it
    # can tell whether anything may move: 60 to 90 s on a 9 GB project, measured on the
    # live install 2026-11-28 (91 s profiled, nothing moved). It ran after every task, so
    # "open game" and "close game", which write no frame, each held the task list that
    # long after their result was printed, and a Stop pressed in that silence killed the
    # agent before the next task. A task that wrote no frame has added nothing to reclaim.
    try:
        wrote_frames=any(Path(directory).glob('frame-*.png'))
    except OSError:
        wrote_frames=True
    if not wrote_frames:
        return dict(kind='capture_settle',skipped='the_task_wrote_no_frames',moved=0,moved_bytes=0,
                    over_line=False,archive_notice=False)
    # The tidy looks at the whole installation and takes minutes. After a small task it
    # held the task list far longer than the task itself: live 2026-12-01, a 20-second
    # module exchange (5 presses) was followed by it while "claim rewards" and "collect
    # mail" waited. A small task leaves its few frames for the next long task's tidy,
    # unless the project is already well over its line.
    if not between_runs:
        try:
            frames=sum(1 for _ in Path(directory).glob('frame-*.png'))
            used=workspace.size(capture_retention.roots(ROOT)[0])
            # With "tidy screenshots more often" ticked the slack is gone: any task's
            # end tidies once the project is over its line.
            # Outside developer mode every task's end may tidy (capture_retention.eager).
            slack=0 if capture_retention.eager(ROOT) else SMALL_TASK_SLACK
            line=capture_retention.settle_line(ROOT)
            small=(frames<SMALL_TASK_FRAMES and used<=line*(1+slack))
        except (OSError,ValueError):
            small=False
        if small:
            return dict(kind='capture_settle',skipped='the_task_wrote_few_frames',frames=frames,moved=0,
                        moved_bytes=0,used_bytes=used,over_line=used>line,archive_notice=False)
    log=player()
    log.tell('tidy_between' if between_runs else 'tidy')
    started=clock.monotonic()
    try:
        summary=capture_retention.settle(ROOT,directory,stop=stop_requested)
        if summary.get('interrupted'):
            log.tell('tidy_stopped')
        if summary.get('skipped'):return summary
        summary['seconds']=round(clock.monotonic()-started,1)
        from maalimbus.evidence.documents import write_document
        # The summary of a folder still over the line must be writable: it is the record
        # that says so. Like the task's other evidence it is checked against free disk space.
        with workspace.live_writes():
            write_document(Path(directory)/'storage-settle.json',summary,application_root=ROOT)
    except (ValueError,OSError,KeyError,TypeError) as error:
        log.tell('tidy_failed',error=error)
        return None
    # One line for the whole tidy. A folder still over its line is in storage-settle.json:
    # there is nothing the player can do about frames that are still referenced.
    released=released_in_run(directory)[0]
    log.tell('tidied',time=duration(summary['seconds'],log.language),freed=summary['moved_bytes']/1e9,
             released=log.text('tidied_released',count=released) if released else '',
             trimmed=log.text('tidied_trimmed',runs=summary['archive_trimmed'],size=summary['archive_trimmed_bytes']/1e9)
                     if summary.get('archive_trimmed') else '',
             left=log.text('tidied_more',left=summary['left']) if summary.get('left') else '')
    if summary['archive_notice']:
        log.tell('archive_notice',size=summary['archive_bytes']/1e9,where=summary['archive'])
    return summary


def record_history(directory, task, storage=None):
    """After a task: one row of numbers in the data folder, kept after the frames are gone.

    The row holds times, counts and the stop reason; no frame, account or local path.
    Writing it never changes the task's own outcome.
    """
    from maalimbus.report import run_history
    try:
        directory=Path(directory)
        rows=[]
        for line in (directory/'events.jsonl').read_text(encoding='utf-8').splitlines():
            try:rows.append(json.loads(line))
            except ValueError:continue
        try:result=json.loads((directory/'agent-result.json').read_text(encoding='utf-8'))
        except (OSError,ValueError):result={}
        row=run_history.summary(directory.name,rows,task=task,result=result,storage=storage)
        run_history.append(data_directory(ROOT),row)
    except (OSError,ValueError,KeyError,TypeError) as error:
        player().tell('history_failed',error=error)
        return None
    return row


def released_in_run(directory):
    """`(frames, bytes)` the journal released while the task ran (`diagnostic_sample_released`)."""
    count=size=0
    try:
        for line in (Path(directory)/'events.jsonl').read_text(encoding='utf-8').splitlines():
            if '"diagnostic_sample_released"' not in line:continue
            try:row=json.loads(line)
            except ValueError:continue
            if isinstance(row,dict) and row.get('event')=='diagnostic_sample_released':
                count+=1
                if type(row.get('bytes')) is int:size+=row['bytes']
    except OSError:
        pass
    return count,size


def finish_task(directory, task):
    """What every task does after its result is written, while it still holds the controller.

    Only a run folder inside this installation is handled: a task pointed at a folder
    elsewhere (a test, a diagnostic) leaves no storage record and no history row.
    """
    from maalimbus.evidence import capture_retention
    if Path(directory).resolve().parent not in capture_retention.roots(ROOT)[1]:return None
    if stop_requested():
        # Stop was pressed: hand the list back now. The frames are tidied at the end of
        # the next task (or between its runs); nothing is lost by waiting.
        player().tell('tidy_left')
        return record_history(directory,task,None)
    storage=settle_evidence(directory)
    if not storage or storage.get('skipped'):
        # No tidy, so no line of its own carries what went to the archive while the task ran
        # (the player asked on 2026-11-30 whether that is logged).
        count,size=released_in_run(directory)
        if count:player().tell('released',count=count,size=size/1e6)
    tidy_run_logs(directory)
    return record_history(directory,task,storage)


def tidy_run_logs(directory):
    """After a task: old tasks' run logs leave for the archive (log_retention), about once a day.

    Whatever happens here is reported and never changes the task's own outcome.
    """
    from maalimbus.evidence import log_retention
    log=player()
    try:
        if not log_retention.due(ROOT):return None
        # Said before it starts: the pass took 151 s once and the panel was silent.
        log.tell('logs')
        summary=log_retention.tidy(ROOT,directory,stop=stop_requested)
    except (ValueError,OSError,KeyError,TypeError) as error:
        log.tell('logs_failed',error=error)
        return None
    if summary['moved']:
        log.tell('logs_done',moved=summary['moved'],size=summary['moved_bytes']/1e6,
                 left=log.text('logs_more',left=summary['left']) if summary['left'] else '')
    return summary


def write_run_log(directory, result):
    """Write the human-readable trace of the run beside its machine evidence.

    `agent-result.json` and `events.jsonl` stay the machine record; this file is the
    one a person reads when the task goes red, so it carries one line per step, the
    installation's input-helper posture, and the stop reason spelled out. Writing it
    must never turn a finished run into a failure.
    """
    try:
        helpers = input_helpers.report(ROOT)
        text = event_log.report(result, extra=[input_helpers.line(helpers),
                                               input_helpers.warning(helpers),
                                               event_log.stop_context(result)])
        path = Path(directory) / 'run.log'
        path.write_text(text, encoding='utf-8')
        return path
    except OSError as error:
        player().tell('run_log_failed', error=error)
        return None


class AgentJob:
    """The job surface ``run_node`` reads, for a node already run to its end.

    ``Context.run_task`` is synchronous, so the job standing for it is never pending:
    a caller that polls ``done`` sees it finished without waiting for anything.
    """

    def __init__(self, detail):
        self.detail = detail
        self.native_task_id = getattr(detail, 'task_id', None)
        self.done = True
        self.succeeded = bool(detail is not None and detail.status.succeeded)


class AgentTasker:
    """A tasker that runs pipeline nodes through ``Context.run_task``.

    ``context.tasker.post_task`` cannot be used from inside a custom action: the
    framework's task runner is a single worker, so a node posted here queues behind the
    very task that is waiting for it, and the wait ends in a stop that kills this run.
    ``Context.run_task`` is the framework's own way to run a node from a callback -- it
    runs the sub-task synchronously on this thread.

    ``MaaObserver`` reads ``context.tasker`` and calls ``post_task`` on what it finds,
    so this proxy is both the context the observer is handed and the tasker it drives.
    """

    input_route = 'context'

    def __init__(self, context, *, journal=None, trace=None):
        self.context = context
        self.tasker = self
        self.entries = []
        self.journal = journal
        self.trace = trace

    def post_task(self, entry, pipeline_override=None):
        # Context.run_task shares node hit counts with its enclosing MirrorTask.
        # These read-only nodes have max_hit=1 for a single observation; without
        # resetting only that counter the next observation is skipped forever.
        owned_drive=(entry=='MirrorDrive' and pipeline_override==
                     {'MirrorDrive':{'next':[],'on_error':[]}})
        # Runner's fresh one-action dispatch owns this one hit, not the whole
        # enclosing MirrorTask. Other input nodes and standalone graphs retain
        # their hit counts. Scene/intent/pending/successor guards remain upstream.
        if entry in ('WindowMapObserve', 'WindowBattleObserve') or owned_drive:
            if not self.context.clear_hit_count(entry):
                purpose='owned one-action' if owned_drive else 'read-only observation'
                raise RuntimeError('Maa could not reset the '+purpose+' hit count: '+entry)
        self.entries.append(entry)
        from pipeline_trace import TRACKED_NODES
        started = time.monotonic()
        job = AgentJob(self.context.run_task(entry, pipeline_override))
        if self.trace is not None and self.journal is not None and entry in TRACKED_NODES:
            outcome = self.trace.finish(entry, started, job)
            try:
                self.journal.record('native_pipeline_task', **outcome)
                if not job.succeeded and entry not in ('WindowMapObserve', 'WindowBattleObserve'):
                    step_line(self.journal, f"原生动作失败 {entry}，任务 {outcome['task_id']}，"
                              f"耗时 {outcome['elapsed_ms']} ms。")
            except (OSError, UnicodeError):
                pass  # Tracing cannot change the framework verdict after dispatch.
        return job

    def post_stop(self):
        """Nothing to stop: every node this proxy posts has already finished."""
        return AgentJob(None)


class CaptureProfileProbeAction(CustomAction):
    """Explicit diagnostic mode: real observer/remote options, never a planner."""
    def __init__(self,recognition):
        super().__init__();self.recognition=recognition

    @guarded_callback(False)
    def run(self,context,argv):
        from maalimbus.device.capture_profiles import BattleCaptureObserver
        params=json.loads(argv.custom_action_param or '{}')
        count=int(params.get('reads',3))
        if not 1<=count<=8:raise ValueError('Bounded diagnostic read count required')
        end=time.monotonic()+min(120,max(1,float(params.get('budget',90))))
        journal=self.recognition.journal
        raw=runner.MaaObserver(AgentTasker(context),journal.directory,
                              failure_provider=lambda:self.recognition.callback_failure)
        observer=BattleCaptureObserver(raw,context.tasker.controller,note=journal.record)
        for index in range(count):
            event=runner.observe(observer,deadline=end)
            journal.record('capture_profile_probe_read',index=index,
                           result_record=str(journal.directory/(event['frame']+'.json')),
                           scene=event['scene'],size=event['size'],image_sha256=event['image_sha256'],
                           frame_ref=event.get('frame_ref'),
                           input_sent=False)
        return True


class GlobalSettingsAction(CustomAction):
    """Persist explicitly edited MXU builds before the loop can send input."""
    def __init__(self, recognition):
        super().__init__()
        self.recognition = recognition

    def save_shop_weights(self, context, directory):
        """Keep the player's shop weights as written; the shop reads them at each visit.

        They are only the player's preferences, so they apply at once, also inside a run.
        """
        try:
            text = (context.get_node_data('MirrorShopWeights') or {})['attach'].get('weights', '')
        except (KeyError, TypeError, AttributeError):
            return    # a pipeline packaged before the setting existed
        from maalimbus.shop import shop_weights
        shop_weights.save(Path(directory), text)
        weights, problems = shop_weights.parse(text, GiftCatalog(ROOT / 'assets/resource/base'))
        self.recognition.journal.record('shop_manual_weights_saved', weights=weights,
                                        problems=problems, device_input=False)
        if str(text).strip():
            log = player()
            log.once(shop_weights.summary(weights, problems, log.language))

    @guarded_callback(False)
    def run(self, context, argv):
        try:
            return self.apply(context)
        except (ValueError,KeyError,OSError) as error:
            result=dict(passed=False,reason='mirror_settings_rejected',error=str(error),
                        input_sent=False,clicks_sent=0,verified_clear=False)
            directory=self.recognition.journal.directory
            self.recognition.journal.record('mirror_settings_rejected',**result)
            write_loop_result(directory,result)
            write_run_log(directory,result)
            return False

    def apply(self, context, running_team=None, queue=True):
        """Let MainTask handle expected preparation failures without poisoning callbacks.

        With a run in progress (`running_team`), only that team keeps its loadout and the
        queue is left alone; every other team still takes its saved settings, because the
        rotation may start one of them inside this very task. Live 2026-11-28: every start
        since 11-26 resumed a run, the whole step was skipped, and team 2's next run
        deployed the order saved on 11-16 instead of the one written in its settings.
        """
        directory = data_directory(ROOT)
        self.save_shop_weights(context, directory)
        edits = collect_builds(context.get_node_data)
        if running_team is not None:
            # The running team takes its systems and deployment order now: they only steer
            # the program's own choices (gifts, shop, fusion, packs) and the next team page.
            # Its starlight waits for the run to end, because the run bought it already.
            # Until 2026-11-29 the systems waited too, and a long task carried the old ones
            # run after run (team 2's written 烧充震 never reached a decision).
            edits = {slot: (edit if slot != str(running_team) else
                            dict(keywords=edit['keywords'], order=edit['order']))
                     for slot, edit in edits.items()}
            changed = apply_builds(directory, edits)
            self.recognition.journal.record('global_build_settings_applied', slots=changed,
                                            kept_for_the_run=running_team, mirror_queue=None,
                                            device_input=False)
            return True
        changed = apply_builds(directory, edits)
        # The Mirror queue is the Mirror task's own choice; a Luxcavation task that takes
        # the teams' settings leaves it alone (queue=False).
        choice = collect_mirror_queue(context.get_node_data) if queue else None
        if choice is not None:
            mode,queue=choice
            give_teams_a_record(directory, queue, self.recognition.journal)
            TaskPreferences(directory).set_mirror_queue(mode, queue)
            step_line(self.recognition.journal,'本轮队伍设置：'+('单队 ' if mode=='single' else '依次轮换 ')+
                      ', '.join('Team'+str(slot) for slot in queue)+'。')
        self.recognition.journal.record('global_build_settings_applied', slots=changed,
                                        mirror_queue=choice,device_input=False)
        return True


#: How a Mirror task may end without failing its list. "Not enough modules for the
#: payout": the run is cleared, the game charged nothing, the reward waits for a later
#: claim and the notice is put away. Counted as a failure until 2026-12-03, it made the
#: setting "after a task fails: stop" skip closing the game and the emulator, though
#: nothing was left on screen to look at (live pi-20261203-220533: cleared, 5 modules
#: asked, too few on hand). Every other ending that does not pass still fails the task.
ENDS_NORMALLY = frozenset(['not_enough_enkephalin_modules_for_the_payout'])


def ends_the_task(result):
    """Whether the task list may go on after this Mirror result."""
    return bool(result.get('passed')) or result.get('reason') in ENDS_NORMALLY


class MirrorLoopAction(CustomAction):
    """Drive a whole Mirror Dungeon run from inside the task the agent already owns.

    The loop is :mod:`maalimbus.mirror.runner` -- the same one ``tools/probes/window_step.py`` drives
    from the command line -- and this action only supplies the Maa instances the PI
    gave the agent: the controller as the device, ``context.run_task`` as the tasker the
    observation nodes run through, and the run directory as the evidence journal. Input
    leaves through the controller's own ``post_click``/``post_swipe``, because that
    controller is the process that owns the device.

    The run always reports through the journal: ``mirror_loop_start`` once,
    ``mirror_loop_stopped`` when the loop returns, whatever its reason, and
    ``mirror_loop_error`` with a traceback when the wiring or the device failed. The
    summary the runner returns is written to ``agent-result.json`` in the run directory.
    """

    def __init__(self, recognition):
        super().__init__()
        self.recognition = recognition

    def _build_loop(self, game):
        """Build the device, the observer, the run's record and the loop that plays on them."""
        subtasks=AgentTasker(game.context,journal=game.journal,
                             trace=getattr(self.recognition,'pipeline_trace',None))
        # Maa5.12.2 RemoteTasker::controller replaces its unique_ptr on
        # every lookup. Re-reading it invalidates earlier borrowed handles.
        # Resolve once in this callback, never cache across callbacks.
        game.controller = game.context.tasker.controller
        device = runner.MaaDevice(game.controller, deadline=game.deadline,tasker=subtasks,
            target_long_side=runner._TARGET_LONG_SIDE, before_input=game.journal.before_input)
        observer = runner.MaaObserver(subtasks, game.directory,
            failure_provider=lambda:self.recognition.callback_failure)
        game.journal.capacity_successor_size=None
        if 'MAALIMBUS_TARGET_LONG_SIDE' not in os.environ:
            from maalimbus.device.capture_profiles import BattleCaptureObserver
            observer=BattleCaptureObserver(observer,game.controller,note=game.journal.record)
            game.journal.capacity_successor_size=observer.successor_size
            game.result['capture_policy']=dict(mode='qualified_battle_1280_full_fallback',
                                          full_successor_size=list(observer.successor_size))
        store, run_id = loop_store(game.settings, game.journal)
        game.journal.capacity_scope = run_id
        if store is not None:
            game.result['run_ledger'] = dict(path=str(store.path), run=run_id,
                                        team=store.team_slot,
                                        rotation=store.data['rotation'])
        from maalimbus.common.runtime_paths import data_directory as _data_directory
        # Which preferences this run actually loaded, so "I changed the config"
        # and "the run saw it" stop being the same sentence (D282).  The installed
        # tree resolves its own config/ and never inherits the checkout's.
        game.journal.record('mirror_loop_start', directory=str(game.directory), budget=game.budget,
                       deadline=game.deadline, ignored_params=game.ignored, run_scope=run_id,
                       data_directory=str(_data_directory()),
                       team_profiles=str(getattr(store, 'path', None)),
                       **game.settings.as_dict())
        game.loop = runner.MirrorRunner(device, settings=game.settings,
            locale=self.recognition.locale_name,
            registry=json.loads(runner.REGISTRY.read_text(encoding='utf-8')),
            store=store, directory=game.directory, journal=game.journal, observer=observer,
            run_id=run_id, result=game.result)
        # A loop built again goes on with this task: the runs asked for are counted
        # from where the task began, and the battle the broken loop was in is owed.
        if game.baseline is None:
            game.baseline = game.loop.run_baseline
        game.loop.run_baseline, game.loop.carried = game.baseline, game.carried
        from maalimbus.common import storage as _storage
        while _storage.HEALED:
            game.journal.record('state_file_compacted', device_input=False,
                           **_storage.HEALED.pop(0))
        # Waits inside a battle look without recording (LimbusRecognition.peek).
        game.loop.peek = lambda: self.recognition.peek(game.context, game.controller)
        if game.params.get('battle_scope'):
            # One battle outside a Mirror run (a Luxcavation stage): no run ledger, so
            # the loop has no deployment record of its own, and the team page stops
            # without one. It gets its own file and scope; the Mirror run's record is
            # never touched.
            from maalimbus.team.deployment_transaction import DeploymentTransaction
            game.loop.deployment_transaction=DeploymentTransaction(
                data_directory(ROOT)/'user-lux-deployment-transaction.json')
            game.loop.run_id=str(game.params['battle_scope'])
            game.journal.capacity_scope=game.loop.run_id
        startup=getattr(self.recognition,'startup_window',None)
        if (startup and startup['serial']==game.controller.info.get('adb_serial')):
            game.loop.startup_deadline=min(game.deadline,startup['until'])
        # A single continuous loop can finish, rotate and enter another scope.
        # Bind each capacity trace to the current run, not the launch's first.
        game.journal.capacity_scope_provider = lambda: game.loop.run_id
        # The deployment counter is printed on a small panel that a whole-frame OCR
        # pass drops (D25); the loop needs the framework's own OCR entry to read the
        # enlarged crop when that happens.
        game.loop.run_recognition_direct=getattr(game.context,'run_recognition_direct',None)
        # A team edit held for the run in progress ("kept_for_the_run") is applied when
        # that run is over and the loop enters the next one, inside the same task: live
        # 2026-11-29 the next run of team 2 still played its old keywords.
        def _apply_settings_for_the_next_run():
            try:
                GlobalSettingsAction(self.recognition).apply(game.context)
            except (ValueError,KeyError,OSError,RuntimeError,TypeError) as error:
                game.journal.record('global_build_settings_deferred',error=str(error)[:200],device_input=False)
            # The same bounded tidy a task gets at its end, between its runs.
            summary=settle_evidence(game.directory,between_runs=True)
            if summary is not None:
                game.journal.record('capture_settle_between_runs',device_input=False,
                               **{k:v for k,v in summary.items() if k in ('moved','moved_bytes','left','skipped','after_bytes','over_line')})
        game.loop.on_new_run=_apply_settings_for_the_next_run
        game.loop.configure(deadline=game.deadline)

    def _go_on_after(self, game, error):
        """The loop crashed: write it down, and True when it may be built again."""
        game.journal.record('mirror_loop_error', error=str(error),
                       error_type=type(error).__name__,
                       stop_path='agent_loop',   # D50: an error is an ending too
                       traceback=traceback.format_exc(),
                       verified_clear=False)
        # A crash is not the end of the task: the run's own records say where it
        # is, so the loop is built again from them and goes on, as a manual
        # restart would (the player, 2026-12-10: do not just crash, clean up and
        # resume). Bounded, and only while the task's own time remains.
        if (game.resumes < LOOP_RESUMES and time.monotonic() < game.deadline - RESUME_MARGIN
                and not stop_requested()):
            game.resumes += 1
            game.journal.record('mirror_loop_resumed', attempt=game.resumes, limit=LOOP_RESUMES,
                           after=type(error).__name__, error=str(error)[:200],
                           device_input=False)
            if game.loop is not None:
                from maalimbus.mirror.session_resume import carry
                game.carried = carry(game.loop)
                game.set_aside(game.loop)
                game.result = game.fresh_result()
            game.loop = None
            # A failure latched by the broken loop would refuse every input of the next one.
            clear_callback_failure(self.recognition, game.journal)
            pause_unless_stopped(RESUME_PAUSE)
            return True
        return False

    @guarded_callback(False)
    @workspace.live_writes()
    def run(self, context, argv):
        game = SimpleNamespace(context=context)
        game.params = json.loads(argv.custom_action_param or '{}')
        game.directory = loop_directory(game.params)
        game.settings, game.ignored = loop_parameters(game.params)
        game.budget = loop_budget(game.params, game.settings.run_count)
        game.deadline = time.monotonic() + game.budget
        # The observation nodes journal through the recognition and the loop reads the
        # run directory, so both halves of one run share one journal.
        existing=self.recognition.journal
        game.journal=(existing if existing is not None and existing.directory.resolve()==game.directory.resolve()
                 else Journal(game.directory))
        self.recognition.journal = game.journal
        def fresh_result():
            return dict(pid=os.getpid(), address=game.settings.address, controller='Maa AgentServer',
                        observe_only=bool(game.settings.observe_only), steps=[], clicks_sent=0,
                        verified_clear=False, foreground_before=None)
        # What the loops before the present one did. Each loop fills a result of its own,
        # because one failed step in the list would keep every later loop from passing.
        earlier = dict(steps=[], decisions=[], clicks_sent=0)
        def set_aside(loop):
            for key, value in earlier.items():
                earlier[key] = value + loop.artifacts.get(key, type(value)())
        def whole(result):
            for key, value in earlier.items():
                if value:
                    result[key] = value + (result.get(key) or type(value)())
            return result
        game.fresh_result, game.set_aside = fresh_result, set_aside
        game.result = fresh_result()
        # A Luxcavation fight is one part of its task, which says its own ending.
        announce = not game.params.get('battle_scope')
        game.loop = None
        game.baseline = game.carried = None
        rescue = dict(tries=0, done=None)
        game.resumes = 0
        while True:
            try:
                self._build_loop(game)
                # The player counts complete runs, not steps: the loop already stops on its own
                # completed-run condition (`runner.py:2846`), so a named run count turns the step
                # window into a safety net -- a five-floor dungeon must not be cut halfway by a
                # window number the user picked to mean 'three dungeons'.
                window = 1 if game.settings.observe_only else int(game.settings.steps)
                if not game.settings.observe_only:
                    # The step window is not a setting any more: it is only the net under a
                    # loop that never ends on its own. A run takes roughly 600 to 800 steps,
                    # so the net is far above what the runs asked for can use; the run count,
                    # the stall watch and each page's own bounded tries are what stop a window.
                    window = max(window, 4000, 1500 * int(getattr(game.settings, 'run_count', 0) or 0))
                game.result = game.loop.run(steps=window,
                                  interval=float(game.settings.interval),
                                  round_limit=1 if game.settings.observe_only else window,
                                  deadline=game.deadline)
                recovery = self._rescue(game.context, game.controller, game.journal, game.loop, game.result, rescue, deadline=game.deadline,
                                        observe_only=game.settings.observe_only,
                                        battle_scope=bool(game.params.get('battle_scope')))
                if recovery is None:
                    break
                from maalimbus.mirror.session_resume import carry
                game.carried = dict(carry(game.loop), recovery=recovery)
                set_aside(game.loop)
                game.result, game.loop = fresh_result(), None
                if recovery['action'] == 'rebuild':
                    pause_unless_stopped(RESUME_PAUSE)
                continue
            except TimeoutError as error:
                # This run's own budget, or a device job that outlived its own timeout: a
                # bounded stop, reported with the record of what already happened.
                game.result = game.loop.summary() if game.loop is not None else game.result
                game.result['reason'] = 'loop_deadline_exceeded'
                game.result['error'] = str(error)
                break
            except Exception as error:
                failure=self.recognition.callback_failure
                error_text=(str(failure.get('error_type'))+': '+str(failure.get('error'))
                            if failure else str(error))
                if self._go_on_after(game, error):
                    continue
                game.result = game.loop.summary() if game.loop is not None else game.result
                game.result.update(passed=False, reason='mirror_loop_failed', error=error_text,
                              error_type=type(error).__name__)
                write_loop_result(game.directory, whole(game.result), announce=announce)
                write_run_log(game.directory, game.result)
                return False
        write_loop_result(game.directory, whole(game.result), announce=announce)
        write_run_log(game.directory, game.result)
        game.journal.record('mirror_loop_stopped', reason=game.result.get('reason'),
                       stop_path='agent_loop',   # D50: the ending names its writer
                       steps=len(game.result.get('steps') or []),
                       clicks_sent=game.result.get('clicks_sent', 0),
                       passed=game.result.get('passed'), directory=str(game.directory))
        if not game.result.get('passed') and ends_the_task(game.result):
            game.journal.record('mirror_task_ended_normally', reason=game.result.get('reason'))
        return ends_the_task(game.result)


    def _rescue(self, context, controller, journal, loop, result, rescue, *, deadline, observe_only,
                battle_scope):
        """Get the task out of a stop the rescue table names (stop_recovery).

        Returns what was done, for the loop that goes on, or None when the stop is the
        task's ending. `rescue` keeps the count of recoveries since the last progress.
        """
        from maalimbus.screen import pages, service_notice
        from maalimbus.mirror import stop_recovery
        reason = result.get('reason')
        if result.get('passed') or stop_recovery.named(reason) == stop_recovery.FINAL:
            return None
        info = getattr(controller, 'info', None) or {}
        android, ledger = info.get('type') == 'adb', loop.store is not None
        payment = notice = None
        if android and ledger:
            done = stop_recovery.floors_done(loop.store)
            if rescue['done'] is not None and (
                    done > rescue['done'] or stop_recovery.cleared_nodes(loop.artifacts['steps'])):
                rescue['tries'] = 0
            rescue['done'] = done
            payment = stop_recovery.unanswered_payment(loop)
            frame = runner.frame_file(journal.directory)
            if frame is not None:
                notice = service_notice.from_record(json.loads(frame.read_text(encoding='utf-8')))
        action, kept_by = stop_recovery.decide(
            reason, tries=rescue['tries'], seconds_left=deadline - time.monotonic(),
            stop_pressed=stop_requested(), observe_only=observe_only, battle_scope=battle_scope,
            android=android, ledger=ledger, payment=payment, notice=notice)
        if action == stop_recovery.FINAL:
            journal.record('mirror_stop_kept_final', reason=reason, kept_by=kept_by, device_input=False)
            return None
        rescue['tries'] += 1
        restart = action == stop_recovery.RESTART
        recovery = dict(reason=reason, action=action, attempt=rescue['tries'], limit=stop_recovery.LIMIT,
                        page_before=loop.state.get('last_named_page'))
        # The player's log says it from this row (PlayerLog._on_mirror_stop_recovery_started).
        journal.record('mirror_stop_recovery_started', device_input=restart,
                       unread=pages.kind_of(reason=reason) == 'unreadable_text', **recovery)
        clear_callback_failure(self.recognition, journal)
        if restart:
            if not restart_game(context, journal, 'mirror'):
                result['restart_failed'] = not stop_requested()
                return None
            self.recognition.startup_window = dict(until=time.monotonic() + STARTUP_SECONDS,
                                                   serial=info.get('adb_serial'))
        return recovery


def _mirror_preflight_stop_detail(config, active):
    """Report durable intent without assuming that an unstored frame was read."""
    from maalimbus.shop.shop_transaction import ShopTransaction

    detail = dict(page='镜牢恢复预检', input_status='not_sent')
    scope = active.get('id')
    if not isinstance(scope, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',scope):
        return detail
    try:
        shop = ShopTransaction(config/f'user-shop-{scope}.json')
    except (ValueError,OSError):
        return detail
    pending = (shop.data or {}).get('pending') or {}
    if pending.get('scope')==scope:
        detail.update(floor=(pending.get('decision_context') or {}).get('floor'),
                      pending_kind=pending.get('kind'), pending_stage=pending.get('stage'),
                      item=pending.get('name'), price=pending.get('price'), expected_page='SHOP')
    return detail


def book_mirror_day(directory, journal):
    """Book the complete runs of this task in the day's ledger.

    The run is over and its result written by now: a booking that fails is told on its own
    line and never changes that result.
    """
    from maalimbus.mirror import mirror_schedule
    try:
        return mirror_schedule.book_result(data_directory(ROOT), directory, datetime.now(timezone.utc))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        journal.record('mirror_day_not_booked', error_type=type(error).__name__, error=str(error)[:200],
                       device_input=False)
        player().tell('day_not_booked', error=str(error)[:200])
        return None


#: One task list per agent process: MXU starts the agent for a list and stops it at the
#: end. The first task of this list that failed, if any.
_TASK_LIST = {'failed': None, 'hinted': False}


def task_failure_policy(get_node):
    """`continue` (the rest of the list still runs) or `stop` (later tasks are skipped)."""
    try:
        mode = get_node('Global_global_task_failure').get('attach', {}).get('mode', 'continue')
    except (KeyError, TypeError, AttributeError):
        return 'continue'   # a pipeline built before the setting existed
    if mode not in ('continue', 'stop'):
        raise ValueError('Unknown task failure policy')
    return mode


class MainTaskAction(CustomAction):
    """Six task entries, one controller owner and explicit task evidence."""
    def __init__(self, recognition):
        super().__init__()
        self.recognition=recognition

    def take_team_settings(self,context,journal):
        """Copy every team's settings into the saved team records, once, for any game task.

        The settings the player edits are the one source of a team's systems, deployment
        order and starlight; a dozen readers (the Mirror loop, the Luxcavation stages,
        rewards, starlight, the shop) read the saved record.  Until 2026-12-11 only the
        Mirror task copied the settings over, so a task earlier in the list read a stale
        record: live 00:10 the EXP stage deployed team 2's old order although "read team
        orders" had written the new one at 00:05.  The copy now happens here, at the one
        entry every game task passes.  A team with a Mirror run in progress keeps its
        loadout and the Mirror queue stays the Mirror task's own choice (queue=False);
        the Mirror task still settles both itself.
        """
        try:
            ledger=data_directory(ROOT)/'user-run-ledger.json'
            active=read_json(ledger).get('active') if ledger.exists() else None
            GlobalSettingsAction(self.recognition).apply(
                context,running_team=None if active is None else active.get('team'),queue=False)
        except (ValueError,KeyError,OSError,RuntimeError,TypeError,AttributeError) as error:
            # A context without option nodes (a pipeline packaged before the settings
            # existed) leaves the saved records as they are; the task still runs.
            journal.record('global_build_settings_deferred',error=str(error)[:200],device_input=False)

    @guarded_callback(False,new_task=True)
    @workspace.live_writes()
    def run(self,context,argv):
        ok=False
        try:
            # Settings -> Software update: one check per task list, off the task's path.
            from maalimbus.release.software_update import once_per_list
            once_per_list(ROOT)
        except Exception:
            pass
        try:
            ok=self._run(context,argv)
            return ok
        finally:
            if ok is not True and _TASK_LIST['failed'] is None:
                try:
                    _TASK_LIST['failed']=json.loads(argv.custom_action_param or '{}').get('task')
                except (ValueError,AttributeError):
                    _TASK_LIST['failed']='unknown'

    def _open_game(self, job):
        """Bring the game to the front, or say that the Windows client is the player's to start."""
        if job.context.tasker.controller.info.get('type')=='win32':
            if not InputPreflight(self.recognition).run(job.context,job.argv):
                return job.reject('Actual Windows game identity failed')
            job.result=dict(passed=True,reason='existing_windows_game_verified',input_sent=False)
        else:
            from maalimbus.device import game_launch
            try:
                job.result=game_launch.open_game(job.context.tasker.controller,data_directory(ROOT),job.journal,
                                             stop=stop_requested)
            except game_launch.ERRORS as error:
                job.result=game_launch.refused(error)
            if job.result['reason'] in game_launch.NOT_STARTED:
                job.result['user_message']=event_log.explain(job.result['reason'])
                job.journal.record('main_task_stopped',task=job.task,**job.result)
            if (job.result.get('passed') and job.result.get('input_sent') is True
                    and job.result.get('reason') in ('game_foreground_after_native_launch',
                                                 'game_foreground_after_recovery')):
                self.recognition.startup_window=dict(until=time.monotonic()+STARTUP_SECONDS,
                    serial=job.context.tasker.controller.info['adb_serial'])
        return None

    def _prepare_pictures(self, job):
        """Fetch the recognition pictures; the game is not looked at."""
        # Fetches the Lix-origin bitmaps onto this machine; the game is not looked at.
        from maalimbus.release import asset_fetch, local_assets, own_capture
        def fetched(done,total):
            if done%60==0 and done<total:job.log.tell('pictures',done=done,total=total)
        summary=asset_fetch.fetch(ROOT,stop=stop_requested,progress=fetched)
        groups=local_assets.inventory(ROOT)
        for line in asset_fetch.say(summary,groups,job.log.language):job.log.say(line)
        job.result=dict(task=job.task,passed=bool(summary['complete']),
                    reason='lix_bitmaps_in_place' if summary['complete'] else 'lix_bitmaps_incomplete',
                    input_sent=False,clicks_sent=0,verified_clear=False,written=summary['written'],
                    already=summary['already'],refused=len(summary['refused']),failed=len(summary['failed']),
                    interrupted=summary['interrupted'],groups_missing=sorted(local_assets.incomplete(groups)),
                    cut_on_first_sight=own_capture.to_cut(groups))
        job.journal.record('main_task_stopped',**job.result)

    def _run_mirror(self, job):
        """The Mirror task: today's schedule, the run still open, the settings, then the loop."""
        # The schedule answers before anything looks at the game: a start on a
        # day that is not chosen, or after the day's runs are booked, ends here.
        try:
            from maalimbus.mirror import mirror_schedule
            job.scheduled=mirror_schedule.gate(data_directory(ROOT),
                *mirror_schedule.collect(getattr(job.context,'get_node_data',None)),datetime.now(timezone.utc))
        except (ValueError,KeyError,OSError,TypeError) as error:
            return job.reject('mirror_settings_rejected',error)
        try:
            from maalimbus.reward.reward_task_budget import apply_standing
            claim=getattr(job.context,'get_node_data',None)
            nodes=claim
            claim=nodes('MirrorRewardClaim').get('attach',{}).get('modules','saved') if nodes else 'saved'
            try:
                lost=nodes('MirrorRewardClaimLost').get('attach',{}).get('lost','saved') if nodes else 'saved'
            except KeyError:
                lost='saved'  # a pipeline built before the lost-run choice existed
            job.journal.record('mirror_reward_claim_setting',selection=claim,lost=lost,
                           outcome=apply_standing(data_directory(ROOT),claim,lost))
        except KeyError:
            pass  # a pipeline built before the setting existed
        except (ValueError,OSError,TypeError) as error:
            return job.reject('mirror_settings_rejected',error)
        if job.scheduled is not None:
            job.journal.record('mirror_schedule',**job.scheduled)
            if not job.scheduled['left']:
                job.result=dict(passed=True,reason=job.scheduled['reason'],task=job.task,input_sent=False,
                            clicks_sent=0,verified_clear=False,schedule=job.scheduled,
                            user_message=event_log.explain(job.scheduled['reason']))
                job.journal.record('main_task_stopped',**job.result)
                write_loop_result(job.directory,job.result)
                return True
        try:
            job.config=data_directory(ROOT)
            job.ledger=job.config/'user-run-ledger.json'
            if job.ledger.exists():
                job.value=read_json(job.ledger)
                if not isinstance(job.value,dict) or 'active' not in job.value:
                    raise ValueError('Invalid saved Mirror ledger')
                if job.value['active'] is not None:
                    decided = self._look_at_the_open_run(job)
                    if decided is not None:
                        return decided
            active=read_json(job.ledger).get('active') if job.ledger.exists() else None
            if active is None:
                GlobalSettingsAction(self.recognition).apply(job.context)
            else:
                # The run in progress keeps the loadout it entered with and the
                # queue waits for the next entry; the other teams take their
                # settings now, since the rotation may start one of them.
                GlobalSettingsAction(self.recognition).apply(job.context,running_team=active.get('team'))
                step_line(job.journal,'当前阶段：旧局仍在进行；队伍 %s 的体系和出战顺序已更新（出战顺序下一场战斗起生效），'
                          '星光等这一局结束后再用；其他队伍的设置已应用。' % active.get('team'))
                job.journal.record('mirror_entry_preparation',retired=False,
                    reason='a_run_is_still_in_progress',game_input=False)
        except (ValueError,KeyError,OSError,RuntimeError,TimeoutError,TypeError) as error:
            return job.reject('mirror_settings_rejected',error)
        decided = self._mirror_parameters(job)
        if decided is not None:
            return decided
        passed=MirrorLoopAction(self.recognition).run(job.context,job.selected)
        latched=self.recognition.callback_failure
        if latched is not None and not (job.directory/'agent-result.json').is_file():
            # The loop's own guard caught it and journalled the traceback.
            return job.broken(latched.get('error_type'),latched.get('error'))
        # Booked with or without a schedule: the ledger is the record of what the
        # day saw finished, and a schedule switched on later must find it.
        book_mirror_day(job.directory,job.journal)
        return passed

    def _look_at_the_open_run(self, job):
        """Whether the game still has the run the ledger calls open."""
        # Queue application used to fail before the runner could
        # observe that the user had ended the previous dungeon.
        # A run that is still playing answers with a page the entry
        # observation does not know (a battle, a floor node); that is
        # not proof the game dropped the run, so the ledger keeps it
        # and the loop reads the page itself. Only a freshly proven
        # idle entry or picker may retire the old run.
        step_line(job.journal,'当前阶段：启动前核对旧局与队伍设置。')
        job.observer=runner.MaaObserver(AgentTasker(job.context),job.directory,
            failure_provider=lambda:self.recognition.callback_failure,identity_only=True)
        try:
            runner.observe(job.observer,time.monotonic()+30)
        except runner.ObservationCallbackFailed as error:
            if error.failure.get('error_type')!='EvidenceCapacityUnavailable':
                raise
            return job.reject('evidence_capacity_unavailable_before_input',
                          error.failure.get('error'),
                          _mirror_preflight_stop_detail(job.config,job.value['active']))
        except (RuntimeError,OSError,TimeoutError) as error:
            job.journal.record('mirror_entry_preparation',retired=False,
                reason='active_run_page_unreadable',error=str(error),
                game_input=False)
        else:
            from maalimbus.mirror.run_wiring import reconcile_idle_entry
            store=RunStore(job.ledger,[SimpleNamespace(slot=s) for s in job.value['team_slots']])
            outcome=reconcile_idle_entry(store,runner.frame_file(job.directory))
            job.journal.record('mirror_entry_preparation',**outcome)
        return None

    def _mirror_parameters(self, job):
        """The Mirror settings of this start, as the loop's own parameters."""
        from maalimbus.mirror import mirror_schedule
        try:
            from maalimbus.settings.mirror_preferences import collect as collect_preferences, apply as apply_preferences
            preference_edit=collect_preferences(job.context.get_node_data)
            if preference_edit is not None:
                give_teams_a_record(data_directory(ROOT),[preference_edit['slot']],job.journal)
                apply_preferences(data_directory(ROOT),preference_edit,
                    gifts=self.recognition.gift_catalog().entries,
                    packs=self.recognition.theme_catalog().names)
            from maalimbus.mirror.mirror_starlight import collect,apply
            source,star_task=collect(job.context.get_node_data)
            apply(data_directory(ROOT),source,star_task)
            node=job.context.get_node_data('MirrorLoop')
            from maalimbus.settings.mirror_task_options import collect as collect_task_options
            loop_params=dict(node['action']['param']['custom_action_param'])
            loop_params['directory']=str(job.directory)
            loop_params.update(collect_task_options(job.context.get_node_data))
            if 'gift_keyword' not in loop_params:
                # D32: left at "saved", the starting gifts follow the systems of
                # the team each run plays; the runner asks for them run by run.
                loop_params['gift_from_team']=True
            from maalimbus.shop.shop_settings import FIELDS
            for name,field in zip(('MirrorShopPolicy','MirrorShopRefreshLimit','MirrorShopCoinReserve'),FIELDS):
                choice=job.context.get_node_data(name)['attach'][field]
                if choice!='saved':loop_params[field]=choice
            if job.scheduled is not None:
                loop_params['run_count']=mirror_schedule.run_count(loop_params.get('run_count'),job.scheduled['left'])
            job.selected=SimpleNamespace(custom_action_param=json.dumps(loop_params),node_name='MirrorLoop')
        except (ValueError,KeyError,OSError,TypeError) as error:
            return job.reject('mirror_settings_rejected',error)
        return None

    def _claim_rewards(self, job):
        """Claim a finished run's reward."""
        from maalimbus.reward.reward_task_budget import apply as apply_reward_budget
        apply_reward_budget(data_directory(ROOT),job.context.get_node_data('RewardModuleBudget')['attach']['maximum'])
        from maalimbus.reward.reward_task import execute
        job.device=runner.local_device(job.context.tasker.controller,tasker=AgentTasker(job.context),
                                   deadline=time.monotonic()+90)
        job.result=execute(data_directory(ROOT),job.directory,job.observer,job.device,job.journal)
        write_loop_result(job.directory,job.result)
        # A run finished by this task (reward claimed, lobby reached) is a Mirror run of today.
        book_mirror_day(job.directory,job.journal)
        return bool(job.result.get('passed'))

    def _read_team_order(self, job):
        """Read the order shown in the game into the team's settings."""
        # Down the TEAMS list from #1: one press per team row, the order read off the cards.
        from maalimbus.team import team_order_task
        registry=runner._load_registry()
        job.device=runner.local_device(job.context.tasker.controller,tasker=AgentTasker(job.context),
                                   deadline=time.monotonic()+840)
        limit=time.monotonic()+840
        def team_page(record):
            size=tuple(record.get('size') or (1920,1080))
            return runner.team_state(record,runner.controls_by_id(registry,size))
        def press(box):
            return runner.one_shot_click(job.device,job.observer,box,label='read_team_order_row',
                journal=job.journal,deadline=limit,rounds=2,interval=1.0)['settled']
        def drag(start,to):
            x,y,w,h=start
            return runner.one_shot_swipe(job.device,job.observer,[x+w//2,y+h//2,to[0],to[1],600],
                label='read_team_order_list',journal=job.journal,deadline=limit,rounds=2,interval=1.0)['settled']
        try:
            count=job.context.get_node_data('ReadTeamOrderCount')['attach']['count']
        except (KeyError,TypeError):
            count=1
        # What is read goes into the settings the player sees: the client's own
        # configuration, through the client's own local service.
        from maalimbus.settings import mxu_settings
        client=ROOT/'config'
        try:
            job.result=team_order_task.read(data_directory(ROOT),count,
                observe=lambda:runner.observe(job.observer,limit),press=press,drag=drag,
                team_state=team_page,frame=lambda:runner.frame_file(job.directory),
                write=lambda lines:mxu_settings.write_orders(client,lines),
                language=mxu_settings.service(client)[1])
        except ValueError as error:
            return job.reject(str(error))
        job.result['task']=job.task
        if job.result.get('recorded'):job.log.say(team_order_task.say(job.result,job.log.language))
        job.journal.record('main_task_stopped',**job.result)
        write_loop_result(job.directory,job.result)
        return bool(job.result.get('passed'))

    def _run_luxcavation(self, job):
        """One EXP or Thread clear, booked in the day's ledger."""
        # One clear a day: the stage list, the highest stage, the fight (the
        # Mirror loop's own battle handling, without a run ledger), then the
        # day is booked in the daily ledger (lux_run).
        from maalimbus.daily import lux_run
        from maalimbus.daily.daily_ledger import server_day
        from maalimbus.common.storage import ProfileStore
        try:
            choice=job.context.get_node_data('Lux'+job.task.title()+'Team')['attach']['slot']
            if choice:give_teams_a_record(data_directory(ROOT),[choice],job.journal)
            profiles=ProfileStore(data_directory(ROOT)/'user-team-profiles.json').load()
            build=next(p for p in profiles if p.slot==(choice or profiles[0].slot))
        except (ValueError,KeyError,OSError,StopIteration,IndexError) as error:
            return job.reject('lux_saved_team_not_found',error)
        now=datetime.now(timezone.utc)
        # The clock covers one restart of the game and its title screen as well.
        job.device=runner.local_device(job.context.tasker.controller,tasker=AgentTasker(job.context),
                                   deadline=time.monotonic()+lux_run.SECONDS+240)
        def lux_restart():
            job.log.tell('restart')
            return restart_game(job.context,job.journal,job.task)
        try:
            battles=int(job.context.get_node_data('Lux'+job.task.title()+'Count')['attach']['count'] or 1)
        except (KeyError,TypeError,ValueError,AttributeError):
            battles=1   # a pipeline packaged before the count existed
        battles=max(1,min(battles,lux_run.MOST_BATTLES))
        def lux_battle(slot,battles=1):
            # Each consecutive fight is a whole battle for the loop's step budget.
            loop_params=dict(run_store='',stop_page='LUXCAVATION',team=slot,budget=1500*battles,
                             directory=str(job.directory),
                             battle_scope='lux-%s-%s'%(job.task,server_day(now)))
            selected=SimpleNamespace(custom_action_param=json.dumps(loop_params),node_name='MirrorLoop')
            MirrorLoopAction(self.recognition).run(job.context,selected)
            try:
                return json.loads((job.directory/'agent-result.json').read_text(encoding='utf-8'))
            except (OSError,ValueError):
                return {}
        from maalimbus.screen import drive_menu_native
        drive_menu_native.LUX_WANTED['on']=True     # read Drive's Luxcavation caption
        try:
            def lux_rebind():
                return (runner.MaaObserver(AgentTasker(job.context),job.directory,
                            failure_provider=lambda:self.recognition.callback_failure),
                        runner.local_device(job.context.tasker.controller,tasker=AgentTasker(job.context),
                                            deadline=time.monotonic()+lux_run.SECONDS+240))
            job.result=lux_run.run(data_directory(ROOT),job.directory,job.observer,job.device,job.journal,job.task,build,
                               lux_battle,now=now,rebind=lux_rebind,restart=lux_restart,battles=battles)
        finally:
            drive_menu_native.LUX_WANTED['on']=False
        job.result['saved_team']=dict(slot=build.slot,keywords=sorted(build.keywords),deployment=list(build.deployment))
        return None

    def _run_daily(self, job):
        """The small dailies: season pass rewards, mail, Enkephalin into modules."""
        # The small dailies: season pass rewards, mail, Enkephalin into modules.
        from maalimbus.daily import daily_tasks
        # The clock covers one restart of the game and its title screen as well.
        job.device=runner.local_device(job.context.tasker.controller,tasker=AgentTasker(job.context),
                                   deadline=time.monotonic()+daily_tasks.SECONDS+240)
        def daily_rebind():
            return (runner.MaaObserver(AgentTasker(job.context),job.directory,
                        failure_provider=lambda:self.recognition.callback_failure),
                    runner.local_device(job.context.tasker.controller,tasker=AgentTasker(job.context),
                                        deadline=time.monotonic()+daily_tasks.SECONDS+240))
        def daily_restart():
            job.log.tell('restart')
            return restart_game(job.context,job.journal,job.task)
        job.result=daily_tasks.RUNNERS[job.task](data_directory(ROOT),job.directory,job.observer,job.device,job.journal,
                                         now=datetime.now(timezone.utc),restart=daily_restart,
                                         rebind=daily_rebind)
        if job.task=='stamina':
            # Whoever read the bar last decides when the stamina watch comes
            # back (stamina_watch.py); without a watch policy this changes nothing.
            try:
                from maalimbus.daily import stamina_watch
                moved=stamina_watch.after_reading(ROOT,data_directory(ROOT),job.result,datetime.now(timezone.utc),'stamina')
                if moved is not None:
                    job.result['watch']=moved
                    job.journal.record('stamina_watch_moved',schedule=moved,input_sent=False)
            except (OSError,ValueError,KeyError,TypeError,UnicodeError) as error:
                job.journal.record('stamina_watch_move_failed',error=str(error)[:160],input_sent=False)

    def _watch_stamina(self, job):
        """One visit of the stamina watch, which owns its whole visit."""
        from maalimbus.device import device_tasks
        # The second loop: one task that owns its whole visit (stamina_watch.py).
        from maalimbus.daily import daily_tasks, stamina_watch
        from maalimbus.device.adb_preflight import foreground_any
        from maalimbus.device.game_launch import open_game
        job.device=runner.local_device(job.context.tasker.controller,tasker=AgentTasker(job.context),
                                   deadline=time.monotonic()+daily_tasks.SECONDS+300)
        try:
            close_emulator=bool(job.context.get_node_data('StaminaWatchClose')['attach']['emulator'])
        except (KeyError,TypeError,AttributeError):
            close_emulator=False
        def watch_restart():
            return restart_game(job.context,job.journal,job.task)
        def watch_rebind():
            return (runner.MaaObserver(AgentTasker(job.context),job.directory,
                        failure_provider=lambda:self.recognition.callback_failure),
                    runner.local_device(job.context.tasker.controller,tasker=AgentTasker(job.context),
                                        deadline=time.monotonic()+daily_tasks.SECONDS+300))
        def watch_close_emulator():
            return device_tasks.close_emulator(job.context.tasker.controller,data_directory(ROOT),job.journal)
        job.result=stamina_watch.run(ROOT,data_directory(ROOT),job.directory,job.context.tasker.controller,job.observer,job.device,
                                 job.journal,now=datetime.now(timezone.utc),
                                 exchange=daily_tasks.assemble_modules,
                                 open_game=partial(open_game,stop=stop_requested),
                                 close_game=device_tasks.close_game,
                                 close_emulator=watch_close_emulator if close_emulator else None,
                                 restart=watch_restart,rebind=watch_rebind,foreground=foreground_any,
                                 home=stamina_watch.home_package)

    def _play_task(self, job):
        """Hand the task to the part of the program that knows it."""
        from maalimbus.device import device_tasks
        if job.task=='open_game':
            decided = self._open_game(job)
            if decided is not None:
                return decided
        elif job.task=='prepare_assets':
            self._prepare_pictures(job)
        elif job.task in device_tasks.TASKS:
            # These act on the device, not on a game page, so no page identity is asked for.
            job.result=device_tasks.run(job.task,job.context.tasker.controller,data_directory(ROOT),job.journal)
            job.result['task']=job.task
            job.journal.record('main_task_stopped',**{k:v for k,v in job.result.items() if k!='emulator'})
        else:
            preflight=InputPreflight(self.recognition)
            if not preflight.run(job.context,job.argv):
                return job.reject(preflight.refused or 'Actual controller identity failed')
            self.take_team_settings(job.context,job.journal)
            if job.task=='mirror':
                return self._run_mirror(job)
            job.observer=runner.MaaObserver(AgentTasker(job.context),job.directory,
                                failure_provider=lambda:self.recognition.callback_failure)
            if job.task=='rewards':
                return self._claim_rewards(job)
            if job.task=='read_team_order':
                return self._read_team_order(job)
            if job.task in ('experience','thread'):
                decided = self._run_luxcavation(job)
                if decided is not None:
                    return decided
            elif job.task in ('claim','mail','stamina'):
                self._run_daily(job)
            elif job.task=='stamina_watch':
                self._watch_stamina(job)
            else:
                record=runner.observe(job.observer,time.monotonic()+30)
                job.result=dict(passed=False,reason='task_page_policy_not_implemented',task=job.task,
                            observation=record,input_sent=False,verified_clear=False)
            job.journal.record('main_task_stopped',**job.result)
        return None

    def _run(self,context,argv):
        job = SimpleNamespace(context=context, argv=argv)
        params=json.loads(job.argv.custom_action_param or '{}')
        job.task=params['task']
        from maalimbus.settings.task_preferences import TASKS
        if job.task not in TASKS:raise ValueError('Unknown main task')
        job.directory=loop_directory(params)
        job.journal=Journal(job.directory)
        self.recognition.journal=job.journal
        _STOP['tasker']=getattr(job.context,'tasker',None)
        clear_callback_failure(self.recognition,job.journal)
        open_player_log(job.context,job.journal,job.task)
        job.log=player()
        failed=_TASK_LIST['failed']
        if failed and task_failure_policy(getattr(job.context,'get_node_data',lambda name:{}))=='stop':
            # The user's setting "after a task fails: stop": nothing later in this list
            # touches the game, so a failed run is left on screen as it stopped.
            job.result=dict(passed=False,reason='an_earlier_task_in_the_list_failed',task=job.task,
                        failed_task=failed,input_sent=False,clicks_sent=0,verified_clear=False)
            # Where the setting is gets said once for a list, not once per skipped task.
            job.log.say(skipped(job.task,failed,job.log.language,hint=not _TASK_LIST.get('hinted')))
            _TASK_LIST['hinted']=True
            job.journal.record('main_task_stopped',**job.result)
            write_loop_result(job.directory,job.result,announce=False)
            write_run_log(job.directory,job.result)
            return False
        def reject(reason, error=None, stop_detail=None):
            result=dict(passed=False,reason=reason,task=job.task,input_sent=False,clicks_sent=0,verified_clear=False)
            if error is not None:result['error']=str(error)
            if stop_detail is not None:result['stop_detail']=stop_detail
            if reason in ('mirror_settings_rejected','lux_saved_team_not_found'):
                result['user_message']=event_log.explain(reason)
            job.journal.record('main_task_stopped',**result)
            write_loop_result(job.directory,result)
            write_run_log(job.directory,result)
            return False
        job.reject = reject
        def broken(error_type,error):
            # How many inputs went out before the error is not known here, so none is claimed.
            reason='task_stopped_by_an_error'
            result=dict(passed=False,reason=reason,task=job.task,error_type=error_type,
                        error=(str(error).splitlines() or [''])[0][:300],input_sent=None,verified_clear=False,
                        user_message=event_log.explain(reason))
            job.journal.record('main_task_stopped',**result)
            write_loop_result(job.directory,result)
            write_run_log(job.directory,result)
            return False
        job.broken = broken
        try:
            lease=ControllerLease.acquire(ROOT/'build/controller.lock')
        except OSError as error:
            return job.reject('another_controller_owns_game',error)
        try:
            decided = self._play_task(job)
            if decided is not None:
                return decided
            write_loop_result(job.directory,job.result)
            return bool(job.result.get('passed'))
        except Exception as error:
            # Whatever the branches above did not expect is this task's ending, written like
            # any other; the later tasks then follow the user's "after a task fails" setting.
            job.journal.record('callback_failed',callback=type(self).__name__,node=getattr(job.argv,'node_name',''),
                           error_type=type(error).__name__,error=str(error),traceback=traceback.format_exc(),
                           verified_clear=False)
            return job.broken(type(error).__name__,error)
        finally:
            try:
                finish_task(job.directory,job.task)
            finally:
                lease.close()
