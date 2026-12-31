"""スライドの区間(録画がない話題と図解)"""

import hashlib
import json
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .browser import capture_html, capture_seq, html_files, media_hash, new_page
from .common import FONT_CACHE, TOYUV, ass_ts, dur_of, fresh, mark, run, sha
from .edit import edges, enc


def slide_name(ch, t, s=None):
    """録画がない話題のナレーション原稿の見出し名(narration.md の「## t1-1」)。章も話題も 1 から数える。
    slides(複数枚)の話題は、スライドごとに「## t1-1.1」「## t1-1.2」…"""
    return f"t{ch}-{t + 1}" + (f".{s + 1}" if s is not None else "")


DIAGRAM_KINDS = (
    "cycle",
    "hub",
    "layers",
    "matrix",
    "flow",
    "compare",
    "cards",
    "bars",
    "share",
    "stats",
    "timeline",
    "tree",
    "table",
    "waterfall",
    "line",
    "roadmap",
    "plot",
    "voices",
    "board",
    "funnel",
    "stack",
    "combo",
    "tornado",
    "lanes",
    "branch",
    "marks",
)  # 図解のスライド(assets/diagram.js が描く)
SLIDE_KINDS = ("text", "shot", "image", "html", *DIAGRAM_KINDS)


def topic_slides(topic):
    """話題のスライド: [(番号 or None, スライド)]。slides(複数枚)なら番号つき、slide(1 枚)なら None"""
    if topic.get("slides"):
        return [(i, x if isinstance(x, dict) else {}) for i, x in enumerate(topic["slides"])]
    if topic.get("slide"):
        return [(None, topic["slide"])]
    return []


def slide_seg_name(ch, t, s):
    return f"t{ch}{t}" + (f"_{s}" if s is not None else "")


def slide_timing(ep, name, narr, first, last, sec=None):
    """スライド 1 枚の (声の前の間, 声の長さ, 全体の長さ)。話題の途中のスライドは間を短くする。sec は声の長さが分かっているとき"""
    wav = ep.work / "narr" / f"{name}.wav"
    text = narr.get(name, "")
    nd = sec or (dur_of(wav) if text and wav.exists() else max(len(text) / ep.cps, 4.0))
    lead, tail = (0.4 if first else 0.25), (0.8 if last else 0.45)
    return lead, nd, lead + nd + tail


def sub_lines(text, width=28):
    """ナレーションの原稿を字幕の単位(2 行・1 行 width 字まで)に分ける"""

    def allowed(s, i):
        return s[i] not in "、。！？!?）」』】" and s[i - 1] not in "（「『【"

    def priority(s, i, target):
        return s[i - 1] not in "、。", abs(i - target)

    lines = []
    for sent in re.split(r"(?<=[。！？!?])(?![、。！？!?）」』】])", text):
        sent = sent.strip()
        while sent:
            # 字幕の切れ目と、その中の改行の両方で禁則を守れる位置を選ぶ
            limit = min(width * 2, len(sent))
            cuts = [i for i in range(1, limit + 1) if i == len(sent) or allowed(sent, i)]
            cuts.sort(key=lambda i: (i != len(sent), priority(sent, i, min(len(sent) / 2, limit))))
            for cut in cuts:
                if cut <= width:
                    lines.append(sent[:cut])
                    break
                breaks = [i for i in range(cut - width, width + 1) if allowed(sent, i)]
                if breaks:
                    i = min(breaks, key=lambda i: priority(sent, i, cut / 2))
                    lines.append(sent[:i] + "\\N" + sent[i:cut])
                    break
            else:  # 記号だけが続き、禁則を満たせない
                cut = width
                lines.append(sent[:cut])
            sent = sent[cut:]
    return lines


