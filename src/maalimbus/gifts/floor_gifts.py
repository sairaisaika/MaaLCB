"""Bind each observed gift to its own Mounting Trials; no positional default.

English trial grammar is deliberately finite. Unknown effects stay unpriced;
an explicitly identified card can use a separate uncertainty-cost exploration
policy, without turning that choice into a validated effect interpretation.
"""
from types import SimpleNamespace
from dataclasses import dataclass, asdict
import re

from .gift_vision import normalized
from ..reward.reward_vision import gift_cards, counter_state, GIFT_COUNTER_BAND, button_mean
from ..screen.vision import Text, find


#: Penalty per enemy level a trial adds; see Trial.penalty.
LEVEL_WEIGHT = 300
#: A trial of only enemy Max HP goes first (the player's rule, 2026-11-29).
HP_ONLY_BONUS = 10000


@dataclass(frozen=True)
class Trial:
    level: int
    kind: str
    amount: int
    components: tuple = ()

    @property
    def penalty(self):
        # Survival-first heuristic: offense can change clashes; defense/HP mainly
        # lengthen fights. These weights are policy, not game formulas -- but their
        # order must not contradict the formulas. Clash Power counts in the clash only;
        # Base Power and Final Power count in the clash and in every coin's damage
        # (wiki "Damage Formula" rev 204334, "Battles" rev 204340), so a point of either
        # is never cheaper than a point of Clash Power. Until 2026-11-25 Base Power was
        # 180 against Clash Power's 240, and the fourth run took "Base Power +1" over
        # "Clash Power +1" on that order. The 10 above Clash Power is the damage share
        # this table already gives an Offense Level: three levels are one point of clash
        # (80 each) and the remaining 10 of its 90 is damage.
        weights = {'offense': 90, 'defense': 10, 'damage_reduction': 3, 'hp': 1, 'none': 0, 'damage_dealt': 20,
                   'base_power': 250, 'final_power': 250, 'clash_power': 240,
                   # Coin Power moves one kind of coin only (Plus coins up, Minus coins
                   # down), so each half is priced at half of Clash Power: the pair the
                   # game prints together ("Plus Coin Power +1, Minus Coin Power -1",
                   # live pi-20261129-214443 frame-0840) costs what Clash Power +1 does and
                   # stays under a level, so a +1 trial of it still beats any +2.
                   'plus_coin_power': 120, 'minus_coin_power': 120}
        effects=self.components or ((self.kind,self.amount),)
        # The player's rule (2026-11-29): "Enemy Level Up +1" is taken over "+2" whatever
        # the effects, so a level costs more than any effect pair the grammar prices
        # (the dearest seen is Clash Power +1 = 240; a synergy bonus is at most 60).
        return self.level * LEVEL_WEIGHT + sum(amount*weights[kind] for kind,amount in effects)

    @property
    def hp_only(self):
        """A trial that only adds enemy Max HP: the player takes it without weighing."""
        effects=self.components or ((self.kind,self.amount),)
        return self.level>0 and all(kind=='hp' for kind,_ in effects)


@dataclass(frozen=True)
class Offer:
    title: str
    canonical: str
    keywords: frozenset
    box: tuple
    trial: Trial
    owned: bool
    selection_source: str = 'counter'
    visible_benefit: int = 0
    # Printed trial text that the finite grammar could not price. Such an offer is
    # carried as evidence and excluded from ordinary ranking. The player's
    # bounded exploration fallback never asserts an unknown effect's value.
    unpriced: str = ''

    def identity(self):
        value = dict(title=self.title, canonical=self.canonical,
                     trial=asdict(self.trial), owned=self.owned)
        if self.unpriced:
            value['trial'] = None
            value['unpriced_trial'] = self.unpriced
        elif not self.trial.components:value['trial'].pop('components')
        if self.selection_source != 'counter':
            value['selection_source'] = self.selection_source
        if self.visible_benefit:value['visible_benefit']=self.visible_benefit
        return value


class UnpricedTrial(ValueError):
    """The printed trial text is outside the finite grammar, so it has no price."""


GRAMMAR = ((r'Defense Level\s*\+\s*(\d+)', 'defense'),
           (r'Offense Level\s*\+\s*(\d+)', 'offense'),
           (r'Base Power\s*\+\s*(\d+)', 'base_power'),
           (r'Clash Power\s*\+\s*(\d+)', 'clash_power'),
           (r'Plus Coin Power\s*\+\s*(\d+)', 'plus_coin_power'),
           (r'Minus Coin Power\s*[-−]\s*(\d+)', 'minus_coin_power'),
           # Only a trial that *starts* an effect with these words: "Defense Skill Final
           # Power" is a different, narrower effect and stays unpriced.
           (r'Final Power\s*\+\s*(\d+)', 'final_power'),
           (r'Damage Taken\s*[-−]\s*(\d+(?:\.\d+)?)\s*%', 'damage_reduction'),
           (r'Max HP\s*\+\s*(\d+(?:\.\d+)?)\s*%', 'hp'),
           (r'Damage Dealt\s*\+\s*(\d+(?:\.\d+)?)\s*%', 'damage_dealt'))


