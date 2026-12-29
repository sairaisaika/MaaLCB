"""Local fixed glyph geometry + title OCR, independent of theme artwork.

Pinned LALC get_save_theme_packs supplies the 170x330 card offsets and title
band. Its theme-selection weights are retained as reference data, not silently
applied. We do not choose an unidentified NEW pack or refresh without a cost
policy. Maa Pipeline owns the drag; this module never calls an input API.
"""
from dataclasses import dataclass
import difflib
import functools
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

from ..gifts.gift_vision import normalized
from ..release.local_assets import missing, png_size
from ..screen.vision import find
import re


def selection_header(records,size):
    """Caption/refresh gate for a narrow read, not full page identity."""
    headers=find(records,r'^SELECT\s*FLOOR\s*[1-5]\s*THEME\s*PACK$',(.38,.13,.63,.20),size,.9)
    refresh=find(records,r'^Refresh$',(.79,0,.91,.10),size,.9)
    if len(headers)!=1 or len(refresh)!=1:return None
    return int(re.search(r'FLOOR\s*([1-5])',headers[0].text,re.I)[1])


def selection_floor(records,size):
    """Page identity only, independent of tilted covers and mode glyphs.

    Does not prove Hard/Normal and grants no drag or difficulty switch.
    """
    floor=selection_header(records,size)
    search=find(records,r'^Pack\s*Search$',(.10,0,.21,.10),size,.9)
    return floor if floor is not None and len(search)==1 else None


@dataclass(frozen=True)
class PackCandidate:
    name: str | None
    box: tuple[int,int,int,int]
    new: bool = False


def _shared_prefix_words(left, right):
    """How many leading words two normalised names share, allowing one OCR letter.

    `vield` against `yield` is the V/Y confusion the game's own catalog shipped with, and
    an exact word comparison would call those two names different packs.
    """
    count = 0
    for a, b in zip(left.split(), right.split()):
        if a == b or difflib.SequenceMatcher(None, a, b).ratio() >= .8:
            count += 1
            continue
        break
    return count


def _own_captures(root):
    """``{path: [width, height]}`` of the pictures the asset manifest calls own captures."""
    manifest=Path(root)/'local-assets.json'
    if not manifest.is_file():return {}
    rows=json.loads(manifest.read_text(encoding='utf-8')).get('files') or []
    return {row['path']:row['size'] for row in rows if row.get('origin')=='own-capture'}


@functools.lru_cache(maxsize=4)
def _merged_names(names, aliases):
    """One pack, one entry: the catalog must not keep two OCR spellings of a theme.

    The shipped catalog holds both `Vield My Flesh to Claim Their Bones BokGak` and
    `Yield My Flesh to Claim Their Bones` -- the same pack read twice, once with the
    V/Y confusion.  Two entries mean the selection page can name one and the map header
    the other, and the transaction calls that a mismatch (live
    `packaged-mirror-20261024-132342`: `Selected theme successor map floor/name is not
    proven`, 292 s of a 420 s budget).  A later spelling that is close enough to an
    earlier one is an alias, not a theme.

    Remembered: it compares every name with every other, 0.4 s, and a page read makes a
    catalogue. It depends on the names alone, never on a picture cut during a run.
    """
    aliases=dict(aliases)
    canonical={}
    merged=[]
    for name in names:
        target=normalized(name)
        close=None
        for kept in canonical:
            ratio=difflib.SequenceMatcher(None,target,normalized(kept)).ratio()
            if ratio>=.93 or (ratio>=.85 and _shared_prefix_words(target,normalized(kept))>=4):
                # `.93` alone misses the live pair: `vield my flesh to claim their bones
                # bokgak` against `yield my flesh to claim their bones` scores .90, and
                # four shared leading words say they are the same pack read twice.
                close=kept
                break
        if close is None and name in aliases:
            close = aliases[name]
            canonical[name] = close
            merged.append({'name': name, 'alias_of': close, 'declared': True})
            continue
        if close is None:
            canonical[name]=name
        else:
            canonical[name]=close
            merged.append({'name':name,'alias_of':close})
    return canonical, merged


