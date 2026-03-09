# 瘦身审计

审计时间：2026-03-08

## 当前体积来源

- `dist/` 约 396 MB
- `build/` 约 37 MB
- `chrome_profile/` 约 18 MB

`dist/_internal` 中的主要体积来源：

- `cv2` 约 97.9 MB
- `playwright` 约 97.6 MB
- `ddddocr` 约 84.0 MB
- `numpy.libs` 约 36.4 MB
- `onnxruntime` 约 16.3 MB

## 已处理问题

- 清理未使用依赖：`selenium`、`webdriver-manager`
- 删除重复登录实现：`playwright_login.py`
- 删除过期且绑定绝对路径的 `.spec` 文件
- 重写 `build.py`，避免 `ddddocr` 的全量收集
- OCR 调整为 `beta=True`，使打包只保留 `common.onnx`

## 后续可继续优化

- 如果确认 OCR 路径不再强依赖 `cv2`，可继续评估替换 OCR 方案
- 如果发布目标机器均安装 Edge，可继续验证是否还能裁剪 `playwright` 中的部分运行时
- 定期清理 `chrome_profile/Default/Cache` 可减少运行目录膨胀
