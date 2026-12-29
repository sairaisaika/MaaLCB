"""Native price evidence for the shop's regular Refresh caption."""
import re
from maa.pipeline import JRecognitionType,JOCR
from ..screen.vision import Text,find


#: The skill chooser's coin balance (1920x1080 frame): where the reader looks for it
#: (shop_skill_vision.read_replacement_modal) and the two crops read again. Measured on
#: live pi-20261205-031703 frame-0884, where "1875" sat at (1512, 176, 98, 62).
BALANCE_REGION = (.76, .15, .87, .23)
BALANCE_CROPS = ((1496, 170, 130, 74), (1504, 176, 116, 62))


def repair_replacement_evidence(native, image, records):
    """Read missing price and skill badges twice on the measured chooser."""
    from ..device.native_gestures import frame_coordinates
    from .shop_skill_vision import (DEFAULT_THRESHOLD, PRICE_PATTERN, TIER_PATTERN,
                                    read_replacement_modal, replacement_price_region,
                                    replacement_tier_regions)

    size = (image.shape[1], image.shape[0])
    # Only the measured proportional layout has calibrated price crops.
    if abs(size[1] - size[0] * 1080 / 1920) > .5:
        return records, []
    modal = read_replacement_modal(records, size)
    if modal is None:
        return records, []

    result, proof = list(records), []

    def recover(purpose, pattern, references):
        readings = []
        for reference in references:
            roi = frame_coordinates(reference, size)
            detail = native(JRecognitionType.OCR, JOCR(roi=roi, only_rec=True,
                            expected=[pattern.pattern], threshold=DEFAULT_THRESHOLD), image)
            found = detail.filtered_results if detail is not None and detail.hit else []
            proof.append(dict(purpose=purpose, roi=list(roi), only_rec=True,
                              results=[dict(text=row.text, score=row.score) for row in found]))
            if len(found) == 1 and found[0].score >= DEFAULT_THRESHOLD:
                text = found[0].text.strip()
                if pattern.fullmatch(text):
                    readings.append(Text(text, roi, found[0].score))
        if len(readings) == 2 and readings[0].text.casefold().replace(' ', '') == readings[1].text.casefold().replace(' ', ''):
            result.append(min(readings, key=lambda row: row.score))

    for column, quote in enumerate(modal.quotes):
        price_region = replacement_price_region(column)
        if quote.price is None and not find(records, PRICE_PATTERN.pattern, price_region, size, DEFAULT_THRESHOLD):
            # The two measured bounds keep an adjacent card's digits out of the crop.
            price_crops = [tuple(round(1.5 * value) for value in (x + 326 * column, y, w, h))
                           for x, y, w, h in ((420, 192, 40, 38), (428, 201, 33, 29))]
            recover('shop_skill_replacement_price', PRICE_PATTERN, price_crops)
        for region, y, tier in zip(replacement_tier_regions(column), (239, 383), quote.tier_badges):
            if tier is not None or find(records, TIER_PATTERN.pattern, region, size, DEFAULT_THRESHOLD):
                continue
            references = [tuple(round(1.5 * value) for value in (x + 326 * column, y, width, 27))
                          for x, width in ((361, 72), (364, 66))]
            recover('shop_skill_replacement_tier', TIER_PATTERN, references)
    if modal.balance is None and not find(records, PRICE_PATTERN.pattern, BALANCE_REGION, size, DEFAULT_THRESHOLD):
        # The coin balance at the top right is what proves nothing was spent when the
        # chooser opened. Live pi-20261205-031703 frame-0884 read "1875" there at 0.883,
        # under the 0.9 gate, so the chooser counted as unproven and a Mirror run on
        # floor 5 stopped in the shop. Two narrow crops must read the same digits.
        recover('shop_skill_replacement_balance', PRICE_PATTERN, BALANCE_CROPS)
    return result, proof


def repair_purchased_badges(native,image,records):
    """Purchased is drawn above retained art; full-page OCR can omit it."""
    from .shop_vision import offers,shelf_tokens
    size=(image.shape[1],image.shape[0]);sx,sy=size[0]/1920,size[1]/1080
    result=list(records);proof=[]
    for offer in offers(shelf_tokens(records),size):
        if offer.purchased:continue
        x,y,w,h=offer.price_box;px=x+w/2;py=y+h/2
        crops=((round(px-70*sx),round(py-153*sy),round(140*sx),round(42*sy)),
               (round(px-74*sx),round(py-157*sy),round(148*sx),round(50*sy)))
        readings=[]
        for roi in crops:
            d=native(JRecognitionType.OCR,JOCR(roi=roi,only_rec=True,expected=[r'^Purchased$'],threshold=.9),image)
            found=d.filtered_results if d is not None and d.hit else []
            readings.append(found)
            proof.append(dict(purpose='shop_purchased_badge',name=offer.name,roi=list(roi),threshold=.9,
                results=[dict(text=r.text,score=r.score) for r in found]))
        if all(len(r)==1 and r[0].text.strip()=='Purchased' and r[0].score>=.9 for r in readings):
            result.append(Text('Purchased',crops[0],min(r[0].score for r in readings)))
    return result,proof


