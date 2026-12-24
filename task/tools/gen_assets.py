#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 8287 的输入素材：02-inputs/catalog.csv、24 张主图、两张参考图和 03-reference/assets/catalog.js。

数据流分两步：
1. 作者表 PRODUCTS 只用来写出 catalog.csv；
2. 脚本用 csv 模块把 catalog.csv 读回来，按读到的行生成 24 张主图和 assets/catalog.js。
器型和釉色表不在 CSV 的字段里，由本文件按 product_id 提供。

全部生成物只由本文件里的固定参数决定（随机种子 SEED），多次运行的结果相同。
主图画的是每件商品的默认釉色（第一个在售规格）；catalog.js 里存的是带占位符的
器型模板和釉色表，页面按选中釉色替换占位符得到同款主图。

用法（在 task/ 目录下）：
    python tools/gen_assets.py           # 重新生成并写盘
    python tools/gen_assets.py --check   # 只在内存里生成，与仓库现有文件逐字节比对
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INPUTS = ROOT / "02-inputs"
IMAGES = INPUTS / "images"
REF_ASSETS = ROOT / "03-reference" / "assets"

SEED = 20261224

# (product_id, name, category, shape, [(glaze, price_cents), ...])；price_cents 为 0 表示售罄
PRODUCTS = [
    ("W01", "三才盖碗", "茶器", "盖碗", [("影青", 16800), ("甜白", 16800)]),
    ("W02", "公道杯", "茶器", "公道杯", [("霁蓝", 8900), ("影青", 8900)]),
    ("W03", "侧把壶", "茶器", "侧把壶", [("郎红", 24800), ("蟹壳青", 23800)]),
    ("W04", "提梁壶", "茶器", "提梁壶", [("炉钧", 32800), ("鳝鱼黄", 0)]),
    ("W05", "闻香杯", "茶器", "闻香杯", [("甜白", 5800), ("胭脂水", 6200)]),
    ("W06", "茶则", "茶器", "茶则", [("孔雀绿", 4600), ("蟹壳青", 4600)]),
    ("W07", "储茶罐", "茶器", "储茶罐", [("鳝鱼黄", 13800), ("霁蓝", 13800)]),
    ("W08", "饭钵", "餐器", "饭钵", [("甜白", 7200), ("蟹壳青", 7200)]),
    ("W09", "汤钵", "餐器", "汤钵", [("郎红", 11800), ("影青", 0)]),
    ("W10", "浅口盘", "餐器", "浅口盘", [("影青", 8800), ("孔雀绿", 8800)]),
    ("W11", "深腹盘", "餐器", "深腹盘", [("霁蓝", 12400), ("炉钧", 13200)]),
    ("W12", "长方盘", "餐器", "长方盘", [("蟹壳青", 15800), ("甜白", 15800)]),
    ("W13", "调味碟", "餐器", "调味碟", [("胭脂水", 2800), ("郎红", 0)]),
    ("W14", "筷笼", "餐器", "筷笼", [("鳝鱼黄", 6400), ("影青", 6400)]),
    ("W15", "勺托", "餐器", "勺托", [("豇豆红", 3200), ("甜白", 3200)]),
    ("W16", "胆瓶", "插花器", "胆瓶", [("霁蓝", 29800), ("影青", 29800)]),
    ("W17", "梅瓶", "插花器", "梅瓶", [("郎红", 38800), ("豇豆红", 36500)]),
    ("W18", "蒜头瓶", "插花器", "蒜头瓶", [("孔雀绿", 34200), ("炉钧", 0)]),
    ("W19", "纸槌瓶", "插花器", "纸槌瓶", [("甜白", 22600), ("鳝鱼黄", 22600)]),
    ("W20", "水盘", "插花器", "水盘", [("蟹壳青", 18800), ("霁蓝", 0)]),
    ("W21", "三足香炉", "香器", "三足香炉", [("炉钧", 26800), ("蟹壳青", 26800)]),
    ("W22", "卧香炉", "香器", "卧香炉", [("鳝鱼黄", 14800), ("郎红", 15200)]),
    ("W23", "香插", "香器", "香插", [("豇豆红", 4200), ("影青", 4200)]),
    ("W24", "烛台", "香器", "烛台", [("孔雀绿", 9800), ("甜白", 9800)]),
]

# 器型不在 CSV 的字段里：按 product_id 取
SHAPE_BY_ID = {pid: shape for pid, _name, _category, shape, _specs in PRODUCTS}

# 釉色 -> (本体, 亮部, 暗部)
GLAZES = {
    "影青": ("#C9DAD6", "#EAF2EF", "#9DB7B3"),
    "甜白": ("#EEEAE2", "#FBFAF6", "#CFC8BC"),
    "霁蓝": ("#2F4E8C", "#5B7BB8", "#1E3566"),
    "郎红": ("#9E2B25", "#C8534A", "#6E1A17"),
    "豇豆红": ("#D99A94", "#EFC4BE", "#B5726C"),
    "炉钧": ("#6A5A8E", "#9A8DBB", "#463A66"),
    "孔雀绿": ("#2E8C7E", "#5FB8AA", "#1D6459"),
    "鳝鱼黄": ("#9A7B2E", "#C2A655", "#6F571C"),
    "蟹壳青": ("#7C8A80", "#A6B2A9", "#56635A"),
    "胭脂水": ("#C75B8A", "#E392B3", "#963D64"),
}