def trial_text(records):
    """Complete wrapped trial text, ordered by row then horizontal position."""
    rows=[]
    for record in sorted(records,key=lambda r:(r.box[1]+r.box[3]/2,r.box[0])):
        cy=record.box[1]+record.box[3]/2
        if rows and abs(cy-rows[-1][0])<=12:rows[-1][1].append(record)
        else:rows.append((cy,[record]))
    return ' '.join(' '.join(r.text.strip() for r in sorted(row,key=lambda r:r.box[0])) for _,row in rows)


def parse_trial(level, records):
    if len({r.box for r in records})!=len(records):
        raise ValueError('floor_gift_enemy_trial_not_unique')
    # Complete wrapped text, ordered by row then horizontal position. Each comma
    # separates an independently supported effect; no unknown fragment is dropped.
    text=trial_text(records)
    effects=[]
    remaining=text.strip()
    while remaining:
        matches=[(kind,float(m[1]),m.end()) for pattern,kind in GRAMMAR
                 if (m:=re.match(pattern+r'(?=\s|,|$)',remaining,re.I))]
        if len(matches)!=1 or not 0<matches[0][1]<=100:
            raise UnpricedTrial('floor_gift_enemy_trial_unknown')
        kind,amount,end=matches[0];effects.append((kind,amount))
        remaining=remaining[end:].strip()
        if remaining.startswith(','):
            remaining=remaining[1:].strip()
            if not remaining:raise UnpricedTrial('floor_gift_enemy_trial_unknown')
    if not 0<level<=30 or not 1<=len(effects)<=3 or len({kind for kind,_ in effects})!=len(effects):
        raise UnpricedTrial('floor_gift_enemy_trial_unknown')
    if len(effects)==1:return Trial(level,*effects[0])
    return Trial(level,'compound',0,tuple(effects))


def identity_of(catalog, title):
    """The catalogue's name for a printed title, or the title the page printed.

    A reward page can offer a gift the bundled catalogue does not carry -- a new
    collection, a renamed entry, a title the font mangled.  The printed title is
    then the identity the run uses: nothing is invented (it is the page's own
    string), the offer still ranks and is still recorded in the receipts, and an
    unlisted gift is judged on an empty keyword set instead of stopping the run.
    """
    canonical = catalog.text_identity(title)
    return canonical or title


def keywords_of(catalog, canonical):
    """The catalogue keywords behind an identity, empty when it is unlisted."""
    entry = catalog.entries.get(canonical) or {}
    return frozenset(entry.get('keywords') or ())


#: The most OCR pieces one card's title may come back in (two wrapped rows, each split).
TITLE_PIECES = 6


