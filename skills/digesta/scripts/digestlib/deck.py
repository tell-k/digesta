"""配って読む資料(deck): digest/deck.yaml から、編集できる pptx と PDF を作る。
文字・表・図形は PowerPoint の部品で描き、画像は貼らない。色はテーマの色だけを使うので、配色を変えると全体が変わる。
図解のデータの書き方は cuts.yaml のスライドと同じ(assets/diagram.js の pptx 版)。長さの単位はすべてポイント"""
import math, re, shutil, subprocess, sys, tempfile, unicodedata
from pathlib import Path

import yaml

from .common import die
from .slides import DIAGRAM_KINDS

W, H, M = 960, 540, 44  # 16:9 のスライドと左右の余白
DECK_KINDS = ("text", "summary", "actions", *DIAGRAM_KINDS)
FONT = "Meiryo"  # Windows と Office for Mac の両方に入っている
MIN = 10.5  # 縮めてよい文字の下限
# 色の名前 → テーマの色。set_theme() が中身を決める
THEME = {"ink": "TEXT_1", "paper": "BACKGROUND_1", "sub": "TEXT_2", "tint": "BACKGROUND_2", "acc": "ACCENT_1", "gray": "ACCENT_2", "dark": "ACCENT_3", "ln": "ACCENT_4"}


def num(x):
    return float(re.sub(r"[^0-9.\-]", "", str(x)) or 0)


def fmt(x, unit="", sign=False):
    s = ("+" if x > 0 else "−" if x < 0 else "±") if sign else "−" if x < 0 else ""
    return s + f"{round(abs(x), 6):,.6f}".rstrip("0").rstrip(".") + str(unit or "")


def ticks(lo, hi):
    raw = (hi - lo) / 4 or 1
    mag = 10 ** math.floor(math.log10(raw))
    step = next(k * mag for k in (1, 2, 2.5, 5, 10) if k * mag >= raw - 1e-9)
    out = [lo]
    while out[-1] < hi - 1e-9:
        out.append(round(out[-1] + step, 6))
    return out


def runs(text):
    """<mark> の前後で分けた [(文, 強調か)]。ほかのタグは落とす"""
    out, on = [], False
    for part in re.split(r"(</?mark>)", re.sub(r"<br\s*/?>", "\n", str(text))):
        if part in ("<mark>", "</mark>"):
            on = part == "<mark>"
        elif part := re.sub(r"<[^>]+>", "", part):
            out.append((part, on))
    return out


def em(s):
    """文字の幅の見積もり。全角は 1 字、半角は 0.58 字ぶん"""
    return sum(1 if unicodedata.east_asian_width(c) in "WFA" else 0.58 for c in str(s))


def text_lines(text, w, size):
    """幅 w に入れたときの行数の見積もり"""
    return sum(max(1, math.ceil(em(ln) * size * 1.02 / max(w, 1))) for ln in "".join(t for t, _ in runs(text)).split("\n"))