# ---------------------------------------------------------------------------
# 主图：400×300，光从右上方来，器物落在 y=232 的台面线上，投影落向左下
# ---------------------------------------------------------------------------
CX, BY = 200, 232
BG = "#E9E3D7"        # 商品图底色
TABLE = "#E2DBCD"     # 台面
TABLE_EDGE = "#CFC8BA"
INK = "#23201B"
SOFT = "#5C564C"
ACCENT = "#9A4A2C"
PANEL = "#FBF9F4"
LINE = "#E2DBCD"
SUB = "#B8B0A0"        # 线香、筷子、烟这类中性配件

ATTR_ALIAS = {
    "stroke_width": "stroke-width",
    "stroke_linecap": "stroke-linecap",
    "stroke_linejoin": "stroke-linejoin",
}


def n(v: float) -> str:
    """坐标一律保留一位小数，去掉多余的 .0。"""
    s = f"{v:.1f}"
    if s.endswith(".0"):
        s = s[:-2]
    return "0" if s == "-0" else s


def el(tag: str, **attrs) -> str:
    parts = []
    for k, v in attrs.items():
        parts.append(f'{ATTR_ALIAS.get(k, k)}="{v}"')
    return f"<{tag} " + " ".join(parts) + "/>"


def catmull(points, steps: int = 6):
    """过控制点的 Catmull-Rom 采样；相邻重复的控制点形成硬折角。"""
    pts = [points[0]] + list(points) + [points[-1]]
    out = []
    for i in range(1, len(pts) - 2):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
        for s in range(steps):
            t = s / steps
            t2, t3 = t * t, t * t * t
            r = 0.5 * (
                2 * p1[0]
                + (-p0[0] + p2[0]) * t
                + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3
            )
            h = 0.5 * (
                2 * p1[1]
                + (-p0[1] + p2[1]) * t
                + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3
            )
            out.append((max(0.0, r), max(0.0, h)))
    out.append((max(0.0, points[-1][0]), max(0.0, points[-1][1])))
    return out


def revolve(profile, cx: int = CX, by: int = BY) -> str:
    """旋转体轮廓：profile 为自下而上的 (半径, 高度)，左右对称成闭合路径。"""
    pts = catmull(profile)
    right = [(cx + r, by - h) for r, h in pts]
    left = [(cx - r, by - h) for r, h in reversed(pts)]
    return "M" + " L".join(f"{n(x)},{n(y)}" for x, y in left + right) + " Z"


def glint(profile, cx: int = CX, by: int = BY) -> str:
    """受光面的一道釉光：沿轮廓右侧 50%–68% 半径处的一条窄带。"""
    pts = catmull(profile)
    hs = [h for _, h in pts]
    lo, hi = min(hs), max(hs)
    span = hi - lo
    sel = [(r, h) for r, h in pts if lo + span * 0.2 <= h <= lo + span * 0.82]
    if len(sel) < 2:
        return ""
    outer = [(cx + r * 0.68, by - h) for r, h in sel]
    inner = [(cx + r * 0.5, by - h) for r, h in reversed(sel)]
    d = "M" + " L".join(f"{n(x)},{n(y)}" for x, y in outer + inner) + " Z"
    return el("path", d=d, fill="@@LIGHT@@", stroke="@@LIGHT@@", stroke_width=4, stroke_linejoin="round", opacity=".5")


def body(profile, rng, specks: int = 5, shine: bool = True):
    """器身：渐变填充 + 釉光 + 几粒铁斑（位置由种子决定）。"""
    parts = [el("path", d=revolve(profile), fill="url(#g)")]
    if shine:
        parts.append(glint(profile))
    if specks:
        pts = catmull(profile)
        hs = [h for _, h in pts]
        lo, hi = min(hs), max(hs)
        for _ in range(specks):
            h = lo + (hi - lo) * (0.18 + 0.66 * rng.random())
            r = min(pts, key=lambda p: abs(p[1] - h))[0]
            x = CX + r * (-0.78 + 1.56 * rng.random())
            rx = 1.2 + 1.2 * rng.random()
            ry = rx * (0.6 + 0.3 * rng.random())
            parts.append(el("ellipse", cx=n(x), cy=n(BY - h), rx=n(rx), ry=n(ry), fill="@@DARK@@", opacity=".3"))
    return parts


def mouth(r, h, k: float = 0.2, inset: float = 3, cx: int = CX, by: int = BY):
    """口沿：外圈亮部是唇边，内圈是器内（光从右上来，内壁左亮右暗）。"""
    y = by - h
    out = [el("ellipse", cx=n(cx), cy=n(y), rx=n(r), ry=n(r * k), fill="@@LIGHT@@")]
    if inset:
        out.append(
            el(
                "ellipse",
                cx=n(cx),
                cy=n(y + r * k * 0.1),
                rx=n(r - inset),
                ry=n((r - inset) * k * 0.88),
                fill="url(#m)",
            )
        )
    return out


