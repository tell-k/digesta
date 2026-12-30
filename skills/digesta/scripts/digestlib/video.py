"""動画のビルド(video)と status"""

import argparse
import hashlib
import itertools
import math
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

from .bgm import cmd_bgm
from .browser import browser
from .chars import char_key, chars_spec, render_wipe, wipe_foot_css, wipe_key
from .check import check_texts
from .common import (
    AUDIO_EXT,
    BGM_EQ,
    FONT_CACHE,
    RGB_IN,
    SKILL,
    TAG,
    TOYUV,
    VIDEO_EXT,
    ass_ts,
    caption_cues,
    die,
    dur_of,
    fresh,
    glossary,
    mark,
    run,
    sha,
    ts,
    write_captions,
)
from .edit import build_topic, enc
from .narration import cmd_narration, gemini_key_source
from .prepare import ep_slice, sync_lib
from .slides import (
    build_slide_seg,
    card_sub_pos,
    render_slide,
    slide_name,
    slide_seg_name,
    slide_timing,
    sub_lines,
    topic_slides,
)


def cmd_video(ep, a):
    ep.need_digest()
    errs, warns = check_texts(ep)
    for w in warns:
        print("注意:", w)
    if errs:
        for x in errs:
            print("誤り:", x)
        die(f"{len(errs)} 件の誤りを直してから video を実行する(digest.py plan で確かめられる)")
    libkey = sync_lib(ep)
    e = ep.episode()
    libkey = sha(
        libkey,
        sorted((c, char_key(ep, c)) for c in {x.get("char") for x in e.get("chapters", [])} if c),
    )
    cuts = ep.cuts()
    chapters = e.get("chapters") or []
    if not chapters:
        die("episode.yaml に chapters がない")
    narr = cmd_narration(ep, argparse.Namespace(only=None, force=False), quiet=True)
    seg = ep.work / "seg"
    seg.mkdir(exist_ok=True)
    fdir = ep.work / "frames"
    fdir.mkdir(exist_ok=True)
    made = []

    # カードの並び。ナレーション原稿があるものだけ出す(ending はグラレコ画像があるときだけ)
    img = ep.image("1920")
    # layout: full では、full_cards に挙げたカードだけを出す
    plan = [("opening", "id=opening", 0.7, ep_slice(e, "opening"))] if ep.card_on("opening") else []
    for ch in chapters:
        n = ch["n"]
        if ep.card_on("chapter"):
            plan.append((f"ch{n}", f"id=chapter&ch={n}", 0.7, ep_slice(e, "chapter", n)))
        plan += [("topic", n, t) for t in range(len(cuts.get(n, [])))]
        if ch.get("recap") and ep.card_on("recap"):
            plan.append((f"recap{n}", f"id=recap&ch={n}", 0.8, ep_slice(e, "recap", n)))
    if e.get("ending") and img.exists() and ep.card_on("ending"):
        plan.append(
            (
                "ending",
                f"id=ending&img={urllib.parse.quote(img.as_uri(), safe=':/')}",
                1.5,
                ep_slice(e, "ending"),
            )
        )
    if e.get("outro") and ep.card_on("outro"):
        plan.append(("outro", "id=outro", 3.0, ep_slice(e, "outro")))
    if not any(x[0] != "topic" for x in plan):
        die("カードが 1 枚もない。layout: full でも full_cards に opening か outro を 1 つは入れる")
    last_card = [p[0] for p in plan if p[0] != "topic"][-1]

    p = b = pg = None

    def page():
        nonlocal p, b, pg
        if pg is None:
            p, b, pg = browser(*ep.size)
        return pg

    order, talk = [], {}  # talk: 区切りごとに (ナレーションを喋るか, カードか)。ワイプが使う
    for item in plan:
        if item[0] == "topic":
            _, ch, t = item
            sls = topic_slides(cuts[ch][t])
            frame = None if ep.full or (ep.wide and not sls) else fdir / f"frame_{ch}_{t}.png"
            fkey = sha("frame", libkey, ep_slice(e, "frame", ch), t)
            if frame and (a.force or not fresh(frame, fkey)):
                pg_ = page()
                pg_.goto((ep.lib / "frame.html").as_uri() + f"#ch={ch}&topic={t}")
                pg_.reload()
                pg_.wait_for_function("window.READY === true")
                pg_.screenshot(path=str(frame), omit_background=True)
                mark(frame, fkey)
            if sls:
                page()
                for k, (s_, sl) in enumerate(sls):
                    first, last = k == 0, k == len(sls) - 1
                    lead0, nd0, d0 = slide_timing(ep, slide_name(ch, t, s_), narr, first, last)
                    vis, vkey = render_slide(
                        ep,
                        b,
                        e,
                        ch,
                        t,
                        s_,
                        sl,
                        d0,
                        libkey,
                        fdir,
                        a.force,
                        lead0,
                        nd0,
                        narr.get(slide_name(ch, t, s_), ""),
                    )
                    d, did = build_slide_seg(
                        ep,
                        ch,
                        t,
                        s_,
                        frame,
                        vis,
                        vkey,
                        seg,
                        narr,
                        first,
                        last,
                        a.force,
                        cuts[ch][t],
                    )
                    sn = slide_seg_name(ch, t, s_)
                    if did:
                        made.append(sn)
                        print(
                            f"本編 {ch}-{t + 1}"
                            + (f".{s_ + 1}" if s_ is not None else "")
                            + f"「{cuts[ch][t]['title']}」 {sl.get('kind', 'text')} {d:.1f}s"
                        )
                    order.append(sn)
                    talk[sn] = (
                        bool(narr.get(slide_name(ch, t, s_))),
                        False,
                        slide_name(ch, t, s_),
                        lead0,
                    )
                continue
            if any(cuts[ch][t].get(k) for k in ("telop", "lower_third", "overlays")):
                page()
            d, did = build_topic(ep, e, ch, t, cuts[ch][t], frame, seg, a.force, b)
            if did:
                made.append(f"t{ch}{t}")
                print(f"本編 {ch}-{t + 1}「{cuts[ch][t]['title']}」 {d:.1f}s")
            order.append(f"t{ch}{t}")
            talk[f"t{ch}{t}"] = (False, False, None, 0.0)
            continue
        name, h, tail, used = item
        wav = ep.work / "narr" / f"{name}.wav"
        has_narr = name in narr and wav.exists()
        nd = dur_of(wav) if has_narr else 5.0
        out = seg / f"c_{name}.mkv"
        csubs = bool(ep.cfg["card_subs"]) and has_narr
        lines = sub_lines(narr[name], ep.line_width) if csubs else []
        foot_css = wipe_foot_css(ep, name, csubs)
        key = sha(
            "card",
            libkey,
            used,
            h,
            tail,
            ep.fps,
            name == last_card,
            ep.full,
            ep.card_overlay,
            hashlib.sha256(wav.read_bytes()).hexdigest() if has_narr else nd,
            img.stat().st_mtime if name == "ending" else 0,
            ep.paper,
            "thumb2" if name == "opening" else "",
            (ep.card_ass_head, narr.get(name), lines, card_sub_pos(ep, name)) if csubs else "",
            foot_css,
        )
        if a.force or not fresh(out, key):
            pg_ = page()
            pg_.goto((ep.lib / "cards.html").as_uri() + "#" + h + f"&nd={nd:.2f}")
            pg_.reload()
            pg_.wait_for_function("window.READY === true")
            if foot_css:
                pg_.add_style_tag(content=foot_css)
            d = max(pg_.evaluate("window.END") / 1000 + 1.0, 0.5 + nd + tail)
            nf = math.ceil(d * ep.fps)
            fd = seg / f"c_{name}"
            fd.mkdir(exist_ok=True)
            for f in fd.glob("*.jpg"):
                f.unlink()
            for i in range(nf):
                pg_.evaluate(f"seek({i * 1000 / ep.fps})")
                pg_.screenshot(path=str(fd / f"{i:05d}.jpg"), type="jpeg", quality=95)
            d = nf / ep.fps
            fo = 1.2 if name == last_card else 0.3  # 最後のカードはゆっくり消す
            audio = ["-i", wav] if has_narr else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
            af = (
                "[1:a]aresample=48000,loudnorm=I=-17:TP=-1.5:LRA=11,aresample=48000,asetpts=N/SR/TB,adelay=500:all=1,apad[a]"
                if has_narr
                else "[1:a]anull[a]"
            )
            sub = ""
            if not csubs:
                (seg / f"c_{name}.ass").unlink(missing_ok=True)
            if csubs:
                # ナレーションの字幕: カードを 88% に縮めて上に寄せ、下にできた帯に出す(カードの文字と重ならない)
                # layout: full か card_subs_overlay では縮めず、本編と同じ白い縁取りの字幕をカードの上に重ねる
                total_chars = sum(len(x) for x in lines) or 1
                ass, at = (ep.full_ass_head if ep.card_overlay else ep.card_ass_head), 0.5
                for x in lines:
                    span = nd * len(x) / total_chars
                    style_, pos = (
                        ("Full", card_sub_pos(ep, name))
                        if ep.card_overlay
                        else ("Narr", "960,1015")
                    )
                    ass += f"Dialogue: 0,{ass_ts(at)},{ass_ts(min(at + span, d - 0.05))},{style_},,0,0,0,,{{\\pos({pos})}}{x}\n"
                    at += span
                (seg / f"c_{name}.ass").write_text(ass, encoding="utf-8")
                shrink = (
                    ""
                    if ep.card_overlay
                    else f",scale=1690:950:flags=lanczos,pad=1920:1080:115:0:color={ep.paper}"
                )
                sub = f"{shrink},subtitles=seg/c_{name}.ass:fontsdir={FONT_CACHE},format=rgb24"
            base = f"[0:v]scale=in_color_matrix=bt601:in_range=pc:out_range=pc,format=rgb24{sub},fade=t=out:st={d - fo:.3f}:d={fo}:color={ep.paper}"
            thumb_in = []
            if name == "opening":
                # サムネイル: 停止中のプレーヤーは先頭フレームを表示するので、それを先頭に置き、0.5 秒かけてオープニングの頭に溶かす。
                # スタイルの cards.html に id="thumb"(タイトルスライド)があればそれを、なければオープニングの完成状態を使う
                if 'id="thumb"' in (ep.lib / "cards.html").read_text(encoding="utf-8"):
                    pg_.goto((ep.lib / "cards.html").as_uri() + "#id=thumb")
                    pg_.reload()
                    pg_.wait_for_function("window.READY === true")
                pg_.evaluate("seek(window.END)")
                pg_.screenshot(path=str(ep.work / "thumb.png"))
                thumb_in = [
                    "-loop",
                    "1",
                    "-framerate",
                    ep.fps,
                    "-t",
                    "0.6",
                    "-i",
                    ep.work / "thumb.png",
                ]
                vf = f"{base}[b];[2:v]format=rgba,fade=t=out:st={1 / ep.fps:.4f}:d=0.5:alpha=1[th];[b][th]overlay=eof_action=pass:format=gbrp,format=rgb24,{TOYUV}[v]"
            else:
                vf = f"{base},fade=t=in:st=0:d=0.3:color={ep.paper},{TOYUV}[v]"
            run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-y",
                    "-framerate",
                    ep.fps,
                    "-i",
                    fd / "%05d.jpg",
                    *audio,
                    *thumb_in,
                    "-filter_complex",
                    f"{vf};{af}",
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
            shutil.rmtree(fd)
            mark(out, key)
            made.append(f"c_{name}")
            print(f"カード {name} {d:.1f}s")
        order.append(f"c_{name}")
        talk[f"c_{name}"] = (has_narr, True, name, 0.5)
    if b:
        b.close()
        p.stop()

    # 結合
    (seg / "list.txt").write_text("".join(f"file '{n}.mkv'\n" for n in order), encoding="utf-8")
    total, lines = 0.0, []
    for n in order:
        d = dur_of(seg / f"{n}.mkv")
        lines.append(f"  {ts(total):>8}  {n} ({d:.1f}s)")
        total += d
    bgm = None if a.no_bgm else cmd_bgm(ep, a, need=total)
    # 音声は、区切りごとに「時刻を捨ててサンプルの並びどおりに読み、映像の長さちょうどに切りそろえて」から
    # 1 本の WAV につなぐ。loudnorm は先読みのために冒頭約 3 秒のパケット時刻を乱し(0.019 秒間隔で詰め込み、
    # その後 2.3 秒飛ぶ)、サンプルも映像より数十 ms 短くなる。サンプルの並びは正しいので手元のプレーヤーは
    # 平気だが、時刻を信じる側(Google ドライブ等の再エンコード、aresample=async)は声を捨てて無音を埋める
    # (2026-10 に発生)。時刻を「そろえる」のではなく「付け直す」こと。
    fps = float(ep.fps)
    ins, fc, total, segs, cues = [], [], 0.0, [], []
    for i, n in enumerate(order):
        fr = int(
            subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-select_streams",
                    "v",
                    "-count_packets",
                    "-show_entries",
                    "stream=nb_read_packets",
                    "-of",
                    "csv=p=0",
                    str(seg / f"{n}.mkv"),
                ]
            )
            .split()[0]
            .strip(b",")
        )
        cues += caption_cues(
            seg / f"{n}.ass", total
        )  # 区切りの開始時刻はフレーム数から出す(完成動画の時刻と合わせるため)
        ns = round(fr * 48000 / fps)
        total += fr / fps
        segs.append((n, fr, *talk[n][:2]))
        ins += ["-i", seg / f"{n}.mkv"]
        fc.append(
            f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,asettb=1/48000,asetpts=N,apad=whole_len={ns},atrim=end_sample={ns},asetpts=N[a{i}]"
        )
    fc.append("".join(f"[a{i}]" for i in range(len(order))) + f"concat=n={len(order)}:v=0:a=1[a]")
    voice = ep.work / "voice.wav"
    run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            *ins,
            "-filter_complex",
            ";".join(fc),
            "-map",
            "[a]",
            "-c:a",
            "pcm_s16le",
            voice,
        ]
    )
    END = "asettb=1/48000,asetpts=N"
    mix, graph = ["-i", voice], [f"[1:a]{END}[a]"]
    if bgm:
        # BGM は小さめに敷き、声(ナレーション・発表者)が入っている間はほぼ聞こえないところまで下げる(サイドチェーン。
        # 実測で約 -21dB)。倍速で再生すると、プレーヤーの時間伸縮で音楽が崩れて声が聞き取りにくくなるため。
        # 声が 1.5 秒ほど途切れると元の音量に戻る。release が短いと語間で BGM が出入りし、倍速ではそれが目立つ。
        # 子音の帯域(2〜4kHz)と高域のアタックも削り、崩れた音が声にかぶらないようにする
        mix += ["-i", bgm]
        graph = [
            (
                f"[2:a]aresample=48000,{BGM_EQ},volume={ep.cfg['bgm_gain']},afade=t=in:st=0:d=1.0,afade=t=out:st={total - 3.0:.2f}:d=3.0[b];[1:a]asplit[m][k];"
                f"[b][k]sidechaincompress=threshold=0.02:ratio=12:attack=10:release=1200[bd];[m][bd]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.84:level=false,{END}[a]"
            )
        ]
    vmap = "0:v"
    if ep.cfg["wipe"]:
        if not wipe_key(ep):
            die(
                f"ワイプの画像がまだない。先に digest.py wipe {ep.root} を実行する(設定 wipe: {ep.cfg['wipe']})"
            )
        # 口の形に使う、ナレーションの拍ごとの母音(asr.py visemes。音声が同じなら作り直さない)
        r = subprocess.run(
            ["uv", "run", str(SKILL / "scripts" / "asr.py"), "visemes", str(ep.root)],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        print(
            r.stdout.strip().splitlines()[-1]
            if r.returncode == 0 and r.stdout.strip()
            else "注意: ナレーションの母音を取れなかった。口は音量だけで動かす\n" + r.stderr[-800:]
        )
        wv, wx, wy = render_wipe(
            ep, voice, segs, ep.work / "wipe.mov", {n: talk[n][2:] for n in order}
        )
        wi = len(mix) // 2 + 1
        mix += ["-i", wv]
        graph.append(
            f"[0:v]scale={RGB_IN}[bv];[{wi}:v]format=rgba[wp];[bv][wp]overlay=x='{wx}':y='{wy}':eval=frame:format=gbrp:eof_action=pass,{TOYUV}[v]"
        )
        vmap = "[v]"
    mix += ["-filter_complex", ";".join(graph), "-map", vmap, "-map", "[a]"]
    tmp = ep.work / "digest.mp4"
    run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            seg / "list.txt",
            *mix,
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            *TAG,
            "-r",
            ep.fps,
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-ar",
            "48000",
            "-t",
            f"{total:.3f}",
            "-movflags",
            "+faststart",
            tmp,
        ]
    )
    # 検査: 音声パケットの時刻が連続か(末尾の 1 個以外はすべて 1024 サンプル間隔のはず)
    pk = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a",
            "-show_entries",
            "packet=pts",
            "-of",
            "csv=p=0",
            str(tmp),
        ],
        capture_output=True,
        check=False,
        text=True,
        encoding="utf-8",
        errors="replace",
    ).stdout.split()
    pts = [int(x.strip(",")) for x in pk if x.strip(",").lstrip("-").isdigit()]
    bad = sum(1 for x, y in itertools.pairwise(pts) if y - x != 1024)
    if bad:
        sys.exit(
            f"音声パケットの時刻が不連続です({bad} か所)。このまま配ると Google ドライブ等のプレビューで音が崩れます: {tmp}"
        )

    # 検査: 区切りを順に並べた音(時刻を無視)と、完成動画の音の長さが合うか。声が捨てられていれば合わない
    def nsamp(args):
        r = subprocess.run(
            ["ffmpeg", "-v", "error", *args, "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
            capture_output=True,
            check=False,
        ).stdout
        return len(r) // 2 / 8000

    got = nsamp(["-i", str(tmp)])
    if abs(total - got) > 0.1:
        sys.exit(
            f"完成動画の音の長さ({got:.2f}s)が映像の長さ({total:.2f}s)と合いません。結合で音が欠けたかずれています: {tmp}"
        )

    # 検査: 時刻どおりに組み直しても音量の並びが変わらないか(時刻を信じる配布先での聞こえ方の模擬)
    def prof(extra):
        r = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(tmp),
                "-vn",
                *extra,
                "-ac",
                "1",
                "-ar",
                "8000",
                "-f",
                "s16le",
                "-",
            ],
            capture_output=True,
            check=False,
        ).stdout
        import array

        x = array.array("h", r[: len(r) // 2 * 2])
        h = 2000
        return [sum(abs(v) for v in x[k : k + h]) / h for k in range(0, len(x) - h + 1, h)]

    p0, p1 = prof([]), prof(["-af", "aresample=async=1:first_pts=0"])
    lost = sum(1 for u, v in zip(p0, p1) if u > 300 and v < u * 0.3)
    if lost or abs(len(p0) - len(p1)) > 4:
        sys.exit(
            f"時刻どおりに再生すると音が欠けます({lost * 0.25:.1f} 秒分)。Google ドライブ等のプレビューで声が消えます: {tmp}"
        )
    ep.out.mkdir(exist_ok=True)
    shutil.copy(tmp, ep.movie)
    write_captions(ep.movie, cues)  # 焼き込んだ字幕と同じ文と時刻
    if "c_opening" not in order:
        run(["ffmpeg", "-v", "error", "-ss", "1", "-i", tmp, "-frames:v", "1", "-y", ep.thumb])
    elif (ep.work / "thumb.png").exists():
        shutil.copy(ep.work / "thumb.png", ep.thumb)  # Slack などに動画と一緒に添える用
    (ep.work / "timeline.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"作り直した部分: {', '.join(made) or 'なし(結合のみ)'}")
    lu = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-i",
            str(ep.movie),
            "-af",
            "ebur128=peak=true:framelog=quiet",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        check=False,
        text=True,
        encoding="utf-8",
        errors="replace",
    ).stderr
    m = re.search(r"I:\s+(-?[\d.]+) LUFS[\s\S]*?Peak:\s+(-?[\d.]+) dBFS", lu[lu.rfind("Summary") :])
    print(
        f"出力: {ep.movie}({ts(total)}、BGM {'あり' if bgm else 'なし'}"
        + (f"、{m.group(1)} LUFS、ピーク {m.group(2)} dBFS" if m else "")
        + ")"
    )
    if ep.thumb.exists():
        print(f"サムネイル: {ep.thumb}(動画の先頭フレームと同じ)")
    if not (e.get("ending") and img.exists()) and e.get("ending"):
        print(
            "注意: グラレコ画像がまだないので、エンディング(グラレコ全景)のカードは入れていない。image の後に video を再実行する"
        )


def cmd_status(ep, a):
    print("設定:")
    for k in (
        "genre",
        "style",
        "layout",
        "topic_title",
        "size",
        "external_api",
        "minutes_format",
        "narration",
        "voice",
        "narration_speed",
        "bgm",
        "bgm_gain",
        "clean_audio",
        "credit",
        "output_dir",
        "file_names",
    ):
        print(f"  {k}: {ep.cfg[k]!r}")
    print(f"  スタイルのフォルダ: {ep.style_dir}")
    print(
        f"  プロジェクト共通(設定・ルール・用語集): {ep.digesta}"
        + (f"(用語集 {len(glossary(ep.digesta))} 語)" if ep.digesta.exists() else "(なし)")
    )
    if ep.digesta_local.exists():
        print(f"  この会議(優先): {ep.digesta_local}(用語集 {len(glossary(ep.digesta_local))} 語)")
    if (ep.digest / "rules.md").exists():
        print(
            f"  注意: {ep.digest / 'rules.md'} は以前の置き場所。中身を {ep.digesta_local} に移して消す"
        )
    if (ep.root.parent / "digest-rules.md").exists():
        print(
            f"  注意: {ep.root.parent / 'digest-rules.md'} は以前の置き場所。中身を digesta.md に移して消す"
        )
    print(f"  Gemini API キー: {gemini_key_source()[1] or 'なし'}")
    if (ep.digest / "chars.yaml").exists():
        have = (
            sorted(p.stem for p in (ep.digest / "chars").glob("*.jpg"))
            if (ep.digest / "chars").exists()
            else []
        )
        print(f"  キャラクター画像: {', '.join(have) or 'なし'}(定義 {len(chars_spec(ep))} 体)")
    rec = ep.media(VIDEO_EXT + AUDIO_EXT, required=False)
    if rec is None:
        print("  × 録画: (なし。動画は cuts.yaml の slide で作る)")
    for label, f in [
        *([("録画", rec)] if rec else []),
        ("digesta.md", ep.digesta_local),
        ("minutes.md", ep.digest / "minutes.md"),
        ("グラレコ HTML", ep.grareco_src),
        ("episode.yaml", ep.digest / "episode.yaml"),
        ("cuts.yaml", ep.digest / "cuts.yaml"),
        ("narration.md", ep.digest / "narration.md"),
        (
            "議事録",
            ep.doc("minutes", "md")
            if ep.doc("minutes", "md").exists()
            else ep.doc("minutes", "docx"),
        ),
        ("deck.yaml", ep.digest / "deck.yaml"),
        ("資料", ep.doc("deck", "pptx")),
        ("画像 4K", ep.image("4k")),
        ("動画", ep.movie),
        ("サムネイル", ep.thumb),
    ]:
        print(
            f"  {'○' if f.exists() else '×'} {label}: {f.relative_to(ep.root) if f.exists() else '(なし)'}"
        )
    for src, out, what in [
        (ep.digest / "minutes.md", ep.doc("minutes", "md"), "議事録"),
        (ep.digest / "deck.yaml", ep.doc("deck", "pptx"), "資料"),
        (ep.grareco_src, ep.image("4k"), "画像"),
        (ep.digest / "narration.md", ep.movie, "動画"),
        (ep.digest / "cuts.yaml", ep.movie, "動画"),
        (ep.digest / "episode.yaml", ep.movie, "動画"),
    ]:
        if src.exists() and out.exists() and src.stat().st_mtime > out.stat().st_mtime:
            print(f"  ※ {src.name} が{what}より新しい → 作り直しが必要")
