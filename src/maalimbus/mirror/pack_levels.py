"""The "LV +N" a theme pack card prints at its bottom-right: levels for our identities.

The player (2026-11-29): the badge sits at the card's bottom-right, is usually +3, and
raises the level of our identities (the Interstellar Travel grace's bonus for a pack the
codex has not recorded; Huiji 西西弗之镜: +3 per pack, up to +9). It is a bonus, not
an enemy level. The full-frame OCR misses it (live pi-20261129-035351 frame-0960: the
Masquerade card's "LV +3" was not read), so the bottom band of the cards is read again,
enlarged (drive_menu_native.magnified), and each "+N" is given to the card it sits on.
"""
import re

from ..screen.vision import Text

#: The band of the pack cards' bottom edge, as shares of the frame.
BAND = (.15, .62, .80, .78)
PATTERN = r'\+\s*[1-9]'
THRESHOLD = .6
#: The badge's "+N" is yellow (HSV, OpenCV's 0-180 hue).
YELLOW = ((18, 120, 150), (35, 255, 255))


def yellow_plate(image):
    """The frame with its yellow pixels black on white, the rest blank.

    The "+N" sits over the badge's own figure icon, and read on the frame itself it is
    missed even enlarged (live pi-20261129-214443 frame-0208: "Miracle in District 20"
    printed LV +3 and nothing was read). On the yellow plate the same slice reads "+3"
    at .999. The gift tiers below the cards are yellow too, but print no "+".
    """
    import cv2
    import numpy as np
    mask = cv2.inRange(cv2.cvtColor(image, cv2.COLOR_BGR2HSV), *YELLOW)
    plate = np.full_like(image, 255)
    plate[mask > 0] = 0
    return plate


def read(run_recognition, image):
    """`(tokens, proof)`: the enlarged band's "+N" readings as frame-coordinate Text."""
    from ..screen.drive_menu_native import magnified
    plate = yellow_plate(image)
    h, w = image.shape[:2]
    left, top, right, bottom = BAND
    found, proof = [], []
    # magnified() enlarges a crop four times onto a blank frame of the image's own size,
    # so a crop may be at most a quarter of the frame wide: read the band in slices.
    width = int(w * (right - left))
    step = max(1, w // 4 - 8)
    for x in range(int(w * left), int(w * left) + width, step):
        roi = (x, int(h * top), min(step, int(w * right) - x), int(h * (bottom - top)))
        if roi[2] <= 0:
            continue
        hits = magnified(run_recognition, plate, roi, PATTERN, THRESHOLD, BAND)
        found.extend(token for token, _row in hits)
        proof.append(dict(roi=list(roi), results=[row for _token, row in hits]))
    return found, proof


def assign(candidates, tokens):
    """{pack name: level} for the cards a "+N" sits on (its card's right half, near the bottom)."""
    levels = {}
    for token in tokens:
        match = re.search(r'\+\s*([1-9])', token.text)
        if not match:
            continue
        tx = token.box[0] + token.box[2] / 2
        ty = token.box[1] + token.box[3] / 2
        owners = [c for c in candidates if c.name and c.box[0] + c.box[2] * .4 <= tx <= c.box[0] + c.box[2] + 40
                  and c.box[1] + c.box[3] * .6 <= ty <= c.box[1] + c.box[3] + 60]
        if len(owners) == 1:
            levels[owners[0].name] = max(levels.get(owners[0].name, 0), int(match.group(1)))
    return levels
