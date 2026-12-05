"""A known service foreground owns Close, never the background run's controls."""
import re

from .vision import Text,find

TITLE=r'^Server\s+is\s+under\s+Scheduled\s+Maintenance\.?$'
RESUME=r'^You\s+will\s+be\s+able\s+to\s+log\s*in\s+after\s+((?:[01]?\d|2[0-3]):[0-5]\d)\s*\(KST\)\.?$'


#: The dialog a session gets when the server will not take its next request: live
#: pi-20261125-195746, 01:00 UTC on a Thursday, a run two minutes old. The maintenance
#: notice came first and its one owned Close was pressed; this dialog followed, over the
#: gift search page, which the reader then named as if nothing were in front of it.
SHUTDOWN_TITLE=r'^Cannot\s+operate\s+the\s+game\.?$'
SHUTDOWN_LINE=r'^Shutting\s+down\s+now\.?$'
#: A notice that ends the invocation with no input at all, and the reason it ends with.
STOP_REASONS={'client_update_required':'game_client_update_required',
              'session_shutdown':'the_game_says_it_cannot_be_operated_and_is_shutting_down',
              'restart_for_download':'the_game_asks_to_be_restarted_to_download_an_update',
              'download_question':'the_game_asks_to_download_data_first',
              'download_in_progress':'the_game_is_downloading_data'}


#: What a task that begins at the main screen (a daily, a Luxcavation stage) ends with
#: under each notice. Live 2026-12-02 21:40 local, a Thursday maintenance: the title
#: screen answered "TOUCH TO START" with "Server is under Scheduled Maintenance. You
#: will be able to login after 12:00 (KST)" and a Close. Nothing is pressed.
ENDINGS=dict(STOP_REASONS,scheduled_maintenance='server_scheduled_maintenance')


#: Pressed for after a run was claimed (live packaged-mirror-20261126-042150, 11:08 UTC):
#: the next request to the server answered with this dialog over the main menu, the
#: reader named the menu behind it, and Drive was pressed under it twice before the run
#: ended as `unexpected_successor`.
DOWNLOAD_TITLE=r'^A\s+new\s+download\s+has\s+been\s+added\.?$'
DOWNLOAD_LINES=(r'^The\s+game\s+will\s+be\s+closed;?\s+please\s+restart\s+the$',
                r'^game\s+to\s+download\s+the\s+update\.?$')


def restart_for_download(records,size):
    title=find(records,DOWNLOAD_TITLE,(.30,.39,.70,.48),size,.9)
    if not title:return None
    lines=[find(records,pattern,(.30,.43,.70,.56),size,.9) for pattern in DOWNLOAD_LINES]
    confirm=find(records,r'^[^A-Za-z]{0,2}\s*Confirm$',(.40,.62,.60,.74),size,.9)
    # Its Confirm closes the client so that it can download on the next start. Closing
    # the game and taking a download are the player's call, so nothing is pressed.
    return dict(kind='restart_for_download',
                complete=len(title)==len(confirm)==1 and all(len(found)==1 for found in lines),
                title=title[0].text,instruction=' '.join(found[0].text for found in lines if len(found)==1) or None,
                close_box=list(confirm[0].box) if len(confirm)==1 else None)


#: The question the title screen asks after a client update (live pi-20261203-160729,
#: frames 0009-0016, 2026-12-03, the day the identity level cap went from 40 to 65):
#: "Downloading 18.31 GB of data." over "You will be returned to the title screen if your
#: device has insufficient storage space." and "A direct Internet connection (Wi-Fi) is
#: recommended.", with Close and Confirm. Before it was named, the Mirror task took the
#: title behind it, waited for a page that never came and stopped without saying why.
DOWNLOAD_ASK=r'^Downloading\s+([\d.,]+)\s*([KMG]B)\s+of\s+data\.?$'


def download_question(records,size):
    title=find(records,DOWNLOAD_ASK,(.30,.28,.70,.40),size,.9)
    if not title:return None
    line=find(records,r'^You\s+will\s+be\s+returned\s+to\s+the\s+title\s+screen',(.25,.38,.75,.47),size,.9)
    close=find(records,r'^Close$',(.33,.58,.50,.69),size,.9)
    confirm=find(records,r'^[^A-Za-z]{0,2}\s*Confirm$',(.50,.58,.67,.69),size,.9)
    amount=re.fullmatch(DOWNLOAD_ASK,title[0].text.strip(),re.I)
    # Confirm starts a download of many gigabytes over the player's connection and onto
    # the emulator's storage; whether and when to take it is the player's call, so
    # nothing is pressed (as for the restart-to-download notice above).
    return dict(kind='download_question',complete=len(title)==len(line)==len(close)==len(confirm)==1,
                title=title[0].text,amount='%s %s'%(amount[1],amount[2].upper()) if amount else None,
                close_box=list(close[0].box) if len(close)==1 else None,
                confirm_box=list(confirm[0].box) if len(confirm)==1 else None)


