"""検査と plan"""
import math, re, shutil

import yaml

from .common import VIDEO_EXT, die, dur_of, icon_source, run, ts
from .browser import browser
from .edit import check_effects, overlays, timeline
from .slides import DIAGRAM_KINDS, SLIDE_KINDS, slide_name, slide_seg_name, slide_timing, topic_slides
from .story import check_story, headings


def cmd_frames(ep, a):
    """完成動画の確認用に、区切り(カードと本編カット)ごとに 1 フレームを抜いて 1 枚にまとめる。
    10 秒おきに何十枚も抜いて読むより、この 1 枚で字幕・枠・カードの文字切れをまとめて見る"""
    ep.need_digest()
    from PIL import Image, ImageDraw
    seg, lst = ep.work / "seg", ep.work / "seg/list.txt"
    if not lst.exists():
        die("先に video を実行する")
    order = re.findall(r"'(.+)\.mkv'", lst.read_text(encoding="utf-8"))
    starts = {m.group(2): m.group(1) for m in re.finditer(r"^\s*(\d+:\d\d\.\d\d)\s+(\S+) ", (ep.work / "timeline.txt").read_text(encoding="utf-8"), re.M)} if (ep.work / "timeline.txt").exists() else {}
    # work/frames は video のスライド・枠のキャッシュなので使わない(消すと次の video で全スライドを撮り直す)
    tmp = ep.work / "frames_sheet"; tmp.mkdir(exist_ok=True)
    for f in tmp.glob("*.png"):
        f.unlink()
    tiles = []
    topics = {f"t{ch}{i}": topic for ch, group in ep.cuts(False).items() for i, topic in enumerate(group)}
    for n in order:
        f = seg / f"{n}.mkv"; d = dur_of(f)
        if n.startswith("c_"):
            times = [d * 0.6]
        else:
            times = [min(1.5, d / 2), max(d - 1.2, d / 2)] if a.all else [min(1.5, d / 2)]
        for pos, length, _ in overlays(ep, topics.get(n, {}), []):
            if pos < d:
                times.append(pos + min(length, d - pos) / 2)
        for t in times:
            out = tmp / f"{len(tiles):03d}.png"
            run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", f, "-frames:v", "1", "-vf", "scale=480:-1", "-y", out])
            tiles.append((out, f"{starts.get(n, '')} {n} +{t:.1f}s"))
    cols = 4; ims = [Image.open(t[0]) for t in tiles]; w, h = ims[0].size
    h += 20  # 時刻を映像の外に置き、左上の話題名を隠さない
    rows = math.ceil(len(ims) / cols); sheet = Image.new("RGB", (w * cols, h * rows), "white"); dr = ImageDraw.Draw(sheet)
    for i, (im, (_, label)) in enumerate(zip(ims, tiles)):
        x, y = (i % cols) * w, (i // cols) * h
        sheet.paste(im, (x, y + 20))
        dr.rectangle([x, y, x + w - 1, y + 19], fill="black")
        dr.text((x + 4, y + 3), label, fill="yellow")
    out = ep.work / "frames.png"; sheet.save(out); shutil.rmtree(tmp)
    print(f"{len(tiles)} フレーム → {out}(左上の黄色が完成動画での開始位置と区切り名。--all で本編カットの最後のフレームも)")


def check_diagram(sl):
    """図解のスライド(DIAGRAM_KINDS)のデータの誤りを (エラー一覧, 警告一覧) で返す"""
    errs, warns = [], []
    kind = sl.get("kind")
    is_text = lambda x: isinstance(x, (str, int, float)) and not isinstance(x, bool)
    is_num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) or isinstance(x, str) and re.fullmatch(r"\s*-?[\d,]*\.?\d+\s*", x) is not None
    def items(xs, name, lo, hi, key="label", text=("detail",)):
        """リストの各要素に key(文字列)があり、text の項目が文字列であることを確かめる。要素の数が目安の外なら警告"""
        if not isinstance(xs, list) or not xs:
            errs.append(f"{kind} に {name}(リスト)がない"); return []
        if not lo <= len(xs) <= hi:
            warns.append(f"{name} が {len(xs)} 個(目安 {lo}〜{hi} 個)")
        for i, x in enumerate(xs):
            if not isinstance(x, dict) or not is_text(x.get(key)):
                errs.append(f"{name} の {i + 1} 個目に {key} がない(「: 」を含むなら引用符で囲む)")
            elif any(x.get(k) is not None and not is_text(x[k]) for k in (*text, "icon")):
                errs.append(f"{name} の {i + 1} 個目に文字列でない項目がある(「: 」を含むなら引用符で囲む)")
        return [x for x in xs if isinstance(x, dict)]
    def one_pick(xs, name, flag):
        if sum(bool(x.get(flag)) for x in xs) > 1:
            errs.append(f"{name} の {flag} は 1 つまで(強調は 1 つの図に 1 つ)")
    if kind == "cycle":
        items(sl.get("cycle"), "cycle", 3, 6)
    elif kind == "hub":
        hub = sl.get("hub")
        if not isinstance(hub, dict) or not isinstance(hub.get("center"), dict) or not is_text(hub["center"].get("label")):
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
                if not isinstance(m.get(ax), dict) or not all(is_text(m[ax].get(k)) for k in ("low", "high")):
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
                if not isinstance(c.get("items"), list) or not c["items"] or not all(is_text(x) for x in c["items"]):
                    errs.append(f"columns の {i + 1} 個目の items が文字列のリストになっていない")
                elif not 1 <= len(c["items"]) <= 4:
                    warns.append(f"columns の {i + 1} 個目の items が {len(c['items'])} 個(目安 1〜4 個)")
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
                errs.append(f"{kind} の {i + 1} 個目の value が数でない(表示を変えたいなら text に書く)")
        one_pick(xs, kind, "hi")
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
            for i, k in enumerate(items(t.get("children"), "tree.children", 2, 4)):
                if k.get("children") is not None:
                    items(k["children"], f"tree.children の {i + 1} 個目の children", 1, 3)
                    if any(isinstance(g, dict) and g.get("children") for g in k["children"] if isinstance(k["children"], list)):
                        errs.append("tree は 2 段まで(孫の下に children を書けない)")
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
    script = next((ep.style_dir / name for name in ("pict.js", "doodle.js", "mono.js", "pop.js")
                   if (ep.style_dir / name).is_file()), None)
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
        names = pg.evaluate("() => {\n" + source + "\n;return Object.keys(ICONS).filter(k => typeof ICONS[k] === 'function'); }")
    except Exception as exc:
        return [f"{script.name} / {extra.name} のイラスト名を読み取れない: {exc}"]
    finally:
        b.close()
        p.stop()
    return [f"{where}: イラスト「{name}」は {ep.cfg['style']} と {extra.name} に未登録"
            for where, name in refs if name not in names]


