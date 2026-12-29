"""UTF-8 text and file names whatever the PC's own code page is.

Apart from native_agent.py because the launcher imports that one: with OpenCV named there
the frozen launcher grew from 19 MB to 174 MB (measured 2026-12-20).
"""
import os
from pathlib import Path
import sys
import tempfile

UTF8_CODE_PAGE = 65001


def code_page():
    """The ANSI code page this process runs with: 936 on a Chinese PC, 65001 for UTF-8."""
    if os.name != 'nt':
        return UTF8_CODE_PAGE
    import ctypes
    return ctypes.windll.kernel32.GetACP()


def use_utf8(code_page=code_page):
    """Print UTF-8, and read and write pictures under any folder name.

    v0.3.0 worked only where the system code page is UTF-8, which it is on the PC it was
    built on. With 936 its own Chinese lines reached the client as broken text, and
    `cv2.imread` returned nothing from a folder with Chinese letters, because OpenCV opens
    files in the process code page (measured 2026-12-20 with the published agent). The
    program manifest asks for UTF-8; Windows 10 before 1903 ignores that, so there the two
    OpenCV calls go through Python's own file access.
    """
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    if code_page() == UTF8_CODE_PAGE:
        return
    import cv2
    cv2.imread, cv2.imwrite = read_picture, write_picture


def read_picture(path, flags=1):
    """`cv2.imread` through Python's file access; None for a missing or broken file."""
    import cv2
    import numpy as np
    try:
        data = np.fromfile(path, np.uint8)
    except OSError:
        return None
    return cv2.imdecode(data, flags) if data.size else None


def write_picture(path, image, params=()):
    """`cv2.imwrite` through Python's file access; False when the file cannot be written."""
    import cv2
    ok, data = cv2.imencode(Path(path).suffix, image, list(params))
    if not ok:
        return False
    try:
        data.tofile(path)
    except OSError:
        return False
    return True


def text_self_test():
    """Raise unless this program prints UTF-8 and keeps a picture in a Chinese folder."""
    import cv2
    import numpy as np
    encoding = (getattr(sys.stdout, 'encoding', None) or 'utf-8').lower().replace('-', '')
    if encoding != 'utf8':
        raise RuntimeError('The program prints %s instead of UTF-8' % sys.stdout.encoding)
    probe = np.arange(48, dtype=np.uint8).reshape(4, 4, 3)
    with tempfile.TemporaryDirectory(prefix='边狱-', ignore_cleanup_errors=True) as directory:
        target = str(Path(directory)/'图.png')
        if not cv2.imwrite(target, probe) or not np.array_equal(cv2.imread(target), probe):
            raise RuntimeError('Pictures under a folder name with Chinese letters are not readable')
    return dict(code_page=code_page(), output='utf-8', chinese_folder=True)
