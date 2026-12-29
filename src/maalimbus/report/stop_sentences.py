"""The one line a player reads when a task ends.

A task used to end on "已停止: <internal reason>; ; inputs=0; 证据=<absolute path>": 118 of
the 122 literal stop reasons had no sentence a player could read (counted 2026-12-20).
Here every ending is one line: the task's own name, what happened, how far it got and how
long it took, what to do next, and in brackets the run and the reason code a bug report
needs. `run.log` and `events.jsonl` keep the rest.

A reason is looked up by its own name, then by its family (a shop, a gift, a payout),
then by its class (`pages.kind_of`), so a reason nobody has worded yet still says
something true. Sentences claim only what the result records: "could not be confirmed"
for an input whose effect was not read, never "bought" or "failed".
"""
from __future__ import annotations

import json
import re

from ..common.runtime_paths import ROOT

ZH, EN = 0, 1

#: What to do next, in both languages. `again` and `look` differ between the Mirror task,
#: which goes on inside the same run, and every other task.
NEXT = {
    'again': ('再运行一次这个任务就行。', 'Run this task again.'),
    'again_mirror': ('再点一次「开始任务」，会从现在的位置接着打。',
                     'Press Start Tasks again and it goes on from where it is.'),
    'look': ('看一眼游戏画面，没有卡住的话再运行一次这个任务。',
             'Look at the game; if it is not stuck, run this task again.'),
    'look_mirror': ('看一眼游戏画面，没有卡住的话再点一次「开始任务」，会接着打。',
                    'Look at the game; if it is not stuck, press Start Tasks again and it goes on.'),
    'check': ('先在游戏里看一眼这一步有没有生效，再开始；如果又停在这里，请带着方括号里的代码提 ISSUE。',
              'Check in the game whether that step took effect before you start again; if it stops here '
              'again, open an issue with the code in brackets.'),
    'paid': ('先在游戏里看一眼奖励有没有到账，再开始；如果又停在这里，请带着方括号里的代码提 ISSUE。',
             'Check in the game whether the rewards arrived before you start again; if it stops here '
             'again, open an issue with the code in brackets.'),
    'by_hand': ('请在游戏里自己做完这一步，再点一次「开始任务」，会接着打。',
                'Do this step in the game yourself, then press Start Tasks again and it goes on.'),
    'report': ('再开始一次；如果又停在这里，请带着方括号里的代码提 ISSUE。',
               'Start it again; if it stops here again, open an issue with the code in brackets.'),
    'reopen': ('请把游戏关掉重开，再点「开始任务」。', 'Close the game, open it again and press Start Tasks.'),
    'emulator': ('请看一眼模拟器是不是卡住或关掉了，再点「开始任务」。',
                 'See whether the emulator is stuck or closed, then press Start Tasks.'),
    'connection': ('请检查连接设置，再点「开始任务」。', 'Check the connection settings, then press Start Tasks.'),
    'settings': ('请按这条提示改好设置，再点「开始任务」。', 'Change the setting it names, then press Start Tasks.'),
    None: ('', ''),
}