def render_slide(
    ep, b, e, ch, t, s, sl, d, libkey, fdir, force, lead=0.4, voice=None, say="", still=False
):
    """スライドの映像の素を作る。('still', png) / ('seq', フレームのフォルダ) / ('gif', png, gif, (x, y, w, h)) と、内容のハッシュを返す。
    text / shot / image は lib/slide.html の静止画。image の gif は、静止画の #fig の位置に gif を重ねて動かす。
    html は digest/ 以下の HTML を開き、CSS アニメーション(document.getAnimations())を時刻指定で1フレームずつ撮る。
    図解(DIAGRAM_KINDS)は lib/slide.html を同じように撮る。lead(声が始まる秒)・voice(声の長さ)・say(ナレーションの原稿)で、
    原稿に要素の名前が出るころに要素を出す。still なら html と図解も最後の 1 コマだけを撮る(絵コンテ用)"""
    kind = sl.get("kind", "text")
    tag = f"{ch}_{t}" + (f"_{s}" if s is not None else "")
    color = e["chapters"][ch - 1].get("color")
    hs = "#" + f"ch={ch}&topic={t}" + (f"&s={s}" if s is not None else "")
    where = f"本編 {ch}-{t + 1}" + (f".{s + 1}" if s is not None else "")
    if kind == "html":
        src = ep.digest / sl["html"]
        key = sha(
            "html",
            libkey,
            sl,
            color,
            src.read_bytes(),
            round(d, 2),
            ep.fps,
            ep.full,
            html_files(ep, src),
        )
        fd = fdir / f"html_{tag}"
        if force or not fresh(fd / "done", key):
            if fd.exists():
                shutil.rmtree(fd)
            fd.mkdir()
            capture_html(
                ep,
                b,
                src.as_uri() + hs + f"&nd={d:.2f}",
                fd,
                d,
                sl.get("clock", False),
                still=still,
            )
            (fd / "done").touch()
            mark(fd / "done", key)
        return ("seq", fd), key
    if kind in DIAGRAM_KINDS:
        voice = max(d - lead - 0.6, 1.0) if voice is None else voice
        lib = ep.lib / "slide.html"
        key = sha(
            "diagram",
            libkey,
            sl,
            color,
            e.get("slide_font"),
            e.get("slide_paper"),
            lib.read_bytes(),
            round(d, 2),
            round(lead, 2),
            round(voice, 2),
            say,
            ep.fps,
            *([media_hash(ep, sl["marks"]["image"])] if kind == "marks" else []),
        )
        fd = fdir / f"diagram_{tag}"
        if force or not fresh(fd / "done", key):
            if fd.exists():
                shutil.rmtree(fd)
            fd.mkdir()
            pg = new_page(b, *ep.slide_size)
            pg.goto(
                lib.as_uri()
                + hs
                + f"&nd={d:.2f}&lead={lead:.2f}&voice={voice:.2f}&say={urllib.parse.quote(say)}"
            )
            for x in capture_seq(ep, pg, fd, d, check=True, still=still):
                print(f"警告: {where} の図解({kind}): {x}")
            pg.close()
            (fd / "done").touch()
            mark(fd / "done", key)
        return ("seq", fd), key
    png = fdir / f"slide_{tag}.png"
    img = sl.get("image")
    key = sha(
        "slide",
        libkey,
        sl,
        color,
        e.get("slide_font"),
        e.get("slide_paper"),
        media_hash(ep, img) if img else "",
    )
    gif = img and str(img).lower().endswith(".gif")
    if force or not fresh(png, key) or (gif and not Path(str(png) + ".rect").exists()):
        sp = new_page(b, *ep.slide_size)
        sp.goto((ep.lib / "slide.html").as_uri() + hs)
        sp.wait_for_function("window.READY === true")
        # 文字が多いと slide.html が zoom で縮める。読みにくい大きさまで縮んだものと、縮めても入らないものを知らせる
        zoom, over = sp.evaluate("""() => { const s = document.getElementById('s');
          return [Math.min(1, ...[...s.querySelectorAll('*')].map((el) => parseFloat(el.style.zoom) || 1)), s.scrollHeight > s.clientHeight + 1]; }""")
        if over:
            print(f"警告: {where} のスライド({kind}): 文字を縮めても入りきっていない(箇条を減らす)")
        elif zoom < 0.8:
            print(
                f"警告: {where} のスライド({kind}): 文字を {zoom:.2f} 倍に縮めている(箇条を減らすか、2 枚に分ける)"
            )
        if gif:  # gif は静止画の上に重ねる。#fig の画像の位置と大きさ(object-fit: contain の実寸)を控える
            rect = sp.evaluate("""() => { const im = document.querySelector('#fig'); const r = im.getBoundingClientRect();
              const k = Math.min(r.width / im.naturalWidth, r.height / im.naturalHeight); const w = im.naturalWidth * k, h = im.naturalHeight * k;
              im.style.visibility = 'hidden'; return [r.x + (r.width - w) / 2, r.y + (r.height - h) / 2, w, h].map(Math.round); }""")
            Path(str(png) + ".rect").write_text(json.dumps(rect), encoding="utf-8")
        sp.screenshot(path=str(png))
        sp.close()
        mark(png, key)
    if gif:
        return (
            "gif",
            png,
            ep.digest / img,
            json.loads(Path(str(png) + ".rect").read_text(encoding="utf-8")),
        ), key
    return ("still", png), key


