"""録画から縦型のショート動画を作る(short)"""

import re
import shutil
import subprocess

import budoux
import yaml

from .common import (
    CLEAN,
    FONT_CACHE,
    RGB_IN,
    TOYUV,
    ass_ts,
    die,
    ensure_libass,
    fresh,
    mark,
    portrait_head,
    report,
    sha,
    ts,
    write_captions,
)
from .edit import KARAOKE_ON_VIDEO, karaoke_text, write_seg
from .prepare import sync_lib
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


def load_shorts(ep):
    f = ep.digest / "shorts.yaml"
    if not f.exists():
        die("digest/shorts.yaml がない。書き方は references/shorts.md")
    return yaml.safe_load(f.read_text(encoding="utf-8")) or []


def frame_size(video):
    """録画の (幅, 高さ)"""
    cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries"]
    out = subprocess.check_output([*cmd, "stream=width,height", "-of", "csv=p=0", str(video)])
    w, h = out.decode().split()[0].strip(",").split(",")[:2]
    return int(w), int(h)


def check_shorts(shorts, size, subs):
    """shorts.yaml の (誤り, 注意)。size は録画の大きさ、subs は clip の字幕を返す関数"""
    if not isinstance(shorts, list) or not shorts:
        return ["shorts.yaml: ショートのリストを書く"], []
    errs, warns, names = [], [], []
    for i, x in enumerate(shorts, 1):
        if not isinstance(x, dict):
            errs.append(f"shorts.yaml: {i} 本目が name / title / top / bottom / clips の組でない")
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
        for side in ("top", "bottom"):
            m = re.fullmatch(r"(\d+):(\d+):(\d+):(\d+)", str(x.get(side, "")))
            w, h, left, upper = map(int, m.groups()) if m else (0, 0, 0, 0)
            if not w or not h or left + w > size[0] or upper + h > size[1]:
                errs.append(
                    f"{at}: {side} は録画({size[0]}x{size[1]})の中の 幅:高さ:左:上 で書く(いまは {x.get(side)!r})"
                )
        try:
            clips = [(float(c["start"]), float(c["end"])) for c in x["clips"]]
        except (KeyError, TypeError, ValueError):
            clips = []
        if not clips or any(b <= a for a, b in clips):
            errs.append(f"{at}: clips に start と、それより後の end を書く")
            continue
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


def draw(ep, short, cuts):
    """1 本ぶんの (ASS, 入力, フィルタ, 長さ)"""
    wins = windows(ep.work)
    ass, inputs, fc, off = portrait_head(ep.full_ass_head), [], [], 0.0
    top = panel(short["top"], TOP_LIMIT)
    band = HEAD + top[1]
    bottom = panel(short["bottom"], HEIGHT - band - BAND)
    for i, c in enumerate(short["clips"]):
        a, d = float(c["start"]), float(c["end"]) - float(c["start"])
        inputs += ["-ss", f"{a:.3f}", "-t", f"{d:.3f}", "-i", ep.video]
        fc += [
            f"[{i}:v]fps={ep.fps},setsar=1,split[s{i}][p{i}]",
            f"[s{i}]crop={short['top']},scale={top[0]}:{top[1]}:flags=lanczos:{RGB_IN}[t{i}]",
            f"[p{i}]crop={short['bottom']},scale={bottom[0]}:{bottom[1]}:flags=lanczos:{RGB_IN}[b{i}]",
            f"color=c={ep.paper}:s={WIDTH}x{HEIGHT}:r={ep.fps}:d={d:.3f},format=gbrp[g{i}]",
            f"[g{i}][t{i}]overlay=(W-w)/2:{HEAD}:format=gbrp,drawbox=y={band}:h={BAND}:color={BAND_COLOR}:t=fill[h{i}]",
            f"[h{i}][b{i}]overlay=(W-w)/2:{band + BAND}:format=gbrp,setsar=1[v{i}]",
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
                ass += f"Dialogue: 0,{ass_ts(lo)},{ass_ts(hi)},Full,,0,0,0,,{{\\pos({SUB_X},{band + BAND // 2})}}{line}\n"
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
    shorts, cuts = load_shorts(ep), ep.cuts(required=False)
    report(
        *check_shorts(shorts, frame_size(ep.video), lambda c: clip_subs(c, cuts)),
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
        ass, inputs, fc, d = draw(ep, short, cuts)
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
