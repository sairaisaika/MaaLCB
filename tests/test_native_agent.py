"""Native scratch lifetime and the one-field MXU compatibility repair."""
import os
from pathlib import Path
import tempfile

import pytest

from maalimbus.device.native_agent import native_temp,tcp_compatibility


@pytest.fixture
def short_root(tmp_path):
    return tmp_path


@pytest.mark.parametrize('folder', ['边狱公司自动化/MaaLCB-win-x64-v0.4.0', 'a'*60+'/'+'b'*60])
def test_an_ordinary_long_or_chinese_folder_starts(tmp_path, folder):
    app=tmp_path/folder;app.mkdir(parents=True)
    with native_temp(app) as scratch:
        assert scratch.is_relative_to(app) and len(str(scratch).encode('utf-8'))>80


def test_a_folder_that_cannot_be_written_uses_the_users_own(tmp_path,monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'local'))
    app=tmp_path/'app';app.mkdir();(app/'build').write_bytes(b'a file where the folder should be')
    with native_temp(app) as scratch:
        assert scratch.is_relative_to(tmp_path/'local/MaaLimbus/t')
    (tmp_path/'local/MaaLimbus').rename(tmp_path/'local/away');(tmp_path/'local/MaaLimbus').write_bytes(b'')
    before=os.environ.get('TEMP')
    with pytest.raises(OSError):
        with native_temp(app):pass
    assert os.environ.get('TEMP')==before


def test_private_temp_is_writable_unique_and_restores_environment(short_root,monkeypatch):
    monkeypatch.setenv('TEMP','old-temp');monkeypatch.delenv('TMP',raising=False)
    with native_temp(short_root) as first:
        assert first.is_dir() and os.environ['TEMP']==str(first)==os.environ['TMP']
        (first/'socket-placeholder').write_bytes(b'temporary')
    assert not first.exists()
    assert os.environ['TEMP']=='old-temp' and 'TMP' not in os.environ
    with native_temp(short_root) as second:
        assert first!=second


def test_exception_also_restores_environment_and_cleans_owned_directory(short_root):
    before={key:os.environ.get(key) for key in ('TEMP','TMP')}
    with pytest.raises(RuntimeError):
        with native_temp(short_root) as directory:
            raise RuntimeError('injected native startup failure')
    assert not directory.exists()
    assert before=={key:os.environ.get(key) for key in before}


def test_tcp_setting_keeps_all_other_user_values():
    original={'settings':{'tcpCompatMode':False,'autoRunOnLaunch':False},
              'instances':[{'tasks':['saved task']}],'globalOptionValues':{'team2':'saved'}}
    result=tcp_compatibility(original)
    assert result['settings']['tcpCompatMode'] is True
    assert original['settings']['tcpCompatMode'] is False
    result['settings']['tcpCompatMode']=False
    assert result==original


@pytest.mark.parametrize('value',[None,{}, {'settings':[]}])
def test_malformed_config_is_not_replaced_by_defaults(value):
    with pytest.raises(ValueError):tcp_compatibility(value)