class Page:
    """1 枚のスライドに部品を置く"""

    def __init__(self, slide, where):
        self.s, self.where, self.warns = slide, where, []

    def color(self, fmt_, name):
        from pptx.enum.dml import MSO_THEME_COLOR
        fmt_.theme_color = getattr(MSO_THEME_COLOR, THEME[name])

    def write(self, tf, text, w, h, size, bold=False, color="ink", align="left", low=MIN):
        """枠に入る大きさまで文字を縮めて書く。下限でも入らなければ警告する"""
        from pptx.enum.text import PP_ALIGN
        from pptx.util import Pt
        while size > low and text_lines(text, w, size) * size * 1.3 > h + 1:
            size -= 0.5
        if text_lines(text, w, size) * size * 1.3 > h + 1:
            self.warns.append(f"「{''.join(t for t, _ in runs(text))[:14]}」が枠に入りきらない(文を短くするか、2 枚に分ける)")
        paras = [[]]
        for t, on in runs(text):
            for i, piece in enumerate(t.split("\n")):
                if i:
                    paras.append([])
                if piece:
                    paras[-1].append((piece, on))
        for i, rs in enumerate(paras):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = getattr(PP_ALIGN, align.upper())
            p.line_spacing = Pt(size * 1.3)
            for t, on in rs:
                r = p.add_run(); r.text = t; r.font.size = Pt(size); r.font.bold = bold or on
                self.color(r.font.color, "acc" if on and color != "paper" else color)

    def box(self, x, y, w, h, text=None, size=14, bold=False, color="ink", fill=None, line=None, lw=1.25, dash=False, align="center", anchor="middle", shape="RECTANGLE", pad=6, rot=0, low=MIN, name=None):
        from pptx.enum.dml import MSO_LINE
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.enum.text import MSO_ANCHOR
        from pptx.util import Pt
        if fill or line or shape != "RECTANGLE":
            sh = self.s.shapes.add_shape(getattr(MSO_SHAPE, shape), Pt(x), Pt(y), Pt(w), Pt(h))
            if fill:
                sh.fill.solid(); self.color(sh.fill.fore_color, fill)
            else:
                sh.fill.background()
            if line:
                self.color(sh.line.color, line); sh.line.width = Pt(lw)
                if dash:
                    sh.line.dash_style = MSO_LINE.DASH
            else:
                sh.line.fill.background()
        else:
            sh = self.s.shapes.add_textbox(Pt(x), Pt(y), Pt(w), Pt(h))
        sh.rotation = rot
        if name:
            sh.name = name
        if text not in (None, ""):
            tf = sh.text_frame
            tf.word_wrap = True
            tf.margin_left = tf.margin_right = Pt(pad); tf.margin_top = tf.margin_bottom = Pt(2)
            tf.vertical_anchor = getattr(MSO_ANCHOR, anchor.upper())
            self.write(tf, text, w - pad * 2, h - 4, size, bold, color, align, low)
        return sh

    def line(self, x1, y1, x2, y2, color="ink", lw=1.5, dash=False, arrow=False):
        from lxml import etree
        from pptx.enum.dml import MSO_LINE
        from pptx.enum.shapes import MSO_CONNECTOR
        from pptx.oxml.ns import qn
        from pptx.util import Pt
        c = self.s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Pt(x1), Pt(y1), Pt(x2), Pt(y2))
        self.color(c.line.color, color); c.line.width = Pt(lw)
        if dash:
            c.line.dash_style = MSO_LINE.DASH
        if arrow:
            etree.SubElement(c.line._get_or_add_ln(), qn("a:tailEnd"), type="triangle")
        return c

    def pair(self, x, y, w, h, label, detail, size=16, dsize=12.5, **kw):
        """名前(太字)と補足を上下に置く。枠は 1 つ"""
        color = kw.pop("color", "ink")
        if not detail:
            return self.box(x, y, w, h, label, size, True, color, **kw)
        pad = kw.get("pad", 6)
        self.box(x, y, w, h, **{k: v for k, v in kw.items() if k in ("fill", "line", "lw", "dash", "shape")})
        top = min(text_lines(label, w - pad * 2, size) * size * 1.3 + 4, h * 0.6)
        low = min(text_lines(detail, w - pad * 2, dsize) * dsize * 1.3 + 4, h - top)
        y0 = y + (h - top - low) / 2
        al = kw.get("align", "center")
        self.box(x, y0, w, top, label, size, True, color, align=al, pad=pad)
        self.box(x, y0 + top, w, low, detail, dsize, False, "paper" if color == "paper" else "sub", align=al, pad=pad, anchor="top")

    def table(self, x, y, w, h, widths, rows, name):
        """編集できる表。rows は [{cells: [(文, 揃え, 太字, 色)], fill, head}]。罫線は横だけ"""
        from lxml import etree
        from pptx.enum.text import MSO_ANCHOR
        from pptx.oxml.ns import qn
        from pptx.util import Pt
        head = 26 if rows[0].get("head") else 0
        rh = min(58, (h - head) / (len(rows) - bool(head)))
        gf = self.s.shapes.add_table(len(rows), len(widths), Pt(x), Pt(y), Pt(w), Pt(head + rh * (len(rows) - bool(head))))
        gf.name = name
        t = gf.table
        pr = t._tbl.tblPr
        for k in ("firstRow", "bandRow"):
            pr.set(k, "0")
        pr.find(qn("a:tableStyleId")).text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"  # スタイルなし・表のグリッド線なし
        for i, k in enumerate(widths):
            t.columns[i].width = Pt(w * k / sum(widths))
        for r, row in enumerate(rows):
            hh = head if row.get("head") else rh
            t.rows[r].height = Pt(hh)
            for c, (text, align, bold, color) in enumerate(row["cells"]):
                cell = t.cell(r, c)
                cell.margin_left = cell.margin_right = Pt(8); cell.margin_top = cell.margin_bottom = Pt(2)
                cell.vertical_anchor = MSO_ANCHOR.BOTTOM if row.get("head") else MSO_ANCHOR.MIDDLE
                mark = str(text).strip() in ("◎", "○", "△", "×")
                self.write(cell.text_frame, "" if text is None else text, w * widths[c] / sum(widths) - 16, hh - 4, 20 if mark else 11.5 if row.get("head") else 14, bold, color, align)
                tc = cell._tc.get_or_add_tcPr()
                for side in ("lnL", "lnR", "lnT", "lnB"):
                    thick = bool((rows[r - 1] if side == "lnT" and r else row).get("head"))
                    ln = etree.SubElement(tc, qn(f"a:{side}"), w=str(int(Pt(1.75 if thick else 0.75))))
                    if side == "lnB" or side == "lnT" and r:
                        etree.SubElement(etree.SubElement(ln, qn("a:solidFill")), qn("a:schemeClr"), val="tx1" if thick else "accent4")
                    else:
                        etree.SubElement(ln, qn("a:noFill"))
                if row.get("fill"):  # 塗りは罫線のあとに置く(スキーマの順)
                    cell.fill.solid(); self.color(cell.fill.fore_color, row["fill"])

    def bullets(self, x, y, w, h, items, size=16):
        """箇条書き。1 つの文字枠に入れるので、受け取った人が続けて書ける"""
        from lxml import etree
        from pptx.oxml.ns import qn
        from pptx.util import Pt
        while size > MIN and sum(text_lines(t, w - 20, size) * size * 1.3 + size * 0.6 for t in items) > h:
            size -= 0.5
        if sum(text_lines(t, w - 20, size) * size * 1.3 + size * 0.6 for t in items) > h:
            self.warns.append(f"箇条が枠に入りきらない({len(items)} 個。減らすか、2 枚に分ける)")
        sh = self.s.shapes.add_textbox(Pt(x), Pt(y), Pt(w), Pt(h))
        tf = sh.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        for i, t in enumerate(items):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.line_spacing = Pt(size * 1.3); p.space_after = Pt(size * 0.6)
            pr = p._p.get_or_add_pPr()
            pr.set("marL", str(int(Pt(16)))); pr.set("indent", str(-int(Pt(16))))
            etree.SubElement(etree.SubElement(pr, qn("a:buClr")), qn("a:schemeClr"), val="accent1")
            etree.SubElement(pr, qn("a:buFont"), typeface="Arial")
            etree.SubElement(pr, qn("a:buChar"), char="•")
            for s_, on in runs(t):
                r = p.add_run(); r.text = s_; r.font.size = Pt(size); r.font.bold = on
                self.color(r.font.color, "acc" if on else "ink")


# ---- 図解。p: Page、s: スライドのデータ、(x, y, w, h): 描いてよい範囲 ----

def d_text(p, s, x, y, w, h):
    p.bullets(x, y + 8, w, h - 8, s.get("points") or [], 18)


def d_summary(p, s, x, y, w, h):
    rows = s["points"]
    rh = min(96, h / len(rows))
    for i, r in enumerate(rows):
        t = y + i * rh
        p.line(x, t, x + w, t, "ln", 1)
        p.box(x, t + 6, w * 0.27, rh - 12, r["label"], 14, True, "acc", align="left", pad=2)
        p.box(x + w * 0.29, t + 6, w * 0.71, rh - 12, r["text"], 17, False, "ink", align="left", pad=2)
    p.line(x, y + len(rows) * rh, x + w, y + len(rows) * rh, "ln", 1)


def d_actions(p, s, x, y, w, h):
    lists = [(n, s[k]) for n, k in (("決まったこと", "decisions"), ("決まっていないこと", "open")) if s.get(k)]
    todos = s.get("todos") or []
    lh = h if not todos else h * (0.42 if lists else 0)
    cw = (w - 28 * (len(lists) - 1)) / max(len(lists), 1)
    for i, (name, xs) in enumerate(lists):
        cx = x + i * (cw + 28)
        p.box(cx, y, cw, 24, name, 14, True, "acc", align="left", pad=0)
        p.line(cx, y + 26, cx + cw, y + 26, "acc", 1.5)
        p.bullets(cx, y + 36, cw, lh - 40, xs, 15)
    if todos:
        rows = [{"head": True, "cells": [(t, "left", True, "sub") for t in ("やること", "担当", "期限")]}]
        rows += [{"cells": [(t["what"], "left", False, "ink"), (t.get("who") or "未定", "left", True, "ink"), (t.get("due") or "未定", "left", False, "ink")]} for t in todos]
        top = y + lh + (10 if lists else 0)
        p.table(x, top, w, min(y + h - top, 26 + 34 * len(todos)), [6, 2, 2], rows, "TODO")


