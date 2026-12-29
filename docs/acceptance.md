## Public build, cold start to the floor 1 map (2026-11-21 UTC)

The first live run of the public tree. The desktop app was assembled from a clone of the public repository with locally imported game assets (`dd3b3c2` for the first run below, `781c564` for the other two), and driven through the headless entry with the frozen Agent on the MuMu ADB controller. The emulator was not running when this started.

Accepted by these runs:

- **Emulator pretask.** The frozen Agent, called as MXU calls a pretask (`--pretask launch_emulator` with the option JSON), started the emulator instance through the emulator's own manager program and returned `emulator_reachable_after_launch` after 10.3 s. A separate read then showed Android booted and the launcher in front.
- **Open game.** `OpenGameTask` in the packaged pipeline started the game and proved the foreground on the first start (`game_foreground_after_native_launch`). The one-time repair was not needed and so was not exercised.
- **Cold start to the dungeon.** Run `packaged-mirror-20261121-131525` went from the title through login, HOME, Drive, the Mirror entry, the entry confirmation and the team page to the grace page, and bought cards 2 and 4 with the balance read as 60, 50 and 30.
- **Zero balance.** The third purchase spent the remaining 30. The balance then read only as a weak lone zero and the run stopped with `Grace purchase successor balance not proven` after 9 inputs. With the rule that a lone zero stands where the books expect zero, run `packaged-mirror-20261121-140432` booked that purchase from the retained intent without input (`grace_purchase_recovered`, card 5, cost 30, available 0).
- **Floor 1 play.** The same run confirmed the graces, took the initial gifts with their receipts, declined the gift search, chose a theme pack, entered floor 1 and won two battles: 47 inputs, ended by its time bound. Run `packaged-mirror-20261121-141507` won two more battles and took a reward card and its gift receipt.

Not accepted by these runs: a floor clear, a completed run and a payout. No Claim was sent; the reward budget stayed scoped to the previous run. A start from MXU's own window, the pretask run by MXU itself and the open-game repair path were not observed.

Found by these runs: on the floor 1 map the party stood one step before a node of the shop kind, drawn without a badge under it. Seven node clicks were not taken and the node reader returned no candidate. The run left and resumed the exploration as its recovery prescribes, still found no candidate, and stopped with `map_resume_did_not_restore_navigation` after 42 inputs. The dungeon run is still active in the game and in the ledger. This is the map reader's limit, not a missing asset: every local asset group was present.

## Floor 5 cleared from MXU Start; payout offer above the saved cap (2026-11-21 UTC)

Installed `b112566`, started from MXU's Start button on the MuMu ADB controller, continued the same Team2 hard run from the floor 5 map: boss node, 11 turns, victory. The ledger holds floors 1–5 and the final victory, both bound to the 100% summary page `frame-0267` of run `pi-20261120-193352`. 49 inputs, 13 min 07 s, no capacity stop.

Accepted by this run: the floor 5 clear and final victory through the normal GUI entry, and the storage reminder replacing the 3 GB block.

Not accepted by this run: the payout. The task stopped at the reward dialog with `reward_module_budget_pending` and sent no Claim. The dialog read weekly bonuses 3/3 on and a cost of 18 modules, while the budget options stop at 6. The receipt, the independent return to HOME and the rotation are still open, and one GUI start carrying a run from entry to payout has not been observed.

Found by this run: 13 of the 49 inputs had no basis. Seven combat animation frames were read as the guide book because OCR joined the units' status counts into a digit token inside the book's dot band; each sent a click to the book's header corner, and six re-armed the once-per-battle speed toggle. The source rule now needs a dot row to be at least 80% ring glyphs (five measured counter-examples in `tests/test_overlay_vision.py`); the installed build does not have it yet. The battle also stored 269 originals, about 389 MB, taking the project directory to about 3.40 GB.

**Payout, later the same day.** The user chose in chat to claim the offer in full: 18 modules with weekly bonuses 3/3, written as this run's budget. After the source learned the measured two-digit offer, the Agent was rebuilt from the clean commit `a2546a0` and read the live dialog as 18 modules, weekly 3, with no input. MXU did not open on this launch (a Windows security prompt held it), so the same installed Agent ran through `tools/verify_packaged_mirror_loop.py`.

Accepted: run `packaged-mirror-20261120-205012` sent Claim, Confirm, the receipt acknowledgement and the pass acknowledgement, each from its own proven frame; the receipt read 750 and the pass level 203. Run `packaged-mirror-20261120-205246` then audited the four reports and originals at HOME with zero inputs and recorded `reward_received` and `entry_returned`. The ledger holds three completed runs and no active run.

Not accepted: the payout in one pass (the executor stopped on the loader before HOME; fixed and installed with `5c57e55`, not yet exercised live), the same chain started from the MXU window, multi-team rotation (the queue holds one team), and the module balance delta, which the reward pages do not display.

## Current battle/storage handoff repair

Adjacent lifecycle correction implemented before installation: independently named nonbattle/nonloading pages clear the prior fight progress/blind counters. UNKNOWN, LOADING, BATTLE_TIP and BATTLE_PLANNING preserve fight ownership; a normal planning observation still counts once and may stall.314related pass/93historical skips/61.31s/ownexit0. Eleven added cases: first five original-event/storage cases, plus six page-lifetime variants; original HOME/MAP boundary counterexample2failed/3passed before correction. Loading was initially reset because it is named, not UNKNOWN; one negative caught this and the existing is_loading predicate now excludes it. Planning fixture was corrected to carry readable wave/turn and expect one normal count. Earlier full run was explicitly terminated incomplete at35percent/exit-1 for this necessary neighbouring fix, not counted green. Complete attempt4027passed/701skipped/1NAV-only Wiki failure/843.31s/ownexit1. Bilingual chapter3 navigation was restored to line3;73Wiki/privacy checks then passed82.51s/ownexit0. Runtime SHA remains identical to the complete attempt, XML11added runtime passes/0further runtime status losses; no second complete suite or all-green complete-attempt claim. Navigation checks should precede the long regression when inserting local views; route structure alone does not check chapter layout. Actual cleanf94661d Agent installed/terminalexit0;549source snapshot,13complete compiled identities/self-test and actual frozen Runner count/six synthetic boundaries passed. Frozen native cache/capacity retained-pixel replay and memory-staging/readback retained.106private/33canonical/19current originals unchanged. Source/frozen7210references/143archived reports match; launcher unchanged. build/battle-refresh-installed-verification.json. Closed exact-ZIP duplicate retirement12copies/3,487,105bytes retained all unique bytes, every packet and current originals, folder2,985,782,070bytes. Fresh readonly target127.0.0.1:16416 is online but foreground=com.hypergryph.arknights; normal Limbus continuation was not started and no controller/input/game switch was attempted. Availability question pending. build/battle-device-foreground-readonly-block.json. Actual installed f94661d counter repair remains unaccepted physically. Closed metadata maintenance then retired37older unselected duplicate copies/10,693,655bytes, with byte-exact existing ZIP members and unchanged source-reference projection/private/originals. Directory2,978,860,288bytes. Current selection and last two return packets stay raw; older closed packets may require hash-verified native-records.zip member extraction before historical workflow CLI reading. build/battle-refresh-closed-packet-retirement-verification.json and its durable manifest. No game images, pending, review queues or unique bytes were removed.  not GUIStart/whole-run/payout/rotation/model promotion/lost0048 recovery. Full attempt NAV-only failure and subsequent73passing Wiki checks remain separately recorded.

Source implemented: obsolete duplicate progress block removed; capacity_reobservations marks only unsent storage-refresh reads, so unchanged turn does not spend another stall round.274related pass/93historical skips/36.04s/ownexit0. Five new cases include original assigned-frame/native-event envelope→whole Runner→simulated START send, ordinary one-count/frozen stop, three-refresh bound, real turn reset and blind counter preservation. All five fail against the original04557e8 source. Initial replay harness missed native event fields and then the raw-frame reader strips frame names; both mistakes were corrected without changing original records or game guards. Final full XML/freeze/physical continuation remain next.

Actual installed de63542 run160101 sent MAX, a non-ready gold dial and WinRate; original frame8 shows assigned skills/START. Refresh-only admission discarded the pending submit and frame9 was freshly recorded, then battle_progress_stalled ended before input readmission. Thus refresh capture is physically observed, but its full post-refresh input chain is not accepted.19original files,106private/33canonical preserved in build/battle-refresh-live-outcome.json; folder2,983,506,218bytes. Mechanism review found the same HUD counter incremented by battle_progress and an obsolete inline block. Plan: one writer; storage-only refresh does not spend another unchanged-turn stall round. Normal frozen HUD still spends its original budget, changed turn still resets it, refresh count3/deadline/physical two-pair funding remain. Gold ring geometry alone is not assignment readiness; no unsupported visual threshold change. Source test/correction→full per-case XML→clean freeze→normal currentTeam2 continuous task. Whole run, paid receipt, model promotion and lost0048 remain open.

## Runtime checkpoint — staged observation and input credit

Actual installed970b8ed currentTeam2 reused deployment, reached BATTLE_HUD turn1 and selected MAX, two clicks total. Cold retirement/deferred progress physically passed. Next pre-input stop is joint allocation: used2,981,072,216 +26,048,902 -5,041,504reclaimable >3GB. Retained current pair986884bytes gives a sequential positive case at2,995,716,864 under unchanged input bounds. build/staged-credit-live-outcome.json preserves current key pairs/events,106private/33canonical.

Implement Wiki6#staged-observation-credit and Wiki5#capacity-credit-phases: one-read refresh credit has no input successor authority; independently fresh FrameRef then full two worst-case successor credit before the device call. Same producer bounds/3GB/pending/foreign/torn/stale guards. New source implemented,259related/9historical skips pass; shared cache/admission predicate and no repeated read-only phase. Retained actual pixel/Journal/pool/MaaDevice with replayed accounting: old joint refuses, new two refreshes then full2P funds, simulated click1/device0. build/staged-credit-retained-release-verification.json. Clean staged Agent installed and verified; current battle physical continuation next; whole-run and lost0048/two coverage gaps remain.

Stable-source full4017pass/701skip/559.98s/pytest ownexit0; XML nine added passes and no existing case status losses. Prior lost0048/two coverage gaps remain explicit. Clean freeze then current sameTeam2 physical battle continuation remain next.

Actual cleande63542 Agent installed terminalexit0;549source snapshot/13complete compiled identities/self-test,106private/33canonical/current originals unchanged. Actual installed PYZ recognition and capacity code execute retained-frame staged-credit replay: old joint refuses, two refreshes then full16,699,268bytes, simulated input1/device0. Prior frozen native_TEMP/memory-staging readback retained. Source/frozen7174references/143archived reports match; launcher unchanged, folder2,967,297,809bytes. build/staged-credit-installed-verification.json. Full4017pass/701skip/559.98s/ownexit0, XML9new passes/0old status loss. Next fresh page and normal sameTeam2 continuous physical task. Not GUIStart/whole-run/payout/rotation/model promotion or lost0048 recovery.

> Earlier records below keep their dated source/install/evidence scope.

## Runtime checkpoint — native compression staging peak

Actual installed9f2f3eb currentTeam2 PRE_BATTLE_TEAM invocation returned normally, zero inputs, on capacity peak. Native bootstrap/isolated native_temp first-use reproduction show compression scratch is inside the project before publication reservation. New bounded in-memory staging retains exact previous archive bytes/native IPC lifetime/full proof guards and3GB;242related/9historical skips pass. Stable-source full4008pass/701skip/553.97s/pytest ownexit0; per-case XML4new passes/0further status losses, earlier lost0048/two coverage gaps retained. Clean970b8ed installed and verified; physical continuation next. build/compression-peak-live-outcome.json and compression-peak-before-fix-reproduction.json.

Measured PNG batches are almost uncompressible; do not rely on them for headroom. Actual closed maintenance repacked all14,304Git objects with refs/index/worktree unchanged and fsck;34,689,035bytes freed, directory2,960,667,884bytes.106private/33canonical/current original pairs/events unchanged. No history pruning, game input, payout or pending reset. Whole run/receipt/rotation/latestGUIStart/model promotion and lost0048/two coverage gaps stay open.

Actual clean970b8ed Agent installed terminalexit0;549source snapshot/13complete compiled identities/self-test,106private/33canonical/current original pairs unchanged. Actual frozen archive/native_temp modules execute isolated memory-staging/readback with zero controller/input and unchanged project IPC TEMP. Source/frozen7158references/143archived reports match; launcher unchanged, workspace2,964,332,370bytes. build/compression-peak-installed-verification.json. Full4008pass/701skip/553.97s/ownexit0 and XML4new passes/0further loss. Next fresh page and continuous sameTeam2 physical task; not whole run/GUIStart/payout/rotation/model promotion or lost0048 recovery.



## Runtime checkpoint — guarded storage progress isolation

Actual installed7726776 passed required same-pixel frame1→frame2 and reward selection/confirm→Floor3MAP→NODE_PANEL→PRE_BATTLE_TEAM. Next stop before battle input: Cold diagnostic role inputs changed. Actual isolated cold/Runner/Journal reproduction changed only events.jsonl by one completed archive progress event; build report is outside that snapshot. Current four raw pairs/events,106private/33canonical preserved: build/cold-progress-live-outcome.json. Source pin fix/3994pass701skip and lost0048/two coverage gaps remain explicit.

Wiki6#guarded-storage-progress plan separates memory-only activity from persistent progress delivery in the existing verified-read lifetime. Defer persistent reports through cold and discarded-proposal byte guards; flush bounded per-stage reports after success while real work touches in-memory watch/original deadline. Keep full byte snapshots and v1 intents, no ignored rows, timeout increase or authority/cap relaxation. Test actual integrated callbacks/nesting/faults/deadline/other mutations, then full XML/freeze/normal currentTeam2. No live reports/source/tests/build while controller runs, only reading. New source implemented;311related/27skip and33actual-Journal checks pass, full4004pass/701skip/553.47s/ownexit0, XML10new passes/0further status losses; clean9f2f3eb installed/verified; physical continuation next; whole run/payout/rotation/latestGUIStart/model promotion and lost-original recovery open.3GB unchanged.

Actual clean9f2f3eb Agent rebuilt/installed terminalexit0;549source snapshot/eleven complete compiled identities/self-test,106private/33canonical/current four original pairs and available white42/50 unchanged. Lost0048JSON/hash remains, PNG not recovered. Source/frozen7150references/143archives match; launcher unchanged. Workspace2,988,287,164bytes under3GB. build/cold-progress-installed-verification.json. Full4004pass/701skip/553.47s/ownexit0; XML10new passes/0further status losses. Next normal currentTeam2 continuous physical progress-isolation acceptance; no whole-run/payout/rotation/latestGUIStart/model promotion or lost-original recovery claim.



## Current: updated-client Drive menu layout repair

Actual clean2e4bb27 Agent rebuilt/installed terminalexit0;549source snapshot/self-test/PYZ verify shared supported_path in all3outline readers and connected_node in both candidate/normalization consumers. Prior counter/shared-row/bounded-resume repairs retained.106private/33canonical hashes preserved;33rdfile is the real scoped shop receipt created during prior live run, and all canonical hashes remained unchanged during offline maintenance. Source/frozen storage6770references/775a43ffbc48d6a91f5afaa6d8f88e06a5f26f09fb4d6a52bb62dec96d09e14c match; directory2,815,926,893bytes, Agent/unchanged launcher each3,000,000,000bytes. Proof build/independent-path-installed-verification.json.181affected checks passed, final stable-source full regression still outstanding. Next actual currentTeam2 red/white boss entry and normal continuous run; no physical boss/fullrun/payout/model promotion claim from installation.

Independent path source now also shares connected_node between actual candidates_of and _normalise_view_once, closing the consumer mismatch that could zoom an already visible red goal.181affected checks passed32.30s/ownexit0 (build/independent-path-focused-final.log), including outline x path matrix, original red/white scale/pan/reach, actual normalization with no gestures and whole fake Runner with normalization enabled. Existing threshold/shape/distance/priority stay unchanged; no fixed coordinate, no physical boss success claimed.290Mermaid blocks parse and the local producer/consumer flow was rendered and visually reviewed. Next clean Agent and actual normal continuation; final complete stable-source regression remains outstanding.

Actual installed36f2295 sameTeam2 run packaged-mirror-20261119-071105 resumed HOME/entry/Resume toMAP, selected the previously missing white shop through independent NODE_PANEL/SHOP, refreshed15and30, purchased WristGuards161 with named GET/returning-shelf receipt, and left SHOP. It then stopped naturally no_candidate_node_observed/stop_confirmedTrue before red boss joined by bright neutral path. Active1ff scope retained, no floor/run/payout or model promotion.19original pairs and actual scoped shop state preserved in build/white-endpoint-live-outcome.json; folder2,813,600,139bytes under3GB. Repair review: shared map columns/row calibration removed internal-zoom/ornament assumptions for this shop; next case shows outline colour and path colour are independent, not one combined room class. New plan: one shared path support helper evaluates existing warm/saturated and bright-neutral masks independently at unchanged70percent threshold, used by all outline families while retaining each shape/scale/one-step/uniqueness check. Test appearance combinations and original red/white case plus grey/chevron/missing/ambiguity negatives before installed resume. No fixed boss coordinate or widened fallback. Final stable-source full regression still outstanding; prior full3857pass/1corrected-hook failure is not current full green.

Actual clean36f2295 Agent rebuilt/installed terminalexit0;549source snapshot/self-test/PYZ verify shared map measurements/train-calibrated rows and bound-progress ownership/recovery limit, retaining typed counter fix.106private/32canonical hashes preserved. Source/frozen storage6690references/366a99910338e3df7ebb1c31be8d8365eeadd8649f892799fcd01f4fd80ff33c match; directory2,762,482,981bytes. Agent and unchanged launcher both embed3,000,000,000bytes. Proof build/white-endpoint-installed-verification.json.203affected checks pass; first full3857pass/699skip/1hook failure was corrected but final stable-source full regression remains outstanding. Actual sameTeam2 white-shop entry/continuous run is next; installation is not physical navigation, full-run, payout or model-promotion acceptance.

Source white-endpoint/one-resume repair:128geometry/ownership/cohort checks passed. First full3857passed/699skipped/1architecture-hook failure503.62s/ownexit1; replaced new reason-text dispatch with shared map_dispatch.is_progress_action, also used by existing node ownership.203affected plan/runtime/page/map/recovery checks then passed46.91s (build/white-endpoint-ownership-focused.log). Original163 full-candidate source measurement proposes1124,607 from192px measured columns, train-calibrated rows and original ring/path;0device input/106private unchanged, build/white-endpoint-retained-verification.json. Final complete regression on stable source remains outstanding; do not call current full suite green. Next clean Agent freeze and actual white-shop entry through normal continuous pipeline. Preserve currentTeam2 and3GB; no whole-run/payout/model-promotion claim.

Actual installed9d06636 continuous packaged-mirror-20261119-060820 resumed8to12 without Clear, submitted, completed3battles and reused full saved order by submit-only on encounters2/3. It then omitted the connected white shop, tried invalid alternatives, repeatedly paused/saved toHOME and resumed, ending naturally page_unreadable_after_waiting/stop_confirmedTrue; activeTeam2scope1ff1f6450eb14f27a62db11415e8d9cd remains entered, victoryFalse/rewardFalse. Pause Exploration is save-and-return, not abandonment.12original pairs and current private/state hashes retained by build/deployment-provenance-live-outcome.json. Folder2,759,143,928bytes under3GB. Counter repair review: correct shared producer/consumer fix, unchanged original binding, partial selection and inherited order proven live; avoidable extra full regression came from omitted bootstrap/cohort impact checks. New map plan: reuse existing map_clicks measured badge columns/rows instead of assuming bright-ornament scan sees all internal zoom levels; calibrate repeated row centres against independent train, propose next-column intersections, require original neutral ring/dark centre/bright one-edge path and unique endpoint. No room identity or success follows from a proposal. Bound speculative pause/resume to one attempt until a genuine node transition; returning throughHOME/resume alone cannot renew it. Source then relevant shape/mode/zoom/pan/missing/ambiguity and whole-Runner recovery checks precede final regression/build/live. Not implemented or whole-run accepted yet.

Actual clean9d06636 Agent rebuilt/installed terminalexit0;549source snapshot/self-test/PYZ verify plain fallback provenance, strict new Journal metadata and legacy team_state guard.106private/32canonical hashes preserved, including committed8of12 currentTeam2 transaction. Source/frozen storage6584references/f113907ad5a1e8a32ffc8b2506bc400e09b285384468bdb17813546c2c335de4 match; directory2,441,281,764bytes. Agent and unchanged launcher each embed3,000,000,000bytes. Proof build/deployment-provenance-installed-verification.json.3831full passed/699skipped/539.94s/ownexit0; actual continuous resume is next, not yet battle/clear/payout/model promotion acceptance.

Final serial regression3831passed/699skipped/1duplicate-LICENSE fixture warning539.94s,pytest ownexit0 (build/deployment-provenance-full-tests-final.log and exit receipt).49targeted regressions pass after explicitly fixing diagnostic bootstrap and current-cohort wait declaration. Actual Maa normal/forced fallback8/12 producer→Journal→FrameRef→team_state passed0input/106private/32canonical/original bytes preserved.286Mermaid blocks parse; local dataflow rendered and visually reviewed. Source is ready for clean Agent freeze then normal installed continuous Team2 resume from8/12; no Clear/replay, battle/clear/payout/model promotion credit is inferred.3GB unchanged.

Counter provenance source/native replay passed normal and forced primary-gap cases: actual native8/12 through Journal/FrameRef/team_state,0device input,106private/32canonical and original crash bytes unchanged. First full regression3828passed/699skipped/3failed549.93s (ownexit1): tool bootstrap style and two current-cohort ladder audit contradictions. Fixed tool import convention and explicitly recalibrated PRE_BATTLE_TEAM wait1of3 to rarely, keeping historical3of3, thresholds and runtime ordering unchanged. Current8selected transaction stays preserved; final serial regression and installed continuation remain required.286Mermaid blocks parse, local producer/consumer flow rendered and visually reviewed.

Current actual70f71fc run packaged-mirror-20261119-051846 independently entered the384px white neighbor and pre-battle deployment. SameTeam2scope1ff1f6450eb14f27a62db11415e8d9cd selected/committed first8 of saved order[3,4,9,1,7,2,12,5,8,10,11,6],pendingNone,not submitted. It then crashed team_state AttributeError str.get. Actual frame0026 local_ocr contains13dict records plus3stringified native _Read objects from enlarged participant-counter fallback; producer put attribute objects into provenance and JSON default=str hid the type error. Plan: fallback writes a purpose-named plain-data proof (crop/scale/results) and keeps normalized Text records separate; Journal.frame validates new local_ocr list-of-records/JSON data before writing; team_state ignores incompatible legacy entries without inventing unavailable-card proof or rewriting old evidence. Verify forced fallback producer→Journal→native FrameRef→team_state, malformed/new-write negatives and immutable oldframe/current8selection; serial full regression/freeze then resume remaining cards without reset. Native sinner model inference actually executed in shadow (10–11boxes),qualityFalse/productionFalse/inputAuthFalse; not promoted control. No battle/clear/payout. Preserve rawpairs and current deployment via build/white-map-live-outcome.json;3GB unchanged.

Actual clean70f71fc Agent installed terminalexit0;549source snapshot/self-test/PYZ verify measured white neighbor plus prior glyph/Drive ownership repairs.106private/32canonical baseline hashes preserved; source/frozen storage6498references/0dca6ab975025f48fb50301d2faf0c425f3e6b55c08588e2f3e6d3e12445211c match; directory2,373,304,218bytes. Agent and unchanged launcher both embed3,000,000,000bytes. Proof build/white-map-installed-verification.json.3813full passed/699skipped/499.96s/ownexit0. Actual currentTeam2scope1ff1f6450eb14f27a62db11415e8d9cd continuous resume is next; completed purchases/event are not replayed. No whole-run/login/payout/rotation/model promotion acceptance is inferred.

Current white-neighbor source repair: existing connected-ring owner now measures independent ornament columns, unique train, local dark neutral ring and bright outgoing corridor before returning one native inner target and measured step. General192px fallback and colored lane unchanged; bright_share remains distinct from warm_share.56focused passed, including native-pixel scale/pan and missing-part/grey/two-step/ambiguity negatives. Complete serial3813passed/699historical skips/1duplicate-LICENSE fixture warning,499.96s/pytest ownexit0 (build/white-map-full-tests.log).284Mermaid blocks parse and local measured-neighbor flow rendered/visually reviewed. Actual prior92a3f68 resumed sameTeam2scope1ff1f6450eb14f27a62db11415e8d9cd, entered one real glyph node and completed its event, then stopped before384px white neighbor; no battle/clear/payout/rotation. Raw failure pairs/current pending preserved by build/drive-map-live-outcome.json. Clean new Agent freeze then actual continuous resume remain next; neither whole-run acceptance nor model promotion is inferred.3GB unchanged.

Actual clean92a3f68 Agent installed terminalexit0;549source snapshot/self-test/PYZ verify compact neutral glyphs, frame-report provenance and exact owned-Drive hit reset.106private/32canonical baseline hashes preserved; source/frozen storage6426references/aebe6fc62ec44e101911ead24ab714051a2a0d3fe8b4854bea7378cbfa93a23f match; directory2,308,545,501bytes. Agent and unchanged launcher both embed3,000,000,000bytes. build/drive-map-installed-verification.json.3792full passed/699historical skips/459.92s/ownexit0; before/after same-Context native proof retained. Actual continuous currentTeam2scope1ff1f6450eb14f27a62db11415e8d9cd resume is next. Prior entry/gifts/graces are completed and not replayed; fullrun/login/payout/rotation/model promotion and automatic glyph review-UI ingestion are not established.

Current source repair passed: compact neutral MAP glyph proposals reuse existing lit_icon ranking, with measured boxes/fill/source in journal and frame-bound step reports; exact Runner-owned one-action MirrorDrive resets only its native per-invocation hit.30focused passed/1retired historical skip. Actual same-Context Maa production replay proves one click then skipped dispatch before repair, two distinct successful clicks after repair;9caption/negative cases also pass,0device inputs,106private/32canonical/original bytes unchanged (build/drive-reentry-before-fix-native.json, build/drive-map-after-fix-native.json). Complete serial3792passed/699historical skips/1duplicate-LICENSE fixture warning,459.92s,pytest ownexit0 (build/drive-map-full-tests.log).282Mermaid blocks parse;3local ownership/flow views rendered and visually reviewed. Actual prior6f763e3 task reached Hard floor1 but no battle/clear; activeTeam2scope1ff1f6450eb14f27a62db11415e8d9cd and its purchases remain preserved. New Agent freeze and actual continuous resume are next. Frame labels remain provisional; neither automatic ingestion of new glyph fields into review UI nor model promotion is established.3GB unchanged.

> Earlier checkpoints below retain their original scope.

Actual clean6f763e3 Agent rebuild/install terminalexit0;549source snapshot and actual PYZ verify detector.9/native boxes/shared Drive band.106private/31canonical baseline hashes preserved; source/frozen storage6298references/af3ab9df4596e96ce94eb45360514bbb819d69644f1e58235ca7dbd211650bf5 match. Directory2,195,668,376bytes, both Agent and unchanged launcher embed3,000,000,000bytes. Proof build/drive-event-installed-verification.json.3772full passed/699historical skips/446.18s/ownexit0. Actual current-page normal continuous task is next; not script-login/fullrun/payout/rotation/model promotion proof. Saved ProjectWiki task index was actually delivered by this host SessionStart on resume; that delivery does not check source currentness or establish business completion.

Current Drive event-layout repair: same-image native detector.9 over the existing classifier/MirrorDrive band replaces fixed mirror-row OCR, retains actual native boxes and locale guards. Passive Lux probe covers measured old/new rows but grants no input.36focused passed/43historical skips; actual Maa9cases and old/new production one-memory-click handoffs passed,106private/31canonical/original bytes unchanged/0device input. Serial complete3772passed/699historical skips/1duplicate-LICENSE fixture warning,446.18s/pytest ownexit0, build/drive-event-full-tests.log.280Mermaid blocks parse and the local ownership view is visually reviewed. Clean Agent install then actual continuous task follow. Actual prior5e2ba53 run started atHOME, reachedDrive and stopped beforeMirror; not script login/fullrun/payout/rotation/model-promotion proof.3GB cap remains.

Actual clean5e2ba53 Agent rebuild/install terminalexit0;549source snapshot/self-test/PYZ verifies bounded login response, client-update foreground and shared planner.106private/31canonical current baseline hashes preserved; Agent and unchanged launcher each3,000,000,000bytes. Source/frozen storage6290references/ab1d0930f36a7df1d2c27e31ae4fe4a5112a9d53c2e276899d72fefdc1454965 match; directory2,156,385,438bytes. Proof build/login-response-installed-verification.json. Full3756pass/699historical skips/517.35s/ownexit0. Updated game1.119.1/code494 current-page continuous installed task is next; no whole-run/payout/rotation/model promotion claim.

Current follow-up: exact client-update foreground blocks background TITLE and grants no Close/Store input. One acknowledged Start consumes the original180s response window through independent observations, without duplicate Start or business-pending credit. Actual old55 title run and delayed notice are preserved in build/login-response-live-observation.json; exact notice arrival time is unknown. User updated actual game to1.119.1/code494. This source is now installed, while live acceptance is still pending; whole-run/payout/rotation/model promotion remain open.

## Previous installed55c4872 notice recovery baseline

Actual Agent rebuild/install terminalexit0, clean source55c4872/549source snapshot/self-test/PYZ shared planner+ACK+cold-reader+service successor passed.106private/31canonical hashes unchanged; Agent and launcher each embed3000000000bytes. Source/frozen storage6282references/ebb0f07205c8f88e20d34cc8e56aab4937fe0f34f453a5d44b4ebaa544ec176a equal; workspace2,128,721,201bytes. Proof build/service-dismiss-installed-verification.json. Current-page continuous installed task is next; this is not whole-run/payout/rotation/model promotion acceptance.

Final serial regression3742passed/699historical skips/1duplicate-LICENSE fixture warning,522.76s,pytest ownexit0 (build/service-dismiss-converged-full-tests.log and exit receipt). Earlier full run5plan-vocabulary failures were fixed by reusing the existing window.plan_step UNKNOWN_DIALOG close plan; no hand-built-plan ratchet or proof guard was relaxed.106plan-convergence checks passed; prior125focused/1retired-map skip and actual source Maa replay passed (build/service-dismiss-plan-native-final.json). New Agent freeze and actual installed continuous task remain next; GUI dispatch is proven, whole-run/payout/rotation/model promotion are not.

