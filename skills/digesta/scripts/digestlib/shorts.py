"""録画から縦型のショート動画を作る(short)"""

import json
import re
import shutil
from itertools import pairwise
from statistics import median

import budoux
import yaml

from .common import (
    CLEAN,
    FONT_CACHE,
    RGB_IN,
    SKILL,
    TOYUV,
    ass_ts,
    crop_fits,
    die,
    ensure_libass,
    frame_size,
    fresh,
    mark,
    portrait_head,
    report,
    run,
    sha,
    ts,
    write_captions,
)
from .edit import KARAOKE_ON_VIDEO, karaoke_text, switch, write_seg
from .prepare import sync_lib
from .turns import ALL, check_follow, check_speakers, clip_turns
from .video import check_audio, encode, join_voice
from .words import align_best, windows

WIDTH, HEIGHT = 1080, 1920
HEAD, BAND = 300, 170  # 上の見出しと、2 つの領域の間に置く字幕の帯の高さ
TOP_LIMIT = 900  # 上の領域の高さの上限。下の領域を残すため
BAND_COLOR = "0x141414"
SUB_X = 500  # 字幕の中心。右端に出る各アプリのボタンを避けて、少し左に置く
SUB_WIDTH, TITLE_WIDTH = 16, 14
# 一致した文字がこの割合に届けば色を変える。「トゥルー」を True と書いた字幕(0.7 前後)は通し、要約した字幕(0.3 以下)は通さない
ENOUGH = 0.5
LIMIT = 60  # これより長いと注意を出す(秒)
# view: face
SUB_Y = 1440  # 字幕の中心の高さ
SUB_TOP = SUB_Y - 54  # 2 行(1 行 54px)のときの上端の高さ
NEAR = 1.5  # 次に調べたコマで、顔の大きさのこの倍数までの所にある顔を、同じ人とみなす
GAP = 1.0  # これより長く見えなければ、別の人とみなす(秒)
SAFE = 0.6  # 顔の中心が枠の幅のこの割合に収まっている間は、枠を動かさない
HOLD = 1.0  # これより短い動きは追わない(秒)
MOVE = 0.5  # 枠を動かすのにかける時間(秒)
COVERED = "顔が字幕に掛かるかもしれない。コマを見て、口元が隠れるなら別の場面を選ぶ"
CALM = 10  # 枠が動くのは、平均してこの秒数に 1 回まで。超えると注意を出す


def load_shorts(ep):
    f = ep.digest / "shorts.yaml"
    if not f.exists():
        die("digest/shorts.yaml がない。書き方は references/shorts.md")
    return yaml.safe_load(f.read_text(encoding="utf-8")) or []


def frame_width(height):
    """view: face で録画から切り取る枠の幅。見出しの下の画面と同じ縦横比にする"""
    return round(height * WIDTH / (HEIGHT - HEAD) / 2) * 2


def check_view(x, size):
    """録画の置き方(view)の誤り"""
    view, errs = x.get("view", "stack"), []
    if view == "face":
        if "top" in x or "bottom" in x:
            errs.append("top と bottom は view: stack で使う。view: face では書かない")
        if size[0] < (need := frame_width(size[1])):
            errs.append(f"録画({size[0]}x{size[1]})の幅が足りない。view: face には {need}px 要る")
        return errs
    if view != "stack":
        return [f"view は stack / face のどちらか(いまは {view!r})"]
    for side in ("top", "bottom"):
        if not crop_fits(x.get(side), size):
            errs.append(
                f"{side} は録画({size[0]}x{size[1]})の中の 幅:高さ:左:上 で書く(いまは {x.get(side)!r})"
            )
    return errs


