"""本編の切り抜き: カット・つなぎ・テロップ・効果"""

import math
import re
import shutil
import urllib.parse
from functools import cache
from pathlib import Path

from .avoid import ABOVE_SUBS, BOTTOM, find_faces, ink, nudge, on_screen
from .browser import capture_html, html_files
from .common import (
    CLEAN,
    FONT_CACHE,
    RGB_IN,
    TAG,
    TOPIC_TITLE_POS,
    TOYUV,
    ass_sec,
    ass_ts,
    die,
    dur_of,
    frame_size,
    fresh,
    mark,
    run,
    sha,
)
from .prepare import ensure_fonts
from .turns import ALL, clip_turns
from .words import align_best, spoken, windows

# 図形のつなぎ(assets/transition.html)。join / in / out の type に書ける
GRAPHIC = (
    "panels",
    "circles",
    "brush",
    "stripes",
    "stars",
    "drip",
    "pixels",
    "rings",
    "hearts",
    "wave",
    "dots",
    "blinds",
    "zigzag",
    "split",
    "ink",
    "glitch",
    "tiles",
    "swoosh",
    "shutter",
    "doors",
)
BAND_AT, BAND_SEC = 0.3, 4.0  # compact の章の帯を出す位置と長さ(秒)
# 録画の上に出す karaoke の字幕の (話した後の色, 話す前の色)
KARAOKE_ON_VIDEO = (0xFF, 0xE1, 0x3C), (0xFF, 0xFF, 0xFF)
# telop / lower_third の組み込みの型(assets/overlay.html)
TELOP_STYLES = (
    "impact",
    "keyword",
    "quote",
    "band",
    "shadow",
    "corner",
    "variety",
    "pop",
    "talk",
    "list",
    "underline",
    "burst",
    "typing",
    "stamp",
    "neon",
    "marker",
    "bubble",
    "news",
    "mincho",
    "handwrite",
    "point",
    "count",
    "glitch",
)
LOWER_STYLES = ("plain", "bar", "tag", "line")
# 型ごとの字数の目安(超えると警告)。大きな見出しの型は短く
TELOP_LIMIT = {
    "impact": 16,
    "keyword": 8,
    "variety": 12,
    "pop": 12,
    "burst": 10,
    "neon": 14,
    "glitch": 14,
    "count": 12,
    "handwrite": 16,
    "stamp": 4,
    "corner": 14,
    "point": 22,
}
# 型が使う見出し用のフォント。使う型が出たときだけ取得する
OVERLAY_FONTS = {
    "NotoSansJP-Black.ttf": ["notosansjp", "Noto Sans JP", 900, "NotoSansJP[wght].ttf"],
    "DelaGothicOne-Regular.ttf": ["delagothicone", "Dela Gothic One", 400],
    "ReggaeOne-Regular.ttf": ["reggaeone", "Reggae One", 400],
    "MochiyPopOne-Regular.ttf": ["mochiypopone", "Mochiy Pop One", 400],
    "YuseiMagic-Regular.ttf": ["yuseimagic", "Yusei Magic", 400],
    "ShipporiMinchoB1-ExtraBold.ttf": ["shipporiminchob1", "Shippori Mincho B1", 800],
    "MPLUS1Code-Bold.ttf": ["mplus1code", "M PLUS 1 Code", 700, "MPLUS1Code[wght].ttf"],
    "ZenMaruGothic-Black.ttf": ["zenmarugothic", "Zen Maru Gothic", 900],
}
STYLE_FONTS = {
    "variety": "DelaGothicOne-Regular.ttf",
    "point": "DelaGothicOne-Regular.ttf",
    "count": "DelaGothicOne-Regular.ttf",
    "burst": "ReggaeOne-Regular.ttf",
    "pop": "MochiyPopOne-Regular.ttf",
    "handwrite": "YuseiMagic-Regular.ttf",
    "stamp": "ShipporiMinchoB1-ExtraBold.ttf",
    "mincho": "ShipporiMinchoB1-ExtraBold.ttf",
    "typing": "MPLUS1Code-Bold.ttf",
    "neon": "ZenMaruGothic-Black.ttf",
}