User GUI invocation pi-20261119-012451 actually reached installed5793bc6 MainTask/Team2 and stopped0input on a cached maintenance modal;31canonical hashes unchanged. This proves GUI dispatch, not current server unavailability. Source now reuses Exploration for one exact known Close per invocation with durable pending (including0), post-SDK acknowledgement, two independent settle rereads, original-byte proof/review preservation and capacity fresh-replan. No ACK plus ambiguous outcome preserves pending; no dismissal-derived ledger/payout/server/model authority. Actual Maa5.12.2 source Runner/production observer/task carrier replay passed one memory Close to independent MIRROR_ENTRY,6caption/one-action Drive regressions and private/original preservation (build/service-dismiss-native-20261119-final.json). Mandatory synthetic navigation tests were separated from the retired-map skip. Complete serial regression, clean freeze and installed live continuation remain required;3GB cap unchanged. At06:46UTC Limbus was foreground and MAA.exe also existed; user clarified MAA controls Arknights and should be left alone. Presence alone is not a blocker; verify this task’s MuMu address/foreground and MaaLimbus lease before live input.

2026-11-19T02:06UTC: same normal MaaLimbus.exe PID25280 exposes only Windows Open File - Security Warning for the installed executable. No GUI workspace/Start, Agent or game controller; user Run request remains pending. No UAC observed, security bypass or repeated process launch. This is separate from the last observed game maintenance notice. Evidence build/native-gui-current-session.json; Wiki6 native-gui-publisher-warning. Formal Wiki9 capacity rows and current capacity diagram now use user-authorized3GB; dated2GB measurements remain history. Source/installed functional baseline stays5793bc6 and3715passed/709historical skips.

## Current installed/live:3GB and named maintenance refusal

Actual clean5793bc6 Agent install/self-test/549source fingerprint passed; actual PYZ verifies foreground notice, Runner owner, independent idle-ledger veto and one-node dispatch.98private/31canonical hashes preserved; both Agent/launcher embed3000000000bytes; source/frozen storage6254references/97821c1ecc8558632c4dd4b6ad2568e08895f0223e12a98a3cef9fa655439e6e match. Normal installed OpenGameTask→MirrorTask now observes UNKNOWN_DIALOG, vetoes idle retirement and ends server_scheduled_maintenance with0inputs/timed_outFalse/stop_confirmedTrue; all98/31hashes and ledger/pending bytes remain exact. Source full3715passed/709historical skips/590.26s/ownexit0. Folder2,044,683,416bytes under user3GB cap. Proof build/service-notice-installed-verification.json and service-notice-live-verification.json. Server says login after12:00(KST), no date; no restart/Close/replay/expiry/payout/rotation inferred. Ledger Team2/floors[1,2] is retained history, not proof that the current server session remains recoverable. Observed shop learning state5samples/5automatic-ready/neural_policy_appliedFalse does not prove5new samples, training or promotion. Fullrun/GUIStart/payout/rotation/model promotion and actual host hook delivery remain open.

> All earlier checkpoints below are historical feasibility evidence.

## Current: complete service/one-action regression; install next

Final serial source regression3715passed/709historical skips/1duplicate-LICENSE fixture warning,590.26s,pytest ownexit0 (build/service-notice-one-action-full-tests.log and exit receipt).124focused/43historical skips and actual Maa6caption cases +production one-memory-click handoff +zero-input outage callback passed.278diagrams parse/four local views render/visually checked (build/service-notice-wiki-render-final.json). Service notice veto protects canonical scene, Runner direct/recovered observations and independent MainTask idle-ledger retirement. Clean Agent installation and actual current-outage refusal follow; no whole-run/GUIStart/payout/rotation/model promotion claim. Current user folder cap3,000,000,000bytes; older checkpoints below are historical.

> Earlier checkpoints below retain their original scope and numbers.

## Maintenance foreground and one-action handoff repair (source)

Current installed8ca1b3a actual Drive→Mirror entry succeeded, but legacy next traversal entered/confirmed before the next Runner plan, met Scheduled Maintenance and tore the child task; later input was refused, normal stop/timed_outFalse/stop_confirmedTrue. Report build/drive-menu-continuous-20261119T010241Z.json;98private/31canonical hashes unchanged. Current source repairs one owned MirrorDrive action, foreground notice priority, Runner shared zero-input owner and independent idle-entry retirement veto.124focused pass/43historical skips. Actual Maa production recognition/Click sends one expected memory click and returns; native outage callback reads UNKNOWN_DIALOG/complete12:00(KST) notice/zero input, all private/original hashes preserved (build/service-notice-one-action-native-current.json).278Mermaid blocks parse/four local views render and visually inspected. Full source regression, clean Agent install, actual outage refusal and post-maintenance current-run reconciliation remain next. Server notice has no date; no automatic replay, old-scope expiry, payout or completion is inferred. GUIStart/whole-run/rotation/model promotion remain open.

## Drive caption repair installed; continuous acceptance next

Clean8ca1b3a Agent rebuild/install terminalexit0;548source fingerprint/current self-test; actual PYZ contains drive_menu_native and observer call.98private/31canonical hashes preserved; Agent+unchanged launcher each embed3000000000bytes. Source/frozen storage6250references/599021f7c1aab3b82f61791ee5f2f78295d77941766af33a803dd49ef989abd0 equal; folder2,023,189,478bytes. Proof build/drive-menu-installed-verification.json.3703/709 complete regression passed before freeze. Next fresh clock/process/actual page and one normal installed sameTeam2 continuation; no new live progress/GUIStart/fullrun/payout/rotation/model-promotion claim.

## Drive mode-caption repair: complete regression passed

Final serial regression:3703passed/709historical skips/1duplicate-LICENSE fixture warning,575.97s,pytest exit0 (build/drive-menu-combined-full-tests-final.log and exit receipt). Actual Maa5.12.2 production-helper replay4bound images/2masked negatives passed again after the tool bootstrap convention repair;98private/31canonical/original JSON and pixels unchanged (build/drive-menu-native-verification-bootstrap-final.json).276Mermaid blocks parse/two local views rendered and visually checked. Agent repair is still source-only until clean freeze and actual continuation; launcher already embeds3GB. GUIStart/fullrun/payout/rotation/model promotion remain unaccepted.

## Mode-caption seam: actual native replay passed, installed continuation next

Actual Maa5.12.2 production-helper replay passed four bound retained mode images and two masked-caption negatives, input-forbidden memory controller/zero device attempts. Broken coarseFrame0019 now yields native Inferno.998857 and Dungeons.995119 at the real card target[634,483,90,18]; missing heading/card gives no target.98private/31canonical and original metadata/pixels unchanged. build/drive-menu-native-verification-bootstrap-final.json. This proves actual ROI helper/production card-box geometry, not a frozen callback or live progress; full regression/new Agent freeze/continuous task remain next.

## Dual installed login fix and3GB verified; continuous acceptance next

Actual dual rebuild/install completed: clean source3eb6a81,547source files/current Agent fingerprint/self-test; Agent and launcher embedded workspace constants each3000000000bytes, new startup-owner/reobserve methods present.98private/31canonical hashes unchanged; source/frozen storage6234references digest6992206fec8c2046532f7399ca5ae8ddd992c359c5166efb3a87baff9aea7a1c equal. Directory about1.985GB. build/login-three-gb-installed-verification.json. CurrentTeam2 still entered/floors[1,2]; no new live input yet. Next fresh clock/process/LimbusTITLE then one continuous installed task. GUIStart/fullrun/payout/rotation/model promotion unaccepted; previousTITLE0input failure belongs to olddb1c8d2.

## Login handoff and3GB: final source regression passed

Final serial source regression:3689passed/709historical skips/1duplicate-LICENSE fixture warning,523.01s,pytest exit0 (build/login-three-gb-full-tests-final.log). Login direct/recovered fresh observations share one startup owner and maintenance reobserve before intent/attempt/deadline;55focused and79combined/30updater checks passed with overlap. Whole-project source budget is3,000,000,000bytes under the latest user instruction; external updater session1GB and capture/resource/approval bounds unchanged.274Mermaid blocks parse/two local startup views render. Prior installeddb1c8d2 actualTITLE run ended normally0inputs; both Agent and launcher embedded budgets were2GB. Clean dual rebuild and currentTITLE→sameTeam2 continuous task follow; no new live completion/payout/rotation/model promotion.

## Current folder limit: user-approved3GB

User revised the whole-project ceiling to3,000,000,000decimal bytes (3GB). This includes source/git/build/dist/caches/models/evidence and temporary output in the folder. Older2GB runs and measurements remain historical. Capture pair/stop/journal bounds, external updater session1GB, all proof/pending guards and game resource budgets are unchanged. Source Agent/launcher both require clean rebuild before installed3GB acceptance; no game spending is granted.

## Fresh installed title handoff defect (repair in progress)

User released MuMu; fresh foregroundLimbusTITLE, noMAA/GUI/controller. Installeddb1c8d2 started normal OpenGameTask→MirrorTask but ended normally with0inputs/page_unreadable_after_waiting: firstUNKNOWN reread recoveredTITLE, bypassing the earlier login owner, causing title_start_not_anchored. Source shares startup handoff and capacity reobserve before login intent/attempt/deadline. Actual report build/storage-refresh-continuous-20261118T230149Z.json. Focus/full/freeze/live pending; currentTeam2 retained, no manual input/abandon/payout or budget mutation.

## Installed source verified; device occupied

2026-11-18 22:55UTC: clean source db1c8d2 actually rebuilt/installed with terminal exit0,547source files/current fingerprint/self-test;98private and31canonical hashes preserved; source/frozen storage parity6230references/3a27ba8262f2a17096ae2e7402ffe39b9d4c8e69667c4e9192cc96732fd40617. Workspace about1.975GB. Evidence build/storage-refresh-installed-verification.json. No live task started: fresh MuMu foreground is Arknights and MAA.exe is present, preserved without switching/stopping/input; availability question pending (build/storage-refresh-live-preflight.json). SameTeam2 ledger remains entered/floors[1,2], no clear/payout/rotation. Continuous installed acceptance/GUIStart/model promotion remain open; no new input or budget authority.

## Final source regression; actual installation next

Final serial regression:3686passed/709historical skips/1duplicate-LICENSE fixture warning,480.98s,pytest exit0 (build/storage-refresh-final-full-tests.log). Wiki navigation repaired without a relaxed rule;272Mermaid diagrams parse and six local lifecycle/replan views render in an isolated browser (build/storage-lifecycle-wiki-render.json). Source/privacy review passed. Clean install and actual sameTeam2 continuous task remain next; GUIStart/full run/payout/rotation/model promotion not accepted.

## Current fresh-plan boundary (source; installation next)

105focused passed; preceding full3663passed/709skipped exit0 did not cover the final refresh changes. After pre-input storage work the unsent plan is discarded, eligible duplicate is retired, then fresh native observation replans; max3 consecutive returns/original deadline. Strong proof/pending rules unchanged. Complete combined regression, clean freeze and actual continuous sameTeam2 task remain required. Latest installedcb33fe2 stopped normally afterHOME→DRIVE on capacity; no whole-run/payout/rotation/model promotion.

## Recording/storage lifecycle closure; installed acceptance pending

新源码scope／冷回收／占位交接闭包：117／159／53项相关检查通过（有交集）。实际退役11张冷诊断，3225保护哈希／98私有文件保持，581原图／64容器全核，目录约1.973GB。安装版仍cb33fe2、实际一次输入后因容量正常停在DRIVE，同Team2／floors[1,2]；接下来对维护后的真实语料做最终完整回归，再干净冻结和连续原生任务。不加游戏功能、不降低截图边界、不清pending。

Source details: Wiki6 cold-diagnostic-lifecycle; actual storage report build/cold-retention-real-verification.json. Prior3615/709 full green belongs tocb33fe2 before these changes, not this new source.

## Runtime convergence: complete regression, installed acceptance next

2026-11-18 final serial regression:3615passed/709historical skips/1duplicate-LICENSE fixture warning,430.02s,pytest exit0 (build/runtime-convergence-final-full-tests.log). Page census now retains mixed ANY and uses runtime successor_ok; historical counts/calibration remain explicit, genuine finite-contract and contradictory-view negatives still fail.79journal hashes unchanged. No runtime expectation/ladder/input rule changed. Actual lossless maintenance retains591originals/63containers and3309protected hashes; folder about1.973GB. Next clean freeze and currentHOME→sameTeam2 continuous installed task; GUIStart/full run/payout/rotation/model promotion are not yet accepted.

## 2026-11-18 navigation diagnostic contract convergence (source)

After actual semantic cold storage, complete serial regression3failed/3592passed/709skipped433.42s, pytest exit1, same historical audits (build/cold-learning-complete-full-tests.log). No new skip/failure waived. Source then closes a concrete missed consumer: CLICK intents persist original expect; map diagnostic retention uses shared node_transition against that original contract. Legacy absent/narrow expectations cannot accept newer previews. Older answered MAP before-images may retire within the active recorder, preserving latest two accepted/current/external proof and all JSON/journals.91related pass (build/navigation-original-contract-focused.log), generated preview positives and contract negatives; no live action/room/floor/payout/learning grant. Final combined full suite is next, then clean freeze and one installed currentHOME→sameTeam2 continuation. All previous game work remains feasibility until complete installed acceptance.

## 2026-11-18 learning original-byte consumer closure (source)

Shared original_bytes/digest/read_image/local_file now support exact cold PNGs without implicit materialization, review approval or input authority. Semantic/sinner data, reviewed crop/export/native-resize and their teacher/evaluation/map export consumers migrated. Only exact untouched pending semantic proposal schema may defer its raw need for lossless storage; independent state/model/source/report/other-review roots still win, permanent deletion keeps all pending proof, newest-five/closed recorder gates stay.194related pass/10historical skips and44final ownership tests pass. Source fixture train frames now use explicit literal names so raw source pins survive the recent-window rollover. New diagrams manually reviewed; graphical rendering still open.

Actual11profitable bounded batches archive56new originals; all62candidate identities/pixels and3309protected hashes unchanged.591originals/63containers verify. Folder1,986,155,764→1,976,495,315including proof; no controller/input/approval/pending mutation. Evidence build/cold-learning-originals-real-verification.json. Git repack later preserved13536objects and52refs/reflogs/index/config hashes, freeing3.61MB to1,972,887,089bytes; initial readonly-attribute interruption recovered/verified before successful retry. Evidence build/git-full-object-repack-final-verification.json. Not whole-run headroom. Full serial regression on the actual archived corpus, clean freeze and sameTeam2 currentHOME continuous official-runtime acceptance follow. Installed source remains620b245 until then; last complete suite3failed/3565passed/709skipped is historical, not this source's full result. No new game feature/model promotion/paid authorization.

## 2026-11-18 installed pause recovery proven; capacity remains the blocker

Clean620b245 Agent rebuilt/installed with exit0/current546-source fingerprint;98installed-private/31canonical files preserved. Runtime packaged-mirror-20261118-091431 executed three script plans: old modal dismissal, pause from progress, full owned save-and-return confirmation. Independent LOADING→HOME proves recovery navigation, not abandon/clear/payout. Next HOME input refused before dispatch: used1,997,640,319/requested7,936,286/reclaimable0/cap2,000,000,000. Host/Agent returned normally, sameTeam2 scope/floors[1,2] remain. Report build/train-pause-continuous-20261118T141429Z.json; no manual game input/GUIStart/whole-run acceptance. Private/schema/pending protections remain.

Project-wiki selected task and normal trust are intact; local adapter delivery is verified, actual host SessionStart delivery remains unobserved.42unselected finished coordinator snapshots retain exact bytes/hashes in a standard ZIP, saving about8.80MB; selected task untouched (build/wiki-closed-snapshot-storage-verification.json). No game originals moved by that operation.

Read-only pressure inventory:427protected raw images/633,762,284bytes; review queues account for281raw/436,875,086bytes.237untouched pending semantic proposals were validated;80images/115,419,541bytes are exclusive to their reference documents. The counterfactual was not applied. Current learning_dataset.local_file/digest and semantic/sinner readers still require raw files; cold migration needs an explicit consumer closure, not weaker pending protection. See Wiki6 review-original-storage-boundary and build/learning-raw-pin-pressure-readonly-verification.json. Full regression remains3failed/3565passed/709skipped; historical audits unresolved.2GB and key/pending proof preservation are mandatory. Do not run another unchanged invocation from HOME merely to reproduce capacity refusal.

## 2026-11-18 train projection and owned pause recovery (source)

Installed874709a ended normally before Pause confirmation on evidence capacity, preserving Team2/floors[1,2]; report build/archive-readers-continuous-20261118T130819Z.json. Source now shares the existing unique full train-body anchor with native map_player/navigation, using one callback controller. Recovery confirms only its complete current save-and-return question plus intent; generic/resource/abandonment Confirm stays unowned.115focused pass/2historical skips; expanded map221pass/82historical skips before modal repair. Final serial full suite3failed/3565passed/709skipped419.25s, own exit1, same two ladder audits and successor census (build/train-pause-complete-full-tests.log). No new skip/failure waived. Git duplicate-object compaction and source-backed pycache cleanup preserved refs/config, freed about8.47MB; folder about1.975GB, not whole-run headroom. Next closed-app freeze, fresh foreground and continuous same-Team2 script execution. New diagrams structurally checked/manual semantics reviewed; rendering, GUIStart, live room/full-run and model promotion remain unaccepted. No controller/input during source/test/maintenance work; no abandon/payout/pending reset.

## 2026-11-18 storage and original-reader repair installed

Clean source874709a actually rebuilt/installed Agent with exit0, self-test and546-source fingerprint/current freeze.98installed-private/31canonical files preserved, no asset change. Source and actual frozen storage diagnostics agree on6196protected references and identical reference digest. Workspace1,963,431,994bytes; no game input/controller in install/parity verification. Evidence build/archive-page-readers-installed-verification.json and build/archive-page-readers-installed.log. Full suite remains3failed/3536passed/709skipped; historical audits are not waived. Next one installed native invocation resumes the same Team2 scope, run limit1/new-team-page handoff, without manual stage input or future paid-budget inference. Full current run/GUIStart/long-run capacity are still unaccepted.

## 2026-11-18 page-independent cold storage; actual retained originals preserved

Installed44add20 actually passed the previous capacity bottleneck in37s, sent one native pinch and read its own new MAP. The following drag was refused before dispatch: used1,997,580,598 / requested3,166,457 / cap2,000,000,000, zero eligible deletion. Agent and native host returned normally with a genuine Mirror failure result, preserving Team2 scope/floors[1,2] and business state. No restart/abandon/payout; report build/capacity-repair-continuous-20261118T120826Z.json.

The cold archive had incorrectly reused a business-scene whitelist, excluding about268MB of closed unreferenced native pages. Source removes only this scene interpretation and adds canonical FrameRef identity validation. Closed ownership/newest-five/path/hash/strong raw pins and unchanged2GB staging guards remain.113related tests pass, including unknown scene, damaged dimensions/frame identity, unclosed/recent sessions and pending/review/model/source pins. Actual16bounded lossless batches archived225additional logical originals; all535images/52containers verify,3338protected/config/model/review/canonical-metadata files retain their hashes. Workspace1,982,206,087→1,962,145,489bytes; no controller/input/business-pending mutation (build/archive-page-ownership-real-verification.json). Complete regression against this actual archived corpus is next. Installed source remains44add20 until the new policy is frozen. Full-run/GUIStart/payout/model promotion and historical audit failures remain open. Cold archive preserves original bytes; permanent diagnostic reclamation requires its separate domain role. See Wiki6 archive-page-ownership and the dictionary.

Archive-reader closure: `_completed_battle_inputs` and `_older_hud_diagnostics` now read exact PNG originals through the shared archive reader, while unlink candidates still require raw files.123related checks pass, including raw/cold identical eligibility, corrupt archive/event/record/raw refusal and valid later-independent-HUD semantics. Actual7cold battle-result witnesses across6runs retain native bindings;47completed-input diagnostics and1answered-HUD diagnostic remain readable, private configuration hashes unchanged. The post-archive64MB reservation probe took27.40s and correctly reports insufficient/zero reclaimable; this does not establish whole-run headroom. Proof: build/archive-original-readers-real-verification.json. First post-archive full run was deliberately interrupted incomplete for this reader omission; final complete regression follows. No semantic threshold, outcome, resource or pending change.

Final complete regression against the actual archived corpus:3failed/3536passed/709skipped in416.22s, pytest exit1 (`build/archive-page-readers-final-full-tests.log`). Same three historical ladder/successor census failures, unchanged skip count. The earlier post-archive attempt is explicitly incomplete, not a pass. New storage/reader changes require frozen installation and live same-run continuation; no full-run capacity, GUIStart, payout or model-promotion acceptance.

## 2026-11-18 continuous installed login resumed; capacity-read bottleneck isolated

Frozen af31f4b actually ran OpenGameTask then MirrorTask through TITLE / HOME / DRIVE to the same Team2 floor3 MAP, scope13e46c794c8445d199a634de6d815c05. No floor3 completion, reward or rotation. Input-free map normalization reached capacity planning before pinch admission; repeated archive reads exceeded the90s watchdog and Agent exited. The native harness did not finish cleanup, so only its verified orphan host was stopped after proving producer absence and the unsent pinch path. Preserve capacity slots, pending and original evidence; the earlier OpenGame agent-result is not a Mirror success. See build/combined-current-orphan-host-stop.json. Hard-exit Mirror result publication/host cleanup remain open.

Source now scopes exact-byte archive/index validation and bounded decoded-size reuse to one plan/reserve operation; every read still hashes actual index/container bytes and raw corruption cannot fall back. Payload cache64MB is RAM, not disk offload; it is released at scope exit. No budget/pin/receipt eligibility change.118focused checks passed, including tamper/eviction/original identity and unchanged retention output. The same actual read-only capacity plan completed22.83s instead of exceeding120s; index validation1, archive streams22, encoded cache peak63,995,961bytes. Private/capacity hashes unchanged, zero controller/input (build/original-read-session-real-plan.json). Eight-frame preference gives6,440,699bytes reclaimable but is slightly insufficient for13,287,493requested at1,993,327,996used; evaluate the existing two-frame minimum before any maintenance. Not yet installed; full regression and same-run continuation still required. Wiki6 original-read-session records design and actual boundary; previous results below are historical.

Capacity maintenance completed under the existing controller lease, with no controller/input: the ordinary reserve path (including eight→two-frame preference and fresh apply) took51.56s, reclaimed8,219,888bytes, and left1,985,127,595bytes.924current protected/config/capacity files retained their hashes. Report: build/original-read-session-reservation-real-verification.json. Two initial diagnostic envelopes accidentally pinned their administrative candidates; they were normalized to the existing capture_retention_plan format, with their exact original bytes preserved in .original.txt sidecars. No runtime pin exception or business proof relaxation was added.

Complete regression after this repair:3failed/3510passed/709skipped in409.74s, pytest exit1 (build/original-read-session-full-tests.log). Failure identities match the two retained-ladder audits and old successor census; no new failure from this repair. This is not all-green acceptance. No tests ran concurrently with source changes, maintenance or a live controller.

## 2026-11-18 combined fixes installed; continuous acceptance next

Actual closed-app Agent rebuild/install completed0 for clean af31f4b;546-source fingerprint/current freeze/self-test pass.98installed-private/31canonical and1736protected files match the explicitly explained post-launch baseline; no ledger/budget/payout/model changes. Actual frozen native HUD/full-size fallback/ordinaryMirrorLoop/TITLE positive and caption-erased UNKNOWN negative pass, normal Agent exit0. A separate actual frozen NODE_PREVIEW replay reads its own Enter[1670,780,122,61]; the production parser/planner produces that exact box, and original MAP expectation accepts navigation only. Native coordinate callbacks match on current source. Zero physical input in these verifiers; GUIStart and the complete current run are not accepted. Evidence build/combined-installed-runtime-verification.json and its three referenced reports. Folder1955138201bytes below2000000000; whole-run capacity still requires live proof.

Current Team2 scope remains entered/floors[1,2]/victoryFalse/rewardFalse. Next one installed OpenGameTask→MirrorTask invocation, completed-run limit1 and a protective new-team-page handoff; no manual stage clicks, new run, paid reward without a fresh scoped budget, or timeout restart. Full functional snapshot4failed/3502passed/709skipped420.02s predates the projection-only correction; final66contract/preview/map pass, three historical corpus audits remain open. Earlier source/installed/feasibility slices below are historical, not cumulative completion.

## 2026-11-18 current-frame node-preview convergence (source)

The remaining successor audit exposed a real seam: native NODE_PREVIEW has a readable Enter but no serialized node_preview field. Old settle code wrote successor controls into the preceding record; fresh incoming preview lost them. The shared reader also returned a Text object where the planner requires an x/y/w/h box. Source now derives the box from the current frame's own OCR/size, ignores stale caches and removes the before-frame mutation/duplicate classifier branch. MAP names the preview in its action expectation. Navigation-probe retirement consumes the same MapTransition judgement with the original action expectation; this proves navigation only, not room Enter/floor/reward/model promotion.

66related checks actually pass with zero skips, including original-hash retained-page consumer replay, direct incoming preview with missing/forged cache, removed current Enter text and old narrower expectation. Replayed independent historical pages are not adjacent native transition proof. The native scale verifier now uses the existing archive-aware original-PNG reader instead of requiring another raw restoration, preserving the2GB contract. New bilingual local flow/dictionary and66routes document these owners. Previous callback repair full3failed/3498passed/709skipped411.46s predates this source change; Functional-patch full regression returned4failed/3502passed/709skipped420.02s, own pytest exit1 (build/node-preview-convergence-full-tests.log). One new failure correctly caught the unsynchronized static DISPATCH_FACTS projection; that reviewed MAP successor record was updated without changing its drift assertion. Final66contract/preview/map checks pass (build/node-preview-final-contract-tests.log); a full rerun after this projection-only correction is not claimed. The three original retained-corpus audits remain open. Combined frozen/live acceptance is next. Actual installed Agent remains05782de and the current Team2 run is preserved; no further page input, payout or rotation has occurred.

## 2026-11-18 actual cold-start callback lifetime failure and source repair

Clean05782de Agent was installed,546-source fingerprint/current freeze and self-test passed;98installed-private/31canonical and1736strong protected files were unchanged before live use. Frozen native capture/profile+ordinaryMirrorLoop+originalTITLE/erasedUNKNOWN replay passed, normal Agent exit0. Actual continuous OpenGameTask then MirrorTask launched Limbus through Maa and retained current Team2 scope/floors[1,2]; first actor read failed with native access violation before any page click. Only canonical launch transaction changed as expected; payout/budget/ledger/review/model baselines remained unchanged. Files/hashes and pinned upstream cause are in build/callback-controller-lifetime-live-failure.json. Workspace about1.948GB, not whole-run capacity acceptance.

Pinned5.12.2 RemoteTasker::controller replaces its unique_ptr on every call. MirrorLoopAction obtained separate borrowed pointers for MaaDevice/capture/startup, so the last cold-start lookup invalidated capture. Source now resolves exactly once per callback and shares that same borrowed proxy, with no cross-callback cache. The foreground validator also copies immutable device identity instead of retaining the callback Context; each invocation still independently reads the current foreground, and later mutation cannot retarget it. General native/runtime errors retain bounded Python call-site stacks. New generation-invalidating tests cover warm/cold startup with the actual retained SHOP frame identity;40focused checks passed with zero skips after placing them outside an old corpus-skipped module. An initial helper renamed JSON files without their frame identity and was corrected in the new replay fixture, not by weakening FrameRef validation. This repair is source-only until the next freeze. Previous full snapshot3failed/3494passed/709skipped402.26s remains honest; a partial full run was explicitly interrupted before edits when the same-root-cause validator closure was found; its log remains build/callback-controller-lifetime-full-tests.log and is not a completion result. Final complete regression for the combined callback repair:3failed/3498passed/709skipped411.46s, own pytest exit1 (build/callback-controller-lifetime-complete-full-tests.log). The same two ladder audits and successor census remain red; the latter also exposed a real NODE_PREVIEW contract/reader wiring omission, queued next rather than dismissed as a pure count difference. Full installed login-to-current-run acceptance is still unmet.

## 2026-11-18 native input ownership convergence (source)

Tasker-backed MaaDevice click/swipe now selects that native owner before posting; callback AgentTasker remains on Context, with no extra controller or manual coordinate scaling. The timeout-to-second-carrier replay path is removed. Explicit standalone callers retain one direct route. An attempted but unconfirmed input latches further dispatch, preserves domain pending and collects a read-only successor before ending this unconfirmed session. It records input_sent=True/dispatch_status=uncertain; even a swallowed exception cannot make summary report success. Before-post expiry/refusal remains distinct. This transport fault is not a new UNKNOWN-page stop policy or negative learning label. Keys, other child nodes and the generic full executor remain incomplete.

60related checks pass/18historical-fixture skips. Actual native5.12.2 in-memory standalone/task coordinate paths match exact expected inputs, zero device inputs; implementation/DLL hashes are in build/input-owner-coordinates-native.json. Human fault output now states an attempted, unconfirmed request rather than claiming zero input. Full serial regression returned8failed/3489passed/709skipped387.91s, own pytest exit1 (build/runtime-convergence-input-owner-full-tests.log). Two stale test fixtures still assumed direct dispatch despite supplying a Tasker; standalone variants now preserve those original direct assertions. Final related input/cold-entry tests85passed/18historical skips (build/input-ownership-final-related-tests.log); this is not a replacement full-suite pass. The floor-gift attribution refusal is now classified at its real transaction emitter as bad_saved_state; scoped picks/Owned baseline are still required, with no receipt invented. Its retained-corpus hold-gap test passes. The floor-time CLI unit now owns a generated journal; its unavailable original real-corpus audit remains separate. The foreground exclusion test now uses an actual retained NODE_PANEL with its own Enter, keeping both no-map-action assertions; an initial different progress-sheet substitute failed and was not accepted. These fixture/classification checks returned17passed/1historical skip (build/retained-fixture-and-classification-final-tests.log). Three retained-corpus declaration/count audits still fail; no fixed counts or ladder weights were changed to force agreement. Final serial full regression:3failed/3494passed/709skipped402.26s, own pytest exit1 (build/runtime-convergence-input-owner-final-full-tests.log). Exactly the two ladder-evidence audits and the plan-successor census remain red; these compare the mutable retained corpus with older fixed declarations. They are not waived, and complete regression/product acceptance is not established. Source-only, no installation/live input/payout/rotation/model promotion yet. The official-run harness can explicitly bound the existing native completed-run option to1 without changing the saved GUI count; its report now resolves the actual private-state marker. Native override1 and installed-to-canonical binding are independently verified in build/native-current-run-bound-verification.json. Formal runtime/vocabulary/65routes updated; all prior gameplay remains feasibility evidence until official-install whole-current-run acceptance.

