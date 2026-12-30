"""準備: フォント・lib の同期・init・議事録・確認用の画像"""

import json
import math
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request

from .common import AUDIO_EXT, FONT_CACHE, SKILL, VIDEO_EXT, die, dur_of, icon_source, run, sha, ts


def font_path(fn):
    """FONT_CACHE の直下のファイル。フォルダの区切りを含む名前は、キャッシュの外を読み書きできてしまうので止める"""
    if not isinstance(fn, str) or not re.fullmatch(
        r"[A-Za-z0-9_-]+(\[[A-Za-z0-9,]+\])?\.(ttf|otf)", fn
    ):
        die(
            f"フォントのファイル名が正しくない: {fn!r}(英数字と _ - だけの .ttf か .otf。フォルダは書けない)"
        )
    return FONT_CACHE / fn


def fetch_font(gdir, fn):
    """google/fonts の ofl/<gdir>/<fn> を FONT_CACHE に取る"""
    if not isinstance(gdir, str) or not re.fullmatch(r"[a-z0-9]+", gdir):
        die(
            f"フォントのフォルダ名が正しくない: {gdir!r}(google/fonts の ofl/ の下のフォルダ名。英小文字と数字だけ)"
        )
    p = font_path(fn)
    if p.exists() and p.stat().st_size > 100_000:
        return p
    for _ in range(3):
        try:
            urllib.request.urlretrieve(
                f"https://raw.githubusercontent.com/google/fonts/main/ofl/{gdir}/{urllib.parse.quote(fn)}",
                p,
            )
        except Exception:  # noqa: BLE001, S110 取れなかったことは、このあとのファイルの有無で分かる
            pass
        if p.exists() and p.stat().st_size > 100_000:
            return p
    die(f"フォントを取得できない: {fn}")


def instance_font(src, dst, family, weight):
    """可変フォント src から、太さ weight の静的なフォントを dst に作る。
    字幕(libass)は可変フォントを読まないので、静的なファイルにして名前(family + 太さの名前)を付け直す"""
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer

    sub = {
        100: "Thin",
        200: "ExtraLight",
        300: "Light",
        400: "Regular",
        500: "Medium",
        600: "SemiBold",
        700: "Bold",
        800: "ExtraBold",
        900: "Black",
    }[int(weight)]
    f = instancer.instantiateVariableFont(TTFont(src), {"wght": int(weight)})
    name, ps = f["name"], family.replace(" ", "") + "-" + sub
    for nid in (16, 17, 21, 22, 25):
        name.removeNames(nameID=nid)
    rib = sub in (
        "Regular",
        "Bold",
    )  # 1/2 の名前は Regular / Bold / Italic / Bold Italic だけ。ほかの太さは family に含める
    for nid, val in {
        1: family if rib else f"{family} {sub}",
        2: sub if rib else "Regular",
        4: f"{family} {sub}",
        6: ps,
        16: family,
        17: sub,
    }.items():
        name.setName(val, nid, 3, 1, 0x409)
        name.setName(val, nid, 1, 0, 0)
    f["OS/2"].usWeightClass = int(weight)
    f["OS/2"].fsSelection = (f["OS/2"].fsSelection & ~0b1100001) | (
        0b100000 if sub == "Bold" else 0b1000000 if sub == "Regular" else 0
    )
    f["head"].macStyle = 1 if sub == "Bold" else 0
    f.save(dst)


def ensure_fonts(fonts):
    """style.yaml の fonts を FONT_CACHE に揃える。値は [google/fonts のフォルダ, family, 太さ] か、
    [フォルダ, family, 太さ, 可変フォントのファイル名](google/fonts に可変フォントしかないとき。その太さの静的なファイルを作る)"""
    FONT_CACHE.mkdir(parents=True, exist_ok=True)
    for fn, (gdir, fam, w, *var) in fonts.items():
        p = font_path(fn)
        if p.exists() and p.stat().st_size > 100_000:
            continue
        if var:
            instance_font(fetch_font(gdir, var[0]), p, fam, w)
        else:
            fetch_font(gdir, fn)