def crop_filter(crop, width, height):
    if crop == "full":  # スライド領域の指定なし: 画面全体を使う
        return f"scale={width}:{height}:force_original_aspect_ratio=decrease:flags=lanczos:{RGB_IN},pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:white"
    w, h, *_ = (int(x) for x in str(crop).split(":"))
    if abs(w / h - 16 / 9) < 0.02:
        return f"crop={crop},scale={width}:{height}:flags=lanczos:{RGB_IN}"
    if w / h < 16 / 9:
        return f"crop={crop},scale=-2:{height}:flags=lanczos:{RGB_IN},pad={width}:{height}:(ow-iw)/2:0:white"
    return f"crop={crop},scale={width}:-2:flags=lanczos:{RGB_IN},pad={width}:{height}:0:(oh-ih)/2:white"


def switch(src, name, turns, screens, fps):
    """turns のとおりに画面を切り替えるフィルタと、その出力のラベル。screens は {話者: 画面を作るフィルタ}。
    映像だけを、コマの番号で分けてつなぐ。全部の画面を作って overlay で重ねると、見せないコマまで拡大するので、
    4 領域で follow なしの 2.5 倍の時間がかかった"""
    first = [round((start - turns[0][0]) * fps) for start, *_ in turns]
    ends = [*(f":end_frame={n}" for n in first[1:]), ""]
    # start_time=0: 録画の最初のコマは 0 秒ちょうどに来ないことがあり、詰めて数えると映像が音より 1 コマ早くなる
    fc = [
        f"[{src}]fps={fps}:start_time=0,split={len(turns)}"
        + "".join(f"[{name}s{k}]" for k in range(len(turns)))
    ]
    fc += [
        f"[{name}s{k}]trim=start_frame={first[k]}{ends[k]},setpts=PTS-STARTPTS,{screens[who]},setsar=1[{name}w{k}]"
        for k, (*_, who) in enumerate(turns)
    ]
    fc.append(
        "".join(f"[{name}w{k}]" for k in range(len(turns))) + f"concat=n={len(turns)}[{name}]"
    )
    return fc, name


def enc(ep):
    return [
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "15",
        *TAG,
        "-r",
        str(ep.fps),
        "-c:a",
        "pcm_s16le",
        "-ar",
        "48000",
        "-ac",
        "2",
    ]


def write_seg(ep, inputs, fc, d, out):
    """入力とフィルタ(映像 [v]、音 [a])から、長さ d 秒の区切りを 1 本書き出す"""
    run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            *inputs,
            "-filter_complex",
            fc,
            "-map",
            "[v]",
            "-map",
            "[a]",
            "-t",
            f"{d:.3f}",
            *enc(ep),
            out,
        ],
        cwd=ep.work,
    )


def transition(spec, side="join"):
    if not isinstance(spec, dict) or not isinstance(spec.get("type"), str):
        raise ValueError("トランジションに type が必要")  # noqa: TRY004 呼び出し側は ValueError で受ける
    name = spec["type"]
    if name == "cut":
        return name, 0.0
    # 図形のつなぎは覆って去るまでを描くので長め。in / out はその片側
    d = float(spec.get("d", (1.0 if side == "join" else 0.5) if name in GRAPHIC else 0.3))
    if not 0 < d <= 60:
        raise ValueError("トランジションの d は0秒より長く60秒以内")
    return name, d


def xfade(name):
    return {"flash": "fadewhite", "dip": "fadeblack"}.get(name, name)


def clip_fx(topic, clip):
    return {**topic.get("fx", {}), **clip.get("fx", {})}


def join_overlap(topic):
    """join で隣り合う clip を重ねる秒。図形のつなぎは切れ目で切り替えるので重ねない"""
    if "join" not in topic:
        return 0
    name, d = transition(topic["join"])
    return 0 if name in GRAPHIC else d


def timeline(topic):
    off = 0.0
    overlap = join_overlap(topic)
    for clip in topic["clips"]:
        start = float(clip["start"])
        speed = float(clip_fx(topic, clip).get("speed", 1))
        if not math.isfinite(speed) or speed <= 0:
            raise ValueError("speed は正の数")
        length = (float(clip["end"]) - start) / speed
        yield clip, start, off, length, speed
        off += length - overlap


