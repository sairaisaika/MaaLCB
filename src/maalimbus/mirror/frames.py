"""The pictures of a run: where they are stored, and which one is the newest."""
from __future__ import annotations

import cv2
import hashlib
import json
import numpy as np
import os
import threading
from pathlib import Path

from ..evidence.documents import write_document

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
        rows = []
        wanted = [json.dumps(kind, ensure_ascii=False).encode() for kind in self.rows]
        for line in added.split(b'\n'):
            if any(kind in line for kind in wanted):
                record = json.loads(line)
                if record.get('event') in self.rows:
                    rows.append(record)
        # Only a part that could be read counts as read: a broken line is met again.
        for record in rows:
            self.rows[record['event']].append(record)
        self.offset += len(added)
        self.mark = (self.mark + added)[-self.MARK:]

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
                        # Another thread's row may lie behind this one already: then the file
                        # still counts as changed, and the next question reads the rest.
                        now = self._stamp()
                        if now is not None and now[0] == self.offset:
                            self.seen = now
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


def _newest_first(directory, *endings):
    """The numbered frame files of a folder, the highest number first.

    By number, not by name: `frame-9999` sorts behind `frame-10000`, so a long task went on
    reading an old picture. One plain listing: a run's folder holds thousands of files.
    """
    found = []
    if not os.path.isdir(directory):
        return []
    for name in os.listdir(directory):
        stem, ending = os.path.splitext(name)
        if ending in endings and stem.startswith('frame-') and stem[6:].isdigit():
            found.append((int(stem[6:]), name))
    return [Path(directory) / name for _, name in sorted(found, reverse=True)]


def latest_frame(directory):
    """The newest readable frame image and its name, or ``(None, None)``."""
    from ..evidence.native_image_archive import read_png
    for path in dict.fromkeys(p.with_suffix('.png') for p in _newest_first(directory, '.png', '.json')):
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
    for path in _newest_first(directory, '.json'):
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
    for path in _newest_first(directory, '.json'):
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
    for path in _newest_first(directory, '.json'):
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