## 2026-11-18 source-fixture reference correction (source and original-byte restore)

Serial full baseline:9failed/3480passed/709skipped381.19s, pytest exit1, build/runtime-convergence-baseline-full-tests.log. Three new failures traced to source-reference protection, not accepted visual behavior: the old300-character scan missed global path aliases and parameterized frame names. Shared capture_retention source pinning now uses read-only scoped AST literals/aliases; invalid Python blocks reclamation. No frame number guessing or code execution. Seven archived originals/8471353bytes were restored and hash-checked under the controller lease;1736existing protected files unchanged, folder1945160470bytes, no game input. Storage76passed and original map37passed; six historical failures stay open, final complete regression still required. Source-only pin fix, not installed; report build/source-fixture-restoration-real-verification.json, Wiki6 source-fixture-pins. A separate read-only transport audit found ambiguous timed-out input fallback still needs convergence; no live duplicate payment was observed or inferred.

## Project Wiki integration acceptance (2026-11-18)

The host's installed project-wiki0.2.17 remains unchanged. AGENTS and Wiki entry now use project-wiki as the sole generic guide; the retired multi-agent-wiki directory keeps provenance and an import/CLI compatibility shim. The schema-1 project router is independent. Bilingual8.7–8.9 define producers/consumers, task selection, actual-use boundaries, serial phase responsibility and source-reviewed Maa tooling;9.4.6 now rebaselines all prior work as feasibility evidence and orders convergence before official-install whole-run acceptance.

The normally reviewed project SessionStart definition has an observed host trust record. Its exact Windows command invokes the actual installed saved-only reader; local protocol replay passes all5declared source values and delivers the selected task index. This is not observed desktop SessionStart execution or physical reading. Missing/changed/foreign selection and lifecycle/workflow identity fail visibly; nonempty overflow warnings cannot replace a selected task. Local packets remain ignored/private. No trust record or plugin cache was written, no controller started and no game input sent.

Serial focused regression:63passed35.45s, own pytest exit0, build/wiki-hooks-final-tests.log. Actual command/1736protected-file SHA audit/root-size result: build/wiki-hooks-local-command-verification.json; no protected change,1935705771bytes below2000000000at that observation. Structure check passes64routes/244diagram blocks; diagram semantics, real host delivery, runtime convergence and login-to-current-Mirror completion are separate, unfinished acceptance. No full-suite, installation, game completion or model promotion claim. Upstream reviewed capabilities already cover the generic issues found; project integration is being repaired locally, with no speculative or merged upstream PR.

## Login/recovery/storage acceptance slice (2026-11-18)

Implemented: production TITLE full-caption owner/two attempts before dungeon reconciliation; canonical recorded/dispatched recovery; no non-MAP viewport gestures; original-deadline startup waits; numeric capacity result causes. Source-native original/erased-caption cases pass through ordinary observe-only MirrorLoop with no device inputs. Lossless old diagnostic storage preserves exact PNG/JSON identities, excludes strong pending/review/model/source pins and retains recent sessions raw; original frame binding and runner pixel reads can resolve archived bytes.2,000,000,000-byte total remains mandatory. Publication interruption, resumed retirement, changed bytes/index/archive, late references and insufficient space have explicit tests. No image re-encoding, successful-action label or business settlement is inferred from storage.

Still required: final protected-hash and actual headroom audit, serial test regression after maintenance exits, clean frozen Agent/readback/native parity, fresh login→HOME and continuous current Mirror progress/clear. A live final paid claim requires current-scope authorization and fresh native cost, unchanged by this slice. Full23failure snapshot includes maintenance lease/source-edit interference and the six historical gaps; subsequent narrow checks do not silently replace that record. Whole perception/executor migration, live one-click GUI dispatch, neural quality promotion and complete product acceptance remain open.

## Latest acceptance checkpoint: 2026-11-18

**2026-11-18 native FrameRef source boundary**:

Retained original-frame replay reproduced the old runner.observe cross-frame metadata defect: a battleframe0011 event received newer shopframe0055 OCR/hash. Shared immutable runtime_contracts.FrameRef and native_evidence.frame_reference/observation_frame now bind original own JSON/PNG, dimensions and capture time (historical absence explicitly None), preserve read-event time/domain hypotheses, and reject missing/conflicting named proof without borrowing latest. MaaObserver opts into the binding at the existing bounded read door; battle capture sizing reuses the same owner. Legacy unnamed replay stays explicit, no verified FrameRef; generic immutable Observation/pixel/latest-file callers/executor remain incomplete. No business receipt, spend or model grants added.

68focused and111related/77historical skips pass, retained originals verify zero input, actual source native proxy/ordinary MirrorLoop observe-only verifies returned FrameRef fields against every original pair. Full FrameRef regression6failed/3420passed/709skipped363.44s, own exit1, original six. Explicit packaged --open-game harness now chains existing OpenGameTask→MirrorTask on the same controller/Agent, requires launcher/target before input-controller creation, refuses read-only/foreign apps/stale result, and preserves separate launch evidence before strict foreground and Mirror. Later71related then92combined cold-start/Wiki/privacy checks passed; this small harness addition follows that full snapshot and still needs actual launch proof. All240Mermaid diagrams parse; new bilingual runtime sequence and concrete FrameRef ER fields render. Dictionary/data/runtime/plan and62routes updated.

597private/config/review/model metadata files remain unchanged before installation/live use. User explicitly returned MuMu/stopped MAA for Limbus testing. Actual MuMu1 nowAndroid/processTrue; host ADB reconnected to loopback16416 (unrelated physical-phone serial is not used). Current independent foreground still Androidlauncher, Limbus package installed. Existing launch transaction completedTrue, no pending replay. Next clean-source freeze/native verification, then one continuous packaged --open-game MirrorTask invocation; current Team2/floors[1,2] remains historical until fresh observation. No new game input/payout/rotation/model promotion yet; current installed Agent2f724c8 does not contain this new FrameRef slice. Reports build/observation-frame-binding-baseline.json, observation-frame-retained-real-verification.json, observation-frame-native-ref-source.json, observation-frame-full-tests.log, observation-frame-source-final-checks.log, observation-frame-mermaid-verification.json.


**2026-11-18 installed capture-profile boundary**:

Clean source2f724c8 was actually frozen/installed; Agent self-test and545-source fingerprint match. Native frozen proxy verifies the size/fallback chain and ordinary MirrorLoop observe-only, normal IPC startup registers15actions and exits0. At each1280/1920 the real no-START-word positive and pixel-erased negative pass through the installed callback; every owned Agent exits0.98installed-private/31canonical and597configuration/review/model metadata files unchanged, sinner model SHA unchanged. Actual installed audit: build/capture-profiles-installed-real-verification.json. Workspace about1.973GB. Full suite remains6failed/3385passed/709skipped367.95s, original six; no all-green claim. All238diagrams parse; actual bilingual preview verifies correct feature headings and fit/readable toggles. Preview now recognizes subordinate headings, and star/native-neural/capacity sections have their own names and correct anchor. No GUIStart/current game capture/input, payout/rotation, model promotion or whole-run capacity acceptance. MuMu01:55RPC still reportsAndroid/processFalse and closedknownADBport; previous Team2proof remains historical, no replay or abandonment.


**2026-11-18 source/native battle sizing acceptance boundary**:

Production MirrorLoop now wraps its existing native observer with a qualified battle1280/full1920 fallback policy, reusing runner.observe for both bounded reads. Global/legacy PI default1920 and explicit fixed-profile override remain. Real no-START-word dial survives both sizes through shared analysis geometry; OCR words/scores, Maa device scaling, input/successor gates and model ownership unchanged. Before any input, capacity includes two worst-case1920pairs even with a1280before image. Native source Agent/proxy verifies1920HUD→1280HUD→1280SHOP→fresh1920SHOP and the ordinary production MirrorLoop observe-only path, zero physical inputs and normal Agent exit. Shop observe-only no longer requires transaction scope or reconciles/labels pending; active purchases still require scope.

84capacity-related,40architecture/replay-related and51shop-related checks passed (overlapping groups, not a sum), plus50Wiki/privacy. Initial full10failures exposed four new read-door/tool-bootstrap/population issues; fixed at their owners. Final full6failed/3385passed/709skipped367.95s, own pytest exit1, exactly the original six missing-corpus/count issues. Actual238Mermaid blocks parse and both new local sequences render. Wiki dictionary/runtime/deployment/migration plan and60routes updated. Current runtime source fingerprint545files; actual installed Agent still2978cfa until the following clean-source freeze.597config/review/model metadata files unchanged. Fresh01:55UTC MuMu RPC stillAndroid/processFalse and knownADBport closed, no game/controller launched or switched. SameTeam2lastproof floor3turn2/floors[1,2], no final payout/rotation. No model promotion, new training, GUIStart, live lower-size battle or whole-run capacity claim. Reports: build/capture-profiles-native-door-source-final.json, capture-profiles-full-tests-final.log, capture-profiles-mermaid-verification.json, capture-profiles-device-readonly.json.


**2026-11-18 incremental archive slice**:33related checks pass; actualgen5(120members)→gen6(143members) moved23closed reports with all old bytes/SHA readable, four interruption phases recover and completed replay is idempotent.3,375configuration/native/review/model files unchanged;5,888protected reference digest matches actual installedAgent. Oldgen4/gen5ZIPs reconstruct exact bytes/SHA. Currentfolderabout1.969GB, no picture removal/gameinput/modelpromotion, no whole-run capacity acceptance. Reports build/report-rollover-generation6-real-verification.json and report-archive-generation6-installed-reader.json. Complete regression6failed/3353passed/709skipped365.24s, own exit1, same six historical failures (build/20261118-report-rollover-full-tests.log). Final50Wiki/privacy pass,236/236actualMermaidparse and both state renders/localWiki-preview native/fit/restored sizing pass; no all-green or game-completion claim.


## 2026-11-18 installed frozen observer and neural capture integration

Actual Agent2978cfa freeze/install ended0; self-test capture_calibration=True and544-source fingerprint match,98installed-private/31canonical and assets unchanged. Installed limbus_scene via nativeTCP passes14cases at each1280/1920 with28normal child exits, input-forbidden ReplayController and original capture-pixel binding. Original1280prebattle11verifiedROI/10unreviewedboxes,1920prebattle12ROI/11boxes. Model qualityFalse/promotionFalse; no real training samples added.597configuration/review/model metadata records unchanged. First attempt had5capacity refusals; closed-app regeneration-onlyWebView cleanup freed22,949,109bytes before successful reruns, preserving protected captures. Workspace about1.973GB, long-run headroom still not accepted. Reports build/neural-capture-installed-real-verification.json and browser-regenerable-cache-cleanup.json retain the cleanup-report recovery limitation. Full6failed/3339passed/709skipped362.30s, own exit1, same historical six. Wiki actual parser initially14invalid/234; fixed actorIDs/message delimiters,234/234nowparse; new bilingual neural sequences rendered and visually checked. This does not accept GUIStart, live low-resolution paid paths, neural quality or completeMirror. CurrentMuMuRPC instanceAndroid/processFalse, emptyADB and closedknownport; no game launch/switch/input. SameTeam2scope/floors[1,2]/lastturn2 retained without new game credit.

**2026-11-17 frozen neural baseline**: installed35b035f callback integration actually passed13/14 retained1280 cases over native TCP; the extra neural requirement correctly failed forzeroROI/no inference. Source fix preserves owner captions/four-edge threshold and uses shared capture calibration:14source-native cases pass per size, with12ROI and10/11candidate boxes; original native1280 sample11ROI/10boxes. These are pending proposals, qualityFalse, not twelve accepted sinner identities or production input.82related/50Wiki-privacy passed; full6failed/3339passed/709skipped362.30s, own exit1. New frozen image-calibration self-test is implemented; that baseline preceded the new installed/frozen acceptance recorded above.589private/review JSON unchanged. ExplicitIPC and external-temp failures remain recorded; no permission changes, actual GUIStart/gameplay/claim/rotation or new training episode.

**2026-11-17 star-profile acceptance**: source observer and actual offlineMaa native replay passedfour retained positives/two explicit erased-pixel negatives at each of1280/1920. Exact balances74/14, requested prices10/20/30/40, checked conversion70 and unchecked0 were independently read; absent price/balance remains unproven. Original captures unchanged, zero physical inputs/real policy writes. Reports bind implementation/native-library/verifier hashes.48related passed/14historical skips,50Wiki/privacy passed; full6failed/3311passed/709skipped359.11s, exit1, not all-green. Actual Agent35b035f bounded installation ended exit0, installed self-test/543-source fingerprint match passed,98installed-private/31canonical files and assets unchanged. No GUI/controller/input; live star dispatch remains open. Global1920 default and all current-scope budgets remain unchanged; paid-layout1280 and legacy PI star actions are unaccepted.589private/review hashes unchanged. See Wiki6.8.1 capture-star-calibration and build/star-capture-native-real-verification.json.

**2026-11-17 installed/runtime boundary**: actual installedAgent96abf25 self-test and543-file fingerprint passed;98 installed-private/31 canonical files and assets preserved. Earlier actual1280 frozenMirrorTask reached NODE_PANEL→reused12/12 deployment→HUD→independent turn2; currentfloor3 is not clear. The new startup/inflight retention is installed but the attempted live trial at22:07UTC sentzero inputs: strict foreground foundArknights withMAA running. No emulator switch/kill/concurrent controller. Source-only header-map withheld-input correction has119related passes; first full regression10failed/3286passed/709skipped, final6failed/3293passed/709skipped in363.79s, own exit1. Remaining six historical evidence/census/classification failures stay open. All589private/review hashes unchanged after both runs, zero new private JSON.50Wiki/privacy checks passed;57routes resolve current symbols. Source-only correction is not included in installed96abf25. No new current-scope reward budget, payout, rotation, GUIStart acceptance or model promotion. New Mermaid blocks have structural Wiki checks only, not browser-render acceptance.

**2026-11-17 capture-size trial**: actual Agent/offline native replay passes8/8 cases at1280 and1920, preserving originals and actual config; checks include12 inherited deployment positions, settledHard themes and exact native purchase1008→863.79relatedpassed/78historical-evidence skips;50Wiki/privacy checks passed. This accepts source/calibration replay, not live1280 inputs, long-run2GB capacity, GUIStart or model-quality promotion. Default capture remains1920; explicit1280 frozen/native trial is next. Current sameTeam2 remains floor3 with ledgerfloors[1,2], no final payout/rotation. Historical full-suite failures are not replaced by these narrow results.

**2026-11-17 runtime convergence first slice (source)**: MapTransition separates allowed waiting from accepted navigation; UNKNOWN/loading/covered/unexpected pages retain original pending, matching named successors retire their own intent and record before/after identity. Removed competing non-MAP positive rule; MAP dispatch ceiling30→29.272 related tests passed; retained positive native pair/four synthetic uncertainty controls passed zero-input with31private files unchanged. Whole perception/kernel migration remains open. Native8cfdba5 continued floor2 through another event/battle, then stopped naturally at another evidence-capacity failure (19steps/20reportedinputs). New retention permits completed battle intermediates within an active session, and bounded ordinary nonfinancial HUD history after verified subsequent reads; critical references/last two pairs/recent frames remain. Actual reclamation27,980,768bytes preserved793references/29top-levelJSON/986nativeJSON. Test-generated bytecode temporarily exceeded2GB;11.3MB caches removed and test children now disable bytecode. Last full before final judgement consolidation7failed/2921passed/709skipped333s, own exit1; no all-green claim. Actual shop2verified objective-labelled purchases/1scope remain below10-scope training minimum. Installation/continuous continuation of this source is next.

**2026-11-17 architecture review and actual floor1→2**: installed5c75618 first MAP touch opened the red room; independent4-frame hash audit proves MAP→NODE_PANEL→PRE_BATTLE_TEAM→BATTLE_HUD. Correct saved Team2 order was reused. The same continuous invocation completed boss/rewards/theme progression and recorded floor1clear, then progressed on floor2 to EVENT_CHECK before native observation failed on the2GB capture limit. No payout/rotation/whole-run acceptance. Map141related passes; native callback retained the actual capacity reason. Current controller ended naturally, not timeout. Source completed-battle retention has60related passes; actual no-device reclamation49,703,062bytes preserved757referenced files,31configfiles and926native JSON. It is not yet installed. External supplier classifiers passed6offline compatibility samples; remain nonproduction/untrained-locally/quality-unaccepted. The runtime convergence proposal is Wiki2.4/9.4.6: shared observation/action/outcome/evidence interfaces, staged retirement of competing paths, no big-bang rewrite or pending reset.

**2026-11-17 continuous runner and post-shop pitch repair**: installed8fbd190 ran without stop pages, reused verified Team2, progressed combat→SHOP, purchased Nixie Divergence145 (1008→863), refreshed15/30 (→848→818), purchased Interlocked Cogs207 (→611), verified receipts and left on its own. It then ended naturally at MAP after bounded ineffective attempts, not timeout. Actual frame0092 shows382px centre spacing while190px box width was treated as pitch; the animated flame offset also picked a body fragment. Source now independently measures paired lamps/clock/flame, compact red node and warm outgoing segment; measured pitch survives both gates. Matching explicitly rejected pending can retire, while unjudged/foreign remains.139 related passes; install/live successor pending, whole-run and neural-policy acceptance still open. See Wiki4.18/9.3.14. Inactive downloadable WebView components retired40,699,953bytes;32 native debug logs archived byte-exact in local ZIP, saving49,353,130bytes; game/config/JSON/PNG retained. This is not long-run capacity acceptance.

**2026-11-17 correct Team2 order accepted; continuous map recovery still open**: d6f61a7 actual reset recovered the same unconfirmed pending with1 reopen, Confirm once,12 saved picks;32 JSON/PNG pairs and15 in-box350–750ms touches independently verified. Final badges match[3,4,9,1,7,2,12,5,8,10,11,6]. This session ended on loading/storage failure, not a verified combat receipt. After capacity repair, a continuous4000-step/5400s invocation with no stop_page progressed combat→map and ended naturally at unexpected_successor: withheld out-of-step taps had already created pending, blocking viewport recovery. Source now gates before reservation/counting and rearms normalization on battle return.109 related passes, not yet installed/live accepted. Native callback cause propagation has74 related passes; retains capacity errors instead of timeout retries. Current same Team2 scope remains floors[]/victoryFalse/rewardFalse with no new paid claim/refill/conversion. Last full regression remains the documented11 failures, including4 subsequently repaired contract issues; no new all-green full suite claimed.

Public reference cache reduced234.7MB checkout/history to12.2MB verified subset (516 retained files,958-entry full pinned Git tree index), with all code/config/license and importer dependencies retained. Four actual isolated importers match current assets;12 tests passed.2,084 protected files were preserved during the earlier full-tree compaction, and private game JSON is unchanged by subset compaction. Workspace after subset1,886,505,594bytes. Historical missing native theme-source PNG remains a gap. See Wiki4.17/6.4.6/9.3.13 and local reports. Controller has ended; corrected source installation/continuous continuation is next. No Release or GUI Start acceptance.

**2026-11-17 deployment reset ownership defect isolated**: installed72792a7 actual run ended after2 inputs, no timeout: clear opened the named reset modal, but generic party fallback read background12/12 and dismissed it by clicking the underlying battle region. No saved card selection/battle submission; original clear remains pending. Source now excludes named pages/unresolved deployment from fallback and permits at most2 evidence-bound reopen attempts only before Confirm; pending and all prior fields remain.135 related tests passed/1 historical-frame skip; actual retained full-step modal dispatch and isolated current-pending recovery passed with28 real configuration JSON hashes unchanged and zero device input. Two actual ten-box neural proposals now enter pending review with original JSON/PNG hashes; no neural steering/training approval. See Wiki4.16 and `build/resume-20261117-reset-modal-offline-real-verification.json`. Intermediate full regression11 failed/2834 passed/710 skipped316.65s included4 new architectural-contract failures, now repaired and covered by the135 related passes; original7 historical failures remain open. Installation/live corrected deployment pending; previous installed storage repair remains valid.

**2026-11-17 installed room entry accepted**: installed3f04545 actual MirrorTask completed MAP→NODE_PANEL→PRE_BATTLE_TEAM with2 ordinary in-target350–750ms touches, plus1 zoom/1 drag logged separately.8 original JSON/PNG hashes independently verified, no timeout, zero PRE_BATTLE_TEAM input; `build/resume-20261117-map-locomotive-room-real-verification.json`. Same Team2 scope remains entered/floor1, floors[], victory/reward false. Correct saved Team2 order has not yet been applied in this second encounter. A byte-identical inactive prototype MXU executable was retired after verifying the retained installed executable and687 protected/private/native file hashes, freeing31,158,272bytes with zero game input; workspace1,956,166,740bytes. This accepts the room transition and audited duplicate removal, not a floor clear, GUI Start, neural promotion or full Mirror completion. Reference-cache and separate object/empty admission source changes have68 related passes; installation/next deployment remain pending.

Full regression:7 failed /2821 passed /710 skipped in344.46s, pytest exit1; same seven historical archive/count/next-node discrepancies (`build/resume-20261117-reference-admission-full-tests.log`). Later invalid-path and Windows newline guards are included in the final68 related passes. Actual old/new reference sets match exactly (5,242 paths);11.222s original versus4.239s cold /2.278s warm. Offline pressure reclamation retained1,439 protected/private/metadata hashes and removed only12 eligible intermediate PNGs (20,637,356bytes); all original JSON remains, workspace1,935,578,642bytes with64MB reserved for deployment. The12-file audit took34.614s outside a native observation; this is not a promise that arbitrary pressure work fits30seconds. Report `build/resume-20261117-correct-deployment-capacity-verification.json`.



**2026-11-17 live viewport follow-up (source, install next)**: installed70b8823 ended naturally after12 intents, reasonunexpected_successor/no timeout, no room/deployment. Three bypass/filter defects and wrong reward-as-party anchor were isolated. Source now routes early pinch/ladder/exploration view preparation consistently, preserves navigation goals and true pending outcomes, recognizes a unique flame/layered-body locomotive, retains lit icons beside badges, and preserves rule kind ranking in box mode. Scores are explicit rule priority, not NN confidence. Native JSON now names its capture. Four hash-verified retained frames plus same-frame flame/body-removal negatives pass withzero device input. Full8 failed/2813 passed/710 skipped327.44s includes one corrected diagnostic expansion counter; related final log is `build/resume-20261117-map-locomotive-related-final.log`. New installation/live room entry pending; original seven failures and full goal remain open.

**2026-11-17 viewport repair (source; install next)**: post-zoom/post-drag observations now replace the old measurement/candidate record; no second normalization occurs after planning a click. A known unresolved node action defers view recovery without clearing pending or its committed target. Otherwise only pixel caches expire. Each view intent binds its before/first-after capture for retention. Related132 passed/66 skipped; full7 failed/2800 passed/710 skipped327.85s, own exit1, same seven failures; subsequently added four contract cases passed in a48-case group. Three independently hash-verified inactive old launcher bundles were retired,59,826,361bytes freed;1,372 protected/private/native files unchanged,current launcher/cache retained,zero input. Audit workspace1,924,115,938bytes. Source and audit do not accept live next deployment or an automatic cache-eviction policy. Reports `build/resume-20261117-viewport-full-tests.log` and `build/resume-20261117-launcher-cache-retirement-verification.json`.

Latest installation: **5df4e8d**, actual frozen self-test/529-file source fingerprint passed;98 installed private and30 canonical files unchanged,assets unchanged. Same Team2 first battle actually reached VICTORY .999082 then MAP (all44 native pairs hash-verified,10 ordinary bounded touches plus old normalization gestures). The former incoming-stop defect is now repaired and installed: actual MirrorTask at fresh MAP passed, one step, zero input/normalization, no timeout (`build/resume-20261117-incoming-handoff-real-verification.json`). The old failed report remains unchanged. Current Team2 is on floor1 Faith & Erosion, submittedTrue/submit_pendingFalse, floors[]/run-victoryFalse/rewardFalse. Wrong Team1 abandonment grant was consumed once and cannot be reused. Current battle used the earlier incorrect inherited order; correct next deployment still needs live acceptance. Workspace 1,982,170,947bytes, below2GB. Latest full regression: **7 failed /2789 passed /710 skipped**,339.90s, own exit1, same seven known failures. Source/Wiki/installation and this stage do not accept GUI Start, complete Mirror, payout, rotation, formal learned-policy quality or public update.



**2026-11-17 current game and next repair**: installed1922a36 correctly recovered the catalogue, bought Employee Card/Portable Battery Socket with 0→1→2 counter and both full GET titles, refused extra search, reached THEME_PACKS;8 bounded inputs and zero map-normalization events/debug PNGs (`build/resume-20261117-team2-initial-real-verification.json`). One theme swipe selected Hard floor1 Faith & Erosion, with three equal neutral weight10 candidates logged; not a learned choice. Installed pipeline then reached PRE_BATTLE_TEAM through actual map/Enter after11 counted ordinary+exploration inputs, including3 viewport recovery trials; normalization gestures are additional, so this counter is not an exact count of every native touch. Navigation is slow and still needs repair.

The following real deployment exposed another defect: `Preset #1` was misread as global Team1 and profile1's order substituted despite the verified Team2 entry. It cleared/rebuilt/submitted15 ordinary inputs and reached BATTLE_HUD; current roster remains Team2, but **correct Team2 deployment is NOT accepted**. Scope13e46c794c8445d199a634de6d815c05/team2/phaseentered/floors[]/victoryFalse/rewardFalse, no new paid claim/refill/conversion. Deployment submit_pending remains; do not replay To Battle or abandon this run. Preset-vs-Team and saved-order preservation repairs are source-only: only explicit Teams captions identify a slot, true contradiction cannot silently adopt another profile, observed full order verifies reuse instead of replacing configured intent. Whole-Runner tests cover matching reuse, different-order reset and a real Teams contradiction. Actual retained wrong-order→reset-prompt replay confirms desired Team2 sequence and original30 private files unchanged, zero game input (`build/resume-20261117-saved-team-retained-runner-verification.json`).

Complete suite: **8 failed /2754 passed /710 skipped**,270.47s,own exit1 (`build/resume-20261117-saved-team-full-tests.log`): original7 plus an obsolete Preset-as-Team header-box assertion. That assertion now tests explicit TEAMS and refuses Preset; affected full-Runner/header/deployment/Wiki group passed **77 /1 skipped**,30.34s, not a new all-suite pass. Native pre-battle identity teacher actually ran14 reports; retained Maa NN859b8546... also inferred10 candidate boxes on the independent Team2 scene, shadow only, quality/production/input authorization false. This is actual inference and pending data, not trained-policy promotion or accuracy proof.

After additional exact decoded-pixel/hash audit,6 old read-only-tool debug duplicates were removed,14,266,062 bytes freed; original captures, private and review records unchanged (`build/resume-20261117-readonly-debug-duplicate-result.json`). Together with the earlier37 native duplicates,94,462,308 bytes reclaimed. Current folder~1.976GB, only~24MB headroom: semantic sampling and bounded retention must be addressed before long live battle continuation. No canonical screenshot or review label was removed. Full original goal remains open.



**2026-11-17 catalogue recovery repair (source, installation next)**: the frozen starting-gift continuation stopped normally with selected0/2, after an unintended map zoom/drag and one ordinary keyword preview. `_normalise_view_once` had no page gate and mistook a gift icon for a map party. It now requires native MAP identity before gestures/once-per-floor flag. Initial-page header geometry accepts the observed scrolled row while retaining unique counter/title/Refuse/three aligned headers at .85. A wrong group's preview may be switched once only with zero selected; absent configured titles then report failure without repeated preview. Five original canonical pairs were reclassified read-only and whole-Runner FakeDevice replay verified one preview, no map gestures/flag, no selected gifts. Reports: `build/resume-20261117-initial-scroll-retained-verification.json`, original `build/resume-20261117-team2-starting-gifts-packaged.json`.

87 related checks passed. Complete suite: **8 failed / 2756 passed / 710 skipped**, 281.98s, own exit1 (`build/resume-20261117-initial-preview-full-tests.log`): original seven plus a missing README link for the new local diagram. The link was added and the affected Wiki/page/initial group passed **96 tests**,29.87s; this targeted rerun does not claim a fresh all-suite result. Native debug-image suppression is installed from b44aade and the real stopped run created zero native debug PNGs. Read-only plan then exact per-file validation removed37 unreferenced same-run on_error image duplicates whose decoded pixels match hash-verified canonical pairs; **80,196,246 bytes** recovered,334 private/review JSON records and all canonical pairs unchanged, unmatched debug image retained. Workspace~1.855GB; long-run bounded retention is still open. Local config backups and scratch are now ignored to prevent accidental publication; no runtime private file was removed.



**Current live checkpoint (2026-11-17 00:21 UTC)**: installed Agent **39b3aaf** includes entry handoff and installed-runtime evidence protection. Actual component self-test passed, 98 installed private/29 canonical files preserved, assets unchanged, no extra game input during installation. In the same Team2 scope, frozen MirrorTask then completed six bounded inputs from STAR_GRACES to INITIAL_GIFTS. Native balances 74→64→44→14 match configured cards 2/4/5, cost60. The existing affordability rule omitted card7; the confirmation first disabled remaining-starlight conversion, independently read unchecked, then confirmed. Initial gift page received zero inputs; no module/refill/paidclaim input or floor/rotation credit. Report `build/resume-20261116-team2-stars-real-verification.json` verifies all 12 original JSON/PNG pairs and 350–750ms in-target touches. Whole-folder size is approximately **1,927,053,665 bytes**, below 2GB with only about73MB headroom. Canonical screenshots and pending-review proposals remain unchanged. Further long live running needs bounded capture/debug growth; the last short run alone wrote about32.7MB of native debug output. No cleanup or full Mirror completion is claimed.