class ThemeCatalog:
    def __init__(self,root,filename='theme-catalog.json'):
        self.root=Path(root).resolve()
        data=json.loads((self.root/filename).read_text(encoding='utf-8'))
        if data.get('version')!=1 or (data.get('reference_width'),data.get('reference_height'))!=(1280,720):
            raise ValueError('Unsupported theme catalog')
        self.names=tuple(entry['name'] for entry in data['names'])
        if len(set(self.names))!=len(self.names):
            raise ValueError('Duplicate theme name')
        self.aliases = dict(data.get('aliases') or {})
        # `aliases` is a declared fact with its evidence, not a guess: the shipped catalog
        # held both spellings of one pack (V/Y), and the selection page named one while the
        # map header named the other (live `packaged-mirror-20261024-132342`: the theme
        # successor was called unproven and the run stopped at 292 s of a 420 s budget).
        for wrong, right in self.aliases.items():
            if wrong not in self.names or right not in self.names:
                raise ValueError('Theme alias names a theme the catalog does not list')
        self._merge_near_duplicates()
        self.glyphs={}
        own=_own_captures(self.root)
        for key,entry in data['glyphs'].items():
            path=(self.root/entry['path']).resolve()
            if entry['path'] in own and path.is_relative_to(self.root):
                # Cut from the player's own screen (own_capture.py): the bytes differ from
                # machine to machine, so the recorded hash can only ever fit the screenshot
                # it was first cut from. Until 2026-12-03 it was demanded all the same, and
                # nobody else's cut could have loaded this catalogue. The size is what is
                # checked; without the file the page is read by its other glyphs.
                if not path.is_file():continue
                if png_size(path.read_bytes())!=own[entry['path']]:
                    raise ValueError('Theme glyph %s has the wrong size'%entry['path'])
                glyph=cv2.imread(str(path),cv2.IMREAD_GRAYSCALE)
                if glyph is None: raise ValueError('Invalid theme glyph')
                self.glyphs[key]=glyph
                continue
            if path.is_relative_to(self.root) and not path.is_file():
                # Game artwork is not in the repository; say so instead of a bare OSError.
                raise missing(entry['path'])
            if not path.is_relative_to(self.root) or hashlib.sha256(path.read_bytes()).hexdigest()!=entry['sha256']:
                raise ValueError('Theme glyph provenance/integrity mismatch')
            glyph=cv2.imread(str(path),cv2.IMREAD_GRAYSCALE)
            if glyph is None: raise ValueError('Invalid theme glyph')
            self.glyphs[key]=glyph

    def _merge_near_duplicates(self):
        canonical, merged = _merged_names(self.names, tuple(self.aliases.items()))
        self.alias, self.merged = dict(canonical), [dict(row) for row in merged]

    def _prefix_identity(self,target):
        """A header the page truncated still names its pack (its text is a prefix)."""
        if len(target)<12:
            return None
        hits=[name for name in self.alias
              if normalized(name).startswith(target) or target.startswith(normalized(name))]
        resolved={self._canonical(name) for name in hits}
        return resolved.pop() if len(resolved)==1 else None

    def _canonical(self,name):
        return getattr(self,'alias',{}).get(name,name)

    def identity(self,text):
        target=normalized(text)
        ranks=sorted([(difflib.SequenceMatcher(None,target,normalized(n)).ratio(),n)
                      for n in self.names],reverse=True)
        if ranks and ranks[0][0]>=.93 and not (len(ranks)>1 and ranks[0][0]-ranks[1][0]<.04):
            return self._canonical(ranks[0][1])
        # A header that shows only the beginning of a long title is not a different pack:
        # the page prints what fits, and the identity is the unique entry it starts.
        return self._prefix_identity(target)

    def matches(self,image,key,roi):
        h,w=image.shape[:2]
        if w<1920:
            # Calibrated glyphs were accepted on the 1920 capture. Keep that
            # analysis grid for small captures, then return native frame boxes.
            scale=1920/w
            reference=cv2.resize(image,(1920,round(h*scale)),interpolation=cv2.INTER_CUBIC)
            return [tuple(round(v/scale) for v in box) for box in self.matches(reference,key,roi)]
        x0,y0,x1,y1=[round(v*s) for v,s in zip(roi,(w,h,w,h))]
        crop=cv2.cvtColor(image[y0:y1,x0:x1],cv2.COLOR_BGR2GRAY)
        found=[]
        for factor in (.97,1.,1.03):
            scale=w/1280*factor
            glyph=cv2.resize(self.glyphs[key],None,fx=scale,fy=scale)
            gh,gw=glyph.shape
            if gh>crop.shape[0] or gw>crop.shape[1]: continue
            scores=cv2.matchTemplate(crop,glyph,cv2.TM_CCOEFF_NORMED)
            # At most six candidates; adjacent template peaks must not become cards.
            for _ in range(6):
                _,score,_,pos=cv2.minMaxLoc(scores)
                if not np.isfinite(score) or score<.92: break
                x,y=pos
                found.append((float(score),(x+x0,y+y0,gw,gh)))
                scores[max(0,y-gh):y+gh,max(0,x-gw):x+gw]=-1
        unique=[]
        for score,box in sorted(found,reverse=True):
            cx,cy=box[0]+box[2]/2,box[1]+box[3]/2
            if all(abs(cx-(b[0]+b[2]/2))>20*w/1280 or abs(cy-(b[1]+b[3]/2))>20*w/1280 for b in unique):
                unique.append(box)
        return sorted(unique)