def observe(records, size, catalog, *, image=None, select_box=None):
    """Require complete one-to-one title/card/trial correspondence and a counter."""
    state = counter_state({'ocr': [dict(text=r.text, box=r.box, score=r.score)
                                   for r in records], 'size': size}, band=GIFT_COUNTER_BAND)
    boxes = gift_cards(records, size)
    if state is None and len(boxes) == 1:
        return observe_single_free(records, size, catalog, boxes[0], image, select_box)
    if state is None and len(boxes) == 3:
        return observe_three_free(records,size,catalog,boxes,image,select_box)
    if state is None or not 1 <= len(boxes) <= 6:
        raise ValueError('floor_gift_counter_or_cards_not_proven')
    if state['required'] == len(boxes) and not find(records, r'^Mounting Trials$', (0, .55, 1, .64), size, .9):
        return observe_acquire_all(records, size, catalog, boxes, state)
    centers = [b[0]+b[2]/2 for b in boxes]
    bounds = [0]+[(a+b)/2 for a,b in zip(centers,centers[1:])]+[size[0]]
    offers = []
    for index, box in enumerate(boxes):
        left, right = bounds[index]/size[0], bounds[index+1]/size[0]
        titles = find(records, r'.+', (left,.245,right,.30), size,.9)
        # A wrapped two-row title can come back in four pieces (live pi-20261129-214443
        # frame-0842: "Material Interfer" / "rence" / "Force" / "Field"; three was the
        # limit and the run stopped on a page whose two picks were already made).
        if not 1 <= len(titles) <= TITLE_PIECES or len({r.box for r in titles})!=len(titles):
            raise ValueError('floor_gift_title_not_unique')
        # A long title can wrap into separate OCR rows. Full joined text must
        # still uniquely match the catalog; never discard an unknown suffix.
        rows=[]
        for token in sorted(titles,key=lambda r:(r.box[1]+r.box[3]/2,r.box[0])):
            cy=token.box[1]+token.box[3]/2
            if rows and abs(cy-rows[-1][0])<=12:rows[-1][1].append(token)
            else:rows.append((cy,[token]))
        title=' '.join(' '.join(r.text for r in sorted(row,key=lambda r:r.box[0])) for _,row in rows)
        canonical = identity_of(catalog, title)
        trials = find(records, r'^Mounting Trials$', (left,.57,right,.62),size,.9)
        levels = find(records, r'^\+\s*\d+$', (left,.62,right,.67),size,.85)
        # Three-effect trials start a row higher than two-effect trials. Keep
        # that first row; headings and Enemy Level remain above this band.
        effects = find(records, r'.+', (left,.66,right,.74),size,.9)
        if len(trials)!=1 or len(levels)!=1 or not effects:
            raise ValueError('floor_gift_enemy_trial_not_unique')
        level = int(re.findall(r'\d+', levels[0].text)[0])
        try:
            trial=parse_trial(level,effects)
            unpriced=''
        except UnpricedTrial:
            # Preserve the observed level, but never invent the effect's price.
            trial=Trial(level,'unpriced',0)
            unpriced=trial_text(effects)
        owned = bool(find(records,r'^Owned$',(left,.13,right,.25),size,.9))
        offers.append(Offer(title,canonical,keywords_of(catalog,canonical),
                            tuple(box),trial,owned,unpriced=unpriced))
    if len({normalized(o.title) for o in offers})!=len(offers):
        raise ValueError('floor_gift_duplicate_identity')
    if not 0 <= state['chosen'] <= state['required'] <= len(offers):
        raise ValueError('floor_gift_counter_out_of_range')
    return offers, state


def observe_acquire_all(records, size, catalog, boxes, state):
    """Every card on the page is to be taken: no trial, and the counter asks for all of them.

    Live pi-20261127-195850 frame-0016, right after the floor-1 theme pack: three cards
    each under an "Acquire E.G.O Gift" band, no "Mounting Trials", the counter at 0/3,
    Refuse Gift and Select. The floor gift reader asked for a trial under every card and
    stopped the run (`floor_gift_enemy_trial_not_unique`). Nothing on this page costs
    anything; each card is an offer with no trial and the counter is the pick count.
    """
    if find(records, r'(Enemy Level|Mounting|Trials|Lunacy|Modules?)', (0, .55, 1, .80), size, .9):
        raise ValueError('floor_gift_enemy_trial_not_unique')
    centers = [b[0]+b[2]/2 for b in boxes]
    bounds = [0]+[(a+b)/2 for a,b in zip(centers,centers[1:])]+[size[0]]
    offers = []
    for index, box in enumerate(boxes):
        left, right = bounds[index]/size[0], bounds[index+1]/size[0]
        titles = find(records, r'.+', (left,.245,right,.30), size,.9)
        if not 1 <= len(titles) <= TITLE_PIECES or len({r.box for r in titles}) != len(titles):
            raise ValueError('floor_gift_title_not_unique')
        title = ' '.join(r.text for r in sorted(titles, key=lambda r: (r.box[1]+r.box[3]/2, r.box[0])))
        canonical = identity_of(catalog, title)
        owned = bool(find(records,r'^Owned$',(left,.13,right,.25),size,.9))
        offers.append(Offer(title,canonical,keywords_of(catalog,canonical),tuple(box),Trial(0,'none',0),owned))
    if len({normalized(o.title) for o in offers}) != len(offers):
        raise ValueError('floor_gift_duplicate_identity')
    if not 0 <= state['chosen'] <= state['required']:
        raise ValueError('floor_gift_counter_out_of_range')
    return offers, dict(state, evidence='acquire_all')


SINGLE_FREE_NOUNS = re.compile(
    r'Mounting|Trials|Enemy Level|Defense Level|Offense Level|Damage Taken|Max HP|Lunacy|Modules?|Purchase|Cost', re.I)
SINGLE_FREE_STRUCTURE = re.compile(r'Mounting|Trials|Enemy Level', re.I)
SINGLE_FREE_PRICED = re.compile(r'(Enemy Level|Defense Level|Offense Level|Damage Taken|Max HP|Cost)\s*\+?\d', re.I)