def lid(r, h, dome, cx: int = CX, by: int = BY):
    """盖：穹顶 + 前缘弧线 + 盖钮。"""
    y = by - h
    d = (
        f"M{n(cx - r)},{n(y)} Q{n(cx)},{n(y - 2 * dome)} {n(cx + r)},{n(y)} "
        f"A{n(r)},{n(r * 0.18)} 0 0 1 {n(cx - r)},{n(y)} Z"
    )
    return [
        el("path", d=d, fill="url(#g)"),
        el("path", d=revolve([(0, 0), (10, 0), (12, 4), (8, 9), (0, 10)], cx=cx, by=y - dome + 2), fill="url(#g)"),
    ]


def stroke(d, width, color="@@BODY@@", opacity=None):
    attrs = dict(d=d, fill="none", stroke=color, stroke_width=width, stroke_linecap="round", stroke_linejoin="round")
    if opacity:
        attrs["opacity"] = opacity
    return el("path", **attrs)


def spout(cx: int, by: int, far: int = 0, up: int = 0) -> str:
    """壶嘴：在器身左侧，先画，根部被器身盖住。"""
    return (
        f"M{n(cx - 70)},{n(by - 38)} C{n(cx - 96)},{n(by - 40)} {n(cx - 100)},{n(by - 68)} {n(cx - 118 - far)},{n(by - 84 - up)} "
        f"L{n(cx - 110 - far)},{n(by - 90 - up)} C{n(cx - 92)},{n(by - 78)} {n(cx - 86)},{n(by - 62)} {n(cx - 72)},{n(by - 60)} Z"
    )


# ---- 24 个器型：每个返回 (投影半径, 图元列表) ----

def shape_gaiwan(rng):
    parts = [el("path", d=revolve([(0, 0), (34, 0), (56, 3), (70, 9), (74, 13), (72, 15), (0, 15)]), fill="url(#g)")]
    parts += mouth(74, 15, k=0.16, inset=10)
    parts += body([(0, 13), (26, 13), (28, 18), (36, 26), (54, 44), (64, 66), (68, 84), (76, 98)], rng)
    parts += mouth(76, 98, k=0.17, inset=4)
    parts += lid(70, 97, 22)
    return 76, parts


def shape_gongdaobei(rng):
    parts = [stroke(f"M{n(CX + 36)},{n(BY - 84)} C{n(CX + 72)},{n(BY - 86)} {n(CX + 72)},{n(BY - 30)} {n(CX + 34)},{n(BY - 28)}", 7)]
    parts += body([(0, 0), (28, 0), (32, 5), (36, 28), (38, 58), (36, 84), (40, 100)], rng)
    parts += mouth(40, 100, k=0.2, inset=3)
    parts.append(el("path", d=f"M{n(CX - 37)},{n(BY - 97)} L{n(CX - 58)},{n(BY - 108)} L{n(CX - 39)},{n(BY - 84)} Z", fill="@@BODY@@"))
    return 42, parts


def shape_cebacha(rng):
    parts = [stroke(f"M{n(CX + 70)},{n(BY - 52)} L{n(CX + 124)},{n(BY - 78)}", 9)]
    parts += body([(0, 0), (36, 0), (58, 10), (74, 36), (76, 62), (62, 84), (40, 94), (0, 94)], rng)
    parts += lid(40, 93, 13)
    parts.append(el("path", d=spout(CX, BY), fill="@@BODY@@"))
    return 78, parts


def shape_tilianghu(rng):
    parts = [stroke(f"M{n(CX - 68)},{n(BY - 72)} C{n(CX - 74)},{n(BY - 176)} {n(CX + 74)},{n(BY - 176)} {n(CX + 68)},{n(BY - 72)}", 8)]
    parts += body([(0, 0), (38, 0), (62, 12), (80, 40), (80, 66), (64, 88), (42, 96), (0, 96)], rng)
    parts += lid(42, 95, 12)
    parts.append(el("path", d=spout(CX, BY, far=-4, up=-6), fill="@@BODY@@"))
    return 82, parts


def shape_wenxiangbei(rng):
    parts = body([(0, 0), (15, 0), (17, 4), (20, 36), (24, 76), (30, 112), (33, 122)], rng, specks=3)
    parts += mouth(33, 122, k=0.22, inset=2.5)
    return 34, parts


def shape_chaze(rng):
    # 茶则：一端是扁把手，一端是半筒形的勺身
    parts = [
        el("path", d="M92,209 L166,205 L168,217 L96,220 Q90,214 92,209 Z", fill="url(#g)"),
        el("path", d="M160,206 C190,196 280,194 304,204 C290,216 190,220 160,214 Z", fill="url(#m)"),
        el("path", d="M160,214 C190,220 290,216 304,204 L300,216 C286,236 190,240 162,226 Z", fill="url(#g)"),
    ]
    return 110, parts


def shape_chuguan(rng):
    parts = body([(0, 0), (42, 0), (52, 6), (60, 36), (60, 80), (52, 100), (40, 106), (0, 106)], rng)
    parts += lid(44, 105, 7)
    return 62, parts


def shape_fanbo(rng):
    parts = body([(0, 0), (22, 0), (24, 6), (36, 20), (56, 42), (68, 62), (72, 72)], rng)
    parts += mouth(72, 72, k=0.2, inset=3.5)
    return 74, parts


