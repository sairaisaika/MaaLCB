# 软件更新

启动任务清单时，程序问一次 GitHub 有没有新版本。打开了自动更新并且有新版本时，它会等
MaaLCB 完全关闭，再下载、校验、安装，然后重新打开。运行中不替换任何文件。

## 换哪些文件

只换程序自己的文件：旧包清单和新包清单里写明的那些。旧文件先移到安装目录旁边的
`MaaLimbus-update-<编号>/backup`，新文件再移进来；同一块硬盘上只是改位置，不复制。
设置、运行记录、识别图和你自己放进去的文件都不碰。

| 情况 | 结果 |
|---|---|
| 没网、下载不完整、校验不对 | 旧版本原样可用；同一版本一小时后再试 |
| 硬盘放不下 | 下载之前就停；需要约四倍于压缩包的空间 |
| 新版本自检没通过 | 旧文件全部放回；同一版本一天后再试 |
| 安装到一半断电 | 目录里没有 `MaaLimbus.exe`，但有 `更新没有完成-双击修复.cmd`；双击它，旧版本会恢复 |
| 备份对不上原来的文件 | 什么都不改，留着备份，需要人来看 |

最近一次的结果写在 `build/startup-update-result.json`，事务记录在
`MaaLimbus-update-<编号>/transaction.json`。

## 发布包要满足什么

- 稳定频道只认正式发布，公测频道也认标明的预发布；版本号形如 `v0.4.0`。
- 恰好一个 `MaaLCB-win-x64-<tag>.zip` 和一个 `SHA256SUMS`。v0.3.0 及更早的更新器只认旧名字，
  所以不会去装新包，需要手动换一次。
- 包内清单 `package-manifest.json` 必须列全每个文件，不能带 `config`、`evidence`、`logs`、`build`。
- 校验证明内容一致，**不是发布者签名**。

## 代码在哪里

| 做什么 | 文件 |
|---|---|
| 问有没有新版本、安排安装 | `src/maalimbus/release/software_update.py`、`startup_update.py` |
| 下载和校验 | `src/maalimbus/release/update_stage.py` |
| 替换、撤销、断电恢复 | `src/maalimbus/release/update_session.py` |
| 等程序关闭、重新打开 | `tools/launch_app.py` |

开发者只想下载并校验、不安装时：`python tools/check_update.py --stage`。