def lut_path(ep, grade):
    return (ep.digest / grade[4:]).resolve()


def check_effects(ep, topic):
    if not topic.get("clips") and ("join" in topic or "fx" in topic):
        raise ValueError("join / fx は clips の話題に指定する")
    lengths = []
    for clip, _, _, length, speed in timeline(topic) if topic.get("clips") else []:
        lengths.append(length)
        fx = clip_fx(topic, clip)
        if set(fx) - {"speed", "smooth", "kenburns", "grade", "vignette", "letterbox"}:
            raise ValueError(f"知らない fx: {fx}")
        if "speed" in fx and clip.get("subs"):
            raise ValueError("speed を指定した clip には字幕を書けない")
        if fx.get("kenburns") not in (None, "in", "out"):
            raise ValueError("kenburns は in / out")
        for option in ("smooth", "letterbox", "vignette"):
            if option in fx and not isinstance(fx[option], bool):
                raise ValueError(f"{option} は true / false")
        grade = fx.get("grade", "")
        if not isinstance(grade, str):
            raise ValueError("grade は文字列")  # noqa: TRY004 呼び出し側は ValueError で受ける
        if grade.startswith("lut:"):
            if not lut_path(ep, grade).is_file() or not re.fullmatch(
                r"\.\w+", lut_path(ep, grade).suffix
            ):
                raise ValueError(f"LUT がない: {grade}")
        elif grade not in ("", "warm", "cool", "film", "mono"):
            raise ValueError(f"知らない grade: {grade}")
    for side in ("in", "out", "join"):
        if side not in topic:
            continue
        name, d = transition(topic[side], side)
        if name in GRAPHIC:
            if not topic.get("clips"):
                raise ValueError(f"図形のつなぎ({name})は clips の話題に指定する")
            colors = topic[side].get("colors", [])
            if not isinstance(colors, list) or not all(
                isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{3,8}|[a-z]+", c) for c in colors
            ):
                raise ValueError("colors は色(#rrggbb など)のリスト")
        elif name != "cut" and xfade(name) not in transition_names():
            raise ValueError(f"知らないトランジション: {name}")
        targets = lengths if side == "join" else lengths[:1] if side == "in" else lengths[-1:]
        if any(d > length / 2 for length in targets):
            raise ValueError(f"{side} の d は clip の長さの半分まで")


@cache
def transition_names():
    help_text = run(["ffmpeg", "-hide_banner", "-h", "filter=xfade"]).stdout
    return set(re.findall(r"^\s+(\w+)\s+\d+\s+\S*FV", help_text, re.MULTILINE))


def video_fx(ep, fx, duration):
    filters = []
    width, height = ep.clip_size
    if fx.get("kenburns"):
        t = f"t/{duration}" if fx["kenburns"] == "in" else f"1-t/{duration}"
        filters.extend(
            [
                f"scale=w='2*ceil({width // 2}*(1+0.12*({t})))':h='2*ceil({height // 2}*(1+0.12*({t})))':eval=frame",
                f"crop={width}:{height}",
                "setsar=1",
            ]
        )
    grade = fx.get("grade")
    if grade:
        if grade.startswith("lut:"):
            path = lut_path(ep, grade)
            # フィルタ式にはユーザーのパスを埋め込まない
            local = ep.work / ("lut_" + sha(path.read_bytes()) + path.suffix)
            if not local.exists():
                shutil.copy(path, local)
            filters.append(f"lut3d={local.name}")
        else:
            filters.append(
                {
                    "warm": "colortemperature=temperature=5200",
                    "cool": "colortemperature=temperature=8500",
                    "film": "curves=preset=vintage,eq=saturation=0.85",
                    "mono": "hue=s=0",
                }[grade]
            )
    if fx.get("vignette"):
        filters.append("vignette=PI/5")
    if fx.get("letterbox"):
        filters.extend(["drawbox=0:0:iw:92:black:t=fill", "drawbox=0:ih-92:iw:92:black:t=fill"])
    return filters