def build_slide_seg(ep, ch, t, s, frame, vis, vkey, seg, narr, first, last, force, topic):
    """録画がない話題のスライド 1 枚: 映像の素を枠に入れ、ナレーションを声と字幕にする。
    話題の最初のスライドは画面全体をフェードインし、最後のスライドは画面全体をフェードアウトする。間のスライドは枠を残し、中身だけを入れ替える"""
    name = slide_name(ch, t, s)
    wav = ep.work / "narr" / f"{name}.wav"
    text = narr.get(name, "")
    has = bool(text) and wav.exists()
    lead, nd, d = slide_timing(ep, name, narr, first, last)
    key = sha(
        "slide2",
        ep.sub_x,
        Path(str(frame) + ".key").read_text(encoding="utf-8")
        if frame
        else ("full", ep.cfg["full_subs"], ep.full_ass_head),
        vkey,
        text,
        hashlib.sha256(wav.read_bytes()).hexdigest() if has else "",
        ep.ass_head,
        ep.paper,
        ep.fps,
        first,
        last,
        round(d, 3),
    )
    lines = sub_lines(text, ep.line_width) if not ep.full or ep.cfg["full_subs"] else []
    if lines:
        key = sha(key, lines)
    specs = {k: topic[k] for k, active in (("in", first), ("out", last)) if active and k in topic}
    if specs:
        key = sha(key, specs)
    sn = slide_seg_name(ch, t, s)
    out = seg / f"{sn}.mkv"
    if not force and fresh(out, key):
        return dur_of(out), False
    ass = ep.full_ass_head if ep.full else ep.ass_head
    total_chars = sum(len(x) for x in lines) or 1
    at = lead
    for x in lines:  # 字幕の表示時間は文字数で按分する
        span = nd * len(x) / total_chars
        pos = ep.full_pos if ep.full else f"{ep.sub_x},972"
        ass += f"Dialogue: 0,{ass_ts(at)},{ass_ts(min(at + span, d - 0.05))},{'Full' if ep.full else 'Sub'},,0,0,0,,{{\\pos({pos})}}{x}\n"
        at += span
    (seg / f"{sn}.ass").write_text(ass, encoding="utf-8")
    audio = (
        ["-i", wav]
        if has
        else ["-f", "lavfi", "-t", f"{d:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
    )
    af = (
        f"[1:a]aresample=48000,loudnorm=I=-17:TP=-1.5:LRA=11,aresample=48000,asetpts=N/SR/TB,adelay={int(lead * 1000)}:all=1,apad[a]"
        if has
        else "[1:a]anull[a]"
    )
    extra, pre = [], ""
    W, H = ep.size if ep.full else (1344, 756)
    gi = 2 if ep.full else 3  # gif の入力番号(全画面では枠の画像を入れない)
    if vis[0] == "seq":
        vin = ["-framerate", ep.fps, "-i", vis[1] / "%05d.jpg"]
        layer = f"[0:v]scale={W}:{H}:in_color_matrix=bt601:in_range=pc:out_range=pc:flags=lanczos,format=gbrp,fps={ep.fps},tpad=stop_mode=clone:stop_duration={d:.3f},trim=duration={d:.3f}"
    else:
        vin = ["-loop", "1", "-framerate", ep.fps, "-t", f"{d:.3f}", "-i", vis[1]]
        layer = f"[0:v]scale={W}:{H}:flags=lanczos,format=gbrp,fps={ep.fps}"
        if vis[0] == "gif":
            x, y, w, h = vis[3]
            if (
                ep.full
            ):  # 静止画は 1344x756 で描いて全画面に拡大するので、gif の位置と大きさも同じ比で
                k = W / ep.slide_size[0]
                x, y, w, h = round(x * k), round(y * k), round(w * k), round(h * k)
            extra = ["-ignore_loop", "0", "-t", f"{d:.3f}", "-i", vis[2]]
            pre = f"[{gi}:v]fps={ep.fps},scale={w}:{h}:flags=lanczos,format=rgba[g];"
            layer = f"{layer}[bg];[bg][g]overlay={x}:{y}:format=gbrp:eof_action=repeat"
    fx = []
    if not first:
        fx.append(f"fade=t=in:st=0:d=0.2:color={ep.paper}")
    if not last:
        fx.append(f"fade=t=out:st={d - 0.2:.3f}:d=0.2:color={ep.paper}")
    layer = edges(ep, layer, specs, d, (W, H))
    whole = ([f"fade=t=in:st=0:d=0.3:color={ep.paper}"] if first and "in" not in specs else []) + (
        [f"fade=t=out:st={d - 0.3:.3f}:d=0.3:color={ep.paper}"]
        if last and "out" not in specs
        else []
    )
    if ep.full:  # 枠なし: スライドが画面全体。話題の中のスライドの入れ替えも、画面全体を溶かす
        fc = (
            pre
            + layer
            + "".join("," + f for f in fx)
            + f",format=rgb24,subtitles=seg/{sn}.ass:fontsdir={FONT_CACHE},format=rgb24,"
            + "".join(f + "," for f in whole)
            + f"{TOYUV}[v];{af}"
        )
        frame_in = []
    else:
        fc = (
            pre
            + layer
            + "".join("," + f for f in fx)
            + f",pad=1920:1080:44:104:color={ep.paper}[pv];"
            f"[pv][2:v]overlay=0:0:format=gbrp,format=rgb24,subtitles=seg/{sn}.ass:fontsdir={FONT_CACHE},format=rgb24,"
            + "".join(f + "," for f in whole)
            + f"{TOYUV}[v];{af}"
        )
        frame_in = ["-i", frame]
    run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            *vin,
            *audio,
            *frame_in,
            *extra,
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
    mark(out, key)
    return d, True


def card_sub_pos(ep, name):
    # 締めカードの最下端には出典(credit)が出るので、横型ではその分だけ字幕を上げる
    if name == "outro" and ep.cfg["credit"] and not ep.portrait:
        return "960,975"
    return ep.full_pos
