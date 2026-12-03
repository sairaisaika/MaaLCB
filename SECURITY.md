# 安全说明 / Security

## 报告问题 / Reporting a problem

请通过 GitHub 的[私密漏洞报告](https://github.com/sairaisaika/MaaLCB/security/advisories/new)提交，不要开公开 issue。
说明受影响的版本、复现步骤和可能的影响。

Please report through GitHub's [private vulnerability reporting](https://github.com/sairaisaika/MaaLCB/security/advisories/new),
not a public issue. Say which version is affected, how to reproduce it and what it could lead to.

## 范围 / Scope

- 本项目在你自己的机器上运行，通过 adb 操作你指定的模拟器；本项目自己的代码不上传运行数据，也不保存账号密码。
  The program runs on your own machine and drives the emulator you point it at through adb; this project's own code
  uploads no run data and stores no credentials.
- 运行记录（截图和文字识别结果）留在安装目录及其旁边的归档里。主界面和标题画面的截图会带着账号编号：
  **分享日志或截图前请先检查**。
  Run records (screenshots and OCR text) stay in the installation folder and the archive beside it. Screenshots of the
  main screen and the title screen show your account number: **check before you share logs or screenshots**.
- 客户端自带的本机网页界面只监听本机地址；「允许局域网访问」默认关闭，打开前请了解它会让同一网络里的设备操作客户端。
  The client's own web interface listens on the local address only; "allow LAN access" is off by default, and turning
  it on lets devices on the same network operate the client.
- 发行包没有代码签名，请用包里的 `SHA256SUMS` 核对下载。
  Release packages are not code-signed; check the download against the `SHA256SUMS` published with it.

## 支持的版本 / Supported versions

只维护最新的发行版和 `main` 分支。 Only the latest release and the `main` branch are maintained.