def theme_page(image,catalog,records=(),locale=None):
    size=(image.shape[1],image.shape[0])
    # Header + two independent controls prove this page. Strict literal mode OCR
    # is sufficient without a seasonal pack-detail glyph, but conflicts refuse.
    if selection_floor(records,size) is not None:
        hard_text=find(records,r'^HARD$',(.61,0,.83,.13),size,.9)
        normal_text=find(records,r'^NORMAL$',(.61,0,.83,.13),size,.9)
        if len(hard_text)+len(normal_text)>1:return None
        if len(hard_text)+len(normal_text)==1:
            other='normal_mode' if hard_text else 'hard_mode'
            if catalog.matches(image,other,(.61,0,.83,.13)):return None
            return 'hard' if hard_text else 'normal'
    details=catalog.matches(image,'theme_pack_detail',(.06,.14,.96,.36))
    hard=catalog.matches(image,'hard_mode',(.61,0,.83,.13))
    normal=catalog.matches(image,'normal_mode',(.61,0,.83,.13))
    search=catalog.matches(image,'pack_search',(.76,0,.93,.13))
    text_controls=(locale is not None
        and len(find(records,locale.get('theme_floor_select',r'(?!)'),(.38,.13,.63,.20),(image.shape[1],image.shape[0]),.85))==1
        and len(find(records,locale.get('theme_refresh',r'(?!)'),(.79,0,.91,.10),(image.shape[1],image.shape[0]),.85))==1)
    if not 1<=len(details)<=6 or (len(search)!=1 and not text_controls):
        return None
    size=(image.shape[1],image.shape[0])
    hard_text=find(records,r'^HARD[\s/]*$',(.61,0,.83,.13),size,.9)
    normal_text=find(records,r'^[\s/]*NORMAL$',(.61,0,.83,.13),size,.9)
    if len(hard_text)+len(normal_text)>1:return None
    text_mode=('hard' if hard_text else 'normal') if len(hard_text)+len(normal_text)==1 else None
    if len(hard)+len(normal)==1:
        glyph_mode='hard' if hard else 'normal'
        return glyph_mode if text_mode in (None,glyph_mode) else None
    if not hard and not normal and text_controls:return text_mode
    return None