def single_free_page_is_priced(records, size, catalog):
    """Whether the one-gift page carries a trial or a price, not just a gift talking about itself.

    The page was refused whenever any line named a trial or price noun. A gift's own
    effect names them too: `First-aid Kit` prints `HP heals 25% of Max HP.` in its
    description block, and that stopped a run on floor 3 with Refuse Gift and Select as
    the only buttons (pi-20261124-002332/frame-0683). It is the rule already applied to
    the three-gift page: inside the description block of a card whose title the catalogue
    knows, a noun alone is the gift's own effect; a trial word with a number on it
    (`Max HP +10%`) still refuses there, and anywhere else on the page a noun still does.
    """
    titles = find(records, r'.+', (.40,.245,.60,.30), size,.9)
    known = len(titles)==1 and catalog is not None and catalog.text_identity(titles[0].text) is not None
    def own_effect_text(record):
        cx=(record.box[0]+record.box[2]/2)/size[0];cy=(record.box[1]+record.box[3]/2)/size[1]
        # The block runs as long as the gift's text: White Gossypium's eleven lines reach
        # y~.72, and its "Offense Level Down" on the eighth line (cy .560) stopped a run
        # (pi-20261129-111303 frame-0446) when the block ended at .56.
        return known and .42<=cx<=.60 and .40<=cy<=.74
    # The words a trial is built from are never a gift's own: its heading and the enemy
    # level sit right under the card, where an effect sentence could otherwise hide them.
    return any(SINGLE_FREE_PRICED.search(r.text) or SINGLE_FREE_STRUCTURE.search(r.text)
               or (SINGLE_FREE_NOUNS.search(r.text) and not own_effect_text(r))
               for r in records)


def _in_select_band(select_box, size):
    """The configured Select box lies in the band the word Select is read from."""
    if not select_box or len(select_box) != 4:
        return False
    cx = (select_box[0] + select_box[2] / 2) / size[0]
    cy = (select_box[1] + select_box[3] / 2) / size[1]
    return .84 <= cx <= .94 and .77 <= cy <= .84


def observe_single_free(records, size, catalog, box, image, select_box):
    """One centered free gift: button state replaces the absent pick counter.

    This narrow layout is independent of the multi-card Mounting Trials page.
    A dim→lit transition is selection evidence only; GET and its successor are
    still required by the durable transaction before claiming acquisition.
    """
    if not .44 <= (box[0]+box[2]/2)/size[0] <= .56:
        raise ValueError('single_free_gift_geometry_unknown')
    if single_free_page_is_priced(records, size, catalog):
        raise ValueError('single_free_gift_trial_or_cost_present')
    titles = find(records, r'.+', (.40,.245,.60,.30), size,.9)
    select = find(records, r'^Select$', (.84,.77,.94,.84), size,.9)
    refuse = find(records, r'^Refuse Gift$', (.68,.77,.80,.84), size,.9)
    if not select and len(titles)==1 and len(refuse)==1 and _in_select_band(select_box, size):
        # Select is dim until a card is picked, and right after a fight the whole page
        # is still under the fade: OCR read the title, the description and Refuse Gift
        # but not Select (pi-20261210-090140 frame-0936, Burial Curse, floor 5). The
        # configured button sits where Select belongs, so it stands in for the word.
        select = [Text('Select', tuple(select_box), 0.0)]
    if len(titles)!=1 or len(select)!=1 or len(refuse)!=1:
        raise ValueError('single_free_gift_identity_or_controls_missing')
    canonical = identity_of(catalog, titles[0].text)
    # Require the configured button patch to belong to the freshly read Select.
    if select_box is None or not (select[0].box[0] <= select_box[0]+select_box[2]/2 <= select[0].box[0]+select[0].box[2]
        and select[0].box[1] <= select_box[1]+select_box[3]/2 <= select[0].box[1]+select[0].box[3]):
        raise ValueError('single_free_gift_select_geometry_unknown')
    mean = button_mean(image, select_box)
    edges = single_free_selection_edges(image, box, size)
    state = outline_state(edges)
    dim = mean is not None and mean <= 25 and state == 0
    lit = mean is not None and mean >= 45 and state == 1
    if not (dim or lit):
        raise ValueError('single_free_gift_selection_ambiguous')
    offer = Offer(titles[0].text, canonical, keywords_of(catalog, canonical),
                  tuple(box), Trial(0,'none',0), bool(find(records,r'^Owned$',(.40,.20,.47,.245),size,.9)), 'single_free_select_button')
    return [offer], dict(chosen=int(lit), required=1)