#: reason -> (what happened, in Chinese; in English; the key of what to do next).
SENTENCES = {
    # the page could not be read, or did not answer
    'the_page_read_did_not_come_back_inside_its_window': (
        '截图或识别一直没有返回，多半是模拟器卡住或太慢', 'the screenshot did not come back; the emulator is '
        'probably stuck or very slow', 'look'),
    'page_unreadable_after_waiting': (
        '等了很久，画面还是认不出来', 'the screen could not be recognised even after a long wait', 'look'),
    'the_battle_stayed_unreadable': (
        '战斗画面一直认不出来', 'the battle screen could not be recognised', 'look'),
    'the_battle_animation_never_returned_to_the_board': (
        '战斗动画之后一直没有回到战斗画面', 'the battle board never came back after the animation', 'look'),
    'the_screen_never_changed_and_no_input_was_sent': (
        '画面一直没有变化，也没有程序能按的东西', 'the screen never changed and there was nothing to press', 'look'),
    'the_loop_waited_without_a_new_page': (
        '等了很久也没有等到新的画面', 'no new screen came even after a long wait', 'look'),
    'the_emulator_stopped_producing_new_frames': (
        '模拟器不再送出新的画面', 'the emulator stopped sending new frames', 'emulator'),
    'the_loading_screen_never_left': (
        '加载画面一直没有结束', 'the loading screen never ended', 'reopen'),
    'the_submitted_turn_never_showed_a_page': (
        '战斗回合提交之后，一直没有等到下一个画面', 'no screen followed the battle turn that was submitted', 'look'),
    'an_intent_was_sent_and_the_page_never_answered': (
        '点了之后画面一直没有回应', 'the screen never answered the last tap', 'look'),
    'the_map_header_was_read_but_the_theme_pack_was_not': (
        '地图上读到了层数，但没读到主题包的名字', 'the map showed the floor but the theme pack could not be read', 'look'),
    'unexpected_successor': (
        '点了之后画面没有按预期变化，游戏可能没有收到这次点击',
        'the screen did not change as expected after a tap; the game may not have received it', 'look'),
    'click_was_swallowed_by_the_game': (
        '游戏没有收到点击', 'the game did not receive the tap', 'look'),
    'the_same_plan_repeated': (
        '在同一个画面反复做同一件事，没有进展', 'the same step was repeated on the same screen without progress', 'look'),
    'the_exempt_input_repeated_without_progress': (
        '在同一个画面反复操作，没有进展', 'the same screen was pressed again and again without progress', 'look'),
    'page_is_observe_only': (
        '停在一个程序不会操作的画面', 'it stopped on a screen the program has no step for', 'by_hand'),
    'observe_only': (
        '这次设置的是只看不点，没有操作游戏', 'this task is set to observe only, so nothing was pressed', None),
    'the_budget_could_not_pay_for_another_step': (
        '这个任务的时间用完了', 'this task used up its time', 'again'),
    'loop_deadline_exceeded': (
        '这个任务的时间用完了', 'this task used up its time', 'again'),
    'the_task_raised_before_the_next_input': (
        '读取画面或点击时出了错', 'reading the screen or pressing it failed', 'look'),
    'window_steps_passed': (
        '没有走到预定的画面就停了', 'it ended before the screen it was heading for', 'look'),
    'native_input_completion_unproven': (
        '有一次点击不知道送到了没有，程序没有再点第二次',
        'it is not known whether one tap arrived, and the program did not press it twice', 'check'),
    # the map and the packs
    'no_candidate_node_observed': (
        '地图上没有读到能走的节点', 'no node that can be entered was read on the map', 'look'),
    'map_click_opened_no_panel': (
        '点了地图上的节点，没有反应', 'the map node did not answer the tap', 'look'),
    'the_map_click_did_not_move_the_run': (
        '点了地图上的节点，没有反应', 'the map node did not answer the tap', 'look'),
    'map_resume_did_not_restore_navigation': (
        '点了继续探索之后，地图没有恢复', 'the map did not come back after the exploration was resumed', 'look'),
    'theme_candidates_profile_or_floor_not_proven': (
        '主题包选择页没有读清', 'the theme pack page could not be read clearly', 'look'),
    # battles
    'battle_progress_stalled': (
        '这场战斗很久没有进展', 'this battle made no progress for a long time', 'look'),
    'defeat_retries_exhausted': (
        '这一战全灭，重试次数也用完了', 'this battle was lost and its retries are used up',
        ('想让程序自己结束这一局，把「全灭且重试用完之后」改成「结束这一局」；也可以在游戏里自己处理，再点「开始任务」。',
         'To let the program end such a run, set "After a wipe with the retries used up" to "End the run"; or deal '
         'with it in the game and press Start Tasks.')),
    'deployment_order_digits_incomplete_after_retries': (
        '编队页上的出战编号没有读全', 'the numbers on the team page could not all be read', 'look'),
    # the shop
    'Unique high-confidence shop currency not proven': (
        '商店里读不清还有多少金币', 'the coins on hand could not be read in the shop', 'look'),
    'shop_purchase_balance_unreadable': (
        '商店里读不清还有多少金币', 'the coins on hand could not be read in the shop', 'check'),
    'Fresh refresh currency delta and complete changed shelf not proven': (
        '在商店点了刷新，但没能确认有没有刷新成功', 'the shop was refreshed but that could not be confirmed', 'check'),
    'shop_refresh_delta_unproven': (
        '在商店点了刷新，但没能确认有没有刷新成功', 'the shop was refreshed but that could not be confirmed', 'check'),
    'shop_skill_receipt_successor_not_proven': (
        '在商店换了技能，但没能确认有没有换成', 'a skill was replaced in the shop but that could not be confirmed', 'check'),
    'shop_could_not_be_left': (
        '按了几次离开，还是停在商店里', 'Leave was pressed several times and the shop is still open',
        ('请在游戏里自己离开商店，再点一次「开始任务」，会接着打。',
         'Leave the shop in the game yourself, then press Start Tasks again and it goes on.')),
    # gifts
    'configured_initial_gift_not_offered': (
        '设置里要的初始藏品，这次没有出现', 'the initial gift chosen in the settings was not offered',
        ('请换一个「初始藏品体系」，再点「开始任务」。', 'Choose another "Initial gift system", then press Start Tasks.')),
    'floor_gift_enemy_trial_not_unique': (
        '藏品卡上的试炼文字没有读清，没有替你选', 'the trial on a gift card could not be read, so nothing was chosen', 'by_hand'),
    'floor_gift_title_not_unique': (
        '藏品卡上的名字没有读清，没有替你选', 'the name on a gift card could not be read, so nothing was chosen', 'by_hand'),
    'single_free_gift_trial_or_cost_present': (
        '这张藏品带着试炼或代价，没有替你选', 'this gift comes with a trial or a cost, so it was not chosen', 'by_hand'),
    'three_free_gift_trial_or_cost_present': (
        '这几张藏品带着试炼或代价，没有替你选', 'these gifts come with a trial or a cost, so none was chosen', 'by_hand'),
    'single_free_gift_identity_or_controls_missing': (
        '这张藏品的名字或按钮没有读清，没有替你选', 'this gift or its buttons could not be read, so it was not chosen', 'by_hand'),
    'three_free_gift_outline_ambiguous': (
        '这几张藏品分不清，没有替你选', 'these gifts could not be told apart, so none was chosen', 'by_hand'),
    'floor_gift_previous_transaction_unresolved': (
        '上一次选藏品没有核对清楚，没有再替你选', 'the last gift choice was never confirmed, so no other was made', 'by_hand'),
    'floor_gift_selected_without_scoped_evidence': (
        '有一张藏品已经选中，但不是这次选的，没有继续按确认',
        'a gift is already selected but not by this task, so it was not confirmed', 'by_hand'),
    # rewards
    'completed_mirror_run_required': (
        '没有一局等着领奖的镜牢', 'no finished Mirror run is waiting for its rewards', None),
    'reward_claim_existing_transaction_requires_reconciliation': (
        '上一次领奖没有核对清楚，没有再点领取', 'an earlier claim was never confirmed, so Claim was not pressed again', 'paid'),
    'Fresh currency/cost/weekly offer differs': (
        '领奖页上的价格和刚才读到的不一样，没有点领取', 'the price on the reward page changed, so Claim was not pressed', 'look'),
    'reward_claim_over_budget': (
        '领奖花的模块超过了这一局的上限', 'the claim cost more modules than this run may spend', 'paid'),
    'reward_module_budget_pending': (
        '按设置，通关后不替你领奖励，停在奖励页', 'the settings say not to claim after a clear, so it stopped on the reward page',
        ('想让程序领，把「通关后领取奖励」改成「领取」；或者在游戏里自己领，再点「开始任务」。',
         'To let the program claim, set "Claim rewards after a clear" to "Claim"; or claim in the game yourself '
         'and press Start Tasks.')),
    'lost_run_claim_not_chosen': (
        '这一局没打完就结束了；按设置不领这种局，停在奖励页',
        'this run ended before it was cleared; the settings say not to claim such a run, so it stopped on the reward page',
        ('想让程序领，把「没打完就结束的局（输了）」改成「也领取」；或者在游戏里自己处理，再点「开始任务」。',
         'To let the program claim it, set "A run that ended before the dungeon was cleared (lost)" to "Claim it too"; '
         'or deal with it in the game and press Start Tasks.')),
    'not_enough_enkephalin_modules_for_the_payout': (
        '这一局已经通关，但模块不够领奖；游戏没有扣任何东西，奖励还在',
        'this run is cleared but there are too few modules to claim it; the game charged nothing and the rewards wait',
        ('攒够模块后再运行一次就会领。', 'Run it again once you have the modules.')),
    # starting the game, the server, the login
    'launch_foreground_not_proven': (
        '启动指令发出去了，但游戏一直没有出现在模拟器最前面',
        'the start was sent but the game never came to the front of the emulator',
        ('看一眼模拟器现在的画面，或者自己点开游戏，再点「开始任务」。',
         'Look at the emulator, or open the game yourself, then press Start Tasks.')),
    'launch_foreground_not_readable': (
        '启动指令发出去了，但模拟器一直没有应答', 'the start was sent but the emulator never answered',
        ('等模拟器开完机，再点「开始任务」。', 'Wait until the emulator has finished starting, then press Start Tasks.')),
    'open_game_refused': (
        '游戏没有启动：模拟器没有接受启动指令，或者连接的不是安卓模拟器',
        'the game was not started: the emulator did not take the order, or it is not an Android emulator', 'connection'),
    'game_did_not_start': (
        '游戏没有启动成功', 'the game did not start', 'emulator'),
    'login_start_did_not_change_after_two_attempts': (
        '点了标题画面，游戏一直没有进去', 'the title screen was tapped but the game never went on', 'reopen'),
    'login_response_not_observed_before_deadline': (
        '点了标题画面，等了很久也没有进到大厅', 'the main screen never came after the title screen', 'reopen'),
    'Actual controller identity failed': (
        '连接的模拟器里，现在最前面的不是游戏', 'the game is not in front on the connected emulator',
        ('请先运行「打开游戏」，再运行这个任务。', 'Run "Open game" first, then this task.')),
    'local_game_assets_missing': (
        '识别图还没准备好', 'the recognition pictures are not in place yet',
        ('请先运行「准备识别图」，再运行这个任务。', 'Run "Prepare recognition pictures" first, then this task.')),
    'Actual Windows game identity failed': (
        '没有找到 Windows 版的游戏窗口', 'the Windows game window was not found',
        ('请先打开游戏，再运行这个任务。', 'Open the game first, then run this task.')),
    'another_controller_owns_game': (
        '另一个 MaaLCB 正在操作这个游戏，这里没有动手', 'another MaaLCB is working on this game, so nothing was pressed here',
        ('请先停掉另一个，再点「开始任务」。', 'Stop the other one first, then press Start Tasks.')),
    # the program itself
    'mirror_settings_rejected': (
        '镜牢的设置没能用上，没有操作游戏', 'the Mirror settings could not be applied, so nothing was pressed', 'settings'),
    'mirror_loop_failed': (
        '程序自己出了错', 'the program itself failed', 'report'),
    'task_stopped_by_an_error': (
        '程序自己出了错', 'the program itself failed', 'report'),
    'task_page_policy_not_implemented': (
        '程序里没有这个任务的做法', 'the program has no steps for this task', None),
    # Luxcavation
    'lux_battle_not_won': (
        '这一场没有打赢', 'the stage was not won', None),
    'lux_saved_team_not_found': (
        '设置里选的队伍没有保存过', 'the team chosen in the settings was never saved', 'settings'),
    'lux_saved_team_not_reachable_on_the_team_page': (
        '在编队页上没有找到设置里选的队伍', 'the team chosen in the settings was not found on the team page',
        ('请确认游戏里有这个编号的队伍，再运行一次。', 'See that the game has a team with that number, then run it again.')),
    'not_enough_enkephalin_modules_for_the_stage': (
        '模块不够打这一关', 'there are too few modules for this stage',
        ('先用「体力兑换模块」换一些，再运行一次。', 'Get some with "Assemble Enkephalin Modules", then run it again.')),
    # small daily tasks
    'daily_page_not_recognised': (
        '停在这个任务不认识的页面', 'it stopped on a screen this task does not know',
        ('请把游戏回到大厅，再运行一次。', 'Go back to the main screen in the game, then run it again.')),
    'a_lit_mission_row_stayed_lit_after_two_presses': (
        '有一条任务奖励点了两次还亮着', 'one mission reward stayed lit after two presses', 'look'),
    # recognition pictures
    'lix_bitmaps_incomplete': (
        '识别图没有全部准备好', 'not every recognition picture is ready',
        ('检查网络后再运行一次，已经有的不会重新下载。', 'Check the network and run it again; what is there is not downloaded twice.')),
    # the device tasks and the order reader: in Chinese they word their own result, with
    # the names and numbers they read (`message`)
    'emulator_not_remembered': (None, 'this emulator is not remembered yet',
                                ('', 'Run "Detect and remember the emulator" once.')),
    'game_still_in_front_after_stop': (None, 'the game was told to close but is still in front', 'look'),
    'game_close_not_read': (None, 'the game was told to close but the emulator did not answer', 'emulator'),
    'emulator_has_no_remembered_way_to_close': (None, 'this emulator cannot be closed by the program', None),
    'emulator_manager_missing': (None, 'the remembered emulator program was not found',
                                 ('', 'Run "Detect and remember the emulator" again.')),
    'emulator_manager_refused_shutdown': (None, 'the emulator did not accept the request to close', None),
    'emulator_still_answers_after_shutdown': (None, 'the emulator was told to close but still answers', None),
    'device_task_refused': (None, 'it was not carried out', 'connection'),
    'team_order_cards_not_visible': (None, 'no numbered cards were read', (
        '', 'Open the team page in the game (twelve cards with their numbers), then run it again.')),
    'team_order_numbers_unread': (None, 'the numbers on the cards could not all be read', 'again'),
    'team_order_team_number_unread': (None, 'it is not known which team this page shows', (
        '', 'Open the team page outside Mirror Dungeon (with the TEAMS list), then run it again.')),
    'team_orders_read_but_not_written': (
        '出战顺序读到了，但没能写进设置', 'the orders were read but could not be put into the settings',
        ('请把上面列出的每一行粘贴到对应队伍的「出战顺序」。', "Paste each line listed above into that team's deployment order.")),
}