def shape_tangbo(rng):
    parts = [
        stroke(f"M{n(CX - 80)},{n(BY - 74)} q-16,3 -13,13 q3,9 17,7", 6),
        stroke(f"M{n(CX + 80)},{n(BY - 74)} q16,3 13,13 q-3,9 -17,7", 6),
    ]
    parts += body([(0, 0), (30, 0), (34, 7), (52, 28), (70, 54), (80, 76), (84, 86)], rng)
    parts += mouth(84, 86, k=0.19, inset=4)
    return 86, parts


def shape_qiankoupan(rng):
    parts = body([(0, 0), (62, 0), (92, 5), (112, 13), (118, 18)], rng, specks=0, shine=False)
    parts += mouth(118, 18, k=0.2, inset=10)
    return 120, parts


def shape_shenfupan(rng):
    parts = body([(0, 0), (48, 0), (60, 5), (82, 22), (100, 40), (106, 46)], rng, specks=0, shine=False)
    parts += mouth(106, 46, k=0.19, inset=9)
    return 108, parts


def shape_changfangpan(rng):
    parts = [
        el("path", d="M92,212 V226 Q92,236 102,236 H298 Q308,236 308,226 V212 Z", fill="url(#g)"),
        el("rect", x=92, y=196, width=216, height=30, rx=12, fill="@@LIGHT@@"),
        el("rect", x=103, y=202, width=194, height=18, rx=8, fill="url(#m)"),
    ]
    return 112, parts


def shape_tiaoweidie(rng):
    parts = body([(0, 0), (32, 0), (52, 6), (68, 15), (74, 21)], rng, specks=0, shine=False)
    parts += mouth(74, 21, k=0.22, inset=8)
    return 76, parts


def shape_kuailong(rng):
    parts = body([(0, 0), (26, 0), (30, 5), (32, 40), (34, 80), (38, 104)], rng)
    parts += mouth(38, 104, k=0.2, inset=3)
    for x0, x1, h in ((-10, -24, 150), (0, 3, 158), (10, 26, 148)):
        parts.append(stroke(f"M{n(CX + x0)},{n(BY - 103)} L{n(CX + x1)},{n(BY - h)}", 3, SUB))
    return 40, parts


def shape_shaotuo(rng):
    parts = [
        el("path", d="M118,222 C138,202 240,198 286,214 C262,234 160,238 118,222 Z", fill="url(#g)"),
        el("path", d="M132,220 C150,207 236,204 272,215 C250,229 164,232 132,220 Z", fill="url(#m)"),
        stroke("M196,214 L262,198", 6),
        el("ellipse", cx=176, cy=216, rx=20, ry=9, fill="@@LIGHT@@"),
    ]
    return 90, parts


def shape_danping(rng):
    parts = body([(0, 0), (28, 0), (38, 6), (50, 26), (54, 50), (46, 74), (26, 96), (15, 116), (12, 146), (13, 168), (17, 178)], rng)
    parts += mouth(17, 178, k=0.22, inset=2)
    return 56, parts


def shape_meiping(rng):
    parts = body([(0, 0), (24, 0), (28, 6), (36, 40), (54, 88), (64, 124), (60, 148), (42, 162), (20, 168), (16, 178)], rng)
    parts += mouth(16, 178, k=0.25, inset=2)
    return 66, parts


def shape_suantouping(rng):
    parts = body([(0, 0), (28, 0), (38, 6), (48, 28), (48, 52), (36, 74), (18, 90), (13, 108), (18, 122), (22, 132), (16, 142), (9, 146)], rng)
    parts += mouth(9, 146, k=0.3, inset=1.5)
    return 50, parts


def shape_zhichuiping(rng):
    parts = body([(0, 0), (40, 0), (46, 6), (46, 104), (40, 112), (30, 116), (30, 124), (52, 130), (54, 142), (40, 148), (18, 150), (16, 154)], rng)
    parts += mouth(16, 154, k=0.25, inset=2)
    return 56, parts


def shape_shuipan(rng):
    parts = body([(0, 0), (44, 0), (54, 7), (70, 32), (80, 56), (86, 62), (88, 68), (82, 72)], rng, specks=4)
    parts += mouth(82, 72, k=0.19, inset=6)
    return 90, parts


def shape_sanzuxianglu(rng):
    leg = "M{x0},{y0} L{x1},{y1} Q{x2},{y2} {x3},{y3} L{x4},{y4} Z"
    legs = [
        el("path", d=leg.format(x0=n(CX - 8), y0=n(BY - 22), x1=n(CX - 6), y1=n(BY - 5), x2=n(CX), y2=n(BY - 1), x3=n(CX + 6), y3=n(BY - 5), x4=n(CX + 8), y4=n(BY - 22)), fill="@@DARK@@"),
        el("path", d=leg.format(x0=n(CX - 44), y0=n(BY - 22), x1=n(CX - 50), y1=n(BY - 3), x2=n(CX - 44), y2=n(BY + 2), x3=n(CX - 38), y3=n(BY - 3), x4=n(CX - 28), y4=n(BY - 22)), fill="@@BODY@@"),
        el("path", d=leg.format(x0=n(CX + 44), y0=n(BY - 22), x1=n(CX + 50), y1=n(BY - 3), x2=n(CX + 44), y2=n(BY + 2), x3=n(CX + 38), y3=n(BY - 3), x4=n(CX + 28), y4=n(BY - 22)), fill="@@BODY@@"),
    ]
    parts = [
        stroke(f"M{n(CX - 54)},{n(BY - 72)} v-18 h14 v18", 5),
        stroke(f"M{n(CX + 54)},{n(BY - 72)} v-18 h-14 v18", 5),
    ]
    parts += legs
    parts += body([(0, 14), (34, 14), (56, 20), (72, 38), (74, 58), (62, 74), (0, 74)], rng)
    parts += mouth(62, 74, k=0.18, inset=5)
    return 76, parts


