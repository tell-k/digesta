"""本編の切り抜き: カット・つなぎ・テロップ・効果"""
import math, re, shutil, urllib.error, urllib.parse, urllib.request
from pathlib import Path
from functools import cache

from .common import CLEAN, FONT_CACHE, RGB_IN, TAG, TOPIC_TITLE_POS, TOYUV, ass_ts, die, dur_of, fresh, mark, run, sha
from .browser import capture_html, html_files


def crop_filter(crop, width, height):
    if crop == "full":  # スライド領域の指定なし: 画面全体を使う
        return f"scale={width}:{height}:force_original_aspect_ratio=decrease:flags=lanczos:{RGB_IN},pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:white"
    w, h, *_ = (int(x) for x in str(crop).split(":"))
    if abs(w / h - 16 / 9) < 0.02:
        return f"crop={crop},scale={width}:{height}:flags=lanczos:{RGB_IN}"
    if w / h < 16 / 9:
        return f"crop={crop},scale=-2:{height}:flags=lanczos:{RGB_IN},pad={width}:{height}:(ow-iw)/2:0:white"
    return f"crop={crop},scale={width}:-2:flags=lanczos:{RGB_IN},pad={width}:{height}:0:(oh-ih)/2:white"


def enc(ep):
    return ["-c:v", "libx264", "-preset", "fast", "-crf", "15", *TAG, "-r", str(ep.fps), "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2"]


def transition(spec):
    if not isinstance(spec, dict) or not isinstance(spec.get("type"), str):
        raise ValueError("トランジションに type が必要")
    name = spec["type"]
    if name == "cut":
        return name, 0.0
    d = float(spec.get("d", 0.3))
    if not 0 < d <= 60:
        raise ValueError("トランジションの d は0秒より長く60秒以内")
    return name, d


def xfade(name):
    return {"flash": "fadewhite", "dip": "fadeblack"}.get(name, name)


def clip_fx(topic, clip):
    return {**topic.get("fx", {}), **clip.get("fx", {})}


def timeline(topic):
    off = 0.0
    overlap = transition(topic["join"])[1] if "join" in topic else 0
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
            raise ValueError("grade は文字列")
        if grade.startswith("lut:"):
            if not lut_path(ep, grade).is_file() or not re.fullmatch(r"\.\w+", lut_path(ep, grade).suffix):
                raise ValueError(f"LUT がない: {grade}")
        elif grade not in ("", "warm", "cool", "film", "mono"):
            raise ValueError(f"知らない grade: {grade}")
    for side in ("in", "out", "join"):
        if side not in topic:
            continue
        name, d = transition(topic[side])
        if name != "cut" and xfade(name) not in transition_names():
            raise ValueError(f"知らないトランジション: {name}")
        targets = lengths if side == "join" else lengths[:1] if side == "in" else lengths[-1:]
        if any(d > length / 2 for length in targets):
            raise ValueError(f"{side} の d は clip の長さの半分まで")


@cache
def transition_names():
    help_text = run(["ffmpeg", "-hide_banner", "-h", "filter=xfade"]).stdout
    return set(re.findall(r"^\s+(\w+)\s+\d+\s+\S*FV", help_text, re.M))


def video_fx(ep, fx, duration):
    filters = []
    width, height = ep.clip_size
    if fx.get("kenburns"):
        t = f"t/{duration}" if fx["kenburns"] == "in" else f"1-t/{duration}"
        filters.extend([f"scale=w='2*ceil({width//2}*(1+0.12*({t})))':h='2*ceil({height//2}*(1+0.12*({t})))':eval=frame",
                        f"crop={width}:{height}", "setsar=1"])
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
            filters.append({"warm": "colortemperature=temperature=5200", "cool": "colortemperature=temperature=8500",
                            "film": "curves=preset=vintage,eq=saturation=0.85", "mono": "hue=s=0"}[grade])
    if fx.get("vignette"):
        filters.append("vignette=PI/5")
    if fx.get("letterbox"):
        filters.extend(["drawbox=0:0:iw:92:black:t=fill", "drawbox=0:ih-92:iw:92:black:t=fill"])
    return filters