def check_shorts(ep, shorts, size, subs):
    """shorts.yaml の (誤り, 注意)。size は録画の大きさ、subs は clip の字幕を返す関数"""
    if not isinstance(shorts, list) or not shorts:
        return ["shorts.yaml: ショートのリストを書く"], []
    errs, warns, names = [], [], []
    if speakers := ep.cfg["speakers"]:
        errs += [f"digesta.md: {e}" for e in check_speakers(speakers, size)]
    for i, x in enumerate(shorts, 1):
        if not isinstance(x, dict):
            errs.append(f"shorts.yaml: {i} 本目が name / title / clips などの組でない")
            continue
        name = str(x.get("name", ""))
        at = f"shorts.yaml: {name or f'{i} 本目'}"
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            errs.append(f"{at}: name は半角の英数字と _ - で書く")
        if name in names:
            errs.append(f"{at}: 同じ name が 2 つある")
        names.append(name)
        if not x.get("title"):
            errs.append(f"{at}: title(上に出す見出し)がない")
        elif len(str(x["title"])) > TITLE_WIDTH * 2:
            warns.append(f"{at}: title が長い(2 行・{TITLE_WIDTH * 2} 字まで)")
        errs += [f"{at}: {e}" for e in check_view(x, size)]
        try:
            clips = [(float(c["start"]), float(c["end"])) for c in x["clips"]]
        except (KeyError, TypeError, ValueError):
            clips = []
        if not clips or any(b <= a for a, b in clips):
            errs.append(f"{at}: clips に start と、それより後の end を書く")
            continue
        focus = [c["focus"] for c in x["clips"] if "focus" in c]
        if focus and x.get("view", "stack") == "stack":
            errs.append(f"{at}: focus は view: face で使う")
        elif not all(type(v) in (int, float) and 0 <= v <= 1 for v in focus):
            errs.append(f"{at}: focus は画面の左からの割合を 0〜1 の数で書く(いまは {focus})")
        follow = [c for c in x["clips"] if "follow" in c]
        if follow and x.get("view", "stack") == "stack":
            errs.append(f"{at}: follow は view: face で使う")
            follow = []
        if any("focus" in c for c in follow):
            errs.append(f"{at}: 同じ clip に focus と follow は書けない")
        for c in follow:
            fe, fw = check_follow(ep, c)
            errs += [f"{at}: {e}" for e in fe]
            warns += [f"{at}: {c['start']}〜{c['end']} 秒で{w}" for w in fw]
        if (total := sum(b - a for a, b in clips)) > LIMIT:
            warns.append(f"{at}: {total:.0f} 秒ある(目安は {LIMIT} 秒まで)")
        if not all(subs(c) for c in x["clips"]):
            warns.append(f"{at}: 字幕のない clip がある。音を出さずに見る人に伝わらない")
    return errs, warns


def clip_subs(clip, cuts):
    """clip の字幕。clip に書いていなければ、cuts.yaml の字幕のうち真ん中が clip に入るものを使う"""
    if "subs" in clip:
        return clip["subs"] or []
    rows = [
        sub
        for topics in cuts.values()
        for topic in topics
        for c in topic.get("clips") or []
        for sub in c.get("subs") or []
    ]
    start, end = float(clip["start"]), float(clip["end"])
    inside = [x for x in rows if start <= (float(x[0]) + float(x[1])) / 2 < end]
    return sorted(inside, key=lambda x: float(x[0]))


def one_line(text):
    """横の画面に合わせた改行を外す。英単語どうしは空白でつなぐ"""
    text = str(text).replace("\\N", "\n")
    return re.sub(r"(?<=[!-~])\n(?=[!-~])", " ", text).replace("\n", "")


def fold(text, width):
    """文節の切れ目で折り、1 行 width 字・2 行までの画面に分ける。入りきらない文は、読点か、長さがそろう所で次の画面に送る"""
    rest = [
        x[i : i + width]
        for x in budoux.load_default_japanese_parser().parse(text)
        for i in range(0, len(x), width)
        if x.strip()
    ]

    def lines(parts):
        """2 行までに収まる折り方のうち、長さの差が最も小さいもの。収まらなければ None"""
        ways = [
            [x for x in ("".join(parts[:i]).strip(), "".join(parts[i:]).strip()) if x]
            for i in range(1, len(parts) + 1)
        ]
        ways = [w for w in ways if all(len(x) <= width for x in w)]
        return min(ways, key=lambda w: (len(w), abs(len(w[0]) - len(w[-1]))), default=None)

    screens = []
    while rest:
        fits = [i for i in range(1, len(rest) + 1) if lines(rest[:i])]
        n = len(rest)
        if n not in fits:
            # 残りが次の 1 画面に収まる分け方があれば、その中から選ぶ。なければ入るだけ入れる
            halves = [i for i in fits if lines(rest[i:])]
            pauses = [
                i
                for i in halves or fits
                if rest[i - 1].endswith(("、", "。", "！", "？"))
                and len("".join(rest[:i])) * 2 >= width
            ]
            if halves:
                n = min(
                    pauses or halves,
                    key=lambda i: abs(len("".join(rest[:i])) - len("".join(rest[i:]))),
                )
            else:
                n = max(pauses or fits)
        screens.append("\\N".join(lines(rest[:n]) or []))
        rest = rest[n:]
    return screens