def d_table(p, s, x, y, w, h):
    t = s["table"]
    cols, rs = t["columns"], t["rows"]
    so = any(r.get("so") for r in rs)
    cell = lambda r, i: str(r["cells"][i] if r["cells"][i] is not None else "").strip()
    is_num = lambda v: re.fullmatch(r"(?=.*\d).{1,10}|[—–-]?", v)
    al = ["center" if all(cell(r, i) in ("◎", "○", "△", "×", "") for r in rs) else "right" if all(is_num(cell(r, i)) for r in rs) else "left" for i in range(len(cols))]
    rows = [{"head": True, "cells": [(t.get("corner") or "", "left", True, "sub")] + [(c, al[i], True, "sub") for i, c in enumerate(cols)] + ([(t.get("so") or "", "left", True, "sub")] if so else [])}]
    for r in rs:
        hi, base = bool(r.get("hi")), bool(r.get("base"))
        c = "sub" if base else "ink"
        rows.append({"fill": "tint" if hi else None, "cells": [(r["label"], "left", True, "acc" if hi else c)] + [(cell(r, i), al[i], hi, "acc" if hi and al[i] == "center" else c) for i in range(len(cols))]
                     + ([(r.get("so") or "", "left", hi, "acc" if hi else c)] if so else [])})
    p.table(x, y, w, h, [1.3] + [1] * len(cols) + ([1.9] if so else []), rows, "比較表")


def d_bars(p, s, x, y, w, h):
    bs, unit, goal, df = s["bars"], s.get("unit"), s.get("target"), s.get("diff")
    top = 24 if goal else 0
    lw, rw = min(150, w * 0.26), 78 + (96 if df else 0)
    rh = min(52, (h - top) / len(bs)); y0 = y + top + max(0, (h - top - rh * len(bs)) / 2)
    span = w - lw - rw - 10
    mx = max([num(b["value"]) for b in bs] + ([num(goal["value"])] if goal else [])) or 1
    x0 = x + lw + 10
    if goal:
        gx = x0 + span * num(goal["value"]) / mx
        p.box(gx - 80, y0 - 24, 160, 20, f"{goal['label']} {fmt(num(goal['value']), unit)}", 12, True)
        p.line(gx, y0 - 3, gx, y0 + rh * len(bs), "ink", 1.5, True)
    for i, b in enumerate(bs):
        t, hi = y0 + i * rh, bool(b.get("hi"))
        bw = max(1, span * num(b["value"]) / mx)
        p.box(x, t, lw, rh, b["label"], 14, True, align="right", pad=2)
        p.box(x0, t + rh * 0.2, bw, rh * 0.6, fill="paper" if b.get("plan") else "acc" if hi else "gray", line=("acc" if hi else "dark") if b.get("plan") else None, dash=True, name=f"棒 {b['label']}")
        v = b.get("text") or f"{b['value']}{unit or ''}"
        p.box(x0 + bw + 2, t + rh / 2 - 11, min(76, em(v) * 14.6 + 8) if goal else 76, 22, v, 14, True, "acc" if hi else "ink", fill="paper" if goal else None, align="left", pad=3)
    if df:
        ix = {str(b["label"]): i for i, b in enumerate(bs)}
        a, b = ix[str(df["from"])], ix[str(df["to"])]
        bx, y1, y2 = x + w - 100, y0 + (min(a, b) + 0.5) * rh, y0 + (max(a, b) + 0.5) * rh
        for q in ((bx - 8, y1, bx, y1), (bx, y1, bx, y2), (bx - 8, y2, bx, y2)):
            p.line(*q, "acc", 2)
        p.box(bx + 4, (y1 + y2) / 2 - 20, 96, 40, df.get("text") or fmt(num(bs[b]["value"]) - num(bs[a]["value"]), unit, True), 16, True, "acc", align="left", pad=2)


def d_share(p, s, x, y, w, h):
    ps = s["share"]
    total = sum(num(q["value"]) for q in ps) or 1
    cx, t = x, y + h * 0.28
    for i, q in enumerate(ps):
        sw = (w - 3 * (len(ps) - 1)) * num(q["value"]) / total
        hi = bool(q.get("hi"))
        p.box(cx, t, max(sw, 1), 70, fill="acc" if hi else "gray", name=f"区切り {q['label']}")
        lw = max(sw, 84); last = i == len(ps) - 1
        lx = min(cx, x + w - lw)
        p.box(lx, t + 76, lw, 22, q["label"], 14, True, align="right" if last else "left", pad=1)
        p.box(lx, t + 98, lw, 28, q.get("text") or f"{round(num(q['value']) / total * 100)}%", 20, True, "acc" if hi else "ink", align="right" if last else "left", pad=1)
        cx += sw + 3


def stat(p, x, y, w, h, q):
    p.box(x, y, w, h, fill="paper", line="ln")
    p.box(x, y + h * 0.1, w, h * 0.44, q["value"], 44, True, "acc", low=20)
    p.box(x, y + h * 0.54, w, h * 0.2, q["label"], 16, True)
    if q.get("note"):
        p.box(x, y + h * 0.74, w, h * 0.2, q["note"], 12.5, False, "sub")


def d_stats(p, s, x, y, w, h):
    n = len(s["stats"]); sw, sh = min(270, (w - 24 * (n - 1)) / n), min(190, h)
    x0 = x + (w - sw * n - 24 * (n - 1)) / 2
    for i, q in enumerate(s["stats"]):
        stat(p, x0 + i * (sw + 24), y + (h - sh) / 2, sw, sh, q)