def sync_lib(ep, with_episode=True):
    """選ばれたスタイルのファイルを digest/lib に同期し、fonts.css と episode.js を作る。スタイルと icons.js の内容ハッシュを返す(episode の中身は含めない)"""
    ensure_fonts(ep.fonts)
    ep.lib.mkdir(parents=True, exist_ok=True)
    for f in ep.lib.iterdir():  # 別のスタイルの残骸を消す
        if (
            f.name
            not in (
                "fonts.css",
                "episode.js",
                "icons.js",
                "slide.html",
                "overlay.html",
                "diagram.js",
                "transition.html",
                "overlay-fonts.css",
            )
            and not (ep.style_dir / f.name).exists()
        ):
            f.unlink()
    for f in ep.style_dir.iterdir():
        if not (ep.lib / f.name).exists() or (ep.lib / f.name).read_bytes() != f.read_bytes():
            shutil.copy(f, ep.lib / f.name)
    if not (
        ep.style_dir / "slide.html"
    ).exists():  # 録画がない話題のスライド。スタイルに無ければ共通の雛形を使う
        shutil.copy(SKILL / "assets/slide.html", ep.lib / "slide.html")
    if not (ep.style_dir / "overlay.html").exists():
        shutil.copy(SKILL / "assets/overlay.html", ep.lib / "overlay.html")
    shutil.copy(SKILL / "assets/transition.html", ep.lib / "transition.html")
    diagram = (SKILL / "assets/diagram.js").read_bytes()
    if ep.portrait:
        # 縦型だけ図解のはみ出し検査を画面に合わせ、横型の描画キャッシュを維持する
        diagram = diagram.replace(
            b"r.bottom > 756 || r.right > 1344", b"r.bottom > innerHeight || r.right > innerWidth"
        )
    if not (ep.lib / "diagram.js").exists() or (ep.lib / "diagram.js").read_bytes() != diagram:
        (ep.lib / "diagram.js").write_bytes(diagram)
    css = "".join(
        f'@font-face{{font-family:"{fam}";font-weight:{w};src:url("{(FONT_CACHE / fn).as_uri()}")}}\n'
        for fn, (_, fam, w, *_) in ep.fonts.items()
    )
    (ep.lib / "fonts.css").write_text(css, encoding="utf-8")
    # 会議ごとの追加イラスト: icons.<style>.js があればそれを、なければ icons.js を lib/icons.js として使う
    icons = ep.digest / "icons.js"
    if not icons.exists():
        icons.write_text(
            "// この会議だけの追加イラスト。書き方は skill の references/grareco-guide.md を参照\nObject.assign(ICONS, {\n});\n",
            encoding="utf-8",
        )
    src_icons = icon_source(ep)
    if (
        not (ep.lib / "icons.js").exists()
        or (ep.lib / "icons.js").read_bytes() != src_icons.read_bytes()
    ):
        shutil.copy(src_icons, ep.lib / "icons.js")
    parts = [
        f.read_bytes()
        for f in sorted(ep.style_dir.iterdir())
        if f.name not in ("style.yaml", "grareco-base.html")
    ] + [src_icons.read_bytes(), css.encode(), diagram]
    if ep.portrait:
        cards = SKILL / "assets/cards-portrait.html"
        shutil.copy(cards, ep.lib / "cards.html")
        slides = (SKILL / "assets/slide.html").read_text(encoding="utf-8")
        portrait = (SKILL / "assets/portrait.css").read_text(encoding="utf-8")
        (ep.lib / "slide.html").write_text(
            slides.replace("</style>", portrait + "</style>"), encoding="utf-8"
        )
        parts.extend(
            [
                ep.size,
                cards.read_bytes(),
                slides,
                portrait,
                ep.style.get("accent"),
                ep.style.get("subtitle_font"),
            ]
        )
    if with_episode and (ep.digest / "episode.yaml").exists():
        e = ep.episode()
        (ep.lib / "episode.js").write_text(
            "const EP = " + json.dumps(e, ensure_ascii=False, indent=1) + ";\n", encoding="utf-8"
        )
    return sha(*parts)