#: How a task that did what it was asked to ends, where no module words it itself.
DONE = {
    'game_already_foreground': ('游戏已经开着', 'the game is already open'),
    'game_foreground_after_native_launch': ('游戏已启动', 'the game was started'),
    'game_foreground_after_recovery': ('第一次没有启动成功，重新启动后游戏已打开',
                                       'the first start did not work; the game is open after a second one'),
    'existing_windows_game_verified': ('已找到打开的 Windows 版游戏', 'the open Windows game was found'),
    'lix_bitmaps_in_place': ('识别图已经准备好', 'the recognition pictures are ready'),
    'mirror_schedule_done_today': ('今天的局数已经打完，没有操作游戏', "today's runs are done, so nothing was pressed"),
    'mirror_not_scheduled_today': ('今天不在选好的日子里，没有操作游戏',
                                   'today is not one of the chosen days, so nothing was pressed'),
    'mirror_payout_and_home_verified': ('通关奖励已领取，回到了大厅', 'the rewards were claimed and the main screen is back'),
    'lost_run_payout_and_home_verified': ('没打完的这一局的奖励已领取，回到了大厅；不计入完成局数',
                                          'the rewards of the lost run were claimed; it is not counted as a finished run'),
    'stop_page_reached': ('走到了指定的画面', 'it reached the screen it was sent to'),
    'lux_done_today': ('今天已经打过，按日程不再重复', 'already done today, so it was not repeated'),
    'emulator_remembered': (None, 'the emulator is remembered'),
    'emulator_address_remembered_without_a_way_to_start_it': (
        None, 'the address is remembered, but the program cannot start or close this emulator'),
    'game_closed': (None, 'the game is closed'),
    'emulator_closed': (None, 'the emulator is closed'),
    'emulator_already_closed': (None, 'the emulator was closed already'),
    'team_orders_written_to_settings': ('出战顺序都读到了，已写进设置', 'every order was read and written into the settings'),
    'team_orders_partly_read': ('读到的出战顺序已写进设置，有几支队伍没有读到',
                                'the orders that were read are in the settings; some teams could not be read'),
}