def shape_woxianglu(rng):
    parts = [
        el("rect", x=124, y=224, width=16, height=8, rx=2, fill="@@DARK@@"),
        el("rect", x=260, y=224, width=16, height=8, rx=2, fill="@@DARK@@"),
        el("rect", x=108, y=198, width=184, height=28, rx=7, fill="url(#g)"),
        stroke("M120,198 H280", 1.5, "@@DARK@@"),
        stroke("M126,194 H252", 2, SUB),
        stroke("M254,192 c6,-10 -6,-16 2,-28", 1.5, SUB, opacity=".8"),
    ]
    return 96, parts


def shape_xiangcha(rng):
    parts = body([(0, 0), (28, 0), (40, 6), (44, 16), (37, 25), (0, 25)], rng, specks=0, shine=False)
    parts += mouth(37, 25, k=0.25, inset=7)
    parts.append(stroke(f"M{n(CX)},{n(BY - 24)} L{n(CX + 18)},{n(BY - 116)}", 2.5, SUB))
    parts.append(stroke(f"M{n(CX + 18)},{n(BY - 118)} c5,-10 -7,-16 1,-28", 1.5, SUB, opacity=".8"))
    return 46, parts


def shape_zhutai(rng):
    parts = body([(0, 0), (34, 0), (36, 5), (22, 12), (12, 22), (10, 56), (16, 66), (30, 72), (32, 78), (0, 78)], rng, specks=0)
    parts += [
        el("rect", x=CX - 9, y=BY - 122, width=18, height=44, rx=2, fill=PANEL),
        el("rect", x=CX - 9, y=BY - 122, width=6, height=44, rx=2, fill=TABLE),
        stroke(f"M{CX},{BY - 122} v-8", 2, SOFT),
    ]
    return 38, parts


SHAPES = [
    ("盖碗", shape_gaiwan),
    ("公道杯", shape_gongdaobei),
    ("侧把壶", shape_cebacha),
    ("提梁壶", shape_tilianghu),
    ("闻香杯", shape_wenxiangbei),
    ("茶则", shape_chaze),
    ("储茶罐", shape_chuguan),
    ("饭钵", shape_fanbo),
    ("汤钵", shape_tangbo),
    ("浅口盘", shape_qiankoupan),
    ("深腹盘", shape_shenfupan),
    ("长方盘", shape_changfangpan),
    ("调味碟", shape_tiaoweidie),
    ("筷笼", shape_kuailong),
    ("勺托", shape_shaotuo),
    ("胆瓶", shape_danping),
    ("梅瓶", shape_meiping),
    ("蒜头瓶", shape_suantouping),
    ("纸槌瓶", shape_zhichuiping),
    ("水盘", shape_shuipan),
    ("三足香炉", shape_sanzuxianglu),
    ("卧香炉", shape_woxianglu),
    ("香插", shape_xiangcha),
    ("烛台", shape_zhutai),
]

# 扁器型在缩略图里太小，按台面中心放大一档（倍数）
FLAT_SCALE = {"茶则": 1.25, "长方盘": 1.3, "调味碟": 1.5, "勺托": 1.3, "卧香炉": 1.35, "香插": 1.3}


def shape_template(shape: str) -> str:
    """器型模板：釉色用 @@BODY@@ / @@LIGHT@@ / @@DARK@@ 占位，其余取值写死。"""
    index = [name for name, _ in SHAPES].index(shape)
    rng = random.Random(SEED + index)
    rx, parts = dict(SHAPES)[shape](rng)
    k = FLAT_SCALE.get(shape, 1)
    if k != 1:
        parts = [f'<g transform="translate({CX} {BY}) scale({n(k)}) translate({-CX} {-BY})">' + "".join(parts) + "</g>"]
        rx *= k
    shadow = el(
        "ellipse",
        cx=n(CX - rx * 0.16),
        cy=n(BY + 4),
        rx=n(rx * 1.02),
        ry=n(max(4.0, rx * 0.07)),
        fill=INK,
        opacity=".1",
    )
    head = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300" width="400" height="300">'
        "<defs>"
        '<linearGradient id="g" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0" stop-color="@@DARK@@"/><stop offset=".45" stop-color="@@BODY@@"/><stop offset="1" stop-color="@@LIGHT@@"/>'
        "</linearGradient>"
        '<linearGradient id="m" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0" stop-color="@@LIGHT@@"/><stop offset=".5" stop-color="@@BODY@@"/><stop offset="1" stop-color="@@DARK@@"/>'
        "</linearGradient>"
        "</defs>"
        f'<rect width="400" height="300" fill="{BG}"/>'
        f'<rect y="{BY}" width="400" height="{300 - BY}" fill="{TABLE}"/>'
        f'<path d="M0,{BY} H400" stroke="{TABLE_EDGE}" stroke-width="1"/>'
    )
    return head + shadow + "".join(parts) + "</svg>\n"


