"""The programs print UTF-8 and read pictures from a Chinese folder on any PC."""
import io

import pytest

from maalimbus.device import code_page


def other_code_page(monkeypatch):
    """A PC whose programs run with code page 936: OpenCV finds nothing in a Chinese folder.

    Called inside the test, because pytest puts its own stdout in place after the fixtures.
    """
    import cv2
    import sys
    raw=io.BytesIO()
    monkeypatch.setattr(sys,'stdout',io.TextIOWrapper(raw,encoding='cp936',errors='strict'))
    monkeypatch.setattr(sys,'stderr',None)
    monkeypatch.setattr(cv2,'imread',lambda *a,**kw:None)
    monkeypatch.setattr(cv2,'imwrite',lambda *a,**kw:False)
    return raw


def test_player_lines_are_utf8_whatever_the_code_page(monkeypatch):
    import sys
    raw=other_code_page(monkeypatch)
    code_page.use_utf8(code_page=lambda:936)
    print('任务完成 — 완료',flush=True)
    assert raw.getvalue().decode('utf-8').strip()=='任务完成 — 완료'
    assert sys.stdout.encoding=='utf-8'


def test_pictures_are_read_and_written_where_opencv_cannot(monkeypatch,tmp_path):
    import cv2
    import numpy as np
    other_code_page(monkeypatch)
    code_page.use_utf8(code_page=lambda:936)
    target=tmp_path/'边狱公司';target.mkdir()
    picture=np.arange(48,dtype=np.uint8).reshape(4,4,3)
    assert cv2.imwrite(str(target/'图.png'),picture)
    assert np.array_equal(cv2.imread(str(target/'图.png')),picture)
    assert cv2.imread(str(target/'图.png'),cv2.IMREAD_GRAYSCALE).shape==(4,4)
    # As OpenCV answers: no exception for what is missing, empty or not writable.
    (target/'empty.png').write_bytes(b'')
    assert cv2.imread(str(target/'absent.png')) is None
    assert cv2.imread(str(target/'empty.png')) is None
    assert cv2.imwrite(str(target/'no-folder/图.png'),picture) is False


def test_a_utf8_program_keeps_opencv_itself(monkeypatch):
    import cv2
    monkeypatch.setattr(cv2,'imread',cv2.imread);monkeypatch.setattr(cv2,'imwrite',cv2.imwrite)
    before=cv2.imread
    code_page.use_utf8(code_page=lambda:65001)
    assert cv2.imread is before


def test_the_self_test_fails_where_chinese_folders_are_not_readable(monkeypatch):
    other_code_page(monkeypatch)
    with pytest.raises(RuntimeError,match='instead of UTF-8'):code_page.text_self_test()
    code_page.use_utf8(code_page=lambda:936)
    assert code_page.text_self_test()['chinese_folder'] is True
    import cv2
    cv2.imread=lambda *a,**kw:None
    with pytest.raises(RuntimeError,match='Chinese letters'):code_page.text_self_test()