#: Reasons that share a situation, tried in this order when the name itself has no sentence.
FAMILIES = (
    (r'^evidence_capacity', ('硬盘空间或截图的检查没有通过，没有再操作游戏',
                             'the check of disk space and screenshots failed, so nothing more was pressed',
                             ('请看一眼硬盘剩余空间，再点「开始任务」。', 'Check the free disk space, then press Start Tasks.'))),
    (r'claim_(family|scope)|[Rr]eward|[Rr]eceipt (caption|frame|numbers)|[Pp]ayout|[Bb]ookkeeping|[Cc]laim|'
     r'^(Actual|Pass|Stored) .*(receipt|bonus|confirmation|currency)|pass popup|missing modules|lost run',
     ('领奖这一步没有核对清楚', 'the reward step could not be confirmed', 'paid')),
    (r'refresh', ('在商店点了刷新，但没能确认有没有刷新成功', 'the shop was refreshed but that could not be confirmed', 'check')),
    (r'purchase.*(delta|receipt|balance|unproven|not_verified)', (
        '在商店买了东西，但没能确认有没有买成', 'something was bought in the shop but that could not be confirmed',
        'check')),
    (r'[Ss]hop|[Pp]urchase', ('停在商店这一步，有一项内容没有核对上',
                              'it stopped in the shop because something there could not be confirmed', 'check')),
    (r'gift|grace', ('选藏品或星光的这一步，没能确认有没有生效', 'a gift or starlight choice could not be confirmed', 'check')),
    (r'[Dd]eployment|team_slot|formation', ('出战顺序没有核对上', 'the deployment order could not be confirmed', 'look')),
    (r'theme|hard_switch', ('主题包的这一步，没能确认有没有生效', 'the theme pack step could not be confirmed', 'look')),
    (r'^service_notice', ('游戏弹出了通知，没能把它关掉', 'the game showed a notice that could not be closed', 'by_hand')),
    (r'^lux_', ('采光的页面没有读清', 'the Luxcavation screen could not be read', 'again')),
    (r'^(daily|mail|charge|reward_notice)', ('这一步的画面或按钮没有读清，没有再按',
                                             'this screen or its buttons could not be read, so nothing more was pressed', 'again')),
    (r'controller|torn_down|binding|native_', ('和模拟器的连接中断了', 'the connection to the emulator was lost', 'emulator')),
    (r'^map_|^the_map_|navigation', ('地图上的这一步没有走通', 'a step on the map did not work', 'look')),
    (r'battle|turn', ('战斗没有按预期进行', 'the battle did not go on as expected', 'look')),
)

