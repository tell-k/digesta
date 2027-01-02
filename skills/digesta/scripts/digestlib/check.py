"""検査と plan"""

import itertools
import math
import re
import shutil

import yaml

from .browser import browser
from .common import (
    CHAPTER_COLORS,
    VIDEO_EXT,
    die,
    dur_of,
    frame_size,
    grab_frame,
    icon_source,
    report,
    ts,
)
from .edit import BAND_AT, BAND_SEC, check_effects, overlays, switches, timeline
from .narration import apply_yomi, voice_ready, voice_sec
from .slides import (
    DIAGRAM_KINDS,
    SLIDE_KINDS,
    slide_name,
    slide_seg_name,
    slide_timing,
    topic_slides,
)
from .story import check_story, headings
from .turns import check_follow, check_speakers
from .words import align_best, windows


def cmd_frames(ep, a):
    """完成動画の確認用に、区切り(カードと本編カット)ごとに 1 フレームを抜いて 1 枚にまとめる。
    10 秒おきに何十枚も抜いて読むより、この 1 枚で字幕・枠・カードの文字切れをまとめて見る"""
    ep.need_digest()
    from PIL import Image, ImageDraw

    seg, lst = ep.work / "seg", ep.work / "seg/list.txt"
    if not lst.exists():
        die("先に video を実行する")
    order = re.findall(r"'(.+)\.mkv'", lst.read_text(encoding="utf-8"))
    starts = (
        {
            m.group(2): m.group(1)
            for m in re.finditer(
                r"^\s*(\d+:\d\d\.\d\d)\s+(\S+) ",
                (ep.work / "timeline.txt").read_text(encoding="utf-8"),
                re.MULTILINE,
            )
        }
        if (ep.work / "timeline.txt").exists()
        else {}
    )
    # work/frames は video のスライド・枠のキャッシュなので使わない(消すと次の video で全スライドを撮り直す)
    tmp = ep.work / "frames_sheet"
    tmp.mkdir(exist_ok=True)
    for f in tmp.glob("*.png"):
        f.unlink()
    tiles = []
    topics = {
        f"t{ch}{i}": topic for ch, group in ep.cuts(False).items() for i, topic in enumerate(group)
    }
    for n in order:
        f = seg / f"{n}.mkv"
        d = dur_of(f)
        if n.startswith("c_"):
            times = [d * 0.6]
        else:
            times = [min(1.5, d / 2), max(d - 1.2, d / 2)] if a.all else [min(1.5, d / 2)]
        for pos, length, _ in overlays(ep, topics.get(n, {}), []):
            if pos < d:
                times.append(pos + min(length, d - pos) / 2)
        # 画面が切り替わった直後。終わりぎわの切り替えは、抜けるコマがないので除く
        times += [
            pos + 0.1
            for rows in switches(topics.get(n, {}))
            for pos, *_ in rows[1:]
            if pos + 0.2 < d
        ]
        for t in times:
            out = tmp / f"{len(tiles):03d}.png"
            grab_frame(f, f"{t:.2f}", out, "scale=480:-1")
            tiles.append((out, f"{starts.get(n, '')} {n} +{t:.1f}s"))
    cols = 4
    ims = [Image.open(t[0]) for t in tiles]
    w, h = ims[0].size
    h += 20  # 時刻を映像の外に置き、左上の話題名を隠さない
    rows = math.ceil(len(ims) / cols)
    sheet = Image.new("RGB", (w * cols, h * rows), "white")
    dr = ImageDraw.Draw(sheet)
    for i, (im, (_, label)) in enumerate(zip(ims, tiles)):
        x, y = (i % cols) * w, (i // cols) * h
        sheet.paste(im, (x, y + 20))
        dr.rectangle([x, y, x + w - 1, y + 19], fill="black")
        dr.text((x + 4, y + 3), label, fill="yellow")
    out = ep.work / "frames.png"
    sheet.save(out)
    shutil.rmtree(tmp)
    print(
        f"{len(tiles)} フレーム → {out}(左上の黄色が完成動画での開始位置と区切り名。--all で本編カットの最後のフレームも)"
    )


def check_diagram(sl):
    """図解のスライド(DIAGRAM_KINDS)のデータの誤りを (エラー一覧, 警告一覧) で返す"""
    errs, warns = [], []
    kind = sl.get("kind")
    is_text = lambda x: isinstance(x, (str, int, float)) and not isinstance(x, bool)
    is_num = lambda x: (
        isinstance(x, (int, float))
        and not isinstance(x, bool)
        or isinstance(x, str)
        and re.fullmatch(r"\s*-?[\d,]*\.?\d+\s*", x) is not None
    )

    def items(xs, name, lo, hi, key="label", text=("detail",)):
        """リストの各要素に key(文字列)があり、text の項目が文字列であることを確かめる。要素の数が目安の外なら警告"""
        if not isinstance(xs, list) or not xs:
            errs.append(f"{kind} に {name}(リスト)がない")
            return []
        if not lo <= len(xs) <= hi:
            warns.append(f"{name} が {len(xs)} 個(目安 {lo}〜{hi} 個)")
        for i, x in enumerate(xs):
            if not isinstance(x, dict) or not is_text(x.get(key)):
                errs.append(f"{name} の {i + 1} 個目に {key} がない(「: 」を含むなら引用符で囲む)")
            elif any(x.get(k) is not None and not is_text(x[k]) for k in (*text, "icon")):
                errs.append(
                    f"{name} の {i + 1} 個目に文字列でない項目がある(「: 」を含むなら引用符で囲む)"
                )
        return [x for x in xs if isinstance(x, dict)]

    def one_pick(xs, name, flag):
        if sum(bool(x.get(flag)) for x in xs) > 1:
            errs.append(f"{name} の {flag} は 1 つまで(強調は 1 つの図に 1 つ)")

    num = lambda x: float(str(x).replace(",", ""))

    def check_target(t, name):
        if t is not None and (
            not isinstance(t, dict) or not is_text(t.get("label")) or not is_num(t.get("value"))
        ):
            errs.append(f"{name} には label(例 目標)と value(数)を書く")

    if kind == "cycle":
        items(sl.get("cycle"), "cycle", 3, 6)
    elif kind == "hub":
        hub = sl.get("hub")
        if (
            not isinstance(hub, dict)
            or not isinstance(hub.get("center"), dict)
            or not is_text(hub["center"].get("label"))
        ):
            errs.append("hub に center.label(中心の名前)がない")
        items(hub.get("items") if isinstance(hub, dict) else None, "hub.items", 3, 6)
    elif kind == "layers":
        items(sl.get("layers"), "layers", 2, 5)
    elif kind == "matrix":
        m = sl.get("matrix")
        if not isinstance(m, dict):
            errs.append("matrix に matrix(x・y・cells)がない")
        else:
            for ax in ("x", "y"):
                if not isinstance(m.get(ax), dict) or not all(
                    is_text(m[ax].get(k)) for k in ("low", "high")
                ):
                    errs.append(f"matrix.{ax} に low と high(軸の両端)がない")
            cells = m.get("cells")
            if not isinstance(cells, list) or len(cells) != 4:
                errs.append("matrix.cells はちょうど 4 個(左上・右上・左下・右下の順)")
            else:
                one_pick(items(cells, "matrix.cells", 4, 4, text=("text",)), "matrix.cells", "pick")
    elif kind == "flow":
        items(sl.get("flow"), "flow", 3, 6)
    elif kind == "compare":
        cols = sl.get("columns")
        if not isinstance(cols, list) or len(cols) != 2:
            errs.append("compare の columns はちょうど 2 個")
        else:
            for i, c in enumerate(items(cols, "columns", 2, 2, key="heading")):
                if (
                    not isinstance(c.get("items"), list)
                    or not c["items"]
                    or not all(is_text(x) for x in c["items"])
                ):
                    errs.append(f"columns の {i + 1} 個目の items が文字列のリストになっていない")
                elif not 1 <= len(c["items"]) <= 4:
                    warns.append(
                        f"columns の {i + 1} 個目の items が {len(c['items'])} 個(目安 1〜4 個)"
                    )
                if c.get("tone") not in (None, "good", "bad", "neutral"):
                    errs.append(f"columns の {i + 1} 個目の tone は good / bad / neutral のどれか")
            if sum(c.get("tone") == "good" for c in cols if isinstance(c, dict)) > 1:
                errs.append("columns の tone: good は 1 つまで(強調は 1 つの図に 1 つ)")
    elif kind == "cards":
        items(sl.get("cards"), "cards", 2, 4, key="heading", text=("text",))
    elif kind in ("bars", "share"):
        xs = items(sl.get(kind), kind, *((2, 8) if kind == "bars" else (2, 5)), text=("text",))
        for i, x in enumerate(xs):
            if not is_num(x.get("value")):
                errs.append(
                    f"{kind} の {i + 1} 個目の value が数でない(表示を変えたいなら text に書く)"
                )
        one_pick(xs, kind, "hi")
        if kind == "bars":
            check_target(sl.get("target"), "target")
            df = sl.get("diff")
            if df is not None and (
                not isinstance(df, dict)
                or not {str(df.get("from")), str(df.get("to"))} <= {str(x.get("label")) for x in xs}
                or df.get("from") == df.get("to")
            ):
                errs.append("diff の from と to には、bars の違う 2 本の label を書く")
            if df and sl.get("target"):
                warns.append("target と diff の両方がある(比べる物差しは 1 つの図に 1 つ)")
    elif kind == "stats":
        for i, x in enumerate(items(sl.get("stats"), "stats", 1, 3, text=("note",))):
            if not is_text(x.get("value")):
                errs.append(f"stats の {i + 1} 個目に value(大きく出す数字)がない")
    elif kind == "timeline":
        for i, x in enumerate(items(sl.get("timeline"), "timeline", 3, 6)):
            if not is_text(x.get("when")):
                errs.append(f"timeline の {i + 1} 個目に when(いつ)がない")
    elif kind == "tree":
        t = sl.get("tree")
        if not isinstance(t, dict) or not is_text(t.get("label")):
            errs.append("tree に label(親の名前)がない")
        else:
            for i, k in enumerate(
                items(t.get("children"), "tree.children", 2, 4, text=("detail", "action"))
            ):
                if k.get("children") is not None:
                    items(k["children"], f"tree.children の {i + 1} 個目の children", 1, 3)
                    if any(
                        isinstance(g, dict) and g.get("children")
                        for g in k["children"]
                        if isinstance(k["children"], list)
                    ):
                        errs.append("tree は 2 段まで(孫の下に children を書けない)")
    elif kind == "table":
        t = sl.get("table") if isinstance(sl.get("table"), dict) else {}
        cols = t.get("columns")
        if not isinstance(cols, list) or not cols or not all(is_text(c) for c in cols):
            errs.append("table に columns(列の見出しのリスト)がない")
            cols = []
        elif len(cols) > 5:
            warns.append(f"table の列が {len(cols)} 個(目安 5 個まで)")
        rows = items(t.get("rows"), "table.rows", 2, 6, text=("so",))
        for i, r in enumerate(rows):
            if not isinstance(r.get("cells"), list) or len(r["cells"]) != len(cols):
                errs.append(
                    f"table.rows の {i + 1} 個目の cells が、columns と同じ {len(cols)} 個のリストになっていない"
                )
            elif not all(c is None or is_text(c) for c in r["cells"]):
                errs.append(
                    f"table.rows の {i + 1} 個目の cells に文字列でない項目がある(「: 」を含むなら引用符で囲む)"
                )
        one_pick(rows, "table.rows", "hi")
        if t.get("heat") and not any(
            is_num(re.sub(r"[^0-9.,\-]", "", str(c))) for r in rows for c in (r.get("cells") or [])
        ):
            errs.append("table.heat は数の升がある表で使う")
        if any(r.get("so") for r in rows) and not is_text(t.get("so")):
            warns.append("table.so(右端の列の見出し。例 言えること)がない")
        if any(
            str(c).strip() in tuple("◎○△×") for r in rows for c in (r.get("cells") or []) if c
        ) and not any(m in str(sl.get("note")) for m in "◎○△×"):
            warns.append(
                "table に ◎○△× があるが、note に印の意味がない(例 ◎ 1か月以内に効果が出る)"
            )
    elif kind == "waterfall":
        xs = items(sl.get("waterfall"), "waterfall", 3, 8, text=("text",))
        total = 0
        for i, x in enumerate(xs):
            v = x.get("value")
            if v is not None and not is_num(v) or v is None and (i == 0 or not x.get("total")):
                errs.append(f"waterfall の {i + 1} 個目の value が数でない")
                break
            if i and x.get("total"):
                if v is not None and abs(num(v) - total) > 1e-6:
                    errs.append(
                        f"waterfall の {i + 1} 個目「{x.get('label')}」の value が {v} だが、ここまでの増減を足すと {total:g} になる(素材で確かめる)"
                    )
            else:
                total += num(v)
            if total < 0:
                errs.append(f"waterfall の {i + 1} 個目で合計が 0 を下回る(この型では描けない)")
                break
        one_pick(xs, "waterfall", "hi")
        check_target(sl.get("target"), "target")
    elif kind == "line":
        ln = sl.get("line") if isinstance(sl.get("line"), dict) else {}
        x = ln.get("x")
        if not isinstance(x, list) or not 2 <= len(x) <= 24 or not all(is_text(v) for v in x):
            errs.append("line に x(時期のリスト。2〜24 個)がない")
            x = []
        elif len(x) > 12:
            warns.append(f"line の x が {len(x)} 個(目安 12 個まで。横の文字が重なる)")
        ss = items(ln.get("series"), "line.series", 1, 4, text=())
        for i, s in enumerate(ss):
            v = s.get("values")
            if (
                not isinstance(v, list)
                or len(v) != len(x)
                or not all(n is None or is_num(n) for n in v)
                or all(n is None for n in v)
            ):
                errs.append(
                    f"line.series の {i + 1} 個目の values が、x と同じ {len(x)} 個の数のリストになっていない(ない値は null)"
                )
            elif (
                ln.get("min") is not None
                and is_num(ln["min"])
                and any(num(n) < num(ln["min"]) for n in v if n is not None)
                or ln.get("min") is None
                and any(num(n) < 0 for n in v if n is not None)
            ):
                errs.append(
                    f"line.series の {i + 1} 個目に、縦軸の下端(line.min。既定 0)より小さい値がある"
                )
        one_pick(ss, "line.series", "hi")
        check_target(ln.get("target"), "line.target")
        names, sp = [str(v) for v in x], ln.get("span")
        if ln.get("min") is not None and not is_num(ln["min"]):
            errs.append("line.min が数でない")
        if ln.get("plan_from") is not None and str(ln["plan_from"]) not in names:
            errs.append(f"line.plan_from の「{ln['plan_from']}」が x にない")
        if sp is not None and (
            not isinstance(sp, dict)
            or not is_text(sp.get("label"))
            or str(sp.get("from")) not in names
            or str(sp.get("to")) not in names
            or names.index(str(sp["from"])) >= names.index(str(sp["to"]))
        ):
            errs.append("line.span には label と、x にある from・to(from が先)を書く")
        co = ln.get("callout")
        if co is not None:
            target = (
                [
                    s
                    for s in ss
                    if isinstance(co, dict) and str(s.get("label")) == str(co.get("series"))
                ]
                or [s for s in ss if s.get("hi")]
                or ss
            )
            if (
                not isinstance(co, dict)
                or not is_text(co.get("text"))
                or str(co.get("x")) not in names
            ):
                errs.append("line.callout には text(24 字まで)と、x にある時期の x を書く")
            elif co.get("series") is not None and str(co["series"]) not in [
                str(s.get("label")) for s in ss
            ]:
                errs.append(f"line.callout.series の「{co['series']}」が series にない")
            elif (
                target
                and isinstance(target[0].get("values"), list)
                and len(target[0]["values"]) == len(x)
                and target[0]["values"][names.index(str(co["x"]))] is None
            ):
                errs.append("line.callout が指す時期に値がない")
    elif kind == "roadmap":
        r = sl.get("roadmap") if isinstance(sl.get("roadmap"), dict) else {}
        ps = [str(p) for p in r["periods"]] if isinstance(r.get("periods"), list) else []
        if not 2 <= len(ps) <= 12 or len(set(ps)) != len(ps):
            errs.append("roadmap.periods は、重ならない時期の名前を 2〜12 個")
        if r.get("now") is not None and str(r["now"]) not in ps:
            errs.append(f"roadmap.now の「{r['now']}」が periods にない")
        rows, picks = items(r.get("rows"), "roadmap.rows", 1, 6), []
        for i, row in enumerate(rows):
            used = set()
            its = items(row.get("items"), f"roadmap.rows の {i + 1} 個目の items", 1, 6)
            picks += its
            for it in its:
                a, z = str(it.get("from")), str(it.get("to", it.get("from")))
                if a not in ps or z not in ps or ps.index(a) > ps.index(z):
                    errs.append(
                        f"roadmap の「{it.get('label')}」の from・to が periods にない(from が先)"
                    )
                    continue
                cells = set(range(ps.index(a), ps.index(z) + 1))
                if used & cells:
                    errs.append(
                        f"roadmap の「{it.get('label')}」が、同じ行の別の項目と時期が重なっている(行を分ける)"
                    )
                used |= cells
        one_pick(picks, "roadmap の items", "hi")
    elif kind == "plot":
        p = sl.get("plot") if isinstance(sl.get("plot"), dict) else {}
        z, rng = p.get("zone"), {}
        pts = items(p.get("points"), "plot.points", 2, 8)
        for ax in ("x", "y"):
            a = p.get(ax)
            if (
                not isinstance(a, dict)
                or not is_text(a.get("label"))
                or any(a.get(k) is not None and not is_num(a[k]) for k in ("min", "max"))
            ):
                errs.append(f"plot.{ax} に label(軸の名前)がない、または min・max が数でない")
                continue
            if not all(is_num(q.get(ax)) for q in pts):
                errs.append(f"plot.points の {ax} が数でない項目がある")
                continue
            rng = [num(q[ax]) for q in pts]
            if z is not None:
                if (
                    not isinstance(z, dict)
                    or not is_text(z.get("label"))
                    or not isinstance(z.get(ax), list)
                    or len(z[ax]) != 2
                    or not all(is_num(v) for v in z[ax])
                    or num(z[ax][0]) >= num(z[ax][1])
                ):
                    errs.append(f"plot.zone には label と、{ax}: [下端, 上端] を書く")
                    continue
                rng += [num(v) for v in z[ax]]
            if (
                min(rng) < num(a.get("min") or 0)
                or a.get("max") is not None
                and max(rng) > num(a["max"])
            ):
                errs.append(f"plot の {ax} に、軸の範囲(min の既定は 0)の外の値がある")
        one_pick(pts, "plot.points", "hi")
        if any(q.get("size") is not None for q in pts):
            if not all(is_num(q.get("size")) and num(q["size"]) > 0 for q in pts):
                errs.append("plot.points の size は、書くなら全部の点に正の数で書く")
            elif "円" not in str(sl.get("note")):
                warns.append(
                    "plot に size があるが、note に円の大きさの意味がない(例 円の大きさは売上高)"
                )
        sp = p.get("split")
        if sp is not None:
            if not isinstance(sp, dict) or not is_num(sp.get("x")) or not is_num(sp.get("y")):
                errs.append("plot.split には x と y(分ける位置の数)を書く")
            elif sp.get("names") is not None and (
                not isinstance(sp["names"], list)
                or len(sp["names"]) != 4
                or not all(is_text(q) for q in sp["names"])
            ):
                errs.append("plot.split.names はちょうど 4 個(左上・右上・左下・右下の順)")
    elif kind == "voices":
        v = sl.get("voices") if isinstance(sl.get("voices"), dict) else {}
        for i, x in enumerate(items(v.get("stats"), "voices.stats", 1, 2, text=("note",))):
            if not is_text(x.get("value")):
                errs.append(f"voices.stats の {i + 1} 個目に value(大きく出す数字)がない")
        for i, x in enumerate(
            items(v.get("quotes"), "voices.quotes", 1, 3, key="text", text=("who", "key"))
        ):
            if x.get("tone") not in (None, "good", "bad"):
                errs.append(f"voices.quotes の {i + 1} 個目の tone は good / bad のどちらか")
    elif kind == "board":
        b = sl.get("board") if isinstance(sl.get("board"), dict) else {}
        cells = items(b.get("cells"), "board.cells", 2, 9)
        want = {"canvas": 9, "forces": 5}
        if b.get("layout") not in (None, *want):
            errs.append("board.layout は canvas / forces のどちらか(省くと数に合わせた升目)")
        elif b.get("layout") and len(cells) != want[b["layout"]]:
            errs.append(f"board の {b['layout']} は cells がちょうど {want[b['layout']]} 個")
        elif not b.get("layout") and len(cells) > 6:
            warns.append(f"board.cells が {len(cells)} 個(layout なしは 6 個まで)")
        for i, c in enumerate(cells):
            if c.get("items") is not None and (
                not isinstance(c["items"], list) or not all(is_text(q) for q in c["items"])
            ):
                errs.append(f"board.cells の {i + 1} 個目の items が文字列のリストになっていない")
        one_pick(cells, "board.cells", "hi")
    elif kind == "funnel":
        xs = items(sl.get("funnel"), "funnel", 3, 6, text=("detail", "text"))
        if not all(is_num(x.get("value")) and num(x["value"]) >= 0 for x in xs):
            errs.append("funnel の value は 0 以上の数で書く")
        elif any(num(a["value"]) < num(b["value"]) for a, b in itertools.pairwise(xs)):
            errs.append("funnel の value が途中で増えている(上から減っていく量だけを描ける)")
        one_pick(xs, "funnel", "hi")
    elif kind == "stack":
        st = sl.get("stack") if isinstance(sl.get("stack"), dict) else {}
        names = st.get("series")
        if (
            not isinstance(names, list)
            or not names
            or not all(is_text(q) for q in names)
            or len({str(q) for q in names}) != len(names)
        ):
            errs.append("stack に series(積む項目の、重ならない名前のリスト)がない")
            names = []
        elif len(names) > 5:
            warns.append(
                f"stack の series が {len(names)} 個(目安 5 個まで。残りは「その他」にまとめる)"
            )
        if st.get("hi") is not None and str(st["hi"]) not in [str(q) for q in names]:
            errs.append(f"stack.hi の「{st['hi']}」が series にない")
        bs = items(st.get("bars"), "stack.bars", 2, 8)
        for i, b in enumerate(bs):
            v = b.get("values")
            if (
                not isinstance(v, list)
                or len(v) != len(names)
                or not all(q is None or is_num(q) and num(q) >= 0 for q in v)
            ):
                errs.append(
                    f"stack.bars の {i + 1} 個目の values が、series と同じ {len(names)} 個の 0 以上の数のリストになっていない"
                )
        if any(b.get("width") is not None for b in bs) and not all(
            is_num(b.get("width")) and num(b["width"]) > 0 for b in bs
        ):
            errs.append("stack.bars の width は、書くなら全部の棒に正の数で書く")
    elif kind == "combo":
        c = sl.get("combo") if isinstance(sl.get("combo"), dict) else {}
        names = [str(q) for q in c["x"]] if isinstance(c.get("x"), list) else []
        if not 2 <= len(names) <= 12 or len(set(names)) != len(names):
            errs.append("combo.x は、重ならない名前を 2〜12 個")
        for k in ("bars", "line"):
            q = c.get(k)
            q = q if isinstance(q, dict) else {}
            v = q.get("values")
            if (
                not is_text(q.get("label"))
                or not isinstance(v, list)
                or len(v) != len(names)
                or not all(
                    is_num(n) and num(n) >= 0 if k == "bars" else n is None or is_num(n) for n in v
                )
                or all(n is None for n in v)
            ):
                errs.append(
                    f"combo.{k} には label と、x と同じ {len(names)} 個の数の values を書く"
                    + ("(0 以上)" if k == "bars" else "(ない値は null)")
                )
        for k in ("hi", "plan_from"):
            if c.get(k) is not None and str(c[k]) not in names:
                errs.append(f"combo.{k} の「{c[k]}」が x にない")
    elif kind == "tornado":
        t = sl.get("tornado") if isinstance(sl.get("tornado"), dict) else {}
        if not isinstance(t.get("base"), dict):
            errs.append("tornado に base(基準の結果の label と value)がない")
        check_target(t.get("base"), "tornado.base")
        xs = items(t.get("items"), "tornado.items", 2, 7)
        if not all(is_num(x.get(k)) for x in xs for k in ("low", "high")):
            errs.append("tornado.items の low と high には、前提を動かしたときの結果の数を書く")
        elif not errs:
            base, w = num(t["base"]["value"]), [abs(num(x["high"]) - num(x["low"])) for x in xs]
            if any(
                not min(num(x["low"]), num(x["high"])) <= base <= max(num(x["low"]), num(x["high"]))
                for x in xs
            ):
                errs.append(
                    "tornado.items に、low と high の間に基準の値(base)が入らない項目がある"
                )
            if w != sorted(w, reverse=True):
                warns.append("tornado.items が、振れ幅の大きい順に並んでいない")
        one_pick(xs, "tornado.items", "hi")
    elif kind == "lanes":
        l = sl.get("lanes") if isinstance(sl.get("lanes"), dict) else {}
        names = l.get("lanes")
        if (
            not isinstance(names, list)
            or not 2 <= len(names) <= 5
            or not all(is_text(q) for q in names)
        ):
            errs.append("lanes.lanes は、担当の名前を 2〜5 個")
            names = []
        ss = items(l.get("steps"), "lanes.steps", 3, 7)
        for s in ss:
            if names and str(s.get("lane")) not in [str(q) for q in names]:
                errs.append(f"lanes.steps の「{s.get('label')}」の lane が lanes.lanes にない")
        one_pick(ss, "lanes.steps", "hi")
    elif kind == "branch":
        b = sl.get("branch") if isinstance(sl.get("branch"), dict) else {}
        if not is_text(b.get("question")):
            errs.append("branch に question(何を判断するか)がない")
        os = items(b.get("options"), "branch.options", 2, 4, text=("detail", "when"))
        if not all(is_text(o.get("when")) for o in os):
            errs.append(
                "branch.options に when(その行き先になる条件)がない項目がある(はい・いいえは引用符で囲む)"
            )
        one_pick(os, "branch.options", "hi")
    elif kind == "marks":
        m = sl.get("marks") if isinstance(sl.get("marks"), dict) else {}
        if not is_text(m.get("image")):
            errs.append("marks に image(digest/ からの相対パス)がない")
        xs = items(m.get("items"), "marks.items", 1, 5)
        for i, x in enumerate(xs):
            if (
                not all(
                    isinstance(x.get(k), (int, float)) and not isinstance(x.get(k), bool)
                    for k in "xywh"
                )
                or min(x["x"], x["y"]) < 0
                or min(x["w"], x["h"]) <= 0
                or x["x"] + x["w"] > 100
                or x["y"] + x["h"] > 100
            ):
                errs.append(
                    f"marks.items の {i + 1} 個目の x・y・w・h は、画像の左上からの % の数で書く(画像の外に出さない)"
                )
        one_pick(xs, "marks.items", "hi")
        if not sl.get("note"):
            warns.append("marks に note(画像の出典)がない")
    return errs, warns


def icon_refs(data, path, decorative):
    if isinstance(data, list):
        for i, item in enumerate(data):
            yield from icon_refs(item, f"{path}[{i}]", decorative)
    elif isinstance(data, dict):
        for key, value in data.items():
            where = f"{path}.{key}"
            if key == "icon" and value:
                yield where, value
            elif key == "icons" or (decorative and key in ("deco", "face")):
                if isinstance(value, list):
                    for i, name in enumerate(value[:1] if key == "face" else value):
                        yield f"{where}[{i}]", name
                elif value is not None:
                    raise ValueError(f"{where} はイラスト名のリストで指定する")
            else:
                yield from icon_refs(value, where, decorative)


def check_icons(ep, episode, cuts):
    # JS で組み立てる追加名も含め、描画側と同じ登録表を見る
    script = next(
        (
            ep.style_dir / name
            for name in ("pict.js", "doodle.js", "mono.js", "pop.js")
            if (ep.style_dir / name).is_file()
        ),
        None,
    )
    if not script:
        return []
    refs = list(icon_refs(episode, "episode.yaml", script.name != "pict.js"))
    refs.extend(icon_refs(cuts, "cuts.yaml", False))
    if not refs:
        return []
    extra = icon_source(ep)
    p, b, pg = browser()
    try:
        pg.context.set_offline(True)
        source = script.read_text(encoding="utf-8")
        if extra.exists():
            source += "\n;\n" + extra.read_text(encoding="utf-8")
        names = pg.evaluate(
            "() => {\n"
            + source
            + "\n;return Object.keys(ICONS).filter(k => typeof ICONS[k] === 'function'); }"
        )
    except Exception as exc:  # noqa: BLE001 Playwright の失敗は種類を問わず検査の結果にする
        return [f"{script.name} / {extra.name} のイラスト名を読み取れない: {exc}"]
    finally:
        b.close()
        p.stop()
    return [
        f"{where}: イラスト「{name}」は {ep.cfg['style']} と {extra.name} に未登録"
        for where, name in refs
        if name not in names
    ]


def check_texts(ep, narration=True) -> tuple[list, list]:
    """episode.yaml / cuts.yaml / narration.md の誤りを集める。(エラー一覧, 警告一覧) を返す。
    ビルドで止まる誤り(YAML が読めない、章番号の不一致)と、できあがりがおかしくなる誤り(字幕が区間の外、原稿の見出し漏れ)を、ビルド前に出す。
    narration=False なら原稿を見ない(原稿を書く前の絵コンテ用)"""
    errs, warns = [], []

    def load(name):
        f = ep.digest / name
        if not f.exists():
            errs.append(f"{name} がない")
            return None
        try:
            return yaml.safe_load(f.read_text(encoding="utf-8"))
        except yaml.YAMLError as ex:
            m = getattr(ex, "problem_mark", None)
            where = f" {m.line + 1} 行目" if m else ""
            errs.append(
                f"{name}{where}: YAML として読めない({getattr(ex, 'problem', ex)})。「: 」や「 #」を含む文は引用符で囲む"
            )
            return None

    e, cuts = load("episode.yaml"), load("cuts.yaml")
    if e is None or cuts is None:
        return errs, warns
    council = ep.cfg["genre"] == "council"
    if council:
        if not isinstance(ep.cfg["credit"], str) or not ep.cfg["credit"].strip():
            errs.append("council では digesta.md の credit に映像の出典が必要")
        if not e.get("outro") or not ep.card_on("outro"):
            errs.append(
                "council では episode.yaml の outro が必要(全画面では full_cards にも outro を含める)"
            )
    chapters = e.get("chapters") or []
    if not chapters:
        errs.append("episode.yaml: chapters がない")
    for i, ch in enumerate(chapters, 1):
        if ch.get("color") not in CHAPTER_COLORS:
            errs.append(f"episode.yaml: {i}章の color が不正({ch.get('color')})")
        if len(str(ch.get("title", ""))) > 20 and not ch.get("sub"):
            warns.append(
                f"episode.yaml: {i}章の title が長い({len(str(ch.get('title')))}字)。短い呼び名を title に、正式名を sub に"
            )
    summary = e.get("summary")
    if ep.compact and not summary:
        warns.append(
            "episode.yaml: compact では章ごとのまとめが出ない。全体のまとめを summary に書く"
        )
    if ep.compact and summary:
        cards_html = (ep.style_dir / "cards.html").read_text(encoding="utf-8")
        if "EP.summary" not in cards_html:
            errs.append(
                f"スタイル {ep.cfg['style']} の cards.html が全体のまとめに対応していない(references/styles.md の cards.html)"
            )
    for where, c in [(f"{i}章", ch) for i, ch in enumerate(chapters, 1)] + [
        ("全体", summary or {})
    ]:
        for r in c.get("recap") or []:
            t = re.sub(r"<[^>]+>", "", str(r.get("text", "")))
            if len(t) > 24:
                warns.append(
                    f"episode.yaml: {where}のまとめ「{t[:12]}…」が長い({len(t)}字。目安 22 字)"
                )
            if " #" in str(r.get("text", "")) or " #" in str(r.get("sub", "")):
                warns.append(
                    f"episode.yaml: {where}のまとめに「 #」がある。引用符で囲んでいないと、そこから後ろが消える"
                )
        if len(c.get("recap") or []) > 3:
            warns.append(f"episode.yaml: {where}のまとめが {len(c['recap'])} 項目(3 項目まで)")
    roles = ((e.get("outro") or {}).get("board") or {}).get("roles") or []
    if len(roles) > 2:
        names = "、".join(str(r.get("name", "")) for r in roles[2:])
        warns.append(
            f"episode.yaml: outro の roles が {len(roles)} つ(2 つまで)。3 つ目以降({names})は表示されない。担当ごとにまとめて 2 つに収め、残りは text に書く"
        )
    cut_ch = [int(c.get("chapter", 0)) for c in (cuts if isinstance(cuts, list) else [])]
    for n in cut_ch:
        if n < 1 or n > len(chapters):
            errs.append(f"cuts.yaml: chapter {n} は episode.yaml にない(章は {len(chapters)} つ)")
    for i in range(1, len(chapters) + 1):
        if i not in cut_ch:
            warns.append(
                f"cuts.yaml: {i}章の切り抜きがない({'章が動画に出ない' if ep.compact else 'カードだけの章になる'})"
            )
    speakers = ep.cfg["speakers"] or {}
    if speakers and (video := ep.media(VIDEO_EXT, required=False)):
        errs += [f"digesta.md: {x}" for x in check_speakers(speakers, frame_size(video))]
    wins = windows(ep.work) if ep.karaoke else []
    for c in cuts if isinstance(cuts, list) else []:
        n = c.get("chapter")
        for k, t in enumerate(c.get("topics") or []):
            try:
                if council and ("fx" in t or any("fx" in cl for cl in t.get("clips") or [])):
                    errs.append(
                        f"cuts.yaml: {n}章「{t.get('title')}」: council では話題・clip の fx は使用不可"
                    )
                check_effects(ep, t)
                for pos, _, item in overlays(ep, t, warns):
                    if ep.compact and ep.wide and k == 0 and pos < BAND_AT + BAND_SEC:
                        warns.append(
                            f"cuts.yaml: {n}章「{t.get('title')}」の {item['at']}秒の重ね表示が、冒頭 {BAND_AT + BAND_SEC:g} 秒の章の帯と重なるかもしれない。後ろへずらす"
                        )
                    if council and item["kind"] == "telop" and item["style"] == "quote":
                        at = float(item["at"])
                        clip = next(
                            cl for cl in t["clips"] if float(cl["start"]) <= at < float(cl["end"])
                        )
                        if not any(
                            float(a) <= at < float(b) and str(item["text"]) in str(text)
                            for a, b, text in clip.get("subs") or []
                        ):
                            warns.append(
                                f"council: {at}秒の quote「{item['text']}」がその時刻の字幕にない"
                            )
            except (ValueError, KeyError, TypeError) as exc:
                errs.append(f"cuts.yaml: {n}章「{t.get('title')}」: {exc}")
            if len(str(t.get("title", ""))) > 14:
                warns.append(f"cuts.yaml: {n}章「{t.get('title')}」の題名が長い(目安 12 字)")
            if not t.get("clips") and not t.get("slide") and not t.get("slides"):
                errs.append(
                    f"cuts.yaml: {n}章「{t.get('title')}」に clips も slide も slides もない"
                )
            if sum(bool(t.get(k)) for k in ("clips", "slide", "slides")) > 1:
                errs.append(
                    f"cuts.yaml: {n}章「{t.get('title')}」に clips / slide / slides が2つ以上ある(どれか1つ)"
                )
            if t.get("slides") is not None and not isinstance(t.get("slides"), list):
                errs.append(f"cuts.yaml: {n}章「{t.get('title')}」の slides がリストになっていない")
            for j, sl in enumerate(
                t.get("slides") or [] if isinstance(t.get("slides"), list) else []
            ):
                where = f"cuts.yaml: {n}章「{t.get('title')}」の slides の {j + 1} 枚目"
                if not isinstance(sl, dict):
                    errs.append(f"{where}が辞書になっていない")
                    continue
                kind = sl.get("kind", "text")
                if kind not in SLIDE_KINDS:
                    errs.append(
                        f"{where}: kind は {' / '.join(SLIDE_KINDS)} のどれか(いまは {kind!r})"
                    )
                    continue
                if kind == "text" and not (sl.get("heading") or sl.get("points")):
                    errs.append(f"{where}: text に heading も points もない")
                if kind in ("shot", "image"):
                    if not sl.get("image"):
                        errs.append(f"{where}: {kind} に image(digest/ からの相対パス)がない")
                    elif not (ep.digest / str(sl["image"])).exists():
                        errs.append(f"{where}: 画像 digest/{sl['image']} がない")
                if kind == "shot" and not sl.get("url"):
                    errs.append(f"{where}: shot に url がない")
                if kind == "image" and not (sl.get("source") or sl.get("credit")):
                    warns.append(f"{where}: image に source(出典)がない。記事の画像なら出典を書く")
                if kind in DIAGRAM_KINDS:
                    de, dw = check_diagram(sl)
                    errs += [f"{where}: {x}" for x in de]
                    warns += [f"{where}: {x}" for x in dw]
                    if (
                        kind == "marks"
                        and not de
                        and not (ep.digest / str(sl["marks"]["image"])).exists()
                    ):
                        errs.append(f"{where}: 画像 digest/{sl['marks']['image']} がない")
                if kind == "html":
                    if not sl.get("html"):
                        errs.append(f"{where}: html に html(digest/ からの相対パス)がない")
                    elif not (ep.digest / str(sl["html"])).exists():
                        errs.append(f"{where}: digest/{sl['html']} がない")
                bad = [
                    k
                    for k in (
                        "label",
                        "heading",
                        "note",
                        "caption",
                        "source",
                        "title",
                        "meta",
                        "url",
                    )
                    if sl.get(k) is not None and not isinstance(sl[k], (str, int, float))
                ]
                bad += [
                    f"points の {i + 1} 個目"
                    for i, p_ in enumerate(sl.get("points") or [])
                    if not isinstance(p_, (str, int, float))
                ]
                if bad:
                    errs.append(
                        f"{where}: {'、'.join(bad)} が文字列でない(「: 」を含むなら引用符で囲む)"
                    )
            if t.get("clips") and ep.media(VIDEO_EXT, required=False) is None:
                errs.append(
                    f"cuts.yaml: {n}章「{t.get('title')}」に clips があるが、録画がない(録画がないなら slide で書く)"
                )
            sl = t.get("slide")
            if isinstance(sl, dict) and sl.get("kind") in DIAGRAM_KINDS:
                de, dw = check_diagram(sl)
                where = f"cuts.yaml: {n}章「{t.get('title')}」の slide"
                errs += [f"{where}: {x}" for x in de]
                warns += [f"{where}: {x}" for x in dw]
            elif sl is not None and (
                not isinstance(sl, dict) or not (sl.get("heading") or sl.get("points"))
            ):
                errs.append(
                    f"cuts.yaml: {n}章「{t.get('title')}」の slide に heading も points もない"
                )
            if isinstance(sl, dict):
                # 「CS国営側: 〜」のように「: 」を含む行を引用符なしで書くと YAML の辞書になり、スライドに [object Object] と出る
                pts = sl.get("points") or []
                bad = [
                    k
                    for k in ("label", "heading", "note")
                    if sl.get(k) is not None and not isinstance(sl[k], (str, int, float))
                ]
                bad += [
                    f"points の {i + 1} 個目"
                    for i, p in enumerate(pts if isinstance(pts, list) else [pts])
                    if not isinstance(p, (str, int, float))
                ]
                if not isinstance(pts, list):
                    errs.append(
                        f"cuts.yaml: {n}章「{t.get('title')}」の slide.points が箇条書き(リスト)になっていない"
                    )
                if bad:
                    errs.append(
                        f"cuts.yaml: {n}章「{t.get('title')}」の slide の {'、'.join(bad)} が文字列でない(「: 」を含むなら引用符で囲む)"
                    )
            plain, spans = [], []  # karaoke で光らせられない字幕と、その clip の区間
            for cl in t.get("clips") or []:
                try:
                    a0, b0 = float(cl["start"]), float(cl["end"])
                except (KeyError, TypeError, ValueError):
                    errs.append(f"cuts.yaml: {n}章「{t.get('title')}」の clip に start/end がない")
                    continue
                if b0 <= a0:
                    errs.append(
                        f"cuts.yaml: {n}章「{t.get('title')}」の clip {a0}-{b0} は end が start 以下"
                    )
                if "follow" in cl:
                    fe, fw = check_follow(cl, speakers)
                    errs += [f"cuts.yaml: {n}章「{t.get('title')}」の {x}" for x in fe]
                    warns += [
                        f"cuts.yaml: {n}章「{t.get('title')}」の clip {a0}-{b0} で{x}" for x in fw
                    ]
                prev = a0
                for sub in cl.get("subs") or []:
                    if not (isinstance(sub, list) and len(sub) == 3):
                        errs.append(
                            f"cuts.yaml: {n}章「{t.get('title')}」の字幕 {sub!r} は [開始, 終了, 文] の形でない"
                        )
                        continue
                    sa, sb, txt = float(sub[0]), float(sub[1]), str(sub[2])
                    if sa < a0 - 0.05 or sb > b0 + 0.05:
                        errs.append(
                            f"cuts.yaml: {n}章「{t.get('title')}」の字幕「{txt[:14]}…」({sa}-{sb})が clip {a0}-{b0} の外"
                        )
                    if sa < prev - 0.05:
                        warns.append(
                            f"cuts.yaml: {n}章「{t.get('title')}」の字幕「{txt[:14]}…」の時刻が前の字幕より前"
                        )
                    prev = sb
                    if ep.karaoke and align_best(txt, wins, sa, sb) is None:
                        plain.append(f"{sa:g}秒「{txt[:14]}…」")
                        spans.append(f"{math.floor(a0)}-{math.ceil(b0)}")
                    for line in txt.split("\\N"):
                        if len(line) > 30:
                            warns.append(
                                f"cuts.yaml: {n}章 字幕「{line[:14]}…」の 1 行が {len(line)} 字(目安 28 字)"
                            )
                    if txt.count("\\N") > 1:
                        warns.append(f"cuts.yaml: {n}章 字幕「{txt[:14]}…」が 3 行以上")
            if plain:
                warns.append(
                    f"cuts.yaml: {n}章「{t.get('title')}」に karaoke で光らせられない字幕が {len(plain)} 件ある({'、'.join(plain)})。"
                    f"語の時刻がなければ asr.py windows <会議> {' '.join(dict.fromkeys(spans))} --asr で起こす。話した言葉と違う文(要約など)なら、このままでよい"
                )
    cards = ep.narration()[0] if narration else {}
    want = (["opening"] if ep.card_on("opening") else []) + [
        x
        for i in range(1, len(chapters) + 1)
        for x in (
            ([f"ch{i}"] if ep.card_on("chapter") else [])
            + ([f"recap{i}"] if (chapters[i - 1].get("recap") and ep.card_on("recap")) else [])
        )
    ]
    for c in cuts if isinstance(cuts, list) else []:
        want += [
            slide_name(int(c.get("chapter", 0)), i, s_)
            for i, t in enumerate(c.get("topics") or [])
            if isinstance(t, dict)
            for s_, _ in (topic_slides(t) if not t.get("clips") else [])
        ]
    want += ["summary"] if e.get("summary") and ep.card_on("summary") else []
    want += ["ending"] if e.get("ending") and ep.card_on("ending") else []
    want += ["outro"] if e.get("outro") and ep.card_on("outro") else []
    if ep.full:
        for c in cuts if isinstance(cuts, list) else []:
            for t in c.get("topics") or []:
                if isinstance(t, dict) and t.get("clips"):
                    errs.append(
                        f"cuts.yaml: {c.get('chapter')}章「{t.get('title')}」に clips がある。layout: full は録画のない話題(slide / slides)だけ"
                    )
    for w in want if narration else []:
        if w not in cards:
            warns.append(f"narration.md: 「## {w}」がない(このカードは無音になる)")
    for c in cards:
        if c not in want:
            warns.append(f"narration.md: 「## {c}」に対応するカードがない(読まれない)")
    if not errs:  # 形の誤りがあると筋は読み取れない
        warns += check_story(ep, ep.cuts())
    try:
        errs.extend(check_icons(ep, e, cuts))
    except ValueError as exc:
        errs.append(str(exc))
    return errs, warns


def cmd_plan(ep, a):
    """ビルド前の検査と尺の見積もり。ビルドは 10〜20 分かかるので、尺の調整はこの数字を見てから"""
    ep.need_digest()
    errs, warns = check_texts(ep)
    report(errs, warns, "video を実行する")
    e, cuts, (cards, yomi) = ep.episode(), ep.cuts(), ep.narration()
    # 声の長さは、いまの設定の速さで測る。声がまだない(原稿や声を変えた)ものは文字数から
    secs = {
        name: voice_sec(ep, name, apply_yomi(text, yomi)) or len(text) / ep.cps + 0.4 / ep.speed
        for name, text in cards.items()
    }
    ready = {name for name, text in cards.items() if voice_ready(ep, name, apply_yomi(text, yomi))}

    def card_len(name, tail):
        return (
            0.5 + secs.get(name, 5.0) + tail + 0.7,
            "" if name in ready else "*",
        )  # 0.5 は声の前の間、0.7 はアニメーションの余り(実測の平均)

    total, talk, rows = 0.0, 0.0, []

    def add(name, d, how=""):
        nonlocal total
        rows.append(f"  {ts(total):>8}  {name:<10} {d:5.1f}s{how}")
        total += d

    if ep.card_on("opening"):
        add("opening", *card_len("opening", 0.7))
    for ch in e["chapters"]:
        n = ch["n"]
        if ep.card_on("chapter"):
            add(f"ch{n}", *card_len(f"ch{n}", 0.7))
        for t, topic in enumerate(cuts.get(n, [])):
            sls = topic_slides(topic)
            if sls:
                for k, (s_, sl) in enumerate(sls):
                    first, last = k == 0, k == len(sls) - 1
                    nm = slide_name(n, t, s_)
                    _, _, d = slide_timing(ep, nm, cards, first, last, secs.get(nm))
                    how = "" if nm in ready else "*"
                    add(slide_seg_name(n, t, s_), d, how + " " + sl.get("kind", "text"))
                    talk += d
                continue
            d, top = max(off + length for _, _, off, length, _ in timeline(topic)), total
            add(f"t{n}{t}", d)
            rows += [
                f"  {ts(top + pos):>8}    録画 {at:g} 秒から {who}"
                for turns in switches(topic)
                for pos, at, who in turns
            ]
            talk += d
        if ch.get("recap") and ep.card_on("recap"):
            add(f"recap{n}", *card_len(f"recap{n}", 0.8))
    if e.get("summary") and ep.card_on("summary"):
        add("summary", *card_len("summary", 0.8))
    if e.get("ending") and ep.card_on("ending"):
        if ep.image("1920").exists():
            add("ending", *card_len("ending", 1.5))
        else:
            print(
                "注意: グラレコ画像がまだないので、ending カードは入らない(先に image を実行する)"
            )
    if e.get("outro") and ep.card_on("outro"):
        add("outro", *card_len("outro", 3.0))
    print("\n".join(rows))
    if heads := headings(cuts):
        print("見出しの列(続けて読んで、話が飛ばないか確かめる):")
        print("\n".join(heads))
    print(
        f"見積もり: 全体 {ts(total)}(本編 {ts(talk)}、カード {ts(total - talk)})。* は音声未生成のため文字数からの推定(±15%)"
    )
    print(
        f"ナレーション: {ep.speed:g} 倍速、原稿 {sum(map(len, cards.values()))} 字(1 分で約 {ep.cps * 60:.0f} 字)"
    )
    if a.minutes:
        gap = a.minutes * 60 - total
        print(
            f"目標 {ts(a.minutes * 60)} との差: "
            + (
                "ほぼ同じ"
                if abs(gap) < a.minutes * 60 * 0.05
                else f"{ts(abs(gap))} {'短い' if gap > 0 else '長い'}(原稿なら約 {abs(gap) * ep.cps:.0f} 字を{'足す' if gap > 0 else '削る'})"
            )
        )
    if warns:
        print(f"注意 {len(warns)} 件(上に表示)。誤りはなし。video を実行できる")
    else:
        print("誤り・注意なし。video を実行できる")