def edges(ep, layer, specs, duration, size):
    """単色とだけ合成し、区切りの尺を保つ。"""
    for side, spec in specs.items():
        name, d = transition(spec, side)
        if name == "cut":
            continue
        if d > duration / 2:
            die(f"{side} の d は区切りの長さの半分まで")
        color = {"flash": "white", "dip": "black"}.get(name, ep.paper)
        inputs = "[paper][content]" if side == "in" else "[content][paper]"
        offset = 0 if side == "in" else duration - d
        norm = f"format=gbrp,setsar=1,setpts=PTS-STARTPTS,fps={ep.fps},settb=1/{ep.fps}"
        layer += (
            f",{norm}[content];color=c={color}:s={size[0]}x{size[1]}:r={ep.fps}:d={d},{norm}[paper];"
            f"{inputs}xfade=transition={xfade(name)}:duration={d}:offset={offset}"
        )
    if specs:
        layer += f",tpad=stop_mode=clone:stop_duration={duration},trim=duration={duration}"
    return layer


def topic_time(start, off, speed, at):
    return off + (float(at) - start) / speed


def switches(ep, topic):
    """follow のある clip ごとの、映す人の並び [(話題の中の秒, 録画の秒, 話者), ...]。先頭は clip の頭"""
    return [
        [(topic_time(start, off, speed, at), at, who) for at, _, who in clip_turns(ep, clip)]
        for clip, start, off, _, speed in (timeline(topic) if topic.get("clips") else [])
    ]


def spoken_at(ep, topic, field, at):
    """at に書いた言葉を、その話題の clips で言い始める時刻(元の録画の秒)にする"""
    hits = spoken(at, windows(ep.work), topic["clips"])
    if not hits:
        raise ValueError(
            f"{field} の at「{at}」が、clips の語の時刻に見つからない。asr.py windows <会議> <区間> --asr で起こすか、at に秒を書く"
        )
    if len(hits) > 1:
        raise ValueError(
            f"{field} の at「{at}」を {len(hits)} 回言っている({'、'.join(f'{x:g}秒' for x in hits)})。言葉を長くするか、at に秒を書く"
        )
    return hits[0]


def overlays(ep, topic, warns):
    spans = []
    for field, kind, required, default in (
        ("telop", "telop", "text", 2.5),
        ("lower_third", "lower", "name", 4),
        ("overlays", "html", "html", 3),
    ):
        if field not in topic:
            continue
        if not topic.get("clips") or not isinstance(topic[field], list):
            raise ValueError(f"{field} は clips の話題にリストで指定する")
        for item in topic[field]:
            if not isinstance(item, dict):
                raise ValueError(f"{field} に {required} が必要")  # noqa: TRY004 呼び出し側は ValueError で受ける
            if field == "telop" and item.get("style") == "list":
                if not isinstance(item.get("items"), list) or not item["items"]:
                    raise ValueError("telop の list には items(箇条のリスト)が必要")
            elif not item.get(required):
                raise ValueError(f"{field} に {required} が必要")
            try:
                at = float(item.get("at", -1))
            except ValueError:
                at = spoken_at(ep, topic, field, item["at"])
                item = dict(item, at=at)
            for clip, start, off, length, speed in timeline(topic):
                if start <= at < float(clip["end"]):
                    break
            else:
                raise ValueError(f"{field} の at={at} が clips の範囲外")
            pos = topic_time(start, off, speed, at)
            d = (
                (float(item["end"]) - at) / speed
                if "end" in item
                else float(item.get("d", default))
            )
            if not math.isfinite(d) or d <= 0:
                raise ValueError(f"{field} の表示時間が不正")
            params: dict = dict(item, kind=kind, d=d)
            if "items" in params:
                params["items"] = "\n".join(str(x).replace("\n", " ") for x in params["items"])
            if kind == "telop":
                style = params.setdefault("style", "impact")
                if style not in TELOP_STYLES:
                    raise ValueError(
                        f"telop の style が不正: {style}(使えるのは {' / '.join(TELOP_STYLES)})"
                    )
                if len(str(item.get("text", ""))) > TELOP_LIMIT.get(style, 24) and style != "quote":
                    warns.append(f"telop が長い: {item['text']}")
                if any(a < pos + d and pos < b for a, b in spans):
                    warns.append(f"telop が重なる: {at}秒")
                spans.append((pos, pos + d))
            if kind == "lower" and params.get("style", "plain") not in LOWER_STYLES:
                raise ValueError(
                    f"lower_third の style が不正: {params['style']}(使えるのは {' / '.join(LOWER_STYLES)})"
                )
            if kind == "html":
                src = (ep.digest / item["html"]).resolve()
                if not src.is_relative_to(ep.digest) or not src.is_file():
                    raise ValueError(f"overlays の HTML が digest 以下にない: {item['html']}")
            yield pos, d, params