def outline_state(edges):
    """One card's selection, from its four UI outline segments.

    Measured 2026-10-24 on `packaged-mirror-20261024-144625/frame-0011.png`: the
    selected right card reads [0.668, 0.502, 0.149, 0.473] -- its **top** segment
    sits under the `Owned` / `Acquire E.G.O Gift` bands, so it is covered, not
    dark.  The old rule demanded every segment be lit and called that card
    ambiguous, which stopped a run whose screen showed the selection plainly.

    The two *side* segments are never covered by a label, so they carry the rule
    alone: dark means nothing is lit (max < .05); selected means both sides are lit.
    The horizontal segments are dropped from the decision on purpose -- one of them
    sits under `Owned` / `Acquire E.G.O Gift` and the other under the `Refuse Gift` /
    `Select` row, so both can be covered at once on a card that is clearly selected.
    `packaged-mirror-20261024-154637` was that frame: sides lit, top 0.149, bottom
    covered, and the run stopped on the horizontal requirement D130 had half removed
    (D132).

    One dark side against a lit button is a disagreement, not a covered band, and a
    single lit segment is a frame caught mid-sweep, so both still land in None.
    """
    if not edges:
        return None
    left, right, top, bottom = edges
    if max(edges) < .05:
        return 0
    if left >= .25 and right >= .25:
        return 1
    return None


def single_free_selection_edges(image, box, size, *, bottom_span=350):
    """Four orange UI outline segments, outside the gift artwork and description.

    Geometry measured from the actual unselected/selected Lightning Rod pair
    window-20261008-091114. Every segment must agree with the Select state.
    This identifies a UI selection, never the gift via its cover colors.
    """
    if image is None:return None
    import cv2
    # `box` and `size` are in the record's coordinate space; the picture may be a
    # different size (the packaged run captures 1280x720 while the record says
    # 1920x1080, measured 2026-10-24).  Every probe is placed in the *picture's*
    # space, or a probe below y=720 fell outside the frame and returned None -- which
    # the reader could only report as an ambiguous outline (D132).
    to_image=image.shape[1]/float(size[0]) if size and size[0] else 1.0
    size=(image.shape[1],image.shape[0])
    box=[box[0]*to_image,box[1]*to_image,box[2]*to_image,box[3]*to_image]
    scale=size[0]/1920;cx=box[0]+box[2]/2
    # Acquire's OCR box moves upward when selected. The centered card's UI
    # edges stay fixed; do not move the outline probes with that text box.
    patches=[(cx-195*scale,250*scale,12*scale,560*scale),
             (cx+184*scale,250*scale,12*scale,560*scale),
             (cx-175*scale,228*scale,350*scale,15*scale),
             (cx-175*scale,835*scale,bottom_span*scale,15*scale)]
    values=[]
    for patch in patches:
        x,y,w,h=map(round,patch)
        if x<0 or y<0 or x+w>image.shape[1] or y+h>image.shape[0]:return None
        hsv=cv2.cvtColor(image[y:y+h,x:x+w],cv2.COLOR_BGR2HSV)
        values.append(float(((hsv[:,:,0]>=10)&(hsv[:,:,0]<=40)&(hsv[:,:,1]>=160)&(hsv[:,:,2]>=180)).mean()))
    return values


def _refuse_priced_text(page):
    """A price or an enemy trial anywhere on the page refuses it; a gift's own effect text does not."""
    # A payment or a trial is read from the wording that carries it, not from the gift's own
    # effect sentence: a price or mounting line names a shop/trial noun, or puts a number on
    # its trial word, while the redesigned floor gift prints plain effect phrasing --
    # 'Defense Level Down until' [844,534,244,25] on
    # dist/MaaLimbus/evidence/runtime/pi-20261015-172214/frame-0002.json stopped a run whose
    # buttons are Refuse Gift and Select. Measured price/trial lines keep vetoing this free
    # layout ('Cost 10 Modules', 'Max HP +10%', 'Shop Skill Replacement Cost').
    price_noun = re.compile(r'Modules?|Purchase|Shop|Lunacy|Mounting|Trials', re.I)
    priced = re.compile(r'(Enemy Level|Defense Level|Damage Taken|Max HP|Cost)\s*\+?\d', re.I)
    # A catalogued gift's own effect text may name the shop: 'Prestige Card' prints
    # 'Shop E.G.O Gift Purchase Cost' / '-30%' in its description block, and that stopped a
    # run on floor 3 as a priced page (pi-20261123-200100/frame-0783). Exempting gifts one
    # clause at a time, as above, fails on every new gift of that kind. Inside the
    # description block of a card whose title the catalogue knows, a noun alone is the
    # gift talking about itself; a trial word with a number on it still vetoes there, and
    # anywhere else on the page both checks stand.
    known=[]
    for page.index in range(len(page.boxes)):
        named=find(page.records,r'.+',(page.bounds[page.index],.245,page.bounds[page.index+1],.30),page.size,.9)
        known.append(len(named)==1 and page.catalog.text_identity(named[0].text) is not None)
    def own_effect_text(record):
        cx=(record.box[0]+record.box[2]/2)/page.size[0];cy=(record.box[1]+record.box[3]/2)/page.size[1]
        return .40<=cy<=.64 and any(known[i] and page.bounds[i]<=cx<=page.bounds[i+1] for i in range(len(page.boxes)))
    if any(r.box not in page.descriptions and (priced.search(r.text)
               or (price_noun.search(r.text) and not own_effect_text(r)))
           for r in page.records):
        raise ValueError('three_free_gift_trial_or_cost_present')


