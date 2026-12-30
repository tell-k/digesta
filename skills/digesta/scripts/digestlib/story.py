"""スライドの筋の検査(見出し・型の並び・出どころ)と、音声なしで全スライドを見渡す絵コンテ(storyboard)"""

import json
import re
import shutil

from .common import die
from .slides import DIAGRAM_KINDS, render_slide, slide_name, slide_timing, topic_slides

DATA_KINDS = (
    "bars",
    "share",
    "stats",
    "table",
    "waterfall",
    "line",
    "plot",
    "voices",
    "funnel",
    "stack",
    "combo",
    "tornado",
)  # 数字の出どころ(note)が要る型
TITLE_ONLY = r"(について|に関して|とは|まとめ|おさらい|ふりかえり)$"  # ひらがなで終わる題名


def plain(x):
    return re.sub(r"<[^>]+>|\s", "", str(x or ""))


def heading_issues(text):
    """言い切りの見出しになっていない点を一覧で返す。文の終わりの字と助詞だけで見分ける目安なので、誤りにはせず警告に使う"""
    t = plain(text).rstrip("。!！")
    out = []
    # 漢字・カタカナ・英数字で終わり、主題や主語の助詞もないものは題名とみなす(「開封率は57%」は言い切りとして通す)
    if re.search(TITLE_ONLY, t) or (
        re.search(r"[一-龥々ァ-ヶーA-Za-z0-9%％]$", t) and not re.search(r"[はがも](?=.)", t)
    ):
        out.append("題名だけになっている(何が言えるかを 1 文で言い切る)")
    if "。" in t:
        out.append("2 文に分かれている(1 文にまとめるか、片方を本文に移す)")
    if len(t) > 36:
        out.append(f"長い({len(t)} 字。目安 36 字)")
    return out


def story_slides(cuts):
    """cuts.yaml のスライドを出る順に [(見出し名, スライド)] で返す。切り抜きの話題は (None, None)"""
    out = []
    for n, topics in sorted(cuts.items()):
        for t, topic in enumerate(topics or []):
            sls = topic_slides(topic) if not topic.get("clips") else []
            out += [(slide_name(n, t, s), sl) for s, sl in sls] or [(None, None)]
    return out


def check_story(ep, cuts):
    """cuts.yaml のスライドの筋の警告。layout: full は短い言葉を見せる紹介動画なので、見出しの文型は見ない"""
    return check_slides(
        [(f"cuts.yaml: {name}", sl) for name, sl in story_slides(cuts)], heading=not ep.full
    )


def check_slides(slides, heading=True):
    """[(場所, スライド)] の筋の警告を一覧で返す"""
    warns, run, prev = [], 0, None
    for where, sl in slides:
        kind = sl.get("kind", "text") if sl is not None else None
        run = run + 1 if kind and kind == prev else 1
        prev = kind
        if sl is None:
            continue
        if run == 3 and kind in ("text", *DIAGRAM_KINDS):
            warns.append(f"{where}: {kind} が 3 枚続いている(中身の形に合う別の型がないか見直す)")
        head = sl.get("heading")
        if heading and kind in ("text", "image", "summary", "actions", *DIAGRAM_KINDS):
            if head:
                warns += [
                    f"{where} の見出し「{plain(head)[:16]}」: {x}" for x in heading_issues(head)
                ]
            elif kind != "image":
                warns.append(f"{where}: 見出しがない(その図で言えることを 1 文で書く)")
        if kind in DATA_KINDS and not sl.get("note"):
            warns.append(f"{where}: {kind} に note(数字の出どころと時点)がない")
        if re.search(r"［\s*］", json.dumps(sl, ensure_ascii=False, default=str)):
            warns.append(
                f"{where}: 空欄の［　］が残っている(素材で確かめて埋めるか、その項目を外す)"
            )
    return warns


def headings(cuts):
    """見出しの列。続けて読んで筋が通るかを確かめるために plan と storyboard が出す"""
    return [
        f"  {name:<8} {plain(sl.get('heading') or sl.get('title')) or '(見出しなし)'}"
        for name, sl in story_slides(cuts)
        if sl is not None
    ]


def cmd_storyboard(ep, a):
    """音声を作らずに全スライドの完成形を描き、work/storyboard_N.png に 12 枚ずつ並べる。
    ナレーションの合成とビルドの前に、全体の並び・図と見出しの対応・文字の大きさを見る"""
    from PIL import Image, ImageDraw, ImageFont

    from .browser import browser
    from .check import check_texts
    from .prepare import sync_lib

    ep.need_digest()
    errs, warns = check_texts(ep, narration=False)
    for x in warns:
        print("注意:", x)
    for x in errs:
        print("誤り:", x)
    if errs:
        die(f"{len(errs)} 件の誤りを直してから storyboard を実行する")
    e, cuts = ep.episode(), ep.cuts()
    items = [
        (n, t, s, sl)
        for n, topics in sorted(cuts.items())
        for t, topic in enumerate(topics or [])
        if not topic.get("clips")
        for s, sl in topic_slides(topic)
    ]
    if not items:
        die("スライド(slide / slides)の話題がない。切り抜きだけの動画は plan と frames で確かめる")
    print("見出しの列(続けて読んで、話が飛ばないか確かめる):")
    print("\n".join(headings(cuts)))
    libkey = sync_lib(ep)
    narr = ep.narration()[0] if (ep.digest / "narration.md").exists() else {}
    tmp = ep.work / "storyboard"  # video のキャッシュ(work/frames)とは分ける
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir()
    tiles = []
    p, b, _ = browser()
    try:
        for n, t, s, sl in items:
            name = slide_name(n, t, s)
            lead, nd, d = slide_timing(ep, name, narr, True, True)
            vis, _ = render_slide(
                ep,
                b,
                e,
                n,
                t,
                s,
                sl,
                d,
                libkey,
                tmp,
                True,
                lead,
                nd,
                narr.get(name, ""),
                still=True,
            )
            tiles.append(
                (
                    next(vis[1].glob("*.jpg")) if vis[0] == "seq" else vis[1],
                    f"{name}  {sl.get('kind', 'text')}",
                )
            )
    finally:
        b.close()
        p.stop()
    w, cols, cap = (360, 6, 30) if ep.portrait else (640, 3, 30)
    h = round(w * ep.slide_size[1] / ep.slide_size[0])
    font = ImageFont.load_default(20)
    for f in ep.work.glob("storyboard_*.png"):
        f.unlink()
    for k in range(0, len(tiles), 12):
        part = tiles[k : k + 12]
        sheet = Image.new(
            "RGB", (cols * (w + 12) + 12, -(-len(part) // cols) * (h + cap + 12) + 12), "#5b606b"
        )
        dr = ImageDraw.Draw(sheet)
        for i, (f, label) in enumerate(part):
            x, y = 12 + (i % cols) * (w + 12), 12 + (i // cols) * (h + cap + 12)
            dr.text((x, y + 2), label, fill="white", font=font)
            with Image.open(f) as im:
                sheet.paste(im.convert("RGB").resize((w, h), Image.LANCZOS), (x, y + cap))
        out = ep.work / f"storyboard_{k // 12 + 1}.png"
        sheet.save(out)
        print(f"{len(part)} 枚 → {out}")
    shutil.rmtree(tmp)