def chapter_band(ep, e, ch, t):
    """compact の章の帯(位置、長さ、描くもの)。章の最初の話題にだけ重ねる。frame は枠に章名が出るので要らない"""
    if not (ep.compact and ep.wide and t == 0):
        return []
    c = e["chapters"][ch - 1]
    item = {"kind": "chapter", "style": "chapter", "d": BAND_SEC, "text": c["title"], "sub": ch}
    # 章の色は、スタイルの JS にある PAL から読む(カードと同じ色にする)
    for f in sorted(ep.style_dir.glob("*.js")):
        if m := re.search(
            rf'\b{c["color"]}: {{ hex: "(#[0-9a-fA-F]{{6}})"', f.read_text(encoding="utf-8")
        ):
            item["color"] = m[1]
    return [(BAND_AT, BAND_SEC, item)]


def overlay_fonts(ep, style):
    """組み込みの型が使う見出し用のフォントを揃え、lib/overlay-fonts.css を書く"""
    need = ["NotoSansJP-Black.ttf"] + ([STYLE_FONTS[style]] if style in STYLE_FONTS else [])
    ensure_fonts({fn: OVERLAY_FONTS[fn] for fn in need})
    css = "".join(
        f'@font-face{{font-family:"{fam}";font-weight:{w};src:url("{(FONT_CACHE / fn).as_uri()}")}}\n'
        for fn, (_, fam, w, *_) in OVERLAY_FONTS.items()
    )
    path = ep.lib / "overlay-fonts.css"
    if not path.exists() or path.read_text(encoding="utf-8") != css:
        path.write_text(css, encoding="utf-8")
    return css


def graphic_layers(topic):
    """図形のつなぎを重ね表示として並べる(切り抜きの上に重ね、図形が全面を覆う瞬間を切れ目に合わせる)"""
    rows = list(timeline(topic)) if topic.get("clips") else []
    if not rows:
        return
    end = rows[-1][2] + rows[-1][3]
    for side in ("in", "join", "out"):
        if side not in topic or topic[side]["type"] not in GRAPHIC:
            continue
        name, d = transition(topic[side], side)
        item = {
            "kind": "transition",
            "look": name,
            "d": d,
            "phase": "both" if side == "join" else side,
        }
        if topic[side].get("colors"):
            item["colors"] = ",".join(topic[side]["colors"])
        if side == "in":
            yield 0.0, d, item
        elif side == "out":
            yield end - d, d, item
        else:
            for row in rows[1:]:
                yield row[2] - d / 2, d, item


def render_overlay(ep, browser, item, force):
    custom = item["kind"] in ("html", "transition")
    src = (
        ep.digest / item["html"]
        if item["kind"] == "html"
        else ep.lib / ("transition.html" if custom else "overlay.html")
    )
    params = dict(
        item,
        font=re.sub(r" Bold$", "", ep.style.get("subtitle_font", "sans-serif")),
        accent=ep.style.get("accent", "#215496"),
    )
    if ep.wide:
        params["layout"] = "wide"
    fonts = overlay_fonts(ep, item.get("style")) if not custom else ""
    # "rgba": 全面が不透明なコマを RGB で保存していた頃の撮影結果を使い回さない
    key = sha(
        params,
        ep.fps,
        src.read_bytes(),
        (ep.lib / "fonts.css").read_bytes(),
        fonts,
        html_files(ep, src) if item["kind"] == "html" else [],
        "rgba",
    )
    fd = ep.work / "frames" / f"ov_{key}"
    if force or not fresh(fd / "done", key):
        if fd.exists():
            shutil.rmtree(fd)
        fd.mkdir()
        capture_html(
            ep,
            browser,
            src.as_uri() + "#" + urllib.parse.urlencode(params),
            fd,
            item["d"],
            item.get("clock", False),
            alpha=True,
        )
        mark(fd / "done", key)
    return fd