def repair_purchase_balances(native,image,records):
    """Actual Purchase E.G.O Gifts balance pair; two independent reads each."""
    from .shop_vision import native_purchase_dialog
    size=(image.shape[1],image.shape[0])
    if native_purchase_dialog(records,size) is None:return records,[]
    sx,sy=size[0]/1920,size[1]/1080
    result=list(records);proof=[]
    for name,crops in (('before',((1230,236,53,34),(1228,234,59,39))),
                       ('after',((1305,235,57,35),(1303,233,61,40)))):
        readings=[]
        for source in crops:
            roi=tuple(round(v*(sx if i%2==0 else sy)) for i,v in enumerate(source))
            d=native(JRecognitionType.OCR,JOCR(roi=roi,only_rec=True,expected=[r'^\d{1,4}$'],threshold=.9),image)
            found=d.filtered_results if d is not None and d.hit else []
            readings.append(found)
            proof.append(dict(purpose='shop_purchase_balance_'+name,roi=list(roi),threshold=.9,
                results=[dict(text=r.text,score=r.score) for r in found]))
        if (all(len(r)==1 and r[0].score>=.9 and re.fullmatch(r'\d{1,4}',r[0].text.strip()) for r in readings)
                and int(readings[0][0].text)==int(readings[1][0].text)):
            source=crops[0];roi=tuple(round(v*(sx if i%2==0 else sy)) for i,v in enumerate(source))
            # The full OCR combines both amounts into27072563; preserve it as
            # raw evidence and add only actual native numeric crop results.
            result.append(Text(str(int(readings[0][0].text)),roi,min(r[0].score for r in readings)))
    return result,proof


#: Tight crops of the refresh cost that leave the coin mark out (1920x1080 frame).
FREE_REFRESH_CROPS=((1494,215,32,42),(1498,214,26,44),(1499,219,22,34))
FREE_REFRESH_WIDE=(1489,214,39,46)


def _free_refresh(native,image,sx,sy):
    """`(score, proof)` when the refresh prints a cost of 0, else `(None, proof)`.

    The "0" is a thin upright glyph: the wide crop reads it at .67 and a slightly
    different crop reads the coin beside it as "090" or "90" (live pi-20261129-214443
    frame-0649, a free refresh on a 2,727-coin visit: the cost was never read, so the
    shop never refreshed and the carry cap spent the coins on a shelf of other
    keywords). Each tight crop must read exactly "0" at .75 or better, and the wide
    crop, which holds a whole two- or three-digit cost, must read "0" or nothing: a
    "10" cut down to its "0" is read whole there.
    """
    proof=[];scores=[]
    def read(source,threshold):
        roi=tuple(round(v*(sx if i%2==0 else sy)) for i,v in enumerate(source))
        d=native(JRecognitionType.OCR,JOCR(roi=roi,only_rec=True,threshold=threshold),image)
        rows=[r for r in (d.all_results if d is not None else []) if hasattr(r,'text')]
        proof.append(dict(purpose='shop_refresh_cost_free',roi=list(roi),threshold=threshold,
                          results=[dict(text=r.text,score=r.score) for r in rows]))
        return rows
    wide=[r.text.strip() for r in read(FREE_REFRESH_WIDE,.3) if r.text.strip()]
    if any(text!='0' for text in wide):
        return None,proof
    for source in FREE_REFRESH_CROPS:
        rows=read(source,.75)
        if len(rows)!=1 or rows[0].text.strip()!='0' or rows[0].score<.75:
            return None,proof
        scores.append(rows[0].score)
    # The shop reads its records at .9; the best of three agreeing tight crops must reach it.
    return (max(scores) if max(scores)>=.9 else None),proof


def repair_refresh_cost(native,image,records):
    size=(image.shape[1],image.shape[0]);sx,sy=size[0]/1920,size[1]/1080
    label=find(records,r'^Refresh$',(.75,.13,.84,.19),size,.9)
    high=find(records,r'^\d{1,4}$',(.755,.195,.80,.245),size,.9)
    if len(label)!=1 or len(high)==1:return records,[]
    readings=[];proof=[]
    for source in ((1489,214,39,46),(1494,215,32,42)):
        roi=tuple(round(v*(sx if i%2==0 else sy)) for i,v in enumerate(source))
        d=native(JRecognitionType.OCR,JOCR(roi=roi,only_rec=True,expected=[r'^\d{1,4}$'],threshold=.9),image)
        found=d.filtered_results if d is not None and d.hit else []
        readings.append(found);proof.append(dict(purpose='shop_refresh_cost',roi=list(roi),threshold=.9,
            results=[dict(text=r.text,score=r.score) for r in found]))
    if not all(len(r)==1 and r[0].score>=.9 and re.fullmatch(r'\d{1,4}',r[0].text.strip()) for r in readings):
        cost,zero_proof=_free_refresh(native,image,sx,sy)
        proof.extend(zero_proof)
        if cost is None:
            return records,proof
        readings=[[Text('0',(),cost)]]*2
    if not 0<=int(readings[0][0].text)<=9999 or int(readings[0][0].text)!=int(readings[1][0].text):
        return records,proof
    result=[r for r in records if not (.755<=(r.box[0]+r.box[2]/2)/size[0]<=.80
                                     and .195<=(r.box[1]+r.box[3]/2)/size[1]<=.245)]
    result.append(Text(str(int(readings[0][0].text)),tuple(round(v*(sx if i%2==0 else sy))
                      for i,v in enumerate((1489,214,39,46))),min(r[0].score for r in readings)))
    return result,proof
