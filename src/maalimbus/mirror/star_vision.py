"""Star grid uses frame edges/ordinals, never seasonal artwork or buff prose.

Lix 431b432 mirror_choose_star orders the grid left-to-right, top-to-bottom,
0..9; '+' and '++' are separate lower controls. Current 1920x1080 Maa frame
supplies normalized frame rectangles. Changed geometry fails closed.

The 2026-10 redesign keeps that 5x2 ordinal grid but redraws it: the borders are
thinner (measured 0.09-0.11 left and 0.02-0.04 right on live frame evidence
runtime/packaged-mirror-20261015-070250/frame-0010, inside cards the old .15/.07
floors refused) and the controls read with single-character slips ('Select All
Graces' -> 'Select Al Graoes' 0.92). Both are read the same way: try the proved
geometry and the exact locale pattern first, then look near it, and fail closed
when ten bordered cards or the page's three controls are not there.
"""
import cv2
from ..screen.vision import find, find_read
from ..device.capture_geometry import analysis_image,frame_coordinates

# The controls beneath the grid: locale key, printed phrase, band, score floor.
# Bands cover the control column the client actually draws: on a live 1920x1080 frame
# the three buttons sit at x 0.79..0.91 (`evidence/runtime/packaged-mirror-20261022-072802/
# frame-0020.png`), and the previous x floor of 0.88 clipped their left half, so `Enter`
# came back as a fragment box at [1740,986,102,42] and the run clicked empty board --
# a silent failure, because the reader had "found" the phrase.
CONTROLS=(('star_select_all','Select All Graces',(.78,.64,.96,.74),.8),
    ('star_enhance_all','Enhance All',(.78,.72,.96,.79),.8),
    ('enter','Enter',(.78,.86,.96,.95),.85))

# Nominal 1920x1080 geometry the ordinal mapping was proved on.
X,Y,W,H,STEP,ROW=207,226,278,340,298,356
#: Card top, left and right border strips on the nominal box.
BORDER=(.15,.07,.15)
#: A boundary is looked for within this many pixels, at this measured floor.
SEARCH,FLOOR=24,.04


def page(records,size,locale):
    """The star page: its own three controls, exact locale pattern first."""
    for key,phrase,roi,threshold in CONTROLS:
        exact=find(records,locale[key],roi,size,threshold)
        if len(exact)==1:continue
        if exact or not find_read(records,phrase,roi,size,threshold):return False
    return True


def _density(strip):
    return float((strip>0).mean()) if strip.size else 0.0


def _nominal(edge,i):
    x,y=X+STEP*(i%5),Y+ROW*(i//5)
    return x,y,(edge[y:y+8,x:x+W],edge[y:y+H,x:x+8],edge[y:y+H,x+W-8:x+W])


def _look(strip):
    """The offset within +/-SEARCH whose strip carries the strongest border."""
    best,at=FLOOR,None
    for d in range(-SEARCH,SEARCH+1):
        density=_density(strip(d))
        if density>=best:best,at=density,d
    return at


def grid(image):
    """Ten card boxes: the proved geometry, else the bordered cards near it."""
    measured=reference_image(image)
    if measured is None:return None
    size=(image.shape[1],image.shape[0])
    edge=cv2.Canny(cv2.cvtColor(measured,cv2.COLOR_BGR2GRAY),50,150)
    proved=[]
    for i in range(10):
        x,y,strips=_nominal(edge,i)
        if all(_density(s)>=f for s,f in zip(strips,BORDER)):proved.append((x,y,W,H))
    if len(proved)==10:return [frame_coordinates(box,size) for box in proved]
    boxes=[]
    for i in range(10):
        x,y=X+STEP*(i%5),Y+ROW*(i//5)
        left=_look(lambda d:edge[y:y+H,x+d:x+d+8])
        right=_look(lambda d:edge[y:y+H,x+W-8+d:x+W+d])
        top=_look(lambda d:edge[y+d:y+d+8,x:x+W])
        if left is None or right is None or top is None:return None
        boxes.append((x+left,y+top,W,H))
    return [frame_coordinates(box,size) for box in boxes]


def reference_image(image):
    """Compatibility entry for the shared, explicitly interpolated analysis view."""
    return analysis_image(image)


def cost_roi(box):
    """The card's cost badge, in the box both clients draw it in.

    The badge moved with the 2026-10 redesign: it used to sit right-aligned (the
    readings the old box was proved on are offsets 202..274, evidence
    runtime/window-20261012-015054/frame-0005.json reading card 4's 20 at [1336,229]
    and again at [1306,230]) and now hangs left of that (live frame
    packaged-mirror-20261015-070250/frame-0010 reads card 1 at [394,236,56,32],
    digits from offset 205). The box spans both, and the starlight glyph that shares
    the new badge's OCR box stays just left of it.
    """
    x,y,w,h=box
    sx,sy=w/W,h/H
    return (x+round(205*sx),y+round(3*sy),round(72*sx),round(32*sy))


#: Where a card's own ``+`` and ``++`` buttons sit, from the card box's corner, in the
#: 1920x1080 card frame. Measured on evidence/runtime/packaged-mirror-20261127-180801
#: frame-0001: card 2's cost at [714,236] puts its box at x 509, its ``+`` reads at
#: [572,510,16,20] and its ``++`` at [682,508,34,22]; the second row's sit at y 869.
LEVEL_OFFSET = {1: (71, 289), 2: (190, 289)}
LEVEL_SIZE = (56, 26)


def level_box(box, level):
    """The card's own ``+`` (level 1) or ``++`` (level 2) button."""
    x,y,w,h=box
    sx,sy=w/W,h/H
    dx,dy=LEVEL_OFFSET[level]
    width,height=round(LEVEL_SIZE[0]*sx),round(LEVEL_SIZE[1]*sy)
    return (x+round(dx*sx)-width//2,y+round(dy*sy)-height//2,width,height)


def target_box(box):
    x,y,w,h=box
    # Upper card body; never the +/++ controls near the bottom.
    sx,sy=w/W,h/H
    return (x+round(50*sx),y+round(55*sy),w-2*round(50*sx),round(55*sy))