def split_sub(text, start, end, chunks):
    """字幕を縦の画面の幅に折り直し、2 行ずつに分けて [(文, 始まり, 終わり, 1 文字ずつの時刻)] にする。
    切れ目の時刻は語の時刻(chunks)で決める。なければ文字数で等分し、1 文字ずつの時刻は None"""
    lines = fold(text, SUB_WIDTH)
    if chunks is None:
        total, at, out = sum(len(x) for x in lines), start, []
        for x in lines:
            until = at + (end - start) * len(x) / total
            out.append((x, at, until, None))
            at = until
        return out
    timed = iter(
        (c, a + (b - a) * i / len(x), a + (b - a) * (i + 1) / len(x))
        for x, a, b in chunks
        for i, c in enumerate(x)
    )
    groups = []
    for line in lines:
        cells = []
        for c in re.findall(r"\\N|.", line):
            if c == "\\N":
                cells[-1] = (cells[-1][0] + c, *cells[-1][1:])
            else:  # 折り返しで落ちた空白は読み飛ばす
                cells.append(next(x for x in timed if x[0] == c))
        groups.append(cells)
    edges = [start, *(cells[0][1] for cells in groups[1:]), end]
    return [
        (line, a, b, cells)
        for line, cells, a, b in zip(lines, groups, edges[:-1], edges[1:], strict=True)
    ]


def panel(crop, limit):
    """録画の領域を画面の幅いっぱいに広げたときの大きさ。limit より高くなるなら、高さに合わせて縮める"""
    w, h = (int(x) for x in crop.split(":")[:2])
    k = min(WIDTH / w, limit / h)
    return round(w * k / 2) * 2, round(h * k / 2) * 2


def center(box):
    return box[0] + box[2] / 2


def same_person(a, b):
    """続けて調べた 2 つのコマの顔が、位置と大きさから同じ人とみなせるか"""
    return (
        abs(center(a) - center(b)) <= NEAR * b[2]
        and abs(a[1] - b[1]) <= NEAR * b[3]
        and 0.5 < b[2] / a[2] < 2
    )


def tracks(rows):
    """コマごとの顔を、人ごとの [(秒, 顔), ...] につなぐ"""
    people = []
    for at, boxes in rows:
        free = [p for p in people if at - p[-1][0] <= GAP]
        for box in boxes:
            near = [p for p in free if same_person(p[-1][1], box)]
            if near:
                person = min(near, key=lambda p: abs(center(p[-1][1]) - center(box)))
                person.append((at, box))
                free = [p for p in free if p is not person]
            else:
                people.append([(at, box)])
    return people


def leads(people):
    """主役の顔 [(秒, 顔), ...]。映った面積の合計が最も大きい人を選び、その人が映っていない前と後ろは残りの人から選ぶ"""
    if not people:
        return []
    best = max(people, key=lambda p: sum(w * h for _, (_, _, w, h) in p))
    first, last = best[0][0], best[-1][0]
    before = [[x for x in p if x[0] < first] for p in people]
    after = [[x for x in p if x[0] > last] for p in people]
    return [*leads([p for p in before if p]), *best, *leads([p for p in after if p])]


def scenes(found, start, end):
    """場面ごとの (始まり, 終わり, 主役の顔)。found は faces.py の出力"""
    edges = [start, *(c for c in found["cuts"] if start < c < end), end]
    return [
        (lo, hi, leads(tracks([r for r in found["faces"] if lo <= r[0] < hi])))
        for lo, hi in pairwise(edges)
    ]