def check_texts(ep, narration=True):
    """episode.yaml / cuts.yaml / narration.md の誤りを集める。(エラー一覧, 警告一覧) を返す。
    ビルドで止まる誤り(YAML が読めない、章番号の不一致)と、できあがりがおかしくなる誤り(字幕が区間の外、原稿の見出し漏れ)を、ビルド前に出す。
    narration=False なら原稿を見ない(原稿を書く前の絵コンテ用)"""
    errs, warns = [], []
    def load(name):
        f = ep.digest / name
        if not f.exists():
            errs.append(f"{name} がない"); return None
        try:
            return yaml.safe_load(f.read_text(encoding="utf-8"))
        except yaml.YAMLError as ex:
            m = getattr(ex, "problem_mark", None)
            where = f" {m.line + 1} 行目" if m else ""
            errs.append(f"{name}{where}: YAML として読めない({getattr(ex, 'problem', ex)})。「: 」や「 #」を含む文は引用符で囲む"); return None
    e, cuts = load("episode.yaml"), load("cuts.yaml")
    if e is None or cuts is None:
        return errs, warns
    council = ep.cfg["genre"] == "council"
    if council:
        if not isinstance(ep.cfg["credit"], str) or not ep.cfg["credit"].strip():
            errs.append("council では digesta.md の credit に映像の出典が必要")
        if not e.get("outro") or not ep.card_on("outro"):
            errs.append("council では episode.yaml の outro が必要(全画面では full_cards にも outro を含める)")
    chapters = e.get("chapters") or []
    if not chapters:
        errs.append("episode.yaml: chapters がない")
    for i, ch in enumerate(chapters, 1):
        if ch.get("color") not in ("coral", "magenta", "orange", "teal", "blue", "purple", "green"):
            errs.append(f"episode.yaml: {i}章の color が不正({ch.get('color')})")
        if len(str(ch.get("title", ""))) > 20 and not ch.get("sub"):
            warns.append(f"episode.yaml: {i}章の title が長い({len(str(ch.get('title')))}字)。短い呼び名を title に、正式名を sub に")
        for r in ch.get("recap") or []:
            t = re.sub(r"<[^>]+>", "", str(r.get("text", "")))
            if len(t) > 24:
                warns.append(f"episode.yaml: {i}章のまとめ「{t[:12]}…」が長い({len(t)}字。目安 22 字)")
            if " #" in str(r.get("text", "")) or " #" in str(r.get("sub", "")):
                warns.append(f"episode.yaml: {i}章のまとめに「 #」がある。引用符で囲んでいないと、そこから後ろが消える")
        if len(ch.get("recap") or []) > 3:
            warns.append(f"episode.yaml: {i}章のまとめが {len(ch['recap'])} 項目(3 項目まで)")
    roles = ((e.get("outro") or {}).get("board") or {}).get("roles") or []
    if len(roles) > 2:
        names = "、".join(str(r.get("name", "")) for r in roles[2:])
        warns.append(f"episode.yaml: outro の roles が {len(roles)} つ(2 つまで)。3 つ目以降({names})は表示されない。担当ごとにまとめて 2 つに収め、残りは text に書く")
    cut_ch = [int(c.get("chapter", 0)) for c in (cuts if isinstance(cuts, list) else [])]
    for n in cut_ch:
        if n < 1 or n > len(chapters):
            errs.append(f"cuts.yaml: chapter {n} は episode.yaml にない(章は {len(chapters)} つ)")
    for i in range(1, len(chapters) + 1):
        if i not in cut_ch:
            warns.append(f"cuts.yaml: {i}章の切り抜きがない(カードだけの章になる)")
    for c in (cuts if isinstance(cuts, list) else []):
        n = c.get("chapter")
        for t in c.get("topics") or []:
            try:
                if council and ("fx" in t or any("fx" in cl for cl in t.get("clips") or [])):
                    errs.append(f"cuts.yaml: {n}章「{t.get('title')}」: council では話題・clip の fx は使用不可")
                check_effects(ep, t)
                for _, _, item in overlays(ep, t, warns):
                    if council and item["kind"] == "telop" and item["style"] == "quote":
                        at = float(item["at"])
                        clip = next(cl for cl in t["clips"] if float(cl["start"]) <= at < float(cl["end"]))
                        if not any(float(a) <= at < float(b) and str(item["text"]) in str(text)
                                   for a, b, text in clip.get("subs") or []):
                            warns.append(f"council: {at}秒の quote「{item['text']}」がその時刻の字幕にない")
            except (ValueError, KeyError, TypeError) as exc:
                errs.append(f"cuts.yaml: {n}章「{t.get('title')}」: {exc}")
            if len(str(t.get("title", ""))) > 14:
                warns.append(f"cuts.yaml: {n}章「{t.get('title')}」の題名が長い(目安 12 字)")
            if not t.get("clips") and not t.get("slide") and not t.get("slides"):
                errs.append(f"cuts.yaml: {n}章「{t.get('title')}」に clips も slide も slides もない")
            if sum(bool(t.get(k)) for k in ("clips", "slide", "slides")) > 1:
                errs.append(f"cuts.yaml: {n}章「{t.get('title')}」に clips / slide / slides が2つ以上ある(どれか1つ)")
            if t.get("slides") is not None and not isinstance(t.get("slides"), list):
                errs.append(f"cuts.yaml: {n}章「{t.get('title')}」の slides がリストになっていない")
            for j, sl in enumerate(t.get("slides") or [] if isinstance(t.get("slides"), list) else []):
                where = f"cuts.yaml: {n}章「{t.get('title')}」の slides の {j + 1} 枚目"
                if not isinstance(sl, dict):
                    errs.append(f"{where}が辞書になっていない"); continue
                kind = sl.get("kind", "text")
                if kind not in SLIDE_KINDS:
                    errs.append(f"{where}: kind は {' / '.join(SLIDE_KINDS)} のどれか(いまは {kind!r})"); continue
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
                    errs += [f"{where}: {x}" for x in de]; warns += [f"{where}: {x}" for x in dw]
                if kind == "html":
                    if not sl.get("html"):
                        errs.append(f"{where}: html に html(digest/ からの相対パス)がない")
                    elif not (ep.digest / str(sl["html"])).exists():
                        errs.append(f"{where}: digest/{sl['html']} がない")
                bad = [k for k in ("label", "heading", "note", "caption", "source", "title", "meta", "url") if sl.get(k) is not None and not isinstance(sl[k], (str, int, float))]
                bad += [f"points の {i + 1} 個目" for i, p_ in enumerate(sl.get("points") or []) if not isinstance(p_, (str, int, float))]
                if bad:
                    errs.append(f"{where}: {'、'.join(bad)} が文字列でない(「: 」を含むなら引用符で囲む)")
            if t.get("clips") and ep.media(VIDEO_EXT, required=False) is None:
                errs.append(f"cuts.yaml: {n}章「{t.get('title')}」に clips があるが、録画がない(録画がないなら slide で書く)")
            sl = t.get("slide")
            if isinstance(sl, dict) and sl.get("kind") in DIAGRAM_KINDS:
                de, dw = check_diagram(sl)
                where = f"cuts.yaml: {n}章「{t.get('title')}」の slide"
                errs += [f"{where}: {x}" for x in de]; warns += [f"{where}: {x}" for x in dw]
            elif sl is not None and (not isinstance(sl, dict) or not (sl.get("heading") or sl.get("points"))):
                errs.append(f"cuts.yaml: {n}章「{t.get('title')}」の slide に heading も points もない")
            if isinstance(sl, dict):
                # 「CS国営側: 〜」のように「: 」を含む行を引用符なしで書くと YAML の辞書になり、スライドに [object Object] と出る
                pts = sl.get("points") or []
                bad = [k for k in ("label", "heading", "note") if sl.get(k) is not None and not isinstance(sl[k], (str, int, float))]
                bad += [f"points の {i + 1} 個目" for i, p in enumerate(pts if isinstance(pts, list) else [pts]) if not isinstance(p, (str, int, float))]
                if not isinstance(pts, list):
                    errs.append(f"cuts.yaml: {n}章「{t.get('title')}」の slide.points が箇条書き(リスト)になっていない")
                if bad:
                    errs.append(f"cuts.yaml: {n}章「{t.get('title')}」の slide の {'、'.join(bad)} が文字列でない(「: 」を含むなら引用符で囲む)")
            for cl in t.get("clips") or []:
                try:
                    a0, b0 = float(cl["start"]), float(cl["end"])
                except Exception:
                    errs.append(f"cuts.yaml: {n}章「{t.get('title')}」の clip に start/end がない"); continue
                if b0 <= a0:
                    errs.append(f"cuts.yaml: {n}章「{t.get('title')}」の clip {a0}-{b0} は end が start 以下")
                prev = a0
                for sub in cl.get("subs") or []:
                    if not (isinstance(sub, list) and len(sub) == 3):
                        errs.append(f"cuts.yaml: {n}章「{t.get('title')}」の字幕 {sub!r} は [開始, 終了, 文] の形でない"); continue
                    sa, sb, txt = float(sub[0]), float(sub[1]), str(sub[2])
                    if sa < a0 - 0.05 or sb > b0 + 0.05:
                        errs.append(f"cuts.yaml: {n}章「{t.get('title')}」の字幕「{txt[:14]}…」({sa}-{sb})が clip {a0}-{b0} の外")
                    if sa < prev - 0.05:
                        warns.append(f"cuts.yaml: {n}章「{t.get('title')}」の字幕「{txt[:14]}…」の時刻が前の字幕より前")
                    prev = sb
                    for line in txt.split("\\N"):
                        if len(line) > 30:
                            warns.append(f"cuts.yaml: {n}章 字幕「{line[:14]}…」の 1 行が {len(line)} 字(目安 28 字)")
                    if txt.count("\\N") > 1:
                        warns.append(f"cuts.yaml: {n}章 字幕「{txt[:14]}…」が 3 行以上")
    cards = ep.narration()[0] if narration else {}
    want = (["opening"] if ep.card_on("opening") else []) + [x for i in range(1, len(chapters) + 1) for x in (([f"ch{i}"] if ep.card_on("chapter") else []) + ([f"recap{i}"] if (chapters[i - 1].get("recap") and ep.card_on("recap")) else []))]
    for c in (cuts if isinstance(cuts, list) else []):
        want += [slide_name(int(c.get("chapter", 0)), i, s_) for i, t in enumerate(c.get("topics") or []) if isinstance(t, dict)
                 for s_, _ in (topic_slides(t) if not t.get("clips") else [])]
    want += ["ending"] if e.get("ending") and ep.card_on("ending") else []
    want += ["outro"] if e.get("outro") and ep.card_on("outro") else []
    if ep.full:
        for c in (cuts if isinstance(cuts, list) else []):
            for t in c.get("topics") or []:
                if isinstance(t, dict) and t.get("clips"):
                    errs.append(f"cuts.yaml: {c.get('chapter')}章「{t.get('title')}」に clips がある。layout: full は録画のない話題(slide / slides)だけ")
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
    for w in warns:
        print("注意:", w)
    for x in errs:
        print("誤り:", x)
    if errs:
        die(f"{len(errs)} 件の誤りを直してから video を実行する")
    e, cuts, (cards, _) = ep.episode(), ep.cuts(), ep.narration()
    def card_len(name, tail):
        wav = ep.work / "narr" / f"{name}.wav"
        if wav.exists():
            nd, how = dur_of(wav), ""
        elif name in cards:
            nd, how = len(cards[name]) / 6.2 + 0.4, "*"  # 日本語の読み上げは 1 秒 6 文字強。音声がまだなければ文字数から
        else:
            nd, how = 5.0, "*"
        return 0.5 + nd + tail + 0.7, how  # 0.5 は声の前の間、0.7 はアニメーションの余り(実測の平均)
    total, rows = 0.0, []
    def add(name, d, how=""):
        nonlocal total
        rows.append(f"  {ts(total):>8}  {name:<10} {d:5.1f}s{how}"); total += d
    if ep.card_on("opening"):
        d, how = card_len("opening", 0.7); add("opening", d, how)
    for ch in e["chapters"]:
        n = ch["n"]
        if ep.card_on("chapter"):
            d, how = card_len(f"ch{n}", 0.7); add(f"ch{n}", d, how)
        for t, topic in enumerate(cuts.get(n, [])):
            sls = topic_slides(topic)
            if sls:
                for k, (s_, sl) in enumerate(sls):
                    first, last = k == 0, k == len(sls) - 1
                    nm = slide_name(n, t, s_)
                    _, _, d = slide_timing(ep, nm, cards, first, last)
                    how = "" if (ep.work / "narr" / f"{nm}.wav").exists() and nm in cards else "*"
                    add(slide_seg_name(n, t, s_), d, how + " " + sl.get("kind", "text"))
                continue
            d = max(off + length for _, _, off, length, _ in timeline(topic))
            add(f"t{n}{t}", d)
        if ch.get("recap") and ep.card_on("recap"):
            d, how = card_len(f"recap{n}", 0.8); add(f"recap{n}", d, how)
    if e.get("ending") and ep.card_on("ending"):
        if ep.image("1920").exists():
            d, how = card_len("ending", 1.5); add("ending", d, how)
        else:
            print("注意: グラレコ画像がまだないので、ending カードは入らない(先に image を実行する)")
    if e.get("outro") and ep.card_on("outro"):
        d, how = card_len("outro", 3.0); add("outro", d, how)
    print("\n".join(rows))
    if heads := headings(cuts):
        print("見出しの列(続けて読んで、話が飛ばないか確かめる):")
        print("\n".join(heads))
    talk = sum(float(r.split()[2].rstrip("s*")) for r in rows if re.fullmatch(r"t\d+(_\d+)?", r.split()[1]))
    print(f"見積もり: 全体 {ts(total)}(本編 {ts(talk)}、カード {ts(total - talk)})。* は音声未生成のため文字数からの推定(±15%)")
    if warns:
        print(f"注意 {len(warns)} 件(上に表示)。誤りはなし。video を実行できる")
    else:
        print("誤り・注意なし。video を実行できる")
