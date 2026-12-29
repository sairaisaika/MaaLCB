# Windows 开发包

本地包包含未修改的 MXU 2.7.1、MaaFramework 5.12.2、独立打包的 Agent/有时限 Runner、EN/JP 资源、许可文本和公开项目源码。发布包也由它构建。

## 构建

使用已审核的本地归档；工具不自动联网下载、不覆盖旧安装，输入哈希不一致会拒绝。每次输出到新的 `build/windows-package-<唯一标识>` 目录。

```powershell
python tools/build_windows_package.py --mxu <MXU归档.zip> --maa <Maa归档.zip> --mxu-source <MXU对应源码归档.zip> --maa-source <Maa对应源码归档.zip>
```

| 输入 | 审核版本/来源 | SHA-256 |
| --- | --- | --- |
| MXU 二进制 | 官方 v2.7.1 Windows x86_64 归档 | 825A62AF7A344A7A47ADCA09D1414128E6F53A222A11CDF456F08D2E83D31724 |
| Maa 二进制 | 官方 v5.12.2 Windows x86_64 归档 | 55DCEE2306F95656949165237E781322F6858A1675A3B271BC045A50F43C41B7 |
| MXU 对应源码 | 已缓存的原始源码归档，提交 9fa8cc51e8ff8cd89d99f3ea55fe3a7a82e6ede3 | B350877C03598922B14D1804923E331361ACF64534494945274B80B5D28CEC35 |
| Maa 对应源码 | v5.12.2 实际发布提交 f625a60edeccd4549f9a71c0f74628d827ade8fb | 0013BAAA2F30B14EA6B102A5F1A1438D7CC97A60AAAA5040F755DA711B0A4ACF |

源归档哈希标识本地已审核输入的精确内容，不声称是上游发布的校验签名。改版本必须先审核新的来源及对应源码，再修改固定输入。

输出记录在 `build/windows-package-latest.json`。包内 `build-info.json` 保存输入来源/哈希、代码版本/是否有未提交变更、明确的验收缺口；`package-manifest.json` 保存逐文件校验。

构建要求源码已提交。发布文件输出为 `release-assets/MaaLCB-win-x64-<版本>.zip` 与 `SHA256SUMS`，版本取自包里的 `interface.json`。导出前校验完整 manifest、应用身份、独立启动器和对应源码，并检查嵌套源码里没有私有目录。输出目录必须新建，不能覆盖旧的。这一步不会上传任何东西。

源码归档只取公开源码、资源、测试、工具与文档。账户配置、运行日志、截图证据和旧安装目录均不复制到开发 ZIP。MXU 对应源码单独随包保存，Maa 原生依赖的完整源码/许可分发审计仍待完成。

## 游戏素材不进包

发行包只从已提交的文件构建：`assets/`、`docs/`、`THIRD_PARTY_NOTICES/` 和根目录说明文件取的是提交里的字节，不是工作目录里的文件。所以你本机导入的游戏位图、未跟踪的笔记和未提交的修改都不会进包。导出发行归档之前，`src/maalimbus/release/release_package.py` 的 `export_assets` 还会再查一遍包目录；发现识别位图、队伍编辑器头像源文件，或者内含它们的嵌套源码归档，就拒绝导出。

包里因此没有游戏素材。打包后的 Agent 自检会在结果的 `local_game_assets` 字段里按组写明缺什么，`MaaLimbusAgent.exe --local-assets-check` 单独报告一次（缺素材时退出码 2）；`build-info.json` 的 `pending` 也列着这一项。素材由用户按[本地游戏素材](local-assets.md)在本机提供。带自定义队伍编辑器的 MXU 客户端会把头像编进可执行文件，这样的包目前不能公开发行。

本地开发用的 `tools/make_local_app.py` 不打包也不发布，它照旧从工作目录复制 `assets/`，所以本机组装出来的应用带着你导入的素材，只供本机使用。

## 打包后路径

Agent 和 Runner 从自身可执行文件的安装位置定位包根目录，不使用当前工作目录或 PyInstaller 临时目录。打包 Agent 在导入 `maa.agent` 前指向相邻 `maafw`，避免该模块在导入时加载不存在的默认原生库。环境中遗留的其他应用资源路径不会覆盖打包根目录。

根 `interface.json` 只在构建副本中调整资源、语言、许可和 Agent 的相对路径；开发源码的 PI 入口保留原样。

## 检查一个包

```powershell
python tools/verify_packaged_agent_ipc.py --agent-exe <包目录>/agent/MaaLimbusAgent.exe
python tools/verify_packaged_mirror_loop.py --help
python tools/verify_update_stage.py --package-record build/windows-package-latest.json
```

第一条确认打包后的 Agent 能和界面说话，第二条用存下的画面跑主循环，第三条把包当成更新来校验。三条都不点游戏。包自己的 `MaaLimbusAgent.exe --self-test` 会检查点击用的文件、代码页和资源是否齐全。