def framing(shots, width, full):
    """主役の顔が収まる枠の位置 [(始まり, 終わり, 左端), ...]。shots は scenes の結果、full は録画の幅。
    顔のない場面では前の位置に置く。最初からなければ中央に置く"""
    out, left = [], (full - width) / 2
    for lo, hi, faces in shots:
        groups = []  # 枠を動かさずに済む間ごとの (始まり, 顔の中心のリスト)
        for at, x in ((at, center(box)) for at, box in faces):
            xs = groups[-1][1] if groups else []
            if xs and max(*xs, x) - min(*xs, x) <= SAFE * width:
                xs.append(x)
            else:
                groups.append((at, [x]))
        ends = [*(at for at, _ in groups[1:]), hi]
        keep = [g for g, until in zip(groups, ends, strict=False) if until - g[0] >= HOLD]
        keep = keep or sorted(groups, key=lambda g: -len(g[1]))[:1]
        starts = [lo, *(at for at, _ in keep[1:])]
        spots = []
        for _, xs in keep:
            left = min(max((min(xs) + max(xs) - width) / 2, 0), full - width)
            spots.append(round(left))
        out += zip(starts, [*starts[1:], hi], spots or [round(left)], strict=True)
    return out


def moves(frames, cuts):
    """枠が動く所 [(秒, 動く幅, 場面の切り替わりか), ...]"""
    return [
        (at, right - left, at in cuts)
        for (_, _, left), (at, _, right) in pairwise(frames)
        if right != left
    ]


def crop_x(frames, cuts, fps):
    """枠の左端を、clip の先頭からの秒 t で表す ffmpeg の式。場面の切り替わりでは瞬時に、ほかでは MOVE 秒かけて動かす"""
    start, x = frames[0][0], str(frames[0][2])
    for at, dx, cut in moves(frames, cuts):
        # 半コマ早めて、時刻の端数で切り替えが 1 コマ遅れないようにする
        t = f"t-{at - start - 0.5 / fps:.4f}"
        x += f"{dx:+d}*" + (f"gte({t},0)" if cut else f"clip(({t})/{MOVE},0,1)")
    return x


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


def hidden(box, top, height):
    """上端 top、高さ height の枠を見出しの下いっぱいに広げると、顔が字幕に掛かるか"""
    return HEAD + (box[1] + box[3] - top) * (HEIGHT - HEAD) / height > SUB_TOP


def face_crop(ep, clip, size, subs, force):
    """view: face の clip で、録画から切り取る枠(ffmpeg の crop の値)と、仕上がりへの注意"""
    (full, height), start, end = size, float(clip["start"]), float(clip["end"])
    width = frame_width(height)
    if "focus" in clip:
        left = min(max(clip["focus"] * full - width / 2, 0), full - width)
        return f"{width}:{height}:{round(left)}:0", []
    found = find_faces(ep, start, end, force)
    shots = scenes(found, start, end)
    frames = framing(shots, width, full)
    faces = [box for _, _, rows in shots for _, box in rows]
    notes = []
    if not faces:
        notes.append("顔が見つからないので、画面の中央で切った。違う所なら focus で位置を決める")
    n = sum(not cut for _, _, cut in moves(frames, found["cuts"]))
    if n * CALM > end - start:
        notes.append(f"場面の途中で枠が {n} 回動く。落ち着かなければ focus で固定できる")
    if subs and any(hidden(box, 0, height) for box in faces):
        notes.append(COVERED)
    return f"{width}:{height}:'{crop_x(frames, found['cuts'], ep.fps)}':0", notes