def faces_during(ep, topic, crop_ch, pos, d, force):
    """話題の pos 秒から d 秒の間に映る顔の、画面での範囲。(コマごとに最も大きい顔, それ以外の顔)"""
    size, leads, rest = frame_size(ep.video), [], []
    for clip, start, off, length, speed in timeline(topic):
        lo, hi = max(pos, off), min(pos + d, off + length)
        if hi - lo < 1 / ep.fps:
            continue
        found = find_faces(ep, start + (lo - off) * speed, start + (hi - off) * speed, force)
        turns = clip_turns(ep, clip)
        for at, faces in found["faces"]:
            who = next((w for a, b, w in turns if a <= at < b), ALL)
            crop = clip.get("crop") or crop_ch or "full" if who == ALL else ep.cfg["speakers"][who]
            seen = [box for f in faces if (box := on_screen(f, crop, size, ep.clip_size))]
            leads += seen[:1]
            rest += seen[1:]
    return leads, rest


def keep_off_faces(ep, topic, crop_ch, layers, force):
    """重ね表示 [(位置, 長さ, 描くもの, コマのフォルダ), ...] を、顔を隠さないようにずらす量(ピクセル)。ずらさないものは ()"""
    inks = [
        ink(fd, ep.fps) if item["kind"] in ("telop", "lower") else None for _, _, item, fd in layers
    ]
    shifts = []
    for i, (pos, d, item, _) in enumerate(layers):
        box = inks[i]
        if not box or not item.get("avoid", True):
            shifts.append(())
            continue
        others = [
            o
            for k, ((p, length, *_), o) in enumerate(zip(layers, inks, strict=True))
            if k != i and o and p < pos + d and pos < p + length
        ]
        leads, rest = faces_during(ep, topic, crop_ch, pos, d, force)
        (dx, dy), left = nudge(box, leads, [*rest, *others], ABOVE_SUBS if ep.wide else BOTTOM)
        if left:
            print(
                f"注意: 「{item.get('text') or item.get('name') or item['style']}」が顔に重なる。短くするか、出す時刻か style を変える"
            )
        shift = round(dx * ep.clip_size[0]), round(dy * ep.clip_size[1])
        shifts.append(shift if any(shift) else ())
    return shifts


def karaoke_colors(ep):
    """karaoke の字幕の (話した後の色, 話す前の色)。録画の上では、スタイルの accent は暗くて沈むので黄を使う"""
    if ep.wide:
        return KARAOKE_ON_VIDEO
    return tuple(bytes.fromhex(ep.style.get("accent", "#215496")[1:])), (0x76, 0x76, 0x76)


def karaoke_text(chunks, lo, hi, colors):
    """話した所まで色が変わる字幕の文。chunks は (文字のかたまり, 始まり, 終わり)、lo〜hi は字幕が出ている間(どれも話題の中の秒)。
    最後の語が hi より後に終わるときは、越える長さの分だけ手前から詰めて、字幕が消えるまでに色が変わり切るようにする"""
    last = chunks[-1][2]

    def cs(t):
        # Dialogue に書く時刻と同じ丸め方にそろえる
        return round(ass_sec(ass_ts(max(lo, min(t, (t + 2 * hi - last) / 2, hi)))) * 100)

    (r1, g1, b1), (r2, g2, b2) = colors
    text = f"{{\\1c&H{b1:02X}{g1:02X}{r1:02X}&\\2c&H{b2:02X}{g2:02X}{r2:02X}&}}"
    at = cs(lo)
    for chunk, a, b in chunks:
        if cs(a) > at:
            text += f"{{\\k{cs(a) - at}}}"
        at = cs(b)
        text += f"{{\\kf{at - cs(a)}}}{chunk}"
    return text


