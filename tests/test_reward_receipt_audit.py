from copy import deepcopy
from pathlib import Path

import pytest

from maalimbus.reward.reward_receipt_audit import verify
from maalimbus.common.storage import read_json


def test_incomplete_input_chain_refuses_without_any_frame_read(tmp_path):
    with pytest.raises(ValueError,match='intent chain missing'):
        verify({'scope':'run'},tmp_path/'absent.json',{})