def stack_screen(ep, short, i, d):
    """i 番目の clip の 2 つの領域を縦に並べるフィルタと、字幕の中心の高さ"""
    top = panel(short["top"], TOP_LIMIT)
    band = HEAD + top[1]
    bottom = panel(short["bottom"], HEIGHT - band - BAND)
    fc = [
        f"[{i}:v]fps={ep.fps},setsar=1,split[s{i}][p{i}]",
        f"[s{i}]crop={short['top']},scale={top[0]}:{top[1]}:flags=lanczos:{RGB_IN}[t{i}]",
        f"[p{i}]crop={short['bottom']},scale={bottom[0]}:{bottom[1]}:flags=lanczos:{RGB_IN}[b{i}]",
        f"color=c={ep.paper}:s={WIDTH}x{HEIGHT}:r={ep.fps}:d={d:.3f},format=gbrp[g{i}]",
        f"[g{i}][t{i}]overlay=(W-w)/2:{HEAD}:format=gbrp,drawbox=y={band}:h={BAND}:color={BAND_COLOR}:t=fill[h{i}]",
        f"[h{i}][b{i}]overlay=(W-w)/2:{band + BAND}:format=gbrp,setsar=1[v{i}]",
    ]
    return fc, band + BAND // 2


def follow_crop(area, found):
    """speakers の領域から切り取る枠(ffmpeg の crop の値)と、領域に映る顔。found は faces.py の出力"""
    w, h, left, top = (int(x) for x in area.split(":"))
    width = min(w, frame_width(h))
    height = min(h, round(w * (HEIGHT - HEAD) / WIDTH / 2) * 2)
    faces = []
    for _, boxes in found["faces"]:
        faces += [
            box
            for box in boxes
            if left <= center(box) < left + w and top <= box[1] + box[3] / 2 < top + h
        ][:1]
    middle = median(map(center, faces)) if faces else left + w / 2
    x = round(min(max(middle - width / 2, left), left + w - width))
    return f"{width}:{height}:{x}:{top + (h - height) // 2}", faces


def follow_screen(ep, turns, i, subs, force):
    """i 番目の clip で、話す人に合わせて画面を切り替えるフィルタと、仕上がりへの注意"""
    full = f"{WIDTH}:{HEIGHT - HEAD}"
    look = f"flags=lanczos:{RGB_IN}"
    screens = {
        ALL: f"scale={full}:force_original_aspect_ratio=decrease:{look},pad={full}:(ow-iw)/2:(oh-ih)/2:color={ep.paper}"
    }
    notes = []
    whos = dict.fromkeys(who for *_, who in turns if who != ALL)
    found = find_faces(ep, turns[0][0], turns[-1][1], force) if whos else {}
    for who in whos:
        crop, faces = follow_crop(ep.cfg["speakers"][who], found)
        screens[who] = f"crop={crop},scale={full}:{look}"
        _, height, _, top = (int(x) for x in crop.split(":"))
        if not faces:
            notes.append(f"{who} の領域に顔が見つからないので、領域の中央で切った")
        if subs and any(hidden(box, top, height) for box in faces):
            notes.append(f"{who} の{COVERED}")
    fc, out = switch(f"{i}:v", f"f{i}", turns, screens, ep.fps)
    fc.append(f"[{out}]pad={WIDTH}:{HEIGHT}:0:{HEAD}:color={ep.paper}[v{i}]")
    return fc, notes


def face_screen(ep, clip, i, size, subs, force):
    """i 番目の clip を、見出しの下いっぱいに広げるフィルタと、仕上がりへの注意"""
    if turns := clip_turns(ep, clip):
        return follow_screen(ep, turns, i, subs, force)
    crop, notes = face_crop(ep, clip, size, subs, force)
    fc = f"[{i}:v]fps={ep.fps},crop={crop},scale={WIDTH}:{HEIGHT - HEAD}:flags=lanczos:{RGB_IN},pad={WIDTH}:{HEIGHT}:0:{HEAD}:color={ep.paper},setsar=1[v{i}]"
    return [fc], notes