#: The last word before the general sentence: one per class of `pages.REFUSAL_KINDS`.
KINDS = {
    'missing_control': ('画面上没有找到要按的按钮', 'the button it needed was not on the screen', 'look'),
    'no_candidate': ('画面上没有读到可以选的东西', 'nothing to choose was read on the screen', 'look'),
    'attempts_exhausted': ('试了几次都没有成功', 'several tries did not work', 'look'),
    'unreadable_text': ('画面没有读清', 'the screen could not be read clearly', 'look'),
    'bad_saved_state': ('程序的记录和游戏画面对不上，没有再按', 'the saved record and the game disagree, so nothing more was pressed', 'check'),
    'refused_by_policy': ('按规则停在这里，没有再按', 'it stopped here on purpose and pressed nothing more', 'report'),
}
GENERAL = ('遇到了没有预料到的情况', 'something unexpected happened', 'report')
STOPPED = ('按你的停止请求结束，不是出错', 'you pressed Stop; this is not an error')

#: Reasons whose own error text tells the player something the sentence cannot.
WITH_ERROR = frozenset((
    'mirror_settings_rejected', 'another_controller_owns_game', 'mirror_loop_failed', 'task_stopped_by_an_error',
    'open_game_refused', 'device_task_refused', 'lux_saved_team_not_found', 'the_task_raised_before_the_next_input'))