def edges(ep, layer, specs, duration, size):
    """単色とだけ合成し、区切りの尺を保つ。"""
    for side, spec in specs.items():
        name, d = transition(spec)
        if name == "cut":
            continue
        if d > duration / 2:
            die(f"{side} の d は区切りの長さの半分まで")
        color = {"flash": "white", "dip": "black"}.get(name, ep.paper)
        inputs = "[paper][content]" if side == "in" else "[content][paper]"
        offset = 0 if side == "in" else duration - d
        norm = f"format=gbrp,setsar=1,setpts=PTS-STARTPTS,fps={ep.fps},settb=1/{ep.fps}"
        layer += (f",{norm}[content];color=c={color}:s={size[0]}x{size[1]}:r={ep.fps}:d={d},{norm}[paper];"
                  f"{inputs}xfade=transition={xfade(name)}:duration={d}:offset={offset}")
    if specs:
        layer += f",tpad=stop_mode=clone:stop_duration={duration},trim=duration={duration}"
    return layer


def topic_time(start, off, speed, at):
    return off + (float(at) - start) / speed


def overlays(ep, topic, warns):
    spans = []
    for field, kind, required, default in (("telop", "telop", "text", 2.5), ("lower_third", "lower", "name", 4), ("overlays", "html", "html", 3)):
        if field not in topic:
            continue
        if not topic.get("clips") or not isinstance(topic[field], list):
            raise ValueError(f"{field} は clips の話題にリストで指定する")
        for item in topic[field]:
            if not isinstance(item, dict) or not item.get(required):
                raise ValueError(f"{field} に {required} が必要")
            at = float(item.get("at", -1))
            for clip, start, off, length, speed in timeline(topic):
                if start <= at < float(clip["end"]):
                    break
            else:
                raise ValueError(f"{field} の at={at} が clips の範囲外")
            pos = topic_time(start, off, speed, at)
            d = (float(item["end"]) - at) / speed if "end" in item else float(item.get("d", default))
            if not math.isfinite(d) or d <= 0:
                raise ValueError(f"{field} の表示時間が不正")
            params = dict(item, kind=kind, d=d)
            if kind == "telop":
                style = params.setdefault("style", "impact")
                if style not in ("impact", "keyword", "quote"):
                    raise ValueError(f"telop の style が不正: {style}")
                if style != "quote" and len(str(item["text"])) > (16 if style == "impact" else 8):
                    warns.append(f"telop が長い: {item['text']}")
                if any(a < pos + d and pos < b for a, b in spans):
                    warns.append(f"telop が重なる: {at}秒")
                spans.append((pos, pos + d))
            if kind == "html":
                src = (ep.digest / item["html"]).resolve()
                if not src.is_relative_to(ep.digest) or not src.is_file():
                    raise ValueError(f"overlays の HTML が digest 以下にない: {item['html']}")
            yield pos, d, params


def render_overlay(ep, browser, item, force):
    custom = item["kind"] == "html"
    src = ep.digest / item["html"] if custom else ep.lib / "overlay.html"
    params = dict(item, font=re.sub(r" Bold$", "", ep.style.get("subtitle_font", "sans-serif")),
                  accent=ep.style.get("accent", "#215496"))
    if ep.wide:
        params["layout"] = "wide"
    # "rgba": 全面が不透明なコマを RGB で保存していた頃の撮影結果を使い回さない
    key = sha(params, ep.fps, src.read_bytes(), (ep.lib / "fonts.css").read_bytes(), html_files(ep, src) if custom else [], "rgba")
    fd = ep.work / "frames" / f"ov_{key}"
    if force or not fresh(fd / "done", key):
        if fd.exists():
            shutil.rmtree(fd)
        fd.mkdir()
        capture_html(ep, browser, src.as_uri() + "#" + urllib.parse.urlencode(params), fd, item["d"], item.get("clock", False), alpha=True)
        (fd / "done").touch()
        mark(fd / "done", key)
    return fd