def ep_slice(e, kind, ch=None):
    """カードや枠が実際に使う項目だけを取り出す。ここが変わったときだけ、そのカードや枠を作り直す"""
    chs = e["chapters"]
    head = [e.get(k) for k in ("label", "number", "badge")]
    c = chs[ch - 1] if ch else {}
    pick = lambda keys: {k: c.get(k) for k in keys}
    if kind == "frame":
        return [
            head,
            [[x.get(k) for k in ("n", "short", "who", "title", "color")] for x in chs],
            pick(("who", "title", "sub", "color", "face", "deco", "topics", "char")),
        ]
    if kind == "opening":
        return [
            head,
            e.get("series"),
            e.get("date"),
            e.get("opening_bubble"),
            [
                [x.get(k) for k in ("n", "who", "title", "color", "face", "deco", "char")]
                for x in chs
            ],
        ]
    # カードのフッターに番号とシリーズ名が出るので、どのカードもそれを含める
    foot = [head, e.get("series")]
    if kind == "chapter":
        return [
            foot,
            pick(("n", "who", "title", "sub", "sub_card", "color", "face", "deco", "char")),
        ]
    if kind == "recap":
        return [foot, pick(("n", "who", "color", "face", "deco", "recap", "recap_title", "char"))]
    if kind == "ending":
        return [foot, e.get("ending")]
    return [foot, e.get("outro"), e.get("credit")]


def cmd_init(ep, a):
    ep.digest.mkdir(exist_ok=True)
    ep.work.mkdir(exist_ok=True)
    tpl = SKILL / "assets/templates"
    if not ep.digesta_local.exists() and not (ep.digest / "rules.md").exists():
        shutil.copy(tpl / "digesta-meeting.md", ep.digesta_local)
        print("作成:", ep.digesta_local, "(この会議の設定・ルール・用語集)")
    if not ep.digesta.exists() and not (ep.root.parent / "digest-rules.md").exists():
        shutil.copy(tpl / "digesta.md", ep.digesta)
        print("作成:", ep.digesta, "(プロジェクト共通の設定・ルール・用語集)")
    sync_lib(ep, with_episode=False)
    v = ep.media(VIDEO_EXT + AUDIO_EXT, required=False)
    if v is None:
        print(
            "録画: なし。議事録と画像は文字起こしやメモから作れる。動画は、cuts.yaml の話題に clips の代わりに slide を書けば、スライドとナレーションで作れる"
        )
        import_transcripts(ep)
        print(
            "次: 素材とルールを読んでから、minutes.md / grareco.html / episode.yaml / cuts.yaml / narration.md を書く"
        )
        return
    info = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration:stream=codec_type,width,height,r_frame_rate",
                "-of",
                "json",
                str(v),
            ]
        )
    )
    vs = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    print(
        f"録画: {v.name} / {ts(float(info['format']['duration']))}"
        + (
            f" / {vs['width']}x{vs['height']} / {vs['r_frame_rate']} fps"
            if vs
            else " / 音声のみ(動画は作れない。議事録とグラレコは作れる)"
        )
    )
    wav = ep.work / "audio16k.wav"
    if not wav.exists():
        run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-i",
                v,
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "pcm_s16le",
                wav,
            ]
        )
        print("作成: digest/work/audio16k.wav")
    import_transcripts(ep)
    print(
        "次: 素材とルールを読んでから、minutes.md / grareco.html / episode.yaml / cuts.yaml / narration.md を書く"
    )


