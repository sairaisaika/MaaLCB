import json
from pathlib import Path
import cv2
import pytest
from maalimbus.gifts.floor_gifts import observe,rank
from maalimbus.gifts.floor_gift_transaction import FloorGiftTransaction
from maalimbus.gifts.gift_vision import GiftCatalog
from maalimbus.common.policies import Team
from maalimbus.screen.vision import Text

ROOT=Path(__file__).resolve().parents[1]


def test_installed_floor_four_free_gift_successor_at_native_capture_width():
    import numpy as np
    from maalimbus.evidence.native_evidence import frame_reference
    from maalimbus.evidence.native_image_archive import read_png

    path = ROOT / 'evidence/runtime/packaged-mirror-20261120-022456/frame-0010.json'
    if not path.is_file():
        pytest.skip('retained Team2 reward successor not present')
    _, data = frame_reference(path)
    image = cv2.imdecode(np.frombuffer(read_png(path.with_suffix('.png')), dtype=np.uint8),
                         cv2.IMREAD_COLOR)
    records = [Text(row['text'], tuple(row['box']), row['score']) for row in data['ocr']]
    offers, count = observe(records, data['size'], GiftCatalog(ROOT / 'assets/resource/base'),
                            image=image)
    assert count == dict(chosen=0, required=1)
    assert [offer.title for offer in offers] == ['Melted Eyeball', 'Downpour', 'Lightning Rod']


