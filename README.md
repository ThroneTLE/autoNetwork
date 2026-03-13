# 校园网自动登录

这是一个基于 `Playwright + ddddocr + Tkinter` 的校园网自动登录工具，提供图形化登录、验证码自动识别、断网自动重连、Windows 开机自启动和托盘常驻。

## 运行

```powershell
pip install -r requirements.txt
python gui.py
```

首次运行如果不存在 `config.json`，程序会自动根据 `config.template.json` 生成。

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