def import_transcripts(ep):
    """文字起こしや会議メモ(docx / vtt / srt / txt / md)を digest/work/transcript_*.md に取り込む"""
    found, skipped = [], []
    caps = {p.stem for p in ep.root.iterdir() if p.suffix.lower() in (".vtt", ".srt")}
    for f in sorted(ep.root.iterdir()):
        ext, dst = f.suffix.lower(), ep.work / f"transcript_{len(found) + 1}.md"
        if ext == ".docx" and f.stem in caps:
            # Teams などは同じ文字起こしを docx と vtt で出す。docx は話者の連続をまとめて時刻を落とすので、時刻と話者が残る vtt を使う
            skipped.append(f.name)
            continue
        if ext == ".docx" and shutil.which("pandoc"):
            if not dst.exists():
                run(["pandoc", f, "-t", "markdown", "--wrap=none", "-o", dst])
        elif ext in (".vtt", ".srt"):
            if not dst.exists():
                dst.write_text(
                    caption_to_md(f.read_text(encoding="utf-8", errors="replace")), encoding="utf-8"
                )
        elif ext in (".txt", ".md") and f.name.lower() not in (
            "readme.md",
            "todo.md",
            "digesta.md",
        ):
            if not dst.exists():
                shutil.copy(f, dst)
        else:
            continue
        found.append(f"{dst.relative_to(ep.root)} ← {f.name}")
    if skipped:
        print(
            "同じ名前の vtt / srt があるので取り込まない(vtt / srt のほうが時刻と話者が残る): "
            + ", ".join(skipped)
        )
    if found:
        print("文字起こし・メモ:\n  " + "\n  ".join(found))
    else:
        print(
            "文字起こしが見つからない。全編をローカルで起こすなら: uv run asr.py full <dir>(Intel Mac では録画時間より長くかかる)"
        )


def caption_to_md(text):
    """vtt / srt の字幕を「[時:分:秒] 話者: 発言」の行にまとめる(同じ話者の連続は1行にする)"""
    out, cur = [], None
    for block in re.split(r"\n\s*\n", text.replace("\r", "")):
        m = re.search(r"(\d{1,2}):(\d{2}):(\d{2})[.,]\d+ *--> ", block) or re.search(
            r"()(\d{2}):(\d{2})[.,]\d+ *--> ", block
        )
        if not m:
            continue
        t = f"{int(m.group(1) or 0):02d}:{m.group(2)}:{m.group(3)}"
        body = " ".join(l.strip() for l in block[m.end() :].split("\n")[1:] if l.strip())
        body = re.sub(
            r"</?[^>]+>",
            lambda x: (x.group(0)[3:-1] + ": ") if x.group(0).startswith("<v ") else "",
            body,
        ).strip()
        if not body:
            continue
        sp = re.match(r"^([^::]{1,30})[::] *(.*)$", body)
        who, say = (sp.group(1), sp.group(2)) if sp else ("", body)
        if cur and cur[1] == who and len(cur[2]) < 400:
            cur[2] += " " + say
        else:
            cur = [t, who, say]
            out.append(cur)
    return "\n\n".join(f"[{t}] {who + ': ' if who else ''}{say}" for t, who, say in out) + "\n"


def cmd_minutes(ep, a):
    """digest/minutes.md(正本)を output/ に出す。docx は pandoc で変換する"""
    ep.need_digest()
    src = ep.digest / "minutes.md"
    if not src.exists():
        die("digest/minutes.md がない")
    fmt = a.format or ep.cfg["minutes_format"]
    if fmt not in ("md", "docx", "both"):
        die("議事録の形式は md / docx / both のどれか")
    ep.out.mkdir(exist_ok=True)
    if fmt in ("md", "both"):
        shutil.copy(src, ep.doc("minutes", "md"))
        print("出力:", ep.doc("minutes", "md"))
    if fmt in ("docx", "both"):
        if not shutil.which("pandoc"):
            die("docx の出力には pandoc が必要(brew install pandoc)")
        run(
            [
                "pandoc",
                src,
                "-f",
                "gfm",
                "-o",
                ep.doc("minutes", "docx"),
                "--reference-doc",
                SKILL / "assets/reference.docx",
            ]
        )
        print("出力:", ep.doc("minutes", "docx"))