#: Endings the task itself counts as normal although its result did not pass.
NORMAL = frozenset(('not_enough_enkephalin_modules_for_the_payout',))

#: A task shorter than this says nothing about its length.
SHORT_SECONDS = 5

#: Task names with no entry of their own in the player's list.
NAMES = {'rewards': ('领取镜牢奖励', 'Claim Mirror rewards')}
_LABELS = {}


def label(key, language='zh'):
    """A text of the player's own interface (assets/i18n), or None when it has none."""
    if language not in _LABELS:
        path = ROOT / 'assets' / 'i18n' / ('zh_cn.json' if language == 'zh' else 'en_us.json')
        try:
            _LABELS[language] = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            _LABELS[language] = {}
    return _LABELS[language].get(key)


def task_name(task, language='zh'):
    """The task as the player's list names it, without the remark in brackets."""
    text = label('main_%s' % task, language)
    if text is None:
        text = NAMES.get(task, ('任务', 'Task'))[ZH if language == 'zh' else EN]
    return re.sub(r'\s*[（(].*?[）)]\s*$', '', text)


def duration(seconds, language='zh'):
    """`2 小时 5 分`, `41 分钟`, `35 秒`; one unit below an hour, as a person says it."""
    seconds = max(0, int(round(seconds)))
    if seconds < 90:
        return ('%d 秒' if language == 'zh' else '%d s') % seconds
    minutes = int(round(seconds / 60))
    if minutes < 60:
        return ('%d 分钟' if language == 'zh' else '%d min') % minutes
    return ('%d 小时 %d 分' if language == 'zh' else '%d h %d min') % divmod(minutes, 60)