def _read_card(page):
    """One card: its gift, and whether its outline is lit."""
    titles=find(page.records,r'.+',(page.bounds[page.index],.245,page.bounds[page.index+1],.30),page.size,.9)
    if len(titles)!=1:raise ValueError('three_free_gift_title_not_unique')
    title=titles[0].text;canonical=identity_of(page.catalog,title)
    # The right card's lower edge is partly covered by Refuse Gift. Probe
    # its visible left segment; never count that overlay as an absent edge.
    if page.image is None:
        state = 1 if page.index in page.owned else 0
        edges = None
    else:
        edges=single_free_selection_edges(page.image,page.box,page.size,bottom_span=110)
        state=outline_state(edges)
    if state is None:
        # The refusal carries its own numbers (D59/D132): the next run says which
        # card and which segments, instead of leaving the failure to be guessed
        # from a picture that reads fine offline.
        raise ValueError('three_free_gift_outline_ambiguous:%d:%s:%s:%s:%s' % (
            page.index,[round(v,3) for v in (edges or [])],list(page.box),list(page.size),
            'none' if page.image is None else list(page.image.shape)))
    page.states.append(state)
    # A bounded generic damage benefit, only for the complete visible pair.
    # This is heuristic value; it never replaces title or receipt identity.
    damage=find(page.records,r'^Skills with 1 Atk Weight deal$',(page.bounds[page.index],.40,page.bounds[page.index+1],.49),page.size,.9)
    amount=find(page.records,r'^\+15% damage\.$',(page.bounds[page.index],.43,page.bounds[page.index+1],.49),page.size,.9)
    benefit=15 if len(damage)==len(amount)==1 else 0
    if title=='First-aid Kit':
        healing = ('Tu(?:rn|m) Start: one ally under 50%', re.escape('HP heals 25% of Max HP.'),
                   re.escape('(Once per Encounter; does not'), re.escape('activate if the ally is dead)'))
        if all(len(find(page.records,'^'+line+'$',
                        (page.bounds[page.index],.40,page.bounds[page.index+1],.55),page.size,.9))==1 for line in healing):
            benefit=25  # Bounded survival preference, not predicted healing.
    page.offers.append(Offer(title,canonical,keywords_of(page.catalog,canonical),tuple(page.box),
                        Trial(0,'none',0),False,'three_free_select_button',benefit))


