# 野坯手作陶器电商店铺 · Visual Coding 网站开发 · 电商店铺 · 中等

一道完整的题：原始需求、输入素材、参考成品、验收 rubric 四部分，都在 `task/` 下。

> 本仓库是一份自拟样本：店名、商品、价格、订单与文案都是为本单编的，不是真实委托脱敏。

## 这道题是什么

给一道「手作陶瓷器具电商店铺」的网页开发题：需求原文按真实委托的写法自拟（含两轮补充），输入素材是 24 件器物的目录、24 张主图和两张版式参考图，参考成品是能直接打开的四页站点，rubric 用 11 条判据（视觉 3、功能 5、定量 3）逐条判是或否。

## 目录

| 路径 | 内容 |
| --- | --- |
| `task/01-brief/需求原文.md` | 原始需求：选题、品牌规范、R1–R8、两轮补充 |
| `task/02-inputs/` | 输入素材：`catalog.csv`、`images/` 下 24 张 SVG 主图、两张参考图 |
| `task/03-reference/` | 参考成品：四页站点、`assets/`、启动与判定说明 |
| `task/04-rubric/` | 验收：`rubric.md` 与 `check.py` |
| `task/05-licenses/来源与授权.md` | 素材来源与授权 |
| `task/tools/gen_assets.py` | 素材生成脚本 |

## 运行与判定

- 启动：双击 `task/03-reference/index.html`，或在 `task/` 目录下执行 `python -m http.server 4173 --directory 03-reference`。
- 判定：在 `task/` 目录下执行 `python 04-rubric/check.py`。全部通过时退出码为 0。
- 重新生成素材：在 `task/` 目录下执行 `python tools/gen_assets.py`；加 `--check` 只比对不写盘。

## 环境

Python 3。判定脚本另需 Playwright：`pip install playwright`，再 `playwright install chromium`。成品本身不需要任何安装。