def scrub(text, limit=160):
    """The first line of an error without folders: a path keeps only its file name."""
    text = (str(text or '').strip().splitlines() or [''])[0]
    root = r'(?:[A-Za-z]:[\\/]+|\\\\+|(?<![\w.:/])/(?=\w+/))'
    text = re.sub(r'''(['"])''' + root + r'''(?:[^'"]*[\\/])?([^'"\\/]*)\1''', r'\2', text)
    text = re.sub(root + r'''(?:[^\\/\n'"，。；;]*[\\/]+)*([^\\/\s'"，。；;,]*)''', r'\1', text)
    return re.sub(r'\s{2,}', ' ', text).strip(' ;；.。')[:limit]


def code(reason):
    """The reason as a bug report quotes it: the name, without the numbers after a colon."""
    text = str(reason or 'no_reason_recorded')
    if re.match(r'^[A-Za-z0-9_]+:', text):
        text = text.split(':', 1)[0]
    return scrub(text, 90)


def sentence(reason):
    """`(zh, en, next)` for a reason that ended a task without its goal."""
    from ..screen.pages import kind_of
    name = str(reason or '').split(':', 1)[0] if re.match(r'^[A-Za-z0-9_]+:', str(reason or '')) else str(reason or '')
    if name in SENTENCES:
        return SENTENCES[name]
    for pattern, row in FAMILIES:
        if re.search(pattern, name):
            return row
    return KINDS.get(kind_of(reason=name), GENERAL)


def _next(key, task, side):
    if task == 'mirror' and key in ('again', 'look'):
        key += '_mirror'
    if task not in ('mirror', None) and key == 'by_hand':
        key = 'look'
    return (key if isinstance(key, tuple) else NEXT[key])[side]


def _runs(result, side):
    """How many complete runs this start delivered, or None when the task counts none."""
    runs = result.get('verified_runs') or {}
    done, target = runs.get('completed'), int(runs.get('target') or 0)
    if type(done) is not int:
        return None
    if target > 1:
        return ('打完并领奖 %d/%d 局', '%d of %d runs finished and paid')[side] % (done, target)
    if done and not target:
        return ('打完并领奖 %d 局', '%d runs finished and paid')[side] % done
    return None


def _done(result, side):
    """What a passed task did; the module that words its own success is asked first."""
    from ..daily import daily_tasks
    reason, language = result.get('reason'), 'zh' if side == ZH else 'en'
    if reason in daily_tasks.SAY:
        return daily_tasks.say(result, language)
    if reason == 'lux_stage_cleared':
        fights = int(result.get('battles') or 1)
        return (('已通关（连续 %d 场），记入今天' % fights, 'cleared (%d battles in a row) and booked for today' % fights)
                if fights > 1 else ('已通关，记入今天', 'cleared and booked for today'))[side]
    runs = result.get('verified_runs') or {}
    done, target = runs.get('completed'), int(runs.get('target') or 0)
    if type(done) is int and done and done >= target:
        return (('%d 局都打完并领了奖励' % done, 'all %d runs are finished and paid' % done) if done > 1 else
                ('这一局打完并领了奖励', 'the run is finished and paid'))[side]
    if type(done) is int:
        return ('这次的步数用完了', 'this start used up its steps')[side]
    row = DONE.get(reason)
    if row is None or row[side] is None:
        return (scrub(result.get('message'), 1200) if side == ZH else '') or ('做完了', 'done')[side]
    return row[side]