def d_voices(p, s, x, y, w, h):
    v = s["voices"]
    lw, st, qs = w * 0.32, v["stats"], v["quotes"]
    sh = min(170, (h - 16 * (len(st) - 1)) / len(st)); y0 = y + (h - sh * len(st) - 16 * (len(st) - 1)) / 2
    for i, q in enumerate(st):
        stat(p, x, y0 + i * (sh + 16), lw, sh, q)
    qh = min(104, (h - 14 * (len(qs) - 1)) / len(qs)); y0 = y + (h - qh * len(qs) - 14 * (len(qs) - 1)) / 2
    qx, qw = x + lw + 28, w - lw - 28
    for i, q in enumerate(qs):
        t = y0 + i * (qh + 14)
        p.box(qx, t, qw, qh, fill="paper", line="ln")
        p.box(qx, t, 6, qh, fill="dark" if q.get("tone") == "bad" else "acc")
        k = 0.3 if q.get("who") else 0
        p.box(qx + 14, t + 4, qw - 22, qh * (1 - k) - 6, f"「{q['text']}」", 16, False, align="left")
        if k:
            p.box(qx + 14, t + qh * (1 - k) - 4, qw - 22, qh * k, q["who"], 12, False, "sub", align="left")


def d_cards(p, s, x, y, w, h):
    cs = s["cards"]; n = len(cs); cw, ch = (w - 18 * (n - 1)) / n, min(210, h); t = y + (h - ch) / 2
    for i, c in enumerate(cs):
        cx = x + i * (cw + 18)
        p.pair(cx, t, cw, ch, c["heading"], c.get("text"), 18, 14, fill="paper", line="ln", pad=12)
        p.box(cx, t, cw, 6, fill="acc")


def d_flow(p, s, x, y, w, h):
    fs = s["flow"]; n = len(fs); g = 34; bw = min(190, (w - g * (n - 1)) / n); bh = min(120, h)
    x0, t = x + (w - bw * n - g * (n - 1)) / 2, y + (h - bh) / 2
    for i, f in enumerate(fs):
        bx = x0 + i * (bw + g)
        if i:
            p.line(bx - g + 4, t + bh / 2, bx - 4, t + bh / 2, "acc", 2.5, arrow=True)
        p.pair(bx, t, bw, bh, f["label"], f.get("detail"), 17, 13, fill="paper", line="dark")


def ring(p, x, y, w, h, items, cycle):
    n, bw, bh = len(items), min(180, w * 0.27), min(66, h * 0.22)
    cx, cy, rx, ry = x + w / 2, y + h / 2, (w * 0.86 - bw) / 2, (h - bh) / 2
    pos = [(-math.pi / 2 + 2 * math.pi * i / n) for i in range(n)]
    if cycle:
        p.box(cx - rx, cy - ry, rx * 2, ry * 2, line="acc", lw=2.5, shape="OVAL")
        for a in pos:
            b = a + math.pi / n
            tx, ty = cx + rx * math.cos(b), cy + ry * math.sin(b)
            p.box(tx - 8, ty - 7, 16, 14, fill="acc", shape="ISOSCELES_TRIANGLE", rot=math.degrees(math.atan2(ry * math.cos(b), -rx * math.sin(b))) + 90)
    else:
        for a in pos:
            p.line(cx, cy, cx + rx * math.cos(a), cy + ry * math.sin(a), "acc", 2)
    for a, q in zip(pos, items):
        p.pair(cx + rx * math.cos(a) - bw / 2, cy + ry * math.sin(a) - bh / 2, bw, bh, q["label"], q.get("detail"), 16, 12, fill="paper", line="dark")
    return cx, cy


def d_cycle(p, s, x, y, w, h):
    ring(p, x, y, w, h, s["cycle"], True)


def d_hub(p, s, x, y, w, h):
    cx, cy = ring(p, x, y, w, h, s["hub"]["items"], False)
    r = min(56, h * 0.16)
    p.box(cx - r, cy - r, r * 2, r * 2, s["hub"]["center"]["label"], 17, True, "paper", fill="acc", shape="OVAL")


def d_layers(p, s, x, y, w, h):
    ls = s["layers"]; n = len(ls); g = 10; lh = min(84, (h - g * (n - 1)) / n); y0 = y + (h - lh * n - g * (n - 1)) / 2
    for i, q in enumerate(ls):
        lw = w * (0.68 + 0.32 * i / max(n - 1, 1)); lx, t = x + (w - lw) / 2, y0 + i * (lh + g)
        p.box(lx, t, lw, lh, fill="paper", line="ln"); p.box(lx, t, 8, lh, fill="acc")
        p.box(lx + 18, t, lw * 0.28, lh, q["label"], 18, True, align="left")
        if q.get("detail"):
            p.box(lx + 18 + lw * 0.29, t, lw * 0.71 - 26, lh, q["detail"], 14, False, "sub", align="left")