#: After Confirm the title screen shows a progress bar along its bottom edge: the speed
#: ("3.03 MB/S") above "DOWNLOADING UPDATE 40.56% 0/1" or "DOWNLOADING RESOURCES 3.21%
#: 48/1496" on the left and "NOW LOADING..." on the right (seen by screenshot on
#: 2026-12-03; no stored frame of it was read by the program yet).
DOWNLOADING=r'^DOWNLOADING\s*(UPDATE|RESOURCES)\b'
DOWNLOAD_BAND=(.0,.78,.65,.94)


def download_in_progress(records,size):
    label=find(records,DOWNLOADING,DOWNLOAD_BAND,size,.8)
    if len(label)!=1:return None
    percent=None
    for row in [label[0]]+find(records,r'\d\s*%',DOWNLOAD_BAND,size,.8):
        found=re.search(r'(\d{1,3}(?:[.,]\d{1,2})?)\s*%',row.text)
        if found:
            percent=float(found[1].replace(',','.'))
            break
    # Nothing to press and nothing to wait for within a task: a download can take
    # hours. The task ends and says so; the next start finds the game ready.
    return dict(kind='download_in_progress',complete=True,title=label[0].text,
                stage=re.match(DOWNLOADING,label[0].text.strip(),re.I)[1].upper(),percent=percent)


def session_shutdown(records,size):
    title=find(records,SHUTDOWN_TITLE,(.30,.39,.70,.53),size,.9)
    if not title:return None
    line=find(records,SHUTDOWN_LINE,(.30,.43,.70,.56),size,.9)
    close=find(records,r'^Close$',(.40,.58,.60,.73),size,.9)
    # Its Close shuts the client down. Nothing here grants it: the notice only says
    # who owns the foreground, and the run underneath is kept as it is.
    return dict(kind='session_shutdown',complete=len(title)==len(line)==len(close)==1,
                title=title[0].text,instruction=line[0].text if len(line)==1 else None,
                close_box=list(close[0].box) if len(close)==1 else None)


def scheduled_maintenance(records,size):
    title=find(records,TITLE,(.30,.39,.70,.53),size,.9)
    if not title:return None
    resume=find(records,RESUME,(.30,.45,.70,.56),size,.9)
    close=find(records,r'^Close$',(.40,.60,.60,.73),size,.9)
    # Even an incomplete known notice vetoes the underlying Enter. An absent or
    # ambiguous time/control is neither a new deadline nor permission to dismiss.
    complete=len(title)==len(resume)==len(close)==1
    return dict(kind='scheduled_maintenance',complete=complete,
                title=title[0].text,resume_text=resume[0].text if len(resume)==1 else None,
                close_box=list(close[0].box) if len(close)==1 else None)


def from_record(record):
    size=record.get('size')
    if not size or len(size)!=2:return None
    records=[Text(r['text'],tuple(r['box']),r['score']) for r in record.get('ocr') or []]
    return known_service_notice(records,size)


def known_service_notice(records,size):
    """Foreground ownership is separate from permission to dismiss a notice."""
    title=find(records,r'^Game\s+client\s+is\s+not\s+up\s+to\s+date\.?$',(.25,.30,.75,.55),size,.9)
    if title:
        instruction=find(records,r'^Please\s+update\s+to\s+the\s+latest\s+version\.?$',(.25,.35,.75,.58),size,.9)
        close=find(records,r'^Close$',(.30,.58,.50,.73),size,.9)
        store=find(records,r'^Go\s+to\s+Store$',(.50,.58,.70,.73),size,.9)
        return dict(kind='client_update_required',complete=len(title)==len(instruction)==len(close)==len(store)==1,
            title=title[0].text,instruction=instruction[0].text if len(instruction)==1 else None,
            close_box=list(close[0].box) if len(close)==1 else None,
            store_box=list(store[0].box) if len(store)==1 else None)
    return (restart_for_download(records,size) or download_question(records,size)
            or download_in_progress(records,size) or session_shutdown(records,size)
            or scheduled_maintenance(records,size))


def close_candidates(record,frame=None):
    notice=from_record(record)
    if not notice or notice['kind']!='scheduled_maintenance' or not notice['complete']:return []
    return [dict(kind='service_notice_close',action='click',box=notice['close_box'],
                 teacher='native_exact_maintenance_title_time_and_close',score=.9)]


def dismissed_successor(record,page):
    """A fresh named page proves only dismissal, not server or run availability."""
    if record.get('scene')!=page or page not in ('HOME','TITLE','DRIVE','MIRROR_ENTRY'):
        return False
    size=record.get('size')
    if not size or len(size)!=2:return False
    rows=[Text(r['text'],tuple(r['box']),r['score']) for r in record.get('ocr') or []]
    # Weak/partial captions veto success; they never grant a click. A missed
    # title with the same central Close must not turn into the visible background.
    return not (from_record(record)
        or find(rows,r'Scheduled\s+Maintenance|login\s+after|Cannot\s+operate|Shutting\s+down',(.25,.30,.75,.60),size,.5)
        or find(rows,r'^Close$',(.40,.60,.60,.73),size,.5))