def ending(result, task, seconds=None, language='zh', run=None, floor=None):
    """The whole line for one ended task.

    `task` is the internal task name, `seconds` how long it ran, `run` the run folder's
    name and `floor` the one the log saw last; what is unknown is left out, not guessed.
    """
    from ..daily import daily_tasks, stamina_watch
    side = ZH if language == 'zh' else EN
    language = 'zh' if side == ZH else 'en'
    reason = result.get('reason') or result.get('error')
    stopped = bool(result.get('stopped_on_request')) or reason == 'stop_requested'
    passed = bool(result.get('passed')) or reason in NORMAL
    after = ''
    if stopped:
        what = STOPPED[side]
        after = _next('again', task, side) if task == 'mirror' else ''
    elif task == 'stamina_watch' and (passed or reason in daily_tasks.SAY):
        what = stamina_watch.say(result, language).removeprefix('体力看守：')
    elif result.get('passed'):
        what = _done(result, side)
        after = stamina_watch.next_visit(result.get('watch'), language) if (result.get('watch') or {}).get('moved') else ''
    elif reason in daily_tasks.SAY:
        what = daily_tasks.say(result, language)      # maintenance, a client update
    else:
        row = sentence(reason)
        # A task that words its own failure (the device, the team orders) says more than
        # a class of reasons can, and what to do is part of it. Those texts are Chinese.
        own = scrub(result.get('message'), 1200) if side == ZH and SENTENCES.get(reason, (None,))[0] is None else ''
        what = own or row[side] or GENERAL[side]
        after = '' if own else _next(row[2], task, side)
        detail = result.get('stop_detail') or {}
        if detail.get('item') and detail.get('pending_kind') == 'purchase':
            what += ('（%s，%s 金币）' if side == ZH else ' (%s, %s coins)') % (detail['item'], detail.get('price'))
        error = scrub(result.get('error'))
        if error and (reason in WITH_ERROR or str(reason).startswith('evidence_capacity') or row is GENERAL):
            if side == ZH or not re.search('[\u3000-\u9fff\uff00-\uffef]', error):
                what += ('：%s' if side == ZH else ': %s') % error
        if task == 'stamina_watch':
            after = stamina_watch.next_visit(result.get('schedule'), language) or after
    if result.get('restart_failed'):
        what = what.strip().rstrip('。.;；') + ('；重开游戏也没有成功，游戏现在可能是关着的' if side == ZH else
                                               '; restarting the game did not work either, so it may be closed now')
    facts = []
    if not result.get('passed'):
        floor = (result.get('stop_detail') or {}).get('floor') or floor
        if floor:
            facts.append(('停在第 %s 层', 'on floor %s')[side] % floor)
        runs = _runs(result, side)
        if runs:
            facts.append(runs)
    if seconds is not None and seconds >= SHORT_SECONDS:
        facts.append(('用时 %s', 'took %s')[side] % duration(seconds, language))
    how = (('完成', 'done') if passed and not stopped else ('已停下', 'stopped') if stopped else
           ('没有完成', 'not finished'))[side]
    tag = code(reason) if run is None else '%s · %s' % (run, code(reason))
    parts = [what.strip().rstrip('。.;；'), ('，' if side == ZH else ', ').join(facts), after]
    if side == ZH:
        body = ''.join(part.rstrip('。') + '。' for part in parts if part)
        return '%s · %s：%s［%s］' % (task_name(task, language), how, body, tag)
    body = ' '.join(part[:1].upper() + part[1:].rstrip('.') + '.' for part in parts if part)
    return '%s · %s: %s [%s]' % (task_name(task, language), how, body, tag)


def skipped(task, failed, language='zh', hint=False):
    """The line of a task the player's own setting skips after an earlier one failed.

    `hint` adds where that setting is; it is said once for a list, not for every task.
    """
    side = ZH if language == 'zh' else EN
    known = failed not in (None, '', 'unknown')
    text = ('%s · 跳过：前面的%s没有完成。' if side == ZH else '%s · skipped: %s before it did not finish.') % (
        task_name(task, language),
        (('「%s」' if side == ZH else '"%s"') % task_name(failed, language)) if known else ('任务', 'a task')[side])
    names = [label(key, language) for key in ('global_task_failure', 'global_task_failure_continue')]
    if hint and all(names):
        text += ('想让后面的任务照常做，把设置里的「%s」改成「%s」。' if side == ZH else
                 ' To run the later tasks anyway, set "%s" to "%s" in the settings.') % tuple(names)
    return text