def pack_candidates(image,records,catalog):
    h,w=image.shape[:2]; scale=w/1280
    details=catalog.matches(image,'theme_pack_detail',(.06,.14,.96,.36))
    if not details and 'theme_card_clip' in catalog.glyphs and selection_floor(records,(w,h)) is not None:
        clips=catalog.matches(image,'theme_card_clip',(.16,.21,.83,.30))
        if not 1<=len(clips)<=6:return []
        if max(y for x,y,bw,bh in clips)-min(y for x,y,bw,bh in clips)>8*scale:return []
        # This fixed hanging clip exposes the center of each settled card. Map
        # it to the card-local rectangle; titles still establish pack identity.
        cards=[]
        for x,y,bw,bh in clips:
            cx=x+bw/2
            box=(round(cx-90*scale),round(y+10*scale),round(180*scale),round(340*scale))
            if any(max(box[0],b[0])<min(box[0]+box[2],b[0]+b[2]) for b in cards):return []
            cards.append(box)
        return _named_cards(image,records,catalog,cards)
    new=catalog.matches(image,'mirror_theme_pack_new',(.06,.13,.96,.36))
    cards=[]
    for gx,gy,gw,gh in details:
        cx,cy=gx+gw/2,gy+gh/2
        box=(round(cx-135*scale),round(cy-35*scale),round(170*scale),round(330*scale))
        x,y,bw,bh=box
        if x<0 or y<0 or x+bw>w or y+bh>h:
            return []
        if any(max(x,b[0])<min(x+bw,b[0]+b[2]) for b in cards):
            return []
        cards.append(box)
    return _named_cards(image,records,catalog,cards,new)


#: The cards' title band, read again enlarged (read_titles): shares of the frame.
TITLE_BAND = (.15, .58, .85, .68)
TITLE_PATTERN = r'[A-Za-z]{2,}'


def read_titles(run_recognition, image):
    """`(tokens, proof)`: the cards' titles read again, enlarged four times.

    The full-frame read misses titles printed small or over artwork (live
    pi-20261129-214443 frame-0208, floor 4: "Miracle in District 20 BokGak" was not read
    at all and "Mountain of Corpses, Sea of Blood" came back as "Mountain of" / "Sea" /
    "Blooc" / "Cori", so two of four cards had no name and were never offered; the
    burn pack with LV +3 was among them). Enlarged, both read whole. The slices overlap
    by half, so a title narrower than half a slice is whole in one of them; the pieces a
    slice edge cut are dropped by _distinct.
    """
    from ..screen.drive_menu_native import magnified
    h, w = image.shape[:2]
    left, top, right, bottom = TITLE_BAND
    wide = w // 4 - 8
    found, proof = [], []
    x = int(w * left)
    while x < int(w * right):
        roi = (x, int(h * top), min(wide, int(w * right) - x), int(h * (bottom - top)))
        hits = magnified(run_recognition, image, roi, TITLE_PATTERN, .8, TITLE_BAND)
        found.extend(token for token, _row in hits)
        proof.append(dict(roi=list(roi), results=[row for _token, row in hits]))
        if x + wide >= int(w * right):
            break
        x += wide // 2
    return found, proof


def _distinct(texts):
    """One reading per place: of two that overlap, the longer text stays.

    The full-frame read and the enlarged title read (read_titles) both cover the title
    band, and the enlarged slices overlap each other; joined as they are, one title
    would be read twice or in pieces. A reading whose box lies mostly (60%) inside a
    longer one's is the same words, or a piece of them.
    """
    def inside(a, b):
        ix = max(0, min(a.box[0]+a.box[2], b.box[0]+b.box[2]) - max(a.box[0], b.box[0]))
        iy = max(0, min(a.box[1]+a.box[3], b.box[1]+b.box[3]) - max(a.box[1], b.box[1]))
        return ix * iy >= .6 * max(1, a.box[2] * a.box[3])
    order = sorted(texts, key=lambda t: (-len(t.text.strip()), -t.score, t.box))
    kept = []
    for text in order:
        if not any(inside(text, other) for other in kept):
            kept.append(text)
    return kept