def build_topic(ep, e, ch, t, topic, frame, seg, force, browser=None):
    crop_ch = e["chapters"][ch - 1].get("crop")
    clips = topic.get("clips") or []
    if not clips:
        die(f"cuts.yaml: {ch}章「{topic['title']}」に clips がない")
    clean = CLEAN if ep.cfg["clean_audio"] else "highpass=f=70"
    v = ep.video
    head = ep.full_ass_head if ep.wide else ep.ass_head
    frame_key = (
        ("wide", ch, topic["title"], ep.cfg["topic_title"])
        if ep.wide
        else Path(str(frame) + ".key").read_text(encoding="utf-8")
    )
    key = sha("topic", clips, crop_ch, clean, head, ep.paper, ep.fps, frame_key, v.stat().st_size)
    layers = [
        (pos, d, item, render_overlay(ep, browser, item, force))
        for pos, d, item in [
            *chapter_band(ep, e, ch, t),
            *overlays(ep, topic, []),
            *graphic_layers(topic),
        ]
    ]
    shifts = keep_off_faces(ep, topic, crop_ch, layers, force)
    if layers:
        key = sha(
            key,
            [(pos, d, fd.name, *by) for (pos, d, _, fd), by in zip(layers, shifts, strict=True)],
        )
    specs = {k: topic[k] for k in ("in", "out") if k in topic}
    options = {k: topic[k] for k in ("fx", "join") if k in topic}
    luts = [
        lut_path(ep, grade).read_bytes()
        for c in clips
        if (grade := clip_fx(topic, c).get("grade", "")).startswith("lut:")
    ]
    if options or specs or luts:
        key = sha(key, options, specs, *luts)
    wins = windows(ep.work) if ep.karaoke else []
    # 字幕ごとの語の時刻。光らせない字幕は None
    sung = [
        [align_best(str(text), wins, float(s), float(e2)) for s, e2, text in c.get("subs") or []]
        for c in clips
    ]
    if ep.karaoke:
        key = sha(key, sung, karaoke_colors(ep))
    followed = [clip_turns(ep, c) for c in clips]
    areas = {who: ep.cfg["speakers"][who] for turns in followed for *_, who in turns if who != ALL}
    if any(followed):
        key = sha(key, followed, areas)
    out = seg / f"t{ch}{t}.mkv"
    if not force and fresh(out, key):
        return dur_of(out), False
    ass, inputs, fc = head, [], []
    style = "Full" if ep.wide else "Sub"
    join = transition(topic["join"])[0] if "join" in topic else None
    overlap = join_overlap(topic)
    rows = list(timeline(topic))
    n, end = len(rows), 0.0
    for i, (c, a, off, d, speed) in enumerate(rows):
        crop = c.get("crop") or crop_ch or "full"
        inputs += ["-ss", f"{a:.3f}", "-t", f"{d * speed:.3f}", "-i", v]
        fx = clip_fx(topic, c)
        src, vf = f"{i}:v", [crop_filter(crop, *ep.clip_size)]
        if followed[i]:
            screens = {who: crop_filter(area, *ep.clip_size) for who, area in areas.items()}
            parts, src = switch(src, f"f{i}", followed[i], {**screens, ALL: vf.pop()}, ep.fps)
            fc.extend(parts)
        af = f"[{i}:a]aresample=48000,{clean}"
        if speed != 1:
            vf.append(f"setpts=(PTS-STARTPTS)/{speed}")
            af = f"anullsrc=r=48000:cl=stereo:d={d}"
        if fx.get("smooth"):
            vf.append(f"minterpolate=fps={ep.fps}:mi_mode=mci")
        vf.extend([f"fps={ep.fps}", "setsar=1"])
        if speed != 1 or fx.get("smooth") or overlap:
            vf.extend([f"tpad=stop_mode=clone:stop_duration={d}", f"trim=duration={d}"])
        vf.extend(video_fx(ep, fx, d))
        if join is None:
            fade = min(d / 2, 0.25)
            vf.extend(
                [
                    f"fade=t=in:st=0:d={fade}:color=white",
                    f"fade=t=out:st={d - fade:.3f}:d={fade}:color=white",
                ]
            )
            af += f",afade=t=in:st=0:d=0.06,afade=t=out:st={d - 0.1:.3f}:d=0.1"
        if overlap:
            vf.extend(["format=gbrp", "setpts=PTS-STARTPTS", f"fps={ep.fps}", f"settb=1/{ep.fps}"])
            af += f",apad,atrim=duration={d},asetpts=N/SR/TB"
        fc.extend([f"[{src}]" + ",".join(vf) + f"[v{i}]", af + f"[a{i}]"])
        end = off + d
        limit = min(end - 0.03, rows[i + 1][2]) if i + 1 < n else end - 0.03
        for (s, e2, text), chunks in zip(c.get("subs") or [], sung[i], strict=True):
            s2, e3 = (
                max(off, topic_time(a, off, speed, s)),
                min(limit, topic_time(a, off, speed, e2)),
            )
            if e3 <= s2:
                continue
            if chunks:
                moved = [
                    (x, topic_time(a, off, speed, begin), topic_time(a, off, speed, until))
                    for x, begin, until in chunks
                ]
                text = karaoke_text(moved, s2, e3, karaoke_colors(ep))
            ass += f"Dialogue: 0,{ass_ts(s2)},{ass_ts(e3)},{style},,0,0,0,,{{\\pos(960,972)}}{str(text).replace(chr(10), chr(92) + 'N')}\n"
    if ep.wide and TOPIC_TITLE_POS[ep.cfg["topic_title"]]:
        title = re.sub(r"[{}\\\r\n]", " ", str(topic["title"]))
        ass += f"Dialogue: 1,0:00:00.00,{ass_ts(min(end, 3))},Full,Topic,0,0,0,,{{{TOPIC_TITLE_POS[ep.cfg['topic_title']]}\\fs40\\fad(150,350)}}{ch}  /  {title}\n"
    (seg / f"t{ch}{t}.ass").write_text(ass, encoding="utf-8")
    if overlap and n > 1:
        video, audio = "v0", "a0"
        for i in range(1, n):
            fc.append(
                f"[{video}][v{i}]xfade=transition={xfade(join)}:duration={overlap}:offset={rows[i][2]}[x{i}]"
            )
            fc.append(f"[{audio}][a{i}]acrossfade=d={overlap}[y{i}]")
            video, audio = f"x{i}", f"y{i}"
        fc.extend([f"[{video}]null[cv]", f"[{audio}]anull[ca]"])
    else:
        fc.append("".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[cv][ca]")
    cv = "cv"
    for k, ((pos, duration, _, fd), by) in enumerate(zip(layers, shifts, strict=True)):
        inputs += ["-framerate", str(ep.fps), "-i", fd / "%05d.png"]
        scale = "scale=1920:1080," if ep.wide else ""
        x, y = by or (0, 0)
        fc.append(
            f"[{n + k}:v]format=rgba,{scale}tpad=stop_mode=clone:stop_duration={duration},trim=duration={duration},setpts=PTS-STARTPTS+ceil({pos}/TB)[ov{k}]"
        )
        fc.append(f"[{cv}][ov{k}]overlay={x}:{y}:eof_action=pass:format=gbrp[cv{k}]")
        cv = f"cv{k}"
    n += len(layers)
    plain = {
        k: v for k, v in specs.items() if v["type"] not in GRAPHIC
    }  # 図形のつなぎは重ね表示として描いた
    layer = edges(ep, f"[{cv}]null", plain, end, ep.clip_size) if plain else None
    base = layer + "," if layer else f"[{cv}]"
    if not ep.wide:
        fc.append(base + f"pad=1920:1080:44:104:color={ep.paper}[pv]")
        base = f"[pv][{n}:v]overlay=0:0:format=gbrp,"
        inputs += ["-i", frame]
    fades = ""
    if "in" not in specs:
        fades += f"fade=t=in:st=0:d=0.3:color={ep.paper},"
    if "out" not in specs:
        fades += f"fade=t=out:st={end - 0.3:.3f}:d=0.3:color={ep.paper},"
    fc.append(
        f"{base}format=rgb24,subtitles=seg/t{ch}{t}.ass:fontsdir={FONT_CACHE},format=rgb24,{fades}{TOYUV}[v]"
    )
    fc.append("[ca]loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,asetpts=N/SR/TB[a]")
    write_seg(ep, inputs, ";".join(fc), end, out)
    mark(out, key)
    return end, True