def paint(template: str, glaze: str) -> str:
    body_c, light_c, dark_c = GLAZES[glaze]
    return template.replace("@@BODY@@", body_c).replace("@@LIGHT@@", light_c).replace("@@DARK@@", dark_c)


def money(cents: int) -> str:
    return f"¥{cents // 100:,}.{cents % 100:02d}"


def price_label(specs: list) -> str:
    """卡片上的价格文字：同价一个价，不同价写区间，全售罄写「已售罄」。"""
    live = [cents for _glaze, cents in specs if cents > 0]
    if not live:
        return "已售罄"
    low, high = min(live), max(live)
    return money(low) if low == high else money(low) + "–" + money(high)


# ---------------------------------------------------------------------------
# 两张参考图：线框 + 关键取值标注（1280 宽桌面视口）
# ---------------------------------------------------------------------------
FONT = "system-ui, 'Microsoft YaHei', sans-serif"
SERIF = "'Songti SC', 'SimSun', serif"
PAGE = "#F4F1EA"


def tx(x, y, s, size=13, fill=SOFT, weight=400, family=FONT, anchor="start", spacing=None):
    extra = f' letter-spacing="{spacing}"' if spacing else ""
    return (
        f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" font-weight="{weight}" '
        f'fill="{fill}" text-anchor="{anchor}"{extra}>{s}</text>'
    )


def box(x, y, w, h, fill=PANEL, stroke=LINE, rx=8, sw=1):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'


def cross(x, y, w, h, label=None):
    out = [
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{BG}"/>',
        f'<path d="M{x},{y} L{x + w},{y + h} M{x + w},{y} L{x},{y + h}" stroke="{TABLE_EDGE}" stroke-width="1"/>',
    ]
    if label:
        out.append(tx(x + w / 2, y + h / 2 + 4, label, 12, SOFT, anchor="middle"))
    return out


def note(x, y, x2, y2, s, anchor="start"):
    """标注：一根引线加一句取值说明。"""
    return [
        f'<path d="M{x},{y} L{x2},{y2}" stroke="{TABLE_EDGE}" stroke-width="1" fill="none"/>',
        f'<circle cx="{x}" cy="{y}" r="2" fill="{ACCENT}"/>',
        tx(x2 + (4 if anchor == "start" else -4), y2 + 4, s, 12, SOFT, anchor=anchor),
    ]


def ref_header(parts, y=56):
    parts.append(tx(120, y + 30, "野坯手作陶器", 20, INK, 600, SERIF, spacing="2"))
    parts.append(tx(1012, y + 30, "全部商品", 15, INK, 600, anchor="end"))
    parts.append(tx(1160, y + 30, "购物车 0", 15, INK, anchor="end"))
    parts.append(f'<path d="M0,{y + 56} H1280" stroke="{LINE}" stroke-width="1"/>')