def _named_cards(image,records,catalog,cards,new=()):
    h,w=image.shape[:2];scale=w/1280
    candidates=[]
    for x,y,bw,bh in cards:
        # Maa's detector expands short labels by a few pixels. Permit that padding
        # while retaining a card-local center and refusing adjacent/spilled names.
        padding=8*scale
        texts=_distinct([t for t in records if t.score>=.8 and x-padding<=t.box[0] and t.box[0]+t.box[2]<=x+bw+padding
               and x<=t.box[0]+t.box[2]/2<=x+bw
               and y+235*scale<=t.box[1]+t.box[3]/2<=y+300*scale])
        texts.sort(key=lambda t:t.box[1]+t.box[3]/2)
        lines=[]
        for text in texts:
            cy=text.box[1]+text.box[3]/2
            if lines and abs(cy-lines[-1][0])<=12*scale:
                lines[-1][1].append(text)
            else:lines.append((cy,[text]))
        # Some packs print a decorative heading above their catalog title (floor 5
        # of pi-20261122-033932: "Masquerade" over "Line 4 - Section #4"). The whole
        # band is tried first; only when it names nothing are leading lines dropped
        # one at a time, so a title the catalog already read whole keeps its reading.
        name=None
        for start in range(len(lines)):
            texts=[t for cy,line in lines[start:] for t in sorted(line,key=lambda t:t.box[0])]
            name=catalog.identity(' '.join(t.text for t in texts))
            if name:break
        is_new=any(x<=nx+nw/2<=x+bw and y<=ny+nh/2<=y+70*scale for nx,ny,nw,nh in new)
        candidates.append(PackCandidate(name,(x,y,bw,bh),is_new))
    # Duplicate titles are not sufficient evidence of distinct selectable identities.
    known=[c.name for c in candidates if c.name]
    if len(set(known))!=len(known):return []
    return candidates


def recommend_pack(candidates,team,facts=None,*,levels=None,recipes=None,owned=(),unrecorded_bonus=0):
    """The pack to take and the ranking behind it (pack_strategy.score).

    Without `facts` every pack scores its player weight (default 10) and the leftmost
    card wins a tie, as before 2026-11-29. `levels` maps a pack name to the "LV +N" its
    card printed. A card with the NEW mark (a pack the codex has not recorded) is left
    out, unless `unrecorded_bonus` is set: with the Interstellar Travel grace such a
    pack raises every identity by 3 levels, up to 9 (Huiji, 西西弗之镜), and then it
    is offered with that bonus (the player agreed, 2026-11-29).
    """
    from .pack_strategy import score
    weights=dict(team.pack_weights)
    ranked=[]
    for c in candidates:
        level=(levels or {}).get(c.name,0)
        # A NEW card is offered when its levels are printed (LV +N) or Interstellar
        # Travel pays for it; otherwise it stays out, as before.
        if c.name is None or (c.new and not unrecorded_bonus and not level) or weights.get(c.name,10)<=0:
            continue
        points,parts=score(c.name,team,facts,level=(levels or {}).get(c.name,0),recipes=recipes,owned=owned)
        if c.new:
            parts['unrecorded']=unrecorded_bonus
            points=round(points+unrecorded_bonus,2)
        ranked.append(dict(name=c.name,weight=points,box=c.box,components=parts,new=bool(c.new),
                           reason='team_weight' if c.name in weights else
                                  ('pack_strategy' if 'facts' in parts else 'neutral_default')))
    ranked.sort(key=lambda r:(-r['weight'],r['box'][0]))
    return ranked[0] if ranked else None,ranked