**Team2 installed entry accepted through STAR_GRACES**: real frozen Agent/current installed resources/MirrorTask completed 5 bounded inputs under saved single Team2 configuration; task passed, no timeout, zero star-page input. Independent before PNG/selected Team2/one Confirm/STAR successor audit is in `build/resume-20261116-team2-entry-real-verification.json`; native task report `build/resume-20261116-team2-entry-packaged.json`. This is not GUI button, dungeon clear, payout or rotation proof. c515f3e install preserved 98 installed private/29 canonical files and updated one native arrow template. Current entry phase is entered with floors[], victory/reward false: the observed successor was reconciled with no further game input. Post-input stop handoff bookkeeping repair has 140 related passes/68 skips and an actual-retained full MirrorRunner.step FakeDevice replay; initial full handoff suite had 9 failed / 2735 passed / 710 skipped (280.62 s), including two ratchet assertions after extracting inline page checks. Four ceilings were tightened; affected checks passed 152/68 skipped. Final full regression: **7 failed / 2737 passed / 710 skipped**, 275.20 s, own exit 1 (`build/resume-20261116-entry-handoff-full-tests-final.log`), retaining the original seven failures. Handoff repair installed from 5f6a87e: actual self-test passed, 98 installed private/29 canonical files preserved, assets unchanged; no extra game input.

**Authorized Team1 recovery accepted, whole Mirror still open**: fresh Maa TEAM_LIBRARY caption proved Team1; one explicit user grant covered Halt→full Forfeit question Confirm→GiveUpRewards. Independent native Before Entry proves return; original 28 canonical hashes are unchanged, with only the normal launch transaction added. Grant consumed once; old transactions/pending retained. No Claim, grace purchase, weekly toggle, refill/conversion or clear/rotation credit. Report: `build/resume-20261116-team1-abandon-real-verification.json`. MuMu/Limbus are now online. Source corrections for cold launch/title spacing/Journal API/team-library back/reward modal have **135 passed / 75 skipped** (`build/resume-20261116-approved-recovery-related-tests.log`), not a full-suite acceptance. Complete suite: **7 failed / 2732 passed / 710 skipped**, 271.19 s, own exit 1, same original failures (`build/resume-20261116-approved-recovery-full-tests.log`). Subsequent c515f3e installation and Team2 entry are recorded above; GUI Start and automatic model training remain unverified.

Delayed-label dispatch source checks: **174 passed / 75 skipped**, exit 0 (`build/resume-20261116-delayed-dispatch-related-final.log`). Normal ledger floor/victory commits and payout/HOME archival now trigger same-scope collection; normal launch retries labels once, while observe-only does not. Injected label failure preserves successful ledger/payout state; completed-payout recovery performs no input or second rotation. This synthetic dispatch test isolates the separately tested receipt audit and is not a new live receipt. Complete regression: **7 failed / 2720 passed / 710 skipped**, 263.13 s, own exit 1 (`build/resume-20261116-delayed-dispatch-full-tests-final.log`), retaining the original seven failures. The intermediate eight-failure run exposed a journal-keyword mismatch in an isolated test stub; the corrected test additionally asserts propagation. Agent installation from committed **b62dbab** passed its actual self-test (526-file source snapshot, 98 installed private/28 canonical hashes preserved, assets/model unchanged). Installed/source scorer parity and the pre-install canonical baseline match; workspace about 1.753 GB (`build/resume-20261116-delayed-dispatch-installed-verification.json`, `build/resume-20261116-delayed-dispatch-final-audit.json`). This accepts installation, not live delayed labels or GUI task dispatch. Fresh MuMu API/UI report instance 1 powered off; no game input was sent.

Human/automatic review repair and collection hook are installed from c997729: Agent self-test and retained scorer/source parity passed, with 98 installed private / 28 canonical files unchanged (`build/resume-20261116-auto-label-installed-verification.json`). This accepts installation/import/scorer behavior, not actual new-account labels, complete autonomous training or live Mirror completion. Core producer/teacher/manual/loader cases use isolated protocol fixtures.

Later scoped neural-order repair: 335 related passed / 208 skipped, then 82 passed / 1 skipped for diagnostic additions. Installed Agent executes the actual retained MLP on a hypothetical offer with source parity; `build/resume-20261116-installed-shop-participation-verification.json` confirms no controller/input/private-state change. Ranked participation now requires recomputed bound holdout metrics. The current actual model remains shadow and its original purchase corpus is absent. Neither synthetic protocol tests nor a packaged hypothetical prediction accepts live purchase-policy quality or full Mirror completion. Wiki route: `neural-shop-promotion`.

**7 failed, 2707 passed, 710 skipped in 258.75 s**, own pytest exit 1, in `build/resume-20261116-auto-label-full-tests.log`, including the automatic label collector/manual-review repair. Intermediate review run: 7 / 2702 / 710; earlier updater run: 7 / 2656 / 710. Same missing archive evidence/count disagreements and real next-node vision mismatch remain open. Related label checks: **323 passed / 208 skipped**, exit 0. These source/isolated checks do not accept new real-account labels, automatic model retraining, live buying quality, production public update, GUI restart or Mirror completion.

Launcher installation/reuse and map measurement are recorded in PROJECT.md and the local deployment diagram. Reuse proves the preparation path, not GUI restart. Actual GitHub metadata now reports stable v0.2.0 with zero assets; installed interface v0.2.0 differs from packaged source v0.1.2 only at /version. No newer public download/install occurred. Canonical game state is unchanged and the wrong Team1 entry has not been abandoned.


## 2026-11-17 bounded proposal and capture retention

Source5d84501:86 related tests and43 Wiki checks passed. Actual no-device reclamation freed73,979,164bytes from46 unreferenced intermediate PNGs. All46 JSON/hash records and1,327 snapshotted private/review/native/referenced files remained byte-identical; workspace1,903,771,882bytes. See local `build/resume-20261117-capture-capacity-audit.json` and durable capture-retention manifest. This accepts the audited reclamation and isolated admission/retention contracts, not long-run capacity, frozen installation, GUI Start, learned policy quality or Mirror completion. Full regression returned1 with7 failed /2779 passed /710 skipped in290.42s, retaining the same seven known failures (`build/resume-20261117-capture-retention-full-tests.log`). Installed continuation remains pending.

## 2026-11-16 recovery checkpoint: partial repairs, red full suite, missing evidence

This entry preserves the older evidence below; it does not recertify it against the
current checkout. The last complete test process returned **1** with **47 failed,
2513 passed, 709 skipped** (`build/resume-20261116-full-tests-final.log`). Historical
frames and model-training artifacts are missing. Missing proof is an unresolved evidence
gap, not evidence of game success or permission to weaken a successor check.

Gift recovery now distinguishes a recorder session from the game run: restarting a
recorder or observing different OCR cannot retire an unresolved transaction in the same
scope. Trial text on another card can drift while the selected target remains unchanged;
the source recovery must bind the already-sent selection to its original frame/target,
retain pending obligations and avoid a second input. This is source/retained-replay work;
installed real-device continuation still needs its own postconditions.

The later page/refusal/reason contract check returned **1**, with **156 passed and
1 failed**, in `build/resume-20261116-contract-tests-final.log`. The remaining failure
is the real archive-versus-declaration audit. The independent report
`build/resume-20261116-contract-archive-audit.log` also returns 1: two current successor
counts differ from their historical declarations, and several declared pages are absent
from this checkout's archive. Neither declarations nor audit thresholds were lowered.
This narrow result does not replace the complete-suite result above.

Later recovery checks passed **103 tests in 6.53 s**
(`build/resume-20261116-recovery-tests-final.log`); combined focused checks passed
**39 with 1 skipped** (`build/resume-20261116-combined-focused.log`). These narrow
successes do not replace the last complete red suite or resolve missing archive evidence.

The folder limit is **2,000,000,000 bytes**, including temporary output. This recovery
reduced approximately 2.25 GB to 1.74 GB; the Agent component-install report records
1,896,354,775 bytes afterward. The latest total is approximately **1.884 GB** after
removing the old rollback and byte-identical probe DLL copies while retaining dist's
actual runtime; the subsequent checkpoint is approximately **1.919 GB**. Journal PNG
compression is lossless level 6 with a pre-write cap; semantic/exploration extra copies
reserve capacity before writing. Installation now keeps one bounded OS-temp rollback
until validation and cleanup, instead of accumulating a second project-local Agent.
Within the limit, do not proactively delete frames;
pending-transaction, model and review references protect their evidence. Earlier loss
cannot be repaired by asserting that a model file or an old passing report is sufficient.

`build/resume-20261116-agent-install.log` reports a successful Agent component self-check/
installation with **95 installed private files and 28 canonical configuration files
preserved**. It proves that component operation, not GUI Start, a game action or a full run.
ADB now connects through the discovered **127.0.0.1:16416** device; an independent
observation read HOME. The actual **source/Maa in-process**, 10-step-bounded run
`evidence/runtime/packaged-mirror-20261116-132550` produced **23 frames** through
**HOME → DRIVE → STAR_GRACES**, ending with the preset **`stop_page_reached`**.
It sent **zero star/module inputs**. Despite its directory name, this is not a packaged
GUI acceptance run. Canonical state still records the old active scope. Reconcile the
native subnodes' intermediate team/entry proof before proceeding to resource inputs;
do not infer a fresh run or discard an existing obligation from the recorder directory.

The initial packaged **MirrorTask** failed at **Agent IPC startup**, before game input
(`build/resume-20261116-native-entry.json` / `.log`). Subsequent traces distinguish two
failures: denied `CreateDirectory` for system TEMP `xrpg*` left libzmq's internal
`make_fdpair` AF_UNIX connect with an empty address, followed by a bad FD/epoll failure;
the external `C:/Temp` AF_UNIX path separately produced **89 WSA10013 / NTSTATUS
0xc0000022 failures**. The paired repair is an owned child's short writable TEMP/TMP
plus **`AgentClient.create_tcp(0)`**, which atomically binds loopback TCP. The paired
artifact `build/owned-agent-temp-paired.json` registers **15 actions and exits 0**;
`build/owned-agent-outer-ipc-summary.json` records the external failures. Earlier TCP-only
or socket-initialization attempts were unsuccessful; they are not the paired fix.
This is neither a broken DLL diagnosis nor a UAC requirement. No system ACL, system
TEMP or firewall settings were changed.

The formal `native_agent.native_temp` context and AgentMain have been installed. Only
MXU's existing `settings.tcpCompatMode` field was explicitly set true; other user JSON
values and private game budgets were preserved. The installed probe
`build/resume-20261116-native-temp-tcp-accepted.log` registers 15 actions and exits 0.
Retain the older `build/resume-20261116-agent-*-ipc*.log` failures as diagnostic history.

The next packaged MirrorTask failed on unreadable AppData `controller.lock`, misreported
as `another_controller_owns_game`. Source could independently acquire it and CIM showed
no controller. The existing gameplay exclusion now uses a **Windows-session named mutex**
through `ControllerLease`; unrelated named file locks are unchanged. Cross-process,
cross-thread and old-installer checks passed **43 with 1 skipped**. The rebuilt installed
Agent subsequently passed a native mutex self-check and rejected a second acquisition
while a source process held the same mutex. Actual packaged MirrorTask connected via TCP,
registered 15 actions and observed STAR_GRACES at the configured stop, with **zero inputs**
(`build/resume-20261116-packaged-main-task-native-fixed.json`). This accepts packaged
dispatch/observation, not GUI clicking, Team2 correctness or a complete dungeon. The latest
component install preserved **96 installed private files and 28 canonical files**.

Follow-up at **2026-11-16 19:34 UTC** found ADB online and Limbus foreground; the subsequent
Null-input Maa capture identified **STAR_GRACES**, with **zero game input**
(`build/resume-20261116-followup-readonly.log`). The map-specific probe returned 1 because
the page was not MAP. That exit must not be reported as an offline device.

Two read-only native handoffs now expose the intermediate page instead of running past
it: MirrorEnter/MirrorEntryConfirm stop at **DUNGEON_TEAM**, and DungeonTeamConfirm at
**LEVEL_WARNING**. There are 15 new tests; the selected group passed **56 with 18 skipped**.
The separate legacy MirrorHard route remained open at the time; it was removed on 2026-11-27 together with the handoff nodes these tests covered.

The actual unspent STAR entry had used default **Team1**. `recover_unspent_entry` used
one native arrow to return to **MIRROR_ENTRY**, preserving all four canonical hashes and
sending no star/module input, and queued a human-review candidate. That candidate is
only **return to menu**, not a corrected-team example: later source MainTask resume
returned to STAR_GRACES, so neither cancellation nor arrival at the team editor nor
Team2 reconfiguration is proved. Source MainTask run `pi-20261116-135906` also exposed
a host-directory mismatch causing a driver "missing" report; environment binding was
repaired. None of these operations establishes a successful packaged GUI run.

Trained ONNX models and some weights remain. Root `yolo11n.pt` matches the model card's
initialization hash `0ebbc80d…`. `best.pt` and `last.pt` under
`runs/detect/build/sinner-training-real-20261012-v2/train/weights/` belong to the older
**40-epoch** run, not the current **120-epoch** card's checkpoint `683b02a4…`.
The current **130-sample manifest/annotation/120-epoch checkpoint chain is not restored**;
it is inaccurate to say that all weights disappeared. Native NN research and shop shadow
remain distinct from a reproducible learning loop and a promoted policy. Recover or
recollect versioned, reviewed, episode-separated data before making those claims.

The coordinate investigation is now proved **through actual installed MaaFramework 5.12.2
native DLL callbacks**, using `tools/probes/verify_controller_coordinates.py` and an in-memory
custom controller. At raw 1280×720 / recognition 1920×1080, the old runner scaled twice:
a click arrived at (427,240) instead of (640,360). After removing manual `wm size` scaling,
direct/pipeline click/swipe all match exactly. `build/controller-coordinates-native-before.json`
is the failing baseline (exit 1); `build/controller-coordinates-native-after.json` passes
(exit 0), binds the DLL hash and records **zero device inputs**. This proves native callback
coordinates, not packaged GUI acceptance. The later source/Maa run proves bounded entry
navigation; IPC startup now has an installed paired fix, while the mutex rebuild and
integrated game acceptance remain open.

The full original scope remains open. Its core acceptance is one installed GUI run through
Hard floors 1–5, actual reward receipt, independent HOME return, exactly one rotation and
reentry. Continue against the actual clock/page/ledger on the connected device, retain
unresolved same-run intents, then rerun the complete suite with pytest's own exit status.
Four-task coverage, NN quality and actual GUI Start retain their own unclosed criteria.

## October12 shop notice acknowledgment and live floor2 stop

The resumed actual GUI/Agent run pi-20261012-112240 ended by itself at11:58:14 local
with `reason=unexpected_successor steps=17 clicks_sent=17 passed=false`. All17 clicks
were MAP node attempts and every one of the454 observations kept
`route.reason=current_position_not_proven verified_clear=false`, so floor2 never
advanced and no battle/shop/floor3/clear was reached; each failed click began a fresh
retry budget instead of exhausting a shared one. That is the map-identity blocker and
it is NOT a completed floor. Journal:
dist/MaaLimbus/evidence/runtime/pi-20261012-112240/events.jsonl.

The native `E.G.O Gift GET!` notice that covers a shelf after a purchase is now read
offline from the one retained frame that shows it
(evidence/runtime/window-20261006-042640/frame-0066.json): title `E.G.O Gift GET!`
box[828,250,258,41] and its single `Confirm` box[922,774,136,45], both measured, both
matching assets/resource/base/anchors.json id gift_get. A frame that is not the notice
is available=False; a notice without exactly one proved title and one Confirm is
complete=False with no click target; a locale pattern may widen the match but must
normalise to the proved title. The acknowledgment
`ShopTransaction.reserve_overlay_acknowledgement` is single-use per purchase intent,
records stage `overlay_intent` before input, binds to the notice frame's own PNG hash
and refuses a frame repeating the retained shelf or question. It authorises no spend
and proves no receipt: only reconcile_purchase on the returning shelf with the exact
coin delta and the removed offer records one.15 focused acknowledgment tests plus32
reader tests pass(47); the shop group passes134. Proof:
build/deepseek-shop-skill-handoff.json. The runner does not call it yet
(wired_in_runner=false), so a real purchase still stops safely with
shop_receipt_successor_not_proven. No installation, no controller, no input, no
private state change, no public Release.

## October11 owned-inventory real collection

Latest index: ordinary browser extraction independently verified189 playable Wiki
IDs at revision145235, excluded NPC9999 and no duplicates. All189 EN/ZH names and
188 explicit system rows from revision145587 imported with attribution/CC BY-SA4.0;
missing JP aliases/system row and blank booleans remain explicit unknowns. Account
reconciliation now129 exact owned matches/78 unresolved observations, still partial.
12focused/923fullPython61.36s/1Windows permission skip passed. These facts supersede
the initial184/127/80 checkpoint below. No game input during catalogue import.

Box is the owned identity inventory, separate from detector boxes. Native Maa
OCR / TemplateMatch proved Owned checked and ALL unchecked and independent
headers for all12 sinner galleries.127 exact ID matches/80 unresolved observations
are retained in a private partial snapshot; neither full coverage nor unowned
status is inferred.184 revisioned EN/JP/ZH ID entries are a partial catalogue;
Wiki full import/current complete statics remain unverified. Four actual game
private hashes unchanged, no equips/upgrades/resources, all navigation intents
resolved. Proof: build/owned-inventory-real-verification.json.917Python tests
passed/1Windows symlink permission skip61.89s. Trained NN, full catalogue,
scroll/end verification and complete account reconciliation remain required.

## October11 neural learning offline foundation

docs/learning/neural-learning-plan.md defines Maa-native inference and separate offline
training/label review. Twelve disabled native detection nodes, default-off
shadow observer and read-only dataset/scoring tools implemented.20focused and
894fullPython68.46s/1Windows permission skip passed. Actual Maa native ONNX
protocol replay verifies expected-class filtering/all-class selection and xywh
coordinates with a synthetic fixture only; no real sinner accuracy is claimed.
Proof: build/sinner-neural-native-protocol-verification.json. Actual six-task
Resource parsing remains valid. Dataset has0reviewed real boxes and readiness
false, model untrained/production disabled. Team7 retained native summary/PNG
bindings score progression90/100, with payout/HP/time/causal benefit unverified:
build/team-seven-neural-assessment.json. All game state remains unchanged.
Wiki raw request403 is recorded separately from indexed background metadata.
MuMu sampling, actual training, held-out/native accuracy, real-device shadow
and production/action integration remain required. No installation or Release.

## October10 latest Rewards/Lux candidate

Clean c12960b actual Windows candidate contains the latest bounded Rewards/budget
and Lux preparation/source fixes. Its827-file233535948-byte v0.1.2 ZIP hash is
9b968cb94eaf119a5903571f99dfd49ad7c17679a66aa72f621a3a597aaf1c11.
86native notices,17Python notices,five bound DLLs,eight exact project sources,
actual packaged native routes/budget choices and frozen module inclusion passed:
build/latest-reward-lux-candidate-real-verification.json. Offline production
staging and actual isolated install/Agent root/sentinel retention followed by
injected post-swap failure rollback passed:
build/latest-reward-lux-install-real-verification.json. Both baseline and result
are v0.1.2; this does not prove newer-version startup or public delivery. No GUI
restart, desktop replacement or game input. Initial active-desktop copy failed
on a WebView cache lock before installation; its marked failed directory is
retained and excluded from acceptance. The successful baseline uses hash-bound
public package files. Distribution source/static/artwork audit remains open.

## October10 Lux preparation exclusion

Both native Lux MainTask routes refuse an active Mirror run before deriving or
saving task defaults, observing pages or creating a device. Conflicting task/team
intent and malformed transaction preserve private bytes; idempotent same-team
preparation avoids a settings rewrite.57focused and878fullPython65.58s/1Windows
symlink permission skip passed, build/lux-preparation-full-tests.txt. Actual
current Team7 saved/explicit2 preparation refusal preserves four private hashes
and absence of the two task/transaction files, with no controller/input:
build/lux-navigation-retained-verification.json. Actual native six-task parsing
also passed. These source changes are not installed; Lux stage/farm/receipt and
GUI dispatch remain unverified. Fresh read-only foreground remains FGO, left alone.

## October10 native locale and refusal verification

Actual native English/Japanese task labels, Mirror options and Japanese update/
device sections are retained with executable/window identity and original JPEG
hashes in build/native-locale-real-verification.json. Chinese UI restored, tasks
disabled/autorunFalse and four real game-state hashes unchanged. This does not
prove Japanese game recognition or GUI task execution. Fresh read-only MuMu
foreground is FGO, so current Limbus reward-screen identity is unverified; no game
launch or input occurred. Evidence: main-task-foreground-readonly-verification.json.

862fullPython tests passed in66.52s/1Windows permission skip, including all six
expected identity refusals, busy lease and later explicit identity recheck.
Expected refusals now persist a zero-input task result without poisoning the
Agent callback state. Native six-task Resource parsing passed without input.
These source changes are not installed in the active GUI.

## October10 Lux successor reconciliation checks

Actual installed v0.1.2 native GUI renders the six main tasks, expanded Mirror
settings, independent update/device sections and imported Team2 twelve-card
order. Actual click remove/re-add and Save succeeded; persisted config retains
the same order with HongLu12. Native manual check returned the unsupported
maalimbus release-tag status. Evidence: build/native-settings-real-verification.json
and native-settings-20261010 original JPEG/hash manifest. No task/game input.
Normal relaunch exposed a distinct native window; reopened Team2 renders every
saved position correctly, including HongLu12. Restart visual persistence is
verified for that order. GUI task dispatch and public update installation remain
unverified; this does not prove live task execution or all settings editors.

24 focused tests and854fullPython tests passed in64.83s with one Windows
symlink permission skip. Altered/missing successor PNGs retain pending bytes
and send no input; malformed/non-object transaction files stop before observation.
Actual native six-task resources and retained menu/current active Mirror exclusion
passed without controller inputs. This source change is not yet installed and
does not prove live Lux stage selection, farming, spending or receipts.

## October8 versioned update candidate

Candidate5151009 has719manifest files, frozen Agent/Runner/launcher and pinned project/MXU/Maa source archives.703Python passed56.42s with one Windows symlink skip. Versioned232181675-byte ZIP andSHA256SUMS uploaded to a v0.1.1 draft; GitHub asset digest agrees with local SHA887f594e1824f91f0524e88cdf3cd3058fed0d00e309ab5d227d977f44afaadc. It is not a published stable update.

Production offline staging accepted the exact candidate. Real isolated installation from the existing desktop v0.1.0 files to v0.1.1 passed installed-Agent root/self-test and sentinel preservation; injected post-swap failure restored the validated installation. Desktop files were not replaced. Official isolated GUI bootstrap34480 exited and child18516 remained HIGH12288; limited-query process identity and native window title establish the exact app/version. Read-only native screenshot shows its welcome page. Main interaction, desktop new-version restart and public Release download are not accepted by that observation. No helper bypassed UAC or sent GUI/game input. The source Mirror ledger hash remains unchanged.

Evidence: build/versioned-candidate-real-verification.json, build/update-stage-verification.json, build/update-install-verification.json and evidence/runtime/native-deployment-ui/versioned-candidate-installed-ui. Dependency distribution audit and full unfinished task/locale/game scope remain open.

# Acceptance evidence

## October9 generic receipt chain audit

The new read-only audit rechecked the actual previous scoped paid6/weekly1 payout
from retained claim/confirm/receipt/pass input reports and five PNG-bound frames,
including independent HOME. Scope/count/frame/control/touch/intent/numeric
negatives refuse. Actual amounts come from receipt captions, without fixed250/81
rules. build/generic-reward-receipt-chain-real-verification.json proves only that
retained completed run. CurrentTeam7 paid5/weekly0 receipt remains unseen and
unauthorized; this audit sends no input and changes no transaction/ledger. Four
daily/lux/stamina task execution policies are still unfinished.

## October8 six native task entries

Installed50b9ae2 passed staged/installed Agent checks with17private files retained. Actual sameGUI14460 rendered six task choices and Mirror saved/single/rotation modes. Five own-window frames are hashed in `build/six-task-gui-real-verification.json`; task was disabled and saved-mode restored with autorunFalse. No game connection or GUI Start dispatch was performed. Actual native OpenGameTask PID20860 separately verified existing MuMu foreground without restart/input and preserved STAR_GRACES/active4734 ledgerhash. Cold launch and the four unfinished daily/lux/conversion flows remain unaccepted.692Python passed; new conditional queue UI is source-verified, not yet installed at this checkpoint.

Reviewed learning data preparation binds real verifier image hashes and groups whole runs into one split. Actual2samples/2episodes manifest has insufficient class coverage, training_readyFalse/model_trainedFalse/productionFalse. It is data preparation, not a trained black-box controller or game-learning acceptance.

## October8 unified local private state

Actual GUI57260 closed normally before binding/replacement. Both installed and source private directories were retained in a unique backup; source entered Team7 scope4734 was not changed.683Python passed,17focused and11package/preservation passed. Installed dd8cc4f Agent self-test independently reports the actual app runner root and source config private directory, with17private files preserved by replacement. `build/private-state-installed-verification.json` retains ledger hash and actual self-test output. This proves installed path/state resolution, not native GUI task dispatch or six-task completion. No game input or resources were used.

## October8 actual saved rotation and next entry

After the real scoped team2 Hard5 payout/HOME receipt, saved rotation5 selected
team7. Actual190556 Team7 touch once and selected-headerTEAMS#7 .996528,
190636 loadoutConfirm once,191203 level-warningConfirm once and191246 independent
STAR_GRACES zero-input observation prove the next entry. New scope4734bfe68803421c8d261dccbc9120be
is entered with no floors/victory/reward, no new star/module consumption.
`build/rotation-reentry-real-verification-20261008.json` preserves PNG hashes and
input targets/timing plus the previous receipt. This does not prove the new run's
Hard mode or additional clears.

The old loadout reconcile mistakenly abandoned each empty preparing scope across
bounded windows. Original a235/81e records remain in history; explicit original
input/hash/Team7/current-warning verification adopted the already-sent confirmation
into4734 without another touch. New preparing/pending/entered phases preserve
scope, persist both confirmation intents before input and reject retry/discard
of unknown pending.679Python and30focused passed; replay remains offline evidence.

Actual same PID57260 GUI eventually rendered native main/global settings, including
the GitHub update selector. Real launcher check cached a non-semver latest tag
maalimbus; corrected status is unsupported_release_tag. A newer public download,
installation and visible version restart remain unaccepted.

## October8 actual Hard floor3 clear, three complete receipts

094350 bounded120step task terminal14:03:57UTC/121inputs afterturnsubmission,
thenfreshreadonlyREWARD_CARD;100508 rewardpick/Confirm reachedfour-card0/2 and
stoppedbeforegiftinput. CompletewrappedMaterialInterferenceForceField and
BasePower/HP trial were offlineverified; actual100754 selectedMaterial and
MidwinterNightmare onceeach0/2→1/2→2/2.100819 Select+GET acknowledgements retained
fullMidwinter frame0003 andMaterial frame0004, thenextra three-freeofferframe0005.
Oldmissing-successor pending retained; explicit originalscope/input/target/touch/
PNGhash + independently validated freeoffer resolvedreceipt withoutreack.
101324 PhantomPain selectedonce; occludedrightbottomedgeSTOP keptpending. Five
native actual/selected/negative replays measuredvisibleleftsegment; explicit
originalinput/hash proof resolvedselection withoutreclick.101535 Selectonce
initiallystillGIFT_PICK stopped; freshreadonly actualPhantomGET then101637 oneack
reachedSELECTFLOOR4/Refresh/PackSearch. `build/floor-three-real-verification-20261008.json`
checksallthreeactualfullreceipts/PNGhashes/scope andnextfloor4, ledger[1,2,3].
542fullPython passed38.66s;3wrapped/BasePower and5threefree native caseszeroinput.
No module/lunacy/conversion/refill/finalpayout. Floors4–5/rotation/reentry/fullscope
stillopen. Inputsuccess/replay alone never counted asclear.

## October8 actual Hard floor2 clear and floor3 successor

091754 terminal13:26UTC/62inputs stopped before the four-card gift page. Current
trial costs include wrapped offense+HP, defense+HP and decimal damage modifiers.
Fresh093745 comma-loss OCR stopped with zero inputs; four native retained-frame
replay cases and31focused tests verified complete parsing/refusals. 528full tests
passed. Actual093859 selected Blood,Sweat,andTears andTomorrow'sFortune once each,
counter0/2→1/2→2/2. 093925 Select and two named GET acknowledgements produced full
Tomorrow'sFortune frame0002/Blood,Sweat,andTears frame0003, then actualTHEME_PACKS
frame0004/SELECTFLOOR3/Refresh/PackSearch. Old planner omitted this known successor
and stopped; allowance fixed without re-input. Explicit scope/receipt/title/PNG
hash/successor verification recordsfloor2, ledger[1,2],
`build/floor-two-real-verification-20261008.json`. Fresh readonly also confirmed
floor3. No modules/lunacy/conversion/refill or final payout. Floors3–5/rotation/
reentry and full goal remain open.

## October8 actual Lightning Rod acquisition within floor2

Prior084911 bounded task terminal12:58UTC after34inputs stopped before the single
counterless gift. 091114 sent one native randomized card touch, then ambiguity
STOP retained pending. Original before/after frames independently prove dim/no
outline to lit/four orange segments. Explicit evidence reconciliation checked
original scope, input, target/touch and both hashes, without another device input.
`build/lightning-rod-selection-real-verification-20261008.json` records selection.
Native five-case replay has zero device input and refuses missing title/refuse/
outline; 24 focused tests pass. 091508 then sent Select and one actual named GET
acknowledgement. `frame-0003.json` is Lightning Rod GET, `frame-0004.json` proves
MAP/ExploringFloor2/EmotionalJudgment. Transaction completed/pendingNone. No cost
consumed. Accepted floors remain[1]; this receipt does not prove floor2clear.

## October8 real floor2 entry and regular HUD recovery

084019 dragged Emotional Judgment once. First successor carried staleFloor1 and
stopped with theme pending; read-only084059 thenprovedExploringFloor2 and exact
Emotional Judgment, resolved at084129 startup withoutanotherdrag. Hard proof used
native narrowOCR .99996 behindthree independentpagecontrols; no loweredthreshold.
Regularencounter actual084129/frame0024 lacksWAVE and wholeOCRdigit1. Nativefour-case
replay provesTURN1 plus bothassignmentcontrols, with missingcontrols/digit refusing.
Actual084553 sentWinRate thenSTART once each andenteredanimation. No encounter
victory/floor2clear/finalreward acceptance follows. Python510passed; fullgoalopen.

## October8 real Hard floor1 and both named gift receipts