def ref_home(products: list) -> str:
    p = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 1010" width="1280" height="1010">',
         f'<rect width="1280" height="1010" fill="{PAGE}"/>',
         tx(120, 34, "参考图 · 首页", 15, INK, 600),
         tx(1160, 34, "桌面视口 1280 宽 · 线框与关键取值", 13, SOFT, anchor="end")]
    ref_header(p)
    p += note(330, 84, 372, 84, "店名 20px / 600 · 系统衬线")
    # 工作室说明条
    p.append(f'<rect x="0" y="112" width="1280" height="176" fill="{INK}"/>')
    p.append(tx(120, 196, "土是野的，器是慢的", 44, PAGE, 600, spacing="2"))
    p.append(tx(120, 244, "一句说明：品牌语下面的一行工作室介绍", 15, SUB))
    p.append(tx(1160, 196, "说明条：无链接、无按钮，只有版面", 12, SUB, anchor="end"))
    p.append(tx(1160, 244, "标题 44px / 600 · 副标题 #B8B0A0", 12, SUB, anchor="end"))
    # 分类栏
    p.append(tx(120, 340, "分类", 13, SOFT, 600, spacing="1"))
    categories = list(dict.fromkeys(item["category"] for item in products))
    rail = [("全部", len(products))] + [(c, sum(1 for item in products if item["category"] == c)) for c in categories]
    for i, (label, count) in enumerate(rail):
        y = 360 + i * 36
        if i == 0:
            p.append(f'<rect x="120" y="{y}" width="168" height="32" fill="{PANEL}"/>')
            p.append(f'<rect x="120" y="{y}" width="2" height="32" fill="{ACCENT}"/>')
        p.append(tx(134, y + 21, label, 15, ACCENT if i == 0 else INK, 600 if i == 0 else 400))
        p.append(tx(276, y + 21, str(count), 13, SOFT, anchor="end"))
    p += note(120, 552, 120, 590, "分类栏 168px")
    p.append(tx(124, 610, "当前分类用主色 #9A4A2C", 12, SOFT))
    # 商品列表
    p.append(tx(328, 382, "全部商品", 21, INK, 600))
    p.append(tx(1160, 382, f"{len(products)} 件", 13, SOFT, anchor="end"))
    p.append(f'<path d="M328,396 H1160" stroke="{LINE}" stroke-width="1"/>')
    for i in range(6):
        item = products[i]
        x = 328 + (i % 2) * 426
        y = 416 + (i // 2) * 170
        p.append(box(x, y, 406, 150))
        p += cross(x + 1, y + 1, 158, 148, "主图" if i == 0 else None)
        p.append(tx(x + 180, y + 36, item["name"], 15, INK, 600))
        p.append(tx(x + 180, y + 58, item["category"], 13, SOFT))
        for j, (glaze, cents) in enumerate(item["specs"]):
            p.append(f'<circle cx="{x + 185}" cy="{y + 78 + j * 20}" r="5" fill="{GLAZES[glaze][0]}" stroke="{TABLE_EDGE}"/>')
            p.append(tx(x + 198, y + 82 + j * 20, glaze + ("（售罄）" if cents == 0 else ""), 13, SOFT))
        p.append(tx(x + 180, y + 132, price_label(item["specs"]), 17, INK, 600))
    p.append(tx(328, 962, "主图 160px 宽 · 铺满卡片高度 · 卡片圆角 8px · 面板底色 #FBF9F4 · 细线 #E2DBCD · 名称 15px/600 · 釉色 13px · 价格 17px/600（墨色）", 12, SOFT))
    p.append(tx(328, 984, "页面底色 #F4F1EA · 间距刻度 4 / 8 / 12 / 16 / 20 / 28 / 40 / 56 · 主图光向：右上方", 12, SOFT))
    p.append("</svg>\n")
    return "".join(p)


def ref_product(item: dict) -> str:
    p = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 900" width="1280" height="900">',
         f'<rect width="1280" height="900" fill="{PAGE}"/>',
         tx(120, 34, "参考图 · 商品详情", 15, INK, 600),
         tx(1160, 34, "桌面视口 1280 宽 · 线框与关键取值", 13, SOFT, anchor="end")]
    ref_header(p)
    default = default_glaze(item["specs"])
    p.append(tx(120, 156, f"首页 / {item['category']} / {item['name']}", 13, SOFT))
    p.append(tx(120, 226, item["category"], 13, SOFT, spacing="1"))
    p.append(tx(120, 268, item["name"], 30, INK, 600))
    p.append(tx(120, 316, money(dict(item["specs"])[default]), 26, INK, 600))
    p.append(tx(120, 346, "釉色：" + default, 13, SOFT))
    for j, (glaze, cents) in enumerate(item["specs"]):
        selected = glaze == default
        y = 370 + j * 52
        p.append(box(120, y, 320, 44, rx=2, stroke=ACCENT if selected else LINE, sw=2 if selected else 1))
        p.append(f'<circle cx="142" cy="{y + 22}" r="5" fill="{GLAZES[glaze][0]}" stroke="{TABLE_EDGE}"/>')
        p.append(tx(158, y + 27, glaze, 15, INK, 600 if selected else 400))
        p.append(tx(424, y + 27, money(cents) if cents else "已售罄", 13, SOFT, anchor="end"))
    p.append(tx(120, 480, "数量", 15, INK))
    p.append(box(176, 460, 120, 36, rx=2, stroke=INK))
    p.append(tx(194, 484, "−", 17, INK, anchor="middle"))
    p.append(tx(236, 484, "1", 15, INK, anchor="middle"))
    p.append(tx(278, 484, "+", 17, INK, anchor="middle"))
    p.append(tx(316, 484, "每款釉色限购 20 件", 13, SOFT))
    p.append(box(120, 520, 200, 44, fill=ACCENT, stroke=ACCENT, rx=2))
    p.append(tx(220, 548, "加入购物车", 15, PANEL, 600, anchor="middle"))
    p.append(box(120, 584, 400, 44, rx=8))
    p.append(tx(136, 612, f"已加入购物车：{item['name']} · {default} × 1　去购物车", 13, SOFT))
    p += cross(680, 150, 480, 360, "主图 480 × 360 显示（源图 400 × 300）")
    p.append(box(680, 530, 480, 44, rx=8))
    p.append(tx(696, 558, "售罄规格：按钮置灰，文字变成「已售罄」", 13, SOFT))
    p += note(320, 268, 380, 268, "页面标题 30px / 600")
    p += note(250, 310, 380, 310, "详情价格 26px / 600 · 墨色")
    p += note(440, 392, 500, 392, "釉色选项 · 选中用主色描边")
    p += note(296, 478, 500, 478, "数量步进器 1–20")
    p += note(320, 542, 500, 542, "主按钮 · 主色 · 圆角 2px")
    p += note(520, 606, 560, 606, "提示条 aria-live")
    p += note(1160, 150, 1160, 132, "主图底色 #E9E3D7 · 圆角 8px", anchor="end")
    p.append(tx(120, 700, "面包屑 13px · 分类 13px · 辅助文字淡墨 #5C564C · 正文字号 15px · 面板底色 #FBF9F4 · 页面底色 #F4F1EA", 12, SOFT))
    p.append(tx(120, 724, "左栏信息 504px · 间距 56px · 右栏主图 480px · 错误提示：墨色文字 + 左侧主色竖线", 12, SOFT))
    p.append("</svg>\n")
    return "".join(p)