def cmd_sheet(ep, a):
    ep.need_digest()
    v, d = ep.video, dur_of(ep.video)  # 音声のみの録画では使えない
    tmp = ep.work / "sheet"
    tmp.mkdir(exist_ok=True)
    for f in tmp.glob("*.jpg"):
        f.unlink()
    times = list(range(a.step // 2, int(d), a.step))
    for t in times:
        run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-ss",
                t,
                "-i",
                v,
                "-frames:v",
                "1",
                "-vf",
                f"scale=640:-1,drawtext=text='{t // 60}m{t % 60:02d}s ({t}s)':fontcolor=yellow:fontsize=30:box=1:boxcolor=black@0.7:x=8:y=8",
                "-y",
                tmp / f"{t:05d}.jpg",
            ]
        )
    cols = 4
    run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-pattern_type",
            "glob",
            "-i",
            str(tmp / "*.jpg"),
            "-vf",
            f"tile={cols}x{math.ceil(len(times) / cols)}",
            "-frames:v",
            "1",
            "-y",
            ep.work / "sheet.jpg",
        ]
    )
    shutil.rmtree(tmp)
    print(f"{len(times)} フレーム → {ep.work / 'sheet.jpg'}")


def cmd_grid(ep, a):
    ep.need_digest()
    for t in a.args:
        out = ep.work / f"grid_{float(t):g}.jpg"
        run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-ss",
                t,
                "-i",
                ep.video,
                "-frames:v",
                "1",
                "-vf",
                "drawgrid=w=100:h=100:t=1:c=red@0.6",
                "-y",
                out,
            ]
        )
        print(out, "(赤線は 100px 間隔。crop は 幅:高さ:左:上)")


def cmd_crop(ep, a):
    """画面共有の領域を自動で検出する。録画は「左に共有画面、右に参加者タイル、上下に黒帯」が多いので、
    黒い列・行の割合から共有画面の矩形を求め、crop(幅:高さ:左:上)を出す。grid で目視するより速い"""
    ep.need_digest()
    from PIL import Image, ImageDraw

    for t in a.args:
        raw = ep.work / f"crop_{float(t):g}.png"
        run(["ffmpeg", "-v", "error", "-ss", t, "-i", ep.video, "-frames:v", "1", "-y", raw])
        im = Image.open(raw).convert("L")
        W, H = im.size
        px = im.load()
        dark = lambda v: v < 40
        col = [sum(dark(px[x, y]) for y in range(0, H, 4)) / (H / 4) for x in range(W)]
        # 左端から、暗くない列が続く範囲 = 共有画面。右端は、参加者タイルとの隙間になっている最も幅の広いほぼ黒い帯の手前。
        # 最初の黒い帯で切ると、共有画面の中の暗いサイドバーなどで止まってしまう
        x0 = next((x for x in range(W) if col[x] < 0.9), 0)
        x1, best, runlen = W, 11, 0
        for x in range(x0, W + 1):
            if x < W and col[x] >= 0.95:
                runlen += 1
            else:
                if runlen > best and x < W:  # 画面の右端に接する黒い余白は隙間ではない
                    best, x1 = runlen, x - runlen
                runlen = 0
        row = [
            sum(dark(px[x, y]) for x in range(x0, x1, 4)) / max(1, (x1 - x0) / 4) for y in range(H)
        ]
        ys = [y for y in range(H) if row[y] < 0.9]
        y0, y1 = (ys[0], ys[-1] + 1) if ys else (0, H)
        # 検出した矩形をそのまま使う。16:9 でなければ動画にするときに白い余白で埋める(crop_filter)ので、
        # ここで 16:9 に詰めない(4:3 のスライドの上下や、共有画面の端が切れるため)
        w, h, y = (x1 - x0) // 2 * 2, (y1 - y0) // 2 * 2, y0
        crop = f"{w}:{h}:{x0}:{y}"
        pv = Image.open(raw).convert("RGB")
        d = ImageDraw.Draw(pv)
        d.rectangle([x0, y, x0 + w, y + h], outline=(255, 0, 0), width=4)
        pv.thumbnail((960, 540))
        pv.save(raw)
        print(f"{float(t):g}s: 共有画面 x={x0}〜{x1} y={y0}〜{y1} → crop: '{crop}'  (確認用 {raw})")
    print(
        "章の切り抜きは episode.yaml の chapters[].crop に、途中で変わるなら cuts.yaml の clips[].crop に書く。共有なし(タイルだけ)なら書かない"
    )