Actual081248 picked Golden Urn once after retained original Dimensional Recycle Bin,
with1/2→2/2. Native081512 Select produced full Dimensional Recycle Bin GET; its
acknowledgement produced Golden Urn GET; that acknowledgement reachedSELECT FLOOR2
THEME PACK. Unknown classification stopped all inputs. Native zero-input five-case
page-identity replay then fresh081811 independently classified the real successor,
and exact pending receipt/hash plus next-floor header resolved the transaction and
recorded floor1 in current d7c1499436f647208adc50860692a5c2/team2 ledger. No paid
reward, module/lunacy/refill/conversion input. Both names and successor paths are in
private transaction/proof files. Python508passed; page identity never grants mode or
pack drag. Current floor2 Hard/card glyph mismatch remains gated. No five-floor,
final payout, rotation/reentry, full ML or Release acceptance follows from floor1.

## October8 factory decision and native result recovery

Real050053 question pages showedYes/No withhelpercaptions; oldmin_length8 discardedactualchoices andkeptclickingProceed. Exactquestion/labels rule selectsNo; unknownbinaryquestionsstop. Native051115 senttwoNo in the alreadyactiveevent and reachedfactoryexplosion/30HP-loss result. Single051346 rightresulttouch then exposedexplicitCyborglostUpgradeFactoryAtWorkPassive; contextual051543 resultacknowledgement+Continue returnedBATTLE_HUD. This provesfactory-event recovery, not no-loss combat or floorclear. Latest051724GIFT_PICKcounter1/2 hasfirstDimensionalRecycleBin selected butuncommitted. Oldstop-page ran afterinput; nowbefore-inputveto tested. Floor/claim/rotation/reentry acceptance remainsopen.

## October8 actual corrected team2 deployment

`window-20261008-045214/frame-0008.png` visibly shows sinner-card ordinals4,6,1,2,8,12 /5,9,3,10,11,7, corresponding to requested deployment3,4,9,1,7,2,12,5,8,10,11,6. ClearSelection opened a reset question044512; a single scoped confirmation044740 yielded0/12. Each subsequent selection has fresh participant-count evidence and the persisted sequence agrees. Native local numericOCR replay on actual1/12,8/12,12/12 frames passed with no device input. Full Python490passed. First diagnostic battle realVICTORY044013/frame0043 is a battle result only; no floorclear, payout or complete-run acceptance follows from it. JP reset/pause localization and live JP remain unverified.

## October8 Hard floor1 map and failed inherited deployment order

Actual Hard theme page041437 and successor042100 ExploringFloor1/To beCrushed prove Hard entry and selected theme, not a clear. Current042218 BATTLE_HUD after WinRate, no START: pre-battle inherited Ryoshu/Meursault/Gregor/YiSang as positions1–4. Added remainingcards and12/12 is therefore NOT the requested saved order. Offline durable clear/count/sequence repair added; real reordered-team validation remains open. No current run combat victory, floorclear, finalclaim, or rotation/reentry acceptance.


## October8 team2 gifts and actual Hard mode

Employee Card and Portable Battery Socket selected under Charge with separate0/2→1/2→2/2 and row highlight proof, and each exact E.G.O Gift GET receipt plus next-page proof. Optional search refused once with no purchase. Actual Normal041201 switched once; fresh041437 provesHard via .92 glyph recognition despite low-confidence fullOCR. Current state is Hard floor1 pack selection, not a completed floor or run. No reward or rotation accepted. Full Python480passed before final added switch regression.


## October8 native star recovery, incomplete final goal

Actual team2 entry and base cards2,4,5,7 now have four exact debits totaling100, pool116→16. Remaining-starlight conversion unchecked with Cost0 was retained before confirmation. Latest fresh observation is INITIAL_GIFTS, no current Hard proof or floor/reward acceptance. Native retained-frame OCR repair covers 86 truncated to8; offline replay is recognition evidence only. New run scope discards no history and inherits no prior floor1. Durable transaction refuses unresolved inputs and changed scope/config/balance. Python479 passed before the additional current checkbox sample.


## 2026-10-07 the bonus question grants the reward, and a finished run is receipted

- **What went wrong.** `run-continue-21` (job `pwsh-508`, dir
  `evidence/runtime/window-20261007-203856`) walked the whole claim: 00:39:00 the reward
  modal's `Claim`, 00:39:02 `a_completed_run_spends_one_weekly_bonus_on_its_rewards` on the
  now correctly named `RUN_REWARD_BONUS` page, then the summary, the drive back to the mirror
  menu, a new entry, team pick, graces, gift and gift search — one clean pass. The ledger,
  though, filed that finished run as abandoned: `abandoned 476f23dc team 1 floors
  [1,2,3,4,5] victory true reward false` at `2026-10-08T00:39:35Z`. Victory and all five
  floors were there; only `reward` was missing, so `reconcile` read the next loadout as proof
  the game had dropped a run and threw the completion away — `completed` stayed at 1 and the
  rotation stayed on team 1, which is why the next dungeon came up on the same team.
- **Why.** `run_wiring.ledger_event` only treated `RUN_REWARD_CONFIRM` +
  `REWARD_CONFIRM_REASON` as the claim, but on this screen the input that hands the rewards
  over is the weekly-bonus question's own Confirm; and `reconcile` abandoned every active run
  it found at the loadout picker, including one whose ledger entry already said it finished
  and was paid.
- **What the script does now.** `run_wiring.BONUS_CONFIRM_REASON` joins `ledger_event`, so
  confirming `RUN_REWARD_BONUS` records `reward_received` (only when the run holds its
  victory; cancelling grants nothing), and `reconcile` files a `victory and reward` run as a
  **receipt** through `entry_returned` — settled time, `completed_runs` and the rotation all
  advance — abandoning only runs that never got paid. Its return value carries `how`
  (`receipt` / `abandoned`) for the window's journal.
- **Tests.** `tests/test_run_wiring.py::test_the_team_picker_receipts_a_run_that_finished_and_was_paid`
  drives floors 1–4, the summary and the bonus question, then asserts the picker receipts the
  run (no active run, `settled_at` set, rotation 1→2, nothing abandoned) and that seeing the
  same picker again files nothing. 429 passed.
- **Not claimed.** The live ledger was left as the game left it (rotation on team 1, matching
  the dungeon that is running); the repeated team-1 turn is recorded history, and the fix is
  only proven by the next run that settles under it. The bonus question's Confirm is pinned
  as the reward input on one live window.

## 2026-10-07 the weekly-bonus question is named however the OCR breaks its two lines

- **What stalled.** `run-continue-20` (job `pwsh-492`, dir
  `evidence/runtime/window-20261007-203340`) took the stage-clear panel's Confirm
  (`BATTLE_VICTORY → RUN_CLAIM`, 00:33:43) and the ledger filed `floor_clear 5` with
  `final_victory` at 00:33:47, then alternated `RUN_CLAIM ↔ RUN_REWARD_DIALOG` for eight
  clicks until `claim_family_made_no_progress` stopped it. The page it was really on is the
  weekly-bonus question: `frame-0009.json` reads it as **one glued line**
  `Spend your 'Weekly Bonuses, to claim the bonus [636,486,646,34] 0.97` above
  `× Cancel [704,718,142,42]` and `Confirm [1112,720,112,34]`, where the pinned pair reading
  (`evidence/runtime/window-20261007-171228/frame-0003.json`) has `... to claim the` plus
  `bonus rewards?` on two lines.
- **Why.** `spend_weekly_bonuses` demanded the line end in `the$` and `bonus_rewards`
  demanded `bonus rewards?$`, so neither matched the glued reading; the run summary's four
  words stayed readable behind the dialog and named the page `RUN_CLAIM`, so every click went
  to the summary's `Claim Rewards [1638,855,180,80]` and dismissed the question instead of
  answering it. The weekly bonus stayed at 2/3 throughout.
- **What the script does now** (`battle_victory` commit `63aa2aa`; this one follows it).
  `assets/resource/en/locale.json` reads `^Spend your '?Weekly Bonuses,? to claim the(?: bonus)?$`,
  and `src/maalimbus/screen/vision.py`'s `RUN_REWARD_BONUS` rule needs the question line (either
  `spend_weekly_bonuses` or `bonus_rewards`) with `Confirm` and `Cancel`, its first ROI widened
  to `(.33,.42,.68,.51)` to hold `[636,486,646,34]`. The rule already sat before `RUN_CLAIM`,
  so only the reading changed. The plan spends a weekly bonus only for a run the ledger holds
  as finished, and this run is one (`final_victory`), so the next window answers Confirm.
- **Tests.** `tests/test_vision.py::test_the_weekly_bonus_question_is_named_before_anything_is_spent`
  additionally pins frame-0009 (the glued line must classify as `RUN_REWARD_BONUS`) and its
  negative now removes both lines of the question, since either one names the page. 428 passed;
  `tools/probes/verify_anchors.py` reports 45 page(s), 0 broken.
- **Not claimed.** The glued reading is pinned on one frame only, and no run has yet been
  driven from this question through `reward_received` to `entry_returned` under the new rule.

## 2026-10-07 the stage-clear result panel is read even when its badge is misread

- **What stalled.** `run-continue-19` (job `pwsh-465`, dir
  `evidence/runtime/window-20261007-201340`) beat floor 5's boss and stalled at step 24 with
  `page_unreadable_after_waiting` — forty `window_unknown_wait` rounds on a screen whose only
  way forward is a button. Frames `.../frame-0218..0220.json` (00:30:03–00:30:17) are that
  screen: `Most Valued Employee` / `Damage Contributed 23%` and the boss portrait with its
  dialogue on the left, `Victory [1486,146,276,100] 1.0`, `EX-GLEAR [1334,162,180,86] 0.86`,
  `LV.91` / `EXP +0` / `3992/5178`, twelve Lv.60 cards and `Confirm [1638,831,164,48] 1.0`
  on the right (`build/live-stall-19.png`).
- **Why.** The `BATTLE_VICTORY` rule demanded both `Victory` and `EX-CLEAR`, and this frame's
  small print was read as `EX-GLEAR` — the C taken for a G — so the page fell through to
  `UNKNOWN` and was treated as an animation to wait out. That screen does not clear itself:
  its Confirm is the only forward input, exactly like the layout already pinned in
  `evidence/runtime/window-20261007-015542/frame-0130.json`.
- **What the script does now** (commit `battle_victory` badge rule). `src/maalimbus/screen/vision.py`
  accepts `Victory` in the top-right band together with either the badge's `EX-CLEAR` or the
  `Confirm` in the bottom-right band (`.78,.70,.96,.86`), with the live frame and the misread
  named in the comment. `assets/resource/base/anchors.json` lists frame-0220 as further
  evidence for the `battle_victory` page; its `battle_victory.confirm_button` geometry
  `[1638,831,164,48]` is identical on both frames. Plan, anchor and loop-guard exemption
  already existed (`src/maalimbus/mirror/window.py:262-272`, reason
  `victory_confirm_clears_the_result_and_carries_the_rewards`, listed in
  `tools/probes/window_step.py:97`), so only the reading changed.
