<!-- 说明这次改动解决什么问题，依据是什么（实机记录、测得的数字、参考的项目）。
     Say what this change solves and what it rests on (a live record, measured numbers, a project you compared with). -->

## 改了什么 / What changed

## 依据 / Evidence

## 检查 / Checks

- [ ] `python tools/run_tests.py` 通过，退出码来自 pytest 本身（见 CONTRIBUTING.md）。 The suite passes; the exit code is pytest's own.
- [ ] 没有提交游戏素材、账号信息或本机路径。 No game assets, account details or local paths are committed.
- [ ] 新模块已登记到 `docs/wiki/routes.json` 的某条路由。 A new module is listed in a route of `docs/wiki/routes.json`.
- [ ] 改了界面文字时，`assets/i18n` 的三种语言都改了。 Interface text is changed in all three languages under `assets/i18n`.
- [ ] 没在实机上验证的部分已在说明里写明。 Anything not verified on a live game is named above.