def d_matrix(p, s, x, y, w, h):
    m = s["matrix"]; ax = 76; g = 8; cw, ch = (w - ax - g) / 2, (h - 26 - g) / 2
    for i, c in enumerate(m["cells"]):
        cx, t = x + ax + (i % 2) * (cw + g), y + (i // 2) * (ch + g)
        p.pair(cx, t, cw, ch, c["label"], c.get("text"), 17, 13.5, fill="tint" if c.get("pick") else "paper", line="acc" if c.get("pick") else "ln", lw=3 if c.get("pick") else 1.25, color="acc" if c.get("pick") else "ink")
    p.line(x + ax - 6, y + h - 24, x + ax - 6, y, "acc", 2, arrow=True)
    p.line(x + ax - 6, y + h - 24, x + w, y + h - 24, "acc", 2, arrow=True)
    p.box(x, y, ax - 10, 36, m["y"]["high"], 12, True, "acc", align="right", pad=0, anchor="top")
    p.box(x, y + h - 62, ax - 10, 36, m["y"]["low"], 12, True, "acc", align="right", pad=0, anchor="bottom")
    p.box(x + ax, y + h - 20, 200, 20, m["x"]["low"], 12, True, "acc", align="left", pad=0)
    p.box(x + w - 200, y + h - 20, 200, 20, m["x"]["high"], 12, True, "acc", align="right", pad=0)


def d_compare(p, s, x, y, w, h):
    cs = s["columns"]; cw = (w - 24) / 2; ch = min(h, 60 + 46 * max(len(c["items"]) for c in cs)); t = y + (h - ch) / 2
    for i, c in enumerate(cs):
        cx, tone = x + i * (cw + 24), c.get("tone") or "neutral"
        p.box(cx, t, cw, ch, fill="paper", line="ln")
        p.box(cx, t, cw, 40, c["heading"], 18, True, "acc" if tone == "neutral" else "paper", fill={"good": "acc", "bad": "dark"}.get(tone, "tint"))
        p.bullets(cx + 18, t + 54, cw - 34, ch - 58, c["items"], 16)


def d_timeline(p, s, x, y, w, h):
    es = s["timeline"]; n = len(es); cw = w / n; my = y + h * 0.42
    k = next((i for i, e in enumerate(es) if e.get("plan")), n)
    cut = x if k == 0 else x + w if k == n else x + cw * k
    if k:
        p.line(x, my, cut, my, "acc", 3)
    if k < n:
        p.line(cut, my, x + w, my, "acc", 2.5, True)
    for i, e in enumerate(es):
        cx, plan = x + cw * (i + 0.5), bool(e.get("plan"))
        p.box(cx - 8, my - 8, 16, 16, fill="paper" if plan else "acc", line="acc", lw=2.5, shape="OVAL")
        p.box(cx - cw / 2, my - 46, cw, 30, e["when"], 18, True, "sub" if plan else "acc", pad=2)
        p.box(cx - cw / 2, my + 16, cw, 44, e["label"], 16, True, "sub" if plan else "ink", anchor="top")
        if e.get("detail"):
            p.box(cx - cw / 2, my + 60, cw, 60, e["detail"], 12.5, False, "sub", anchor="top")


def d_tree(p, s, x, y, w, h):
    """左から右へ: 親 → 子 → 孫 → 打ち手"""
    t = s["tree"]; ks = t["children"]
    gk, act = any(k.get("children") for k in ks), any(k.get("action") for k in ks)
    n = 2 + gk + act; g = 36; cw = (w - g * (n - 1)) / n
    leaves = [max(1, len(k.get("children") or [])) for k in ks]
    u = min(64, h / sum(leaves)); y0 = y + (h - u * sum(leaves)) / 2; mid = y0 + u * sum(leaves) / 2
    elbow = lambda x1, y1, y2: [p.line(*q, "dark", 1.5) for q in ((x1, y1, x1 + g / 2, y1), (x1 + g / 2, y1, x1 + g / 2, y2), (x1 + g / 2, y2, x1 + g, y2))]
    at = 0
    for k, m in zip(ks, leaves):
        ky = y0 + u * (at + m / 2); kx = x + cw + g
        elbow(x + cw, mid, ky)
        for j, q in enumerate(k.get("children") or []):
            gy = y0 + u * (at + j + 0.5)
            elbow(kx + cw, ky, gy)
            p.box(kx + cw + g, gy - u * 0.4, cw, u * 0.8, q["label"], 14, False, fill="tint")
        kh = min(60, u * m * 0.86)
        p.pair(kx, ky - kh / 2, cw, kh, k["label"], k.get("detail"), 16, 12, fill="paper", line="dark")
        if k.get("action"):
            ax = x + (n - 1) * (cw + g)
            p.line(kx + cw + (cw + g if gk and k.get("children") else 0) + 4, ky, ax - 4, ky, "acc", 1.75, arrow=True)
            p.box(ax, ky - kh / 2, cw, kh, k["action"], 14, True, "acc", fill="paper", line="acc", lw=2)
        at += m
    p.box(x, mid - 32, cw, 64, t["label"], 17, True, "paper", fill="acc")


def d_waterfall(p, s, x, y, w, h):
    ws, unit, goal = s["waterfall"], s.get("unit"), s.get("target")
    pw, top, ph = w - (74 if goal else 0), y + 26, h - 26 - 44
    cw, total, bars = pw / len(ws), 0, []
    for i, q in enumerate(ws):
        tot, prev = i == 0 or bool(q.get("total")), total
        total = num(q["value"]) if i == 0 else total if tot else total + num(q["value"])
        bars.append((q, tot, 0 if tot else min(prev, total), total if tot else max(prev, total), total))
    mx = max([b[3] for b in bars] + ([num(goal["value"])] if goal else [])) or 1
    py = lambda v: top + ph * (1 - v / mx)
    if goal:
        gy = py(num(goal["value"]))
        p.line(x, gy, x + pw, gy, "ink", 1.5, True)
        p.box(x + pw + 4, gy - 18, 70, 36, f"{goal['label']}\n{fmt(num(goal['value']), unit)}", 12, True, align="left", pad=2)
    for i, (q, tot, lo, hi, end) in enumerate(bars):
        bx, c = x + cw * i, "acc" if q.get("hi") else "dark" if tot else "gray"
        plan = bool(q.get("plan"))
        p.box(bx + cw * 0.14, py(hi), cw * 0.72, max(1.5, py(lo) - py(hi)), fill="paper" if plan else c, line=c if plan else None, lw=2, dash=True, name=f"棒 {q['label']}")
        if i + 1 < len(bars):
            p.line(bx + cw * 0.86, py(end), bx + cw * 1.14, py(end), "sub", 1)
        v = q.get("text") or fmt(end if tot else num(q["value"]), unit, not tot)
        vw = min(cw, em(v) * 14.6 + 6) if goal else cw
        p.box(bx + (cw - vw) / 2, py(hi) - 24, vw, 22, v, 14, True, "acc" if q.get("hi") else "ink", fill="paper" if goal else None, pad=0)
        p.box(bx, top + ph + 4, cw, 40, q["label"], 13, True, pad=3, anchor="top")
    p.line(x, top + ph, x + pw, top + ph, "ink", 1.75)


def d_line(p, s, x, y, w, h):
    from pptx.enum.dml import MSO_LINE
    from pptx.util import Pt
    ln, unit = s["line"], s.get("unit")
    xs, goal, span, lo = [str(v) for v in ln["x"]], ln.get("target"), ln.get("span"), num(ln.get("min") or 0)
    tk = ticks(lo, max([num(v) for q in ln["series"] for v in q["values"] if v is not None] + ([num(goal["value"])] if goal else [])))
    x0, y0, pw, ph = x + 46, y + 22, w - 46 - 150, h - 22 - 26
    px, py = lambda i: x0 + pw * i / (len(xs) - 1), lambda v: y0 + ph * (1 - (num(v) - lo) / (tk[-1] - lo))
    pf = xs.index(str(ln["plan_from"])) if ln.get("plan_from") is not None else len(xs)
    if span:
        a, b = px(xs.index(str(span["from"]))), px(xs.index(str(span["to"])))
        p.box(a, y0, b - a, ph, fill="ln", name="期間")
        p.box((a + b) / 2 - 90, y0 - 22, 180, 20, span["label"], 12, True)
    for v in tk:
        p.line(x0, py(v), x0 + pw, py(v), "ink" if v == lo else "ln", 1.75 if v == lo else 0.75)
        p.box(x, py(v) - 10, 40, 20, fmt(v), 11, False, "sub", align="right", pad=0)
    for i, t in enumerate(xs):
        p.box(px(i) - 32, y0 + ph + 4, 64, 20, t, 12, pad=0)
    ends = []
    if goal:
        p.line(x0, py(goal["value"]), x0 + pw, py(goal["value"]), "ink", 1.5, True)
        ends.append([py(goal["value"]), 20, f"{goal['label']} {fmt(num(goal['value']), unit)}", 12, "ink"])
    for q in sorted(ln["series"], key=lambda q: bool(q.get("hi"))):
        hi, vs = bool(q.get("hi")), q["values"]
        c = "acc" if hi else "gray"
        for part, dash in ((range(min(pf, len(xs))), False), (range(max(pf - 1, 0), len(xs)), True)):
            seg = []
            for i in [*part, None]:
                if i is not None and vs[i] is not None:
                    seg.append((px(i), py(vs[i]))); continue
                if len(seg) > 1 and (not dash or pf < len(xs)):
                    fb = p.s.shapes.build_freeform(Pt(seg[0][0]), Pt(seg[0][1]))
                    fb.add_line_segments([(Pt(a), Pt(b)) for a, b in seg[1:]], close=False)
                    sh = fb.convert_to_shape(); sh.fill.background(); sh.name = f"線 {q['label']}"
                    p.color(sh.line.color, c); sh.line.width = Pt(3.5 if hi else 2)
                    if dash:
                        sh.line.dash_style = MSO_LINE.DASH
                seg = []
        idx = [i for i, v in enumerate(vs) if v is not None]
        for i in idx:
            p.box(px(i) - 4, py(vs[i]) - 4, 8, 8, fill="paper" if i >= pf else c, line=c, lw=1.75, shape="OVAL")
        if hi and len(idx) > 1:
            p.box(px(idx[0]) - 8, py(vs[idx[0]]) - 28, 90, 22, fmt(num(vs[idx[0]]), unit), 14, True, "acc", align="left", pad=2)
        ends.append([py(vs[idx[-1]]), 26 if hi else 20, f"{q['label']} {fmt(num(vs[idx[-1]]), unit)}", 16 if hi else 12.5, "acc" if hi else "sub"])
    ends.sort(key=lambda q: q[0])
    for _ in range(100):  # 右端の名前が重ならないように、上下へ均等に離す
        for a, b in zip(ends, ends[1:]):
            over = (a[1] + b[1]) / 2 - (b[0] - a[0])
            if over > 0:
                a[0] -= over / 2; b[0] += over / 2
    for t, eh, text, size, c in ends:
        p.box(x0 + pw + 8, t - eh / 2, 142, eh, text, size, True, c, align="left", pad=2, low=9)


def d_roadmap(p, s, x, y, w, h):
    r = s["roadmap"]; ps, rows = [str(q) for q in r["periods"]], r["rows"]
    lw = min(150, w * 0.2); cw = (w - lw) / len(ps); rh = min(64, (h - 40 - 20) / len(rows)); x0, y0 = x + lw, y + 40
    now = ps.index(str(r["now"])) if r.get("now") is not None else -1
    for i, q in enumerate(ps):
        p.box(x0 + i * cw, y, cw + (6 if i < len(ps) - 1 else 0), 30, q, 14, True, "paper" if i == now else "acc", fill="acc" if i == now else "tint", shape="CHEVRON" if i else "PENTAGON", pad=2)
    if now >= 0:
        p.box(x0 + now * cw, y0, cw, rh * len(rows), fill="tint", name="今の時期")
    for k, row in enumerate(rows):
        t = y0 + k * rh
        p.box(x, t, lw - 8, rh, row["label"], 15, True, align="left", pad=2)
        p.line(x, t + rh, x + w, t + rh, "ln", 1)
        for it in row["items"]:
            a, b = ps.index(str(it["from"])), ps.index(str(it.get("to", it["from"])))
            done, hi = bool(it.get("done")), bool(it.get("hi"))
            p.box(x0 + a * cw + 4, t + 6, (b - a + 1) * cw - 8, rh - 12, it["label"], 13.5, True, "paper" if done and hi else "acc" if hi else "ink",
                  fill=("acc" if hi else "gray") if done else "paper", line=None if done else "acc" if hi else "dark", lw=1.75, dash=not done, pad=4)
    its = [it for row in rows for it in row["items"]]
    if any(i.get("done") for i in its) and not all(i.get("done") for i in its):
        t = y0 + rh * len(rows) + 6
        p.box(x + w - 150, t + 3, 22, 9, fill="gray"); p.box(x + w - 126, t - 2, 46, 18, "済み", 11, False, "sub", align="left", pad=2)
        p.box(x + w - 72, t + 3, 22, 9, fill="paper", line="dark", dash=True); p.box(x + w - 48, t - 2, 46, 18, "予定", 11, False, "sub", align="left", pad=2)


def d_plot(p, s, x, y, w, h):
    pl, z = s["plot"], s["plot"].get("zone")
    x0, y0, pw, ph = x + 54, y + 24, w - 54 - 10, h - 24 - 40

    def axis(k):
        a = pl[k]; lo = num(a.get("min") or 0)
        hi = num(a["max"]) if a.get("max") is not None else ticks(lo, max([num(q[k]) for q in pl["points"]] + [num(v) for v in (z or {}).get(k, [])]))[-1]
        return lo, hi, a.get("unit") or ""
    (xl, xh, xu), (yl, yh, yu) = axis("x"), axis("y")
    px, py = lambda v: x0 + pw * (num(v) - xl) / (xh - xl), lambda v: y0 + ph * (1 - (num(v) - yl) / (yh - yl))
    used = []
    if z:
        zx, zy = px(z["x"][0]), py(z["y"][1])
        p.box(zx, zy, px(z["x"][1]) - zx, py(z["y"][0]) - zy, fill="tint", line="acc", lw=1.75, dash=True, name="範囲")
        p.box(zx + 4, zy + 2, 130, 20, z["label"], 12.5, True, "acc", align="left", pad=2)
        used.append((zx + 4, zy + 2, zx + 100, zy + 22))
    p.line(x0, y0 + ph, x0, y0, "ink", 1.75); p.line(x0, y0 + ph, x0 + pw, y0 + ph, "ink", 1.75)
    p.box(x, y, 240, 20, pl["y"]["label"] + (f"({yu})" if yu else ""), 12.5, True, align="left", pad=0)
    p.box(x0 + pw / 2 - 120, y0 + ph + 16, 240, 20, pl["x"]["label"] + (f"({xu})" if xu else ""), 12.5, True, pad=0)
    for v, a in ((xl, "left"), (xh, "right")):
        p.box(x0 if a == "left" else x0 + pw - 80, y0 + ph + 3, 80, 18, fmt(v), 11, False, "sub", align=a, pad=0)
    for v, t in ((yl, y0 + ph - 16), (yh, y0)):
        p.box(x, t, 48, 18, fmt(v), 11, False, "sub", align="right", pad=0)
    dots = [(px(q["x"]), py(q["y"]), 11 if q.get("hi") else 8, q) for q in pl["points"]]
    used += [(a - r, b - r, a + r, b + r) for a, b, r, _ in dots]
    for a, b, r, q in dots:
        hi = bool(q.get("hi"))
        p.box(a - r, b - r, r * 2, r * 2, fill="acc" if hi else "dark", shape="OVAL", name=f"点 {q['label']}")
        tw = max(14.6 * em(q["label"]), 12 * em(q.get("detail") or "")) + 10
        th = 38 if q.get("detail") else 22
        cand = [(a + r + 2, b - th / 2), (a - r - 2 - tw, b - th / 2), (a - tw / 2, b - r - th), (a - tw / 2, b + r)]
        bad = lambda c: sum(min(c[0] + tw, u[2]) > max(c[0], u[0]) and min(c[1] + th, u[3]) > max(c[1], u[1]) for u in used) + (c[0] < x0 or c[0] + tw > x + w or c[1] < y0 or c[1] + th > y0 + ph)
        lx, ly = min(cand, key=bad)
        used.append((lx, ly, lx + tw, ly + th))
        p.box(lx, ly, tw, 22, q["label"], 14, True, "acc" if hi else "ink", align="left", pad=2)
        if q.get("detail"):
            p.box(lx, ly + 20, tw, 18, q["detail"], 11.5, False, "sub", align="left", pad=2)


DRAW = {k: globals()[f"d_{k}"] for k in DECK_KINDS}


def set_theme(prs, accent, font):
    """既定のテンプレートのテーマを、スタイルの色とフォントに置き換える"""
    from lxml import etree
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    mix = lambda c, k: "".join(f"{round(int(c[i:i + 2], 16) * k + 255 * (1 - k)):02X}" for i in (0, 2, 4))
    a = accent.lstrip("#").upper()
    colors = {"dk1": "1F2328", "lt1": "FFFFFF", "dk2": "57606A", "lt2": mix(a, 0.1), "accent1": a, "accent2": "B8BDC4", "accent3": "7A828C", "accent4": "DDE1E6", "accent5": mix(a, 0.7), "accent6": mix(a, 0.4)}
    part = prs.slide_master.part.part_related_by(RT.THEME)
    root = etree.fromstring(part.blob)
    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    for k, v in colors.items():
        el = root.find(f".//a:clrScheme/a:{k}", ns)
        for c in list(el):
            el.remove(c)
        etree.SubElement(el, f"{{{ns['a']}}}srgbClr", val=v)
    for kind in ("majorFont", "minorFont"):
        f = root.find(f".//a:fontScheme/a:{kind}", ns)
        for k in ("latin", "ea"):
            f.find(f"a:{k}", ns).set("typeface", font)
        for x in f.findall("a:font", ns):  # 言語ごとの指定(日本語は MS P ゴシック)が ea より優先されるので消す
            f.remove(x)
    for x in root.findall(".//a:effectStyle", ns):  # 図形と線に影を付けない
        for c in list(x):
            x.remove(c)
        etree.SubElement(x, f"{{{ns['a']}}}effectLst")
    part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def set_layouts(prs):
    """使う 2 つのレイアウト(表紙・題名だけ)を残し、題名の位置と文字を決める"""
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Pt
    cover, page = prs.slide_layouts[0], prs.slide_layouts[5]
    for lay in list(prs.slide_layouts):
        if lay not in (cover, page):
            prs.slide_layouts.remove(lay)
    for lay in (cover, page, prs.slide_master):
        for sh in list(lay.placeholders):
            if sh.placeholder_format.type in (13, 15, 16):  # 番号・フッター・日付は使わない(番号はページごとに置く)
                sh._element.getparent().remove(sh._element)
    pos = [(cover, {0: (M, 170, W - M * 2, 96, 34), 1: (M, 280, W - M * 2, 70, 16)}), (page, {0: (M, 38, W - M * 2, 62, 23)}), (prs.slide_master, {0: (M, 38, W - M * 2, 62, 23), 1: (M, 112, W - M * 2, 370, 16)})]
    for lay, ps in pos:
        for i, sh in enumerate(lay.placeholders):
            if i not in ps:
                continue
            x, y, w, h, size = ps[i]
            sh.left, sh.top, sh.width, sh.height = Pt(x), Pt(y), Pt(w), Pt(h)
            tf = sh.text_frame
            tf.margin_left = tf.margin_right = 0
            tf.vertical_anchor = MSO_ANCHOR.BOTTOM if lay == cover and i == 0 else MSO_ANCHOR.TOP if lay == cover else MSO_ANCHOR.MIDDLE
            tf.paragraphs[0].alignment = PP_ALIGN.LEFT; tf.paragraphs[0].font.size = Pt(size)
    return cover, page


def page_number(p):
    from lxml import etree
    from pptx.oxml.ns import qn
    sh = p.box(W - M - 60, H - 30, 60, 18, "0", 10, False, "sub", align="right", pad=0, name="ページ番号")
    r = sh.text_frame.paragraphs[0]._p.find(qn("a:r"))
    fld = etree.Element(qn("a:fld"), id="{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}", type="slidenum")
    fld.extend(list(r)); r.getparent().replace(r, fld)


def check_deck(d):
    """deck.yaml の (エラー一覧, 警告一覧)"""
    from .check import check_diagram
    from .story import check_slides
    errs, warns = [], []
    text = lambda x: isinstance(x, (str, int, float)) and not isinstance(x, bool) and str(x).strip() != ""
    if not isinstance(d, dict) or not text(d.get("title")) or not isinstance(d.get("slides"), list) or not d["slides"]:
        return ["deck.yaml に title(資料の題名)と slides(スライドのリスト)を書く"], []
    if d.get("accent") is not None and not re.fullmatch(r"#[0-9a-fA-F]{6}", str(d["accent"])):
        errs.append('accent は "#1d4fb0" の形で書く(引用符で囲む)')
    good = []
    for i, s in enumerate(d["slides"], 1):
        where = f"deck.yaml: {i} 枚目"
        kind = s.get("kind", "text") if isinstance(s, dict) else None
        if kind not in DECK_KINDS:
            errs.append(f"{where} の kind は {' / '.join(DECK_KINDS)} のどれか(いまは {kind!r})"); continue
        if not text(s.get("heading")):
            errs.append(f"{where} に heading がない")
        pts = s.get("points")
        if kind == "summary":
            if not isinstance(pts, list) or not pts or not all(isinstance(q, dict) and text(q.get("label")) and text(q.get("text")) for q in pts):
                errs.append(f"{where} の points は label(論点)と text(答え)のリスト"); continue
        elif pts is not None and (not isinstance(pts, list) or not all(text(q) for q in pts)):
            errs.append(f"{where} の points は文のリスト(「: 」を含むなら引用符で囲む)")
        elif kind == "text" and not pts:
            errs.append(f"{where} に points がない")
        if kind == "actions":
            ts = s.get("todos") or []
            if not (s.get("decisions") or s.get("open") or ts):
                errs.append(f"{where} に decisions / open / todos のどれもない")
            if not isinstance(ts, list) or not all(isinstance(t, dict) and text(t.get("what")) for t in ts):
                errs.append(f"{where} の todos は what(やること)・who・due のリスト")
            for k in ("decisions", "open"):
                if s.get(k) is not None and (not isinstance(s[k], list) or not all(text(q) for q in s[k])):
                    errs.append(f"{where} の {k} は文のリスト(「: 」を含むなら引用符で囲む)")
        if kind in DIAGRAM_KINDS:
            e, w = check_diagram(s)
            errs += [f"{where}: {q}" for q in e]; warns += [f"{where}: {q}" for q in w]
        good.append((where, s))
    if not errs:
        warns += check_slides(good)
        if d["slides"][0].get("kind") != "summary":
            warns.append("deck.yaml: 1 枚目が summary(要旨)でない(最初に答えを書く)")
    return errs, warns


def cmd_deck(ep, a):
    """deck.yaml を検査し、output/ に pptx を、LibreOffice があれば PDF も作る"""
    from pptx import Presentation
    from pptx.util import Pt

    from .story import plain
    ep.need_digest()
    src = ep.digest / "deck.yaml"
    if not src.exists():
        die("digest/deck.yaml がない(書き方は skill の references/deck-guide.md)")
    try:
        d = yaml.safe_load(src.read_text(encoding="utf-8"))
    except yaml.YAMLError as x:
        die(f"deck.yaml が YAML として読めない: {x}")
    errs, warns = check_deck(d)
    for x in warns:
        print("注意:", x)
    if errs:
        for x in errs:
            print("誤り:", x)
        die(f"{len(errs)} 件の誤りを直してから deck を実行する")
    prs = Presentation()
    prs.slide_width, prs.slide_height = Pt(W), Pt(H)
    accent = str(d.get("accent") or ep.style.get("deck_accent") or ep.style.get("accent") or "#1d4fb0")
    set_theme(prs, accent, str(d.get("font") or FONT))
    cover, page = set_layouts(prs)
    prs.core_properties.title = plain(d["title"]); prs.core_properties.author = str(d.get("author") or "")
    s = prs.slides.add_slide(cover)
    p = Page(s, "表紙")
    p.write(s.shapes.title.text_frame, d["title"], W - M * 2, 96, 34, True, low=20)
    sub = "\n".join(str(d[k]) for k in ("subtitle", "date", "author") if d.get(k))
    if sub:
        p.write(s.placeholders[1].text_frame, sub, W - M * 2, 70, 16, False, "sub")
    else:
        s.placeholders[1]._element.getparent().remove(s.placeholders[1]._element)
    p.box(M, 158, 64, 5, fill="acc")
    pages = [p]
    for i, sl in enumerate(d["slides"], 1):
        kind = sl.get("kind", "text")
        s = prs.slides.add_slide(page)
        p = Page(s, f"{i} 枚目({kind})"); pages.append(p)
        p.write(s.shapes.title.text_frame, sl["heading"], W - M * 2, 62, 23, True, low=16)
        if sl.get("label"):
            p.box(M, 20, W - M * 2, 18, sl["label"], 11, True, "acc", align="left", pad=0)
        x, y, w, h = M, 114, W - M * 2, 376
        if sl.get("so"):  # 下の帯: このページから言えること
            p.box(x, y + h - 40, w, 40, sl["so"], 16, True, "acc", fill="tint", pad=12); h -= 54
        if kind in DIAGRAM_KINDS and sl.get("points"):  # 右の欄: 図の読み方
            pw = w * 0.29
            p.line(x + w - pw - 14, y, x + w - pw - 14, y + h, "ln", 1)
            p.bullets(x + w - pw, y + 6, pw, h - 6, sl["points"], 14); w -= pw + 32
        DRAW[kind](p, sl, x, y, w, h)
        if sl.get("note"):
            p.box(M, H - 34, W - M * 2 - 80, 24, sl["note"], 10, False, "sub", align="left", pad=0, low=8)
        page_number(p)
    ep.out.mkdir(exist_ok=True)
    out = ep.doc("deck", "pptx")
    prs.save(out)
    for q in pages:
        for x in dict.fromkeys(q.warns):
            print(f"警告: {q.where}: {x}")
    print("見出しの列(続けて読んで、話が飛ばないか確かめる):")
    for i, sl in enumerate(d["slides"], 1):
        print(f"  {i:<3} {plain(sl['heading'])}")
    print(f"出力: {out}(表紙を含めて {len(pages)} 枚)")
    pdf = ep.doc("deck", "pdf")
    pdf.unlink(missing_ok=True)  # 古い PDF が新しい pptx の隣に残らないようにする
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        print("PDF は作っていない(LibreOffice がない)。PowerPoint の「PDF として保存」か、LibreOffice を入れて(brew install --cask libreoffice)もう一度実行する")
        return
    with tempfile.TemporaryDirectory() as tmp:
        if sys.platform == "darwin" and not d.get("font"):  # macOS には Meiryo がなく、太字がつぶれた代わりの字になる。PDF だけ、太字のある標準の書体で作る
            set_theme(prs, accent, "Hiragino Kaku Gothic ProN")
        prs.save(Path(tmp) / out.name)
        # 開いている LibreOffice とぶつからないよう、設定の置き場所を分ける
        r = subprocess.run([soffice, f"-env:UserInstallation={(Path(tmp) / 'lo').as_uri()}", "--headless", "--convert-to", "pdf", "--outdir", str(ep.out), str(Path(tmp) / out.name)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if not pdf.exists():
        die("PDF の変換に失敗した(pptx はできている)\n" + r.stderr[-1000:])
    print("出力:", pdf)
