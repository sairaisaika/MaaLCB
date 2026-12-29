"""A plain name for a frame the page reader left unnamed, for the log only.

The reader that drives the Mirror loop (`vision.classify`) names the pages that loop
acts on. Everything else it calls UNKNOWN, and the log a player watches printed
"未识别的画面" for all of it. Counted on 2026-12-03 over 18,642 stored page reads of the
last days: 9,735 UNKNOWN, almost all of them a battle's animation; of the 782 outside
battles about 300 were transitions (a frame with no text, the "WAVE" banner) and about
250 were pages other tasks handle with readers of their own (the season pass, the
Charge Enkephalin dialog, the title and startup screens, the mailbox). The program knew
what it was looking at; it did not say so.

This module says so. It asks the readers that already exist, in a fixed order, and
returns a short description. It names nothing new for the loop: no page identifier is
added, nothing here is used to decide an input, and a frame none of the readers knows
stays unnamed.
"""
import re

from ..daily import daily_pages, lux_pages
from . import service_notice
from .vision import find

EVERYWHERE = (0.0, 0.0, 1.0, 1.0)
NOTICES = {'scheduled_maintenance': '服务器维护的提示', 'client_update_required': '要求更新客户端的提示',
           'session_shutdown': '游戏即将关闭的提示', 'restart_for_download': '要求重启下载更新的提示',
           'download_question': '问要不要下载更新数据的提示', 'download_in_progress': '游戏正在下载更新数据'}
BATTLE_ANIMATION = '战斗动画（等游戏播完）'
TRANSITION = '转场（画面上没有文字）'


def hint(texts, size):
    """What an unnamed frame shows, in a player's words, or None."""
    if not texts:
        return TRANSITION
    notice = service_notice.known_service_notice(texts, size)
    if notice is not None:
        return NOTICES.get(notice['kind'], '游戏的服务提示')
    from ..device import startup_wait             # imports the runner; kept out of import time
    start = startup_wait.state(texts, size)
    if start is not None:
        return '标题画面（等待点击开始）' if start['kind'] == 'title' else '游戏启动中（标志、内容警告或标题载入）'
    if daily_pages.charge(texts, size) is not None:
        return '兑换脑啡肽的对话框'
    if daily_pages.mailbox(texts, size) is not None:
        return '邮箱'
    if daily_pages.popup(texts, size) is not None:
        return '奖励到账或通行证升级的提示'
    if daily_pages.season_pass(texts, size) is not None:
        return '通行证（任务列表或 Battle Pass）'
    if lux_pages.page(texts, size) is not None:
        return '采光选关页'
    if find(texts, r'^WAVE\s*\d', (.2, .3, .8, .7), size, .8):
        return '战斗开场（WAVE 横幅）'
    if find(texts, r'^CONNECTING$', EVERYWHERE, size, .85):
        return '正在连接服务器'
    if daily_pages.main_bar(texts, size):
        return '主界面的其他分页（底栏还在）'
    if find(texts, r'^Commence$', EVERYWHERE, size, .85) and find(texts, r'^Predicted', EVERYWHERE, size, .8):
        return '事件判定（准备开始）'
    if find(texts, r'^Atk\s*We[il]ght$|^Pay a (large|moderate|small)', EVERYWHERE, size, .8):
        return '商店的技能替换对话框'
    if find(texts, r'^To Battle!?$', EVERYWHERE, size, .85):
        return '战前编队页'
    if not any(item.score >= .9 and re.search(r'[A-Za-z]{5}', item.text) for item in texts):
        # Stray digits and fragments on a frame that is still being drawn.
        return TRANSITION
    return None


def for_step(page, record, *, battle=False, directory=None):
    """The description for one finished step whose page is unnamed, or None.

    `battle` is the loop's own knowledge that a battle is on: an unnamed frame there is
    the animation the loop is waiting out. `record` is the step's observation; when it
    only names its frame, the frame's own record is read from `directory`.
    """
    if page not in (None, 'UNKNOWN', 'UNKNOWN_DIALOG'):
        return None
    if battle:
        return BATTLE_ANIMATION
    if not isinstance(record, dict):
        return None
    if 'ocr' not in record and directory is not None and record.get('frame'):
        import json
        from pathlib import Path
        name = Path(str(record['frame'])).stem
        try:
            record = json.loads((Path(directory) / (name + '.json')).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None
    if not isinstance(record, dict) or 'ocr' not in record:
        return None
    from .vision import Text
    size = tuple(record.get('size') or (1920, 1080))
    try:
        texts = [Text(item['text'], tuple(item['box']), item['score']) for item in record.get('ocr') or []]
    except (KeyError, TypeError):
        return None
    return hint(texts, size)