def draw(ep, short, cuts, screens=()):
    """1 本ぶんの (ASS, 入力, フィルタ, 長さ)。screens は、view: face で clip ごとの画面を作るフィルタ"""
    wins = windows(ep.work)
    ass, inputs, fc, off = portrait_head(ep.full_ass_head), [], [], 0.0
    for i, c in enumerate(short["clips"]):
        a, d = float(c["start"]), float(c["end"]) - float(c["start"])
        inputs += ["-ss", f"{a:.3f}", "-t", f"{d:.3f}", "-i", ep.video]
        screen, y = (screens[i], SUB_Y) if screens else stack_screen(ep, short, i, d)
        fc += [
            *screen,
            f"[{i}:a]aresample=48000,{CLEAN if ep.cfg['clean_audio'] else 'highpass=f=70'},afade=t=in:st=0:d=0.06,afade=t=out:st={d - 0.1:.3f}:d=0.1[a{i}]",
        ]
        for s, e, text in clip_subs(c, cuts):
            s, e, text = float(s), float(e), one_line(text)
            for line, lo, hi, cells in split_sub(text, s, e, align_best(text, wins, s, e, ENOUGH)):
                lo, hi = max(0, lo - a) + off, min(d - 0.03, hi - a) + off
                if hi <= lo:
                    continue
                if cells:
                    moved = [(x, begin - a + off, until - a + off) for x, begin, until in cells]
                    line = karaoke_text(moved, lo, hi, KARAOKE_ON_VIDEO)
                ass += f"Dialogue: 0,{ass_ts(lo)},{ass_ts(hi)},Full,,0,0,0,,{{\\pos({SUB_X},{y})}}{line}\n"
        off += d
    title = "\\N".join(fold(re.sub(r"[{}\\\r\n]", " ", str(short["title"])), TITLE_WIDTH))
    ass += f"Dialogue: 1,0:00:00.00,{ass_ts(off)},Sub,Topic,0,0,0,,{{\\pos({WIDTH // 2},{HEAD // 2 + 40})\\fs66\\b1}}{title}\n"
    n = len(short["clips"])
    fc.append("".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[cv][ca]")
    fc.append(
        f"[cv]format=rgb24,subtitles=short/{short['name']}.ass:fontsdir={FONT_CACHE},format=rgb24,{TOYUV}[v]"
    )
    fc.append("[ca]loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,asetpts=N/SR/TB[a]")
    return ass, inputs, ";".join(fc), off


def cmd_short(ep, a):
    ep.need_digest()
    shorts, cuts, size = load_shorts(ep), ep.cuts(required=False), frame_size(ep.video)
    report(
        *check_shorts(ep, shorts, size, lambda c: clip_subs(c, cuts)),
        "short を実行する",
    )
    names = [x["name"] for x in shorts]
    if unknown := [x for x in a.args if x not in names]:
        die(f"shorts.yaml にない: {' '.join(unknown)}(あるのは {' / '.join(names)})")
    ensure_libass()
    sync_lib(ep, with_episode=False)
    seg = ep.work / "short"
    seg.mkdir(exist_ok=True)
    ep.out.mkdir(exist_ok=True)
    for short in shorts:
        name = short["name"]
        if a.args and name not in a.args:
            continue
        clips = short["clips"] if short.get("view") == "face" else []
        faces = [
            face_screen(ep, c, i, size, clip_subs(c, cuts), a.force) for i, c in enumerate(clips)
        ]
        ass, inputs, fc, d = draw(ep, short, cuts, [screen for screen, _ in faces])
        made, movie = seg / f"{name}.mp4", ep.out / f"{ep.name}_short_{name}.mp4"
        key = sha("short", ass, inputs, fc, ep.video.stat().st_size)
        if a.force or not fresh(made, key):
            (seg / f"{name}.ass").write_text(ass, encoding="utf-8")
            write_seg(ep, inputs, fc, d, seg / f"{name}.mkv")
            voice, total, _, cues = join_voice(ep, seg, [name])
            graph = ["[1:a]asettb=1/48000,asetpts=N[a]"]
            encode(ep, seg, [name], ["-i", voice], graph, "0:v", total, made)
            check_audio(made, total)
            write_captions(made, cues)
            mark(made, key)
        for ext in (".mp4", ".srt", ".vtt"):
            shutil.copy(made.with_suffix(ext), movie.with_suffix(ext))
        print(f"出力: {movie}({ts(d)})")
        for c, (_, notes) in zip(clips, faces, strict=True):
            for note in notes:
                print(f"注意: {name} の {c['start']}〜{c['end']} 秒: {note}")