def observe_three_free(records,size,catalog,boxes,image,select_box):
    """Measured three-choice free layout; exactly one selected UI outline.

    No enemy trial/cost is omitted to obtain this variant. The selected state
    needs Select plus every card's outline agreement, not a guessed counter.
    """
    page = SimpleNamespace(records=records, size=size, catalog=catalog, boxes=boxes, image=image)
    # Only two complete known description clauses are exempt. A payment/trial
    # elsewhere (including inside a card) still vetoes this free layout.
    page.descriptions = set()
    for title, clause, region in (
        ('Trial Plan Guide', 'Shop Skill Replacement Cost', (.18,.40,.39,.51)),
        ('First-aid Kit', 'HP heals 25% of Max HP.', (.60,.40,.81,.51)),
    ):
        if len(find(page.records,'^'+re.escape(title)+'$',(region[0],.245,region[2],.30),page.size,.9))==1:
            page.descriptions.update(r.box for r in find(page.records,'^'+re.escape(clause)+'$',region,page.size,.9))
    # A selected card also says so in words: the game prints `Owned` above the card it
    # has already taken (measured on packaged-mirror-20261024-144625/frame-0011.png and
    # 154637/frame-0001.png, both with the right card selected).  When the run kept no
    # picture -- the pipeline can record a frame without its pixels -- the caption is
    # the honest evidence, and only when it does not name exactly one card is the
    # selection refused (D133).
    # The badge hangs *left of and above* the card's top-left corner: measured
    # [1186, 218, 86, 30] for the card boxed at [1235, 238, 240, 200], so a band inside
    # the card would never see it (D133).
    page.owned = [] if page.image is not None else [
        index for index, box in enumerate(page.boxes)
        if len(find(page.records, r'^Owned$', ((box[0]-110)/page.size[0], (box[1]-70)/page.size[1],
                  (box[0]+box[2])/page.size[0], (box[1]+10)/page.size[1]), page.size, .9)) == 1]
    select=find(page.records,r'^Select$',(.84,.77,.94,.84),page.size,.9)
    refuse=find(page.records,r'^Refuse Gift$',(.68,.77,.80,.84),page.size,.9)
    if len(select)!=1 or len(refuse)!=1:
        raise ValueError('three_free_gift_controls_missing')
    # The button is read here, from this frame's own text.  The caller's box is an
    # optimisation and a cross-check, never a precondition: in
    # packaged-mirror-20261024-153418 the page was this layout with `Select` at
    # [1654,847,108,42] and `Refuse Gift` at [1350,851,150,34], and the run stopped
    # with controls_missing only because the caller had not named the button (D131).
    if select_box is None:
        select_box = tuple(select[0].box)
    cx=select_box[0]+select_box[2]/2;cy=select_box[1]+select_box[3]/2
    if not select[0].box[0]<=cx<=select[0].box[0]+select[0].box[2] or not select[0].box[1]<=cy<=select[0].box[1]+select[0].box[3]:
        raise ValueError('three_free_gift_select_geometry_unknown')
    centers=[(b[0]+b[2]/2)/page.size[0] for b in page.boxes]
    if any(abs(a-b)>.02 for a,b in zip(centers,(.292,.500,.708))):
        raise ValueError('three_free_gift_geometry_unknown')
    page.bounds=[.18]+[(a+b)/2 for a,b in zip(centers,centers[1:])]+[.81]
    _refuse_priced_text(page)
    page.offers=[];page.states=[]
    for page.index,page.box in enumerate(page.boxes):
        _read_card(page)
    chosen=sum(page.states)
    if page.image is None:
        # The caption named exactly one card, and there is no picture to cross-check it
        # against; the button's brightness is not available, so the caption stands
        # alone and says so in the count it returns (D133).
        if page.owned != [i for i, state in enumerate(page.states) if state == 1] or len(page.owned) != 1:
            raise ValueError('three_free_gift_selection_ambiguous')
        return page.offers,dict(chosen=chosen,required=1,evidence='owned_caption')
    mean=button_mean(page.image,select_box)
    if mean is None or not ((chosen==0 and mean<=25) or (chosen==1 and mean>=45)):
        raise ValueError('three_free_gift_selection_ambiguous')
    return page.offers,dict(chosen=chosen,required=1)


def synergy(keywords, team):
    """The bonus for a gift of the team's keywords: more for a higher priority.

    40 for any of the team's keywords, plus 10 for each place above the last one in the
    player's priority order (keyword_order.priority): with three keywords the first
    earns 60, the second 50 and the third 40.
    """
    from .keyword_order import priority
    order = list(priority(team))
    places = [order.index(k) for k in keywords or () if k in order]
    if not places:
        return 0
    return 40 + 10 * (len(order) - 1 - min(places))


#: The bonus for a gift a wanted recipe still needs: more when the recipe is closer.
RECIPE_BONUS = {1: 50, 2: 35}
RECIPE_BONUS_FAR = 15


def rank(offers, team, selected, facts=None, *, recipes=None, owned=()):
    """Order the offers, cheapest first. `facts` (gift_facts.GiftFacts) adds the gift's own worth.

    The player's rules (2026-11-29), in this order: a trial that only adds enemy Max HP
    is taken first; then the fewest enemy levels; then the trial's effects against the
    gift's worth, where a gift of a higher-priority keyword and a gift a wanted fusion
    recipe still needs (`recipes`, given what the run `owned`) count for more.
    """
    selected = {normalized(n) for n in selected}
    needed = {}
    if recipes is not None:
        from .keyword_order import priority
        for row in recipes.shopping(list(owned) + list(selected), priority(team)):
            needed[normalized(row['name'])] = row
    ranking = []
    for offer in offers:
        if normalized(offer.title) in selected or offer.canonical in team.block:
            continue
        if offer.unpriced:
            # Never chosen: the printed trial could not be priced, and a pick is
            # the one input that cannot be taken back.
            continue
        preferred = offer.canonical in team.allow or bool(offer.keywords & team.keywords)
        # Preference offsets a modest trial, but never unconditionally beats a
        # large clash penalty. Non-synergy gifts have no invented roster benefit.
        bonus = (synergy(offer.keywords, team) or 40) if preferred else 0
        recipe = needed.get(normalized(offer.canonical or offer.title))
        recipe_bonus = 0 if recipe is None or offer.owned else RECIPE_BONUS.get(recipe['missing'], RECIPE_BONUS_FAR)
        hp_first = HP_ONLY_BONUS if offer.trial.hp_only else 0
        score = (offer.trial.penalty - bonus - recipe_bonus - hp_first
                 + (60 if offer.owned else 0) - offer.visible_benefit)
        ranking.append(dict(title=offer.title, canonical=offer.canonical,
                            score=score, trial=asdict(offer.trial),
                            preferred=preferred, owned=offer.owned,visible_benefit=offer.visible_benefit,
                            recipe=recipe and dict(result=recipe['result'],missing=recipe['missing']),
                            score_components=dict(trial=offer.trial.penalty,synergy=-bonus,
                                recipe=-recipe_bonus,hp_only=-hp_first,
                                already_owned=60 if offer.owned else 0,visible_benefit=-offer.visible_benefit),
                            score_source='rule',score_direction='lower_is_better',learned_applied=False))
        if facts is not None:
            # The gift itself: its tier, when it works for this team. A second copy of a
            # gift already owned adds nothing, so an owned offer gets no worth.
            worth=facts.worth(offer.canonical, team.keywords)
            gift_value=0 if offer.owned else worth['value']
            # The catalogue is a pinned import: a gift it does not name has no keywords
            # there, and the game's own filing is what makes it this team's.
            if worth['relation']=='own' and not preferred:
                preferred=True
                score-=40
                ranking[-1].update(preferred=True)
                ranking[-1]['score_components']['synergy']=-40
            ranking[-1]['score']=score-gift_value
            ranking[-1]['score_components']['gift_value']=-gift_value
            ranking[-1]['gift_tier']=worth['tier']
            ranking[-1]['gift_relation']=worth['relation']
    return sorted(ranking,key=lambda r:(r['score'],r['title']))


