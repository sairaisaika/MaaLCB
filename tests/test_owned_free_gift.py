import json
from pathlib import Path
import cv2
import pytest
from maalimbus.gifts.floor_gifts import observe
from maalimbus.gifts.floor_gift_transaction import FloorGiftTransaction
from maalimbus.gifts.gift_vision import GiftCatalog
from maalimbus.screen.vision import Text
from maalimbus.mirror.window import plan_step


def test_planner_narrow_refusal_exception():
    box=[1348,851,152,34]
    plan=plan_step('GIFT_PICK',controls={'gift_pick.refuse_button':box},
        gift=dict(refuse_owned=True,refuse_target=box))
    assert plan['action']=='click' and plan['target']==box