# ---------------------------------------------------------------------------
# 组装全部生成物
# ---------------------------------------------------------------------------

def author_csv() -> str:
    """作者表 → catalog.csv 的文本。作者表只用来写这个文件。"""
    rows = ["product_id,name,category,glaze,price_cents"]
    for pid, name, category, _shape, specs in PRODUCTS:
        for glaze, cents in specs:
            rows.append(f"{pid},{name},{category},{glaze},{cents}")
    return "\n".join(rows) + "\n"


def read_catalog(text: str) -> list:
    """用 csv 模块读回 catalog.csv，按读到的行还原商品与规格顺序。"""
    products, index = [], {}
    for row in csv.DictReader(io.StringIO(text, newline="")):
        pid = row["product_id"]
        if pid not in index:
            index[pid] = {"id": pid, "name": row["name"], "category": row["category"], "specs": []}
            products.append(index[pid])
        index[pid]["specs"].append((row["glaze"], int(row["price_cents"])))
    return products


def default_glaze(specs: list) -> str:
    """默认釉色：第一个在售规格；两个都售罄时取第一个规格。"""
    for glaze, cents in specs:
        if cents > 0:
            return glaze
    return specs[0][0]


def build_from_catalog(csv_text: str) -> dict:
    """按读回的 catalog.csv 生成其余 27 个文件，返回 {相对 task/ 的路径: 字节}。"""
    products = read_catalog(csv_text)
    for product in products:
        if product["id"] not in SHAPE_BY_ID:
            raise SystemExit(f"catalog.csv 里的 {product['id']} 没有对应器型")
    out = {}

    templates = {shape: shape_template(shape) for shape, _ in SHAPES}
    for product in products:
        svg = paint(templates[SHAPE_BY_ID[product["id"]]], default_glaze(product["specs"]))
        out[Path("02-inputs/images") / f"{product['id']}.svg"] = svg.encode("utf-8")

    out[Path("02-inputs/参考图-首页.svg")] = ref_home(products).encode("utf-8")
    out[Path("02-inputs/参考图-商品详情.svg")] = ref_product(products[0]).encode("utf-8")

    catalog = {
        "categories": list(dict.fromkeys(p["category"] for p in products)),
        "glazes": {g: {"body": v[0], "light": v[1], "dark": v[2]} for g, v in GLAZES.items()},
        "shapes": templates,
        "products": [
            {
                "id": p["id"],
                "name": p["name"],
                "category": p["category"],
                "shape": SHAPE_BY_ID[p["id"]],
                "specs": [{"glaze": glaze, "priceCents": cents} for glaze, cents in p["specs"]],
            }
            for p in products
        ],
    }
    js = (
        "/* 由 tools/gen_assets.py 生成，请勿手改；源数据是 02-inputs/catalog.csv。 */\n"
        "(function (root) {\n"
        "  'use strict';\n"
        "  root.YP_CATALOG = "
        + json.dumps(catalog, ensure_ascii=False, indent=2)
        + ";\n"
        "})(typeof window !== 'undefined' ? window : this);\n"
    )
    out[Path("03-reference/assets/catalog.js")] = js.encode("utf-8")
    return out


def write_all(outputs: dict) -> None:
    for rel, data in outputs.items():
        target = ROOT / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def check_all(outputs: dict) -> list:
    problems = []
    for rel, data in outputs.items():
        target = ROOT / rel
        if not target.exists():
            problems.append(f"缺少 {rel.as_posix()}")
        elif target.read_bytes() != data:
            problems.append(f"不一致 {rel.as_posix()}")
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="生成 8287 的输入素材")
    parser.add_argument("--check", action="store_true", help="只在内存里生成并与现有文件逐字节比对")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    csv_path = INPUTS / "catalog.csv"
    csv_text = author_csv()
    if args.check:
        problems = []
        source = csv_text
        if not csv_path.exists():
            problems.append("缺少 02-inputs/catalog.csv")
        else:
            # 先比作者表写出的 CSV 与仓库里的 catalog.csv，再按仓库里的 catalog.csv 生成其余文件
            # 用 utf-8-sig 读：手改后带 BOM 的 CSV 也能读回来，不会崩在表头上
            source = csv_path.read_bytes().decode("utf-8-sig")
            if source != csv_text:
                problems.append("不一致 02-inputs/catalog.csv")
        outputs = build_from_catalog(source)
        problems += check_all(outputs)
        for line in problems:
            print(line)
        print(f"gen_assets --check：{len(outputs) + 1} 个生成物，{'全部一致' if not problems else f'{len(problems)} 处不一致'}")
        return 1 if problems else 0
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    csv_path.write_bytes(csv_text.encode("utf-8"))
    outputs = build_from_catalog(csv_path.read_bytes().decode("utf-8-sig"))
    write_all(outputs)
    print(f"已生成 {len(outputs) + 1} 个文件：catalog.csv、24 张主图、2 张参考图、assets/catalog.js")
    return 0


if __name__ == "__main__":
    sys.exit(main())