def exploration_rank(offers,team,selected):
    """Last-resort game choice explicitly allowed by the player.

    It prices uncertainty, not the unknown effect: retain the native level and
    prefer an unowned matching gift only after all fully priced options ran out.
    No learned benefit or asserted interpretation of the printed text is added.
    """
    selected={normalized(n) for n in selected};rows=[]
    for offer in offers:
        if (not offer.unpriced or normalized(offer.title) in selected
                or offer.canonical in team.block or not 0<offer.trial.level<=30):continue
        if re.search(r'lunacy|enkephalin|modules?|purchase|cost|refill|convert',offer.unpriced,re.I):continue
        preferred=offer.canonical in team.allow or bool(offer.keywords & team.keywords)
        score=1000+offer.trial.level*30+(60 if offer.owned else 0)-(40 if preferred else 0)
        rows.append(dict(title=offer.title,canonical=offer.canonical,score=score,
            preferred=preferred,owned=offer.owned,trial=None,
            observed_level=offer.trial.level,printed_trial=offer.unpriced,
            uncertainty_penalty=1000,exploratory=True,learned_applied=False))
        rows[-1].update(score_components=dict(uncertainty=1000,observed_level=offer.trial.level*30,
            already_owned=60 if offer.owned else 0,synergy=-40 if preferred else 0),
            score_source='bounded_exploration_rule',score_direction='lower_is_better')
    return sorted(rows,key=lambda row:(row['score'],row['title']))


#: The four-card round's selection outline: an orange frame drawn on both sides of a
#: picked card, 180..195 px either side of its title's centre, y 300..800 (measured on
#: pi-20261210-204830 frame-0979 and checked against the printed counter on 23 stored
#: four-card pages: 0, 1 and 2 picks, 23 of 23 agree).  A neighbour's frame only ever
#: lights one side.
OUTLINE_SIDES = (180, 195)
OUTLINE_ROWS = (300, 800)


def _outline_lit(orange, centre):
    """1 picked, 0 not, None when the two sides disagree."""
    y0, y1 = OUTLINE_ROWS
    near, far = OUTLINE_SIDES
    if centre - far < 0 or centre + far > orange.shape[1]:
        return None
    left = float(orange[y0:y1, centre - far:centre - near].max(axis=1).mean())
    right = float(orange[y0:y1, centre + near:centre + far].max(axis=1).mean())
    if left >= .8 and right >= .8:
        return 1
    if left <= .15 and right <= .15:
        return 0
    return None


def picked_by_outline(image, offers):
    """The four-card round's picked offers, read from their outlines, or None.

    None when the layout is not the four-card round, a picture is missing, or any card's
    two sides disagree: nothing is inferred from a half-lit card.
    """
    if image is None or len(offers) != 4 or tuple(image.shape[1::-1]) != (1920, 1080):
        return None
    import cv2
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    orange = ((hsv[..., 0] >= 5) & (hsv[..., 0] <= 22) & (hsv[..., 1] >= 150) & (hsv[..., 2] >= 200))
    picked = []
    for offer in offers:
        state = _outline_lit(orange, int(offer.box[0] + offer.box[2] / 2))
        if state is None:
            return None
        if state:
            picked.append(offer)
    return picked