- **Tests.** `tests/test_vision.py` pins frame-0220 in
  `test_the_result_page_is_read_when_the_badge_letters_are_misread` (the frame carries
  `Victory`, `EX-GLEAR` and `Confirm`, and it classifies as `BATTLE_VICTORY`; without the
  banner's own word the rule must not claim the page), and the older
  `test_the_victory_result_with_confirm_is_its_own_page` now removes **both** `EX-CLEAR` and
  `Confirm` before asserting the page is not claimed. 428 passed;
  `tools/probes/verify_anchors.py` reports 45 page(s), 0 broken.
- **Not claimed.** Only two frames prove the Confirm geometry (frame-0130 and frame-0220);
  the badge's small print has not been sampled at other resolutions or in the Japanese
  locale, and no run has yet been driven from this panel all the way to the next floor
  under the new rule.

## 2026-10-07 the wiped run is waited into its dialog, retried on a budget, and filed

- **What stalled.** `run-continue-18` (job `pwsh-447`, dir
  `evidence/runtime/window-20261007-195545`) fought floor 5 and was wiped: step 33 is
  `page_before DEFEAT` / `page_after DEFEAT`, `action record`, `reason page_is_observe_only`,
  `stopped page_is_observe_only` — nothing was sent on the one page that decides whether the
  run survives. The frame behind it (`.../frame-0222.json`, 00:10:26) reads the banner
  `DEFEAT [726,434,470,225]`, `Gebura [332,101,100,28]` and Gebura's three lines
  (`All of your employees are dead. Bur this moment into` `[446,43,482,26]`), and **none** of
  the dialog's rows yet, so it classified as `DEFEAT` and not `BATTLE_DEFEAT`.
- **Why.** `src/maalimbus/mirror/window.py:70` held `WAIT_PAGES = ('UNKNOWN', 'BATTLE_RESULT')`, and
  only `BATTLE_DEFEAT` has a plan (`window.py:267-292`: pick the `Retry Stage` row, then send
  its own `Confirm`, bounded by `--defeat-tries`; once spent it refuses with
  `defeat_retries_exhausted`, because accepting the deaths or leaving the run is the player's
  decision). The banner is a page that clears itself a moment later, like `BATTLE_RESULT`.
- **What the script does now** (commit `8baaeb1`). `DEFEAT` joins `WAIT_PAGES`, and both battle
  plans list it in their `expect`. Live proof that the dialog follows and the retry works:
  `run-continue-19` (job `pwsh-465`, dir `evidence/runtime/window-20261007-201340`) read
  `BATTLE_DEFEAT` at 00:13:43 and sent `the_wiped_stage_is_picked_for_a_retry`, then at 00:13:45
  `the_retry_is_confirmed_and_the_stage_starts_over`, and was back in `BATTLE_HUD` at 00:14:02
  submitting turns again (00:14:06, 00:15:18). `build/live-defeat.png`, captured after the stop,
  shows the dialog the game had already drawn by then: `Floor in Progress 5/5`,
  `All participating Sinners have been killed.`, `Remaining Units: 0/12`, and the three rows
  `Return to Stage Select` / `Retry Stage` / `Accept results and return to Stage select` over
  `✓ Confirm`.
- **The ledger is reconciled too** (commit `1a0374d`). `src/maalimbus/mirror/run_wiring.py::reconcile`
  files a run the game no longer holds: the loadout picker (`DUNGEON_TEAM`) is only drawn for a
  **new** dungeon — a run still in progress answers the entry with the Dungeon Progress dialog
  (`evidence/runtime/window-20261006-025617/frame-0002.json`: `Resume` / `Halt Exploration`) —
  so seeing the picker while the ledger still calls a run active means that run ended without a
  receipt (the wipe dialog's own `Accept results` row, which the player presses, not the script).
  The run is filed into `abandoned` with the floors it reached and the rotation stays put, which
  also keeps `settle` able to open the next run at all. `tools/probes/window_step.py` calls it beside
  the expired-session path and journals `run_reconciled`; `tests/test_run_wiring.py::
  test_the_team_picker_files_a_run_the_game_no_longer_holds` pins the archive, the rotation and
  the fact that no other page files anything. Full suite 427 passed.
- **Not claimed.** Nothing here shows which of the three dialog rows the player should prefer,
  that `Retry Stage` is free in every mode, or that a wipe always ends the run (the dialog itself
  offers the retry, so the run can continue). The retry budget lives in the window that is
  running: a fresh window starts counting again. Nor is anything claimed about the banner's
  animation timing beyond the one frame above.

## 2026-10-07 the turn dial is only the lit one, and the Win Rate press lights it

- **What stalled.** `run-continue-16` (job `pwsh-385`, report `build/window-run-continue-16.json`)
  ended after all 300 of its steps with its last 27 intents all reading
  `win_rate_is_the_proven_auto_assign_control` (targets `[1598,796,48,41]`,
  `[1600,792,46,45]` — the Win Rate caption itself) and **not one**
  `start_button_submits_the_assigned_turn`. The fight stood at TURN 3 for about 40 minutes
  (`build/live-stall-run16.png`), and the frame behind it
  (`evidence/runtime/window-20261007-184958/frame-1401.json`, 23:33:43) reads
  `Damage [1584,863,78,26]`, `Rate [1600,815,46,22]`, `Win [1604,796,40,21]`,
  `MAX [1636,39,62,40]`, `TURN [20,97,42,22]`, `1/10 [88,37,46,32]`, `3 [98,95,16,26]` —
  **no `START`**.
- **Why.** `src/maalimbus/mirror/window.py:804-816` sends the turn when the observation carries a
  `start_box`, and otherwise falls back to the Win Rate auto-assign; `start_box` comes from
  `battle_vision.start_button()`, which, when the START word is unreadable, reads the dial by
  colour inside `(0.60,0.66,0.78,0.88)` with `area>=4000`, `side>=60`. Of that window's 1103
  battle frames only `frame-0760.json` (23:17:39) and `frame-0912.json` (23:21:29) carried a
  readable START word, while the dial is drawn warm on 160 of 163 sampled battle frames in two
  size variants — `(1440,771,121,134)` area 5501 and `(1455,800,81,79)` area 1913, measured in
  1920 — whose centre `x` is about 1500, just outside the old band's right edge (`0.78*1920 =
  1497`). The old parameters answered on 11 of those 163 frames, so the fight was re-assigning
  skills instead of submitting turns.
- **What the script does now** (commit `624b067`, corrected here). The dial is read by its own
  shape inside the band `(0.58,0.60,0.82,0.93)`: `area>=4000`, side `100..160`, aspect at most
  `1.25`, and at least `28%` of its box filled. That keeps the **lit** disc and drops the dim one,
  and it also drops the wide warm highlights of the skill board that share the band — measured on
  `window-20261007-175552/frame-0307.png`, whose decoy `(1180,732,200,145)` area 5949, aspect 1.38,
  fill 0.21 sits beside the real `(1436,770,121,133)`, and on `frame-0083.png`
  (`(1113,676,172,264)` area 13468). The Win Rate/Damage captions start at `x=1584`, outside the
  right edge (`0.82*1920 = 1574`), so they cannot be mistaken for the dial, and the turn is still
  submitted only when the game itself draws its START word or its **lit** dial — nothing is
  inferred from the fight's state.
- **Why the dim dial is not the control.** A fresh window (`--label run-continue-17`, job
  `pwsh-403`, dir `evidence/runtime/window-20261007-194201`) used the earlier, looser thresholds
  and clicked `(1455,800,81,79)` seven times; TURN stayed 3 and no turn was submitted. On the
  stalled window the same input had already burned all 300 steps. The board draws that dim variant
  while the turn is still unassigned, and it lights the disc only after the Win Rate
  auto-assignment is pressed: `window-20261007-175552` pressed Win Rate at 22:43:44
  (`[1714,796,46,41]`) and `frame-1010.json` at 22:43:46 carries `START [1580,742,52,24]` with the
  lit disc `(1551,773,121,133)`, which was then submitted. Reproduced by hand on the stalled board
  with a single handed probe click at 1920 `(1623,816)` (`tools/probes/map_zoom.py --click`): the disc
  went from the dim 854-pixel blob to the lit 2474-pixel blob (1280 screen) and the START banner
  appeared, while the same screen had been static through 48 seconds of sampling.
- **Measured.** Of 1651 archived battle frames across
  `window-20261007-184958`, `window-20261007-175552` and `window-20261007-194201`, `dial_control`
  now answers on 691 and every answer but two is the disc's own `121x13x` box (the two exceptions
  are `138x141` and `137x136`, the same disc with its glow). `tests/test_battle_touch.py` pins both
  sides of the distinction: `test_the_dim_dial_waits_for_the_auto_assignment_instead_of_submitting`
  (frame-1401: no START token, `dial_control` and `start_button` both `None`, `begin_turn_plan`
  refuses with `turn_start_not_present`, and the offered control is the Win Rate caption) and
  `test_the_lit_dial_is_read_on_a_board_that_draws_no_start_word`
  (`window-20261007-175552/frame-0020.json`, 21:57:13, no START token, box `(1439,772,121,133)`
  entirely left of the captions, and it is what `begin_turn_plan` targets). Full suite 425 passed;
  `tools/probes/verify_anchors.py` 45 pages, 0 broken.
- **Not claimed.** Nothing here shows the dim state is *only* unassigned skills (the reading is
  that its board changes from bare chains to chains with `Clash!`/`REINFORCE` and arrows once the
  assignment lands), nor that one Win Rate press always lights the disc on every board, nor that
  the disc is the only control that can submit a turn anywhere else in the game.

## 2026-10-07 the factory floor's cyan path is walked, and the player is read from the flame

- **What stalled.** `run-continue-13` (report `build/window-run-continue-13.json`) stopped at
  step 113 on floor 2, "Automated Factory": two clicks
  (`map_node_click_is_the_only_proven_forward_input`) opened no panel
  (`map_click_opened_no_panel`, targets `[599,609,190,190]` then `[599,0,190,190]`), and
  three reads then found no candidate at all (`no_candidate_node_observed`). The page
  (`build/live-stall-113.png`) shows the flame in the lower middle with a bright cyan line
  leaving it for a `?` node in the upper right, with another `?` on the left and a grey node
  between them; `node_markers` found only two nodes on that frame and both were the player's
  own -- its flame and a reward chip under it.
- **Why.** `map_vision.path_end`'s mask only accepted the violet path floors 1 and 3 draw.
  Floor 2 draws it cyan, so the mask read nothing, the walk returned nothing, and the ladder
  of candidates fell through to the player's own node and the chip. Sampling the frame fixed
  the thresholds: a cyan mask needs `max >= 180` (below it the floor's own cyan grid joins the
  line into one 5.6k-pixel component; at 200 it breaks the line into three), and the target
  node sits about 470 px away, past the old `PATH_WALK_LIMIT` of 320.
- **What the script does now** (commit `3ee766d`). The mask takes the cyan line as well; the
  walk limit reaches one lattice step (560); and a far end within `PATH_SNAP` (70 px) of a
  ringed cyan node snaps to that node's pixel -- the path names which node, the ring names
  which pixel, and on the floor-1 frame the two disagree by 66 px. The archived floor-3
  reading `path_end(image, (960,672)) = (1123,641)` is unchanged at every cap.
- **The next window's first click still missed, for a second reason.** `run-continue-14` step
  0 read `frame-0002` -- caught mid-fade -- where the locomotive pair lands at (636,510) and
  the badge lift at (751,425) while the flame burns at (694,384). The old order believed the
  locomotive, which is 137 px from the flame, past `PATH_REACH`, so `path_end` again returned
  nothing and the click went to the hexagon between them. `player_readings()` now scores every
  reading by the flame under it -- restricted to the map band, because the header's sin
  counters are saturated yellow too and the whole-map centroid has already returned one of
  them (`evidence/runtime/window-20261006-233633/frame-0001.png`) -- and `map_clicks` walks
  the path from the other readings when the best one walks nowhere, since a path is drawn
  from the player and so can testify to where the player is.
- **Third stall of the same window: the story box over the victory banner.** Step 60 stopped
  `page_unreadable_after_waiting` after the wait budget (12 rounds) ran out. Frame
  `evidence/runtime/window-20261007-174525/frame-0159.json` reads `ICTORY` `[830,444,342,187]`
  .85 with the story lines ("... It's all thanks to their excellent classes. I've learned a"
  `[460,83,480,20]` .96) over the V, so `^VICTORY$` did not match and the result screen --
  which is only waited out, never clicked (`WAIT_PAGES`) -- was never named. The caption is
  now matched without its first letter. The story itself does advance on its own: consecutive
  frames keep changing (`frame-0191` .. `frame-0196`, six different hashes), so the next
  window runs with a larger `--unknown-rounds` rather than a click the player did not ask for.
- Tests: `tests/test_map_vision.py::test_the_player_is_the_reading_the_flame_agrees_with`,
  `::test_the_cyan_path_is_walked_even_when_the_player_is_read_mid_fade` (both pinned to
  frame-0002), `tests/test_vision.py::test_the_result_screen_is_named_when_the_story_box_covers_its_first_letter`
  (pinned to frame-0159), and the caption pin in `tests/test_battle_result_scene.py` follows
  the widened token. 422 passed; `tools/probes/verify_anchors.py` 45 pages, 0 broken.
- Not claimed: that every floor's path colour is covered (floor 2's cyan and floors 1/3's
  violet are the two seen), and that the larger `--unknown-rounds` is the right budget for a
  long story rather than a named story page.

## 2026-10-07 the claim's second question is answered from the ledger, not the page

- **The page asks before it spends.** Claiming the rewards a weekly reset left behind
  raises a second question: "Spend your 'Weekly Bonuses, to claim the / bonus rewards?"
  with `× Cancel` and `Confirm` over the dimmed reward modal
  (`evidence/runtime/window-20261007-171228/frame-0003.json`, sha `be5d7c3077df`).
  Window `--label run-continue-11` stopped on it as `page_is_observe_only` at step 1.
- **Why it is not a free click.** Weekly Bonuses are three per week and they reset rather
  than accumulate; an unfinished run auto-concedes when the week turns and that week's
  bonus is lost, though its cleared floors can still be claimed in a later week (Steam
  discussion of patch 1973530, thread 597403944640085425). So the page cannot answer for
  itself.
- **What the script does now.** The window names `RUN_REWARD_BONUS` and asks the ledger:
  `run_wiring.earned_its_payout()` returns true only for the run that finished its floors,
  by comparing the receipt's `settled_at` with the abandoned run's `abandoned_at` (a
  receipt now carries that stamp). A completed run answers `Confirm` and spends one; a run
  the game expired or the player gave up answers `Cancel` and keeps them. When the ledger
  holds an abandoned run but cannot say which settled last, it keeps them: not knowing is
  not a reason to spend a weekly resource.
- **How it went live.** `run-continue-12` step 0 reached that page first and answered
  `Confirm` -- the old fallback treated the team-4 receipt, written before receipts carried
  `settled_at`, as the newer record. The claim paid out (Weekly Bonuses went 3/3 -> 2/3,
  Weekly Projection Cap 0/1000 -> 10/1000) and the game levelled the battle pass, raising
  `Pass Level Up` (`evidence/runtime/window-20261007-171928/frame-0005.json`, sha
  `aa7c595bbc77`) over Before Entry. That notice covered the menu's own `Enter`
  `[1606,718,112,44]` while the menu stayed readable, so step 1 clicked the covered button
  and stopped with `unexpected_successor`.
- **The notice is its own page now.** `PASS_LEVEL_UP` is named before `MIRROR_ENTRY` (an
  overlay wins over the page it covers) and acknowledges itself; Before Entry accepts it as
  a successor. `run-continue-13` then walked `PASS_LEVEL_UP -> MIRROR_ENTRY ->
  ENTRY_CONFIRM -> DUNGEON_TEAM` on the rotation's own team 1.
- Not claimed: that `Cancel` at the second question keeps the same rewards unspent; the
  ledger's rule is the conservative reading.

## 2026-10-07 a weekly reset invalidates a run and the script files it

- **The game, not the script, ends the run.** Window `--label run-continue-8`
  (`evidence/runtime/window-20261007-164753`) met the weekly reset notice over floor 3
  (`frame-0252.json`, sha `525d45cc4e7b`: "The weekly record has been reset. / Moving over
  to the Window." with `Cancel` and `Confirm`). Declining it did not save the run: the
  window drove to `DRIVE`, entered the mirror dungeon again, and landed on
  `EXPIRED_SESSION` -- "The previous session has expired. / Please claim your rewards."
  (`evidence/runtime/window-20261007-170653/frame-0009.json`, sha `323539fd0c19`), which
  run-continue-9 reported as `DRIVE -> EXPIRED_SESSION unexpected_successor` at step 2.
- **What the script does now.** The notice is its own page and clicks `Cancel` (its
  `Confirm` is a forbidden control: it would leave the dungeon); the expired session is
  its own page and clicks `Confirm`, because the run is already gone and only the reward
  is left on the table (its `Cancel` is forbidden). After that Confirm the driver calls
  `run_wiring.expire()`, which files the run under `abandoned` with the floors it did
  reach and the proving frame, journals `run_expired`, and **leaves the rotation on the
  same team** -- an expired run was never completed, so no receipt is invented for it.
- **Why it is in the ledger at all.** Before this, a run the game threw away stayed
  `active` forever and no command could clear it (`seed_run_store` refuses a ledger that
  already holds receipts); `tools/run_ledger.py abandon --note` and this automatic path
  are the two ways out.
- Not claimed: that a weekly reset is predictable from anywhere the script can read
  before it fires.

## 2026-10-07 the rotation ledger advanced on its own after a completed run

- **The driven run closed its own loop.** Window `--label run-continue-7`
  (`evidence/runtime/window-20261007-162956`) was started from an active run at team 4
  with `--run-store config/user-run-ledger.json` and drove it to the end. The journal's
  four `run_ledger_event`s are `floor_clear 5` (20:31:29Z, frame-0025), `final_victory`
  (20:31:29Z, frame-0025), `reward_received` (20:31:34Z, frame-0029) and `entry_returned`
  (20:32:06Z, frame-0045).
- **The ledger now reads** `slots [5,4,1,6,2,7,3]`, **`rotation 2 -> team 1`**,
  `completed 1`, `active run none` (`tools/run_ledger.py --path
  config/user-run-ledger.json status`). Its receipt `8de51ee326254dada65ae776aa1c1e11`
  carries `team 4`, `floors [1,2,3,4,5]`, `victory true`, `reward true`, and one evidence
  frame (with sha256) per event: `floor_clear-1 ->
  evidence/runtime/window-20261007-134338/frame-0307.json`, `floor_clear-2 ->
  window-20261007-140234/frame-0271.json`, `floor_clear-3 -> .../frame-0375.json`,
  `floor_clear-4 -> .../frame-0814.json`, `floor_clear-5 -> .../frame-0025.json`,
  `final_victory -> .../frame-0025.json`, `reward_received -> .../frame-0029.json`,
  `entry_returned -> .../frame-0045.json`. The next run then entered on team 1 on its own
  (`SHOP -> SHOP_LEAVE -> MAP -> NODE_PANEL` in the same journal).
- **Why it had not advanced before**: `run_wiring.ledger_event` finished a run only when
  `RUN_CLAIM` saw five cleared floors, but floor 5 can never be proved from a map page
  (there is no floor 6 to stand on), so `RUN_CLAIM` now settles floor 5 and then the
  victory itself (commit `a961044`); the driver's `record_ledger_event` asks that page
  repeatedly until it settles nothing new, and the report field is the `ledger_events`
  list.
- **Stalls this pass fixed**, each with a live frame and a test: the map forgetting that a
  spot it already tried is still the step after the event ends (`MapProgress.leave`,
  commit `ba0f5a3`), the battle HUD's wave counter losing its leading digit (`/10`, commit
  `cbb4b7f`), a story cutscene skipped three times tripping the same-plan guard on the one
  skip that revealed the check page (commit `3e5e1ba`), and `--flow launch,to_mirror,
  enter_mirror` chaining a cold start into a driven run (commit `d57b020`).
- **Not claimed**: no live JP/MXU evidence, no Enkephalin conversion, and the rotation
  ledger has no abandon path yet, so a run that ends on a wipe (the `BATTLE_DEFEAT`
  "Accept results" row) stays open until the next settlement or a manual reseed.

## 2026-10-07 five floors cleared, rewards claimed, the run re-entered

- **Five hard floors, live.** The window drove one dungeon from floor 1 to the floor-5
  boss and out: `build/live-after-victory.png` is the "Exploration Complete" settlement,
  Floor 1..5 each `6/6`, Total Progress `100%`, Last Reached
  "Mirror of Names and Spiders / Floor 5 [NORMAL]", Starlight 60 + 15x1.000 - 60 = 15,
  Pre-dungeon Reserve 7541 + 75 - 60 = Net 7,556. Runs: `build/window-run99.json`
  (floor-5 boss battle), `build/window-run101.json` (victory screen cleared).
- **Rewards claimed, then the run re-entered.** The settlement's Claim is the first of
  three pages: `RUN_CLAIM` -> `RUN_REWARD_DIALOG` -> `RUN_REWARD_CONFIRM`
  (`build/window-run104.json`, 8 steps, 9 clicks). The window then walked home -> Drive
  -> mirror entry -> entry confirmation -> the rotation slot on `DUNGEON_TEAM` -> level
  warning -> star graces -> initial gifts -> refused gift search -> theme pack -> map ->
  node panel -> deployment -> battle -> map again, 30 steps all passed
  (`build/window-run106.json`), and the next run kept progressing
  (`build/window-run108.json`, `build/window-run109.json`, `build/window-run110.json`).
- **Pages this pass had to name** (each with anchors, a plan branch and tests):
  `BATTLE_TIP` (the "Skill Effects" card popup that covers the HUD, commit `b18ce58`),
  `BATTLE_VICTORY` ('Victory' + 'EX-CLEAR', a screen that does not clear itself, commit
  `208866c`), `RUN_CLAIM` (commit `6f8aae9`), `RUN_REWARD_DIALOG` (commit `08526bb`),
  `RUN_REWARD_CONFIRM` (the "Claim the rewards?" confirmation, whose Cancel is in
  `FORBIDDEN_CONTROLS`, commit `52e5152`).
- **A loop the per-page guard could not see**: `RUN_REWARD_DIALOG <-> RUN_CLAIM` ping-pong
  passed the per-page guard every time because the page label really changed, so a claim
  family budget (`CLAIM_FAMILY`, `--claim-tries`, default 6) now counts steps spent inside
  the family; and `map_clicks` offers a step read off the frame (`lit_icon`) before the
  badge lift, because run107 spent every click on four lifted badge boxes while the red
  "?" node's own icon at `(1087,409)` was the step (a manual 1920-space tap on
  `(1080,428)` opened its panel; commit `7a17842`).
- **Since superseded**: that pass still used the fixed `--team 5`, but the rotation ledger
  has since advanced itself on a completed run — see the section above. Still not claimed:
  live JP/MXU evidence and Enkephalin conversion.

## 2026-10-06 first real battle entered, fought and won from the map

- With the discovery-based binding (MuMu's own adb, `EmulatorExtras` screencap,
  `AdbShell|MinitouchAndAdbKey|Maatouch` input) the bounded stepper advanced the real
  battle: `START` clicks moved the HUD from turn 1 to turn 2, and the following turn
  resolved into the victory sequence — "…have dealt a fatal blow to your enemies",
  `Gain Corpus Ingredient`, `Sloth DMG Up +1`, `TOTAL 132`
  (`evidence/runtime/battle-step-20261006-013320/frame-0001.png`). This is the first
  actual combat progress from the stopped 231221 session, and it used one bounded
  click per step with no key input.
- The `START` word is a banner above the real button: clicking the label did nothing
  until `battle_vision.warm_control()` read the warm control blob beneath it, so the
  pinned geometry is label `(1060,738,66,30)` versus control `(1038,771,121,133)`.
  The auto-assign bands also had to widen (`.58-.74` / `.58-.75`) because the board
  shifts the buttons to x 1300-1362; both layouts are pinned.
- Blocker found and stopped on: after the victory sequence the HUD shows `TURN 3`
  with `Win Rate`/`Damage` present but never a `START`. Eight successive bounded
  `auto_assign` clicks produced no state change, so the loop was stopped and the
  stepper now reports `auto_assign_had_no_effect` instead of repeating it. Whether
  that turn needs a manual skill assignment, a different control, or is an
  end-of-battle state is undetermined; no further input was sent.
- Not claimed: no floor clear, no reward receipt, no rotation or re-entry. The run
  remains mid-battle at turn 3.

## 2026-10-06 authorized entry into the first battle from the map

- With the same gated authorization, one click on the pre-battle team page's
  `Battle!` action (`battle_box (1674,859,144,44)`, sampled target `(1755,883)`,
  delay `689ms`, foreground unchanged) started the run's first battle. The team page
  was the one reached from the map node, showing `Preset #1 / Zilu/Zigong` with
  `2/12` participants; the user authorized proceeding exactly as shown.
- Successor page: the combat HUD — `WAVE` `(16,39,54,30)` and `TURN` `(18,95,44,24)`
  captions with the `Win` / `Rate` / `Damage` readouts, skill slots with SP counters
  and the twelve-slot party bar (`evidence/runtime/team-page-battle-20261006-010230/frame-0007.png`).
  So the real entry chain is: map click -> node info panel -> `Enter` -> pre-battle
  team page -> `Battle!` -> combat.
- `map_vision.pre_battle_team_page()` / `battle_target()` identify that page from its
  own `Clear Selection` and `Battle!` captions (participant counts recorded as
  context), and the agent now reports scene `PRE_BATTLE_TEAM` instead of the generic
  `TEAM_LIBRARY`. `battle_vision.battle_hud()` identifies the combat HUD from its
  `WAVE`/`TURN` captions and the agent reports scene `BATTLE_HUD`; its gold bitmap
  values are recorded as `None` when this OCR misses them rather than being guessed.
- Not claimed: no turn was submitted, no skill was selected, no damage, victory,
  floor clear, reward or rotation follows from this. Android touch battle control is
  **not implemented** (the Windows `P`-key planning path is forbidden on Android by
  `docs/design.md`), so the battle is parked awaiting a decision.

## 2026-10-06 authorized single-node probe and the panel -> team flow

- With an explicit user authorization and the gated probe (nonce in
  `build/map-probe-authorization.json`), exactly one click was sent at the sampled
  target `(997,452)` inside the node requested at `(1005,465)`, delay `481ms`,
  foreground unchanged before and after. Successor: the node info panel, not a
  battle (`evidence/runtime/map-probe-20261006-000748/frame-0002.png`). So a click
  on the map opens a node info panel carrying `Clear Rewards`, an `85` reward icon
  and an `Enter` action; the map pans while the panel is open.
- `src/maalimbus/mirror_map/map_vision.py` gained `node_panel()`/`enter_target()` (identity =
  exactly one `Clear Rewards` caption plus exactly one `Enter` in their own bands;
  title and numeric costs recorded as context only) and the agent promotes that page
  to scene `NODE_PANEL`. A regression pinned to that actual frame asserts the panel
  is not a map header; the retained map frame is asserted not to be a panel.
- A second single click on that panel's `Enter` (`enter_box (1668,780,124,63)`,
  sampled target `(1705,815)`, delay `712ms`) reached the **pre-battle team /
  identity selection page**, not a battle: `Preset #1 / Zilu/Zigong`, twelve
  identity cards with two marked `SELECTED`, right-hand `SIN | COST`, `Details`,
  `Clear Selection`, `Total Participants 2/12` and a `To Battle!` action
  (`evidence/runtime/map-settle-20261006-000930/frame-0001.png`). The production
  classifier reported `TEAM_LIBRARY` for this page, so its scene identity is still
  open.
- No input was sent twice, no key was sent, and no floor clear, battle, reward or
  rotation is claimed. The game is parked on this team page; no preset was changed
  and `To Battle!` / `Clear Selection` were never pressed.
- Open: the team page's true scene identity and its preset-to-saved-team mapping,
  which must be resolved before the rotation ledger's `index 2` continuation can
  select the right team and continue.

## 2026-10-06 upstream and live comparison of the map node grid

- Pinned LALC 431b432 ships two trained classifiers: `mirror_legend` with eight node
  classes (abnormality/boss/elite/focused/regular encounter, event, shop, empty) and
  `mirror_path` with nine `00..22` cells over six regions. This is recorded as
  reference vocabulary only; no model or weight is imported.
- `tools/probes/compare_lalc_map_regions.py` sampled LALC's six path regions on the live
  MuMu capture at the 1440x810 authoring scale and at half scale. The six slots fall
  in the dark upper-left quadrant (bright ratios 0.0000-0.0814) while the drawn nodes
  span a wider area, so LALC's coordinates are not this page's node coordinates. The
  comparison is read-only and sends no input (`build/map-region-comparison.json`,
  `build/map-region-annotation.png`).
- Consequence kept explicit: node identity, the panel's cleared/uncleared meaning and
  the option-selection successor are all still unproven, so no node is clicked. The
  first step of any live continuation must be a single observed-node click with its
  successor page recorded, not an assumed grid.

## 2026-10-06 live MuMu verification of the map identity

- A read-only MuMu probe (`tools/probes/probe_adb.py`, actual address `127.0.0.1:16416`,
  foreground `com.ProjectMoon.LimbusCompany`, input method `Null`, no input) shows
  the game is still on `Exploring Floor 1 / To be Cleaved`, 7548 Starlight and 600
  Enkephalin, matching the retained `231221/terminal.png` state.
- `tools/probes/verify_map_live_crosscheck.py` ran the real Maa OCR over that live capture
  and over the retained frame: both classify as scene `MAP` and both identify floor
  `1` with pack `To be Cleaved`; the header box scales exactly 1.5x between the
  1280x720 and 1920x1080 captures. No controller input in either run
  (`build/map-live-crosscheck-verification.json`).
- `tools/probes/map_live_observe.py` then executed the real pipeline node against the live
  emulator through an `Maa AdbController` with `Null` input: scene `MAP`, floor `1`,
  pack `To be Cleaved`, and route `current_position_not_proven` with `next_node`
  null. `stop_confirmed` true and no click, swipe or key was ever sent
  (`evidence/runtime/map-live-20261006-000159/result.json`).
- The node is now the first legal continuation from the stopped session:
  `MapObserve` (DirectHit, `limbus_map_observe`, `max_hit` 1, `on_error`
  `LimbusUnknown`) in `assets/resource/base/pipeline/mirror.json`, with its action
  registered in `tools/run_native.py`. `tools/probes/verify_map_observe_replay.py` replays
  that exact node: the map frame succeeds with zero input, the pack page fails
  closed (`build/map-observe-replay-verification.json`).
- Still unproven and still un-clicked: node identity, current-position proof, floor
  routing, battle, floor clear, reward and rotation. Route stays an explicit
  refusal until a live frame proves a current position and an unvisited node.

## 2026-10-05 offline map identity repair

- `src/maalimbus/mirror_map/map_vision.py` now identifies the Mirror Dungeon map page from the
  localized floor header plus the theme-pack line beneath it; artwork, currency and
  season icons are never anchors. `agent/recognition.py` promotes only that page to
  scene `MAP`, and `ThemeObservation` records `theme_map_postcondition` with
  `selected` true solely when the fresh floor header names the pack this run planned.
- Actual Maa OCR/recognition replay over the retained `231221/terminal.png` (binary
  `build/portable check 249aba9398a84dbfacd55c2b79065cd7/maafw`) identifies scene
  `MAP` and hits only `OfflineMapHeader`; the retained pack page is not promoted and
  hits no map node. The replay controller asserts that click/swipe/touch/key are
  never called: `build/map-frame-replay-verification.json`, no device input.
- Route reading stays an explicit refusal. The retained map frame shows no provable
  unvisited node, so `route_decision` returns `current_position_not_proven` and
  records no click target; `tools/probes/verify_map_replay.py` deliberately sends no input.
- 153 Python tests pass (145 before this change). Node identity, floor-1 routing and
  any live continuation from the stopped session remain unproven and unauthorised.

## 2026-10-05 23:13 actual downward pack selection

- Real-frame Maa intercepted replay passed five cases: one downward Swipe on the
  original230455/frame-0001.png, zero on missing mode/header/Refresh and altered
  covers with uncertain HARD OCR. No device in replay; unchanged post-frame keeps
  selected false. Terminal frame OCR also failed closed, retained as a robustness
  issue rather than a threshold relaxation.
- Actual MuMu session231221 used Maatouch once to drag To be Cleaved downward,
  after foreground/process/lease checks. Fresh terminal.png visibly proves entry
  into Exploring Floor1 / To be Cleaved map. Result stoppedconfirmed, UNKNOWN,
  verified_clear false. Map classification/routing must be repaired offline before
  further input. This is live pack-selection evidence, not floor completion.

## 2026-10-05 23:05 free receipts and Hard selection page

-224322 acknowledged first named free gift, exposing the second named receipt.
  224508 acknowledged second receipt, exposing extra gift search. Fresh224916
  verifies both Owned labels and distinct catalog icons; this is initial gift
  ownership evidence, not final dungeon rewards. Unknown new page stopped input
  until classification and ownership proof were repaired offline.
-225222 refused extra gift search at0/3 and zero selected cost.225439 confirmed
  Forgo;225512 read-only capture showed Normal floor1 packs.230146 toggled Hard
  once; highlighted mode recognition failed closed and was repaired offline.
  230455 fresh native proof confirms HARD, clears only difficulty pending, and
  retains `terminal.png` with all three pack names. No pack drag has occurred.
- Latest complete Python suite:145 passed. Maa replay checks cover wrapped receipt
  names, Owned icon identity, modal veto, free-search refusal and highlighted Hard
  mode. Derived images are not live selection or map proof. User's downward-drag
  instruction agrees with native Swipe; actual-frame geometry validation and live
  map postcondition remain pending. No floor or final reward is accepted.

## 2026-10-05 22:36 initial gifts

- Read-only actual MuMu222911 unchanged at0/2. Native223048 clicked the independently
  OCR-identified Bleed header for saved team1, exposing three actual candidates.
- Native223230 selected first priority Wound Clerid. Read-only proof task223418
  verified fresh exact title, row1 selection border and1/2; uncertain intent was
  retained until that proof. Native223506 selected second priority Little and
  To-be-Naughty Plushie; fresh exact title, rows1/2 and2/2 confirmed in-frame.
- Native223639 submitted2/2 once. Actual terminal screenshot shows Wound Clerid
  E.G.O Gift GET modal. Task is stoppedconfirmed; no receipt Confirm sent yet.
  Retained private pending prevents repeat Commit. Gift GET does not prove any
  floor clear or Enkephalin-module reward receipt.
- Actual Maa intercepted group/pick/proof/commit replays passed original/changed
  icon cases and rejected missing counters, wrong profile/foreground, wrong title
  and absent selection marker. No incomplete/unverified intent is reset by replay.
  Retained GET observation native Maa OCR passed with zero input; GET title without
  independent Confirm vetoes underlying selection UI. Python full143 passed before
  last veto change;12 focused tests passed afterwards.
- Next: bounded per-gift acknowledgements, actual Hard difficulty and floor1 entry;
  all remaining full-goal acceptance remains open. FGO was not reopened.

## 2026-10-05 22:27 MuMu star stage

- Latest usage refresh allowed ordinary work (58% five-hour/76% weekly consumed).
  No credits purchase/reset. Verified one foreground Android package and shared
  controller lease for each bounded session. CLI now records its actual Windows
  executable/PID/integrity before constructing the controller; latest PID35540
  ended with `stop_confirmed:true`. No MaaLimbus/FGO controller remained in CIM.
- Real entry confirmation, saved team1 row/header confirmation, low-level warning
  and star page retained in215631,220118,220441 sessions. Tutorial was already
  absent at the relevant initial frames: no native tutorial-exit success claimed.
- Real single-choice sessions222020/222045/222108/222131 selected Lix1,3,4,6.
  Each fresh available balance matched prior minus10/20/30/40, ending7. No Enhance.
- Session222313 entered the confirmation modal and stopped; its default conversion
  was checked. Session222509 disabled it; actual terminal frame shows unchecked
  checkbox and Cost0. Session222652 confirmed and actual terminal capture shows
  initial E.G.O Gift selection, count0/2. All are retained real Maa captures, not
  derived images. Owned7541 is visible before confirmation; final settlement and
  clear still unproved. No gifts/floors/rewards have been accepted yet.
- `build/star-replay-verification.json`: source/changed-buff/derived-balance plus
  missing-grid/over-budget/pending-input. Derived balance is explicitly synthetic.
  Entry/conversion/confirmation replay reports retain native Maa OCR/TemplateMatch
  with intercepted clicks and zero-input negative cases. Full suite143 passed.
- Local Lix import saved/read back seven profiles and preserved rotation/deployment;
  latest user's1,3,4,6 overrides older1,4,5,6. Highest-level compatible identity policy
  is offline-only; no actual automatic roster/filter/identity-switch acceptance yet.
- Remaining: initial gifts/native Hard floors1–5, reward receipt and module budget,
  team rotation/re-entry, native automatic formation/MXU settings, JP real pages,
  Windows/PI/package/update validation and FGO error option/Release. Goal stays active.

## 2026-10-05 MuMu continuation

- Usage allowed: 26% five-hour and 72% weekly consumed at start. No credits bought/reset.
- Clean initial git state; latest previous Limbus evidence was October 1. Old recorded
  PID39436 absent. New controllers65148/47524 paths/arguments/parents read via CIM;
  shared OS lease held throughout and confirmed task stop before subsequent observation.
- Maa AdbController Encode screenshot + Null input captured already foreground Android
  `com.ProjectMoon.LimbusCompany` at 1920x1080. No game restart.
- Maatouch actual navigation: HOME -> Drive -> mirror entry. Retained original and
  changed-art home/menu frames pass actual Maa OCR/Pipeline with intercepted clicks;
  missing independent anchor produces zero input. Random inset targets and 180..480ms
  pre-delay retained in recognition journals. Full suite128 passed before tutorial guard.
- Enter was attempted against underlying text while a tutorial was present. Postcondition
  did not occur; session stopped confirmed. Read-only terminal frame proves tutorial remains.
  Added tutorial veto; dismissal and this final guard require offline/native verification.
- `evidence/runtime/live-20261005-214739`, `live-20261005-215020`,
  `adb-probe-20261005-215059`; `build/home-replay-verification.json`,
  `build/drive-adb-replay-verification.json`. No resource purchase/refill/conversion.
- No five-floor clear, reward receipt, deployment/rotation/re-entry, JP live acceptance,
  MXU Android preflight integration, new Windows package or FGO Release claimed.

## Custom deployment choices and callback failure boundary

- Twelve PI child dropdowns apply only in custom mode. All twelve positions must
  be complete and unique before atomic save; other teams/preferences are retained.
- A derived replay exposed an exception escaping Maa's ctypes callback and
  continuing old-order selection. All recognition/action callbacks now explicitly
  fail and latch the Agent instance closed, even if journal writes fail. (Since
  2026-12-20 the latch lasts until the next main task of the list begins.)
- 125 tests, 17 actual Maa derived deployment cases and seven battle-planning
  regressions pass. Six callback faults produce zero clicks, no order proof or
  battle start. `build/deployment-replay-verification.json` retains actual errors.
- Clean d14d119 Windows development package: 622 manifest hashes/self-test pass.
  Nine frozen-Agent deployment IPC cases pass, including custom save and five
  invalid-config/evidence cases with zero input. Four frozen-Agent battle
  regressions pass (1/1/0/0 P), plus three source navigation regressions.
  `build/packaged-deployment-replay-verification.json`,
  `build/packaged-battle-replay-verification.json`, `build/battle-package-integrity.json`
  retain this package's scope. No release, game controller, GUI replacement or UAC.
- The old 08c2adc GUI exited normally. Actual d14d119 MXU displays positions1..12;
  changed positions1/3 survive normal exit/restart, with all twelve persisted
  options identical. New GUI PID23688 is disconnected, one unchecked task,
  auto-run false; no live game task, input or UAC. Frozen Agent replay resolves
  these actual saved choices against installed PI, saves the full order and
  selects the first three derived slots while retaining the other team/preferences.
  `build/native-deployment-ui-verification.json` and
  `build/mxu-deployment-options-replay-verification.json` retain evidence.
  GUI Start dispatch and live geometry remain unverified; five floors/rewards/
  rotation are incomplete. Game remains HIGH/minimized; no permission bypass.

Each requirement needs implementation plus matching verification scope. Status is not inferred
from a task returning success, a manifest loading, or a process staying alive.

| Requirement | Current status | Required evidence |
| --- | --- | --- |
| Maa Win32 native input/screenshot | Capture verified; live input blocked by game HIGH vs Maa MEDIUM integrity | Running game capture and recognized click with page postcondition |
| PI V2 labels and EN/JP resources | Maa resources parsed; native Chinese MXU/controller/task/12-position display verified; EN/JP game acceptance pending | Actual Maa parser + MXU UI |
| Variable cover/background recognition | Actual Maa saved-frame replay: reference, changed cover, unknown | Four supplied frames + live frame; negative and changed-art replay |
| Saved teams / deployment / rotation | Library and experimental deployment-order derived replays passed; profiles persist; live deployment/rotation pending | Save/restart persistence + two different confirmed dungeon teams |
| Five hard floors | **Verified live 2026-10-07**: `build/live-after-victory.png` is the "Exploration Complete" settlement with Floor 1..5 each 6/6, Total Progress 100%, Last Reached "Mirror of Names and Spiders / Floor 5 [NORMAL]" | Floor 1..5 battle and completion observations |
| Battle planning / turn execution | Live Win Rate auto-assign plus START turn submission and the victory/result screens (`BATTLE_VICTORY`) are driven live (`build/window-run99.json`, `build/window-run101.json`); full selected-skill/clash/survival proof still pending | Full selected-skill/clash/survival proof + actual turn and victory/map return |
| Rewards then repeat | **Verified live 2026-10-07**: the settlement's Claim goes `RUN_CLAIM` -> `RUN_REWARD_DIALOG` -> `RUN_REWARD_CONFIRM` (`build/window-run104.json`), then the window walks home -> Drive -> mirror entry -> entry confirmation -> the rotation slot on `DUNGEON_TEAM` -> grace/gift/theme -> map again (`build/window-run106.json`) and a second run is in progress (`build/window-run108..110.json`); advancing the rotation **ledger** to the next team is still the fixed `--team` argument | Reward receipt and next-run entry with next team |
| Gifts / enemy buffs / theme pack selection | Floor gifts and weighted theme-title/native drag derived replays passed; enemy buffs and full-loop integration pending | Live selection quota, confirmation, acquisition and next-floor postcondition |
| Human-paced jitter and bounded sessions | Finite Maa node hits; inset clicks/delays, bounded setup/stop jobs and monotonic CLI deadline tested | Full-run cancellation and timeout checks still required |
| Stamina conversion / refill budgets | Pure budget boundaries passed; no spending implementation yet | Zero-spend default, budget boundaries and balance postconditions |
| Mail / daily rewards | Design | Claimed/empty mailbox and mission reward evidence |
| GitHub update / rate-limit resume | Metadata/cache and isolated download/checksum/manifest staging implemented; 612-file development ZIP offline staging passed. MXU UI and installer pending | Public asset download + installed version/config preservation + rollback |
| Windows package | Local development package built; packaged Agent IPC replay passed; MXU UI/live acceptance and release audit pending | Portable build + actual UI/runtime + installed version/config preservation |
| FGO error option and Release | Error option built/installed, config preserved; actual GUI exit + public Release pending | Option persistence/error action; full release gate + published asset |

## 2026-10-01 evidence

- 39 tests passed (policies, profile/ordered run persistence, Windows identity,
  team positions, EN/JP strings, GitHub deadlines and error/cache behavior;
  includes a real Windows two-process controller-lock exclusion test).
- Actual Maa 5.12.2 parser/OCR/Pipeline: three navigation replay cases and six team
  library cases passed. The #2 title change and resource dialog are derived fixtures.
  Already selected, missing slot, stuck click, paid dialog and unknown behavior are
  verified offline. User frame #2 is the Sinners library, not dungeon deployment.
- Live read-only Windows process identity: game integrity RID 12288; controller
  RID 8192. Earlier Seize calls did not change the page. All task entries now check
  identity/privileges before input. No new live click attempted after this finding.
- `build/native-replay-verification.json`, `build/team-replay-verification.json`,
  `build/windows-preflight.json` are local evidence, excluded from release.
- FGO prepublish audit returned ready with a missing-project-license warning;
  this is a privacy/source-tree audit, not full-suite or release validation.
- FGO's full current Python suite subsequently passed 710 tests after stale
  controller-scenario timing/retry assertions were corrected. Production behavior
  unchanged. Error options, license and release package/publishing are still pending.

## Runtime bounds refresh

- 43 tests pass, including finite pending setup/stop jobs, timeout cancellation,
  interrupted sessions and the distinction between task status and dungeon clear.
- CLI setup/load time now consumes the same monotonic session budget; wall-clock
  changes cannot extend it. If a stop does not complete, `stop_confirmed` remains
  false and the controller lease stays held until the process exits.
- Game PID40196 is still HIGH integrity RID12288; the inspected Python controller
  is MEDIUM RID8192. This is a read-only refresh, not a new live attempt.

## Floor-gift recognition refresh

- 48 tests pass. Imported 332 public cropped gift icons from pinned LALC with
  per-file hashes/source paths and keyword groups. Only local reward labels,
  ownership strips and gift icons are considered; covers/identities are not.
- The production recognizer supports `FLOOR_GIFTS` / `gift_mode: recommend` with
  a configured team. Owned is associated by column, block-list wins, uncertain
  titles/icons and overlapping candidates are refused. The default rank remains
  unowned preferred → unowned other → owned. Each ranking retains target/provenance
  and explicitly sets `selected=false`, `reward_received=false`.
- Actual Maa OCR/CustomRecognition/Click routing passed five derived public-icon
  cases: preferred, owned preferred, all blocked, paid zero-input and icon-only
  identity with the JP resource. This does not verify Japanese rendered text,
  selection quota, reward confirmation/receipt or a live floor transition.
  The helper is not yet wired into the full dungeon loop.
- Three navigation and six team-library Maa replay regressions passed. Private
  local result: `build/gift-replay-verification.json`.
- Original FGO installation is now clean 36e2f79, with nine configuration files
  preserved and a retained rollback directory. Packaged Agent replay passed;
  GUI error-option/exit and public Release remain unverified/unpublished.

## Native Windows launcher and continuation schedule

- Compared MaaEnd's published `assets/interface.json`: Win32 foreground/background
  controllers declare `permission_required: true`. LALC's `update_to.bat` starts
  its application with standard Windows `RunAs`. MaaLimbus now declares the same
  permission requirement and includes `tools/start_native.ps1` with normal UAC.
- Launcher/wrapper scripts parse successfully. The wrapper invokes only the native
  bounded Maa CLI, records separate stdout/stderr, and enforces the exact created
  process's outer deadline. Identity and one-controller gates are preserved.
- A real UAC request was issued this turn; Windows returned operation cancelled.
  No new wrapper/runner or live transition was established. No permission was
  bypassed and no second request was issued. The game remains at Before Entry.
- App heartbeat `maalimbus` is active every 30 minutes on the current thread.
  It checks usage availability and resumes the entire goal after limits recover,
  remaining quiet on unchanged/limited state. This is scheduling proof, not proof
  of future executions or live dungeon completion.

## README and license reference correction

- Chinese/English README now follows the pinned MaaFramework title/badges/language,
  introduction/start, statements/licenses, development, acknowledgements and
  communication structure. Actual feature coverage remains explicit.
- Original MaaFramework LGPL and Lix AGPL notices remain; the GNU GPL v3 text
  referenced by LGPL has been added. Main-project AGPL was a project choice,
  not a framework requirement; no third-party material was relicensed.
- `docs/setup/readme-license-reference.md` maps the user's four specified references
  to the current application and lists remaining packaging/artwork rights gaps.
  Documentation alignment is not evidence of live completion or release readiness.

## Local Windows package and packaged IPC verification

- Fixed frozen Agent/Runner root resolution and import-time native library setup.
  Packaged resources are resolved from the executable's installation, not cwd or
  PyInstaller extraction. EN/JP and gift catalog load from the actual package.
- 57 tests passed, including installed path resolution, unsafe archive prevalidation
  and public source archive privacy exclusions. Two packed executables built.
- Actual Maa AgentClient connected to the packaged Agent. Installed resource/OCR/
  Pipeline passed reference navigation (two replay clicks, TEAM_LIBRARY boundary)
  and UNKNOWN (zero input). Both preserve `verified_clear: false`; no Win32 game
  controller was constructed. Record: `build/packaged-replay-verification.json`.
- Local development ZIP manifest verified; source/third-party notices are included.
  Builder never overwrites an install or publishes a release. Current game process
  remained HIGH integrity 12288 vs controller MEDIUM 8192; no UAC was requested.
- Actual MXU UI, live input, five floors/rewards/rotation and complete source/asset
  redistribution audit remain pending. This is a local development packaging gate.

## Native theme-pack selection

- Stable five-glyph/title recognition replaces whole-card matching; 95 pinned
  names, team-specific weights and zero-weight blocks persist in old-compatible
  profiles. PI selects names/weights from choices and writes independent nodes.
- Actual Maa production graph replay passed seven derived cases: save/read
  preference, changed artwork, NEW exclusion, unknown, NORMAL, paid, all blocked.
  Three permitted cases route exactly one native Swipe; four negative cases send
  zero input. After dragging a fresh frame is observed and the task intentionally
  stops with `selected=false` / `verified_clear=false` at the unfinished map boundary.
- Fixed short-title OCR boxes extending several pixels past the card; bounded
  padding permits that case without accepting adjacent titles. Fixed option
  overrides replacing custom parameters and losing their mode/other settings.
- `build/theme-replay-verification.json` retains local scope and frame provenance.
  No UAC/game input was requested. Japanese rendered titles, live selection,
  difficulty switching/refresh policy, deployment/battle and complete loop remain pending.
- 68 unit tests and six team-library Maa regression cases passed. New Windows
  development package from clean `4178821` includes the theme component: 611
  manifest hashes/privacy checks and Agent self-test pass. Frozen Agent IPC
  confirms saved team 2 keeps its name/other weights while updating one choice;
  native drag and paid zero-input cases pass using installed resources.
  `build/packaged-theme-replay-verification.json` and `build/theme-package-integrity.json`
  retain evidence. The GUI was not opened, no game input was sent, and game
  PID40196 remains HIGH 12288 vs inspected controller MEDIUM 8192.

## Experimental native deployment preparation

- Added a separate opt-in preparation task using saved team order, with explicit
  standard-order persistence. Count must be recognized, agree with all local
  ordinals and match the desired prefix before each next click. No 0/1 fallback,
  reset or battle-start input. Unconfirmed selections are not clicked again.
- Actual Maa production graph passed ten derived cases including saved/preset,
  resume, already complete, wrong order, missing count, paid, stuck, missing badge
  and unconfigured. Small standalone digits missed by full-frame OCR are handled
  by local `only_rec` with retained ROIs. 79 unit tests pass.
- `build/deployment-replay-verification.json` is offline evidence. Grid centers
  come from pinned Lix; badge strips are experimental, not live-validated geometry.
  Capacity semantics for overflow, actual sinner identity, Japanese rendering,
  battle start and five-floor/reward/rotation acceptance remain pending.
- Clean `ded609b` Windows development package built; 612 manifest hashes,
  private-data exclusions and Agent self-test pass. Frozen Agent over Maa IPC
  verifies ordered choice, stuck no-repeat and paid zero-input cases with saved
  team 2/name/keywords/weights preserved. Records:
  `build/packaged-deployment-replay-verification.json` and
  `build/deployment-package-integrity.json`. Three reference navigation/changed
  cover/UNKNOWN regression replays also pass. No live controller or UAC request.

## GitHub update staging

- Shared ZIP prevalidation now also refuses Windows device names/data streams,
  invalid characters, existing extraction destinations and file/directory collisions.
  The downloader accepts only one stable package/checksum pair from the selected
  GitHub repository/tag, checks metadata sizes/digests, checksum and all manifest
  files, and refuses private config/evidence roots or unlisted files.
- HTTP download failures persist safe retry state; restart during a rate-limit
  delay performs no download. Incomplete `.part` files are removed only from the
  newly created stage. Failed full archives/extracted contents remain quarantined
  with `status=failed`; neither a failure nor `staged` executes/replaces an install.
- 103 tests pass. `build/update-stage-verification.json` proves complete staging
  of the actual retained clean `ded609b` development ZIP, with its original
  hash and all 612 manifest files. Release metadata and transport were derived
  offline fixtures; no public stable Release or live network download was tested.
- Game PID40196 remains HIGH 12288 vs current Python MEDIUM 8192, recorded in
  `build/update-development-preflight.json`. No game input/GUI/UAC was requested;
  no active MaaLimbus Agent/Runner found. Full dungeon acceptance remains pending.
- See `docs/setup/update-staging.md`. MXU update integration, actual install/rollback,
  source/asset distribution audit and public Release remain pending.

## Experimental native battle planning

- Four pinned small glyphs retain source hashes/notice; one English win-rate
  marker and local damage glyph(s) are required. Resource/defeat classification
  wins; duplicates/missing markers and Japanese resources refuse input.
- Seven actual Maa derived cases passed: plan/stuck each exactly one P, five
  negative cases zero input. A fresh changed frame/Neutral OCR observation is
  retained, but plan/coverage/turn/victory/clear remain false. No Enter/EGO/mouse
  action; an unchanged page is not retried. 112 unit tests pass.
- Three navigation regressions passed from retained normalized Maa frames,
  with source mapping in `build/battle-navigation-regression-refs/provenance.json`.
  The replay helper avoids double resampling these images (`--prepared-frames`);
  raw reference handling is unchanged. UNKNOWN remains zero input.
- `build/battle-plan-replay-verification.json`, `docs/loop/battle-planning.md` retain
  offline scope. Live glyph/ROI/skill coverage, Japanese UI, EGO/survival, turn
  execution and victory/map return are unverified; MirrorHard still stops at entry.
- Read-only `build/battle-development-preflight.json`: game PID40196 HIGH12288,
  current Python MEDIUM8192. No UAC/game input/GUI/live task was started. Latest
  frozen development ZIP remains `ded609b`, not this battle-planning code.

## Packaged battle planning refresh

- Clean `8b309b8` development package built with 619 manifest file hashes,
  private-root exclusion and actual frozen Agent self-test passing. Maa IPC
  installed production graph passed four derived cases: normal/stuck one P each,
  resource/unsupported JP zero input. Normal frame Neutral text retained; plan,
  skill coverage, turn, victory and clear assertions remain false.
- `build/battle-package-integrity.json`, `build/packaged-battle-replay-verification.json`
  and `build/windows-package-latest.json` point to the new package. No GUI/game
  input, UAC, installation replacement or public publication occurred.
- New ZIP also passed isolated offline staging with all 619 hashes/ZIP checksum
  checked; `build/update-stage-verification.json` now describes `8b309b8`. Metadata
  and transport are derived fixtures, not published-release/download evidence.
- All verification Agent children exited; CIM found only game PID40196/parent18536.
  Read-only `build/packaged-battle-preflight.json` still records game HIGH12288 vs
  controller MEDIUM8192. Full five-floor/reward/rotation acceptance remains pending.

## Reference control profiles and actual native UI

- Clean `08c2adc` package: 622 manifest files and frozen Agent self-test pass.
  Its four actual Maa IPC regressions pass with keys 1/1/0/0; no game controller.
- Compared MaaEnd `850e5fa` PI source and Lix `431b432` input defaults/launcher.
  Window/background/foreground combinations now match MaaEnd, with the existing
  `windows` name retained. CLI reads the same PI configuration. 114 tests pass.
- Opened the actual unmodified MXU executable. Native screenshots confirm the
  generated Don Quixote window/title icon, Chinese labels, all three controller
  choices and the five current task entries. Language and log retention survive
  restart. UI smoke actions only dismissed welcome/onboarding and opened the
  task picker in the bound MaaLimbus window; no task was added or started.
- `build/native-ui-verification.json`, `evidence/runtime/native-ui-chinese-check/main-frame.png`
  and the actual package debug logs retain display evidence. GUI PID52748 is
  still open; no Agent/Runner is alive. This proves UI display, not live game input,
  team settings execution, update installation or the complete MirrorHard loop.
- Fresh game identity remains PID40196 HIGH12288; GUI MEDIUM8192. Game is
  minimized with 0x0 client area; FramePool/Background capture attempts failed.
  Both access-denied and empty-window evidence are retained, not reduced to a
  speculative single cause. No new UAC or game input was sent.
- Full five-floor combat/reward/rotation integration and real-game acceptance
  remain incomplete. FGO was not reopened. New PNG branding does not change the
  executable's embedded Explorer icon; the running MXU window uses the PI icon.

### 2026-10-08 owned single-free gift refusal
- Actual fifth-floor Bloody Gadget Owned offer was refused once, then its exact continuation question confirmed once. Fresh read-only REWARD_CARD0/1 successor and original input/hash/scope proofs complete the refusal transaction; no gift receipt or floor clear is credited.
- 571 Python tests and eight native retained-frame cases passed. Missing Owned cannot authorize refusal; missing title/control/question fails. Unknown successor and already-sent confirmation retain pending and reject another input. Other forbidden controls stay forbidden. Final payout and complete software/updater/Release acceptance remain open.

### 2026-10-08 real Hard five-floor completion, payout pending
- Actual window144554 frame0457 shows Exploration Complete, all five HARD floor columns, fifth-floor7/7 andTotalProgress100%. Frame0458/459 reward modal showsCLEAR Floor5 HARD7/7; all three PNGhashes/currentteam2/scope/ledger validated in build/floor-five-real-verification-20261008.json. Seven Python andfour native retained-frame positive/negative summary cases passed; replay remains recognition evidence only.
- Final paid Claim was not sent. Actual visible cost6modules withweekly1/3, currentbudget0/pending. Offered rewards do not prove receipt. Budget question pending; no claim/toggle/giveup/toWindow/rotation/reentry. Full goal remains active and broader software/updater/Release acceptance is unfinished.

### 2026-10-08 paid claim false-credit repair (offline)
- Removed RUN_REWARD_CONFIRM/weekly-bonus Confirm automatic reward_received ledger credit. Receipt remainsfalse and rotation stayslocked after both inputs. Same-scope budget/currentcost/currency/balances plus durable claim/confirm intents have offlinefoundation coverage; no livepaid controls or receiptrecognizer enabled.
- 44 focused and595fullPython47.68s passed. Native retainedcost diagnostic reads6 .985492 but secondcost-6 .733909 fails.9; productioncostgate remainsdisabled. No deviceinput, budgetreply/paidpayout/rotation/reentry acceptance stillpending.

### 2026-10-08 actual native module-cost recognition
- Six native retained-frame cases passed: both0458/0459 recognize6modules/weekly1; deletedcurrency/sign/digit/title reject.33focused and611fullPython49.23s passed. Nativecurrency/sign templates.95 andtwo digitOCR.9 remain strict, with sourcePNG/templatehash provenance.
- Fresh170553 readonly0input frame0001 provesmodulecost6 (icon/sign1.0,digits.933789/.953475,weekly1/3.999948). No paidClaim/toggle/Confirm or resourcebudget change. Payment authorization, actualbeforebalances/receipt/afterbalances androtationreentry remainpending; this is not payout acceptance.

### 2026-10-08 real payout and HOME return
- User explicitly requested continuing the current claim; scoped6modules authorized, existing weekly1 left unchanged.172241 Claim once,172338 confirmation once; full fresh exact weekly question before input. Acquired250 receipt172353 and stable PassLevel81 receipt172543 are actual frames, not offered values. Receipt andpass acknowledgements each once, then actual172705 HOME with Window/Sinners/Drive/Inventory independent labels.
- verify_final_reward_receipt.py checks PNGhashes/scope and all four actual touches/randombounds, reconciles completed transaction and saved queue exactly once. build/final-reward-real-verification-20261008.json: payout_receivedTrue, home_returnTrue, nextsavedteam7/rotation5. Actual next team selection and reentry remain unverified. Beforemodule/starlight balances hidden; earlier841 OCR was corrected explicitly because Net Amount is computed/partially obscured, not a wallet. Modulebalance delta remains unverified rather than invented.
- TaskPreferences model now references global builds for single/rotating Mirror teams and separate default experience/thread teams. Seven tests prove five-team cycling, live profile reloading after editing one build, invalid references preserve old settings. New six-task native UI and MXU global panels remain pending; this model is not UI acceptance. User withdrew Codex quota checks; continue development without checking account quotas.

### Mirror starlight settings acceptance
Source supports task-local native follow-team/follow-task/auto rules, explicit
per-build editing and caps, with real native resource patch/isolated persistence
verification in build/mirror-starlight-native-verification.json (no controller).
Acceptance still requires installed GUI render/restart, two actual rotated teams
resolving distinct rules, current visible prices/balance, once-only purchases and
successor balances within caps. Neither module tests nor native replay prove
those live purchases; the current desktop and draft package precede this feature.

### Team7 star continuation and interactive UI work
- Current4734/team7 real native purchases2,4,5,7 used the existing explicit cap100:116→106→86→56→16. Enter and cost0/unchecked-conversion confirmation once each; subsequent INITIAL_GIFTS first-arrival stopped without gift input. Read-only hash/touch/scope/unchanged-ledger audit is build/star-entry-resume-real-verification.json. This is entry progression, not a new dungeon clear.
- Twelve-card click ordering, clear and save were observed in a browser preview of the actual new React component; Team2 order3,4,9,1,7,2,12,5,8,10,11,6 and HongLu last. Independent software update/device settings have source integration. Native compile/package hash/source validation, installed visual render, persistence after restart and manual GitHub-check E2E remain separate acceptance requirements.

## October9 latest candidate and isolated updater

Clean eaef7b8 produced a 233192565-byte v0.1.1 archive with 722 manifest files,
modified MXU source proof and pinned Maa/MXU source companions. Staged Agent
self-test and native Runner help passed. Runtime, source and retained license
bytes for the two native projects match; this is not a complete dependency audit.
Actual archive staging through retained offline transport, isolated filesystem
installation/Agent-root validation, private-sentinel preservation and injected
post-swap rollback passed. The desktop and game were not changed. The candidate
and desktop both remain v0.1.1; newer public-release download/install/GUI restart
has not been accepted. Evidence: build/latest-candidate-real-verification.json,
build/native-source-license-actual-verification.json, build/update-stage-verification.json
and build/update-install-verification.json.

## October9 newer candidate startup update

The actual startup updater installed candidate v0.1.2 over an isolated copy of
v0.1.1 using retained offline metadata and real archive bytes. Installed Agent
verification, private sentinel preservation, cached current-version recheck and
independent injected-failure rollback passed. Archive/source bindings are recorded
in build/v012-candidate-real-verification.json. This verifies the newer-version
startup/cache/stage/install path, not public GitHub delivery or native GUI restart.
The desktop and game were unchanged; public release, GUI persistence/restart and
complete dependency/artwork distribution audit remain open.

## October9 frozen runtime notice gap

The actual v0.1.2 archive inventory exposed omitted Python/NumPy/OpenCV and
other frozen Python distribution license bundles. The builder now collects
required build-environment metadata notice bytes with versions and SHA256s;
missing, empty and unsafe paths reject before materialization. Actual collection
of Python plus eight distributions passed byte-hash verification in
build/python-runtime-notices-real-verification.json. This source fix has not
yet been rebuilt into the candidate or desktop. Complete binary provenance,
native transitive notices/source and artwork rights remain unaccepted.

## October9 rebuilt notice-bearing candidate

Clean352a1c7 rebuilt the v0.1.2 ZIP with 740 manifest entries, including all17
generated Python notices checked against recorded hashes in the actual archive.
Actual offline startup installed this exact archive over isolatedv0.1.1, preserved
private sentinel, verified the installed Agent and cached the current-version
recheck. build/v012-notices-candidate-real-verification.json binds those results.
No desktop replacement, native GUI restart or public release is claimed. The
MaaDepsv2.12.2 runtime asset matches five actual non-Maa DLLs byte-for-byte;
development copyright inventory is retained for future package integration.
This leaves complete native/static dependency and artwork audit open.

## October9 native dependency notice gate

The actual fixed MaaDeps runtime/development archives passed the builder gate
against five current candidate DLLs, retaining86 original copyright files with
member and byte-hash provenance.24focused tests also verify missing/changed/empty/
duplicate evidence rejection before notice output.
Evidence: build/native-notices-builder-real-verification.json. Source integration
is not yet candidate integration, and complete dependency corresponding sources,
static dependencies and artwork rights remain separate unfinished requirements.

## October9 candidate with native notices

Clean172a0d7 built the actual v0.1.2 archive with827 manifest entries. All86
MaaDeps copyright files and five DLL identities match build-info byte hashes
in the exported ZIP; packaged Agent self-test and Runner help passed.
Evidence: build/native-notices-candidate-real-verification.json. The17 Python
notices remain included. Full806 tests passed with one Windows permission skip.
The candidate is unpublished and does not prove native GUI restart, public
GitHub delivery or complete transitive source/static dependency/artwork audit.


## October9 native rewards executor verification
The source native rewards entry dispatches bounded Mirror payout execution.
Focused tests cover foreign-budget zero-input refusal, missing/incomplete runs,
caption dispatch, device interruption and actual retained receipt-chain completion
in isolated state, including post-rotation transaction-write recovery with ledger
bytes unchanged. Actual native six-task resources parse; GUI Start dispatch and
current Team7 paid5 payout remain unverified. Evidence:
build/reward-task-offline-real-verification.json. Four real private config hashes
remain unchanged. Mail/daily, experience/thread and stamina tasks remain open.

Final823Python tests passed in56.74s with one Windows symlink permission skip;
22focused tests passed. These checks do not prove a new paid receipt or GUI E2E.


## October9 rewards-task budget native verification
Actual Maa Resource parsing confirms saved/0/5/6 choices and an unchanged rewards
entry plus independent Mirror settings. Isolated copies of the actual Team7
ledger bind explicit caps to the current scope while retaining other policy data;
four real private file hashes remain unchanged and no controller/input is created.
Evidence: build/reward-task-budget-native-verification.json. Missing/incomplete
runs, pending/sent claims, invalid caps and incomplete old transactions reject
without altering the policy. This does not approve the unanswered real paid5
request or prove installed GUI interaction.

836fullPython tests passed in61.22s with one Windows permission skip;26focused passed.


The cleanb3cb668 local development app was frozen and safely installed with18
private file hashes preserved, stage/actual installed Agent-root self-tests passed.
Installed PI/pipeline match source, frozen Analysis contains both rewards modules
and no FGO modules; actual installed native Resource parses all four budget
choices without private writes. Evidence: build/reward-task-budget-installed-
verification.json and build/installed-reward-task-budget-native-verification.json.
No GUI launch or game input occurred. Native GUI interaction/restart remains open.


## Luxcavation menu execution verification
Two retained actual HOME/Drive PNG hashes bind the navigation button plans.
Current Team7 unpaid-run exclusion for both experience/thread tasks sends no input
and preserves all four private configuration hashes. Missing/low/duplicate/menu
captions, invalid ledgers and unresolved navigation refuse; device interruption
is tested after durable intent persistence. Evidence:
build/lux-navigation-retained-verification.json. Actual Lux stage selection,
farming, cost/receipt verification, JP navigation and GUI dispatch remain open.

17focused and847fullPython62.22s/1Windows symlink permission skip passed. New Lux navigation remains source-only.

Retained-frame simulated execution now verifies two menu inputs in one invocation,
two distinct reports and durable PNG/JSON bindings. Changed pending proof refuses
without transaction mutation or input. This simulation is not live Lux navigation.

19focused and849fullPython62.09s/1Windows symlink permission skip passed.


Clean2a684f6 was safely installed in the v0.1.2 development app after an actual
successful freeze, with18private hashes preserved and installed Agent-root
self-test passed. Installed PI/pipeline match source; frozen Analysis includes
Lux execution and no FGO module, actual native routes/default budget parse.
Evidence: build/lux-navigation-installed-verification.json and
build/installed-lux-navigation-native-verification.json. Native GUI interaction,
restart, actual Lux menu navigation/stage/farming and public updates remain open.
No game/controller input, private budget change, payout or Release occurred.

## October12 shop and real GUI regression boundary

The actual installed GUI Start reached MirrorTask/MainTask and exposed a map
observer NameError, repaired and replayed through the complete native Agent
observer on retained actual frames. The resumed task is still on floor2. This
proves real dispatch and regression diagnosis, not dungeon completion. Candidate
priority replay/masked negatives do not prove a live node panel.

Three independent native shop settings reach Runner; reserve is checked before
durable purchase/refresh intents. Focused225 tests pass. Actual shop dialog,
named GET acknowledgment, coin delta, refreshed shelf, skill replacement and
full-run reward/HOME are still required. A trained neural research model has
known native quality failures, so its predictions remain shadow proposals and
not ground truth or device-input authority. Continuation is explicitly delegated
to DSH with a task-board plan (a local development record).

## October12 real GUI Start, node panel, and the shop shelf floor

The installed app was still the build of `bc913b597631a83f877a19dd2ab2da9453a9f7f4`,
which predates the map-observer repair: a live Start on that install sat on a
floor2 MAP and refused all 17 node clicks as `unexpected_successor` without ever
entering a panel. The app was then rebuilt from HEAD
`fd78ca83f9e8395fddfaba3a4868825ba442ac17` (24 private hashes preserved,
installed Agent-root self-test passed) and a real GUI Start was dispatched
through the window's own Start button. Evidence:
`dist/MaaLimbus/evidence/runtime/pi-20261012-123906/`, 66 frames and 179 events.

That run **entered the node panel** (scene `NODE_PANEL`, panel title `Emotional
Indolence`, enter box `[1672,784,118,57]`) and walked a full page spine over 32
steps and 31 clicks: MAP → event choice → a skill check and its four-state result
→ node panel → battle attempt → `GIFT_GET` → shop. Two live MAP node clicks at
`[1067,736,40,40]` and `[1450,110,40,40]` genuinely changed the page, so the
map-identity livelock that ended `pi-20261012-112240` is fixed by the same install.
This retires the "candidate priority replay does not prove a live node panel"
boundary above.

The `E.G.O Gift GET!` notice was also cleared on the real device at
`16:40:24` with `reason=the_gift_get_notice_is_cleared_with_its_own_confirm` and
target `[922,774,136,45]`, byte-identical to the measured
`GIFT_GET_CONFIRM_BOX` in `shop_skill_vision.py`. That proves the *notice* path;
the purchase-bound acknowledgment `ShopTransaction.reserve_overlay_acknowledgement`
stays unexercised, because no purchase occurred to bind it to.

The run then entered the shop and took its first refresh normally
(`shop_receipt_verified kind=refresh`, cost 15, `refreshes_used=1`). It stopped on
its own **second** refresh:

```
reason: Fresh refresh currency delta and complete changed shelf not proven
steps: 32   clicks_sent: 31   passed: false
```

The cause was a reader defect, not a game or input failure. The shelf reader cut
every OCR token at confidence `.9` on both sides of the pairing, and the run's own
two shelves print badges at `.835` (`' 77'`) and `.874` (`①211`) because OCR
sometimes folds the page's coin mark into the price token. A six-card shelf was
therefore read as **four** offers, the stored pending shelf held four rows, and the
successor's honest six rows could never reconcile — `reconcile_refresh` requires
equal completeness on both sides.

The repair is `shop_vision.price_value` (bare digits *or* a coin mark plus 1–4
digits) and `shop_vision.shelf_tokens`, which admits every token at `.9` **plus** a
faint token that still reads as a price down to `SHELF_PRICE_FLOOR = .8`. The
exception is one-sided: a faint number is still a price, a faint title is not a
title. `shop_transaction._shelf` and `runner.shop_state` now filter with it, so one
reader contract covers both. On the retained pair the whole live sequence now
replays: reserve against `frame-0064` stores six rows and reconciles against
`frame-0065` with the exact `1647 → 1617` delta. Full suite: 1416 passed, 1 skipped.

As a side effect the shelf no longer hides a card whose price read faintly, which
corrects a previously asserted expectation in `tests/test_runner.py`:
`Replace Heathciffs Skill` (77 at `.8348`) is the shelf's leftmost card and is now
reported instead of silently skipped.

Still required for a shop receipt: the actual purchase dialog and its Confirm, the
coin-delta receipt on the returning shelf, the named `E.G.O Gift GET!`
acknowledgment, skill replacement, and the full run through to floor5, the reward
and HOME. No purchase, private budget change or Release occurred.

## October12 live battle spine and the renamed duplicate gift

- Install `22ceaa6` (backup `dist/MaaLimbus.backup-42c89ed8c3424c70b21a7f2dc80c0b68`)
  produced `pi-20261012-135557` from a real GUI Start. It left the map and walked
  `MAP → NODE_PANEL → PRE_BATTLE_TEAM → DEPLOYMENT → BATTLE_HUD → BATTLE_RESULT →
  GIFT_GET`, i.e. it entered, fought and **won a live battle**, submitting the saved
  participant order without Clear Selection. Prior installs never reached
  `NODE_PANEL` at all.
- The run stopped itself with `reason=floor_gift_receipt_successor_not_proven`,
  `steps=32`, `clicks_sent=31`, `passed=false`. The shop-refresh reason from the
  previous run does not recur.
- Cause: the floor gift pick included a card banded `Owned` ("Portable Battery
  Socket"). The game answered the two picks with `Prejudice` and then with a
  different gift under its own name, `Faint Vestige`, on the second `E.G.O Gift
  GET!` notice. Requiring the successor notice to name a remaining pick made that
  receipt unattributable.
- Acceptance criterion for this stage: a substituted notice must be **recorded, not
  guessed**. `floor_gift_transaction.observe_receipt` stores
  `d['substitutions']` entries (`expected`, `printed`, `expected_owned`, proof) and
  the runner journals `floor_gift_receipt_substituted` with `input_sent=false`; the
  substituted name is bound to the next unclaimed pick by `receipt_intent`. A
  repeated identical notice or a stray notice after both picks is still refused.
- An already-landed confirm is recovered from evidence, never replayed:
  `retained_notice_name()` hash-checks the booked frame's PNG and
  `runner._resolve_floor_receipt` books it against the fresh successor, journaling
  `floor_gift_receipt_recovered`.
- Retained evidence: `evidence/runtime/pi-20261012-135557/frame-0084.*` and
  `frame-0085.*` (gitignored, guarded by `pytest.skip`). Suite `1423 passed,
  1 skipped`.
- Still required: a full floor 2→5 run, the shop purchase with the GET-overlay
  acknowledgement bound to a real purchase, the report assembly above the identity
  teacher, and the 12-slot missing/measured team semantics.

## October12 the twelve-slot identity report, and the measured caption band

- `pre_battle_identity.identity_report` now assembles all twelve grid slots of one real
  team screen into a single report that states both counts and both slot lists. The
  invariant is structural: a slot whose card border the caller did not measure is an
  explicit `missing` row, never an empty or unknown card, and `detector_read=False`
  travels with the evidence.
- `learned_references(report, pixels)` labels a corner emblem **only** where the caption
  teacher already resolved that slot, which is the one route into a labelled reference
  store; `agrees_with_saved_team` verifies the multiset of twelve resolved sinners, and
  `agrees_with_saved_order` verifies slot by slot against each card's printed order
  badge rather than its grid position, refusing to answer when the badges were not read.
- The badge is the whole point. On the retained frame, grid slot 5 holds Hong Lu under
  badge 1 and grid slot 1 holds Faust under badge 2 — a grid-position reading would have
  reported a false contradiction between the page and the saved rotation `[6, 2, 4, 9,
  12, 7, 11, 10, 3, 1, 8, 5]`. With badges `[10, 2, 9, 3, 12, 1, 6, 11, 4, 8, 7, 5]`
  every readable card agrees and `mismatched` is empty.
- Real reading (`pi-20261012-151818`): `frame-0009` is a `NODE_PANEL` and reads 0
  measured / 12 missing, the honest negative control; `frame-0011` and `frame-0012` read
  12 measured / 0 missing with 3 identities resolved (`Heishou Pack Mao Branch Adept` →
  #10212 Faust, `Heishou Pack Wei Branch` → #10313 Don Quixote, `The Lord ongyuan` →
  #10613 Hong Lu) and 9 named gaps (6 `no_catalogue_alias_matches`, 3
  `ambiguous_catalogue_alias`).
- The caption and level bands were measured rather than assumed: over 1878 retained
  `PRE_BATTLE_TEAM` frames the skill line's centre sits 183..196 below the card origin,
  the printed title 204..230, and a level band 161..199 or 218..219. `CAPTION_WINDOW`
  moved 185 → 200 and `LEVEL_WINDOW` 205 → 222, which is why the earlier reading folded
  each card's `Entry SP` line into its own title and reported no level for the lower
  stripe.
- Retained evidence: `evidence/runtime/pi-20261012-151818/frame-0009.*`, `frame-0011.*`,
  `frame-0012.*` (gitignored, guarded by `pytest.skip`). Suite `1441 passed, 2 failed,
  1 skipped`; both failures are `tests/test_controller_lease.py` and
  `tests/test_update_install.py` colliding with the lock a **real app instance** holds,
  because `controller_lease.lease_path` redirects every path named `controller.lock` to
  `%LOCALAPPDATA%/MaaLimbus/controller.lock`. Reading that file directly reproduces the
  same `PermissionError [Errno 13]`, so the two failures are an environment collision
  and not a code defect.
- Still required: a live run whose journal carries `pre_battle_identity_report` (the
  installed app predates the wiring), the shop purchase with the GET-overlay
  acknowledgement bound to a real purchase, and a full floor 2→5 run.

## October12 the encounter reward successor, read as the page prints it

- `pi-20261012-151818` walked the live spine (MAP → NODE_PANEL → PRE_BATTLE_TEAM →
  DEPLOYMENT → BATTLE_HUD, wave 6/8 → BATTLE_RESULT → GIFT_PICK → GIFT_GET) and stopped
  at `mirror_loop_stopped reason=floor_gift_receipt_successor_not_proven`, steps 37,
  `passed: false`, on the frame after it clicked the gift notice's own Confirm.
- Cause, read off that frame rather than guessed: `runner.unselected_reward_successor`
  required `'Selectable' in texts` and `'Select Encounter Reward Card' in texts` by exact
  membership while the neighbouring `Confirm`/`Cancel` anchors were already substring
  tests, and the live page prints its counter whole — `Selectable 0/1` — so the anchor
  never fired (`frame-0178.json`: `page: ""`, `scene: REWARD_CARD`, tokens
  `Select Encounter Reward Card` 1.00, `Confirm` 1.00, `Selectable 0/1` 0.98, `X Cancel`
  0.95). Every anchor is now a substring test.
- Proof in three steps, all against the retained frame: `reward_state(frame-0178)` is
  `{'chosen': 0, 'required': 1}`; `unselected_reward_successor` returned `None` before and
  returns `{'count': {'chosen': 0, 'required': 1}, 'title': 'Select Encounter Reward
  Card'}` after; and `FloorGiftTransaction.observe_receipt('REWARD_CARD', …, proof)` with
  that value sets `completed` and clears `pending`, where the same call without it raises
  `floor_gift_receipt_successor_not_proven`.
- Why the offline suite missed it: the older retained reward frame
  (`evidence/runtime/window-20261008-111130/frame-0002.json`) splits the tokens into
  `Selectable` and `0/1`, so the exact membership matched there and only there. The new
  tests rebuild the production shape by merging that frame's two tokens into one
  (`merged_counter_reward` in `tests/test_gift_receipt_settling.py`) and drive both the
  successor rule and the settling transaction through it. `window.py` already knew the
  merged form (`tests/test_window.py:897` cites `frame-0022.json`), so the runner anchor
  was the single blind spot; the same grep finds no other exact-membership OCR anchor.
- Suite after the fix: `1445 passed, 1 skipped`.
- Still required: the live run that crosses this successor and carries
  `pre_battle_identity_report`, the GET-overlay acknowledgement bound to a real purchase,
  and a full floor 2→5 run.

## October12 the retained notice must honour the successor the settling path honours

- `pi-20261012-151818`'s own receipt never closed. The live state file
  (`config/user-floor-gift-transaction.json`) carried
  `pending={"kind":"receipt","title":"Phlebotomy Pack","proof":"…\\pi-20261012-151818\\frame-0177.json"}`,
  `selected=['Phlebotomy Pack']`, `commit_sent=True`, `completed=False`, `receipts=[]` — the run had
  clicked the notice's Confirm and the game had moved on to the encounter reward page.
- Cause: the guard at `runner.py` attempted retained-evidence recovery only when the fresh page
  was itself a `GIFT_GET` notice (`page=='GIFT_GET' and (d.get('pending') or {}).get('kind')=='receipt'`),
  so every other page — including the `REWARD_CARD` the run was standing on — fell to
  `floor_gift_receipt_unknown_repeated_or_pending` and stopped the run. `_resolve_floor_receipt` also
  called `FloorGiftTransaction.observe_receipt(page,name,proof)` with no successor at all, so recovery
  could only ever prove a notice page: the settling path honoured five anchors, the recovery path none.
- Fix, one rule for both paths: `floor_gift_transaction.RECEIPT_SUCCESSOR_PAGES` =
  `('GIFT_GET','GIFT_PICK','REWARD_CARD','THEME_PACKS','MAP')`, and
  `runner._receipt_successor_offers(record,page,directory)` reads the fresh page's own proof (the
  unselected reward offer, the fresh free single/three-free offer) so the settle path and the recovery
  path call the transaction with the same value. The post-condition now matches the page: a notice
  successor must attribute the next commit (`_attributed(floor_tx.data)`), any other accepted page only
  has to have closed the receipt (`floor_tx.data['completed']`) — a final successor clears `pending` by
  design, so demanding an attributed commit there refused every non-notice page.
- Proof on the real files, before any new input: `retained_notice_name(pending['proof'],
  dist/MaaLimbus/evidence/runtime)` returns `'Phlebotomy Pack'` from the hash-checked `frame-0177.json`;
  `unselected_reward_successor(frame-0178.json)` returns
  `{'count': {'chosen': 0, 'required': 1}, 'title': 'Select Encounter Reward Card'}`; and
  `observe_receipt('REWARD_CARD', None, frame-0178, next_reward_offer=…)` on a copy of the live state
  moves it from `completed False / pending kind receipt / receipts 0` to `completed True / pending None`,
  recording `frame-0178` as the receipt's successor.
- Second defect, found by the new runner test: `runner.py` booked a receipt intent from
  `initial_gifts.receipt_name`'s loose middle-band read on **any** page with a commit outstanding, and
  the real encounter reward page prints `2~3 E.G.O Gift` straight into that band (the older retained
  reward frame `window-20261008-111130/frame-0002.json`, box `[602,591,154,28]`, score 0.981), so the
  uncaught `ValueError` would have aborted the very next step after the recovery. The call now runs only
  for an outstanding commit and never for a page that just booked its own receipt, and an intent the
  transaction cannot prove is recorded as `unverified_floor_gift_receipt_intent` before any input
  instead of raising out of the step.
- Tests: `tests/test_gift_receipt_settling.py` gained
  `test_runner_recovers_a_receipt_whose_successor_is_the_reward_page` (the guard books through the
  retained notice and the run does not stop) and
  `test_runner_still_refuses_a_successor_the_page_does_not_prove` (the same frame with its reward
  anchors stripped keeps the receipt pending, so the page set was widened and not weakened). That file
  is 12 passed; the full suite is `1447 passed, 1 skipped`.
- Still required: the live run that books this pending receipt on the reward page and carries
  `pre_battle_identity_report`, the GET-overlay acknowledgement bound to a real purchase, and a full
  floor 2→5 run.

### October 12 Purchase modal repair

Actual retained frame 0239 of `pi-20261012-170045` replays through the native
Agent as SHOP_PURCHASE. Full selected title and independent before/after balance
crops prove Devil's Share for 144 (2707 -> 2563), without requiring effect text.
Changed title/price and masked balance refuse; isolated pending confirmation is
reserved once and duplicate refused. Authoritative transaction unchanged; zero
device input. 83 related tests passed. This does not yet prove the live Purchase,
GET acknowledgement, shelf receipt, GUI continuation, or whole five-floor run.

`pi-20261012-173651` now proves actual GUI Start, one Purchase, one GET Confirm
and SHOP with 2563 coins. Bookkeeping stopped because the card remained with a
Purchased badge. The retained real shelf replay verifies that native badge with
two independent .9 crops and exact reserved title/price, with a masked-badge
negative. 120 focused tests passed. The marked card is not offered for rebuy;
actual pending remains until fresh continuation, without repeated paid input.

The `174217` actual GUI run completed that purchase bookkeeping without repeating
Purchase/GET, verified two refresh receipts, exited SHOP and reached third-floor
boss victory and GIFT_PICK. `build/actual-shop-purchase-real-verification.json`
audits the exact native proof hashes and once-only inputs. Four-card trial binding
then stopped because a complete plate read Glft; retained-frame alias and negative
tests pass. New explicit economy priorities and action/outcome review datasets
are source-level changes pending installed continuation. 1466 full tests passed,
1 Windows symlink permission skip. No trained buying-value model, live economy
buy, final payout or complete five-floor acceptance is asserted.

Installed GUI `175907` reached SELECT FLOOR 4 through exact named Rebate Token
and Faint Vestige receipts, with owned Oracle substitution recorded. It stopped
on the floor-4 theme fade; the source patient-read fix is pending fresh install.
Actual `174217` native NN shadow has 11 predicted boxes per prebattle frame, with
quality/input flags false. Corrected encoded-PNG identity-teacher binding replays
12 measured / 3 resolved / 9 unresolved and refuses changed PNG bytes. 39 focused
tests passed; live teacher publication and subsequent theme continuation remain.


2026-10-12 shop value and unavailable deployment continuation: see
`docs/shop/shop-value-learning.md`. Actual readiness: 1 pending purchase sample,
0 reviewed episodes; no value model or production neural shopping. Native
retained HP-zero/capacity/card proof passes in
`build/deployment-unavailable-native-verification.json`; current encounter
order filtering preserves the permanent roster order and pending no-op evidence.
Source fixes also independently read TURN 7 and locate the shifted lit START
dial. Full current-run completion still requires installed GUI continuation.

Idle source verification after these changes: 1528 passed, 1 skipped
(Windows symlink privilege), 98.33 s; build/shop-value-deployment-full-tests.txt.
This is a source test result, not complete game or production-value acceptance.

## October13 feature-local wiki coverage and idle manual rotation

- Added twenty localized feature diagrams per language beside implementation sections:
  recognition/overlays/freshness, bounded unknown probes, independent sinner teachers,
  shop value shadow, launch, entry/sidebar lookup, deployment reuse, floor gift receipt
  recovery, initial/search/theme transactions, turns, events/routes, shop settlement,
  account reconciliation, Lux menus, payout/bookkeeping, unsupported task boundaries,
  manual rotation, updater rollback, package privacy and learning data references.
  README indexes every local view; the checker rejects missing links, twins or diagrams.
- Actual Mermaid browser parse: 92/92. Parsing is syntax evidence, not gameplay proof.
  Preview now groups all views and supports readable-size scrolling versus whole-view
  fit. Existing trained ONNX shadow is documented separately from production approval.
- Source manual skip panel routes through a launcher command holding the canonical
  controller lease; active runs/pending payouts/single mode/stale cursors refuse.
  Atomic manual_skips retain request IDs, do not fabricate completion, and retries
  cannot advance twice. No real private ledger/budget changed and no gameplay input.
- Team1/Team2: retained actual entry frame + isolated single/rotation Runner handoff
  selects each ledger target rather than stale settings.team=7. Multi-view sidebar
  test scrolls from 7/8 through 4/5 to 1/2, targets the fresh row, and requires the
  selected header before Confirm. Live offscreen scrolling remains unverified.
- Full Python snapshot: 1623 passed, 1 Windows symlink skip, 118.26 s,
  build/wiki-rotation-full-tests-20261013.txt. Subsequent checker regressions plus
  manual rotation: 40 passed (19.91 s); final combined wiki/manual/Team1/Team2
  focused run: 52 passed (23.29 s). Final documentation checker has zero problems.
  Modified pinned MXU source TypeScript tsc --noEmit passed. Rust/native rebuild,
  installed new panel and real GUI skip action are not verified.
- User confirms the previous run cleared. This is retained separately from incomplete
  harness payout/return records; no history is rewritten to invent a receipt. User
  chose success-only automatic rotation plus explicit manual skip. Gameplay stays paused.

## October13 actual GUI startup refusal and fresh entry reconciliation

Actual installed runs pi-20261013-022858/023045 and single2 runs023230/023233
failed with Finish the active run before changing its rotation inside
GlobalSettingsAction. GUI override logs contain the correct requested choices.
They had no agent-result.json: a nested guarded callback swallowed the expected
configuration refusal before MainTask wrote a report. No gameplay input occurred.

Source moves independently observed entry reconciliation before settings changes.
It requires exact high-confidence Before Entry and Enter (the broad MIRROR_ENTRY
classifier alone is insufficient), matching encoded PNG hash/dimensions, and
protects entry_pending and same-scope unresolved payout. Stale scope archival is
atomic with the evidence metadata; existing victory/floors remain, new payout or
completion is never invented. Requested single or rotation settings follow it.

Fresh Limbus screenshot, actual Maa OCR/MapObserve and isolated copies passed
single[2]/rotation[1,2,3,4,5] in build/mirror-idle-entry-native-verification.json.
Original private hashes unchanged; zero game input. This is not GUI continuation.

Expected settings errors now persist agent-result.json/run.log and a Chinese
explanation instead of just a red failure; callback_failure remains clear. Startup
and loop share one evidence directory and keep original journal frame indexes,
so scoped entry proof cannot be overwritten. Full snapshot1636passed/1skip157.29s;
latest focused74passed2.26s. Frozen installation and live GUI execution remain open.


## October14 recovery, restored controls and continuation

- The actual pi-20261014-053727 failure selected card4 but did not read75 at the
  original only_rec crop: native confidence .767653 under .85. Two anchored
  detected-digit crops now agree without reducing the threshold or deleting a
  contrary full-frame read. Native actual105/95/75 plus masked digit/label cases
  and isolated pending4 recovery pass, original private transaction unchanged.
- Added bounded observation-only retries and a retained-before-frame/current
  exact-delta recovery before new star inputs. Decision console and run.log show
  actual rule components/final scores, saved weights, shop priority and shadow
  boundaries. This does not claim a trained value policy controls purchases.
- Fresh pinned custom MXU build restores GitHub update button, reference portrait
  order editor and base star-card selection. Native SHA aa28bc31…9615c2, full
  corresponding source. Installed Agent self-test passed,2970 private hashes kept;
  build/grace-ui-installed-verification.json. GUI persistence is not yet accepted.
- Actual installed MirrorTask probe found HOME rather than the historical STAR
  page; it reached DRIVE, then exposed missing tasker wiring for native NODE plans.
  Source fixes MaaDevice to carry the same AgentTasker callback proxy used by the
  observer;72 focused tests including retained DRIVE navigation pass. This latest
  adapter fix is source-only after the installed freeze. No star recovery or
  further star purchase happened live. Existing pending card4 remains protected.
- Full pre-correction snapshot1651passed/1skip/2failed exposed payout using all
  profiles rather than the actual queue and a historical-fixture queue mismatch.
  Both corrected; focused reward/grace/log/UI84 and adapter/Runner72 passed.
  Latest whole-suite rerun and actual full pipeline remain required.
- DSH handoff follows docs/specs/plan-20261014-recovery-diagnostics.md and wiki-first
  feature-local diagrams. Resource CPU/RAM/GPU/VRAM UI remains planned, not done.

## DSH handoff: the sent star card is settled from evidence, and the packaged entry runs the chain

- The handoff gate `build/dsh-20261014-ready.json` carried Codex commit 252c0d2 and a
  running client (PID 6764). The client was closed through `CloseMainWindow` — no
  MaaLimbus process remained — and the app was rebuilt and safely reinstalled so the
  **source-only node-adapter fix** is now in the install: `build-info.json` records
  source `252c0d2a9b38`, built `2026-10-14T10:20:08Z`, MXU `aa28bc31…9615c2`,
  self-test passed, and all 2970 private files byte-identical to the backup and to the
  install copy (`every_backup_file_identical: true`, `only_in_install: []`).
- Acceptance criterion: a sent star-card input is **settled from evidence, never
  replayed**. Two deviceless tools gained an explicit `--apply`, each refusing a clone,
  a changed pending, or a scope that is still active:
  `tools/probes/verify_mirror_idle_entry.py --apply` retired the ended scope
  `bc1fec62c8984a8f9d78ed6c26b0f4b8` from the fresh native `MIRROR_ENTRY` frame
  (`disposition: ended_without_new_outcome_claim`, `completed_runs` still 2, receipts
  still 2, rotation and grace bytes untouched — `build/mirror-idle-entry-native-verification.json`,
  ledger sha `7b085d5f…`); `tools/probes/verify_grace_balance_recovery.py --apply` then booked
  the retained before/after pair (95 → 75) onto the real store
  (`selected [2,4]`, `spent 30`, `pending null`, `bef3f24b… → 89ea65c6…`,
  `device_input: 0` — `build/grace-balance-recovery-native-verification.json`). The
  default path of both tools still runs against isolated copies only.
- The fresh page that settled it reads **Available 105** again, so the discarded
  preparation did not carry its 30 stars into the new run: recovering the sent card into
  its own scope and retiring that scope is the honest record, and no second retrieval
  happens.
- Acceptance criterion: the packaged MainTask entry must walk the real chain, not just
  connect. `build/grace-stop-page-star-graces.json` shows
  `MIRROR_ENTRY → ENTRY_CONFIRM → DUNGEON_TEAM → STAR_GRACES` with `entry_connected: true`,
  `bounded_progress_verified: true`, three inputs, and **no** `a node plan needs a Maa
  tasker` — the failure that stopped `pi-20261014-053727`. A second run then read every
  grace balance at the anchored crops (`105 → 95 → 75 → 45 → 5`), bought the planned
  `[2,4,5,7]` one input at a time, confirmed the selection and entered the dungeon
  (`evidence/runtime/packaged-mirror-20261014-063205`).
- The same live run closes an item this document listed as still required: its journal
  carries live `pre_battle_identity_report` rows (11/12 measured, 3 identities resolved,
  9 named gaps), and the agent console prints the real decision traces —
  `主题评分：保存权重，越高越优先；同分按画面从左到右。` followed by per-pack
  `权重=…；最终分=…；来源=neutral_default`, which is the rule score and its provenance
  rather than a claimed trained policy.
- Acceptance criterion for the run count: `completed_runs` advances only on
  `entry_returned`, which already requires five verified floors, a victory and a claimed
  reward (`storage.py259-289`, `tests/test_run_store.py53-61`); abandoning or pointing a
  team never touches it; `MirrorRunBounds` is read only as a step bound
  (`mirror_task_options.py8`) and all three locale labels state it is not a dungeon count.
  No code path grants module budget from a completed run: `assets/resource/base/budget.json`
  still ships `module_budget: 0` with status pending.
- Resource diagnostics (CPU/RAM/GPU/VRAM) shipped as a **deviceless collector plus
  read-only CLI**, not a panel: `src/maalimbus/report/resource_diagnostics.py` (stdlib only —
  ctypes `GetProcessTimes`/`GetProcessMemoryInfo`/`GetSystemTimes` with
  `PROCESS_QUERY_LIMITED_INFORMATION`, handles closed in `finally`, no elevation) and
  `tools/resource_diagnostics.py` print one snapshot. The
  `docs/specs/plan-20261014-recovery-diagnostics.md:44-52` contract is implemented verbatim
  (version/sampled_at/interval_ms; processes[] role/pid/cpu_percent/rss_bytes/status;
  gpu provider/device_name/util_percent/vram_used_bytes/vram_total_bytes/status; plus an
  explicit-provenance `process_gpu` block). Unknown is `null` + a machine-readable
  reason, never 0 (`CPU_PERCENT_SEMANTICS` — "100 = one fully busy core; multi-threaded
  processes may exceed 100"), the GPU is one bounded `subprocess.run(nvidia-smi, fixed
  argv, timeout=3.0, CREATE_NO_WINDOW, never shell=True)`, and no identifier, raw
  command, private state, lease or upload is involved. `tests/test_resource_diagnostics.py`
  is 14 passed (22 with the existing ctypes/subprocess idiom subset). Live snapshot:
  `agent` pid 67064 at 4.17 % of one core and 87 MiB RSS beside a genuine measured 0.0,
  whole-box 402.05 % of 16 cores never presented as the app's load, and an RTX 5080 at
  5 % util / 5.74 of 17.09 GB VRAM; `process_gpu` is deliberately `unsupported`
  (`no_per_process_gpu_provider`) because no per-process GPU provider exists on this host,
  so whole-device load is never attributed to MaaLimbus. Evidence
  `build/resource-diagnostics-report.md`. Still absent: the opt-in panel, and
  name-based role discovery cannot see the live run's `python.exe` driver, which it must
  not guess.
- The packaged acceptance run `evidence/runtime/packaged-mirror-20261014-063205` is the
  first live chain past the entry page into the dungeon on the fixed install:
  STAR_GRACES -> STAR_CONFIRM -> INITIAL_GIFTS -> GIFT_SEARCH -> THEME_PACKS -> MAP ->
  NODE_PANEL -> PRE_BATTLE_TEAM -> BATTLE_HUD. Battles are reachable only through the
  native node-plan path, so this is live proof that `MaaDevice`'s carried `AgentTasker`
  removed the `a node plan needs a Maa tasker` stop. The grace plan executed inside the
  run (account star 525 -> 25 for the planned `[2,4,5,7]`; scope allowance 105 -> 5 = the
  100 budget), and the cancelled preparation's earlier card-4 click charged the account
  nothing — its allowance moved 95 -> 75 while the spendable star stayed 375, and this
  fresh preparation re-offered cards 2 and 4 — so no star card was bought twice.
- Still required: the full five-floor clear with payout and entry return in one packaged
  run (this run was still on floor 1 in battle when this note was written), a live shop
  purchase whose GET overlay is bound to the purchase in that run, the actual MXU GUI
  **click** Start acceptance, GUI persistence acceptance (portrait/star editors saved and
  reopened), a visible verified-run counter in the panel, the resource-diagnostics panel,
  and the chapter-9 English mirror that `tools/check_wiki.py` currently reports missing.

## DSH handoff: deployment-order reading (2026-10-14)

The packaged entry acceptance now reaches and answers the deployment page. Run 1 proved the entry chain and a
first battle but stopped on `deployment_order_digits_incomplete_after_retries`; the retained frame-0103 showed
the cause (one crop read card 11's printed `4` at 0.98, the smaller nested crop read nothing, so the order was
refused rather than proven different). The reader now requests three framings of each card band and adopts a
number only when two agree, which both retained pages verify devicelessly. After a safe reinstall of the frozen
agent (2970 private files preserved, self-test passed) the re-run entered the deployment page and continued into
the battle, so the packaged entry pipeline is proven at least to `BATTLE_HUD`. The live GUI click Start has since been performed (see the next section); the explicit run count with its visible
counter, the diagnostics panel and the lesson-apply path remain open.

## Live retest on the fixed install (2026-10-14)

- The app was rebuilt with the agent re-frozen so that `floor_gift_transaction.py` and `runner.py` reach the
  installed build (`tools/make_local_app.py --mxu-exe build/mxu-interactive-artifact/mxu.exe --mxu-proof
  build/mxu-interactive-artifact/build-proof.json`, backup
  `dist/MaaLimbus.backup-68aeeca0d7234aa6bc5f71fcd4604e20`, 3481 private files preserved, `agent_self_test: true`).
  `dist/MaaLimbus/build-info.json` now reads `source_commit 509119eb74e2110a0f27d53a0c76ab13be1b1e37`,
  `source_dirty true`, `built_at 2026-10-14T11:59:55.017753+00:00`, with its pending list unchanged (`MXU UI
  validation`, `live input postcondition`, `full five-floor loop`).
- Its own Start button was pressed with real pointer input at 08:01 local, and the run
  `dist/MaaLimbus/evidence/runtime/pi-20261014-080122` opened on the previous run's leftover `GIFT_GET` notice. The
  loop's startup reconciliation settled that pending floor-gift transaction with no new click:
  `floor_gift_receipt_substituted` records `expected: Uncapped Defibrilator`, `printed: Uncapped Defilbrilator`,
  `expected_owned: false`, `input_sent: false`. `difficulty_gate` reports `difficulty: hard` against `required:
  hard`, so this dungeon is the Hard one the goal asks for, and `run_ledger_event` recorded `kind: floor_clear,
  floor: 2` against `frame-0014.json` -- two of five floors are now in the ledger.
- The learning loop was measured on the same tree: `python tools/data/train_shop_value.py` prints `training_ready:
  false`, `reviewed_episodes: 0` against `min_episodes: 10`, `exclusion_reasons: {review_not_approved: 3}`, and the
  four next actions it names. Export refuses below 10 reviewed and 10 ledger-verified episodes
  (`src/maalimbus/learning/shop_value_training.py:764-765`, `:779-780`), so `lesson-apply` is a human review gate plus 10
  independent scopes, not missing code; what orders a real purchase today is `src/maalimbus/shop/shop_priority.py` plus
  the gift plan, as the packaged run's five `shop_decision_ranking` events show.
- The review gate is operable instead of theoretical: `tools/data/review_shop_purchase.py` (pinned by
  `tests/test_shop_review_tool.py`, 7 passed) lists every retained sample with its review status, its outcome flags
  and its exclusion reason, records an approved/rejected decision with a note and a 0..1 label, and refuses
  `--eligible` unless `verify_episode_evidence` re-reads the bytes and the run ledger first. Run against the three
  real samples it refuses with `delayed_outcome_scope_not_in_run_ledger` -- all three carry scope
  `f855ac82c2b1429a…`, which the ledger no longer holds (the retired scope), so no label can make them trainable;
  and because they share that one scope they could never supply the 10 independent episodes the export requires.
- The retest then carried the same page past the stop it had hit before: the run's own `floor_gift_ranking` at 12:05
  selected `Today's Expression` (`selection_source: single_free_select_button`, proof `frame-0057.json`), the `Select`
  intent (`select_takes_the_picked_floor_gifts`, point `[1686,873]`) was answered by the notice, and
  `config/user-floor-gift-transaction.json` committed a receipt (`pending: null`, `commit_sent: true`,
  `receipts[0] = {title: Today's Expression, receipt: frame-0059.json, successor: frame-0060.json}`), so that shape no
  longer stops the chain. The window launched with `run_count: 0`, so its live bound is still `steps 400` /
  `budget 5400s` and not yet a saved run count.
- Wiki citation drift was measured for the first time: `tools/verify_wiki_citations.py` attributes a `path.py:LINE`
  citation to the symbol named beside it, and its own `--apply` then re-pointed the 27 that were unambiguous. The
  measure now reads **1280 citations: 188 named, 167 landed, 21 drifted**, with 383 unnamed, 397 crowded (more than
  two on one line), 300 unresolvable paths and 12 unattributed (a word the cited file never mentions, or the module's
  own name) counted rather than guessed; `tools/check_wiki.py` stays `ok — 0 problem(s)` and
  `tools/verify_wiki_routes.py` prints `passed: true`.
- Card ③'s saved setting reaches the installed UI without touching a device:
  `dist/MaaLimbus/assets/interface.json` declares `mirror_run_count` (cases saved/1/2/3/5/10), its
  `zh_cn`/`en_us`/`ja_jp` label sets carry `mirror_run_count`, `mirror_run_count_description` and
  `mirror_run_count_keep`, and `dist/MaaLimbus/assets/resource/base/pipeline/mirror.json` carries the
  `MirrorRunCount` node. The window running now launched with `run_count: 0`, so the stop path itself is still the one
  part of this card that has not been seen to fire.
- The shop shelf's own reader is what names a card, and the transaction now folds the condensed `rn` ligature into
  `m` beside the typeface's other confusable glyphs. The live stop it repairs is recorded: run `pi-20261014-080122`
  ended with `Shop successor shows an offer the shelf never held` (68 steps, 67 clicks, `passed: false`) while
  settling a `Rusted Cutting Knife` purchase of 244 coins, because its own reservation frames read the 160-coin slot
  as `Thomy Path` and the returning shelf printed `Thorny Path`, the catalogue name. Replaying that stopped store
  against the returning frame `frame-0202.json` now returns `reconcile_purchase: True` with
  `bought[-1] = Rusted Cutting Knife` and `pending` cleared, and
  `tests/test_shop_transaction.py` pins both the fold and its refusal to shorten a title.

## The shop shelf's second reader gap, and the state guard (2026-10-14)

- The relaunched folded build stopped after 3 inputs on the same refusal (`pi-20261014-082326`, 41 events,
  `mirror_loop_stopped` reason `Shop successor shows an offer the shelf never held`, steps 4 / clicks 3). That run's
  own reservation `frame-0002` read the 144-coin slot as `Crownof Roses` and its returning `frame-0008` printed the
  catalogue spacing `Crown of Roses`, so the two keys differed by one blank. `src/maalimbus/shop/shop_transaction.py::_fold`
  now drops the blanks beside the confusable class and the `rn` ligature (a title still cannot be shortened), pinned by
  `tests/test_shop_transaction.py::test_a_space_the_reader_dropped_still_names_the_same_slot` and
  `::test_the_space_fold_is_not_a_licence_to_shorten_a_title`. Replaying the stopped store against `frame-0002` and
  `frame-0008` lists no offending offer at all.
- The launch after that never took a step: `pi-20261014-082856` recorded `mirror_loop_error`
  `ValueError: Configuration/state exceeds 2 MiB`, raised from `src/maalimbus/shop/shop_transaction.py:172` through
  `storage.py:43`, because `config/user-shop-3122877b....json` had reached 2,464,332 bytes. The cause was the decision
  context: `owned_bought` held the whole purchase records and every record carries its own decision context, so each
  purchase embedded the previous ones. `src/maalimbus/mirror/runner.py` now records their names,
  `shop_transaction._context` enforces that shape at the store boundary (names are what
  `shop_value_training._text_list` accepts), and `tools/prune_shop_state.py` rewrote the two live state files
  (2,464,332 -> 46,950 and 375,287 -> 36,674 bytes) touching only that field. Pinned by
  `tests/test_prune_shop_state.py`. The pruned store reads under the ordinary 2 MiB guard with all seven bought cards
  and the pending `Tangled Bundle` intent intact.
- The app was rebuilt once more so the frozen agent carries both fixes (`tools/make_local_app.py --mxu-exe
  build/mxu-interactive-artifact/mxu.exe --mxu-proof build/mxu-interactive-artifact/build-proof.json`, backup
  `dist/MaaLimbus.backup-17fd3ae48e124a06969f277e49945a44`, 3912 private files preserved, `agent_self_test: true`).
  The GUI Start that has to prove them live is the next entry.

## A refresh's successor frame can be caught mid-redraw (2026-10-14)

- The sixth real GUI Start (`dist/MaaLimbus/evidence/runtime/pi-20261014-193945`) sent one input: the shelf held
  nothing the gift plan wanted, so the run paid the 15-coin refresh at `[1478,168,86,28]` (currency 1127).
- Its successor frame `frame-0004` read two of the six slots and the counter still showed the pre-refresh coins, so
  `ShopTransaction.reconcile_refresh` was right to refuse to book an unproven receipt.
- `src/maalimbus/mirror/runner.py` now re-observes such a frame instead of stopping: bounded to three waits per visit, each
  noted as `shop_refresh_settling` with `input_sent: false`; the pending intent is never claimed by waiting, and the
  fourth unproven frame still stops the window.
- `tests/test_runner.py::test_a_refresh_successor_read_mid_change_waits_before_it_stops` pins the wait, the bound
  and the unclaimed intent. In that harness the fourth read trips the frame-identity guard rather than the delta.
- Still owed: the live run on that shop, and a complete five-floor clear.
- 2026-10-14 19:51 local, the live run on that shop
  (`dist/MaaLimbus/evidence/runtime/pi-20261014-195102`): the bounded wait is real -- three consecutive unproven
  successor frames, each noted `shop_refresh_settling` with `input_sent: false` and no ledger write, then the stop
  `Fresh refresh currency delta and complete changed shelf not proven`. The run's `frame-0005.png` shows why: the
  client is inside its scheduled maintenance window (`Server is under Scheduled Maintenance. You will be able to
  login after 12:00(KST)`), the shelf is greyed with two legible slots and the currency is unchanged at 1127. The
  refresh was never delivered, so the pending intent is left unclaimed rather than booked; the five-floor live
  acceptance stays open until the server returns.

### 2026-11-16 semantic-review storage follow-up

Reference-only semantic proposals now pin canonical captures instead of duplicating each image. Actual hash-verified compaction removed 164 untouched pending-review mirrors, freed 173,772,748 bytes and left 1,788,261,000 workspace bytes (`build/resume-20261116-review-storage-plan.result.json`). Canonical captures, proposals and reviews were unchanged. The related focused group passed 56 tests in 2.35 s; reviewed/corrected/missing/tampered evidence is retained. This is not model-quality or game completion proof. The Back transition candidate has a separate immutable correction: actual MIRROR_ENTRY, not a team picker or cancelled run.

Installed semantic collection was checked through actual packaged MirrorTask with Null input: TCP connected; STAR_GRACES stopped as configured, zero inputs; two queued proposals reference canonical captures with no duplicate PNG/JSON (`build/resume-20261116-review-storage-packaged-readonly.json`). Zero boxes on this menu is not a detection-quality result. The combined wiki/semantic/storage group passed 81 tests in 30.32 s. Launcher content-addressed helper reuse is source-only (21 focused tests), not an installed launcher or GUI restart claim.

Latest changed/related regression selected 33 test files and passed **272 with 1 skipped in 40.75 s**, own pytest exit 0 (`build/resume-20261116-changed-tests-final.log`). This is a scoped run, not a replacement for the previous complete red suite. No Team2 reset, new paid input, receipt or dungeon completion was performed.

Latest startup fallback targeted group: 78 passed, 1 skipped; final related map/wiki/update checks: 89 passed in 30.16 s. Actual installed frozen startup handling returned update_unavailable with install_attempted=False for an isolated older version and retained public metadata lacking assets. No GUI or game input occurred, and actual app/private game files were unchanged. Current workspace approximately 1.84 GB. This does not close GUI restart, public Windows delivery, full-update capacity, live MAP, Team2 or dungeon acceptance. See `build/resume-20261116-frozen-startup-fallback-verification.json` and wiki 6.4.5.
