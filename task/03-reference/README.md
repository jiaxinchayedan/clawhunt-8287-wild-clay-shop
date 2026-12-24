# 参考成品 · 野坯手作陶器电商店铺

站点一共四页：首页、商品详情页、购物车页和结算页。零构建、零外链、不引入第三方运行时库，字体只用系统字体。

## 启动

- 双击 `03-reference/index.html`（file:// 方式）。
- 或在 `task/` 目录下执行 `python -m http.server 4173 --directory 03-reference`，然后打开 `http://127.0.0.1:4173/`。

两种方式下功能完全一样。

## 判定

在 `task/` 目录下执行 `python 04-rubric/check.py`。脚本需要 Python 3 与 Playwright（`pip install playwright`、`playwright install chromium`）。它先跑交付完整性断言 T1–T7，再用 file:// 与本地服务各跑一遍 11 条判据，逐条输出 PASS/FAIL 与实测值；全部通过时退出码为 0。

## 目录

| 路径 | 内容 |
| --- | --- |
| `index.html` | 首页：工作室说明条、分类栏、商品列表 |
| `product.html` | 商品详情：`product.html?id=<product_id>`，切换釉色、填数量、加购 |
| `cart.html` | 购物车：调数量、删除、小计与合计 |
| `checkout.html` | 结算：订单摘要、收货表单校验、订单确认 |
| `assets/site.css` | 站点样式；色板、字号、字重、圆角、间距集中在 `:root` |
| `assets/catalog.js` | 目录数据：釉色表、器型模板、24 件商品与 48 个规格；由 `tools/gen_assets.py` 读 `02-inputs/catalog.csv` 生成。`catalog.csv` 是脚本的输出而非输入：改数据要改 `tools/gen_assets.py` 里的作者表再重新生成，不要手改 CSV |
| `assets/cart.js` | 站点脚本：目录视图、购物车存储（localStorage）、四页的页面控制器 |

## 已知限制

- 只做桌面 1280 宽视口，没有手机端适配。
- 没有后端与支付。订单只显示在结算页，不落库；订单号序号存在 localStorage 里。
- 购物车存在浏览器 localStorage 里：换浏览器、清除站点数据或用无痕窗口都会丢。
- 主图是脚本生成的矢量示意图，不是实物照片。
- 订单确认不跨刷新保留：刷新结算页会回到空购物车的结算页。
