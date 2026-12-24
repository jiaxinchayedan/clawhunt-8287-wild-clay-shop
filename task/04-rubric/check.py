#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""8287 判定脚本：逐条判定 rubric.md 的 11 条判据与 7 条交付完整性断言。

用法（任意工作目录下都可以）：python 04-rubric/check.py

先跑 T1–T7（只看文件），再用 file:// 与本地服务两种启动方式各跑一遍
V1–V3、F1–F5、Q1–Q3（用 Playwright 驱动 Chromium，真点、真填、真读页面）。
期望值取自需求原文的品牌规范表、釉色表和 catalog.csv；页面上的实测值一律从浏览器里读。
不读系统时间、不访问外网、不依赖本机路径，同一份仓库在任何机器上的输出一致。
"""
from __future__ import annotations

import base64
import csv
import re
import subprocess
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # 缺 Playwright 时给出安装命令并以退出码 2 结束
    print("缺少 Playwright。请先执行：pip install playwright　然后：playwright install chromium")
    sys.exit(2)

HERE = Path(__file__).resolve().parent
TASK = HERE.parent
BRIEF = TASK / "01-brief" / "需求原文.md"
INPUTS = TASK / "02-inputs"
IMAGES = INPUTS / "images"
REF = TASK / "03-reference"
RUBRIC = HERE / "rubric.md"
LICENSE = TASK / "05-licenses" / "来源与授权.md"
GEN = TASK / "tools" / "gen_assets.py"

VIEW = {"width": 1280, "height": 800}
MAX_QTY = 20  # 需求原文 R3/R4：每行数量上限 20
MIN_CONTRAST = 4.5

# 合同写死的条目名与文件
R_NAMES = {
    "R1": "首页商品列表与分类筛选",
    "R2": "详情页釉色选择",
    "R3": "加入购物车",
    "R4": "购物车数量增减与小计",
    "R5": "购物车持久化",
    "R6": "结算表单校验",
    "R7": "订单确认",
    "R8": "构建与启动说明",
}
PAGES = {"首页": "index.html", "商品详情": "product.html", "购物车": "cart.html", "结算": "checkout.html"}
TITLE_TAIL = "野坯手作陶器｜电商店铺 · Visual Coding 网站开发 · 中等"
HERO_TAGLINE = "土是野的，器是慢的"  # 需求原文 R1：说明条里的品牌语
REQUIRED = [
    "01-brief/需求原文.md",
    "02-inputs/catalog.csv",
    "02-inputs/参考图-首页.svg",
    "02-inputs/参考图-商品详情.svg",
    "03-reference/index.html",
    "03-reference/product.html",
    "03-reference/cart.html",
    "03-reference/checkout.html",
    "03-reference/assets/site.css",
    "03-reference/assets/catalog.js",
    "03-reference/assets/cart.js",
    "03-reference/README.md",
    "04-rubric/rubric.md",
    "04-rubric/check.py",
    "05-licenses/来源与授权.md",
    "tools/gen_assets.py",
]
LICENSE_NAME = "本单样本许可"
LICENSE_SENTENCE = "授权委托方用于 AI 模型训练与评测，允许改写加工；样本仅供委托方评测与训练，不转售，不向第三方再分发。"
START_COMMANDS = ["03-reference/index.html", "python -m http.server 4173 --directory 03-reference", "python 04-rubric/check.py"]
CSV_FIELDS = ["product_id", "name", "category", "glaze", "price_cents"]

# 品牌规范表的条目 -> site.css 的变量名（条目名与需求原文里的表逐字一致）
BRAND_VARS = {
    "页面底色": "--page",
    "面板底色（摘要、表单、订单确认）": "--panel",
    "墨色（标题、正文）": "--ink",
    "淡墨（辅助文字）": "--ink-soft",
    "主色": "--accent",
    "主色（悬停）": "--accent-hover",
    "禁用底色": "--disabled",
    "细线": "--line",
    "商品图底色": "--image",
    "说明条副标题颜色": "--sub",
    "正文字号": "--fs-body",
    "辅助字号": "--fs-aux",
    "价格字号": "--fs-price",
    "区块标题字号": "--fs-section",
    "页面标题字号": "--fs-page",
    "店名字号": "--fs-shop",
    "详情价格字号": "--fs-detail-price",
    "购物车合计字号": "--fs-total",
    "说明条标题字号": "--fs-hero",
    "标题字重": "--fw-title",
    "正文字重": "--fw-body",
    "价格字重": "--fw-price",
    "按钮圆角": "--r-button",
    "卡片圆角": "--r-card",
}

# data-role -> [(计算样式属性, 品牌规范表条目)]
ROLE_EXPECT = {
    "page-title": [("fontSize", "页面标题字号"), ("fontWeight", "标题字重"), ("color", "墨色（标题、正文）")],
    "section-title": [("fontSize", "区块标题字号"), ("fontWeight", "标题字重")],
    "item-name": [("fontSize", "正文字号"), ("fontWeight", "标题字重"), ("color", "墨色（标题、正文）")],
    "body-text": [("fontSize", "正文字号"), ("fontWeight", "正文字重"), ("color", "墨色（标题、正文）")],
    "aux": [("fontSize", "辅助字号"), ("color", "淡墨（辅助文字）")],
    "price": [("fontSize", "价格字号"), ("fontWeight", "价格字重")],
    "shop-name": [("fontSize", "店名字号"), ("fontWeight", "标题字重")],
    "detail-price": [("fontSize", "详情价格字号"), ("fontWeight", "价格字重")],
    "cart-total": [("fontSize", "购物车合计字号"), ("fontWeight", "价格字重")],
    "hero-title": [("fontSize", "说明条标题字号"), ("fontWeight", "标题字重")],
    "hero-sub": [("color", "说明条副标题颜色")],
    "btn-primary": [("backgroundColor", "主色"), ("borderRadius", "按钮圆角")],
    "card": [("backgroundColor", "面板底色（摘要、表单、订单确认）"), ("borderRadius", "卡片圆角")],
    "panel": [("backgroundColor", "面板底色（摘要、表单、订单确认）")],
}


# ---------------------------------------------------------------------------
# 文本与数值小工具
# ---------------------------------------------------------------------------

def parse_tables(text: str) -> list:
    """把 Markdown 里连续的 | … | 行切成表：{"header": [...], "rows": [[...], ...]}。"""
    tables, current = [], None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("|") and s.endswith("|"):
            cells = [c.strip().strip("`").strip() for c in s.strip("|").split("|")]
            if current is None:
                current = {"header": cells, "rows": []}
            elif not all(set(c) <= set("-: ") for c in cells):
                current["rows"].append(cells)
        elif current is not None:
            tables.append(current)
            current = None
    if current is not None:
        tables.append(current)
    return tables


def section(text: str, heading: str) -> str:
    """取标题为 heading 的小节正文（到下一个同级或更高级标题为止）。"""
    lines = text.splitlines()
    level = len(heading) - len(heading.lstrip("#"))
    out, inside = [], False
    for line in lines:
        if line.strip() == heading:
            inside = True
            continue
        if inside:
            marks = len(line) - len(line.lstrip("#"))
            if line.startswith("#") and marks <= level:
                break
            out.append(line)
    return "\n".join(out)


def money(cents: int) -> str:
    return f"¥{cents // 100:,}.{cents % 100:02d}"


def price_label(specs: list) -> str:
    live = [c for _glaze, c in specs if c > 0]
    if not live:
        return "已售罄"
    low, high = min(live), max(live)
    return money(low) if low == high else money(low) + "–" + money(high)


def hex_to_rgb(value: str) -> str:
    v = value.lstrip("#")
    return f"rgb({int(v[0:2], 16)}, {int(v[2:4], 16)}, {int(v[4:6], 16)})"


def parse_rgb(value: str) -> tuple:
    nums = [float(x) for x in re.findall(r"[\d.]+", value)[:3]]
    return tuple(nums)


def luminance(rgb: tuple) -> float:
    def channel(c: float) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(fg: tuple, bg: tuple) -> float:
    a, b = luminance(fg), luminance(bg)
    if a < b:
        a, b = b, a
    return (a + 0.05) / (b + 0.05)


def ring_visible(ring) -> bool:
    """焦点环可见：outline 样式不是 none、线宽大于 0、颜色不透明。"""
    if not ring or ring["style"] in ("none", "hidden"):
        return False
    width = [float(x) for x in re.findall(r"[\d.]+", ring["width"])]
    color = [float(x) for x in re.findall(r"[\d.]+", ring["color"])]
    return bool(width) and width[0] > 0 and (len(color) < 4 or color[3] > 0)


def auto_margin_selectors(css: str) -> list:
    """site.css 里带 margin: auto 的选择器。这些元素的 margin 是布局算出来的余量（居中、贴底），不算间距取值。"""
    out = []
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", css, flags=re.S)):
        if re.search(r"margin(?:-(?:top|right|bottom|left))?\s*:[^;]*\bauto\b", body):
            out.append(selector.strip())
    return out


def decode_image(data_uri: str) -> bytes:
    return base64.b64decode(data_uri.split(",", 1)[1])


def product_path(pid: str, glaze: str = None) -> str:
    path = f"product.html?id={pid}"
    return path + f"&glaze={quote(glaze)}" if glaze else path


class Report:
    def __init__(self) -> None:
        self.total = 0
        self.failed = 0

    def add(self, ok: bool, code: str, name: str, measured: str, mode: str = None) -> None:
        self.total += 1
        if not ok:
            self.failed += 1
        tag = f"[{mode}] " if mode else ""
        print(f"{'PASS' if ok else 'FAIL'}  {tag}{code}  {name}  {measured}")


# ---------------------------------------------------------------------------
# 载入期望值（文件缺失时留空，交给 T1 判 FAIL，而不是让脚本崩）
# ---------------------------------------------------------------------------

def load_env() -> dict:
    env = {"brand": {}, "glazes": {}, "catalog": {}, "csv_rows": 0, "names": {}, "brief": "", "rubric": "", "license": ""}
    if BRIEF.exists():
        env["brief"] = BRIEF.read_text(encoding="utf-8")
        for table in parse_tables(env["brief"]):
            if table["header"] == ["项", "取值"]:
                for row in table["rows"]:
                    if len(row) >= 2:
                        env["brand"][row[0]] = row[1]
            elif table["header"] == ["釉色", "本体", "亮部", "暗部"]:
                for row in table["rows"]:
                    if len(row) >= 4:
                        env["glazes"][row[0]] = {"body": row[1], "light": row[2], "dark": row[3]}
    if (INPUTS / "catalog.csv").exists():
        with open(INPUTS / "catalog.csv", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            env["csv_fields"] = list(reader.fieldnames or [])
            for row in reader:
                pid = row["product_id"]
                product = env["catalog"].setdefault(pid, {"name": row["name"], "category": row["category"], "specs": []})
                product["specs"].append((row["glaze"], int(row["price_cents"])))
                env["csv_rows"] += 1
    if RUBRIC.exists():
        env["rubric"] = RUBRIC.read_text(encoding="utf-8")
        for table in parse_tables(env["rubric"]):
            if table["header"][:2] == ["编号", "判据"]:
                for row in table["rows"]:
                    env["names"][row[0]] = row[1]
            elif table["header"][:2] == ["编号", "断言"]:
                for row in table["rows"]:
                    env["names"][row[0]] = row[1]
    if LICENSE.exists():
        env["license"] = LICENSE.read_text(encoding="utf-8")
    return env


# ---------------------------------------------------------------------------
# T1–T7：交付完整性
# ---------------------------------------------------------------------------

def t1(env: dict):
    missing = [rel for rel in REQUIRED if not (TASK / rel).is_file()]
    catalog = env["catalog"]
    fields = env.get("csv_fields", [])
    rows = env["csv_rows"]
    sold_out = sum(1 for p in catalog.values() for _g, c in p["specs"] if c == 0)
    two_specs = all(len(p["specs"]) == 2 for p in catalog.values())
    images = sorted(p.name for p in IMAGES.glob("*.svg")) if IMAGES.is_dir() else []
    expect_images = [f"W{i:02d}.svg" for i in range(1, 25)]
    ok = (
        not missing
        and fields == CSV_FIELDS
        and len(catalog) == 24
        and rows == 48
        and two_specs
        and sold_out == 5
        and images == expect_images
    )
    measured = (
        f"合同文件 {len(REQUIRED) - len(missing)}/{len(REQUIRED)} 齐全；"
        f"catalog.csv {len(fields)} 个字段、{len(catalog)} 个商品、{rows} 个规格行、{sold_out} 行售罄；主图 {len(images)} 张"
    )
    if missing:
        measured += "；缺 " + "、".join(missing)
    return ok, measured


def criteria_rows(env: dict) -> list:
    for table in parse_tables(env["rubric"]):
        if table["header"][:2] == ["编号", "判据"]:
            return table["rows"]
    return []


def t2(env: dict):
    found = dict(re.findall(r"^### (R[1-8]) (.+)$", env["brief"], re.M))
    rows = criteria_rows(env)
    covered = set()
    unknown = set()
    for row in rows:
        tokens = re.findall(r"R[1-8]", row[2]) if len(row) > 2 else []
        covered.update(tokens)
        unknown.update(t for t in tokens if t not in found)
    uncovered = sorted(set(R_NAMES) - covered)
    ok = found == R_NAMES and not uncovered and not unknown and len(rows) == 11
    measured = f"需求条目 {sum(1 for k in R_NAMES if found.get(k) == R_NAMES[k])}/8 名称与合同一致；判据覆盖 {len(covered)}/8 条需求，判据里不存在的需求 {len(unknown)} 条"
    if uncovered:
        measured += "；未覆盖 " + " ".join(uncovered)
    return ok, measured


def t3(env: dict):
    rows = criteria_rows(env)
    ids = [row[0] for row in rows]
    groups = {
        "视觉": len([i for i in ids if re.fullmatch(r"V\d", i)]),
        "功能": len([i for i in ids if re.fullmatch(r"F\d", i)]),
        "定量": len([i for i in ids if re.fullmatch(r"Q\d", i)]),
    }
    complete = sum(1 for row in rows if len(row) >= 6 and all(cell for cell in row[:6]) and row[5] == row[0])
    ok = groups == {"视觉": 3, "功能": 5, "定量": 3} and len(rows) == 11 and complete == 11
    measured = f"视觉 {groups['视觉']} / 功能 {groups['功能']} / 定量 {groups['定量']}；四要素齐全 {complete}/11"
    return ok, measured


def t4(env: dict):
    files = sorted(p.relative_to(TASK).as_posix() for base in ("02-inputs", "03-reference") for p in (TASK / base).rglob("*") if p.is_file())
    entries = {}
    for table in parse_tables(env["license"]):
        if table["header"][:3] == ["路径", "来源", "许可"]:
            for row in table["rows"]:
                if len(row) >= 3:
                    entries[row[0]] = (row[1], row[2])
    listed = [rel for rel in files if rel in entries and entries[rel][1] == LICENSE_NAME and entries[rel][0]]
    has_sentence = LICENSE_SENTENCE in env["license"]
    no_cc = "cc by" not in env["license"].lower()
    ok = len(listed) == len(files) and len(files) > 0 and has_sentence and no_cc
    measured = f"素材文件 {len(listed)}/{len(files)} 个有条目且许可列为「{LICENSE_NAME}」；授权声明原句{'齐全' if has_sentence else '缺失'}；CC BY {'未出现' if no_cc else '出现'}"
    return ok, measured


def t5(env: dict):
    topic = section(env["brief"], "## 选题")
    keys = ["电商店铺", "Visual Coding 网站开发", "中等"]
    topic_ok = all(k in topic for k in keys)
    titles = {}
    for name, file in PAGES.items():
        path = REF / file
        match = re.search(r"<title>(.*?)</title>", path.read_text(encoding="utf-8")) if path.exists() else None
        titles[name] = match.group(1) if match else ""
    title_ok = sum(1 for name, title in titles.items() if title == f"{name} · {TITLE_TAIL}")
    ok = topic_ok and title_ok == 4
    measured = f"选题段{'含' if topic_ok else '缺'} 电商店铺 / Visual Coding 网站开发 / 中等；四页标题 {title_ok}/4 一致"
    return ok, measured


def t6(env: dict):
    proc = subprocess.run([sys.executable, str(GEN), "--check"], cwd=str(TASK), capture_output=True, text=True, encoding="utf-8")
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    ok = proc.returncode == 0
    measured = f"gen_assets.py --check 退出码 {proc.returncode}：{lines[-1] if lines else '（无输出）'}"
    return ok, measured


def t7(env: dict):
    readme = (REF / "README.md").read_text(encoding="utf-8") if (REF / "README.md").exists() else ""
    r8 = section(env["brief"], "### R8 构建与启动说明")
    in_readme = sum(1 for cmd in START_COMMANDS if cmd in readme)
    in_r8 = sum(1 for cmd in START_COMMANDS if cmd in r8)
    ok = in_readme == 3 and in_r8 == 3 and "双击" in readme
    measured = f"README 写明 {in_readme}/3 条命令，R8 写明 {in_r8}/3 条命令"
    return ok, measured


FILE_ASSERTIONS = [("T1", t1), ("T2", t2), ("T3", t3), ("T4", t4), ("T5", t5), ("T6", t6), ("T7", t7)]


# ---------------------------------------------------------------------------
# 浏览器会话
# ---------------------------------------------------------------------------

class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def start_server(directory: Path) -> ThreadingHTTPServer:
    handler = partial(QuietHandler, directory=str(directory))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class Session:
    """一种启动方式下的浏览器会话。每个断言用独立上下文（空 localStorage），互不污染。"""

    def __init__(self, pw, mode: str, base: str) -> None:
        self.mode = mode
        self.base = base
        self.browser = pw.chromium.launch()
        self.pages = 0
        self.console_errors = []
        self.external = []
        self.failed = []
        self.bad_status = []

    def _on_request(self, request) -> None:
        url = request.url
        if url.startswith(("data:", "blob:")) or url.startswith(self.base):
            return
        self.external.append(url[:80])

    def _on_response(self, response) -> None:
        if response.status >= 400:
            self.bad_status.append(f"{response.status} {response.url[:80]}")

    def new_context(self):
        return self.browser.new_context(viewport=VIEW)

    def open(self, ctx, path: str):
        page = ctx.new_page()
        self.pages += 1
        page.on("console", lambda msg: self.console_errors.append(f"{msg.type} {msg.text}") if msg.type == "error" else None)
        page.on("pageerror", lambda err: self.console_errors.append(f"pageerror {err}"))
        page.on("request", self._on_request)
        page.on("requestfailed", lambda req: self.failed.append(req.url[:80]))
        page.on("response", self._on_response)
        page.goto(self.base + path, wait_until="load")
        return page

    @staticmethod
    def settle(page) -> None:
        page.wait_for_function("document.images.length === 0 || [...document.images].every(i => i.complete)")
        page.wait_for_function("document.getAnimations().every(a => a.playState !== 'running')")


# ---------------------------------------------------------------------------
# 页面里用到的取数脚本
# ---------------------------------------------------------------------------

JS_V1_SAMPLES = """() => {
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden';
  };
  const pick = (el, props) => {
    const cs = getComputedStyle(el);
    const out = {};
    props.forEach((p) => { out[p] = cs[p]; });
    return out;
  };
  const roles = [...document.querySelectorAll('[data-role]')].filter(visible).map((el) =>
    Object.assign({ role: el.getAttribute('data-role') }, pick(el, ['fontSize', 'fontWeight', 'color', 'backgroundColor', 'borderRadius', 'fontFamily'])));
  const rails = [...document.querySelectorAll('.rail-item')].filter(visible).map((el) =>
    Object.assign({ pressed: el.getAttribute('aria-pressed') === 'true' }, pick(el, ['fontSize', 'color', 'borderLeftColor'])));
  const selected = document.querySelector('.glaze-option.is-selected');
  const probe = document.createElement('span');
  probe.style.color = 'var(--accent)';
  document.body.appendChild(probe);
  const accent = getComputedStyle(probe).color;
  probe.remove();
  const allowed = '.btn-primary, .glaze-option.is-selected, .rail-item[aria-pressed="true"], .field-error';
  const used = new Set();
  const stray = new Set();
  document.querySelectorAll('body *').forEach((el) => {
    if (el.closest('script, style')) return;
    const cs = getComputedStyle(el);
    const hit = ['color', 'backgroundColor', 'borderTopColor', 'borderRightColor', 'borderBottomColor', 'borderLeftColor'].filter((p) => cs[p] === accent);
    if (!hit.length) return;
    const name = el.tagName.toLowerCase() + (el.className ? '.' + String(el.className).trim().split(/\\s+/).join('.') : '');
    (el.closest(allowed) ? used : stray).add(name);
  });
  return {
    roles: roles,
    rails: rails,
    bodyBackground: getComputedStyle(document.body).backgroundColor,
    selectedBorder: selected ? getComputedStyle(selected).borderTopColor : '',
    accent: accent,
    used: [...used],
    stray: [...stray]
  };
}"""

JS_SPACING = """(autoMargin) => {
  const props = ['paddingTop', 'paddingRight', 'paddingBottom', 'paddingLeft', 'marginTop', 'marginRight', 'marginBottom', 'marginLeft', 'rowGap', 'columnGap'];
  const out = [];
  document.querySelectorAll('body *').forEach((el) => {
    if (el.closest('script, style')) return;
    const cs = getComputedStyle(el);
    if (cs.display === 'none') return;
    const skipMargin = autoMargin.some((sel) => { try { return el.matches(sel); } catch (e) { return false; } });
    const box = {};
    props.forEach((p) => { if (!(skipMargin && p.indexOf('margin') === 0)) box[p] = cs[p]; });
    const name = el.tagName.toLowerCase() + (el.className ? '.' + String(el.className).trim().split(/\\s+/).join('.') : '');
    out.push({ tag: name, box: box });
  });
  return out;
}"""

JS_FOCUS = """() => {
  const a = document.activeElement;
  if (!a || a === document.body) return { glaze: null, button: null };
  const ring = (el) => {
    const cs = getComputedStyle(el);
    return { style: cs.outlineStyle, width: cs.outlineWidth, color: cs.outlineColor };
  };
  const label = a.closest('.glaze-option');
  return { glaze: label ? ring(label) : null, button: a.id === 'add-cart' ? ring(a) : null };
}"""

JS_HERO = """() => {
  const h = document.querySelector('.hero');
  if (!h) return { exists: false, title: '', sub: '', interactive: 0 };
  const title = h.querySelector('.hero-title');
  const sub = h.querySelector('.hero-sub');
  return {
    exists: true,
    title: title ? title.textContent.trim() : '',
    sub: sub ? sub.textContent.trim() : '',
    interactive: h.querySelectorAll('a, button, input, select, textarea, [tabindex]').length
  };
}"""

JS_TEXT_SAMPLES = """() => {
  const out = [];
  const seen = new Set();
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    const text = node.nodeValue.trim();
    if (!text) continue;
    const el = node.parentElement;
    if (seen.has(el)) continue;
    seen.add(el);
    if (el.closest('script, style, template, [hidden], [aria-hidden="true"]')) continue;
    const cs = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    if (cs.visibility === 'hidden' || cs.display === 'none' || r.width === 0 || r.height === 0) continue;
    let bg = '';
    let p = el;
    while (p) {
      const c = getComputedStyle(p).backgroundColor;
      if (c && c !== 'rgba(0, 0, 0, 0)' && c !== 'transparent') { bg = c; break; }
      p = p.parentElement;
    }
    out.push({
      text: text.slice(0, 12),
      color: cs.color,
      bg: bg || getComputedStyle(document.body).backgroundColor,
      disabled: !!el.closest('button:disabled, input:disabled, textarea:disabled, [aria-disabled="true"]')
    });
  }
  return out;
}"""

JS_LAYOUT = """(spec) => {
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none';
  };
  const rect = (el) => {
    const r = el.getBoundingClientRect();
    return { l: r.left, t: r.top, r: r.right, b: r.bottom };
  };
  const hit = (a, b) => {
    const w = Math.min(a.r, b.r) - Math.max(a.l, b.l);
    const h = Math.min(a.b, b.b) - Math.max(a.t, b.t);
    return w > 0.5 && h > 0.5;
  };
  const overlaps = [];
  const outside = [];
  let items = 0;
  let cross = 0;
  spec.groups.forEach((sel) => {
    const els = [...document.querySelectorAll(sel)].filter(visible);
    const rs = els.map(rect);
    items += els.length;
    for (let i = 0; i < rs.length; i++) {
      if (rs[i].r > window.innerWidth + 0.5 || rs[i].l < -0.5) outside.push(els[i].className);
      for (let j = i + 1; j < rs.length; j++) {
        if (hit(rs[i], rs[j])) overlaps.push(els[i].className + ' × ' + els[j].className);
      }
    }
  });
  spec.pairs.forEach((pair) => {
    const as = [...document.querySelectorAll(pair[0])].filter(visible);
    const bs = [...document.querySelectorAll(pair[1])].filter(visible);
    as.forEach((a) => bs.forEach((b) => {
      cross += 1;
      if (hit(rect(a), rect(b))) overlaps.push(a.className + ' × ' + b.className + '（跨组）');
    }));
  });
  const imgs = [...document.images].filter(visible);
  return {
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    overlaps: overlaps,
    outside: outside,
    items: items,
    cross: cross,
    imgsTotal: imgs.length,
    imgsOk: imgs.filter((i) => i.complete && i.naturalWidth > 0).length
  };
}"""

JS_CARDS = """() => [...document.querySelectorAll('#product-list .card')].map((c) => ({
  id: c.getAttribute('data-product'),
  name: c.querySelector('.card-name').textContent.trim(),
  category: c.querySelector('.card-cat').textContent.trim(),
  price: c.querySelector('.card-price').textContent.trim(),
  image: c.querySelector('img').src,
  glazes: [...c.querySelectorAll('.glaze-line')].map((l) => ({
    glaze: l.querySelector('.glaze-name').textContent.trim(),
    soldout: l.getAttribute('data-soldout') === 'true',
    tag: l.querySelector('.soldout-tag') ? l.querySelector('.soldout-tag').textContent.trim() : ''
  }))
}))"""

JS_PRODUCT = """() => {
  const btn = document.getElementById('add-cart');
  return {
    name: document.getElementById('p-name').textContent.trim(),
    category: document.getElementById('p-cat').textContent.trim(),
    price: document.getElementById('p-price').textContent.trim(),
    glaze: document.getElementById('p-glaze').textContent.trim(),
    image: document.getElementById('p-image').src,
    options: [...document.querySelectorAll('.glaze-option')].map((l) => ({
      glaze: l.querySelector('.glaze-name').textContent.trim(),
      price: l.querySelector('.glaze-price').textContent.trim(),
      soldout: l.getAttribute('data-soldout') === 'true',
      selected: l.classList.contains('is-selected')
    })),
    button: { text: btn.textContent.trim(), disabled: btn.disabled }
  };
}"""

JS_CART = """() => ({
  rows: [...document.querySelectorAll('#cart-list .cart-row')].map((r) => ({
    id: r.getAttribute('data-id'),
    glaze: r.getAttribute('data-glaze'),
    name: r.querySelector('.cart-name').textContent.trim(),
    unit: r.querySelector('.cart-unit').textContent.trim(),
    qty: Number(r.querySelector('.qty-input').value),
    sub: r.querySelector('.cart-sub').textContent.trim(),
    image: r.querySelector('img').src
  })),
  total: document.getElementById('cart-total').textContent.trim(),
  filled: getComputedStyle(document.getElementById('cart-filled')).display !== 'none',
  empty: getComputedStyle(document.getElementById('cart-empty')).display !== 'none',
  badge: document.getElementById('cart-count').textContent.trim()
})"""

JS_CHECKOUT = """() => ({
  errors: {
    name: document.getElementById('f-name-err').textContent.trim(),
    phone: document.getElementById('f-phone-err').textContent.trim(),
    address: document.getElementById('f-address-err').textContent.trim()
  },
  invalid: ['f-name', 'f-phone', 'f-address'].map((id) => document.getElementById(id).getAttribute('aria-invalid')),
  confirmed: getComputedStyle(document.getElementById('confirm-panel')).display !== 'none',
  formVisible: getComputedStyle(document.getElementById('form-panel')).display !== 'none',
  checkoutVisible: getComputedStyle(document.getElementById('checkout')).display !== 'none',
  emptyStateVisible: getComputedStyle(document.getElementById('checkout-empty')).display !== 'none',
  orderNo: document.getElementById('order-no').textContent.trim(),
  ship: {
    name: document.getElementById('ship-name').textContent.trim(),
    phone: document.getElementById('ship-phone').textContent.trim(),
    address: document.getElementById('ship-address').textContent.trim()
  },
  items: [...document.querySelectorAll('#confirm-list li')].map((li) => ({
    name: li.querySelector('.summary-name').textContent.trim(),
    qty: li.querySelector('.summary-qty').textContent.trim(),
    amount: li.querySelector('.summary-amount').textContent.trim()
  })),
  total: document.getElementById('confirm-total').textContent.trim(),
  badge: document.getElementById('cart-count').textContent.trim(),
  summaryRows: document.querySelectorAll('#summary-list li').length,
  summaryEmpty: getComputedStyle(document.getElementById('summary-empty')).display !== 'none',
  summaryTotalVisible: getComputedStyle(document.getElementById('summary-total-row')).display !== 'none',
  summaryLink: !!document.querySelector('#summary-empty a[href="index.html"]')
})"""


def set_qty(page, value) -> None:
    page.fill("#qty", str(value))
    page.dispatch_event("#qty", "change")


def add_to_cart(page, qty=None) -> None:
    if qty is not None:
        set_qty(page, qty)
    page.click("#add-cart")


def cart_snapshot(cart: dict) -> tuple:
    return tuple((r["id"], r["glaze"], r["qty"], r["sub"]) for r in cart["rows"]), cart["total"]


# ---------------------------------------------------------------------------
# V1–V3：视觉
# ---------------------------------------------------------------------------

def v1(s: Session, ctx, env: dict):
    brand = env["brand"]
    css = (REF / "assets" / "site.css").read_text(encoding="utf-8")
    # 所有 :root 块都要看：后写的块会覆盖先写的同名变量，只读第一个块发现不了
    variables, duplicated = {}, []
    for block in re.findall(r":root\s*\{(.*?)\}", css, re.S):
        for name, value in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", block):
            if name in variables:
                duplicated.append(name)
            variables[name] = value
    problems = []
    if duplicated:
        problems.append("变量重复定义 " + " ".join(sorted(set(duplicated))))
    var_total = 0
    for label, var in BRAND_VARS.items():
        var_total += 1
        if brand.get(label) is None or variables.get(var) != brand[label]:
            problems.append(f"{var}={variables.get(var)}（应为 {brand.get(label)}）")
    for i, value in enumerate([f"{x.strip()}px" for x in brand.get("间距", "").split("/") if x.strip()], 1):
        var_total += 1
        if variables.get(f"--s-{i}") != value:
            problems.append(f"--s-{i}={variables.get(f'--s-{i}')}（应为 {value}）")
    palette = {v.upper() for v in brand.values() if re.fullmatch(r"#[0-9A-Fa-f]{6}", v)}
    stray_colors = sorted({m.upper() for m in re.findall(r"#[0-9A-Fa-f]{6}\b", css)} - palette)
    if stray_colors:
        problems.append("色板外颜色 " + " ".join(stray_colors))

    ink, soft, accent, accent_hover = (hex_to_rgb(brand[k]) for k in ("墨色（标题、正文）", "淡墨（辅助文字）", "主色", "主色（悬停）"))
    scale = {float(x.strip()) for x in brand.get("间距", "").split("/") if x.strip()}
    auto_margins = auto_margin_selectors(css)
    spacing_checked, off_scale = 0, set()
    points, bad_points, stray_elements, serif_ok = 0, [], [], True
    # 先加一件，让购物车页和结算页以有内容的形态参与取样
    page = s.open(ctx, product_path("W01"))
    add_to_cart(page)
    for name, file in PAGES.items():
        page = s.open(ctx, product_path("W01") if file == "product.html" else file)
        data = page.evaluate(JS_V1_SAMPLES)
        for sample in data["roles"]:
            role = sample["role"]
            for prop, label in ROLE_EXPECT.get(role, []):
                points += 1
                expected = hex_to_rgb(brand[label]) if brand[label].startswith("#") else brand[label]
                if sample[prop] != expected:
                    bad_points.append(f"{name}/{role}.{prop}={sample[prop]}（应为 {expected}）")
            if role == "price":
                points += 1
                if sample["color"] not in (ink, soft):
                    bad_points.append(f"{name}/price.color={sample['color']}")
            if role == "shop-name" and not ("serif" in sample["fontFamily"] and ("SimSun" in sample["fontFamily"] or "Songti" in sample["fontFamily"])):
                serif_ok = False
        points += 1
        if data["bodyBackground"] != hex_to_rgb(brand["页面底色"]):
            bad_points.append(f"{name}/body.background={data['bodyBackground']}")
        for rail in data["rails"]:
            points += 2
            if rail["fontSize"] != brand["正文字号"]:
                bad_points.append(f"{name}/rail.fontSize={rail['fontSize']}")
            if (rail["color"] == accent and rail["borderLeftColor"] == accent) if rail["pressed"] else (rail["color"] == ink and rail["borderLeftColor"] == "rgba(0, 0, 0, 0)"):
                pass
            else:
                bad_points.append(f"{name}/rail.pressed={rail['pressed']} 颜色或竖线不对")
        if data["selectedBorder"]:
            points += 1
            if data["selectedBorder"] != accent:
                bad_points.append(f"{name}/selected.border={data['selectedBorder']}")
        stray_elements.extend(f"{name}/{x}" for x in data["stray"])
        for element in page.evaluate(JS_SPACING, auto_margins):
            for prop, value in element["box"].items():
                if not value.endswith("px"):
                    continue
                px = float(value[:-2])
                if px == 0:
                    continue
                spacing_checked += 1
                if px not in scale:
                    off_scale.add(f"{name} {element['tag']}.{prop}={value}")

    page = s.open(ctx, product_path("W01"))
    page.hover("#add-cart")
    s.settle(page)
    hover_bg = page.evaluate("getComputedStyle(document.getElementById('add-cart')).backgroundColor")
    page = s.open(ctx, product_path("W04"))
    page.click('.glaze-option[data-glaze="鳝鱼黄"]')
    s.settle(page)
    disabled = page.evaluate("(() => { const b = document.getElementById('add-cart'); return { disabled: b.disabled, bg: getComputedStyle(b).backgroundColor }; })()")
    states_ok = hover_bg == accent_hover and disabled["disabled"] and disabled["bg"] == hex_to_rgb(brand["禁用底色"])
    points += 2

    page = s.open(ctx, product_path("W01"))
    rings = {"glaze": None, "button": None}
    for _ in range(40):
        page.keyboard.press("Tab")
        info = page.evaluate(JS_FOCUS)
        if info["glaze"] and rings["glaze"] is None:
            rings["glaze"] = info["glaze"]
        if info["button"]:
            rings["button"] = info["button"]
            break
    focus_ok = all(ring_visible(rings[key]) for key in ("glaze", "button"))
    points += 2

    problems.extend(bad_points)
    problems.extend(f"主色越界 {x}" for x in sorted(set(stray_elements)))
    problems.extend(f"间距越界 {x}" for x in sorted(off_scale))
    if not serif_ok:
        problems.append("店名不是系统衬线")
    if not states_ok:
        problems.append(f"悬停色 {hover_bg} / 禁用态 {disabled}")
    if not focus_ok:
        problems.append(f"焦点环 釉色选项 {rings['glaze']} / 主按钮 {rings['button']}")
    ok = not problems
    measured = (
        f"变量 {var_total - len([p for p in problems if p.startswith('--')])}/{var_total}；"
        f"计算样式 {points - len(bad_points)}/{points}；色板外颜色 {len(stray_colors)}；"
        f"主色越界 {len(set(stray_elements))} 个元素；悬停色与禁用底色{'正确' if states_ok else '错误'}；"
        f"变量重复定义 {len(set(duplicated))} 个；渲染间距 {spacing_checked} 个非零值、越界 {len(off_scale)} 个；"
        f"焦点环：釉色选项与主按钮{'都有' if focus_ok else '缺失'}"
    )
    if problems:
        measured += "；问题：" + "；".join(problems[:3])
    return ok, measured


def v2(s: Session, ctx, env: dict):
    worst, count, bad = None, 0, []
    for name, file in PAGES.items():
        page = s.open(ctx, product_path("W01") if file == "product.html" else file)
        for item in page.evaluate(JS_TEXT_SAMPLES):
            if item["disabled"]:
                continue
            ratio = contrast(parse_rgb(item["color"]), parse_rgb(item["bg"]))
            count += 1
            if worst is None or ratio < worst[0]:
                worst = (ratio, item["text"], name)
            if ratio < MIN_CONTRAST:
                bad.append(f"{name}「{item['text']}」{ratio:.2f}:1")
    ok = count > 0 and not bad
    measured = f"{count} 段文字，最低对比度 {worst[0]:.2f}:1（「{worst[1]}」，{worst[2]}）" if worst else "没有读到文字"
    if bad:
        measured += "；不达标：" + "；".join(bad[:3])
    return ok, measured


V3_GROUPS = {
    "index": [".site-header", ".hero", ".shop > *", ".listing-head > *", ".card", ".card > *", ".rail-item", ".site-footer"],
    "product": [".site-header", ".crumb", ".product > *", ".glaze-option", ".qty-row > *", ".site-footer"],
    "cart": [".site-header", ".page-title", ".cart-row", ".cart-row > *", ".cart-foot > *", "#cart-empty", ".site-footer"],
    "checkout": [".site-header", ".page-title", ".checkout > *", ".summary-list li > *", ".summary-total > *", ".field > *", ".site-footer"],
}

# 跨组比对：页头↔说明条、说明条↔主内容、主内容↔页脚、分类栏↔商品列表、订单摘要↔表单
V3_PAIRS = {
    "index": [[".site-header", ".hero"], [".hero", ".shop"], [".shop", ".site-footer"], [".rail", ".listing"]],
    "product": [[".site-header", ".crumb"], [".crumb", ".product"], [".product", ".site-footer"]],
    "cart": [[".site-header", ".page-title"], [".page-title", "#cart-filled, #cart-empty"], [".cart-list", ".cart-foot"], ["#cart-filled, #cart-empty", ".site-footer"]],
    "checkout": [[".site-header", ".page-title"], [".page-title", ".checkout"], [".checkout", ".site-footer"], ["#summary-panel", "#form-panel, #confirm-panel"]],
}


def v3(s: Session, ctx, env: dict):
    states = []
    page = s.open(ctx, "index.html")
    states.append(("首页", page, "index"))
    page.click('.rail-item[data-category="茶器"]')
    states.append(("首页筛分类", page, "index"))
    page = s.open(ctx, product_path("W04"))
    page.click('.glaze-option[data-glaze="鳝鱼黄"]')
    states.append(("详情页选售罄规格", page, "product"))
    page = s.open(ctx, product_path("W17"))
    add_to_cart(page, MAX_QTY)
    page = s.open(ctx, product_path("W13"))
    add_to_cart(page)
    page = s.open(ctx, "cart.html")
    states.append(("购物车有商品", page, "cart"))
    page = s.open(ctx, "checkout.html")
    page.click("#submit-order")
    states.append(("结算表单报错", page, "checkout"))
    page.fill("#f-name", "王小满")
    page.fill("#f-phone", "13800138000")
    page.fill("#f-address", "浙江省杭州市西湖区留下街道某某路 12 号")
    page.click("#submit-order")
    states.append(("订单确认", page, "checkout"))

    overflow, overlaps, outside, imgs_ok, imgs_total, items, cross = 0.0, [], [], 0, 0, 0, 0
    for name, pg, kind in states:
        s.settle(pg)
        result = pg.evaluate(JS_LAYOUT, {"groups": V3_GROUPS[kind], "pairs": V3_PAIRS[kind]})
        overflow = max(overflow, result["overflow"])
        overlaps.extend(f"{name}：{x}" for x in result["overlaps"])
        outside.extend(f"{name}：{x}" for x in result["outside"])
        imgs_ok += result["imgsOk"]
        imgs_total += result["imgsTotal"]
        items += result["items"]
        cross += result["cross"]
    ok = overflow <= 0.5 and not overlaps and not outside and imgs_ok == imgs_total and imgs_total > 0
    measured = f"{len(states)} 个状态、{items} 个条目：横向溢出最大 {overflow:.0f}px；重叠 {len(overlaps)} 对（含跨组比对 {cross} 对）；越界 {len(outside)} 个；图片 {imgs_ok}/{imgs_total} 已加载"
    if overlaps or outside:
        measured += "；问题：" + "；".join((overlaps + outside)[:3])
    return ok, measured


# ---------------------------------------------------------------------------
# F1–F5：功能
# ---------------------------------------------------------------------------

def f1(s: Session, ctx, env: dict):
    catalog = env["catalog"]
    page = s.open(ctx, "index.html")
    cards = page.evaluate(JS_CARDS)
    rail = page.evaluate("() => [...document.querySelectorAll('.rail-item')].map(b => [...b.children].map(x => x.textContent.trim()).join(' '))")
    problems = []
    if len(cards) != 24 or [c["id"] for c in cards] != list(catalog):
        problems.append("全部")
    if rail != ["全部 24", "茶器 7", "餐器 8", "插花器 5", "香器 4"]:
        problems.append("分类栏文字")
    counts = {}
    for category in ["茶器", "餐器", "插花器", "香器"]:
        page.click(f'.rail-item[data-category="{category}"]')
        got = page.evaluate(JS_CARDS)
        counts[category] = len(got)
        expect = {pid for pid, p in catalog.items() if p["category"] == category}
        if {c["id"] for c in got} != expect or any(c["category"] != category for c in got):
            problems.append(category)
    page.click('.rail-item[data-category="全部"]')
    if len(page.evaluate(JS_CARDS)) != 24:
        problems.append("恢复全部")
    hero = page.evaluate(JS_HERO)
    if not (hero["exists"] and hero["title"] == HERO_TAGLINE and len(hero["sub"]) >= 10 and hero["interactive"] == 0):
        problems.append("说明条")
    ok = not problems
    measured = (
        f"全部 {len(cards)}；茶器 {counts['茶器']}；餐器 {counts['餐器']}；插花器 {counts['插花器']}；香器 {counts['香器']}；"
        f"说明条{'存在' if hero['exists'] else '缺失'}，品牌语「{hero['title']}」，介绍 {len(hero['sub'])} 字，可操作元素 {hero['interactive']}"
    )
    if problems:
        measured += "；问题：" + "、".join(problems)
    return ok, measured


def has_glaze(svg: bytes, colors: dict) -> bool:
    text = svg.decode("utf-8").upper()
    return all(colors[k].upper() in text for k in ("body", "light", "dark"))


def f2(s: Session, ctx, env: dict):
    glazes, catalog = env["glazes"], env["catalog"]
    problems = []
    page = s.open(ctx, product_path("W03"))
    before = page.evaluate(JS_PRODUCT)
    default_bytes = (IMAGES / "W03.svg").read_bytes()
    page.click('.glaze-option[data-glaze="蟹壳青"]')
    after = page.evaluate(JS_PRODUCT)
    after_bytes = decode_image(after["image"])
    if not (before["options"][0]["selected"] and before["glaze"] == "郎红" and before["price"] == money(catalog["W03"]["specs"][0][1])):
        problems.append("默认选中")
    if decode_image(before["image"]) != default_bytes:
        problems.append("默认主图")
    if not (after["options"][1]["selected"] and after["glaze"] == "蟹壳青" and after["price"] == money(catalog["W03"]["specs"][1][1])):
        problems.append("切换后价格或釉色名")
    if after_bytes == default_bytes or not has_glaze(after_bytes, glazes["蟹壳青"]) or glazes["郎红"]["body"].upper() in after_bytes.decode("utf-8").upper():
        problems.append("切换后主图")

    page = s.open(ctx, product_path("W04"))
    live = page.evaluate(JS_PRODUCT)
    page.click('.glaze-option[data-glaze="鳝鱼黄"]')
    sold = page.evaluate(JS_PRODUCT)
    page.click('.glaze-option[data-glaze="炉钧"]')
    back = page.evaluate(JS_PRODUCT)
    if not (live["options"][0]["selected"] and not live["button"]["disabled"] and live["price"] == money(catalog["W04"]["specs"][0][1])):
        problems.append("W04 默认")
    if not (sold["price"] == "已售罄" and sold["button"]["disabled"] and sold["button"]["text"] == "已售罄" and sold["options"][1]["price"] == "已售罄"):
        problems.append("售罄规格")
    if not has_glaze(decode_image(sold["image"]), glazes["鳝鱼黄"]):
        problems.append("售罄规格主图")
    if not (not back["button"]["disabled"] and back["button"]["text"] == "加入购物车" and back["price"] == money(catalog["W04"]["specs"][0][1])):
        problems.append("回到在售规格")
    ok = not problems
    measured = (
        f"W03 {before['price']}→{after['price']}，主图{'已' if after_bytes != default_bytes else '未'}切换；"
        f"W04 鳝鱼黄：价格「{sold['price']}」、按钮 disabled={'是' if sold['button']['disabled'] else '否'}、文字「{sold['button']['text']}」；回到炉钧{'恢复可点' if not back['button']['disabled'] else '仍不可点'}"
    )
    if problems:
        measured += "；问题：" + "、".join(problems)
    return ok, measured


def f3(s: Session, ctx, env: dict):
    unit = money(env["catalog"]["W01"]["specs"][0][1])
    problems = []
    page = s.open(ctx, product_path("W01"))
    add_to_cart(page, 2)
    badge1 = page.inner_text("#cart-count").strip()
    tip = page.evaluate("() => { const t = document.getElementById('tip'); const a = t.querySelector('a'); return { message: t.firstChild ? t.firstChild.textContent : '', link: a ? a.textContent : '', href: a ? a.getAttribute('href') : '' }; }")
    page.click("#tip a")
    page.wait_for_url("**/cart.html")
    cart1 = page.evaluate(JS_CART)
    page.click('.cart-row[data-id="W01"] .step-btn[data-action="inc"]')
    cart2 = page.evaluate(JS_CART)
    page.click('.cart-row[data-id="W01"] .step-btn[data-action="dec"]')
    cart3 = page.evaluate(JS_CART)

    page = s.open(ctx, product_path("W01"))
    page.click('.glaze-option[data-glaze="甜白"]')
    set_qty(page, 25)
    clamped = page.input_value("#qty")
    page.click("#add-cart")
    page = s.open(ctx, "cart.html")
    cart4 = page.evaluate(JS_CART)
    row = '.cart-row[data-id="W01"][data-glaze="影青"] .step-btn[data-action="dec"]'
    page.click(row)
    page.click(row)
    cart5 = page.evaluate(JS_CART)
    zero = '.cart-row[data-id="W01"][data-glaze="甜白"] .qty-input'
    page.fill(zero, "0")
    page.dispatch_event(zero, "change")
    cart5b = page.evaluate(JS_CART)
    page = s.open(ctx, product_path("W02"))
    add_to_cart(page)
    page = s.open(ctx, "cart.html")
    cart5c = page.evaluate(JS_CART)
    page.click('.cart-row .link-btn[data-action="remove"]')
    cart6 = page.evaluate(JS_CART)

    thumbs = [r for cart in (cart1, cart4, cart5c) for r in cart["rows"]]
    thumbs_ok = sum(1 for r in thumbs if has_glaze(decode_image(r["image"]), env["glazes"][r["glaze"]]))
    if thumbs_ok != len(thumbs):
        problems.append("缩略图釉色")
    if badge1 != "2" or tip["message"] != "已加入购物车：三才盖碗 · 影青 × 2" or tip["link"] != "去购物车" or tip["href"] != "cart.html":
        problems.append("角标或提示")
    if not (len(cart1["rows"]) == 1 and cart1["rows"][0]["unit"] == f"单价 {unit}" and cart1["rows"][0]["qty"] == 2 and cart1["rows"][0]["sub"] == "¥336.00" and cart1["total"] == "¥336.00"):
        problems.append("购物车行")
    if not (cart2["rows"][0]["qty"] == 3 and cart2["rows"][0]["sub"] == "¥504.00" and cart2["total"] == "¥504.00" and cart2["badge"] == "3"):
        problems.append("加一")
    if not (cart3["rows"][0]["qty"] == 2 and cart3["rows"][0]["sub"] == "¥336.00"):
        problems.append("减一")
    if clamped != str(MAX_QTY) or not (len(cart4["rows"]) == 2 and cart4["rows"][1]["qty"] == MAX_QTY and cart4["rows"][1]["sub"] == "¥3,360.00" and cart4["total"] == "¥3,696.00" and cart4["badge"] == "22"):
        problems.append("数量上限")
    if not (len(cart5["rows"]) == 1 and cart5["rows"][0]["glaze"] == "甜白"):
        problems.append("减到 0")
    if not (len(cart5b["rows"]) == 0 and cart5b["empty"] and not cart5b["filled"] and cart5b["badge"] == "0"):
        problems.append("填 0 删行")
    if not (len(cart5c["rows"]) == 1 and cart5c["rows"][0]["id"] == "W02"):
        problems.append("重新加购")
    if not (len(cart6["rows"]) == 0 and cart6["empty"] and not cart6["filled"] and cart6["badge"] == "0"):
        problems.append("删除或空状态")
    ok = not problems
    measured = (
        f"角标 {badge1}→{cart2['badge']}→{cart4['badge']}→{cart6['badge']}；提示「{tip['message']}」+ 链接「{tip['link']}」；"
        f"+1 后小计 {cart2['rows'][0]['sub']}；填 25 按 {clamped} 计入；缩略图与釉色一致 {thumbs_ok}/{len(thumbs)} 行；"
        f"减到 0、填 0、删除后分别剩 {len(cart5['rows'])}、{len(cart5b['rows'])}、{len(cart6['rows'])} 行"
    )
    if problems:
        measured += "；问题：" + "、".join(problems)
    return ok, measured


def f4(s: Session, ctx, env: dict):
    page = s.open(ctx, product_path("W02"))
    add_to_cart(page)
    page = s.open(ctx, product_path("W16"))
    add_to_cart(page, 3)
    page = s.open(ctx, "cart.html")
    first = cart_snapshot(page.evaluate(JS_CART))
    page.reload(wait_until="load")
    reloaded = cart_snapshot(page.evaluate(JS_CART))
    page.close()
    page = s.open(ctx, "cart.html")
    reopened = cart_snapshot(page.evaluate(JS_CART))
    catalog = env["catalog"]
    expect = (
        (("W02", "霁蓝", 1, money(catalog["W02"]["specs"][0][1])), ("W16", "霁蓝", 3, money(catalog["W16"]["specs"][0][1] * 3))),
        money(catalog["W02"]["specs"][0][1] + catalog["W16"]["specs"][0][1] * 3),
    )
    ok = first == expect and reloaded == first and reopened == first
    pieces = sum(r[2] for r in first[0])
    measured = f"刷新前后与关页重开三次读数：{len(first[0])} 行 / {pieces} 件 / {first[1]}，{'完全一致' if first == reloaded == reopened else '不一致'}；应为 {expect[1]}"
    return ok, measured


def f5(s: Session, ctx, env: dict):
    problems = []
    page = s.open(ctx, product_path("W06"))
    add_to_cart(page, 2)
    page = s.open(ctx, "checkout.html")

    def submit():
        page.click("#submit-order")
        return page.evaluate(JS_CHECKOUT)

    def error_count(state):
        return sum(1 for v in state["errors"].values() if v)

    empty = submit()
    page.fill("#f-name", "王")
    page.fill("#f-phone", "1280013800")
    page.fill("#f-address", "杭州市")
    bad = submit()
    page.fill("#f-name", " 王小满 ")
    name_ok = submit()
    page.fill("#f-name", "一二三四五六七八九十甲乙丙丁戊己庚辛")
    name_long = submit()
    page.fill("#f-name", "王小满")
    page.fill("#f-phone", "1380013800a")
    phone_bad = submit()
    page.fill("#f-phone", "10000000000")
    phone_zero = submit()
    page.fill("#f-phone", "12345678901")
    phone_two = submit()
    page.fill("#f-phone", "13800138000")
    page.fill("#f-address", "浙江省杭州市西湖区留下街道某某路 12 号")
    done = submit()

    if not (error_count(empty) == 3 and not empty["confirmed"] and empty["invalid"] == ["true", "true", "true"]):
        problems.append("空表单")
    if not (error_count(bad) == 3 and not bad["confirmed"]):
        problems.append("三项不合规")
    if not (not name_ok["errors"]["name"] and name_ok["errors"]["phone"] and name_ok["errors"]["address"] and not name_ok["confirmed"]):
        problems.append("姓名去空格后合规")
    if not (name_long["errors"]["name"] and not name_long["confirmed"]):
        problems.append("姓名 17 字")
    if not (phone_bad["errors"]["phone"] and not phone_bad["confirmed"]):
        problems.append("手机号含字母")
    if not (phone_zero["errors"]["phone"] and not phone_zero["confirmed"] and phone_two["errors"]["phone"] and not phone_two["confirmed"]):
        problems.append("手机号第二位为 0 或 2")
    if not (
        done["confirmed"]
        and not done["formVisible"]
        and done["orderNo"] == "YP-000001"
        and done["ship"] == {"name": "王小满", "phone": "13800138000", "address": "浙江省杭州市西湖区留下街道某某路 12 号"}
        and done["items"] == [{"name": "茶则 · 孔雀绿", "qty": "× 2", "amount": "¥92.00"}]
        and done["total"] == "¥92.00"
        and done["badge"] == "0"
        and done["summaryRows"] == 0
        and done["summaryEmpty"]
        and not done["summaryTotalVisible"]
        and done["summaryLink"]
    ):
        problems.append("订单确认")

    page = s.open(ctx, product_path("W06"))
    add_to_cart(page)
    page = s.open(ctx, "checkout.html")
    page.fill("#f-name", "王小满")
    page.fill("#f-phone", "13800138000")
    page.fill("#f-address", "浙江省杭州市西湖区留下街道某某路 12 号")
    again = submit()
    if not (again["confirmed"] and again["orderNo"] == "YP-000002"):
        problems.append("订单号递增")
    page = s.open(ctx, "checkout.html")
    blank = page.evaluate(JS_CHECKOUT)
    if not (not blank["checkoutVisible"] and blank["emptyStateVisible"] and not blank["summaryTotalVisible"]):
        problems.append("空购物车的结算页")
    ok = not problems
    measured = (
        f"空表单与不合规输入被拦截（错误提示 {error_count(empty)}、{error_count(bad)} 项）；"
        f"订单号 {done['orderNo']}、{again['orderNo']}；收货人 {done['ship']['name']}；明细 {' / '.join(i['name'] + ' ' + i['qty'] + ' ' + i['amount'] for i in done['items'])}；"
        f"合计 {done['total']}；提交后角标 {done['badge']}；左栏摘要{'空态且无合计行' if done['summaryEmpty'] and not done['summaryTotalVisible'] else '仍显示合计'}；"
        f"空购物车时结算页{'只显示空状态' if not blank['checkoutVisible'] and blank['emptyStateVisible'] else '仍显示两栏'}"
    )
    if problems:
        measured += "；问题：" + "、".join(problems)
    return ok, measured


# ---------------------------------------------------------------------------
# Q1–Q3：定量
# ---------------------------------------------------------------------------

def q1(s: Session, ctx, env: dict):
    catalog = env["catalog"]
    plan = [("W17", "郎红", 3), ("W13", "胭脂水", MAX_QTY), ("W06", "孔雀绿", 2)]
    for pid, glaze, qty in plan:
        page = s.open(ctx, product_path(pid, glaze))
        add_to_cart(page, qty)
    page = s.open(ctx, "cart.html")
    cart = page.evaluate(JS_CART)
    prices = {pid: dict(catalog[pid]["specs"])[glaze] for pid, glaze, _q in plan}
    expect_rows = [(pid, glaze, qty, money(prices[pid] * qty)) for pid, glaze, qty in plan]
    expect_total = sum(prices[pid] * qty for pid, _g, qty in plan)
    rows_ok = all(
        (r["id"], r["glaze"], r["qty"], r["sub"]) == e and r["unit"] == f"单价 {money(prices[e[0]])}"
        for r, e in zip(cart["rows"], expect_rows)
    ) and len(cart["rows"]) == len(expect_rows)
    ok = rows_ok and cart["total"] == money(expect_total)
    measured = (
        f"{len(cart['rows'])} 行小计 {' / '.join(r['sub'] for r in cart['rows'])}；合计 {cart['total']}"
        f"（Σ 单价×数量 = {expect_total} 分 = {money(expect_total)}）"
    )
    return ok, measured


def q2(s: Session, ctx, env: dict):
    catalog = env["catalog"]
    page = s.open(ctx, "index.html")
    cards = page.evaluate(JS_CARDS)
    problems = []
    images_ok = 0
    if len(cards) != 24:
        problems.append("首页件数")
    for card in cards:
        product = catalog.get(card["id"])
        file_bytes = (IMAGES / f"{card['id']}.svg").read_bytes()
        if not product or card["name"] != product["name"] or card["category"] != product["category"] or card["price"] != price_label(product["specs"]):
            problems.append(f"首页 {card['id']}")
            continue
        if [(g["glaze"], g["soldout"], g["tag"]) for g in card["glazes"]] != [(g, c == 0, "售罄" if c == 0 else "") for g, c in product["specs"]]:
            problems.append(f"首页 {card['id']} 釉色行")
        if decode_image(card["image"]) == file_bytes:
            images_ok += 1
        else:
            problems.append(f"首页 {card['id']} 主图")

    rows_ok, rows_total = 0, 0
    for pid, product in catalog.items():
        page = s.open(ctx, product_path(pid))
        state = page.evaluate(JS_PRODUCT)
        rows_total += len(product["specs"])
        for i, (glaze, cents) in enumerate(product["specs"]):
            option = state["options"][i] if i < len(state["options"]) else {}
            if option.get("glaze") == glaze and option.get("price") == (money(cents) if cents else "已售罄") and option.get("soldout") == (cents == 0):
                rows_ok += 1
            else:
                problems.append(f"{pid} {glaze}")
        default = next(i for i, (_g, c) in enumerate(product["specs"]) if c > 0)
        spec = product["specs"][default]
        if not (state["options"][default]["selected"] and state["glaze"] == spec[0] and state["price"] == money(spec[1])):
            problems.append(f"{pid} 默认规格")
        if decode_image(state["image"]) == (IMAGES / f"{pid}.svg").read_bytes():
            images_ok += 1
        else:
            problems.append(f"{pid} 主图")
    ok = not problems and rows_ok == 48 and images_ok == 48
    measured = f"首页 {len(cards)}/24 件；规格行 {rows_ok}/{rows_total} 与 catalog.csv 一致；主图 {images_ok}/48 处（首页 24 + 详情页 24）逐字节一致"
    if problems:
        measured += "；问题：" + "、".join(problems[:3])
    return ok, measured


def q3(s: Session, ctx, env: dict):
    opened = 0
    for name, file in PAGES.items():
        page = s.open(ctx, file)
        if page.title() == f"{name} · {TITLE_TAIL}" and page.inner_text("main").strip():
            opened += 1
        page.close()
    sources = [REF / file for file in PAGES.values()] + [REF / "assets" / f for f in ("site.css", "catalog.js", "cart.js")]
    # 无头浏览器不一定去请求 favicon，所以 favicon 用 data URI 这件事直接看源码；其余外链既看源码也看实际请求
    icons = sum(1 for file in PAGES.values() if re.search(r'<link rel="icon" href="data:', (REF / file).read_text(encoding="utf-8")))
    urls = []
    for path in sources:
        for url in re.findall(r"https?://[^\s\"'<>)\\]+", path.read_text(encoding="utf-8")):
            if url != "http://www.w3.org/2000/svg":
                urls.append(f"{path.name}:{url[:60]}")
    ok = opened == 4 and icons == 4 and not s.console_errors and not s.external and not s.failed and not s.bad_status and not urls
    measured = (
        f"四页 {opened}/4 打开；本次共打开 {s.pages} 个页面：控制台 error {len(s.console_errors)}、"
        f"外部请求 {len(s.external)}、失败请求 {len(s.failed) + len(s.bad_status)}；源码外链 {len(urls)} 处；favicon {icons}/4 为 data URI"
    )
    if not ok:
        detail = (s.console_errors + s.external + s.failed + s.bad_status + urls)[:3]
        if detail:
            measured += "；问题：" + "；".join(detail)
    return ok, measured


PAGE_ASSERTIONS = [
    ("V1", v1), ("V2", v2), ("V3", v3),
    ("F1", f1), ("F2", f2), ("F3", f3), ("F4", f4), ("F5", f5),
    ("Q1", q1), ("Q2", q2), ("Q3", q3),
]


def run_page_assertions(session: Session, report: Report, env: dict) -> None:
    for code, fn in PAGE_ASSERTIONS:
        ctx = session.new_context()
        try:
            ok, measured = fn(session, ctx, env)
        except Exception as exc:  # 页面断言中途出错按 FAIL 记，后面的断言照常跑
            ok, measured = False, f"异常：{type(exc).__name__}: {exc}"
        finally:
            ctx.close()
        report.add(ok, code, env["names"].get(code, code), measured, session.mode)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    report = Report()
    env = load_env()
    for code, fn in FILE_ASSERTIONS:
        try:
            ok, measured = fn(env)
        except Exception as exc:
            ok, measured = False, f"异常：{type(exc).__name__}: {exc}"
        report.add(ok, code, env["names"].get(code, code), measured)

    server = start_server(REF)
    try:
        with sync_playwright() as pw:
            for mode, base in (("file://", REF.as_uri() + "/"), ("http://", f"http://127.0.0.1:{server.server_address[1]}/")):
                session = Session(pw, mode, base)
                try:
                    run_page_assertions(session, report, env)
                finally:
                    session.browser.close()
    finally:
        server.shutdown()
        server.server_close()

    print(f"合计 {report.total} 条断言：PASS {report.total - report.failed}，FAIL {report.failed}")
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
