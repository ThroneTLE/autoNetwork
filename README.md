# 校园网自动登录

这是一个基于 `Playwright + ddddocr + Tkinter` 的校园网自动登录工具，提供图形化登录、验证码自动识别、断网自动重连、Windows/Ubuntu 开机自启动和托盘常驻。

## Windows 运行

```powershell
pip install -r requirements.txt
python gui.py
```

首次运行如果不存在 `config.json`，程序会自动根据 `config.template.json` 生成。

## Ubuntu 运行与开机自启动

在 Ubuntu 上推荐使用安装脚本，它会创建项目内 `.venv`、安装 Playwright Chromium，并创建 `systemd --user` 服务和定时器：

```bash
cd autoNetwork
chmod +x install_ubuntu.sh
./install_ubuntu.sh install
```

安装后编辑配置文件：

```bash
nano ~/.local/share/SWUST移动校园网登录/config.json
```

填好 `username` 和 `password` 后，可以立即测试：

```bash
./install_ubuntu.sh run
```

启动图形界面：

```bash
./install_ubuntu.sh gui
```

查看后台自启动/定时任务状态：

```bash
./install_ubuntu.sh status
journalctl --user -u campus-net-auto-login.service -f
```

卸载自启动服务：

```bash
./install_ubuntu.sh uninstall
```

说明：

- Ubuntu 默认使用 Playwright 自带 Chromium，不再强依赖 Edge。
- 自启动使用用户级 systemd，登录系统后会自动运行一次，并由 timer 每 5 分钟补充检测。
- 安装脚本会启用 `campus-net-auto-login.service` 和 `campus-net-auto-login.timer`，所以重启 Ubuntu 并登录后会自动执行。
- 如果希望未登录桌面时也能运行用户服务，可执行 `loginctl enable-linger "$USER"`。
- 如果自动选择网卡不准，可以在 `config.json` 中设置 `interface_hint`，例如 `wlan`、`wifi`、`enp`。
- `config.json` 包含账号密码，已经被 `.gitignore` 忽略，推送到 GitHub 前不要手动添加它。

## 打包

```powershell
pip install pyinstaller
python build.py
```

新的瘦身构建产物会输出到 `release/校园网自动登录/`，避免被旧的 `dist/` 目录污染。

## 安装包

```powershell
python build_installer.py
```

会生成 `release_installer/SWUST移动校园网登录安装包.exe`。安装时可选择安装目录，程序会在系统“应用和功能”注册卸载入口，并生成 `uninstall.cmd`。

## 瘦身结论

工程体积大，主要不是源码，而是这些目录：

- `dist/`：打包后的发布目录
- `build/`：PyInstaller 构建中间产物
- `chrome_profile/`：Playwright 持久化浏览器配置和缓存

本次调整已经做了这些优化：

- 删除未使用的 `selenium` 和 `webdriver-manager`
- 删除重复的 `playwright_login.py`
- OCR 默认改为 `beta=True`
- 新的 `build.py` 只保留 `ddddocr/common.onnx`

## 注意

- `config.json` 中包含账号密码，不建议提交到仓库。
- `dist/` 和 `build/` 只属于发布产物，不属于源码。
