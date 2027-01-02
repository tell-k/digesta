"""テロップとロワーサードが顔を隠さない位置を決める。範囲は (左, 上, 右, 下) で、画面に対する割合(0〜1)"""

import json
import math

from PIL import Image

from .common import SKILL, fresh, mark, run, sha

INK = 48  # これより不透明な所を、文字や板とみなす(0〜255)。柔らかい影は含めない
# 顔のまわりに空ける幅。顔の大きさに対する割合。検出される顔は額の途中から顎までなので、上は髪の分まで広げる
MARGIN, HAIR = 0.05, 0.4
# 検出される顔の上下のこの割合(額と顎の先)を除いた、目から口までは、必ず見えるようにする
EDGE = 0.15
# ずらす先の選び方の重み。話している人の顔を避けるのが最優先。ほかの顔は、少しの移動で済むなら避ける
LEAD, REST = 1000, 10
SIDE, TOP, BOTTOM = 0.02, 0.06, 0.98  # ずらす先の限界。上は話題名の分を空ける
ABOVE_SUBS = 0.83  # layout: wide で、2 行の字幕の上端の高さ
STEP = 0.01


def find_faces(ep, start, end, force):
    """区間の顔の位置と場面の切り替わり(faces.py の出力)"""
    script, span = SKILL / "scripts" / "faces.py", (f"{start:.3f}", f"{end:.3f}")
    out = ep.work / "faces" / f"{'-'.join(span)}.json"
    key = sha("faces", ep.video.stat().st_size, span, ep.fps, script.read_bytes())
    if force or not fresh(out, key):
        out.parent.mkdir(exist_ok=True)
        run(["uv", "run", script, ep.video, *span, ep.fps, out])
        mark(out, key)
    return json.loads(out.read_text(encoding="utf-8"))


def ink(fd, fps):
    """重ね表示のコマ(fd/*.png)で、文字と板が占める範囲。出そろった中ほどと、消え始める前のコマで測る。何もなければ None"""
    files = sorted(fd.glob("*.png"))
    boxes = []
    for f in {files[len(files) // 2], files[max(len(files) - 1 - round(0.35 * fps), 0)]}:
        with Image.open(f) as im:
            alpha = im.convert("RGBA").getchannel("A").point([0] * (INK + 1) + [255] * (255 - INK))
            if box := alpha.getbbox():
                boxes.append([v / im.size[i % 2] for i, v in enumerate(box)])
    if not boxes:
        return None
    left, top, right, bottom = zip(*boxes, strict=True)
    return min(left), min(top), max(right), max(bottom)


def on_screen(face, crop, size, area):
    """録画(大きさ size)の顔 (x, y, 幅, 高さ) が、crop を切り抜いて area に収めた画面のどこに映るか。画面の外なら None"""
    w, h, left, top = (*size, 0, 0) if crop == "full" else map(int, str(crop).split(":"))
    k = min(area[0] / w, area[1] / h)
    x = ((face[0] - left) * k + (area[0] - w * k) / 2) / area[0]
    y = ((face[1] - top) * k + (area[1] - h * k) / 2) / area[1]
    right, bottom = x + face[2] * k / area[0], y + face[3] * k / area[1]
    return (x, y, right, bottom) if right > 0 and bottom > 0 and x < 1 and y < 1 else None


def covered(box, others):
    """box が others に重なる面積の合計"""
    return sum(
        max(0, min(box[2], r) - max(box[0], x)) * max(0, min(box[3], b) - max(box[1], y))
        for x, y, r, b in others
    )


def nudge(box, leads, rest, bottom):
    """box を、話している人の顔(leads)に重ならない所へずらす量 (横, 縦) と、まだ顔が隠れるか。
    rest は、できれば避けるもの(ほかの人の顔と、同時に出る重ね表示)。leads に重ならなければ動かさない"""
    wide = [
        (x - (r - x) * MARGIN, y - (b - y) * HAIR, r + (r - x) * MARGIN, b + (b - y) * MARGIN)
        for x, y, r, b in leads
    ]
    cores = [(x, y + (b - y) * EDGE, r, b - (b - y) * EDGE) for x, y, r, b in leads]
    if not covered(box, wide):
        return (0, 0), False

    def steps(lo, hi):
        """lo〜hi の刻み。0(動かさない)は必ず含める"""
        return [i * STEP for i in range(min(0, -int(-lo / STEP)), max(0, int(hi / STEP)) + 1)]

    def moved(dx, dy):
        return box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy

    def cost(by):
        at = moved(*by)
        return covered(at, [*wide, *cores]) * LEAD + covered(at, rest) * REST + math.hypot(*by)

    def hidden(by):
        return covered(moved(*by), cores) > 0

    rows = steps(TOP - box[1], bottom - box[3])
    best = min(((0, dy) for dy in rows), key=cost)
    if hidden(best):
        # 縦だけでは避けきれない。中央にそろえた文字が片寄るので、横に動かすのは最後にする
        columns = steps(SIDE - box[0], 1 - SIDE - box[2])
        best = min(((dx, dy) for dx in columns for dy in rows), key=cost)
    return best, hidden(best)