def build_topic(ep, e, ch, t, topic, frame, seg, force, browser=None):
    crop_ch = e["chapters"][ch - 1].get("crop")
    clips = topic.get("clips") or []
    if not clips:
        die(f"cuts.yaml: {ch}章「{topic['title']}」に clips がない")
    clean = CLEAN if ep.cfg["clean_audio"] else "highpass=f=70"
    v = ep.video
    head = ep.full_ass_head if ep.wide else ep.ass_head
    frame_key = ("wide", ch, topic["title"], ep.cfg["topic_title"]) if ep.wide else Path(str(frame) + ".key").read_text(encoding="utf-8")
    key = sha("topic", clips, crop_ch, clean, head, ep.paper, ep.fps, frame_key, v.stat().st_size)
    layers = [(pos, d, render_overlay(ep, browser, item, force)) for pos, d, item in overlays(ep, topic, [])]
    if layers:
        key = sha(key, [(pos, d, fd.name) for pos, d, fd in layers])
    specs = {k: topic[k] for k in ("in", "out") if k in topic}
    options = {k: topic[k] for k in ("fx", "join") if k in topic}
    luts = [lut_path(ep, grade).read_bytes() for c in clips
            if (grade := clip_fx(topic, c).get("grade", "")).startswith("lut:")]
    if options or specs or luts:
        key = sha(key, options, specs, *luts)
    out = seg / f"t{ch}{t}.mkv"
    if not force and fresh(out, key):
        return dur_of(out), False
    ass, inputs, fc = head, [], []
    style = "Full" if ep.wide else "Sub"
    join, overlap = transition(topic["join"]) if "join" in topic else (None, 0)
    rows = list(timeline(topic))
    n = len(rows)
    for i, (c, a, off, d, speed) in enumerate(rows):
        crop = c.get("crop") or crop_ch or "full"
        inputs += ["-ss", f"{a:.3f}", "-t", f"{d * speed:.3f}", "-i", v]
        fx = clip_fx(topic, c)
        vf = [crop_filter(crop, *ep.clip_size)]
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
            vf.extend([f"fade=t=in:st=0:d={fade}:color=white", f"fade=t=out:st={d - fade:.3f}:d={fade}:color=white"])
            af += f",afade=t=in:st=0:d=0.06,afade=t=out:st={d - 0.1:.3f}:d=0.1"
        if overlap:
            vf.extend(["format=gbrp", "setpts=PTS-STARTPTS", f"fps={ep.fps}", f"settb=1/{ep.fps}"])
            af += f",apad,atrim=duration={d},asetpts=N/SR/TB"
        fc.extend([f"[{i}:v]" + ",".join(vf) + f"[v{i}]", af + f"[a{i}]"])
        end = off + d
        limit = min(end - 0.03, rows[i+1][2]) if i + 1 < n else end - 0.03
        for s, e2, text in c.get("subs") or []:
            s2, e3 = max(off, topic_time(a, off, speed, s)), min(limit, topic_time(a, off, speed, e2))
            if e3 <= s2:
                continue
            ass += f"Dialogue: 0,{ass_ts(s2)},{ass_ts(e3)},{style},,0,0,0,,{{\\pos(960,972)}}{str(text).replace(chr(10), chr(92) + 'N')}\n"
    if ep.wide and TOPIC_TITLE_POS[ep.cfg["topic_title"]]:
        title = re.sub(r"[{}\\\r\n]", " ", str(topic["title"]))
        ass += f"Dialogue: 1,0:00:00.00,{ass_ts(min(end, 3))},Full,Topic,0,0,0,,{{{TOPIC_TITLE_POS[ep.cfg['topic_title']]}\\fs40\\fad(150,350)}}{ch}  /  {title}\n"
    (seg / f"t{ch}{t}.ass").write_text(ass, encoding="utf-8")
    if overlap and n > 1:
        video, audio = "v0", "a0"
        for i in range(1, n):
            fc.append(f"[{video}][v{i}]xfade=transition={xfade(join)}:duration={overlap}:offset={rows[i][2]}[x{i}]")
            fc.append(f"[{audio}][a{i}]acrossfade=d={overlap}[y{i}]")
            video, audio = f"x{i}", f"y{i}"
        fc.extend([f"[{video}]null[cv]", f"[{audio}]anull[ca]"])
    else:
        fc.append("".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[cv][ca]")
    cv = "cv"
    for k, (pos, duration, fd) in enumerate(layers):
        inputs += ["-framerate", str(ep.fps), "-i", fd / "%05d.png"]
        scale = "scale=1920:1080," if ep.wide else ""
        fc.append(f"[{n+k}:v]format=rgba,{scale}tpad=stop_mode=clone:stop_duration={duration},trim=duration={duration},setpts=PTS-STARTPTS+ceil({pos}/TB)[ov{k}]")
        fc.append(f"[{cv}][ov{k}]overlay=0:0:eof_action=pass:format=gbrp[cv{k}]")
        cv = f"cv{k}"
    n += len(layers)
    layer = edges(ep, f"[{cv}]null", specs, end, ep.clip_size) if specs else None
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
    fc.append(f"{base}format=rgb24,subtitles=seg/t{ch}{t}.ass:fontsdir={FONT_CACHE},format=rgb24,{fades}{TOYUV}[v]")
    fc.append("[ca]loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,asetpts=N/SR/TB[a]")
    run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-t", f"{end:.3f}", *enc(ep), out], cwd=ep.work)
    mark(out, key)
    return end, True
